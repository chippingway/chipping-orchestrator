# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The requirements a frozen candidate was measured against, fingerprinted.

Neither late-local digest is taken here. Both are `late_split/identity`'s --
the domain that already spells what a late generation is keyed by, hashing
discipline included -- so this owner decides WHICH content is fingerprinted
and that one decides what a fingerprint IS. This owner writes no pinned state.

Operator controls are no guidance, but they are still trusted comments
on the thread, so their bodies count into the digest here like anybody
else's. That is the
opposite of what the global `user_content_hash` does with them, and
deliberately: there a counted command would fire a drift the stage below was
never asking about, while here the digest's whole job is to notice a counted
comment that was EDITED after the fact, and a command left out of it could be
rewritten into requirements nothing would see.

The fingerprints, the reply floor, and the global hash carried beside them are
in `docs/state-machine.md#pinned-state` ("Late generation state"), and what a
reading earns in `docs/workflow.md#the-size-gate-and-the-late-adjudication`
("What the humans can still change while a candidate is frozen").
"""
from __future__ import annotations

from dataclasses import replace

from github.Issue import Issue

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    content_hash as _content_hash,
    messages as _messages,
    prompt_inputs as _inputs,
)
from orchestrator.workflow.late_split import identity as _identity
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.decomposition import (
    late_content_replies as _replies,
)
from orchestrator.workflow.stages.decomposition.late_content_models import _LateContentSignal, _LateFingerprint

# The issue-wide record of what the workflow has already acted on, which every
# announced park advances past its own notice. Read here as the floor a REPLY
# has to clear, never written: what it means is the shared one.
_LAST_ACTION_COMMENT_ID = "last_action_comment_id"


def _read_content_signal(
    issue: Issue, state: PinnedState, generation: LateGeneration,
) -> _LateContentSignal:
    """Read what the human's content now says about this frozen candidate.

    The title, the body, and the thread are each read exactly once, here, and
    everything the signal says is computed off those values.
    """
    return _signal_of(
        (issue.title or "", issue.body or ""),
        [_inputs.Comment.read(seen) for seen in issue.get_comments()],
        state,
        generation,
    )


def _signal_of(
    text: tuple[str, str], read: list, state: PinnedState,
    generation: LateGeneration,
) -> _LateContentSignal:
    """The signal one reading of the title, body, and thread amounts to.

    The fingerprint is what the generation would be re-baselined to; the two
    drift flags compare the recorded baseline against the same reading; the
    guidance is the trusted comments past the watermark that carry something
    to act on; and the requirements hash is the global filter's reading of
    the same title, body, and batch, so it describes nothing the rest of the
    signal did not see.

    The counted prefix is taken at the recorded watermark rather than at the
    one this reading produces, because what "drifted" means is a comparison
    against the baseline that was written, not against the thread as it stands
    now. A generation with no watermark counted nothing, so its prefix is
    empty and nothing on the issue has been folded into a digest yet.
    """
    trusted = _trusted_thread(read, state)
    counted, held, fresh = _partitioned(trusted, state, generation)
    fingerprint = _fingerprint(
        text, trusted, generation.comment_watermark_id,
    )
    return _LateContentSignal(
        fingerprint=fingerprint,
        requirements_hash=_content_hash._hash_requirements(
            *text, read, _comments._orchestrator_ids(state),
        ),
        baselined=(
            generation.title_body_hash is not None
            and generation.comment_hash is not None
        ),
        title_body_drifted=(
            generation.title_body_hash != fingerprint.title_body_hash
        ),
        conversation_drifted=(
            generation.comment_hash != _thread_digest(counted)
        ),
        guidance=tuple(
            issue_comment for issue_comment in fresh
            if _replies._is_guidance(issue_comment)
        ),
        withheld=tuple(
            issue_comment for issue_comment in held
            if _replies._is_guidance(issue_comment)
        ),
        owed=tuple(
            issue_comment for issue_comment in trusted
            if issue_comment.id in generation.owed_replies
        ),
        bare_continue=any(
            _messages._is_bare_orchestrator_continue(issue_comment)
            for issue_comment in fresh
        ),
        authorization=_replies._authorization(fresh),
        text=text,
        read=tuple(read),
    )


def _rebaselined(
    generation: LateGeneration, fingerprint: _LateFingerprint,
) -> LateGeneration:
    """Return this generation baselined against the content as it now stands.

    The whole fingerprint or none of it.

    Marked bounded, since every caller takes it over no more than the
    issue-wide baseline covers -- the first baseline's covered prefix, or a
    consumption that records that baseline over the same reading.
    """
    return replace(
        generation,
        title_body_hash=fingerprint.title_body_hash,
        comment_hash=fingerprint.comment_hash,
        comment_watermark_id=fingerprint.comment_watermark_id,
        baseline_bounded=True,
    )


def _fingerprint(
    text: tuple[str, str], trusted: list, watermark: int | None,
) -> _LateFingerprint:
    """The fingerprint the content as it stands would be recorded as.

    The watermark only ever rises.
    """
    ids = [issue_comment.id for issue_comment in trusted]
    return _LateFingerprint(
        title_body_hash=_identity.title_body_fingerprint(*text),
        comment_hash=_thread_digest(trusted),
        comment_watermark_id=max([*ids, watermark or 0]) or None,
    )


def _trusted_thread(read: list, state: PinnedState) -> list:
    """The comments of one thread read a late fingerprint is allowed to count.

    The trust filter is the global hash's own; a comment with no usable id is
    dropped beside the comments it hides.
    """
    orchestrator_ids = _comments._orchestrator_ids(state)
    return [
        issue_comment
        for issue_comment in read
        if _pinned_values.whole_number(getattr(issue_comment, "id", None))
        and not _content_hash._is_hidden_comment(
            issue_comment, orchestrator_ids,
        )
    ]


def _partitioned(
    trusted: list, state: PinnedState, generation: LateGeneration,
) -> tuple[list, list, list]:
    """Split one trusted run into what is counted, held back, and a reply.

    The counted prefix is what the recorded baseline folded in: the comments
    at or below the generation's own watermark, and none at all for a
    generation that has not taken one. A REPLY is a comment past a floor of
    its own, and what sits between the two -- past the watermark, at or below
    the floor -- is held back: conversation nothing has consumed, which is
    still no answer to the park that raised the floor over it.

    The floor is the higher of the generation's watermark and
    `last_action_comment_id`, the response boundary every announced park
    advances past its own notice.

    A generation that has not taken its baseline holds nothing back HERE,
    because where its counted prefix ends is not this reading's to say: a
    park can already stand over it -- a spent budget's, taken before the
    first late tick -- but what the first baseline counts is
    `late_issue_baseline`'s decision, which stops at what the issue-wide
    requirements baseline covers and counts nothing where none is recorded.
    """
    watermark = generation.comment_watermark_id
    held_from = watermark or 0
    floor = held_from
    acted = state.get(_LAST_ACTION_COMMENT_ID)
    if _pinned_values.whole_number(acted) and acted > floor:
        floor = acted
    if generation.title_body_hash is None or generation.comment_hash is None:
        held_from = floor
    return (
        [
            issue_comment for issue_comment in trusted
            if watermark is not None and issue_comment.id <= watermark
        ],
        [
            issue_comment for issue_comment in trusted
            if held_from < issue_comment.id <= floor
        ],
        [issue_comment for issue_comment in trusted if issue_comment.id > floor],
    )


def _thread_digest(trusted: list) -> str:
    """The digest of one trusted comment run, in the order it was posted."""
    return _identity.comment_fingerprint(
        issue_comment.body or "" for issue_comment in trusted
    )
