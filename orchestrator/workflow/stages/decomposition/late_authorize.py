# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Consume trusted oversized-candidate decisions and record their publication terms.

The command must name the parked candidate and answer its recorded single
verdict. Refusals retain their comment marker and consume only the reading
that supplied the decision. A recorded authorization and an answered refusal
consume the reading through `late_park_state`, so the stage an authorized
publication hands the issue to inherits the requirements baseline of that
reading and nothing newer. An authorization whose contribution cannot be
fingerprinted consumes nothing and leaves the park as it stands. What
the command proves and licenses is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("Authorizing one
oversized candidate to publish").
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.typed_values import pinned_formats as _formats
from orchestrator.workflow.engine import comments as _comments
from orchestrator.workflow.late_split import overrides as _overrides
from orchestrator.workflow.late_split.models import LateVerdict
from orchestrator.workflow.stages.decomposition import (
    late_authorization_proof as _late_authorization_proof,
    late_content_models as _late_content_models,
    late_park_state as _late_park_state,
    late_parks as _late_parks,
    late_revision as _late_revision,
    late_run_reading as _late_run_reading,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.decomposition.late_result_models import _LateDisposition

log = logging.getLogger("orchestrator.workflow")

# What the two refusals below both end on. A human whose command this park
# could not act on is owed the command that would have worked, spelled against
# the candidate actually waiting -- so it is written once and shared, rather
# than twice with a chance of drifting apart.
_HOW_TO_DECIDE = (
    "Post `/orchestrator authorize-oversized {candidate}` as the entire "
    "comment to publish it as it stands, or reply with the change to make "
    "and the developer is resumed against it."
)

# Stamped on the answer one refused reply earns, and scoped to the reading it
# was written for.
_REFUSED_MARKER = (
    "<!--orchestrator-authorize-oversized-refused"
    ":issue={issue}:read={read}-->"
)

_WRONG_CANDIDATE = (
    "{mentions} that authorization names a commit this issue is not waiting "
    "on, so nothing was published and nothing was recorded. The candidate "
    "parked for a decision is `{candidate}`. " + _HOW_TO_DECIDE
)

_NO_RECORDED_VERDICT = (
    "{mentions} that authorization arrived over an adjudication this issue "
    "can no longer show: nothing on the record says `{candidate}` was read as "
    "one change, so there is no verdict to publish on and nothing was "
    "recorded. The commit, its worktree and any pull request it stands under "
    "are exactly as they were, and the candidate goes back to be adjudicated "
    "again -- this issue stops for whatever that answers rather than for a "
    "decision nothing can show you the grounds for."
)

_CONTINUE_REFUSED = (
    "{mentions} `/orchestrator continue` is not a decision to publish an "
    "oversized change unsplit, so this issue is still parked on one. "
    + _HOW_TO_DECIDE
)


def _answered_single(
    context: _LateContext, signal: _late_content_models._LateContentSignal,
) -> _late_content_models._LateContentSettlement:
    """What a reply to a parked unsplittable candidate is worth.

    Guidance outranks an authorization in the same batch, and deliberately.
    The two say opposite things -- one that the change publishes as it is, the
    other that it has to be different -- and the safe reading of a human who
    wrote both is the one that publishes nothing: the developer is resumed,
    and the candidate is re-frozen and re-measured. An operator who meant the
    authorization says it on its
    own, which is the only shape it is ever read from anyway.

    Guidance the park's notice WITHHELD outranks an authorization the same
    way.

    A reply that is none of the three leaves the park exactly where it is.
    """
    if signal.guidance or (signal.withheld and signal.authorization is not None):
        return _late_revision._revise_from_guidance(context, signal)
    if signal.authorization is not None:
        return _authorized(context, signal, signal.authorization)
    if signal.bare_continue:
        return _refused(
            context, signal, _CONTINUE_REFUSED.format(
                mentions=config.HITL_MENTIONS,
                candidate=context.generation.candidate_sha,
            ),
        )
    return _late_content_models._LateContentSettlement()


def _authorized(
    context: _LateContext,
    signal: _late_content_models._LateContentSignal,
    authorization: _late_content_models._LateAuthorization,
) -> _late_content_models._LateContentSettlement:
    """Record what an operator authorized this candidate to publish on.

    Nothing is published here. The record, the park coming down, and the
    reply being consumed ride one write.
    """
    generation = context.generation
    if not _names_the_candidate(authorization, generation):
        return _refused(context, signal, _WRONG_CANDIDATE.format(
            mentions=config.HITL_MENTIONS,
            candidate=generation.candidate_sha,
        ))
    if not _answered_by_the_record(context, generation):
        return _refused(
            context,
            signal,
            _NO_RECORDED_VERDICT.format(
                mentions=config.HITL_MENTIONS,
                candidate=generation.candidate_sha,
            ),
            still_waiting=False,
        )
    contribution = _late_authorization_proof._proved_contribution(context)
    if contribution is None:
        return _late_content_models._LateContentSettlement()
    log.info(
        "issue=#%d had its oversized candidate %s authorized to publish "
        "unsplit by a trusted operator in comment %d; recording the terms "
        "and settling the verdict already on the record",
        context.issue.number,
        context.generation.candidate_sha,
        authorization.comment_id,
    )
    _overrides.record_publication_override(
        context.state,
        _overrides.LateOversizedPublication(
            candidate_sha=contribution.candidate_sha,
            base_sha=contribution.base_sha,
            fingerprint=contribution.digest,
            additions=context.generation.additions,
            threshold=context.generation.threshold,
            comment_id=authorization.comment_id,
        ),
    )
    _late_parks._answer_park(context)
    _late_park_state._consume_reading(context, signal)
    _late_park_state._persist(context)
    return _late_content_models._LateContentSettlement(persisted=True)


def _names_the_candidate(
    authorization: _late_content_models._LateAuthorization, generation,
) -> bool:
    """Whether the commit this command names is the one parked.

    Asked against the record as it stands NOW rather than against anything the
    command carried. A commit an operator copied out of a notice about an
    earlier candidate is the ordinary way this fails: the developer was
    resumed, the work was re-frozen, and the sentence they were replying to is
    about a commit no longer under adjudication.

    Held to being a whole object id on the way in, so an abbreviation answers
    False rather than being compared as a prefix.
    """
    return _formats.as_hex(
        authorization.candidate_sha, _formats.COMMIT_LENGTHS,
    ) == generation.candidate_sha


def _answered_by_the_record(context: _LateContext, generation) -> bool:
    """Whether the answer this command would publish is still on the record."""
    recorded = _late_run_reading._read_late_run(context.state)
    return recorded.verdict == LateVerdict.SINGLE and recorded.answers(
        generation,
    )


def _refused(
    context: _LateContext,
    signal: _late_content_models._LateContentSignal,
    said: str,
    *,
    still_waiting: bool = True,
) -> _late_content_models._LateContentSettlement:
    """Say why this reply changed nothing, and leave the issue where it goes.

    Said at most once per reply, under a receipt scoped to the reading it
    answers, and the reply is consumed on the way out.

    `still_waiting` is whether the park this answered is still what the issue
    is stopped for. A command naming another commit and a bare continue both
    leave it standing: the same decision is owed, and the notice above this
    sentence still says what it is. An authorization over an adjudication the
    record cannot show does NOT: the park comes down with the answer, and the
    tick carries on to the adjudication this sentence promises.
    """
    marker = _REFUSED_MARKER.format(
        issue=context.issue.number,
        read=signal.fingerprint.comment_watermark_id,
    )
    answered = _comments.said_under(
        context.gh, context.issue, marker, thread=context.issue.get_comments(),
    )
    if answered is None:
        _comments._post_issue_comment(
            context.gh, context.issue, context.state, f"{said}\n\n{marker}",
        )
    if not still_waiting:
        _late_parks._answer_park(context)
    _late_park_state._consume_reading(context, signal)
    _late_park_state._persist(context)
    return _late_content_models._LateContentSettlement(
        disposition=_LateDisposition.PARKED if still_waiting else None,
        persisted=True,
    )
