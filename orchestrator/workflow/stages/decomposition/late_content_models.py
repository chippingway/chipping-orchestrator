# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Frozen content fingerprints, trusted authorization replies, and reconciliation results.

Title/body and conversation drift remain separate readings. Their shared
watermark identifies which replies a settlement can consume, while the
optional authorization request carries the candidate as its comment wrote it.
Each reading also carries the issue-wide requirements hash of the same title,
body, and comment batch, frozen beside the late-local fingerprints it is not,
and the guidance a park's response boundary held back from being a reply.

What these readings settle is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What the
humans can still change while a candidate is frozen").
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from orchestrator.workflow.stages.decomposition import late_result_models as _late_result_models


@dataclass(frozen=True)
class _LateFingerprint:
    """What the requirements behind a frozen candidate currently hash to.

    Two digests and the watermark one of them covers from.
    """

    title_body_hash: str
    comment_hash: str
    comment_watermark_id: int | None = None


@dataclass(frozen=True)
class _LateAuthorization:
    """One operator command authorizing an oversized candidate to publish.

    The commit as the human WROTE it rather than one this domain has vouched
    for: what a malformed argument earns is an answer on the thread, and a
    reader handed nothing at all could not tell that request from a line
    nobody typed.
    """

    candidate_sha: str
    comment_id: int


@dataclass(frozen=True)
class _LateContentSignal:
    """What the human's content says about a candidate under adjudication.

    `guidance` is the trusted comments past the reply floor -- the higher of
    the generation's watermark and `last_action_comment_id`
    (`late_content._partitioned`) -- that carry something to act on, in thread
    order, so the developer resume quotes what a human actually wrote. A bare
    `/orchestrator continue` is deliberately not one of them -- it is an
    operator control with no answer in it -- which is why it is reported
    separately rather than as one more comment.

    `withheld` is the guidance the response boundary held back: trusted
    comments past the watermark that carry something to act on, but that sit
    at or below the floor a park's notice moved past them -- words a human
    wrote while the issue was being parked, before anybody had told them
    anything. A reading carrying any is one no consumer may fold whole
    until it has handed them to an agent -- see `delivered`.

    `owed` is the trusted comments the generation records as still owed a
    whole quote: replies an earlier consumption spent on an adjudication that
    no run has yet repaid, though a run may already have been quoted them
    whole.

    `authorization` is an operator's request to publish an oversized
    candidate as it stands (`_LateAuthorization`), reported apart from the
    guidance.

    `requirements_hash` is the global `user_content_hash` of exactly what this
    reading saw -- the title, the body, and the one comment batch the rest of
    the signal was read off -- under that hash's own filter, operator commands
    excluded. The signal carries it; recording it is the consumer's.

    `text` and `read` are the reading itself -- the title and body, and the
    comment batch as read -- so an owner that has to derive something more
    from the same reading takes it off these rather than off a second read an
    edit or a comment could land between.

    `baselined` is what keeps "nothing to compare against" apart from "the
    requirements moved".
    """

    fingerprint: _LateFingerprint
    requirements_hash: str
    baselined: bool = False
    title_body_drifted: bool = False
    conversation_drifted: bool = False
    guidance: tuple = ()
    withheld: tuple = ()
    owed: tuple = ()
    bare_continue: bool = False
    authorization: _LateAuthorization | None = None
    text: tuple[str, str] = ("", "")
    read: tuple = ()

    def delivered(self) -> _LateContentSignal:
        """This reading, as a consumer that hands the withheld guidance on reads it.

        The owed replies go first and the withheld comments next, ahead of the
        fresh guidance, where the thread put them, and nothing is left
        withheld. A comment both owed and withheld is quoted once.
        """
        handed = {
            issue_comment.id: issue_comment
            for issue_comment in (*self.owed, *self.withheld, *self.guidance)
        }
        return replace(self, guidance=tuple(handed.values()), withheld=())

    @property
    def drifted(self) -> bool:
        """Whether the requirements themselves moved under the candidate.

        Either fingerprint answers it.
        """
        return self.title_body_drifted or self.conversation_drifted


@dataclass(frozen=True)
class _LateContentSettlement:
    """What reconciling the human's content did with this tick.

    A `disposition` of None is the only answer that lets adjudication carry
    on; every other one is the whole of what the tick did and the coordinator
    returns it. `persisted` says whether this owner already attempted the
    write of what it staged, so a caller holding a staged retirement of its own knows whether
    it still owes a write.
    """

    disposition: _late_result_models._LateDisposition | None = None
    persisted: bool = False
