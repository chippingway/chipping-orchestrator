# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The head a counted conflict round handed to `validating`, and the write that retires it.

The key is spelled here, below `resolving_conflict` and `validating`, so they and
the base sync read one spelling, and the retirement sits beside it, so the two
stages share one write without either importing the other. What the claim records,
and what drops it, is in `docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState

_CONFLICT_HANDED_SHA = "conflict_handed_sha"


def _retires_the_claim(gh: GitHubClient, issue: Issue, state: PinnedState) -> None:
    """Drop the claim in a write of its own; a comment carrying none is left alone."""
    if state.get(_CONFLICT_HANDED_SHA) is None:
        return
    state.set(_CONFLICT_HANDED_SHA, None)
    gh.write_pinned_state(issue, state)
