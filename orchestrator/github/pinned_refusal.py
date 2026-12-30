# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The refusal raised where something meant to act on a pinned record admission refuses.

The refusal is raised rather than answered quietly because a caller told
nothing would go on to whatever the write was for -- a notice, a relabel, an
agent launch -- over a record nobody can read, and a human's edit since the
caller's own reading is enough to leave one.
"""
from __future__ import annotations


class RecordRefused(RuntimeError):
    """A pinned record admission refuses was met by something meant to act on it.

    The refusal has already been said in a local line by the time it is raised,
    and it is never posted on the issue.
    """
