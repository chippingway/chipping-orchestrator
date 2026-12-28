# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Request and record an operator's authorization for an adjudicated oversized commit.

The command must name the frozen candidate in full. Its contribution is
fingerprinted again before recording the measured terms and retiring the
park together; unreadable content remains parked and its answer unread.
Wrong-candidate refusals use the same scoped receipt and consumption rules.
The park and its command are in `docs/state-machine.md#pinned-state` ("HITL
park").
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.git.measurement import fingerprint as _fingerprint
from orchestrator.typed_values import pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    guards as _guards,
)
from orchestrator.workflow.late_split import overrides as _overrides
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.implementing import (
    late_command as _command,
    late_consent_state as _consent_state,
    late_gate_models as _late_gate_models,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

# What every notice here ends on, worded on the side of publication the park
# was taken on.
_HOW_TO_DECIDE = (
    "Post `/orchestrator authorize-oversized {candidate}` as the entire "
    "comment -- the whole comment and the commit spelled in full -- to "
    "publish it as it stands, or reply with the change to make and the "
    "developer is resumed against it."
)

_HOW_TO_DECIDE_PUBLISHED = (
    "Post `/orchestrator authorize-oversized {candidate}` as the entire "
    "comment -- the whole comment and the commit spelled in full -- and it "
    "joins the pull request. That command is the only reply this stage reads "
    "while the park stands: nothing else on the issue runs until the commit "
    "is published, so prose here reaches no agent."
)

_WRONG_CANDIDATE = (
    "{mentions} that command does not name the commit this issue is waiting "
    "on -- an abbreviation is refused too, since nothing here ever writes "
    "one -- so nothing was published and nothing was recorded. The candidate "
    "waiting on a decision is `{candidate}`. "
)

_PARK_NOTICE = (
    "{mentions} this issue's committed implementation adds {additions} lines "
    "against a ceiling of {threshold}, and the record that would let it past "
    "names the commit alone. It was written before an operator's own "
    "authorization was required at publication, so nothing here can show who "
    "agreed that `{candidate}` publishes as one change -- and an adjudicator "
    "answering that it should is exactly what the ceiling is there to catch. "
    "Nothing was pushed, nothing was discarded, and nothing on the record was "
    "removed: the commit is still in the worktree and the adjudication that "
    "accepted it is still recorded. "
)


def _authorizes_the_park(
    gate: _late_gate_models._Gate, generation: LateGeneration,
) -> bool:
    """Whether a human has told this oversized candidate to publish as it is.

    The one answer an adjudicated candidate with nobody behind it can get, and
    the whole of what a tick does with it. False is held either way -- the
    park taken or re-taken, a reply answered and consumed, or an
    authorization whose contribution cannot be fingerprinted left unread with
    the park as it stands -- and True is a
    candidate the caller publishes exactly as it publishes one the reading let
    through.
    """
    answer = _command._read_the_park(gate.gh, gate.issue, gate.state)
    if answer is None:
        return not _parked_for_authorization(gate, generation)
    if answer.named != generation.candidate_sha:
        return not _refused(gate, generation, answer)
    return _recorded_authorization(gate, generation, answer)


def _parked_for_authorization(
    gate: _late_gate_models._Gate, generation: LateGeneration,
) -> bool:
    """Hold an adjudicated candidate nobody has authorized, and say so once.

    The COUNT is deliberately not made durable: what stays on
    the comment is the pair the freeze already recorded and nothing else.

    Said once per pair where the park's write lands. The park goes DOWN
    before the sentence goes out, carrying its receipt, in a write whose
    answer is not checked. Where it landed, a notice said and never recorded
    is suppressed by that park, and again by the thread carrying the receipt;
    a park recorded and never announced carries a receipt no comment does, so
    it is announced. Where neither it nor the write after the post lands, the
    next tick finds no park and announces again.

    The exemption, the identity beside it, and the approval that names the
    commit a push is owed for stay exactly as they were found; what this
    writes is the park's own fields, its receipt included.
    """
    receipt = _consent_state._receipt(gate, "parked", generation.candidate_sha)
    standing = _consent_state._stands_over(gate, generation)
    if standing and not _consent_state._owes_the_notice(gate, receipt):
        _consent_state._recorded_as_said(gate)
        return True
    log.warning(
        "issue=#%d exempts candidate %s on a record no operator "
        "authorization stands behind; holding %d lines against a ceiling of "
        "%d rather than publishing a bypass nobody granted",
        gate.issue.number, generation.candidate_sha,
        generation.additions, generation.threshold,
    )
    _consent_state._held(gate, receipt)
    _guards._park_awaiting_human(
        gate.gh, gate.issue, gate.state,
        _PARK_NOTICE.format(
            mentions=config.HITL_MENTIONS,
            additions=generation.additions,
            threshold=generation.threshold,
            candidate=generation.candidate_sha,
        ) + _decided_by(gate, generation.candidate_sha) + f"\n\n{receipt}",
        reason=_command.PARK_UNAUTHORIZED_EXEMPTION,
        bounded=True,
    )
    gate.state.set(_state._PARK_REASON, _command.PARK_UNAUTHORIZED_EXEMPTION)
    gate.state.set(_state._HELD_RECEIPT, None)
    gate.gh.write_pinned_state(gate.issue, gate.state)
    return True


def _decided_by(gate: _late_gate_models._Gate, candidate_sha: str) -> str:
    """What every notice here asks for, on the side of publication it is on.

    Both halves say the command and spell it out ready to copy; they differ
    about the OTHER reply, and the difference is what is actually true rather
    than a matter of tone.

    Before there is a pull request the ordinary resume is still in front of
    this issue: a reply that is not the command reaches the road that feeds
    guidance to the developer, so the notice offers it. Past one it does not.

    Read off the entry this call was taken on, which is the same fact the
    measurement park's own two wordings are chosen by.
    """
    asked = _HOW_TO_DECIDE if gate.entry is None else _HOW_TO_DECIDE_PUBLISHED
    return asked.format(candidate=candidate_sha)


def _recorded_authorization(
    gate: _late_gate_models._Gate, generation: LateGeneration, answer: _command._Answer,
) -> bool:
    """Record what an operator authorized, take the park off, consume the reply.

    The terms are this gate's OWN reading and nothing the record already
    carried: the pair it froze, the additions it counted, the ceiling they
    were counted against, and the digest recomputed between that pair here.

    A contribution this host cannot fingerprint records nothing and leaves the
    park and the command exactly where they are.

    The record, the park coming down, the reply being consumed, and any
    sentence this park still owed the thread ride ONE write.
    """
    contribution = _fingerprint._fingerprint_contribution(
        gate.worktree, generation.base_sha, generation.candidate_sha,
    )
    if not contribution.is_fingerprinted:
        log.warning(
            "issue=#%d cannot fingerprint what the authorized candidate %s "
            "contributes (%s); leaving the authorization unread and the "
            "candidate parked",
            gate.issue.number, generation.candidate_sha, contribution.failure,
        )
        return False
    _overrides.record_publication_override(
        gate.state,
        _overrides.LateOversizedPublication(
            candidate_sha=contribution.candidate_sha,
            base_sha=contribution.base_sha,
            fingerprint=contribution.digest,
            additions=generation.additions,
            threshold=generation.threshold,
            comment_id=answer.comment_id,
        ),
    )
    log.info(
        "issue=#%d had its adjudicated candidate %s authorized to publish "
        "unsplit by a trusted operator in comment %d; recording the terms it "
        "was measured on and letting it past the gate",
        gate.issue.number, generation.candidate_sha, answer.comment_id,
    )
    _consent_state._consumed(gate, answer)
    gate.state.set(_state._AWAITING_HUMAN, False)
    gate.state.set(_state._PARK_REASON, None)
    gate.state.set(_state._HELD_RECEIPT, None)
    gate.gh.write_pinned_state(gate.issue, gate.state)
    return True


def _refused(
    gate: _late_gate_models._Gate, generation: LateGeneration, answer: _command._Answer,
) -> bool:
    """Say why this command changed nothing, and leave the park standing.

    Consumed on the way out, from the reply toward the SENTENCE, as far as
    `late_command._Answer.read_through` walks.
    The sentence carries a receipt scoped to the reply it answers, asked of
    the thread before it is written a second time. The receipt is staged and
    its write attempted before the sentence carrying it goes out, and dropped
    by the write that consumes.
    """
    log.info(
        "issue=#%d was told to authorize %s and is holding %s; answering the "
        "command and leaving the park where it stands",
        gate.issue.number, answer.named, generation.candidate_sha,
    )
    marker = _consent_state._receipt(gate, "refused", answer.comment_id)
    said = 0
    if not _command._already_said(gate, marker):
        gate.state.set(_state._HELD_RECEIPT, marker)
        gate.gh.write_pinned_state(gate.issue, gate.state)
        sentence = _WRONG_CANDIDATE.format(
            mentions=config.HITL_MENTIONS,
            candidate=generation.candidate_sha,
        ) + _decided_by(gate, generation.candidate_sha)
        posted = _comments._post_issue_comment(
            gate.gh, gate.issue, gate.state, f"{sentence}\n\n{marker}",
        )
        # The id the consumption below needs. Zero where the thread
        # already carried our receipt -- there is no new comment, and the one
        # there was in the reading that found it.
        said = _pinned_values.as_identity(getattr(posted, "id", 0)) or 0
    _consent_state._consumed(gate, answer, said)
    gate.state.set(_state._HELD_RECEIPT, None)
    gate.gh.write_pinned_state(gate.issue, gate.state)
    return True
