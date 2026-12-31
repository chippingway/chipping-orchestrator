# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a report with no code in it has to prove, and what its refusal owes.

A fix round that answers the reviewer in words alone publishes onto a head it
does not push, so that head is the whole of what it stakes, and it is proved
here affirmatively (`_proves_the_published_head`). Why nothing less will do,
and what a round short of it leaves, is in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

from pathlib import Path

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.verification import status as _worktree_status
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    report_commits as _commits,
    report_consumed_values as _consumed,
    report_delivery as _report_delivery,
)
from orchestrator.workflow.stages.implementing import (
    late_publication_state as _late_publication_state,
)
from orchestrator.workflow.stages.validating import (
    models as _models,
    state as _state,
    stranded as _stranded,
)

# Why a report alone is refused over a head nothing could prove. Its own notice
# rather than the engine's: what is missing here is not the report but the
# evidence that the pull request carries the work the report is about.
_UNPROVED_HEAD_PARK = (
    "{mentions} this issue's developer answered the reviewer in its completion "
    "report alone, with no repository change -- and this orchestrator cannot "
    "prove the pull request is standing on the work that report describes. "
    "Either the branch, its remote, or the checkout could not be read, or the "
    "branch is carrying a commit the pull request has not got. Nothing was "
    "published and nothing was recorded: the branch and the pull request are "
    "exactly as they were. A report published onto a head no reviewer will see "
    "is no answer to the review, so the round is held here instead. Reply and "
    "the orchestrator resumes the session; the report it writes then is the "
    "one that gets published, and any commit the branch is carrying goes out "
    "through the ordinary measurement with it."
)


def _proves_the_published_head(
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    worktree: Path,
    tree: _worktree_status._WorktreeStatus,
) -> bool | None:
    """Whether the head a report alone would go onto is proved, affirmatively; None where a reading did not return.

    `tree` is the status the caller read of `worktree`. False is a refusal
    the branch or the record itself gave -- loose work, a branch ahead of its
    remote or behind it, a receipt naming no pull request, another, or another
    commit -- and None one no reading established either way, as
    `stranded._StrandedEvidence.unread` tells them apart.

    Proved is the branch standing exactly where its remote is, and the
    code-publication receipt naming that commit on this pull request.
    """
    if not tree.is_clean:
        return False if tree.readable else None
    evidence = _stranded._stranded_evidence(spec, worktree, state, issue)
    head = evidence.in_sync
    if not head:
        return None if evidence.unread else False
    published = _late_publication_state._published_pull_request(state)
    if not published or published != _late_publication_state._recorded_pull_request(state):
        return False
    return _late_publication_state._published_commit(state) == head


def _parks_the_unproved_head(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    run: _models._DevFixRun,
) -> str:
    """Hold a report whose head nothing could prove, and record the debt.

    The report is not recorded, because a record made here is one the
    reconciliation would have to settle against a commit nobody proved: bound
    to the receipt's head it would describe work the branch may be ahead of,
    and bound to nothing it would never settle at all. The debt goes down
    instead, which is what reads the reply to this park as the answer to the
    report it asked for. The park is the report domain's guarded commit
    (`report_delivery.parks_the_debt`), decided on the road behind it as well
    and retiring what that road retires in the same commit
    (`ReportWrite.behind`).
    """
    state.set(_report_delivery.OWED_REPORT, True)
    state.state_data.update(run.handed.retires)
    _report_delivery.parks_the_debt(
        _commits.ReportCommit(gh, issue, state), state,
        _UNPROVED_HEAD_PARK.format(mentions=config.HITL_MENTIONS),
        run.handed.watermarks,
        parking=_report_delivery.PARKING.behind(run.handed),
    )
    return _state._OUTCOME_PARKED


def _consumes_the_delivered(
    state: PinnedState, run: _models._DevFixRun,
) -> None:
    """Record what this run's prompt delivered, its watermarks forward only."""
    _consumed.advance_consumed(state, run.handed.watermarks)
