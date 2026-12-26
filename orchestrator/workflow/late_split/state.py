# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The round trip one late generation takes through the pinned comment.

The durable operations over the `late_*` group and nothing else: what a record
reads back as, what a write leaves behind, and what a clear drops.

Keys outside this domain are not read or written: the pinned comment is shared
with every other stage, and a late write is only ever about its own fields.
The one key this owner touches that is not the generation's own is the
retirement correlation a write with an IDENTITY supersedes, spelled on the
`endings` owner beside this one. Two late keys are also staged on their own
rather than through a whole write: `late_spends`, and the auto-rebase replay a
generation takes over, so the takeover leaves every field it was proved
against as written.

The group's fields, and what each reads back as, are in
`docs/state-machine.md#pinned-state` ("Late generation state").
"""
from __future__ import annotations

from orchestrator.git.measurement.models import MeasurementFailure
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import (
    pinned_formats as _formats,
    pinned_text as _pinned_text,
    pinned_values as _pinned_values,
)
from orchestrator.workflow.late_split import (
    encoding as _encoding,
    endings as _endings,
    keys as _keys,
    ledgers as _ledgers,
    restart as _restart,
    spends as _spends,
)
from orchestrator.workflow.late_split.models import LateGeneration, as_depth
from orchestrator.workflow.late_split.phases import LatePhase
from orchestrator.workflow.late_split.publication import PublicationContext
from orchestrator.workflow.state import WorkflowLabel


def read_late_generation(state: PinnedState) -> LateGeneration:
    """Return the late generation a pinned comment records.

    An issue with no late fields reads back as the record's defaults, which
    `LateGeneration.is_present` answers False on -- the one reading that keeps
    a legacy issue out of every late decision without a migration.

    A scalar its field's own reader refuses reads back absent, and an
    unreadable lineage depth as unknown rather than as the root's 0. An
    obligation ledger that cannot be read whole is kept verbatim beside its
    typed projection (`ledgers`) rather than read as empty.
    """
    return LateGeneration(
        cycle_id=_pinned_values.as_identity(state.get(_keys.CYCLE_ID)) or 0,
        generation=_pinned_values.as_count(state.get(_keys.GENERATION)) or 0,
        root_issue=_pinned_values.as_identity(state.get(_keys.ROOT_ISSUE)) or 0,
        current_issue=_pinned_values.as_identity(
            state.get(_keys.CURRENT_ISSUE),
        ) or 0,
        lineage_depth=as_depth(state.get(_keys.LINEAGE_DEPTH)),
        scope=_pinned_text.as_text(state.get(_keys.SCOPE)) or "",
        candidate_sha=_formats.as_hex(
            state.get(_keys.CANDIDATE_SHA), _formats.COMMIT_LENGTHS,
        ) or "",
        base_sha=_formats.as_hex(
            state.get(_keys.BASE_SHA), _formats.COMMIT_LENGTHS,
        ) or "",
        threshold=_pinned_values.as_count(state.get(_keys.THRESHOLD)),
        additions=_pinned_values.as_count(state.get(_keys.ADDITIONS)),
        measurement_miss_count=_pinned_values.as_count(
            state.get(_keys.MEASUREMENT_MISS_COUNT),
        ) or 0,
        measurement_failure=_pinned_values.as_member(
            MeasurementFailure, state.get(_keys.MEASUREMENT_FAILURE),
        ),
        phase=_pinned_values.as_member(LatePhase, state.get(_keys.PHASE)),
        title_body_hash=_formats.as_hex(
            state.get(_keys.TITLE_BODY_HASH), _formats.DIGEST_LENGTHS,
        ),
        comment_hash=_formats.as_hex(
            state.get(_keys.COMMENT_HASH), _formats.DIGEST_LENGTHS,
        ),
        comment_watermark_id=_pinned_values.as_identity(
            state.get(_keys.COMMENT_WATERMARK_ID),
        ),
        baseline_bounded=_pinned_values.as_flag(state.get(_keys.BASELINE_BOUNDED)),
        plan_pr_number=_pinned_values.as_identity(state.get(_keys.PLAN_PR_NUMBER)),
        plan_pr_head=_formats.as_hex(
            state.get(_keys.PLAN_PR_HEAD), _formats.COMMIT_LENGTHS,
        ) or "",
        plan_pr_body=_pinned_text.as_text(state.get(_keys.PLAN_PR_BODY)),
        publication=PublicationContext(
            post_publication=_pinned_values.as_flag(state.get(_keys.POST_PUBLICATION)),
            source_stage=_pinned_values.as_member(
                WorkflowLabel, state.get(_keys.SOURCE_STAGE),
            ),
            published_pr_number=_pinned_values.as_identity(
                state.get(_keys.PUBLISHED_PR_NUMBER),
            ),
            published_sha=_formats.as_hex(
                state.get(_keys.PUBLISHED_SHA), _formats.COMMIT_LENGTHS,
            ) or "",
            replay_sha=_formats.as_hex(
                state.get(_keys.AUTO_REBASE_REPLAY_SHA), _formats.COMMIT_LENGTHS,
            ) or "",
        ),
        obligations=_ledgers.read_obligations(
            state.get(_keys.RESOURCES), state.get(_keys.CONSUMERS),
        ),
        split_children=_ledgers.read_register(state.get(_keys.SPLIT_CHILDREN)),
        links_announced=_pinned_values.as_flag(state.get(_keys.LINKS_ANNOUNCED)),
        owed_replies=_ledgers.read_register(state.get(_keys.OWED_REPLIES)),
        owner_check_pending=_pinned_values.as_flag(
            state.get(_keys.OWNER_CHECK_PENDING),
        ),
        cancelled=_pinned_values.as_flag(state.get(_keys.CANCELLED)),
        cancelled_at=_pinned_text.as_text(state.get(_keys.CANCELLED_AT)),
        cancelled_phase=_pinned_values.as_member(
            LatePhase, state.get(_keys.CANCELLED_PHASE),
        ),
        restart_pending=_pinned_values.as_flag(state.get(_keys.RESTART_PENDING)),
        restart_target=_restart.restart_target(
            state.get(_keys.RESTART_TARGET),
        ),
        restart_cycle_id=_pinned_values.as_identity(
            state.get(_keys.RESTART_CYCLE_ID),
        ),
        restart_predecessor=_pinned_values.as_identity(
            state.get(_keys.RESTART_PREDECESSOR),
        ),
    )


def write_late_generation(
    state: PinnedState,
    generation: LateGeneration,
) -> None:
    """Record one late generation, replacing whatever late fields were there.

    Every generation-owned key (`LATE_STATE_KEYS`) is dropped first, so a
    field a caller cleared leaves no stale value behind for the next tick to
    reconcile against.

    With one exception, and it is the retirement correlation's own rule: a
    generation with an IDENTITY supersedes it.
    A write with no identity leaves it exactly as the caller set it,
    which is what makes recording it and clearing late mode one write.
    """
    clear_late_generation(state)
    if generation.is_present:
        _endings.clear_retired_cycle(state)
    for key, written in _encoding.written_fields(generation).items():
        state.set(key, written)


def record_replay_takeover(state: PinnedState, replay_sha: str) -> None:
    """Stage the auto-rebase replay this issue's generation takes over, touching no other late field.

    One key rather than the whole record rewritten from a reading: the
    takeover is proved against the generation as the comment carries it, and
    a rewrite would normalize every field beside it -- the frozen pair and the
    measurement among them -- to what this binary could type. Held to a whole
    commit id like every other late SHA. The caller writes.
    """
    if not _formats.is_hex_of(replay_sha, _formats.COMMIT_LENGTHS):
        raise _formats.InvalidLateValue(
            f"a taken-over replay is not a commit ({type(replay_sha).__name__})",
        )
    state.set(_keys.AUTO_REBASE_REPLAY_SHA, replay_sha)


def clear_late_generation(state: PinnedState) -> None:
    """Drop the generation's own keys, `LATE_STATE_KEYS`, and no other."""
    for key in _keys.LATE_STATE_KEYS:
        state.state_data.pop(key, None)


def read_late_spends(state: PinnedState) -> tuple:
    """The route bookkeeping a hold on this frozen pair still owes.

    All of it or none of it: one member the comment cannot vouch for refuses
    the whole group, and `late_claims` parks on the raw key still being there.

    Empty for every generation frozen by a seam with no bookkeeping behind it,
    which is the whole implementing side: there is no reviewer to have spent a
    round and no stage tail to have been interrupted.
    """
    recorded = state.get(_keys.SPENDS)
    if not isinstance(recorded, list) or not recorded:
        return ()
    if not all(_spends.spendable(pair) for pair in recorded):
        return ()
    return tuple(tuple(pair) for pair in recorded)


def write_late_spends(state: PinnedState, fields: tuple) -> None:
    """Record what a hold on this pair owes, or drop the key where nothing is."""
    if not fields:
        state.state_data.pop(_keys.SPENDS, None)
        return
    state.set(_keys.SPENDS, [[key, spent] for key, spent in fields])
