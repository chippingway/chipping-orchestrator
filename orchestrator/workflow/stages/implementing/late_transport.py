# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Send every gated publication to an existing pull request.

`send` takes the optional base-rebase transport's reading, checks whether
the issue or pull request closed, and proves the checkout belongs to the
issue. It supplies the final check that the git transport runs after preparing
the push. On every route, a verified report is decided first, as its
settlement will decide it, so a push never goes out ahead of a report that
can no longer settle. Behind that request -- for a review fix, and for any
publication whose report it re-read -- the pin, the pull request's open state
and the clean tree are read again, the report verified against the outgoing
commit for a review fix, before the final checkout proof and issue-close latch.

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
    late_fix_report_records,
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


def report_refusal(
    gate: _late_gate_models._Gate, branch: str, revision: str, *, rebasing: bool = True,
) -> PushOutcome | None:
    """Decide the verified report the publication will settle; None where it stands or none is recorded.

    Decided on the outstanding report the pinned comment records rather than
    on the label: a held fix answered on `workflow:validating` publishes
    through a road no fix gate is asked on, and its report is settled the
    same way all the same. One verified on another pull request, gone,
    edited, written by an author this deployment refuses, or a description
    that no longer closes the issue and names the session is MISSING_REPORT;
    a reading that did not return is HELD for the next poll.

    The location read is time for an operator to withdraw the report from
    the pinned comment, the pull request to close, or the tree to dirty or
    switch branch. So a report the re-read accepted stands only while the pin
    is still the one it was decided on: one that moved is HELD, with the
    tick's state withheld (`late_fix_report.still_current`), so nothing this
    tick holds -- the size gate's records included -- is written back over
    the withdrawal. A refusal is only decided behind the publication's own
    recheck (`_requires_the_same_publication`), where a move is HELD
    silently, and behind the checkout's proof (`creation._proven_checkout`,
    `naming.BranchRefused` where the tree is no longer the issue's), so the
    park it earns is never taken over a withdrawn report or a foreign tree.
    The close latch is asked once more behind that proof, as it is behind an
    accepted report, so an issue a poll read closed during the proof is HELD
    rather than parked.

    `late_push` asks this before the size gate measures, so an oversized fix
    whose report cannot settle is neither routed nor charged its round, and
    the transport asks it again last before the push (`_prove_push`).
    """
    stands = late_fix_report_records.verified_report_stands(gate.gh, gate.issue, gate.state)
    if stands:
        reread = late_fix_report_records.verified_on_this_pr(gate.state)
        return PushOutcome.HELD if reread and not late_fix_report.still_current(gate) else None
    try:
        _requires_the_same_publication(gate, branch, revision)
    except late_fix_report.MissingFixReport:
        stands = False
    except late_fix_report.FixPublicationChanged:
        return PushOutcome.HELD
    if stands is None:
        return PushOutcome.HELD
    _creation._proven_checkout(gate.spec, gate.issue.number, gate.worktree, rebasing=rebasing)
    return PushOutcome.HELD if gate.close_was_observed else PushOutcome.MISSING_REPORT


def _prove_push(gate: _late_gate_models._Gate, branch: str, revision: str, *, rebasing: bool) -> None:
    """The final check: the verified report, the publication behind its re-read, the checkout, the close latch.

    Asked first among the final checks, the report's re-read is the request
    the ones behind it read past. A publication whose report was re-read --
    every review fix, and any push behind a report VERIFIED on this pull
    request -- is held where the pin, the pull request or the tree moved
    under that request, and again where a poll latched the issue closed while
    the checkout was proved the last time.
    """
    refused = report_refusal(gate, branch, revision, rebasing=rebasing)
    if refused is PushOutcome.MISSING_REPORT:
        raise late_fix_report.MissingFixReport
    if refused is not None:
        raise late_fix_report.FixPublicationChanged
    reread = gate.review_fix or late_fix_report_records.verified_on_this_pr(gate.state)
    if reread:
        _requires_the_same_publication(gate, branch, revision)
    _creation._proven_checkout(gate.spec, gate.issue.number, gate.worktree, rebasing=rebasing)
    if reread and gate.close_was_observed:
        raise late_fix_report.FixPublicationChanged


def _requires_the_same_publication(gate: _late_gate_models._Gate, branch: str, revision: str) -> None:
    """Refuse the push where the pin, the pull request or the tree moved under the verification's request.

    Asked behind it, since that request is time for the pinned report to be
    withdrawn, the pull request to merge, or the tree to dirty, with the
    lease unchanged. A review fix's report is also verified against the
    outgoing commit (`late_fix_report.require_current`); on another route the
    pin is only proved the one the verification was decided on.
    """
    if gate.review_fix:
        late_fix_report.require_current(gate, branch, revision)
    elif not late_fix_report.still_current(gate):
        raise late_fix_report.FixPublicationChanged
    if _late_publication._publication_ended(gate) or not _worktree_status._worktree_status(gate.worktree).is_clean:
        raise late_fix_report.FixPublicationChanged
