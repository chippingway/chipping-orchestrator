# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The record one finished run's report outcome earns, minted before it is recorded.

What is minted is the run's own half and no more. Which pull request the report
goes onto, on which branch, standing on which commit, is settled by the
publication that follows and is bound onto the record there. The requirements
revision is the exception and belongs to the run (`report_requirements`), so a
report held back by a failed push is still stamped with the requirements it
answers rather than with an edit it never saw.

What a report supersedes, how its revision is numbered, and why recording it is
decided on the records it was minted from is in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.github.pull_request_reports import ReportLocation
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    report_delivery_state as _delivery_state,
    report_outcome_models as _outcome_models,
    report_outcomes as _outcomes,
    report_record_state as _record_state,
    report_records as _records,
    report_settlement_state as _settlement,
)

log = logging.getLogger("orchestrator.workflow")

# The records a report is minted from: the report records
# (`report_commits.REPORT_RECORDS`), and the requirements
# baseline it is stamped with where its run named none. Recording one is decided
# on these beside what its road adds, so a record minted from a reading that has
# since moved is refused.
MINTED_FROM = frozenset((
    _records.DELIVERED_REPORT, _records.PENDING_REPORT, _records.CURRENT_REPORT,
    _pinned_keys.USER_CONTENT_HASH,
))

# How a transaction minted here is named. The revision tells it from the
# reports it is minted past (`minted_report`), and the spelling is one the
# report header carries verbatim.
RECEIPT = "issue-{issue}-report-{revision}"


def report_requirements(state: _pinned_state.PinnedState, handed_revision: str | None) -> str:
    """The revision a report is stamped with and its snapshot's task reference names.

    The handoff's revision, or the pinned baseline where the handoff carries
    none, "" where that is no string.
    """
    revision = handed_revision or state.get(_pinned_keys.USER_CONTENT_HASH)
    return revision if isinstance(revision, str) else ""


def delivered_report(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    agent_result: AgentResult,
    handed: _records.HandedRun,
) -> _records.DeliveredReport | None:
    """The record one run's report outcome earns, or None where it earns none.

    None is a run that did not finish on a report, since recording one would
    publish a transcript as this issue's completion report, and a verification
    `carried_by_outcome` refuses. The record itself is `minted_report`'s.
    """
    carried = carried_by_outcome(
        gh, _outcomes._report_outcome_of_run(agent_result),
    )
    if carried is None:
        return None
    return minted_report(issue.number, state, carried, handed)


def minted_report(
    issue_number: int,
    state: _pinned_state.PinnedState,
    carried: dict,
    handed: _records.HandedRun,
) -> _records.DeliveredReport:
    """The record `carried` -- what one report outcome contributes -- is minted as over `state`.

    The revision is one past every report `state` still records that
    reads. A record nobody can read, or one released since, counts as nothing
    here.

    The spends and watermarks of the two unsettled ones are carried on
    (`_carried_on`, `_boundaries`), since this record replaces them. What the
    settled one owed, its settlement wrote.
    """
    # The records this one replaces, oldest first: a transaction is bound
    # before any delivery standing beside it, since the binding drops the
    # delivery it came from in the write that records it.
    superseded = tuple(outstanding for outstanding in (
        _record_state.read_pending_report(state),
        _delivery_state.read_delivered_report(state),
    ) if outstanding is not None)
    revision = 1 + max(
        (report.report_revision for report in (
            _settlement.read_current_report(state), *superseded,
        ) if report is not None),
        default=0,
    )
    return _records.DeliveredReport(
        receipt=RECEIPT.format(issue=issue_number, revision=revision),
        report_revision=revision,
        route=handed.route,
        requirements_revision=report_requirements(state, handed.requirements_revision),
        spends=_carried_on(
            [record.spends for record in superseded], handed.spends,
        ),
        watermarks=_carried_on(
            [_boundaries(record.watermarks) for record in superseded], handed.watermarks,
        ),
        **carried,
    )


def _carried_on(superseded: list, handed: tuple) -> tuple:
    """One value per field, over every record a new one supersedes.

    The pairs are ``((field, value), ...)`` and each field is written once, so
    the merge is a mapping filled in the order it is handed: a field an
    outstanding record names and this run names again keeps THIS run's reading
    of it.
    """
    carried: dict = {}
    for pairs in (*superseded, handed):
        carried.update(pairs)
    return tuple(carried.items())


def _boundaries(watermarks: tuple) -> tuple:
    """The watermarks a superseded record hands on: every boundary it consumed, and no requirements baseline.

    Why not the baseline is "Pinned state" at `docs/state-machine.md#pinned-state`.
    """
    return tuple(
        (consumed_field, consumed) for consumed_field, consumed in watermarks
        if consumed_field != _pinned_keys.USER_CONTENT_HASH
    )


def carried_by_outcome(
    gh: _client.GitHubClient, outcome: _outcome_models._ReportOutcome,
) -> dict | None:
    """What one report outcome contributes to a record, or None for no report.

    A verification this owner cannot hold against THIS repository is None: its
    location names a place anywhere on GitHub, and a record keeps only its
    numbers, which would be re-read here as though they named this one's.
    Which pull request it names is checked once a publication is known.

    That comparison can leave the process -- it completes a repository PyGithub
    may hold only a URL for -- so one that raised is None too, rather than
    ending the tick with the only copy of what the developer said.
    """
    if not isinstance(outcome, _outcome_models._VerifiedReport):
        return outcome_fields(outcome)
    try:
        own_repository = gh.is_own_repository(outcome.location.slug)
    except Exception:
        log.exception(
            "could not hold a verified report's repository (%s) against this "
            "one; recording no report for it", outcome.location.slug,
        )
        return None
    if not own_repository:
        log.error(
            "a developer verified a report this orchestrator cannot hold "
            "against its own repository (%s); recording no report for it",
            outcome.location.slug,
        )
        return None
    return outcome_fields(outcome)


def outcome_fields(outcome: _outcome_models._ReportOutcome) -> dict | None:
    """What one report outcome's own half of a record is, or None for no report; nothing is checked.

    `carried_by_outcome` is what holds a verification to this repository
    before a record is minted from it. This alone is what a record will carry,
    for a caller reserving the room one will take before anything is minted.
    """
    if isinstance(outcome, _outcome_models._ReadyReport):
        return {"mode": _records.ReportMode.PUBLISH, "report": outcome.report}
    if not isinstance(outcome, _outcome_models._VerifiedReport):
        return None
    return {
        "mode": _records.ReportMode.VERIFY,
        "location": ReportLocation(
            pr_number=outcome.location.pull_number,
            comment_id=outcome.location.comment_id,
        ),
        "content_revision": outcome.revision,
    }
