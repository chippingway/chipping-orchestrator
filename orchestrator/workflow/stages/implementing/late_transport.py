# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Send every gated publication to an existing pull request.

`send` takes the optional base-rebase transport's reading, checks whether
the issue or pull request closed, and proves the checkout belongs to the
issue. It supplies the final check that the git transport runs after preparing
the push. For a review fix, it verifies the report against the outgoing commit
and rechecks the pull request before the final checkout proof and issue-close latch.

Ordinary publications use the branch push. A base rebase, its retry, and the
leased confirmation of an already landed replay supply a `Transport` that
reads and publishes their exact candidate. `late_push` owns measurement
before the send and settlement after it.
"""
from __future__ import annotations

from collections.abc import Callable
from enum import Enum, auto
from typing import Protocol

from orchestrator.git import push_questions
from orchestrator.git.verification import status as _worktree_status
from orchestrator.git.worktrees import creation as _creation
from orchestrator.workflow.stages.implementing import (
    late_fix_report,
    late_gate_models as _late_gate_models,
    late_publication as _late_publication,
)

_Push = Callable[[_late_gate_models._Gate, str, _late_publication._PublishedCandidate], bool]


class PushOutcome(Enum):
    """What the final checks and push established about the candidate."""

    LANDED = auto()
    FAILED = auto()
    HELD = auto()
    MISSING_REPORT = auto()


class Transport(Protocol):
    """How a gated publication's push is made, read for first and then sent.

    Both steps are handed the gate, the branch, and the answer the gate gave.
    `reads` takes whatever the push is decided on and answers whether it may
    go out; False refuses it with nothing sent, and -- unless the publication
    ended meanwhile, which holds it -- the caller parks for it as for any push
    that did not land. `pushes` makes the push and answers
    whether the branch now carries the commit the gate's answer names.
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
        """Make the push; whether the branch now carries the commit."""


def send(
    gate: _late_gate_models._Gate,
    branch: str,
    published: _late_publication._PublishedCandidate,
    transport: Transport | None,
    branch_push: _Push,
) -> PushOutcome:
    """Send the measured commit and tell the caller which recovery it needs."""
    ready = transport is None or transport.reads(gate, branch, published)
    # The PR can close during the transport's read. Check even when the
    # read failed so a terminal PR goes to cleanup without a failed-push park.
    if _late_publication._publication_ended(gate):
        return PushOutcome.HELD
    push = branch_push if transport is None else transport.pushes
    try:
        with checked_checkout(gate, branch, published.revision, rebasing=True):
            landed = ready and push(gate, branch, published)
    except late_fix_report.MissingFixReport:
        return PushOutcome.MISSING_REPORT
    except late_fix_report.FixPublicationChanged:
        return PushOutcome.HELD
    return PushOutcome.LANDED if landed else PushOutcome.FAILED


def checked_checkout(gate: _late_gate_models._Gate, branch: str, revision: str, *, rebasing: bool = False):
    """Prove the checkout and arm the transport's final check for an ordinary or size-approved push."""
    _creation._proven_checkout(gate.spec, gate.issue.number, gate.worktree, rebasing=rebasing)
    return push_questions.asked_before_the_push(_prove_push, gate, branch, revision, rebasing=rebasing)


def _prove_push(gate: _late_gate_models._Gate, branch: str, revision: str, *, rebasing: bool) -> None:
    if gate.review_fix:
        late_fix_report.require_current(gate, branch, revision)
        if _late_publication._publication_ended(gate) or not _worktree_status._worktree_status(gate.worktree).is_clean:
            raise late_fix_report.FixPublicationChanged
    _creation._proven_checkout(gate.spec, gate.issue.number, gate.worktree, rebasing=rebasing)
    if gate.review_fix and gate.close_was_observed:
        raise late_fix_report.FixPublicationChanged
