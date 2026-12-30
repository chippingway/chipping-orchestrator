# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The checkpoints one auto-rebase attempt's road makes over the reading its tick last confirmed.

A record of the attempt or its evidence that reads otherwise than the road last
confirmed it stops the road there: nothing is put back, adopted, or repaired, and
the next tick takes up whatever the comment then records. Why no other
orchestrator writer can have moved one, and which steps land or ask here, are in
`docs/state-machine.md#pinned-state` ("The verification-evidence transaction").
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.git.base_sync import attempts as _attempts
from orchestrator.git.base_sync.state import log
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState, last_synced


def _lands_the_checkpoint(
    gh: GitHubClient, issue: Issue, state: PinnedState, step: str, staged: PinnedState | None = None,
) -> bool:
    """Land one step of the road as a checkpoint over the reading `state` last confirmed; whether it landed.

    `staged` is a copy of `state` the step was staged on, which owns every
    field it spells otherwise than `state` does, or None for `state` itself.
    Whatever the tick staged on `state` since that reading rides the write as
    the tick's own, and the write is decided on the attempt and its evidence as
    that reading spells them.

    True only where GitHub confirmed the write, or the comment already read as
    it, and `state` then reads as the comment does: the caller may go on.
    Anything else is logged with nothing more written, and `state` is withheld
    from every whole-state write behind it: a refusal wrote nothing, and an
    answer that was lost may or may not have landed, which only the next
    tick's reading can say. That includes a refusal for room over a comment
    still reading as `state` last confirmed it, which the guarded commit alone
    would leave writable (`report_commits.ReportCommit.withholds`): the caller
    goes no further, so nothing behind it in this tick is owed that room, and a
    step staged on `state` itself is still on it.
    """
    from orchestrator.workflow.engine import pinned_commit_models as _commit_models, report_commits as _commits
    stepped = staged or state
    write = _commits.ReportWrite(owned=_stepped_fields(state, stepped), decided_on=_decided_on())
    landed = _commits.ReportCommit(gh, issue, state).lands(stepped, write)
    if landed.status is _commit_models.CommitStatus.COMMITTED:
        return True
    state.withheld = True
    log.warning(
        "issue=#%d auto-rebase road: the write %s came back %s; going no further, with the pinned comment "
        "left as it stands for the next tick to read",
        issue.number, step, (landed.refusal or landed.status).value,
    )
    return False


def _still_owns_the_attempt(gh: GitHubClient, issue: Issue, state: PinnedState, step: str) -> bool:
    """Whether the comment, read afresh, spells the attempt and its evidence as `state` last confirmed; nothing written.

    Asked ahead of a step whose effect no write can take back. False, logged,
    where the comment would not read as the one `state` was read from, or one
    of those records moved by no write of this road's: `state` is withheld
    from every whole-state write.
    """
    from orchestrator.workflow.engine import pinned_commit as _commit
    guard = _confirmed(state)
    fresh = _commit.reread(gh, issue, guard)
    if isinstance(fresh, PinnedState):
        moved = ", ".join(guard.moved(fresh.state_data))
    else:
        moved = fresh.refusal.value
    if not moved:
        return True
    state.withheld = True
    log.warning(
        "issue=#%d auto-rebase road: holding rather than %s, since the pinned comment does not read as this "
        "road last confirmed it (%s); it is left as it stands for the next tick to read",
        issue.number, step, moved,
    )
    return False


def _confirmed(state: PinnedState):
    """The guard over the reading `state` last confirmed, decided on the attempt and its evidence."""
    from orchestrator.workflow.engine import pinned_commit_models as _commit_models
    reading = state.copied(state_data=last_synced(state))
    return _commit_models.PinnedCommit.capture(reading, prerequisites=_decided_on())


def _decided_on() -> frozenset[str]:
    """The records every checkpoint is decided on: the whole attempt, and the verification evidence it guards."""
    from orchestrator.workflow.engine import verification_records as _evidence
    return frozenset((*_attempts._ATTEMPT_KEYS, *_evidence.EVIDENCE_RECORDS))


def _stepped_fields(state: PinnedState, stepped: PinnedState) -> frozenset[str]:
    """Every field `stepped` spells otherwise than `state`, one that either lacks included."""
    from orchestrator.workflow.engine import pinned_commit_models as _commit_models
    return frozenset(
        field for field in state.state_data.keys() | stepped.state_data.keys()
        if _commit_models.spelled(state.state_data, field) != _commit_models.spelled(stepped.state_data, field)
    )
