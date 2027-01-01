# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The requirements baseline a split's child is seeded with: what it was created saying, and nothing later.

What it covers, why a seed without the create's answer in hand records none,
and where a child missing one is answered are in
`docs/state-machine.md#pinned-state` ("Pinned state", on `user_content_hash`).
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import content_hash as _content_hash


def at_creation(created: Issue) -> str:
    """The drift baseline of a child off its create's own answer: title and body, and no comment."""
    title = created.title or ""
    return _content_hash._hash_requirements(title, created.body or "", (), set())


def seed(child_state: PinnedState, baseline: str | None) -> None:
    """Record `baseline` as the child's drift baseline, where one is proved and none is established yet.

    Established is what the drift check reads as a baseline: a string. None
    -- nothing proved the creation content -- records nothing.
    """
    if baseline is not None and not isinstance(child_state.get(_pinned_keys.USER_CONTENT_HASH), str):
        child_state.set(_pinned_keys.USER_CONTENT_HASH, baseline)
