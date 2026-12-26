# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read frozen late-run records and recover their adjudication and resume identity.

Stored children pass the rules a fresh split reply is held to -- the shared
manifest validation, every child's stated `depends_on` list included, and a
declared budget on every slice -- or read back as no manifest. Stored agent
specs stay locked, read through the reader every role's lock shares
(`engine/locked_session.py`); a stored rationale reads back only where it is
one a `single` or `split` could have recorded, and a session resumes only
against the same candidate generation.
"""
from __future__ import annotations

from dataclasses import replace

from orchestrator.github import pinned_state as _pinned_state
from orchestrator.typed_values import (
    pinned_formats as _formats,
    pinned_text as _pinned_text,
    pinned_values as _pinned_values,
)
from orchestrator.workflow.engine import locked_session as _locked_session
from orchestrator.workflow.late_split import events as _events, models as _late_models
from orchestrator.workflow.stages.decomposition import (
    late_budget as _budget,
    validation as _split_validation,
)
from orchestrator.workflow.stages.decomposition.late_result_models import (
    _DECOMPOSER_ROLE,
    _RATIONALE_VERDICTS,
    MAX_RATIONALE,
    _LateAdjudication,
    _LateRun,
)

_LATE_AGENT_ROLE = "late_agent_role"
_LATE_AGENT = "late_agent"
_LATE_SESSION_ID = "late_session_id"
_LATE_RUN_CYCLE_ID = "late_run_cycle_id"
_LATE_SOURCE_SHA = "late_source_sha"
_LATE_RUN_GENERATION = "late_run_generation"
_LATE_RESULT_VERDICT = "late_result_verdict"
_LATE_RESULT_CATEGORY = "late_result_category"
_LATE_RESULT_QUESTION = "late_result_question"
_LATE_RESULT_SPLIT_BLOCKER = "late_result_split_blocker"
_LATE_RESULT_CHILDREN = "late_result_children"
_LATE_RESULT_RATIONALE = "late_result_rationale"


def _read_late_run(state: _pinned_state.PinnedState) -> _LateRun:
    """Return the late run this issue is locked to, defaults where unset.

    Every field but the agent command and the child manifest is read through
    the shared defensive pinned readers in the `typed_values` package: a
    hand-edited or older value that cannot be typed reads back absent, so a
    damaged `late_result_verdict` leaves the run looking unanswered -- which
    costs one more adjudication -- rather than publishing on a verdict nobody
    recorded.
    """
    locked = _locked_spec(state)
    verdict = _pinned_values.as_member(
        _late_models.LateVerdict, state.get(_LATE_RESULT_VERDICT),
    )
    return _LateRun(
        role=_pinned_text.as_text(
            state.get(_LATE_AGENT_ROLE),
        ) or _DECOMPOSER_ROLE,
        session_id=_pinned_text.as_text(state.get(_LATE_SESSION_ID)),
        cycle_id=_pinned_values.as_identity(state.get(_LATE_RUN_CYCLE_ID)) or 0,
        source_sha=_formats.as_hex(
            state.get(_LATE_SOURCE_SHA), _formats.COMMIT_LENGTHS,
        ) or "",
        generation=_pinned_values.as_count(state.get(_LATE_RUN_GENERATION)) or 0,
        verdict=verdict,
        category=_pinned_values.as_member(
            _events.LateVerdictCategory, state.get(_LATE_RESULT_CATEGORY),
        ),
        question=_pinned_text.as_text(state.get(_LATE_RESULT_QUESTION)) or "",
        split_blocker=_pinned_text.as_text(
            state.get(_LATE_RESULT_SPLIT_BLOCKER),
        ) or "",
        children=_recorded_children(state),
        rationale=_recorded_rationale(state, verdict),
        spec=locked.spec,
        backend=locked.backend,
        extra_args=locked.extra_args,
    )


def _recorded_rationale(
    state: _pinned_state.PinnedState,
    verdict: _late_models.LateVerdict | None,
) -> str:
    """Return the rationale a `single` or `split` recorded, or nothing.

    Read as absent rather than refused, and nothing is rewritten on the way.
    """
    if verdict not in _RATIONALE_VERDICTS:
        return ""
    recorded = _pinned_text.as_text(state.get(_LATE_RESULT_RATIONALE)) or ""
    if not recorded.strip() or len(recorded) > MAX_RATIONALE:
        return ""
    return recorded


def _recorded_children(state: _pinned_state.PinnedState) -> tuple[dict, ...]:
    """Return the recorded child manifest, or nothing if it is not one.

    Held to the rules the reply was: the child cap, the shape of each child,
    a stated `depends_on` list on every one of them, the acyclicity of the
    graph they declare, and a declared budget on every slice. The ceiling a
    fresh reply is held under is not asked again.
    """
    recorded = state.get(_LATE_RESULT_CHILDREN)
    if not isinstance(recorded, list) or not recorded:
        return ()
    if _split_validation._split_manifest_error({"children": recorded}):
        return ()
    if _budget._estimates_error(tuple(recorded), None):
        return ()
    return tuple(recorded)


# The late adjudication's own command pin, a fourth independent lock. Read
# through the late domain's defensive rule: a pinned command that is not a
# string reads as no pin, so the run falls through to the configured agent.
# No session id is answered here -- `late_session_id` is read beside the rest
# of the late run, held to the generation it ran against.
_LATE_PINS = _locked_session.SessionPins(
    agent_key=_LATE_AGENT, text_command_only=True,
)


def _locked_spec(state: _pinned_state.PinnedState) -> _locked_session.LockedSession:
    """Return the agent command a late run is locked to, or the configured one, with no session id."""
    return _locked_session.read_locked_session(
        state, _LATE_PINS, _locked_session.configured_decomposer(),
    )


def _recovered_adjudication(run: _LateRun) -> _LateAdjudication:
    """Rebuild the adjudication a recorded outcome stands for.

    Everything a caller acts on comes back: the verdict, the category, the
    question to announce, the explanation a `single` gave for not splitting,
    and the manifest to create children from. The rationale a `single` or a
    `split` argued with comes back beside them, as the bounded text the record
    kept rather than the reply the agent sent.

    Asked only of a record that answers; one with no rationale is rebuilt
    with none.
    """
    return _LateAdjudication(
        verdict=run.verdict,
        category=run.category,
        rationale=run.rationale,
        question=run.question,
        split_blocker=run.split_blocker,
        children=run.children,
    )


def _spawn_record_for(
    state: _pinned_state.PinnedState,
    generation: _late_models.LateGeneration,
    *,
    resuming: bool = False,
) -> _LateRun:
    """The record a run over this generation would be started under.

    One definition, because two callers have to agree on it exactly: the hold
    measures whether the comment could still hold this beside a preserved
    pull-request body, and the spawn writes it. A locked spec is an operator's
    command line and is not bounded by anything here, so measuring anything
    other than the real one would be measuring the wrong write.

    `resuming` keeps the pinned session only where the record says it ran
    against THIS cycle, generation, and commit; otherwise the session id goes
    with the record it belonged to.
    """
    recorded = _read_late_run(state)
    continues = resuming and recorded.ran_against(generation)
    return replace(
        recorded,
        cycle_id=generation.cycle_id,
        source_sha=generation.candidate_sha,
        generation=generation.generation,
        session_id=recorded.session_id if continues else None,
    )
