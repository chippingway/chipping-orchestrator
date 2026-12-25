# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The head a counted conflict round handed to `validating`, and the write that retires it.

The conflict stage's tail writes the claim with the round it counts, ahead
of the relabel to `validating`, and drops it in the write behind that relabel
(`workflow/stages/conflicts/handoff`), so a relabel that never landed is
made by the next tick without the round being counted twice. Where that drop
was lost, `validating` retires the claim before anything else it does,
since the move has been made by the time that stage reads the comment; and
the base refresh that opens a new conflict episode drops it (`conflicts`),
since it is the last episode's claim and not that one's.

The key is spelled here, below both stages and the base sync, so all three
read one spelling, and the retirement sits beside it, so the two stages that
make it share one write without either importing the other. The key is
written into the pinned JSON comment live issues already carry, so renaming it
is a migration of every open pull request rather than a refactor.
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState

# The head a counted conflict round handed to `validating`, standing only
# until the write behind that relabel lands.
_CONFLICT_HANDED_SHA = "conflict_handed_sha"


def _retires_the_claim(gh: GitHubClient, issue: Issue, state: PinnedState) -> None:
    """Drop the claim in a write of its own; a comment carrying none is left alone.

    Behind the move it was about, on `resolving_conflict`, and on
    `validating` before anything else that stage does, where the move has
    been made by the time it reads the comment.
    """
    if state.get(_CONFLICT_HANDED_SHA) is None:
        return
    state.set(_CONFLICT_HANDED_SHA, None)
    gh.write_pinned_state(issue, state)
