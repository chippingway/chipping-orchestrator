# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a guarded verdict earns, once the owner has been read again.

Nothing reaches here without an owner read taken after the agent finished
that came back open, so every branch below may assume the issue is still
there. A question earns its announcement, a split is handed on to the
transaction, and a single parks unless an operator's authorization of this
exact candidate stands on the record; this module owns the order of that
authorized settlement, while its steps are owned beside it.

What each verdict earns, what the settlement writes, and the order that
leaves every crash window to the next tick are in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a verdict
the read cleared earns" and "Authorizing one oversized candidate to
publish").
"""
from __future__ import annotations

import logging
from dataclasses import replace

from orchestrator.git.measurement import fingerprint as _fingerprint
from orchestrator.git.worktrees import paths as _worktree_paths
from orchestrator.workflow.late_split import exemption as _exemption
from orchestrator.workflow.late_split.models import LateVerdict
from orchestrator.workflow.stages.decomposition import (
    late_authorization_proof as _late_authorization_proof,
    late_handback as _late_handback,
    late_outcome as _late_outcome,
    late_owner as _late_owner,
    late_park_state as _late_park_state,
    late_reconcile as _late_reconcile,
    late_unsplit as _late_unsplit,
    late_verdict as _late_verdict,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.decomposition.late_result_models import (
    _GuardedSplit,
    _LateAdjudicationRun,
    _LateDisposition,
)
from orchestrator.workflow.stages.implementing import (
    late_approval_reading as _late_approval_reading,
    late_approval_state as _late_approval_state,
    late_publication_state as _late_publication_state,
)

log = logging.getLogger("orchestrator.workflow")


def _settle_adjudication(
    context: _LateContext, finished: _LateAdjudicationRun,
) -> _LateAdjudicationRun:
    """Act on what one guarded run left, if it left a verdict at all.

    A completion that decided nothing has already parked itself and is handed
    straight back. A `single` publishes only where the durable record carries
    an operator's authorization of this exact candidate, so a tick that died
    between the authorization and the settlement finishes it rather than
    asking a human who has already decided.
    """
    adjudication = finished.adjudication
    if finished.disposition != _LateDisposition.DECIDED or adjudication is None:
        return finished
    if adjudication.verdict == LateVerdict.QUESTION:
        _late_verdict._announce(context, adjudication)
        return finished
    if adjudication.verdict == LateVerdict.SPLIT:
        return _handed_split(context, finished)
    if _late_authorization_proof._publishes_unsplit(context):
        return _reconcile_single(context, finished)
    return _late_unsplit._parked_single(context, finished)


def _handed_split(
    context: _LateContext, finished: _LateAdjudicationRun,
) -> _LateAdjudicationRun:
    """Report a split the owner read cleared, for the transaction to take.

    Nothing is created, snapshotted, or superseded here. What travels is the
    generation as the guard left it and the manifest the verdict decided on,
    so the transaction acts on the exact answer that was guarded rather than
    re-reading a pinned comment that has moved on since.
    """
    log.info(
        "issue=#%d late generation %d split into %d children is cleared to "
        "run: its owner was open when the adjudication finished",
        context.issue.number,
        context.generation.generation,
        len(finished.adjudication.children),
    )
    return replace(
        finished,
        generation=context.generation,
        guarded_split=_GuardedSplit(
            generation=context.generation,
            children=finished.adjudication.children,
        ),
    )


def _reconcile_single(
    context: _LateContext, finished: _LateAdjudicationRun,
) -> _LateAdjudicationRun:
    """Exempt exactly the authorized commit and hand the candidate back.

    The hold comes off the pull request it marked and the recorded pull
    request is settled against the measured commit before anything else; a
    failure in either parks. Everything durable goes out in one write ahead
    of the label that hands it on.

    The owner is asked between every one of the steps that follow, and these
    are the barriers in this mode that protect the RECORD rather than an
    effect: the last write drops the cycle entirely, and the sweep that should
    end a cancelled one reads that cycle to decide anything is owed. So a close
    latched during the hold release, the pull-request lookup, the exemption
    write, or the handoff label stops here -- not one step later, where the
    generation the durable receipt would be adopted against no longer exists.

    Latch-only, like the create and the spawn: the claim a full guard writes
    would name `owner_check` over the boundary this tick reached.
    """
    reconciled = (
        _late_reconcile._released_hold(context)
        and _late_reconcile._reconciled_pr(context)
    )
    if not reconciled:
        return _late_outcome._finished(context, _LateDisposition.PARKED)
    ended = _handed_back(context)
    if ended is not None:
        return _late_outcome._finished(context, ended)
    return replace(
        finished,
        disposition=_LateDisposition.SETTLED,
        generation=context.generation,
    )


def _handed_back(context: _LateContext) -> _LateDisposition | None:
    """Record the exemption, hand the label on, and retire the cycle.

    Three requests in the one order a crash in them is safe in, with the
    latch asked between each, so none is reached over a close somebody
    observed. The exemption goes down in one write with the identity of what
    the commit contributes and the publication the handoff owes, since the
    retirement behind them takes the frozen pair and the generation off the
    record.
    """
    stopped = _late_owner._latch_stops(context)
    if stopped is not None:
        return stopped
    _exemption.record_exemption(
        context.state, context.generation.candidate_sha,
    )
    _recorded_identity(context)
    _recorded_debt(context)
    _late_park_state._persist(context)
    stopped = _late_owner._latch_stops(context)
    if stopped is not None:
        return stopped
    return _late_handback._continued(context)


def _recorded_identity(context: _LateContext) -> None:
    """Record WHAT was accepted, beside the commit it was accepted on.

    Taken over the frozen pair this adjudication was run against and never
    over the checkout's head or a base read now. A reading that could not be
    taken records nothing, and the exact-commit exemption beside it stands on
    its own.

    A pair this record cannot name, and a checkout that is not there, are the
    same answer for the same reason. Both are proved long before a verdict is
    settled, so what the guard is really standing in front of is a teardown
    racing this tick -- and running git in a directory that has gone would
    raise here, between the exemption write and the debt beside it.
    """
    generation = context.generation
    worktree = _worktree_paths._worktree_path(
        context.spec, context.issue.number,
    )
    frozen = generation.base_sha and generation.candidate_sha
    if not (frozen and worktree.exists()):
        return
    contribution = _fingerprint._fingerprint_contribution(
        worktree, generation.base_sha, generation.candidate_sha,
    )
    if not contribution.is_fingerprinted:
        log.warning(
            "issue=#%d settles the accepted candidate %s with no semantic "
            "identity (%s); only the exact commit is exempt",
            context.issue.number,
            generation.candidate_sha,
            contribution.failure,
        )
        return
    _exemption.record_semantic_identity(
        context.state,
        base_sha=contribution.base_sha,
        candidate_sha=contribution.candidate_sha,
        fingerprint=contribution.digest,
    )


def _recorded_debt(context: _LateContext) -> None:
    """Record the push this handoff owes, or drop one already paid.

    A candidate the pull request does not already stand on is approved for
    its push, pinned to the settled lease and resting on the adjudication
    basis. A retry finishing an interrupted settlement over a pull request
    already standing on the commit owes no push: recording one would leave a
    debt nothing pays, and a debt on the record freezes this branch out of
    the pre-tick base refresh for the rest of the issue's life. It drops the
    approval and writes the publication receipt the push would have written,
    in the same write.
    """
    if context.already_published:
        _late_approval_state._forget_approval(context.state)
        publication = context.generation.publication
        _late_publication_state._record_publication(
            context.state,
            context.generation.candidate_sha,
            publication.published_sha,
            publication.published_pr_number,
        )
        return
    _late_approval_state._approve(
        context.state,
        context.generation.candidate_sha,
        _settled_lease(context),
        _late_approval_reading.LateApprovalBasis.ADJUDICATION,
    )


def _settled_lease(context: _LateContext) -> str:
    """The head the publication this verdict was taken over is pinned to.

    The retirement takes the generation, and the head it froze, off the
    record before the push this handoff licenses runs in another stage, and
    an unpinned force-push there would adopt whoever moved the pull request
    since the proof as the lease. Empty for a pre-publication verdict, whose
    push has no pull request to be pinned to and takes its own reading.
    """
    if not context.generation.publication.is_complete:
        return ""
    return context.generation.publication.published_sha
