# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The effects a settled decision licenses, in the order a crash is safe in.

The second half of the settlement, split from the first so each is one
crash-ordered sequence rather than one long one: what was written before this
owner runs is the DECISION -- the exemption, and the commit a push is still
owed for beside it, in a pinned write whose answer is not checked -- and what
runs here are the effects that decision buys.

The order and its crash windows are in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("Authorizing one
oversized candidate to publish"); the push-to-label window the head proof
recognizes on the published road, in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`
("An authorized settlement publishes, then continues at the stage it came
from"); and the close-latch barriers, the
reinstatement behind the retirement among them, in
`docs/state-machine.md#stage-handlers` ("Closed-owner cleanup sweep").
"""
from __future__ import annotations

import logging

from orchestrator.workflow.engine import (
    comments as _comments,
    retiring_cycles as _retiring_cycles,
)
from orchestrator.workflow.late_split import endings as _endings
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.decomposition import (
    late_notice as _late_notice,
    late_owner as _late_owner,
    late_park_state as _late_park_state,
    late_replay_debt as _late_replay_debt,
    late_run_reading as _late_run_reading,
    late_verdict_push as _late_verdict_push,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.decomposition.late_result_models import _LateDisposition
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# Said by whoever the publication is owed to, which is an operator: a `single`
# on its own parks, so the only road that reaches this sentence is one a human
# authorized. Naming the adjudicator instead would credit the decision to the
# agent that is not allowed to make it -- which is also why the decomposer's
# argument comes AFTER the sentence and under its own name, as what the agent
# said rather than as the grounds the operator decided on.
_ACCEPTED_NOTICE = (
    ":white_check_mark: the committed candidate `{candidate}` was authorized "
    "to publish unsplit by a human operator ({additions} added lines against "
    "a ceiling of {threshold}), so it publishes as it stands. Only that commit "
    "is exempt -- anything committed on top of it is measured again.\n\n"
    "{rationale}"
)

# The decomposer's argument, named as its own and quoted LAST, through the
# rendering a park notice quotes an explanation with (`late_notice`).
_RECORDED_RATIONALE = "Decomposer rationale:\n\n{quoted}"

# What the notice says where the record holds no rationale a reader can use.
# Said rather than left out, so a human can tell an argument nobody recorded
# from a notice that dropped one -- and said only here, so the record keeps
# the absence it has.
_UNRECORDED_RATIONALE = "Decomposer rationale was not recorded."


def _continued(context: _LateContext) -> _LateDisposition | None:
    """Publish where the verdict was measured, then hand the label on."""
    if not _late_verdict_push._pushed_where_it_was_measured(context):
        return _LateDisposition.PARKED
    if not _late_replay_debt._records_the_replay_debt(context):
        return _LateDisposition.PARKED
    stopped = _late_owner._latch_stops(context)
    if stopped is not None:
        return stopped
    _late_verdict_push._proven_before_the_label(context)
    context.gh.set_workflow_label(context.issue, _continues_at(context))
    stopped = _late_owner._latch_stops(context)
    if stopped is not None:
        return stopped
    return _published(context)


def _continues_at(context: _LateContext) -> WorkflowLabel:
    """The state a settled adjudication puts this issue back into.

    The record's own answer where it has one: the stage the gate took the
    issue out of, or `validating` for an auto-rebase replay the generation
    took over.

    `implementing` is the answer for a candidate nothing had published, which
    is the only other kind: there is no other stage it could have come from.
    """
    publication = context.generation.publication
    if not publication.is_complete:
        return WorkflowLabel.IMPLEMENTING
    if publication.replayed_as(context.generation.candidate_sha):
        return WorkflowLabel.VALIDATING
    return publication.source_stage


def _published(context: _LateContext) -> _LateDisposition | None:
    """Say what was decided, and retire the generation that decided it.

    The two ledgers are the only thing carried across. The latch is asked
    between the notice and the retirement, and the retirement write is held
    inside the `retiring_cycles` window with the cycle it drops recorded.
    """
    _comments._post_issue_comment(
        context.gh, context.issue, context.state, _accepted_notice(context),
    )
    live = context.generation
    stopped = _late_owner._latch_stops(context)
    if stopped is not None:
        return stopped
    retiring = _retiring_cycles.retiring(
        context.spec.slug, context.issue.number, live.cycle_id, context.gh.repo_id,
    )
    with retiring.held():
        context.generation = LateGeneration(
            obligations=live.obligations,
        )
        _endings.record_retired_cycle(context.state, live.cycle_id)
        _late_park_state._persist(context)
    return _reinstated(context, live, retiring)


def _accepted_notice(context: _LateContext) -> str:
    """The sentence a settled publication says, with the argument beside it.

    The rationale is read off the record rather than off the answer in hand.

    Where the record holds nothing a reader can use, the notice says so.

    The whole body fits one comment by construction: a quote is held to what
    a delivered notice may give one, which leaves the room this sentence and
    the comment marker appended to it need, and a rationale's own bound sits
    far inside that -- so what reaches the thread is always the fenced quote
    of exactly the recorded text.
    """
    generation = context.generation
    recorded = _late_run_reading._read_late_run(context.state).rationale
    rationale = _UNRECORDED_RATIONALE
    if recorded:
        rationale = _RECORDED_RATIONALE.format(
            quoted=_late_notice._quoted(recorded),
        )
    return _ACCEPTED_NOTICE.format(
        candidate=generation.candidate_sha,
        additions=generation.additions,
        threshold=generation.threshold,
        rationale=rationale,
    )


def _reinstated(
    context: _LateContext,
    live: LateGeneration,
    retiring: _retiring_cycles.RetiringCycle,
) -> _LateDisposition | None:
    """Put back a cycle the retirement write dropped a moment too early.

    Asked OF the window rather than of the latch, and that is what makes it
    unmissable: the window decides what it observed as it closes, under the
    lock that closes it, so there is no interval between the answer and the
    exit for a poll to latch a close and post a receipt in. A barrier that
    read the latch itself would leave exactly one.

    The generation goes back exactly as it was and is cancelled from there;
    the exemption, the notice, and the label handed on are left standing.
    """
    if not retiring.observed:
        return None
    log.warning(
        "repo=%s issue=#%d was observed closed as its accepted candidate was "
        "published; putting cycle %d back on the record so the cancellation "
        "has something to end",
        context.spec.slug, context.issue.number, live.cycle_id,
    )
    context.generation = live
    return _late_owner._latch_stops(context)
