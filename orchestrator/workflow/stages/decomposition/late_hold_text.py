# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Cycle-marked pull-request hold text and exact recognition of supported descriptions.

Pre-publication and published candidates explain their hold separately.
Restoration recognizes only complete descriptions this binary writes for this
cycle, in either spelling; any other body under the hold marker is nobody's
hold to replace or take back off, and one under a marker this cycle never
stamped is told apart only so its preserved copy is kept.

The hold protocol is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a
late adjudication is asked, and what it may answer"), and its record in
`docs/state-machine.md#pinned-state` ("Held PR").
"""
from __future__ import annotations

from orchestrator.workflow.late_split.models import LateGeneration

# The marker every late hold opens with. The prefix is what identifies a body
# as held at all -- by any cycle, in any spelling, whether or not this binary
# could have written it -- and it is what decides whether capturing the
# current body would preserve somebody's description or a hold. That is the
# one recognition kept for a spelling this binary does not write: enough to
# refuse taking a hold over it, and never enough to replace or restore it.
_HOLD_PREFIX = "<!--orchestrator-late-hold"

# What every hold says once it has said which change it is holding. Shared
# rather than repeated because it is the part that is true on both sides of
# publication.
_HOLD_TAIL = (
    "Do not merge this pull request while the hold stands.\n\n"
    "This description is temporary. The original is preserved in the issue's "
    "pinned orchestrator state and is restored when adjudication finishes."
)


def _hold_marker(generation: LateGeneration) -> str:
    """The marker identifying one CYCLE's hold on a held PR body.

    Scoped to the cycle and not to the generation inside it.
    """
    return f"{_HOLD_PREFIX}:cycle={generation.cycle_id}-->"


def _hold_body(generation: LateGeneration) -> str:
    """The temporary description a held pull request carries.

    On each side of publication every part of it is derived from fields that
    do not move inside a cycle, so the retry and the release can rebuild it;
    the marker (`_hold_marker`) is the same on both sides.

    Which of the two it writes is the side of publication the generation was
    entered on, because the sentence a human reads has to be true of the
    change they are looking at.
    """
    if generation.publication.is_complete:
        return _published_hold_body(generation)
    return _unpublished_hold_body(generation)


def _unpublished_hold_body(generation: LateGeneration) -> str:
    """The notice a pull request nothing has pushed to carries.

    Byte-for-byte frozen, because a spelling is a current format: holds this
    binary wrote are standing on live pull requests, and a word changed here
    would read every one of them as a human's own description -- refusing to
    restore the copy it replaced, and refusing to start anything under it.
    """
    return (
        f"{_hold_marker(generation)}\n"
        ":hourglass: **Held by the orchestrator.** The committed "
        f"implementation for issue #{generation.current_issue} measured past "
        "the size ceiling, so it is being adjudicated before anything is "
        f"published. {_HOLD_TAIL}"
    )


def _published_hold_body(generation: LateGeneration) -> str:
    """The notice the pull request the work is already on carries.

    Cycle-stable like the other one, and for the same comparison: the pull
    request it is written onto, the ceiling it is measured against, and what
    it currently comes to are all left out, since every one of them can move
    while a hold stands.
    """
    return (
        f"{_hold_marker(generation)}\n"
        ":hourglass: **Held by the orchestrator.** The committed "
        f"implementation for issue #{generation.current_issue} takes this "
        "pull request past the size ceiling, so it is being adjudicated "
        f"before that commit is pushed onto it. {_HOLD_TAIL}"
    )


def _wears_our_hold(generation: LateGeneration, body: str) -> bool:
    """Whether this description is a hold THIS cycle wrote, in either spelling.

    The one question both the retry and the release ask, so the answer is
    given in one place rather than in two that could disagree about it. Two
    spellings are reconstructible and no others: the two this binary writes,
    one per side of publication. Anything else is not ours to replace or
    restore, whatever hidden marker it happens to carry -- a human's words, a
    notice somebody edited, or a hold in a spelling this binary never writes.
    """
    return body in (
        _unpublished_hold_body(generation),
        _published_hold_body(generation),
    )


def _wears_unwritten_hold(generation: LateGeneration, body: str) -> bool:
    """Whether this description is held by a notice this cycle never wrote.

    The hold marker without this cycle's own: another cycle's hold, or one in
    a spelling this binary does not write.
    """
    return _HOLD_PREFIX in body and _hold_marker(generation) not in body
