# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How a recovery's park notices name the commits they are about.

`_short` cuts every id it is handed at one length, so an operator can compare the
prefixes in two notices on one thread. Equal prefixes do not prove one commit.
"""
from __future__ import annotations

# How much of an object id a human reads in a park message, short enough to stay
# readable in a sentence.
_SHORT_SHA = 8


def _short(sha: str) -> str:
    """One commit as an operator reads it in a park message or a log line."""
    return (sha or "")[:_SHORT_SHA]
