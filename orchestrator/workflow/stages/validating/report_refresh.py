# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The report a rewritten head is owed, asked for and settled with no human.

A rewrite this orchestrator published -- a rebase, a conflict resolution, or
commits a tick found unpushed -- leaves the pull request on a commit
the settled report is not about (`report_rewrite_debt`), and the
reviewer road
would refuse that report and park for a human whose reply only restarts a
report of a commit this orchestrator published itself. So the report hold asks here
once no other report is owed, ahead of every reviewer, and this owner releases
the review, holds it, or asks the developer for the report itself.

A refresh ends the tick even where its report settles, so a refresh's tick runs
no reviewer; what a later tick runs is asked then. What pays the debt, what a
refresh is asked over, and what its run leaves are in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

import logging
from pathlib import Path

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import naming as _naming
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    delivery_records as _delivery_records,
    drift as _drift,
    guards as _guards,
    prompt_context as _prompt_context,
    prompts as _prompts,
    report_docs_lineage as _docs_lineage,
    report_rewrite_debt as _rewrite_debt,
    usage as _usage,
)
from orchestrator.workflow.stages.implementing import (
    late_receipt_damage as _receipt_damage,
    resume as _dev_resume,
    resume_request as _dev_resume_request,
    worktree as _resume_worktree,
)
from orchestrator.workflow.stages.validating import (
    refresh_road as _refresh_road,
    report_refresh_models as _models,
    report_refresh_outcomes as _outcomes,
    report_settlement as _settlement,
    review_report as _review_report,
    state as _validating_state,
)

log = logging.getLogger("orchestrator.workflow")

_DAMAGED_RECEIPT = (
    "the code-publication receipt cannot be read (`{member}`), so no report of "
    "`{head}`, the head this orchestrator rewrote the pull request onto, can be "
    "settled onto it -- repair that field on the pinned comment before you reply"
)

_UNRECEIPTED = (
    "the code-publication receipt does not name `{head}`, the head this "
    "orchestrator rewrote the pull request onto, so no report of it can be "
    "bound to the pull request"
)

_UNFROZEN = (
    "the checkout cannot be frozen on `{head}`, the head this orchestrator "
    "rewrote the pull request onto: {detail}"
)


def _rewrite_holds_the_review(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
) -> bool:
    """Pay a rewritten head's report debt, or hold the reviewer while its report is asked for.

    A head nobody could read holds. A docs commit a final docs pass published
    behind the settled report's approval is such a rewrite though no claim names
    it: where the pull request still stands on that commit, the debt it leaves is
    recorded first and answered as any other. Elsewhere, and where that debt may
    not be recorded (`report_rewrite_debt.records_rewrite`), it holds nothing.
    """
    documented = _docs_lineage.documented_rewrite(state)
    if documented is None and not _rewrite_debt.carries_rewrite_debt(state):
        return False
    head = _review_report._pull_request_head(gh, issue, _rewrite_debt.pinned_pull_request(state))
    if head is None:
        return True
    if documented is not None:
        if documented.rewritten_head != head or not _rewrite_debt.records_rewrite(state, documented):
            return False
        gh.write_pinned_state(issue, state)
    return _answers_the_debt(gh, spec, issue, state, head)


def _answers_the_debt(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    head: str,
) -> bool:
    """Drop the debt the settled report pays, or refresh the report it is owed; whether the review is held.

    A claim neither paid nor owed a refresh of `head` holds nothing here. One
    whose settled report is of neither head it names is owed a refresh only
    over a proved lineage (`_refreshes_a_squashed_report`).
    """
    debt = _rewrite_debt.read_rewrite_debt(state)
    pinned_branch = _naming._resolve_branch_name(state, spec, issue.number)
    if debt is not None and debt.branch != pinned_branch:
        # The refresh would run in the pinned branch's checkout and bind its report there.
        debt = None
    paying = _rewrite_debt.pays_the_debt(state, head)
    if not paying and (debt is None or not debt.owes_a_refresh(state, head)):
        squashed = debt is not None and debt.owes_a_refresh(state, head, squashed=True)
        return squashed and _refreshes_a_squashed_report(gh, spec, issue, state, debt)
    if paying:
        return _waits_for_the_drift_road(gh, issue, state) or _pays_the_debt(gh, issue, state, head)
    delivery = _prompt_context.IssueRequirements.read(issue, state).conversation()
    if _waits_for_the_drift_road(gh, issue, state, delivery):
        return True
    _refreshes_the_report(_models._ReportRefresh(
        gh, spec, issue, state, debt,
        requirements=delivery.requirements_revision,
    ), delivery)
    return True


def _waits_for_the_drift_road(
    gh: GitHubClient, issue: Issue, state: PinnedState, delivery: _delivery_records.IssuePromptDelivery | None = None,
) -> bool:
    """Hold over requirements that moved past the baseline, dropping the note the drift check stands down for."""
    if delivery is None:
        change = _drift._detect_user_content_change(gh, issue, state)
    else:
        change = _drift.compare_requirements_revision(
            gh, issue, state, requirements_revision=delivery.requirements_revision,
        )
    if change is None:
        return False
    _validating_state._discharges_the_owed_round(state)
    gh.write_pinned_state(issue, state)
    log.info(
        "issue=#%d requirements moved past the baseline a report of its "
        "rewritten head answers; holding for the drift road", issue.number,
    )
    return True


def _pays_the_debt(
    gh: GitHubClient, issue: Issue, state: PinnedState, head: str,
) -> bool:
    """Drop a debt the settled report pays once it reads intact where it settled; whether the review is held.

    A location nobody could read holds; a report that re-read refuses holds
    nothing, and the debt stands behind it.
    """
    report, refusal = _review_report._settled_report(
        gh, state, _rewrite_debt.pinned_pull_request(state),
    )
    if report is None:
        return not refusal
    _rewrite_debt.drops_rewrite_debt(state)
    gh.write_pinned_state(issue, state)
    log.info(
        "issue=#%d settled a report of its pull request's head %s; its "
        "rewrite's report debt is paid", issue.number, head[:8],
    )
    return False


def _refreshes_a_squashed_report(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    debt: _rewrite_debt.RewriteDebt,
) -> bool:
    """Refresh the report a proved approval squash or final docs pass leaves owed; whether the review is held.

    Behind the proof come the drift wait and a re-read of the settled report at
    its location, since the proof takes it off the pinned record alone. A
    lineage nothing proves and a report that re-read refuses hold nothing; a
    lineage or a location nobody could read holds with nobody run.
    """
    documented = _docs_lineage.documented_into(state, debt.previous_head) is not None
    proof = _docs_lineage.refresh_verdict(spec, issue.number, state, debt)
    if not proof.proved:
        if proof.holds:
            log.info(
                "issue=#%d could not read the lineage of its approved commit: %s; "
                "holding the review", issue.number, proof.refusal,
            )
        return proof.holds
    delivery = _prompt_context.IssueRequirements.read(issue, state).conversation()
    if _waits_for_the_drift_road(gh, issue, state, delivery):
        return True
    report, refusal = _review_report._settled_report(
        gh, state, _rewrite_debt.pinned_pull_request(state),
    )
    if report is None:
        return not refusal
    _refreshes_the_report(_models._ReportRefresh(
        gh, spec, issue, state, debt,
        requirements=delivery.requirements_revision,
        approved=report.source_sha,
        documented=documented,
    ), delivery)
    return True


def _refreshes_the_report(refresh: _models._ReportRefresh, delivery: _delivery_records.IssuePromptDelivery) -> None:
    """Ask the developer for a fresh report of the rewritten head, over a world frozen first.

    A refusal parks before anything runs; a reading nobody could take holds.
    """
    frozen = _frozen_checkout(refresh)
    if isinstance(frozen, str):
        refresh.parks(frozen)
    if not isinstance(frozen, Path):
        return
    log.info(
        "issue=#%d PR #%d stands on %s, which this orchestrator rewrote from "
        "%s; asking the developer for a report of it",
        refresh.issue.number, refresh.debt.pr_number, refresh.head[:8],
        refresh.debt.previous_head[:8],
    )
    road = _refresh_road.road(refresh, frozen)
    worktree, agent_result, paused = _dev_resume._resume_dev_with_text(_dev_resume_request._DevResumeRequest(
        refresh.gh, refresh.spec, refresh.issue, refresh.state,
        _prompts._build_report_refresh_prompt(
            delivery.issue_text, refresh.debt.previous_head, refresh.head, refresh.approved,
            documented=refresh.documented,
        ),
        delivery=delivery,
        completion=road,
    ))
    if _guards._ignore_if_never_invoked(refresh.issue, agent_result) or paused:
        return
    if _guards._ignore_if_interrupted(refresh.issue, agent_result):
        return
    refresh.state.set(_pinned_keys.LAST_AGENT_ACTION_AT, _usage._now_iso())
    _outcomes._disposes_the_refresh(refresh, worktree, agent_result, road.returned_over(agent_result))


def _frozen_checkout(refresh: _models._ReportRefresh) -> Path | str | None:
    """The checkout the report is asked about the rewritten head in; why it cannot be, or None where unread.

    The receipt first, whole and then by the commit it names, since it costs
    no request. Then the checkout the resume will run in, reused where it
    stands -- a clean tree is proved there, not assumed of a directory put back
    in its place. The branch and a checkout standing there are admitted
    before any of it, since every refusal here parks over that checkout.
    """
    _resume_worktree._admitted_resume(refresh.spec, refresh.issue, refresh.state)
    damaged = _receipt_damage._damaged_receipt(refresh.state)
    if damaged:
        return _DAMAGED_RECEIPT.format(member=damaged, head=refresh.head)
    if _settlement._receipt_commit(refresh.state) != refresh.head:
        return _UNRECEIPTED.format(head=refresh.head)
    worktree = _resume_worktree._ensure_resume_worktree(
        refresh.spec, refresh.issue, refresh.state,
    )
    detail = _outcomes._checkout_refusal(worktree, refresh.head)
    if detail:
        return _UNFROZEN.format(head=refresh.head, detail=detail)
    return None if detail is None else worktree
