# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Questions asked at a terminal, each until its answer is accepted.

The question is written to standard output, and the answer read as one line
of the terminal the caller hands in. Ctrl+C raises ``KeyboardInterrupt``, as
at any prompt, and the end of the input -- Ctrl+D at an empty line --
``EOFError``, so the caller decides what an abandoned question means.
"""
from __future__ import annotations

import sys
from collections.abc import Callable
from functools import partial
from typing import TextIO

from orchestrator.service.validation import FieldError

# Beneath the question, as far in as the text after its `[1/6] ` number.
_REFUSED = "      {0}\n"
_AGREEING = frozenset(("y", "yes"))
_DECLINING = frozenset(("n", "no"))


def question_text(question: str, default: str | None = None) -> str:
    """``question`` as it is asked: ``default`` in brackets where there is one, then a colon."""
    offered = f" [{default}]" if default else ""
    return f"{question}{offered}: "


def ask(stdin: TextIO, question: str, default: str | None = None) -> str:
    """The line answered to ``question`` at ``stdin``, without its blanks; ``default`` for an empty one."""
    sys.stdout.write(question_text(question, default))
    sys.stdout.flush()
    line = stdin.readline()
    if not line:
        raise EOFError
    return line.strip() or default or ""


def retried[Accepted](attempt: Callable[[], Accepted]) -> Accepted:
    """What ``attempt`` answers once it stops refusing, each refusal's message printed in between."""
    while True:
        try:
            return attempt()
        except FieldError as refused:
            sys.stdout.write(_REFUSED.format(refused))


def ask_until[Accepted](
    stdin: TextIO,
    question: str,
    accept: Callable[[str], Accepted],
    default: str | None = None,
) -> Accepted:
    """What ``accept`` makes of the first answer to ``question`` it does not refuse."""
    return retried(lambda: accept(ask(stdin, question, default)))


def confirm(stdin: TextIO, question: str, *, default: bool) -> bool:
    """Whether ``question`` is answered yes, an empty answer being ``default``."""
    choices = "Y/n" if default else "y/N"
    return ask_until(stdin, f"{question} [{choices}]", partial(_agrees, default=default))


def _agrees(answer: str, *, default: bool) -> bool:
    """Whether ``answer`` says yes; ``default`` where it says nothing."""
    word = answer.lower()
    if word in _AGREEING:
        return True
    if word in _DECLINING:
        return False
    if word:
        raise FieldError(f"{answer!r} is neither yes nor no; answer y or n")
    return default
