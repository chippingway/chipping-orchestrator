# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The push a caller may hand a gated publication in place of the branch push.

A transport is two steps (`Transport`), the reading and the push, so
`late_push` can ask whether the publication ended between them. Which callers
hand one in is in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
"""
from __future__ import annotations

from typing import Protocol

from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_publication as _late_publication,
)


class Transport(Protocol):
    """How a gated publication's push is made, read for first and then sent.

    Both steps are handed the gate, the branch, and the answer the gate gave.
    `reads` takes whatever the push is decided on and answers whether it may
    go out; False refuses it with nothing sent, and -- unless the publication
    ended meanwhile, which holds it -- the caller parks for it as for any push
    that did not land. `pushes` makes the push and answers whether the
    branch was confirmed carrying the commit the gate's answer names; False
    leaves open whether it does where nothing established it either way.
    """

    def reads(
        self,
        gate: _late_gate_models._Gate,
        branch: str,
        published: _late_publication._PublishedCandidate,
    ) -> bool:
        """Take the reading the push is decided on; whether it may go out."""

    def pushes(
        self,
        gate: _late_gate_models._Gate,
        branch: str,
        published: _late_publication._PublishedCandidate,
    ) -> bool:
        """Make the push; whether the branch was confirmed carrying the commit."""
