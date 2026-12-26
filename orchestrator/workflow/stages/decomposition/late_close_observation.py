# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Persist and adopt closes observed while late-cycle work or retirement is in flight.

Receipt claims serialize posts and scans. A later reopen cannot erase a
close already observed, and a receipt over a retired cycle reconstructs its
cancellation before any new work can start.

The receipts, their claims, and the cycle each close is tied to are in
`docs/state-machine.md#stage-handlers` ("Closed-owner cleanup sweep").
"""
from __future__ import annotations

import contextlib
import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github import (
    client as _client,
    issues as _issues,
    pinned_state as _pinned_state,
)
from orchestrator.workflow.engine import (
    comments as _comments,
    observation_receipts as _observation_receipts,
    observations as _observations,
    record_admission as _record_admission,
)
from orchestrator.workflow.late_split import (
    endings as _endings,
    models as _late_models,
    state as _late_state,
)
from orchestrator.workflow.stages.decomposition import (
    late_cancellation_state as _late_cancellation_state,
    late_close_reading as _late_close_reading,
)

log = logging.getLogger("orchestrator.workflow")

# What a receipt's post does over a record admission refuses.
_RECEIPT_WITHHELD = f"posting no close receipt and keeping the observation, {_record_admission.LEFT_STANDING}"

_OBSERVED_CLOSE_NOTICE = (
    ":no_entry: **Cancelled.** This issue was observed closed while its "
    "oversized committed candidate was still being worked, so late-split "
    "cycle {cycle} is cancelled: nothing further is adjudicated, created, or "
    "activated for it.\n\nReopening the issue does not resume that cycle. "
    "What it already put on this repository is settled by a later pass and "
    "the issue ends on `rejected`, which an operator removes to authorize a "
    "fresh attempt.\n\n{marker}"
)


def _record_observed_close(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    *,
    polled: Issue | None = None,
) -> bool:
    """Write down, on the thread, a close no pass could be handed.

    Skipped where there is nothing to end: an owner with no cycle, and one
    whose record already carries the mark. Skipped too where the thread
    already says it, or where this reading already put one there for the
    cycle the record still names, which costs no thread walk. An attempt
    that fails is logged, not raised, and the reading is kept.

    Answers whether the reading is one a later pass still has to be handed,
    off the SAME record read the receipt was written from. A read that
    established nothing, or a record admission refuses, keeps the reading.

    `polled` is the object the caller already has, where it has one.
    """
    claim = _observation_receipts.claim_receipt_post(spec.slug, issue_number)
    if claim is None:
        return _late_close_reading._owns_a_live_cycle(gh, spec, issue_number) is not False
    try:
        cycle, said = _observed_close_posted(
            gh, spec, issue_number, polled=polled, landed=claim.landed,
        )
    except Exception:
        log.exception(
            "repo=%s issue=#%d observed closed, but the receipt saying so "
            "could not be posted; the observation is held in memory only "
            "until a later poll gets one onto the thread, and a restart "
            "before then would lose it",
            spec.slug, issue_number,
        )
        _observation_receipts.release_receipt_post(claim)
        return True
    if said and cycle not in {None, claim.landed}:
        _observation_receipts.receipt_written(claim, cycle)
    else:
        _observation_receipts.release_receipt_post(claim)
    return cycle is not None or not said


def _observed_close_posted(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    *,
    polled: Issue | None = None,
    landed: int | None = None,
) -> tuple[int | None, bool]:
    """Post this cycle's close receipt, unless something already says it.

    Answers which cycle the record names for this observation, and whether
    the receipt is discharged: the post landed, the thread already carries it,
    this reading's own receipt for that very cycle is already there
    (`landed`), or there is nothing for it to say -- an owner with no cycle a
    close would end, which is a state no later reader needs a receipt for and
    the caller drops the reading on. A record admission refuses names no cycle
    and discharges nothing (`None, False`).

    A close that is not this cycle's to post for is answered for and NOT
    discharged, since a later close may yet be: one whose record moved
    between the two record reads that confirm it, or one the latch does not
    end (`close_ends`).
    """
    issue = gh.get_issue(issue_number) if polled is None else polled
    state = gh.read_pinned_state(issue)
    cycle = _late_close_reading._ending_cycle(spec, issue_number, state)
    if cycle in {None, landed}:
        return cycle, not _record_admission.refuses(state, _RECEIPT_WITHHELD)
    standing = _issues.issue_is_closed(issue) and _issues.issue_is_closed(gh.get_issue(issue_number))
    if _late_close_reading._ending_cycle(spec, issue_number, gh.read_pinned_state(issue)) != cycle:
        return cycle, False
    if standing:
        _observations.scope_close(spec.slug, issue_number, cycle)
    if not _observations.close_ends(spec.slug, issue_number, cycle, repo_id=gh.repo_id):
        return cycle, False
    marker = _late_close_reading._observed_close_marker(issue_number, cycle)
    if _comments.said_under(gh, issue, marker) is not None:
        return cycle, True
    gh.comment(issue, _OBSERVED_CLOSE_NOTICE.format(
        cycle=cycle, marker=marker,
    ))
    log.warning(
        "repo=%s issue=#%d observed closed while a worker held it; its late "
        "cycle %d is cancelled and the thread now says so",
        spec.slug, issue_number, cycle,
    )
    return cycle, True


def _mark_observed_close(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
    read_at: int | None,
) -> bool:
    """Mark a live cycle on an issue the POLL read closed, and say if the tick stops.

    Nothing to do where the record carries no cycle or already carries the
    mark, which is every closed issue but the narrow window this exists for.

    `read_at` is the moment the poll read before listing. A close that cannot
    be tied to the record's cycle leaves the cycle live, but
    the handler is not run either, since its barriers would read the latch as
    a close of this cycle: the tick stops, and the cleanup pass the latch
    routes the issue to settles it.
    """
    generation = _late_state.read_late_generation(state)
    if not generation.is_present or generation.cancelled:
        return False
    _observations.observe_close(spec.slug, issue.number, read_at, fresh=True)
    if not (_issues.issue_is_closed(issue) or _observations.close_ends(
        spec.slug, issue.number, generation.cycle_id, repo_id=gh.repo_id,
    )):
        log.info(
            "repo=%s issue=#%s was read closed by the poll and is open again "
            "on cycle %d, which that close cannot be tied to; leaving the "
            "cycle live and the issue to the cleanup pass that settles the "
            "reading",
            spec.slug, issue.number, generation.cycle_id,
        )
        return True
    log.warning(
        "issue=#%s was read closed by the poll that classified it and wears "
        "a LIVE late cycle; ending cycle %d rather than dispatching it on a "
        "reading a reopen has since taken away",
        issue.number, generation.cycle_id,
    )
    _late_cancellation_state._marked(gh, issue, state, generation)
    return False


def _closed_under_a_label(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    generation: _late_models.LateGeneration,
) -> _late_models.LateGeneration:
    """Mark a live cycle whose owner this dispatch can see is already closed.

    This is the FRESH reading, taken of the issue the worker refetched. The
    poll's own is bound to the task and applied by `_mark_observed_close`
    ahead of this guard.
    """
    if generation.cancelled or not _issues.issue_is_closed(issue):
        return generation
    log.warning(
        "issue=#%s is closed and wears %r over a LIVE late cycle; ending "
        "cycle %d rather than leaving it for a label that would not",
        issue.number, gh.workflow_label(issue), generation.cycle_id,
    )
    return _late_cancellation_state._marked(gh, issue, state, generation)


def _inherited_close(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
    generation: _late_models.LateGeneration,
) -> _late_models.LateGeneration:
    """Adopt a close a process that is gone observed and never settled.

    The mark is written inside the walk's claim, so a walk or a mark that
    raises hands the claim back and fails the tick where it stands.
    """
    if generation.cancelled:
        return generation
    with _observation_receipts.scanning_receipt(
        spec.slug, issue.number, generation.cycle_id, repo_id=gh.repo_id,
    ) as walked:
        if not walked:
            return generation
        marker = _late_close_reading._observed_close_marker(issue.number, generation.cycle_id)
        if _comments.said_under(gh, issue, marker) is None:
            return generation
        log.warning(
            "repo=%s issue=#%s carries a receipt for a close its own record "
            "never recorded; adopting that observation and ending cycle %d",
            spec.slug, issue.number, generation.cycle_id,
        )
        return _late_cancellation_state._marked(gh, issue, state, generation)


def _latched_close_ends(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
) -> bool:
    """Mark a latched close on this owner, and say whether the walk stops.

    Marking is the whole of what happens here: every gate below reads the
    mark, and the ending settles what the remote is still owed.

    True only where there is a cycle to end, and where the latched close ends
    THIS one (`close_ends`). An umbrella the initial decomposer made carries
    no generation, and the ordinary terminals own a close latched against it.
    """
    generation = _late_state.read_late_generation(state)
    if not generation.is_present or not _observations.close_ends(
        spec.slug, issue.number, generation.cycle_id, repo_id=gh.repo_id,
    ):
        return False
    log.warning(
        "repo=%s issue=#%s was observed closed while its children were being "
        "walked; ending cycle %d rather than acting on that walk",
        spec.slug, issue.number, generation.cycle_id,
    )
    _late_cancellation_state._marked(gh, issue, state, generation)
    return True


def _retired_close_adopted(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
) -> _late_models.LateGeneration | None:
    """Put back a cycle a retirement dropped, if a close was seen inside it.

    The latch answers first, and costs nothing, for a close held scoped to
    the very cycle the record says it retired.
    Only its SCOPE answers: the record keeps the correlation long after its
    window closed, so a close nothing tied to a cycle would reconstruct a
    split that already finished.

    The cycle goes back with the ledgers the retirement carried across and an
    identity rebuilt beside them -- see `_reconstructed`, which is what makes
    the ending REPORTABLE as well as runnable.

    Marked here rather than left for the inherited-close scan behind it,
    because the two share one claim: this walk is the one that answered, so
    it is the one that records what it found. What comes back is a record
    that already says the cycle is over, and the ending below runs from it
    like any other.

    None wherever there is nothing to adopt: a record no retirement wrote, a
    thread that carries no receipt for the cycle it names, or a walk this
    process no longer owes. A walk or a mark that raises hands the claim back.
    """
    retired = _endings.read_retired_cycle(state)
    if retired is None:
        return None
    scoped = _observations.close_scope(spec.slug, issue.number) == retired
    walk = contextlib.nullcontext(True) if scoped else _observation_receipts.scanning_receipt(
        spec.slug, issue.number, retired, repo_id=gh.repo_id,
    )
    with walk as walked:
        if not (scoped or walked and _comments.said_under(
            gh, issue, _late_close_reading._observed_close_marker(issue.number, retired),
        ) is not None):
            return None
        log.warning(
            "repo=%s issue=#%s carries a close observed inside the write that "
            "retired cycle %d; putting that cycle back so the ending has "
            "something to run from",
            spec.slug, issue.number, retired,
        )
        return _late_cancellation_state._marked(
            gh, issue, state,
            _late_cancellation_state._reconstructed(issue, state, retired),
        )
