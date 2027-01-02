# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The ordinary publication of a clean automatic PR base rewrite, from its candidate to its finish.

A rebase that returned cleanly has left a candidate in the checkout, and this
is the workflow's road from that candidate to the issue's next stage. The git
owners read, push, and prove it; what ends the attempt, what the size gate and
the transfer permit are asked, and what a push that did not land comes to are
decided here. The road, and the finish and the handoff it ends in, are in
`docs/state-machine.md#base-refresh` ("Base refresh").
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from orchestrator.git.base_sync import rewrite_facts as _rewrite_facts, rewrite_transport as _rewrite_transport
from orchestrator.git.base_sync.rewrite_handoffs import (
    _LandedRewrite,
    _RewriteAttempt,
    _RewriteCandidate,
    _RewriteRefusal,
)
from orchestrator.git.worktrees import naming as _naming
from orchestrator.workflow.auto_rebase import (
    attempt_records as _attempt_records,
    attempts as _attempts,
    guards as _guards,
    transfer_evidence as _transfer_evidence,
)
from orchestrator.workflow.auto_rebase.models import _AutoRebaseContext
from orchestrator.workflow.engine import rewrite_finish as _finish, rewrite_takeover as _takeover
from orchestrator.workflow.engine.rewrite_finish_models import LandedFinish
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_publication as _late_publication,
    late_push as _late_push,
    late_records as _late_records,
)

log = logging.getLogger("orchestrator.workflow")


def publishes(context: _AutoRebaseContext, anchor: str) -> None:
    """Publish the candidate a clean rebase of `anchor` left in the checkout, and finish what landed.

    A publication `late_push._publishes` holds does not reach the finish, even
    where its push landed and the checkout proof behind it refused the handoff.
    A write of the state as the hold left it is asked for and its answer not
    checked, and the attempt is offered to the adjudication the hold may have
    left (`rewrite_takeover`), whose proof is what tells that hold from every
    other. One neither held nor landed takes the reset-and-park tail
    (`auto_rebase/persistence._reset_clear_and_park`); one not held that the
    remote is proved standing on already sent nothing and is handed to the
    finish all the same.
    """
    candidate = _prepared(context, anchor)
    if not _gateable(context, candidate):
        return
    push = CandidatePush(candidate)
    published = _late_push._publishes(
        _late_records._gate(context.gh, context.spec, context.issue, context.state, context.worktree),
        candidate.branch,
        _entered(context, candidate),
        transport=push,
    )
    if published.held:
        context.gh.write_pinned_state(context.issue, context.state)
        _takeover.takes_over(context.gh, context.issue, context.state)
        return
    landing = push.landing
    if landing is None or not published.landed:
        _guards._park_failed_auto_rebase_push(context, anchor, candidate.branch)
        return
    _finish.finalizes(LandedFinish(
        gh=context.gh,
        spec=context.spec,
        issue=context.issue,
        state=context.state,
        landed=landing,
        label=context.label,
        lag=context.behind,
    ))


@dataclass
class CandidatePush:
    """The push a gated publication of one candidate makes, and what it came to.

    The git owner's publication of exactly `candidate`, leased to the anchor
    it replaced, in the two steps the gate asks its ending barrier between:
    the refusals ahead of the push, then the push. The gate was entered on that
    candidate and refuses a checkout it cannot prove standing on it, so every
    answer it lets through names this commit -- the one its receipt is settled
    for.

    A remote read already on the candidate is proved there rather than taken on
    that reading's word (`rewrite_transport._proves_the_landing`). `landing` is
    what the publication came to, None until a refusal or the push answers.
    """

    candidate: _RewriteCandidate
    landing: _LandedRewrite | None = None

    def reads(
        self,
        gate: _late_gate_models._Gate,
        _branch: str,
        _published: _late_publication._PublishedCandidate,
    ) -> bool:
        """Whether the candidate may be pushed or proved, as `_refused_before_the_push` finds it."""
        self.landing = _rewrite_transport._refused_before_the_push(
            gate.spec, gate.worktree, self.candidate,
        )
        return self.landing is None or self.landing.refusal is _RewriteRefusal.PUBLISHED

    def pushes(
        self,
        gate: _late_gate_models._Gate,
        _branch: str,
        _published: _late_publication._PublishedCandidate,
    ) -> bool:
        """Publish the candidate, or prove the remote still stands on it; whether it does."""
        sends = (
            _rewrite_transport._pushes_the_candidate if self.landing is None
            else _rewrite_transport._proves_the_landing
        )
        self.landing = sends(gate.spec, gate.worktree, self.candidate)
        return self.landing.landed


def _prepared(context: _AutoRebaseContext, anchor: str) -> _RewriteCandidate:
    """Read the candidate the rebase of `anchor` left, for the attempt pinned before git ran.

    The branch is the live resolver's, and the candidate carries it, so the gate
    checks the pull request against, and the debt behind the landing names, the
    branch it was read for.
    """
    attempt = _RewriteAttempt(anchor=anchor, pr_number=context.pr_number, stage=context.label)
    branch = _naming._resolve_branch_name(context.state, context.spec, context.issue.number)
    return _rewrite_facts._prepares_the_candidate(context.spec, context.worktree, attempt, branch)


def _gateable(context: _AutoRebaseContext, candidate: _RewriteCandidate) -> bool:
    """Whether `candidate` goes on to the gate; where not, it has gone to the no-op's clear or to a park.

    The replay is recorded once the two answers with no replay to name are past
    (`auto_rebase/attempts._records_the_replay`). Past those two, a
    checkout git named uncommitted paths in is the dirty park whatever else the
    candidate says, since the reviewer would vote on a tree the pull request does
    not have (`auto_rebase/guards.py`); every other refusal is the
    gate's to rule on first and the publication's to refuse after it.
    """
    anchor = candidate.original_head
    refusal = candidate.refusal
    if refusal is _RewriteRefusal.UNREADABLE_HEAD:
        _guards._park_unreadable_post_rebase_head(context, anchor)
        return False
    if refusal is _RewriteRefusal.UNMOVED:
        _guards._finish_noop_auto_rebase(context)
        return False
    onto = _attempt_records._recorded_onto(context.state)
    _attempts._records_the_replay(context, candidate.rewritten_head, onto)
    dirty = candidate.checkout.status.paths
    if dirty:
        _guards._park_dirty_auto_rebase(context, anchor, list(dirty))
        return False
    return True


def _entered(
    context: _AutoRebaseContext, candidate: _RewriteCandidate,
) -> _late_gate_models._Entered:
    """The terms the gate is entered on: the anchor, the candidate, and what the rebase replaced.

    The anchor is the head the pull request stood on and the lease, and the
    candidate is the commit the gate proves the checkout to -- named, so a
    checkout that moved between the reading and the gate's is refused before
    anything reaches the remote. No developer ran on this tick, which is what
    `reconciling` says. The rewrite is the evidence a transfer permit is
    granted on, assembled by `auto_rebase/transfer_evidence`; a permit that refuses
    leaves the candidate to the cumulative measurement.
    """
    anchor = candidate.original_head
    rewritten = candidate.rewritten_head
    return _late_gate_models._Entered(
        head=anchor,
        reconciling=True,
        candidate=rewritten,
        rewrite=_transfer_evidence._rewritten_by_the_rebase(context, anchor, rewritten),
    )
