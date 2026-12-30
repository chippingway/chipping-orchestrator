# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The question a caller asks immediately before a push leaves this host.

What the push prepares ahead of the question, and which callers ask one, is in
`docs/architecture.md#push-path-gitbranch_transport_push_branch`. Whatever the
question raises leaves nothing sent. A push leased explicitly takes no reading
behind it, so nothing but the command itself follows the answer.

Kept apart from the transport so the transport stays the one owner of how a
push is made, and so the question needs no argument every caller of the
transport would have to thread through. The value is per execution context,
so the threads a tick fans out across never see each other's question.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from functools import partial

_QUESTION: ContextVar[Callable[[], object] | None] = ContextVar("push_question", default=None)


@contextmanager
def asked_before_the_push(question: Callable[..., object], *args, **kwargs) -> Iterator[None]:
    """Have `question(*args, **kwargs)` asked by each admitted branch push inside the block."""
    token = _QUESTION.set(partial(question, *args, **kwargs))
    try:
        yield
    finally:
        _QUESTION.reset(token)


def _asks() -> None:
    """Ask the question a caller handed in for this push, where one stands."""
    question = _QUESTION.get()
    if question is not None:
        question()
