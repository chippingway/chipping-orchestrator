# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A developer report this issue recorded and never finished publishing.

The reconciliation taken ahead of the stage handler, and by a stage that has
just bound a report: prove the world, make the effect, settle the record. It
never completes on an absence -- a refusal short
of proof holds the tick, stands down, or parks, and none of those writes a
handoff.

A record that CLAIMS a transaction and cannot produce one is answered ahead of
all of it, since it names no pull request to read. Every other way the records
can be wrong is answered behind the publication, since a pull request that is
over puts the transaction to its drop (`_drops`) whatever they say.

Every write this owner makes but the damage park itself lands through this
domain's guarded commit (`report_commits`), decided on the records as the tick
read them. Where this sits among the dispatch guards, what it proves and in
which order, and what clears each outcome are in
`docs/state-machine.md#pinned-state` ("The developer-report transaction").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.github.issues import issue_is_closed
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    guards as _guards,
    report_commits as _commits,
    report_evidence as _evidence,
    report_publication_evidence as _publication,
    report_publishing as _publishing,
    report_record_state as _record_state,
    report_records as _records,
    report_replay_guards as _replay,
)
from orchestrator.workflow.engine.pinned_commit_models import CommitStatus
from orchestrator.workflow.engine.report_evidence_models import ReportEvidenceVerdict
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# What a record nobody can act on is parked under. Durable, because the condition
# does not clear on its own: what it asks for is the pinned comment repaired,
# and the retry getting further is how that is answered.
_DAMAGED_RECORD = "report_record_damaged"

_TERMINAL_LABELS = (WorkflowLabel.DONE, WorkflowLabel.REJECTED)

# Why a record cannot be acted on, in the words its park quotes.
_UNREADABLE_RECORD = "a field is missing, or is not the shape this orchestrator writes"

# What this owner's own retirements write -- the drop of a transaction nothing
# is owed for, and its own park coming down -- decided on every report record,
# on the handoff a finished transaction is recognized by, and on the park
# reason that says whose park is standing.
_RETIRING = _commits.ReportWrite(
    owned=frozenset((_records.PENDING_REPORT, _pinned_keys.PARK_REASON, _pinned_keys.AWAITING_HUMAN)),
    decided_on=_commits.REPORT_RECORDS | {_records.REPORT_HANDOFF, _pinned_keys.PARK_REASON},
)

_DAMAGED_RECORD_PARK = (
    "{mentions} this issue records a developer report it still owes its pull "
    "request, and the record cannot be acted on: {detail}. Nothing was "
    "published and nothing was discarded: the branch, the pull request, and "
    "every other record are exactly as they were. The workflow is held here "
    "rather than carried on, because a report obligation nobody can describe "
    "is one the next reviewer would be handed without. Repair the pinned "
    "comment -- or clear the `developer_report_pending` field to abandon the "
    "report -- and the next tick resumes on its own."
)


def _reconciles_pending_report(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    label: str | None,
    state: PinnedState,
) -> bool:
    """Finish a report transaction this issue recorded and never completed.

    True stops the tick, held over what a later tick has to ask again or parked
    over records nobody can act on. False lets it carry on, whether nothing was
    owed, the transaction was settled or retired, or it stood down still owed --
    the damage beside another route's park included (`_parks_the_damage`).

    An issue that is over and still claims a transaction is handed back with
    the record unread and unwritten, for the reopen that may yet make it live
    again: closed, or under a terminal LABEL (`_TERMINAL_LABELS`).
    """
    if not _record_state.carries_pending_report(state):
        return _clears_the_damage_park(gh, issue, state)
    if label in _TERMINAL_LABELS or issue_is_closed(issue):
        log.info(
            "issue=#%d is over (label=%r); leaving the developer report it "
            "still owes to whatever ends it rather than publishing onto work "
            "nobody wants", issue.number, label,
        )
        return False
    pending = _record_state.read_pending_report(state)
    if pending is None:
        return _parks_the_damage(gh, issue, state, _UNREADABLE_RECORD)
    if _answers_what_is_owed(gh, spec, issue, state, pending):
        return True
    return _clears_the_damage_park(gh, issue, state)


def _answers_what_is_owed(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    pending: _records.PendingReport,
) -> bool:
    """Answer one readable transaction, behind the publication it is about.

    The publication is asked about first
    (`report_publication_evidence.subject_verdict`), for the reason the module's
    docs section gives. An ended pull request puts the record to its drop
    (`_drops`); then so does a replay whose report landed, without a
    second publication and even where the pull request would not read; and only
    then are the records refused (`_parks_the_damage`). Short of such a replay, a
    pull request nobody could READ holds without parking anything, because
    whether the damage stands in front of a terminal is what was not established.
    Everything else short of proof writes no handoff, so the transaction is still
    owed.
    """
    found = _publication.subject_verdict(gh, pending.subject)
    if found.verdict is ReportEvidenceVerdict.ENDED:
        log.info(
            "issue=#%d owes a developer report to PR #%d, which is over (%s); "
            "dropping the transaction",
            issue.number, pending.subject.pr_number, found.refusal,
        )
        return _drops(gh, issue, state)
    if _replay.finished_this_transaction(state, pending):
        log.info(
            "issue=#%d records a developer-report handoff that already "
            "finished; dropping the transaction rather than repeating it",
            issue.number,
        )
        return _drops(gh, issue, state)
    refused = "" if found.holds else _replay.refuses_the_record(state, pending)
    if refused:
        return _parks_the_damage(gh, issue, state, refused)
    evidence = _evidence.evidence_for(spec, issue, state, pending, found)
    if not evidence.proved:
        log.info(
            "issue=#%d cannot complete developer report revision %d yet: %s",
            issue.number, pending.report_revision, evidence.refusal,
        )
        return evidence.holds
    return _publishing.finishes(
        gh, issue, state, pending, evidence.pull_request,
    )


def _parks_the_damage(
    gh: GitHubClient, issue: Issue, state: PinnedState, detail: str,
) -> bool:
    """Answer a report record nobody can act on, and say whether the tick stops.

    A tick that finds this owner's own park already standing is held with no
    second notice. A park ANOTHER route already took is left exactly as it is
    and stands this one DOWN rather than holding, for the reason
    `docs/state-machine.md#pinned-state` ("The developer-report transaction") gives.
    """
    standing = state.get(_pinned_keys.PARK_REASON)
    if standing == _DAMAGED_RECORD:
        log.warning(
            "issue=#%d still carries a developer-report record that cannot be "
            "read; holding the tick without a second notice", issue.number,
        )
        return True
    if state.get(_pinned_keys.AWAITING_HUMAN):
        log.warning(
            "issue=#%d carries a developer-report record that cannot be read "
            "(%s) while another route's park stands (%r); standing down so "
            "that park can be answered, and announcing the damage once it is",
            issue.number, detail, standing,
        )
        return False
    log.error(
        "issue=#%d records a developer report this build cannot act on (%s); "
        "refusing to run the stage over an obligation nobody can describe",
        issue.number, detail,
    )
    _guards._park_awaiting_human(
        gh, issue, state,
        _DAMAGED_RECORD_PARK.format(
            mentions=config.HITL_MENTIONS, detail=detail,
        ),
        reason=_DAMAGED_RECORD,
        keep_reason=True,
    )
    gh.write_pinned_state(issue, state)
    return True


def _drops(gh: GitHubClient, issue: Issue, state: PinnedState) -> bool:
    """Drop a transaction nothing is owed for, and any park this owner took over it; whether the tick stops.

    It is a guarded commit (`_retires`), so a newer transaction, settlement or
    park another road wrote since the tick read the comment is never dropped
    with the one this tick decided was over.
    """
    commit = _commits.ReportCommit(gh, issue, state)
    staged = commit.staging()
    _record_state.clear_pending_report(staged)
    _retires_damage_park(staged)
    return _retires(commit, staged)


def _clears_the_damage_park(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Retire a park this owner took once no transaction is refused over its damage; whether the tick stops.

    The park's own notice promises the next tick resumes on its own, and left
    standing its flags would read to a stage behind this guard as an issue
    waiting on a reply nobody owes. A retirement nothing confirmed landed holds
    the tick where it leaves the tick's state withheld (`_retires`).
    """
    if state.get(_pinned_keys.PARK_REASON) != _DAMAGED_RECORD:
        return False
    log.info(
        "issue=#%d no longer carries the unreadable developer-report record "
        "it was parked on; clearing the park", issue.number,
    )
    commit = _commits.ReportCommit(gh, issue, state)
    staged = commit.staging()
    _retires_damage_park(staged)
    return _retires(commit, staged)


def _retires(commit: _commits.ReportCommit, staged: PinnedState) -> bool:
    """Land one of this owner's retirements over the fresh comment; whether the tick stops.

    A record or park another road moved since the tick read it refuses the
    write rather than being retired with it (`_RETIRING`). A write refused, or
    never confirmed, is left for a later tick to decide afresh, and stops this
    one where it withheld the tick's state (`ReportCommit.withholds`).
    """
    landed = commit.lands(staged, _RETIRING)
    if landed.status is CommitStatus.COMMITTED:
        return False
    log.warning(
        "issue=#%d did not land the retirement of its developer-report record "
        "(%s); leaving it for a later tick", commit.issue.number,
        (landed.refusal or landed.status).value,
    )
    return commit.state.withheld


def _retires_damage_park(state: PinnedState) -> bool:
    """Clear this owner's own park, and say whether there was one.

    Only ever its OWN reason: clearing any other park here would answer a
    human's question on their behalf.
    """
    if state.get(_pinned_keys.PARK_REASON) != _DAMAGED_RECORD:
        return False
    state.clear_park()
    return True
