# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The question a caller asks immediately before a strict rewrite of the pinned comment leaves this host.

A caller whose edit is only right while what it read elsewhere still stands
hands that question in here for the length of its work. When the strict editor
asks it, and what it answers then, is in `docs/state-machine.md#pinned-state`
("Pinned state").

Handed in here so this client asks a question the workflow owns without
importing it. Why the question is held per execution context, and not passed
as an argument, is in `git/push_questions.py`. An edit made outside a block
asks nothing.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

# A pinned comment as the editor's walk read it, or the state it would send.
Spelling = Mapping[str, Any]

# A question over the comment the walk read and the state the edit would send.
Question = Callable[[Spelling, Spelling], bool]

_QUESTION: ContextVar[Question | None] = ContextVar("edit_question", default=None)


@contextmanager
def asked_before_the_edit(question: Question) -> Iterator[None]:
    """Have `question(read, candidate)` asked immediately before each strict edit made inside the block."""
    token = _QUESTION.set(question)
    try:
        yield
    finally:
        _QUESTION.reset(token)


def stands(read: Spelling, candidate: Spelling) -> bool:
    """Whether an edit sending `candidate` over the comment `read` may go out: True where no question stands."""
    question = _QUESTION.get()
    return question is None or question(read, candidate)
