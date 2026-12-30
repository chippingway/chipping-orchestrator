# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether the settled report's approved commit is the one this orchestrator squashed into the head a rewrite replaced.

The proof rests on the approval squash's own recorded carry of verification
evidence onto the head it published, read through the evidence domain's readers
wherever this issue still keeps it. Reading it changes nothing: no record is
written or dropped.

What has to agree for PROVED, what proves nothing, which readings DEFER or
HOLD, and what the validating report hold does with each are in
`docs/state-machine.md#pinned-state` ("The rewritten-head report debt").
"""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import paths as _worktree_paths
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    report_records as _report_records,
    report_rewrite_debt as _rewrite_debt,
    report_settlement_state as _settlement,
    verification_record_state as _evidence_record_state,
    verification_records as _evidence_records,
    verification_settlement_state as _evidence_settlement,
    verification_world as _world,
)
from orchestrator.workflow.engine.report_evidence_models import ReportEvidence, ReportEvidenceVerdict
from orchestrator.workflow.engine.review_subjects import ReviewReport, ReviewSubject

_PROVED = ReportEvidence(ReportEvidenceVerdict.PROVED)

_UNRECORDED = ReportEvidence(
    ReportEvidenceVerdict.DEFER,
    "no rewrite debt and settled report both read",
)

_UNEXPLAINED = ReportEvidence(
    ReportEvidenceVerdict.DEFER,
    "the rewrite debt is not about the pinned pull request, its head, and the settled report's branch",
)

_UNSQUASHED = ReportEvidence(
    ReportEvidenceVerdict.DEFER,
    "no recorded approval squash carried the settled report onto the head it is asked about",
)

_RETREED = ReportEvidence(
    ReportEvidenceVerdict.DEFER,
    "the approved commit and the squash no longer read as the tree the squash recorded",
)

_NO_CHECKOUT = ReportEvidence(
    ReportEvidenceVerdict.HOLD,
    "the checkout the squash's trees are read in is not on this host",
)

_UNREAD_TREE = ReportEvidence(
    ReportEvidenceVerdict.HOLD,
    "the approved commit or the squash could not be read",
)


def lineage_verdict(
    spec: _config_models.RepoSpec, issue_number: int, state: PinnedState, head: str,
) -> ReportEvidence:
    """Whether `state`'s settled report was squashed by this orchestrator into the head its rewrite debt replaced.

    `head` is the commit the pinned pull request stands on, which the debt
    has to name as the head its rewrite published. PROVED where the pinned
    records agree and the checkout of `issue_number` reads both commits as
    the recorded tree; DEFER for no proof; HOLD for a tree nobody could read.
    The carry is held to the review of the settled report itself
    (`_reported_review`).
    """
    debt = _rewrite_debt.read_rewrite_debt(state)
    settled = _settlement.read_current_report(state)
    if debt is None or settled is None:
        return _UNRECORDED
    explained = (_rewrite_debt.pinned_pull_request(state), head, settled.subject.pr_number, settled.subject.branch)
    if explained != (debt.pr_number, debt.rewritten_head, debt.pr_number, debt.branch):
        return _UNEXPLAINED
    return squash_verdict(spec, issue_number, state, debt.previous_head, _reported_review(settled))


def squash_verdict(
    spec: _config_models.RepoSpec, issue_number: int, state: PinnedState, squash: str, review: dict,
) -> ReportEvidence:
    """Whether the commit `review` is about is the one this orchestrator's approval squash published `squash` over.

    `review` is the recorded review subject the carry has to answer for,
    exactly as `review_subjects` spells it. It is passed rather than read off
    the settled report because a round an operator's grant bought was given
    requirements past that report's own. The proof takes a carry `state` keeps of exactly
    that review onto `squash`, tested on the commit the review is about,
    under its requirements, on the settled report's repository, pull request,
    and branch (`_is_the_squash`), and the checkout of `issue_number` reading
    both commits as the tree a carry recorded. PROVED, DEFER, or HOLD as
    `lineage_verdict` answers them -- DEFER too where no settled report reads.
    """
    settled = _settlement.read_current_report(state)
    approved = ReviewSubject.commit_recorded_in(review)
    carried = () if settled is None else _carries(state)
    trees = {binding.tested_tree for binding in carried if _is_the_squash(binding, settled, squash, review)}
    if not (trees and approved):
        return _UNSQUASHED
    return _trees_verdict(_worktree_paths._worktree_path(spec, issue_number), approved, squash, trees)


def _reported_review(settled: _report_records.CurrentReport) -> dict:
    """The review subject of `settled` itself: about its own commit, under the requirements it was written against."""
    reported = settled.subject
    return ReviewSubject(
        pr_number=reported.pr_number,
        commit=reported.source_sha,
        requirements_revision=reported.requirements_revision,
        report=ReviewReport(
            text="",
            report_revision=settled.report_revision,
            content_revision=settled.content_revision,
            source_sha=reported.source_sha,
            requirements_revision=reported.requirements_revision,
            location=settled.location,
        ),
    ).recorded()


def _carries(state: PinnedState) -> Iterator[_evidence_records.EvidenceBinding]:
    """The binding of every evidence record `state` keeps that carried a run onto a head it did not run on.

    The transaction owed, the current evidence, and every history entry, each
    read by its own reader, so a record nobody can read -- a history that
    will not read included -- is no carry.
    """
    kept = (
        _evidence_record_state.read_pending_evidence(state),
        _evidence_settlement.read_current_evidence(state),
        *(_evidence_settlement.read_evidence_history(state) or ()),
    )
    for record in kept:
        if record is not None and record.binding.tested_sha != record.binding.target.target_head:
            yield record.binding


def _is_the_squash(
    binding: _evidence_records.EvidenceBinding,
    settled: _report_records.CurrentReport,
    squash: str,
    review: dict,
) -> bool:
    """Whether `binding` is the approval squash's carry of `review` onto `squash`.

    The review is the one the carry answers for, exactly, and about the
    commit that was tested, which only the approval squash's carry records;
    the carry answers for `squash` on the settled report's repository, pull
    request, and branch, under the requirements that review was given.
    """
    reported = settled.subject
    carried = binding.target.publication
    return (
        carried.repo_slug, carried.pr_number, carried.branch, carried.source_sha,
        carried.requirements_revision, binding.tested_sha, binding.target.subject,
    ) == (
        reported.repo_slug, reported.pr_number, reported.branch, squash,
        ReviewSubject.requirements_recorded_in(review), ReviewSubject.commit_recorded_in(review), review,
    )


def _trees_verdict(worktree: Path, approved: str, squash: str, trees: set[str]) -> ReportEvidence:
    """Whether `worktree` reads `approved` and `squash` as one of the `trees` a carry recorded.

    Each commit is read as the evidence proof reads one (`verification_world.tree_of`).
    """
    if not worktree.exists():
        return _NO_CHECKOUT
    approved_tree = _world.tree_of(worktree, approved)
    squash_tree = _world.tree_of(worktree, squash)
    if not (approved_tree and squash_tree):
        return _UNREAD_TREE
    if approved_tree != squash_tree or approved_tree not in trees:
        return _RETREED
    return _PROVED
