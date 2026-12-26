# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read authorization command text, comment identities, and attributed stage replies.

Only the whole-comment command supplies a candidate. The recorded comment
ledger distinguishes stage prose while the watermark tracks all seen ids.
Why only that ledger may attribute a comment is in
`docs/state-machine.md#pinned-state` ("HITL park").
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    messages as _messages,
)

# The attribute a comment's own address is read off, spelled once because
# every reading here asks for it: which reply was acted on, how far the thread
# was looked at, and which comments this process posted itself.
_COMMENT_ID = "id"


def _furthest_read(examined: list, at_least: int) -> int:
    """How far this reading of the thread actually got.

    Every comment the fetch returned counts, not just the ones that survived
    the trust and authorship filters: what a watermark records is what has
    been LOOKED at, and a filtered-out comment has been. Left out, an
    outsider's reply or a sentence of ours would be handed to the next poll as
    something nobody has read yet.

    Never short of the reply being acted on, which is the floor a fetch that
    answered with ids nothing could read still has to clear.
    """
    read = [at_least]
    for seen in examined:
        identified = _pinned_values.as_identity(getattr(seen, _COMMENT_ID, 0))
        if identified is not None:
            read.append(identified)
    return max(read)


def _ours(reply, state: PinnedState) -> bool:
    """Whether the orchestrator itself POSTED this reply, by its recorded id.

    The ledger of ids `_post_issue_comment` records is the whole of the
    evidence. It is a fact about what this process DID, and nothing a
    commenter writes can put itself into it. Neither the marker nor the
    author login may stand in for it.

    Anything the ledger cannot vouch for is somebody's word and stays in the
    reading -- including a comment of ours whose id has been evicted past the
    ledger's bound.
    """
    identified = _pinned_values.as_identity(getattr(reply, _COMMENT_ID, 0))
    if identified is None:
        return False
    return identified in _comments._orchestrator_ids(state)


def _is_the_command(reply) -> bool:
    """Whether this reply is the whole command, whatever it went on to say.

    A command nobody could act on is still the command, and owed an answer.
    """
    return _messages._authorized_oversized_candidate(reply) is not None


def _names(reply) -> str:
    """The whole object id one reply authorizes, or "" if it authorizes none.

    A comment that is not the whole command answers "", and so does one whose
    argument is not a whole git object id: nothing here abbreviates, so an
    abbreviation is the mismatch it is rather than a prefix to compare -- and
    the mismatch is what earns the sentence, since "" is never a candidate.
    """
    written = _messages._authorized_oversized_candidate(reply)
    if written is None:
        return ""
    return _formats.as_hex(written, _formats.COMMIT_LENGTHS) or ""
