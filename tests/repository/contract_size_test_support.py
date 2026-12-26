# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How large a contract section may grow before its detail belongs in a specification.

The register is read at the start of every agent session, so each word in it is
paid for on every task. A section's Limits keeps to what its rule covers, what
it excepts, and what must hold beside it, and its Specs and Checks to the few
links that state the rule and fail when it breaks. A section at a cap moves its
detail to the specification that owns it rather than raising the cap. Words are
split on whitespace, and a link counts by its text, never by its target. A
reference link such as `[C-04]` is a link like an inline one, its target the
reference it names. Two Checks links are one file twice only when those targets
read alike: a reference is never resolved to its definition, so an inline link
and a reference link to the same file pass.
"""
from __future__ import annotations

import re

LIMITS_WORDS = 200
LIST_LINKS = 8
_PART_START = re.compile(r"^\*\*(\w+):(?:\*\*)?", re.MULTILINE)
# An inline link, or a reference link: `[text][ref]`, `[text][]`, or `[text]`.
_LINK = re.compile(r"\[([^\]]+)\](?:\(([^)]+)\)|\[([^\]]*)\])?")
_LISTS = ("Specs", "Checks")
_LONG_LIMITS = f"Limits runs past {LIMITS_WORDS} words"


def size_problems(section: tuple[str, str, str]) -> list[str]:
    """Every cap a section's Limits, Specs, or Checks runs past, and every repeat in one list."""
    messages = _part_problems(_parts(section[2]))
    return [f"{section[0]}: {message}" for message in messages]


def _parts(body: str) -> dict[str, str]:
    # Splitting on the part labels alternates each label with the text after it.
    pieces = _PART_START.split(body)
    labels = pieces[1::2]
    texts = pieces[2::2]
    return dict(zip(labels, texts, strict=True))


def _part_problems(parts: dict[str, str]) -> list[str]:
    limits = parts.get("Limits", "")
    problems = [_LONG_LIMITS] if _words(limits) > LIMITS_WORDS else []
    for name in _LISTS:
        links = _LINK.findall(parts.get(name, ""))
        problems.extend(_list_problems(name, links))
    return problems


def _words(text: str) -> int:
    return len(_LINK.sub(r"\1", text).split())


def _list_problems(name: str, links: list[tuple[str, str, str]]) -> list[str]:
    labels = [link[0] for link in links]
    # A Checks entry names a test file; a Specs page may hold several sections.
    files = [_target(link) for link in links] if name == "Checks" else []
    return [
        message
        for held, message in (
            (len(links) <= LIST_LINKS, f"{name} lists more than {LIST_LINKS} links"),
            (_distinct(labels), f"{name} repeats a label"),
            (_distinct(files), f"{name} links one file twice"),
        )
        if not held
    ]


def _target(link: tuple[str, str, str]) -> str:
    label, inline, reference = link
    return inline or (reference or label).lower()


def _distinct(entries: list[str]) -> bool:
    return len(set(entries)) == len(entries)
