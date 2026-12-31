# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the recorded plan PR carries, and where that leaves the branch.

Neither may be answered from memory: from the publication on, the humans have
that design on a pull request -- they can
correct the Markdown on it, or merge the base into its branch to make it
mergeable -- and a head they moved is something no record here can report.

The second reading may have to move the ref before it can answer. Where the
developer starts is where the branch REALLY ends up, never where the anchoring
meant to put it, so the checkout is brought forward first and what comes back
is what gets recorded.

What rests on both is in `docs/state-machine.md#_handle_discussion-label-discussion`.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import (
    anchoring as _anchoring,
    creation as _worktree_creation,
    naming as _naming,
)
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.stages.discussion.state import (
    _ROUND_SHA,
    _plan_published,
)

log = logging.getLogger("orchestrator.workflow")

# What `pr_state` calls a pull request whose head landed on the base branch.
_MERGED_PR_STATE = "merged"


@dataclass(frozen=True)
class _ReviewedPlan:
    """What GitHub says this issue's plan PR is, right now.

    `head` is the commit it carries -- the design as its reviewers left it --
    and `merged` says that design landed.

    An issue with no published plan carries neither.
    """

    head: str = ""
    merged: bool = False


@dataclass(frozen=True)
class _HandoffTip:
    """The tip a relabel hands over, or that it cannot be handed over yet.

    `pending` is the second one, and it is not a tip at all: the branch could not
    be moved, so there is nothing this stage may record and nothing it may run.
    """

    sha: str | None = None
    pending: bool = False


def _reviewed_plan(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> _ReviewedPlan | None:
    """Read the plan PR this issue records, or answer that it could not be.

    A PR with no readable head is the same answer as a PR that could not be
    fetched. Both mean nothing was established, which is not what an issue with
    no plan PR at all reports.
    """
    if not _plan_published(state):
        return _ReviewedPlan()
    return _read_plan_pr(gh, issue, state.get(_pinned_keys.PR_NUMBER))


def _read_plan_pr(
    gh: GitHubClient, issue: Issue, pr_number,
) -> _ReviewedPlan | None:
    """Ask GitHub what one recorded plan PR is on, and whether it landed.

    Asked by number alone: an accepted handoff has retired the path record
    `_plan_published` reads.
    """
    try:
        plan_pr = gh.get_pr(int(pr_number))
    except Exception:
        log.exception(
            "issue=#%s could not fetch plan PR #%s while accepting the "
            "relabel; deferring the tick", issue.number, pr_number,
        )
        return None
    head = getattr(plan_pr.head, "sha", None)
    if not head:
        return None
    return _ReviewedPlan(
        head=head, merged=gh.pr_state(plan_pr) == _MERGED_PR_STATE,
    )


def _inherited_tip(
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    reviewed: _ReviewedPlan,
) -> _HandoffTip:
    """The tip the developer starts from, once the branch is where it belongs.

    The round anchor is the answer on every issue without a plan PR, and on one
    whose PR is still on that commit. A PR the humans moved is answered by the head
    they left, and one that MERGED by the base, even where the anchor matches.

    Those two move the branch, and what comes back is the commit the move was
    made onto. A move that established neither is pending, never the anchor.
    """
    anchor = state.get(_ROUND_SHA)
    if not reviewed.head:
        return _HandoffTip(sha=anchor)
    onto = "" if reviewed.merged else reviewed.head
    if onto and onto == str(anchor or ""):
        return _HandoffTip(sha=anchor)
    # Proven the issue's own ahead of the fetch; the move proves it again at
    # its reset (`anchoring._move_branch_onto`).
    _worktree_creation._retained_checkout(spec, issue.number)
    anchored = _anchoring._anchor_pr_worktree(
        spec,
        issue.number,
        branch=_naming._resolve_branch_name(state, spec, issue.number),
        head_sha=onto,
    )
    if anchored is None:
        log.warning(
            "issue=#%s holding the plan handoff: the checkout could not be "
            "put on %s", issue.number, onto or "the base branch",
        )
        return _HandoffTip(pending=True)
    return _HandoffTip(sha=anchored)
