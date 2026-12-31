# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The publication a body edit's resume owes, recorded with the report it returned.

While any report is unbound no round's count drops the record, and this stage neither
publishes a recovered head other than the commit it names nor binds a report to one.
Which write carries it, what it licenses, and what it is no evidence of, is in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

from orchestrator import config
from orchestrator.agents.models import AgentResult
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    report_delivery as _report_delivery,
    report_delivery_state as _delivery_state,
)
from orchestrator.workflow.stages.conflicts import models as _models, state as _state
from orchestrator.workflow.stages.implementing.captured_report import parks_beside_the_capture

_ANOTHER_HEAD_PARK = (
    "{mentions} the developer report this issue saved for PR #{pr} describes "
    "commit `{candidate}`, and what would go out with it now is `{head}`. "
    "Nothing was pushed and the report was not bound: settled now, it would "
    "reach a reviewer as the account of a commit it never described. Reply and "
    "the orchestrator resumes the session; the report it writes then describes "
    "the branch as it stands and is published with it."
)

_UNREAD_HEAD_PARK = (
    "{mentions} nothing could read the commit the resumed session left on "
    "this issue's worktree, so the developer report it returned was not "
    "recorded and nothing was pushed: a report goes out only about a head "
    "this workflow read, and an unread one could be any commit the checkout "
    "carries by the time it is bound. Repair the checkout and reply, and the "
    "orchestrator resumes the session; the report it writes then describes "
    "the branch as it stands and is published with it."
)


def _stages_the_candidate(
    state: PinnedState, lease: str, candidate: str, pr_number,
) -> None:
    """Stage the publication a resume owes.

    Nothing for an end that will not read, or a candidate that is the lease.
    """
    number = _pinned_values.as_identity(pr_number)
    if not (number and _commit(lease) and _commit(candidate)) or lease == candidate:
        return
    state.set(_state._RESUME_FROM_SHA, lease)
    state.set(_state._RESUME_TO_SHA, candidate)
    state.set(_state._RESUME_PR_NUMBER, number)


def _saved_by_a_report_alone(
    state: PinnedState, lease: str, candidate: str, pr_number,
) -> tuple[tuple[str, object], ...]:
    """The record a run that left the checkout on `lease` writes, as `HandedRun.retires` pairs.

    `lease`, which nothing here compares with the pull request's head, as both the head replaced and the
    commit sent, over whatever an earlier resume recorded. Written by the
    guarded commit that saves the run's report -- or by the park that holds a
    report owed in its place, which marks the work undescribed -- and by
    nothing else, so an `ACK:` or a question that saves no report leaves the
    record standing beside the earlier report it is about. A pull request
    number that is no identity retires an earlier record and names nothing, and only
    a record this comment carries, so a comment with none is left without
    empty fields.
    """
    if not _commit(lease) or lease != candidate:
        return ()
    number = _pinned_values.as_identity(pr_number)
    if number:
        return (
            (_state._RESUME_FROM_SHA, lease),
            (_state._RESUME_TO_SHA, lease),
            (_state._RESUME_PR_NUMBER, number),
        )
    carried = [key for key in _state._RESUME_KEYS if state.get(key) is not None]
    return tuple((key, None) for key in carried)


def _read_candidate(state: PinnedState) -> tuple[str, str, int] | None:
    """The head replaced, the commit sent, and the pull request, or None where any will not read."""
    number = _pinned_values.as_identity(state.get(_state._RESUME_PR_NUMBER))
    lease = state.get(_state._RESUME_FROM_SHA)
    candidate = state.get(_state._RESUME_TO_SHA)
    if not (number and _commit(lease) and _commit(candidate)):
        return None
    return lease, candidate, number


def _refuses_another_head(ctx: _models._ConflictContext, head: str) -> bool:
    """Park where a saved report would go out with a head other than its own; True where it parked.

    `head` is what is about to be published, or bound: the commit a recovered
    push would send, or the one the code-publication receipt names. Only while
    a report is still unbound -- once bound
    or settled, it is about the head it was bound to whatever this stage
    publishes next. The record is left exactly as it stands.
    """
    recorded = _read_candidate(ctx.state)
    if recorded is None or recorded[1] == head:
        return False
    if not _delivery_state.carries_delivered_report(ctx.state):
        return False
    _report_delivery.parks_an_undeliverable_report(
        ctx.gh, ctx.issue, ctx.state, _ANOTHER_HEAD_PARK.format(
            mentions=config.HITL_MENTIONS, pr=recorded[2],
            candidate=recorded[1], head=head or "an unreadable head",
        ),
    )
    return True


def _refuses_an_unread_head(ctx: _models._ConflictContext, head: str, agent_result: AgentResult) -> bool:
    """Park a report whose run left a head nobody could read; True where it parked or held.

    `head` is the commit the run's own pending capture names, or with none what
    the checkout read as behind the run (`resume_reports._disposes`). Unread, nothing
    can say which commit the report is about, so nothing is recorded and nothing
    pushed. The run's work is marked undescribed.

    A capture still pending here is kept and the tick held
    (`captured_report.parks_beside_the_capture`).
    """
    if _commit(head):
        return False
    if not parks_beside_the_capture(ctx.gh, ctx.issue, ctx.state, agent_result, unread=True):
        return True
    ctx.state.set(_report_delivery.UNREPORTED_WORK, True)
    _report_delivery.parks_an_undeliverable_report(
        ctx.gh, ctx.issue, ctx.state, _UNREAD_HEAD_PARK.format(mentions=config.HITL_MENTIONS),
    )
    return True


def _forgets_the_candidate(state: PinnedState) -> None:
    """Drop the record, staged for the write that counts the round, where no report is unbound.

    One still unbound keeps it, for `_refuses_another_head`, whichever report
    that is: a record dropped from under a newer report would let the next
    recovered push carry that report onto whatever the checkout gained. A
    comment carrying none is left alone.
    """
    if _delivery_state.carries_delivered_report(state):
        return
    for key in _state._RESUME_KEYS:
        if state.get(key) is not None:
            state.set(key, None)


def _commit(recorded) -> bool:
    """Whether one recorded end is a whole object id and not an abbreviation."""
    return _formats.is_hex_of(recorded, _formats.COMMIT_LENGTHS)
