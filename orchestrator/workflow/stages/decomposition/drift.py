# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a requirements edit resets on an issue that is already `decomposing`.

The edit, the reset, and the retirement of a `ready` reroute's marker ahead of them are step 2 of
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing` ("`_handle_decomposing`").
What a reset leaves of a late split, and what becomes of the children it stops tracking, is in
`docs/state-machine.md#user-content-drift-detection` ("User-content drift detection").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    drift as _engine_drift,
    pinned_commit_models as _commit_models,
    report_commits as _commits,
)
from orchestrator.workflow.late_split import keys as _keys, ledger_encoding as _ledger_encoding, state as _late_state
from orchestrator.workflow.stages.decomposition import (
    ready_notice as _ready_notice,
    ready_readings as _ready_readings,
    replies as _replies,
    session as _session,
    split_receipts as _split_receipts,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

# The retirement of a `ready` reroute's marker, decided on that marker alone.
_RETIRING = _commits.ReportWrite(
    owned=frozenset((_state._READY_REROUTE,)), decided_on=frozenset((_state._READY_REROUTE,)),
)

# What the discarded split wrote beside its register. The seal is a fact
# about that register, the attempt about the receipts its children carry, and
# the rationale about the scope it kept for the parent, so all of them go
# with it: a register called final, a child a recovery would adopt, or
# residual scope a later implementation would read belongs to the split being
# thrown away.
_SPLIT_MARKERS = (
    _pinned_keys.EXPECTED_CHILDREN_COUNT,
    _state._SPLIT_LEDGER_SEALED,
    _state._SPLIT_ATTEMPT,
    _state._SPLIT_RATIONALE,
    _state._UMBRELLA,
)


def _clear_decomposition_manifest(state: PinnedState) -> None:
    """Retire the decomposer session and forget the split and the park, keeping the locked spec and baseline."""
    _session._retire_decomposer_session(state)
    _drop_split(state)
    state.clear_park()


def _drop_split(state: PinnedState) -> None:
    """Forget the recorded split: its register, its graph, and each of `_SPLIT_MARKERS`."""
    state.set(_state._CHILDREN, [])
    state.set("dep_graph", {})
    for marker in _SPLIT_MARKERS:
        state.set(marker, None)


def _retires_ready_reroute(gh: GitHubClient, issue: Issue, state: PinnedState) -> bool:
    """Drop the marker of a reroute `ready` landed, now the label it owed reads `decomposing`; whether the tick goes on.

    No marker is nothing to retire. A thread nobody could read, a hold read ahead of the notice,
    behind it, or behind a retirement that landed, and a retirement GitHub did not confirm each
    stop the tick, the last with the tick's state withheld.
    """
    owed = state.get(_state._READY_REROUTE)
    if owed is None:
        return True
    comments = _ready_readings.thread(gh, issue, state)
    if comments is None or not _ready_notice.says(gh, issue, state, owed, comments):
        return False
    if _ready_readings.held(gh, issue):
        return False
    commit = _commits.ReportCommit(gh, issue, state)
    staged = commit.staging()
    staged.state_data.pop(_state._READY_REROUTE)
    landed = commit.lands(staged, _RETIRING)
    if landed.status is _commit_models.CommitStatus.COMMITTED:
        return not _ready_readings.held(gh, issue)
    state.withheld = True
    log.warning(
        "issue=#%d the retirement of its ready reroute came back %s; holding the tick, with the pinned comment "
        "left as it stands for the next one to read",
        issue.number, (landed.refusal or landed.status).value,
    )
    return False


def _reset_decomposing_on_drift(
    gh: GitHubClient, issue: Issue, state: PinnedState, replies: _replies.DecomposerReplies | None = None,
) -> None:
    """Detect a user-content edit, say so, and stage the reset it asks for, for a later write.

    `replies` is the thread the tick froze (`replies.reads_the_thread`): the edit is measured off
    it, and the reset then records no baseline, leaving that to the fresh run that reads the edit.
    A first baseline is written here either way, so a tick that resumes nothing still keeps it.

    The notice goes out before the reset is written, so a tick that dies between the two re-detects
    the same edit next time rather than throwing a manifest away nobody was told about.
    """
    recorded = state.get(_pinned_keys.USER_CONTENT_HASH)
    if replies is None:
        new_hash = _engine_drift._detect_user_content_change(gh, issue, state)
    else:
        new_hash = _engine_drift._detect_user_content_change(
            gh, issue, state, answered=replies.answered, reading=replies.read,
        )
        if new_hash is None and state.get(_pinned_keys.USER_CONTENT_HASH) != recorded:
            gh.write_pinned_state(issue, state)
    if new_hash is None:
        return
    _comments._post_issue_comment(
        gh, issue, state, _ready_notice.changed(_account_discarded(gh, issue, state)),
    )
    if replies is None:
        state.set(_pinned_keys.USER_CONTENT_HASH, new_hash)
    _clear_decomposition_manifest(state)


def _account_discarded(gh: GitHubClient, issue: Issue, state: PinnedState) -> list:
    """Stage each child the discarded split may have pointed at the snapshot on the consumer ledger.

    Those children are answered. The reset drops `split_attempt`, which is what held the snapshot
    for a replacement the ledger does not name (`late_cleanup_proof`), so every recorded child goes
    onto `late_consumers`, a lost slot included, and so does each `_unrecorded_children` finds. A
    split that recorded no `split_attempt`, an issue no late split charged, and a consumer ledger
    nobody can type each stage nothing, and answer the recorded children alone.
    """
    register = state.get(_state._CHILDREN) or []
    recorded = [number for number in register if _state._names_an_issue(number)]
    generation = _late_state.read_late_generation(state)
    if state.get(_state._SPLIT_ATTEMPT) is None or not generation.is_present:
        return recorded
    if generation.obligations.opaque_consumers is not None:
        return recorded
    discarded = [*recorded, *_unrecorded_children(gh, issue, state, len(recorded))]
    owed = generation.obligations.with_consumers(tuple(discarded))
    state.set(_keys.CONSUMERS, _ledger_encoding.ledger_fields(owed)[_keys.CONSUMERS])
    return discarded


def _unrecorded_children(gh: GitHubClient, issue: Issue, state: PinnedState, recorded: int) -> list[int]:
    """The issues `find_issues_carrying` answers for the slice a crash can leave unrecorded, the register being short.

    Asked only of an attempt of the shape `split_receipts` mints whose register
    has not provably reached its count, since that is the one window such a
    child can exist in.
    """
    attempt = state.get(_state._SPLIT_ATTEMPT)
    expected = state.get(_pinned_keys.EXPECTED_CHILDREN_COUNT)
    if not isinstance(attempt, str) or _split_receipts._ATTEMPT.fullmatch(attempt) is None:
        return []
    if _pinned_values.whole_number(expected) and recorded >= expected:
        return []
    lookup = _split_receipts._LOOKUP.format(issue=issue.number, attempt=attempt, index=recorded)
    return [candidate.number for candidate in gh.find_issues_carrying(lookup)]
