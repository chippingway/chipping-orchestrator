# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a captured completion's invalidation is decided on: the whole reading its proof was taken over.

An invalidation names as its commit's prerequisites the fields its reading
carries, beside the few every capture write is decided on, so any other the
reading lacks is not among them, and a pull request or debt a human restored
since would pass. So its candidate is held to the reading whole (`DecidedOn`):
such a field restored or added since refuses it as EVIDENCE_MOVED, where a
prerequisite that moved is the commit's own refusal. What invalidates a capture
is in `docs/state-machine.md#pinned-state` ("The captured-completion recovery").
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import completion_commits as _commits


@dataclass(frozen=True)
class DecidedOn:
    """The reading an invalidation was decided on, beside the capture; asked of the candidate its commit would send."""

    reading: str

    def __call__(self, candidate: PinnedState) -> _commits.CheckpointRefusal | None:
        """None where `candidate` spells exactly the reading decided on, beside the capture; else EVIDENCE_MOVED."""
        if _beside_the_capture(candidate) == self.reading:
            return None
        return _commits.CheckpointRefusal.EVIDENCE_MOVED

    @classmethod
    def over(cls, state: PinnedState) -> DecidedOn:
        """The reading `state` is, beside its capture."""
        return cls(_beside_the_capture(state))


def _beside_the_capture(state: PinnedState) -> str:
    """`state` as the comment's JSON spells it, its capture left out."""
    beside = {
        field: held for field, held in state.state_data.items()
        if field != _pinned_keys.DEVELOPER_COMPLETION
    }
    return json.dumps(beside, sort_keys=True)
