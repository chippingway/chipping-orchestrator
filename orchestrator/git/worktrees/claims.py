# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What GitHub still says about an issue that left artifacts behind.

What an issue has to answer before anything it left is reclaimed is in
`docs/security.md#scheduled-artifact-reclamation`.

The reads are lazy on the wire -- a PyGithub object raises from the first
attribute touched as readily as from the call that produced it -- which is why
the boundaries are around the use and not only around the request.
"""
from __future__ import annotations

import logging
from typing import Any

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import naming as _naming
from orchestrator.git.worktrees.models import Retention, RetentionReason
from orchestrator.github import issues as github_issues
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.label_reading import label_for_name
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.worktree_lifecycle")

# The two states an issue whose artifacts may be reclaimed can have ended in.
# The transition table declares no arc from either to a stage that works a
# checkout or a branch.
TERMINAL_LABELS = frozenset((WorkflowLabel.DONE, WorkflowLabel.REJECTED))

_OPEN_PULL_REQUEST = "open"

# What the pass does with a pinned record admission refuses.
_RECORD_KEPT = "keeping every checkout and branch of the issue for whoever disposes of the record"


def _fetched_issue(gh: GitHubClient, issue_number: int) -> Any | None:
    """The issue one candidate names, or None when GitHub would not say.

    The number was read off a directory or a branch, so the issue may have been
    transferred or deleted.
    """
    try:
        return gh.get_issue(issue_number)
    except Exception:
        log.warning(
            "issue=#%d could not be fetched while classifying its artifacts",
            issue_number, exc_info=True,
        )
        return None


def _read_state(
    gh: GitHubClient, issue: Any, issue_number: int,
) -> PinnedState | Retention:
    """The issue's admitted pinned state, or the reason it is not one.

    An issue with no authentic pinned comment is a real answer -- the empty
    state, which a candidate the orchestrator never got as far as recording
    looks exactly like. A comment admission refuses is not, though it reads back
    just as empty.

    A state built in memory rather than parsed can still carry a payload with no
    `get` on it, so it is checked for being an object as well.
    """
    subject = f"#{issue_number}"
    try:
        state = gh.read_pinned_state(issue)
    except Exception:
        log.warning(
            "issue=#%d pinned state could not be read while classifying its "
            "artifacts", issue_number, exc_info=True,
        )
        return Retention(RetentionReason.STATE_UNREADABLE, subject)
    if not state.supported:
        log.warning(
            "repo=%s issue=#%d pinned comment #%s is %s (found schema_version %r, supported %s: %s); %s",
            state.repo_slug, issue_number, state.comment_id, state.admission_status.value,
            state.found_version, state.supported_version, state.refusal_reason, _RECORD_KEPT,
        )
        refused = RetentionReason.STATE_UNSUPPORTED if state.parsed else RetentionReason.STATE_MALFORMED
        return Retention(refused, subject)
    if not isinstance(state.state_data, dict):
        log.warning(
            "issue=#%d pinned state is a %s rather than an object; refusing "
            "to classify its artifacts against it",
            issue_number, type(state.state_data).__name__,
        )
        return Retention(RetentionReason.STATE_MALFORMED, subject)
    return state


def _workflow_members(issue: Any) -> frozenset[WorkflowLabel]:
    """Every workflow state this issue's labels put it in.

    Only canonical labels count, so more than one member is genuine: two
    labels naming two different states.
    """
    named = (
        label_for_name(getattr(label, "name", "") or "")
        for label in (issue.labels or [])
    )
    return frozenset(member for member in named if member is not None)


def _terminal_retentions(
    issue: Any, issue_number: int,
) -> tuple[Retention, ...]:
    """Why this issue does not read as ended, or nothing where it does.

    An issue that fails while it is read answers `ISSUE_UNREADABLE`.

    The issue number comes from the candidate rather than off the issue,
    since reading it is exactly what may fail.
    """
    try:
        return _ended_retentions(issue, issue_number)
    except Exception:
        log.warning(
            "issue=#%d could not be read while classifying its artifacts",
            issue_number, exc_info=True,
        )
        return (Retention(
            RetentionReason.ISSUE_UNREADABLE, f"#{issue_number}",
        ),)


def _ended_retentions(
    issue: Any, issue_number: int,
) -> tuple[Retention, ...]:
    """The ending itself, inside the boundary that owns its failures.

    Closed AND terminally labelled, because neither half implies the other. A
    human closes an issue mid-implementation and the workflow label stays
    where it was, and a terminal label can land on one that is still open.

    An issue with no workflow label at all is refused too: no label on it says
    this orchestrator ever drove it.
    """
    subject = f"#{issue_number}"
    if not github_issues.issue_is_closed(issue):
        return (Retention(RetentionReason.ISSUE_OPEN, subject),)
    members = _workflow_members(issue)
    if not members:
        return (Retention(RetentionReason.NO_WORKFLOW_LABEL, subject),)
    if len(members) > 1:
        return (Retention(
            RetentionReason.AMBIGUOUS_WORKFLOW_LABEL,
            ", ".join(sorted(members)),
        ),)
    state_label = next(iter(members))
    if state_label not in TERMINAL_LABELS:
        return (Retention(
            RetentionReason.NON_TERMINAL_LABEL, str(state_label),
        ),)
    return ()


def _recorded_pull_request(
    gh: GitHubClient, state: PinnedState,
) -> tuple[Retention, ...]:
    """Whether the pull request the pinned state names is still open.

    The claim a branch lookup can miss, since an issue
    that ended on a branch the current layout does not derive, or on one a
    human has since renamed, still records its pull request number here.

    A recorded value `int` refuses is read as a lookup that failed rather
    than as no pull request at all, which is what the conversion sitting
    inside the boundary is for.
    """
    recorded = state.get(_pinned_keys.PR_NUMBER)
    if recorded is None:
        return ()
    try:
        recorded_state = gh.pr_state(gh.get_pr(int(recorded)))
    except Exception:
        log.warning(
            "the recorded pull request %r could not be read while "
            "classifying artifacts", recorded, exc_info=True,
        )
        return (Retention(
            RetentionReason.PULL_REQUEST_UNREADABLE, f"#{recorded}",
        ),)
    if recorded_state == _OPEN_PULL_REQUEST:
        return (Retention(
            RetentionReason.OPEN_PULL_REQUEST, f"#{recorded}",
        ),)
    return ()


def _open_pull_request_retentions(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    branches: tuple[str, ...],
    state: PinnedState,
) -> tuple[Retention, ...]:
    """What open pull requests, and lookups that failed, keep this issue's artifacts.

    A branch lookup finds one the recorded number does not name: a pull request
    opened by a human, or by a superseded run.

    The current-layout name is added whether or not the host still has it: a
    candidate found by its checkout alone still has a branch a pull request
    can stand on. And the branch the pinned state names is added on top, as
    the record spells it, since a record can name one that derivation does not
    produce. It can only keep a candidate, never clear one.

    Every failed lookup is its own retention rather than a skipped branch: an
    unanswered question about one branch says nothing about the others.
    """
    asked = set(branches) | {_naming._branch_name(spec, issue_number)}
    pinned = state.get(_pinned_keys.BRANCH)
    if isinstance(pinned, str) and pinned:
        asked.add(pinned)
    retentions = _recorded_pull_request(gh, state)
    for branch in sorted(asked):
        try:
            open_pull_request = gh.find_open_pr(branch=branch)
        except Exception:
            log.warning(
                "the open pull requests on %r could not be listed while "
                "classifying artifacts", branch, exc_info=True,
            )
            retentions += (Retention(
                RetentionReason.PULL_REQUEST_UNREADABLE, branch,
            ),)
            continue
        if open_pull_request is not None:
            retentions += (Retention(
                RetentionReason.OPEN_PULL_REQUEST, branch,
            ),)
    return retentions
