# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What `/orchestrator add-agent-runs N` has to say before anything acts on it.

Reading the command and spending on it are two separate questions, and this
owner answers only the first. Nothing here touches a ledger, a park, or a
thread. The grammar, the bound, and why a bare command stays out of the drift
hash are in `docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# The most one command may buy. It is a property of the command rather than of
# the deployment, so it does not move when `MAX_AGENT_RUNS_PER_ISSUE` does and
# it still bounds a request on an issue whose ceiling is off.
MAX_RUNS_PER_COMMAND = 50

# The command, as a whole line of its own. Anchored at both ends so the
# refusal the owner beside this one writes -- which spells the command inside
# a sentence, quoted -- is not read back as a request. The argument is
# captured as whatever was written rather than as a number, because a
# malformed one is a request that owes an answer and not a line nobody saw.
_ADD_RUNS_RE = re.compile(
    r"^[ \t]*/orchestrator[ \t]+add-agent-runs"
    r"(?P<count>[ \t]+[^\r\n]*?)?[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)

# What the argument has to be: digits and nothing else. `int()` would take a
# sign, a surrounding space, and a unicode digit nobody typed on purpose, and
# a command whose number is guessed at is a ceiling nobody chose.
_COUNT_RE = re.compile(r"[0-9]+")

# How many digits a number this command can act on is written in, checked
# BEFORE the digits are converted.
_MAX_COUNT_DIGITS = len(str(MAX_RUNS_PER_COMMAND))


@dataclass(frozen=True)
class _Request:
    """One `add-agent-runs` command, the comment that carried it, and what it
    buys.

    `added` is None for a request nothing can be bought with, which is the
    whole of what "malformed" means here (`_added_runs`).

    `consumed` is the last comment of the batch this request was read out of --
    trusted ones alone, so an outsider's after it stays unconsumed -- and it is
    carried rather than looked up again: what a tick may mark answered is what
    it READ, and a thread re-read for a boundary would hand back comments
    nobody there has seen.
    """

    asked: str
    comment_id: int
    added: int | None
    consumed: int


def _is_bare_command(issue_comment: Any) -> bool:
    """Whether this comment is the command's one line and nothing else.

    Words after the command on that line are its argument; words on another
    line make the comment guidance (`content_hash._is_operator_control`).
    """
    written = (getattr(issue_comment, "body", "") or "").strip()
    return _ADD_RUNS_RE.fullmatch(written) is not None


def _requested(comments: list) -> _Request | None:
    """The last `add-agent-runs` command the unread thread carries.

    The last rather than the first, because a batch is read in thread order
    and a human who wrote the command twice meant the second one. Several
    lines in one comment read the same way, so a corrected count below a typo
    is the request rather than the line it corrects.
    """
    latest = None
    for comment in comments:
        for found in _ADD_RUNS_RE.finditer(comment.body or ""):
            latest = ((found.group("count") or "").strip(), comment.id)
    if latest is None:
        return None
    asked, comment_id = latest
    return _Request(
        asked=asked,
        comment_id=comment_id,
        added=_added_runs(asked),
        consumed=max(read.id for read in comments),
    )


def _added_runs(asked: str) -> int | None:
    """How many runs one request buys, or None where it buys none.

    A missing count, a word, a sign, a fraction, a zero, and a number past the
    bound all answer None. A zero falls out of the leading-zero step rather
    than being tested for. Every digit of it is a leading one, so what is left
    of `0` or `000` is nothing at all -- which is exactly what a request naming
    no runs buys.
    """
    if not _COUNT_RE.fullmatch(asked):
        return None
    counted = asked.lstrip("0")
    if not counted or len(counted) > _MAX_COUNT_DIGITS:
        return None
    added = int(counted)
    if added > MAX_RUNS_PER_COMMAND:
        return None
    return added
