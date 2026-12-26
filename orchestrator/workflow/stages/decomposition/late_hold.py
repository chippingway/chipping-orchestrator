# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Reconcile and apply the holds a late candidate puts on its pull request.

The pinned write recording the pull-request identity, head, and description
is attempted before the edit. Unknown holds and displaced descriptions are
never overwritten; a moved head is reported while the recorded hold remains
anchored. Which pull request is held, and why each refusal below holds, is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a late
adjudication is asked, and what it may answer").
"""
from __future__ import annotations

import logging
from dataclasses import replace

from github.Issue import Issue

from orchestrator.github import pinned_refusal as _pinned_refusal
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.decomposition import (
    late_hold_reading as _late_hold_reading,
    late_hold_release as _late_hold_release,
    late_hold_text as _late_hold_text,
    late_session as _late_session,
)
from orchestrator.workflow.stages.decomposition.late_models import (
    _HeldPr,
    _HeldPrHold,
)

log = logging.getLogger("orchestrator.workflow")


def _reconcile_hold(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    generation: LateGeneration,
) -> _HeldPrHold:
    """Bring this generation's hold on any reusable pull request up to date.

    Four answers. Nothing to hold -- no pull request this generation can
    name, one it may not mark, or one that is no longer open -- leaves the
    generation exactly as it arrived with no flag set. A reconciled hold
    reports `held`. A refusal reports `failed`: among them a pull request that
    could not be read or whose provenance could not be established, one
    already wearing a hold nothing preserved a body for, and an edit or
    preserving write that raised. An open pull request wearing a description
    that is neither this cycle's hold nor the body this issue recorded is
    left alone and reports `displaced`.

    The pull request is fetched ONCE and everything is decided about that one
    snapshot -- what it may be, its state, the head it stands on, and the body
    preserved from it.

    A hold left on a pull request this record has since moved off is settled
    BEFORE any of that -- released first, the new one taken after.
    """
    settled = _late_hold_release._settled_stale_hold(gh, issue, generation)
    if settled is None:
        return _late_hold_reading._refused(generation)
    return _reconciled_target(gh, issue, state, settled)


def _reconciled_target(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    generation: LateGeneration,
) -> _HeldPrHold:
    """Reconcile the hold on whichever pull request this record now names.

    Reached with the hold's slot free of anything stale, so the pull request
    chosen here is the one the record means and there is no second one to
    settle first.
    """
    pr_number = _late_hold_reading._hold_subject(state, generation)
    if pr_number is None:
        return _HeldPrHold(generation=generation)
    held_pr = _late_hold_reading._readable_held_pr(gh, issue, pr_number)
    if held_pr is None:
        return _late_hold_reading._refused(generation)
    if not _late_hold_reading._may_be_held(gh, issue, state, generation, held_pr):
        return _HeldPrHold(generation=generation)
    if held_pr.pr_state != _late_hold_release._OPEN_PR_STATE:
        log.info(
            "issue=#%d PR #%d is not open; leaving the frozen candidate and "
            "any recorded hold exactly as they are",
            issue.number, pr_number,
        )
        return _HeldPrHold(generation=generation)
    return _reconciled_hold(gh, issue, state, generation, held_pr)


def _reconciled_hold(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    generation: LateGeneration,
    held_pr: _HeldPr,
) -> _HeldPrHold:
    """Decide what an open pull request needs: a retry, refusal, or hold.

    A body already carrying a hold this issue preserved no original for is
    refused rather than captured as somebody's description.
    """
    if (
        generation.plan_pr_number == held_pr.number
        and generation.plan_pr_body is not None
    ):
        _report_moved_head(issue, generation, held_pr)
        return _applied_hold(gh, issue, generation, held_pr)
    if _late_hold_text._HOLD_PREFIX in held_pr.body:
        log.error(
            "issue=#%d PR #%d already carries a late hold this issue "
            "preserved no body for; refusing to overwrite it",
            issue.number, held_pr.number,
        )
        return _late_hold_reading._refused(generation)
    return _taken_hold(gh, issue, state, generation, held_pr)


def _report_moved_head(
    issue: Issue, generation: LateGeneration, held_pr: _HeldPr,
) -> None:
    """Say when the change under this hold is not the one it was taken on.

    Said and nothing more: the hold stands, and the recorded head is left as
    the reading it was.

    Nothing is said for a hold recorded without a head. That can only be a
    record an older binary wrote -- a head this one cannot name refuses the
    capture rather than being recorded absent -- and the pull request under
    such a record has moved or not moved against a reading nobody took.
    """
    if not generation.plan_pr_head:
        return
    if generation.plan_pr_head == held_pr.head_sha:
        return
    log.info(
        "issue=#%d PR #%d has moved from %s to %s under this cycle's hold; "
        "the hold stands and the recorded reading is kept",
        issue.number, held_pr.number, generation.plan_pr_head,
        held_pr.head_sha or "an unreadable head",
    )


def _taken_hold(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    generation: LateGeneration,
    held_pr: _HeldPr,
) -> _HeldPrHold:
    """Record the identity, the head, and the body, then apply the hold.

    All three are staged into one pinned write attempted before the edit. A
    head this reading could not name, a description too long to preserve
    beside the run record the next write has to make, and a write raising an
    ordinary exception each refuse the hold with nothing edited.
    `RecordRefused` propagates, and a write the pinned writer declines without
    raising goes on to the edit.
    """
    if not held_pr.head_sha:
        log.error(
            "issue=#%d PR #%d names no head this reading could use; "
            "refusing to hold a description it could record no head for",
            issue.number, held_pr.number,
        )
        return _late_hold_reading._refused(generation)
    holding = replace(
        generation,
        plan_pr_number=held_pr.number,
        plan_pr_head=held_pr.head_sha,
        plan_pr_body=held_pr.body,
    )
    prospective = PinnedState(state_data=dict(state.state_data))
    _late_state.write_late_generation(prospective, holding)
    if not _late_session._holdable(prospective.state_data, holding):
        log.error(
            "issue=#%d cannot preserve the body of PR #%d and still "
            "record the run; refusing to hold it",
            issue.number, held_pr.number,
        )
        return _late_hold_reading._refused(generation)
    _late_state.write_late_generation(state, holding)
    try:
        gh.write_pinned_state(issue, state)
    except _pinned_refusal.RecordRefused:
        # A record admission refuses is the dispatcher's to answer, not this catch's.
        raise
    except Exception:
        log.exception(
            "issue=#%d could not preserve the body of PR #%d; refusing "
            "to hold it", issue.number, held_pr.number,
        )
        return _late_hold_reading._refused(generation)
    return _applied_hold(gh, issue, holding, held_pr)


def _applied_hold(
    gh: GitHubClient,
    issue: Issue,
    generation: LateGeneration,
    held_pr: _HeldPr,
) -> _HeldPrHold:
    """Write the hold over a body this issue wrote or preserved, and no other.

    The one place the retry is made idempotent, and the one place a crash is
    told apart from a human. Four bodies can be on the pull request when this
    runs, and each answers differently:

    * this cycle's hold, VERBATIM -- the edit already landed, so the retry
      does nothing rather than editing a second time;
    * the description recorded beside the identity -- exactly what a crash
      between the persist and the edit leaves behind, and the first
      application besides;
    * this cycle's hold in the other current spelling, which is a record
      that crossed publication mid-cycle: the notice is ours and stands, so
      it is rewritten in the side the record now names by the very edit that
      would have applied a fresh one;
    * anything else -- a human writing over the notice, or a hold in a
      spelling this binary never writes -- is left alone, reported displaced.

    A generation that advanced needs no case of its own: the hold is keyed to
    the cycle and quotes nothing that moves inside one, so a re-measured
    candidate leaves its pull request wearing the same body this reconstructs.
    """
    if held_pr.body == _late_hold_text._hold_body(generation):
        return _HeldPrHold(generation=generation, held=True)
    if not _late_hold_text._wears_our_hold(generation, held_pr.body) and (
        held_pr.body != generation.plan_pr_body
    ):
        log.warning(
            "issue=#%d PR #%d carries a description this issue did not "
            "displace; leaving it alone and reporting the hold displaced",
            issue.number, held_pr.number,
        )
        return _HeldPrHold(
            generation=generation,
            displaced=held_pr.pr_state == _late_hold_release._OPEN_PR_STATE,
        )
    try:
        gh.edit_pr_body(held_pr.pull_request, _late_hold_text._hold_body(generation))
    except Exception:
        log.exception(
            "issue=#%d could not hold PR #%d",
            issue.number, held_pr.number,
        )
        return _late_hold_reading._refused(generation)
    return _HeldPrHold(generation=generation, held=True)
