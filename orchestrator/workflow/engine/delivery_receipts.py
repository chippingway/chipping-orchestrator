# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Delivery receipts: the identity a notice is minted under, and the comments of ours that carry it.

A notice that has to reach its thread once cannot be posted and recorded in
one operation: a post GitHub took whose answer was lost names no id, and a
process can die between the post and the write behind it. So the notice is
posted carrying a receipt, and a later tick that finds a comment of ours
carrying it knows the notice was said, and does not say it again.

A receipt minted here (`mint`), and recorded on the pinned state before the
post, is sixteen lowercase hex digits, eight random bytes. That spelling is a
current format: live pinned records and comments carry it. A recorded receipt
is held to it (`well_formed`) before it is trusted to name anything, since a
record a hand edit left may name nothing to look for.

A receipt is found (`carrying`) by the text a comment carries -- a hidden
marker around a minted receipt, or a whole sentence that is its own identity --
and by its author, through `github.comments.carries_own_marker` against the
client's login: the text is plain on a public thread, and read from anybody it
would discharge an effect nobody made. Every match is answered, in reading
order, because callers choose among them differently: the last one said, or the
first one, which a copy pasted after it cannot displace.
"""
from __future__ import annotations

import re
import secrets
from collections.abc import Iterable, Iterator
from typing import Any

from orchestrator.github import comments as _trust
from orchestrator.github.client import GitHubClient

# How many random bytes a receipt is minted from, and how it is spelled: two
# lowercase hex digits a byte.
_RECEIPT_BYTES = 8

_SPELLING = re.compile("[0-9a-f]{16}")


def mint() -> str:
    """A fresh receipt, in the spelling `well_formed` holds a recorded one to."""
    return secrets.token_hex(_RECEIPT_BYTES)


def well_formed(receipt: object) -> bool:
    """Whether `receipt` is spelled as `mint` spells one; anything that is not text is not."""
    return isinstance(receipt, str) and _SPELLING.fullmatch(receipt) is not None


def carrying(gh: GitHubClient, comments: Iterable[Any], receipt: str) -> Iterator[Any]:
    """Each comment of ours among `comments` that carries `receipt`, in reading order.

    Lazy, so a caller stopping at the first match reads a paged thread no
    further than it.
    """
    bot_login = gh.bot_login
    return (
        posted for posted in comments
        if _trust.carries_own_marker((posted,), receipt, bot_login=bot_login)
    )
