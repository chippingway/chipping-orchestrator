# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Describe failed measurement steps and emit their attributed park events and notices.

Failure descriptions keep the exact operational guidance. A park emits
the generation's failure before recording its wait, tagged with the stage of
the entry the gate call froze, or `implementing` where it froze none.

The measurement failures and their parks are in
`docs/state-machine.md#_handle_implementing-label-workflowimplementing`, and
the events in `docs/observability.md#audit-event-log-event_log_path`
("Late-split records (both sinks)").
"""
from __future__ import annotations

import logging
from types import MappingProxyType

from orchestrator.git.measurement.models import MeasurementFailure
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import reserved_replies as _reserved_replies, state as _dev_state
from orchestrator.workflow.engine import (
    guards as _guards,
)
from orchestrator.workflow.late_split import (
    events as _events,
    models as _late_models,
    telemetry as _telemetry,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
)

log = logging.getLogger("orchestrator.workflow")


# What each step means to the operator who has to clear it, one line apiece.
# The member is what code branches on and what the record and the streams
# carry, and on a thread it says nothing: `candidate_absent` names a host to
# bring a commit to and `diff_unpinnable` names a checkout to clean, and the
# difference between them is the whole of somebody's next move. The lines are
# here rather than beside the vocabulary because they are addressed to the
# human on this issue -- what was refused, and what would change it -- rather
# than to the step that stopped.
_FAILURE_LINES = MappingProxyType({
    MeasurementFailure.BASE_UNREADABLE: (
        "The `git ls-remote` this reading takes against the base branch never "
        "came back with a commit, so there was no base to diff against: a "
        "remote that could not be reached or was throttling the request, or a "
        "token that has expired or cannot see this repository. Three retries "
        "have already been taken quietly, one per tick, and the same pair "
        "goes on being re-read on every tick after this notice -- so a "
        "transport that comes back settles this with no reply at all. The "
        "invocation that failed is logged under `orchestrator.git_plumbing`."
    ),
    MeasurementFailure.BASE_ABSENT: (
        "The remote named the base commit and a fetch did not bring that "
        "object to this host, so there was nothing here to take the diff "
        "against: a base branch rewritten under this clone, an object a prune "
        "took, or a fetch that could not finish. It is retried on the same "
        "quiet bound as `base_unreadable` and re-read on every tick after "
        "this notice, and the fetch is logged under "
        "`orchestrator.git_plumbing`."
    ),
    MeasurementFailure.CANDIDATE_UNREADABLE: (
        "The commit this issue is about does not resolve in the worktree on "
        "this host -- a checkout that was rebuilt, reset, or reaped out from "
        "under the record. Restore the checkout that holds it, or commit the "
        "work again; another reading of the same worktree answers the same "
        "way."
    ),
    MeasurementFailure.CANDIDATE_ABSENT: (
        "The revision resolved to an object id this host cannot read as a "
        "commit -- work made on a host this one is not, or an object a prune "
        "took. The commit has to be here before any reading of it can be "
        "taken."
    ),
    MeasurementFailure.DIFF_UNPINNABLE: (
        "The checkout carries configuration that would decide what counts as "
        "text -- a repository diff driver, or a planted `info/attributes` "
        "file -- and no override this reading takes reaches either, so a "
        "count taken under it could be made to read as a small candidate. "
        "Clear it in the worktree before the pair is measured again."
    ),
    MeasurementFailure.DIFF_FAILED: (
        "`git diff` over the two frozen commits exited non-zero, so no count "
        "came back at all. The invocation and what it wrote are logged under "
        "`orchestrator.git_plumbing`."
    ),
    MeasurementFailure.DIFF_UNREADABLE: (
        "`git diff --numstat` answered with a record this build cannot count, "
        "so no number could be taken from it. The invocation is logged under "
        "`orchestrator.git_plumbing`."
    ),
})

# What the step said for itself, where it said anything. Free text a human
# reads rather than anything to branch on, and scrubbed of the credential by
# the transport long before it reaches here.
_REPORTED_DETAIL = "The step reported: {detail}"


def _described(failure, detail: str) -> str:
    """The line an operator acts on, and what the step said for itself.

    The member's `_FAILURE_LINES` sentence, and the transport's own line
    after it where there is one; why that line is kept is with the events'
    `detail` field, under the module's link above.

    Empty for a member no line covers and no detail beside it, and the detail
    alone for an uncovered member with one, which is what keeps the notice's
    own sentences the contract: a park says what was refused whether or not
    this table has caught up with the vocabulary.
    """
    described = _FAILURE_LINES.get(failure, "")
    if not detail:
        return described
    reported = _REPORTED_DETAIL.format(detail=detail)
    return f"{described} {reported}" if described else reported


def _parked(
    gate: _late_gate_models._Gate,
    generation: _late_models.LateGeneration,
    failure,
    message: str,
    detail: str = "",
) -> bool:
    """Emit the typed failure to both sinks, then hand the issue back."""
    log.error(
        "issue=#%d committed work could not be measured (%s); parking rather "
        "than publishing an unadjudicated candidate",
        gate.issue.number, failure,
    )
    _emit(gate, generation, _events.measurement_failure_event(failure, detail))
    _guards._park_awaiting_human(
        gate.gh, gate.issue, gate.state, message,
        reason=_reserved_replies.PARK_MEASUREMENT_FAILED,
        keep_reason=True,
        bounded=True,
    )
    return True


def _already_parked(gate: _late_gate_models._Gate) -> bool:
    """Whether the park `_parked` takes is already standing on this comment.

    What an announce-once refusal asks before taking it again. It compares
    the park reason alone -- `late_parks._repeats_a_notice` also compares the
    recorded failure -- and reads the pinned state in hand, so it is no proof
    the notice reached the thread, and a park whose write did not land is not
    seen and the next tick announces again.
    """
    return gate.state.get(_pinned_keys.PARK_REASON) == _reserved_replies.PARK_MEASUREMENT_FAILED


def _emit(
    gate: _late_gate_models._Gate,
    generation: _late_models.LateGeneration,
    event: _events.LateEvent,
) -> None:
    """Report one late event under the frozen entry's stage, or `implementing` without one."""
    stage = _dev_state._IMPLEMENTING_STAGE
    if gate.entry is not None:
        stage = gate.entry.stage
    _telemetry.emit_late_event(gate.gh, event, generation, stage=stage)
