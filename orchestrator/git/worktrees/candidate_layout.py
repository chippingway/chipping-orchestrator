# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Classify a discovered candidate by where its current-layout artifacts are."""
from __future__ import annotations

from orchestrator.git.worktrees.candidates import CandidateLayout, IssueArtifacts


def _candidate_layout(
    artifacts: IssueArtifacts, local: tuple[str, ...],
) -> CandidateLayout:
    """Whether this host still holds anything of the candidate it names.

    `local` is the branches the clone itself holds; `artifacts` already carries
    the remote's beside them.
    """
    if not artifacts.worktrees and not local:
        return CandidateLayout.REMOTE_ONLY
    return CandidateLayout.CURRENT
