# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Delivery receipts: the identity a notice is minted under, and the comments of ours that carry it.

A receipt minted here (`mint`) is sixteen lowercase hex digits. That spelling is
a current format, which live pinned records and comments carry, and
`well_formed` says whether a recorded receipt has it.

A receipt is found (`carrying`) by the text a comment carries -- a hidden
marker around a minted receipt, or a whole sentence that is its own identity --
and by its author (`github.comments.carries_own_marker`).

When a notice is armed, posted, and looked for is its caller's to decide. The
protocol, and what it recovers, is in
`docs/state-machine.md#_handle_in_review-label-in_review` ("The ready-ping
publication contract") and `docs/state-machine.md#pinned-state` ("Pinned state",
under `ready_reroute`), and why the author is asked is in
`docs/security.md#the-snapshot-ref-namespace` ("The snapshot ref namespace",
under agent-declared content).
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
    """Each comment of ours among `comments` that carries `receipt`, in reading order, for the caller to choose from.

    Lazy, so a caller stopping at the first match reads a paged thread no
    further than it.
    """
    bot_login = gh.bot_login
    return (
        posted for posted in comments
        if _trust.carries_own_marker((posted,), receipt, bot_login=bot_login)
    )
