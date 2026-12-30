# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether the settled report's approved commit is what a final docs pass documented into the head a rewrite replaced.

A final docs pass that publishes a docs commit leaves the settled report about
the commit the reviewer was handed, while its completion records the docs commit
apart (`final_docs_records`). `lineage_verdict` proves the two linked where a
rewrite then replaces the docs commit, `refresh_verdict` picks between this
proof and the approval squash's (`report_squash_lineage`), and
`documented_rewrite` gives the rewrite the docs commit itself is. None of them
writes a record.

What each verdict rests on, and when a docs commit leaves a claim of its own, is
in `docs/state-machine.md#pinned-state` ("The rewritten-head report debt").
"""
from __future__ import annotations

from orchestrator.config import models as _config_models
from orchestrator.git.verification import objects as _verification_objects
from orchestrator.git.worktrees import paths as _worktree_paths
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    final_docs_records as _final_docs,
    report_rewrite_debt as _rewrite_debt,
    report_settlement_state as _settlement,
    report_squash_lineage as _squash_lineage,
)
from orchestrator.workflow.engine.report_evidence_models import ReportEvidence, ReportEvidenceVerdict
from orchestrator.workflow.engine.review_subjects import ReviewSubject

_PROVED = ReportEvidence(ReportEvidenceVerdict.PROVED)

_UNEXPLAINED = ReportEvidence(
    ReportEvidenceVerdict.DEFER,
    "no rewrite debt about the pinned pull request, its head, and the settled report's branch reads",
)

_UNDOCUMENTED = ReportEvidence(
    ReportEvidenceVerdict.DEFER,
    "no final-documentation completion names the head the rewrite replaced as the docs commit it completed on",
)

_UNCOVERED = ReportEvidence(
    ReportEvidenceVerdict.DEFER,
    "the approval the completion followed does not cover the settled report, about the commit it is about",
)

_UNDESCENDED = ReportEvidence(
    ReportEvidenceVerdict.DEFER,
    "the docs commit does not descend from the head its pass was entered on",
)

_NO_CHECKOUT = ReportEvidence(
    ReportEvidenceVerdict.HOLD,
    "the checkout the docs commit's lineage is read in is not on this host",
)

_UNREAD_DESCENT = ReportEvidence(
    ReportEvidenceVerdict.HOLD,
    "whether the docs commit descends from the head its pass was entered on could not be read",
)


def documented_rewrite(state: PinnedState) -> _rewrite_debt.RewriteDebt | None:
    """The rewrite a final docs pass's docs commit is of the head that pass was entered on; None where none is owed.

    Only where no debt is claimed at all -- a standing claim is the debt's own
    to answer -- the completion reads whole and published a docs commit, and
    the approval it followed covers the settled report exactly. The rewrite
    is on the settled report's pull request and branch. Nothing is staged here: the
    caller holds it to the head the pull request stands on and records it.
    """
    if _rewrite_debt.carries_rewrite_debt(state):
        return None
    final = _final_docs.read_final_docs(state)
    settled = _settlement.read_current_report(state)
    if final is None or settled is None or final.final_head == final.entry_head:
        return None
    if not _covers(final, settled):
        return None
    return _rewrite_debt.RewriteDebt(
        pr_number=settled.subject.pr_number,
        branch=settled.subject.branch,
        previous_head=final.entry_head,
        rewritten_head=final.final_head,
    )


def documented_into(state: PinnedState, previous_head: str) -> _final_docs.FinalDocs | None:
    """The completion whose pass published `previous_head` as its docs commit, read whole; None where there is none.

    A completion that published nothing completed on the head it was entered
    on, which is the squash's own lineage to prove rather than this one's.
    """
    final = _final_docs.read_final_docs(state)
    if final is None or final.final_head != previous_head or final.final_head == final.entry_head:
        return None
    return final


def lineage_verdict(
    spec: _config_models.RepoSpec, issue_number: int, state: PinnedState, head: str,
) -> ReportEvidence:
    """Whether `state`'s settled report was documented by this orchestrator into the head its rewrite debt replaced.

    `head` is as `report_squash_lineage.lineage_verdict` takes it. PROVED; DEFER for no proof;
    HOLD for a checkout not here, or a tree or history git would not read.
    """
    debt = _explained_debt(state, head)
    if debt is None:
        return _UNEXPLAINED
    final = documented_into(state, debt.previous_head)
    if final is None:
        return _UNDOCUMENTED
    if not _covers(final, _settlement.read_current_report(state)):
        return _UNCOVERED
    if final.entry_head != final.approved_commit:
        squashed = _squash_lineage.squash_verdict(spec, issue_number, state, final.entry_head, final.approved)
        if not squashed.proved:
            return squashed
    return _descent_verdict(spec, issue_number, final)


def refresh_verdict(
    spec: _config_models.RepoSpec, issue_number: int, state: PinnedState, debt: _rewrite_debt.RewriteDebt,
) -> ReportEvidence:
    """The lineage proof a refresh of `debt` stands on: this pass's where it replaced a docs commit, else the squash's.

    Either is asked of the head the debt's rewrite published.
    """
    if documented_into(state, debt.previous_head) is not None:
        return lineage_verdict(spec, issue_number, state, debt.rewritten_head)
    return _squash_lineage.lineage_verdict(spec, issue_number, state, debt.rewritten_head)


def _explained_debt(state: PinnedState, head: str) -> _rewrite_debt.RewriteDebt | None:
    """The debt `state` records over the pinned pull request's `head`, on the settled report's pull request and branch.

    None where no debt or settled report reads, or where the debt names another
    of any of these.
    """
    debt = _rewrite_debt.read_rewrite_debt(state)
    settled = _settlement.read_current_report(state)
    if debt is None or settled is None:
        return None
    explained = (_rewrite_debt.pinned_pull_request(state), head, settled.subject.pr_number, settled.subject.branch)
    recorded = (debt.pr_number, debt.rewritten_head, debt.pr_number, debt.branch)
    return debt if explained == recorded else None


def _covers(final: _final_docs.FinalDocs, settled) -> bool:
    """Whether the approval `final` followed is of the report `settled`: pull request, revision, digest, and commit."""
    covered = (*(ReviewSubject.identity_recorded_in(final.approved) or ()), final.approved_commit)
    reported = (settled.subject.pr_number, settled.report_revision, settled.content_revision)
    return covered == (*reported, settled.subject.source_sha)


def _descent_verdict(
    spec: _config_models.RepoSpec, issue_number: int, final: _final_docs.FinalDocs,
) -> ReportEvidence:
    """Whether the docs commit `final` completed on has the head its pass was entered on in its history."""
    worktree = _worktree_paths._worktree_path(spec, issue_number)
    if not worktree.exists():
        return _NO_CHECKOUT
    descends = _verification_objects._descends(worktree, final.entry_head, final.final_head)
    if descends is None:
        return _UNREAD_DESCENT
    return _PROVED if descends else _UNDESCENDED
