# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The report a finished developer run leaves, recorded before it is bound to a publication.

The record, minted by `report_minting`, lands through this domain's guarded
commit (`report_commits`). The park a report nothing can deliver takes is here
too, beside the pinned fields that say what stays owed behind it: the debt, the
work no report describes, and the review round already reset. What each field
means, which roads park, and the room a record reserves are in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.agents.models import AgentResult
from orchestrator.github import (
    client as _client,
    pinned_state as _pinned_state,
    pinned_wire_format as _pinned_wire_format,
)
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    guards as _guards,
    report_commits as _commits,
    report_consumed_values as _consumed_values,
    report_delivery_state as _delivery_state,
    report_minting as _minting,
    report_outcomes as _outcomes,
    report_record_state as _record_state,
    report_records as _records,
)
from orchestrator.workflow.engine.pinned_commit_models import CommitOutcome, CommitRefusal, CommitStatus
from orchestrator.workflow.engine.report_record_room import (
    CommentOverflow,
    LaterWrites,
    MeasuredWrite,
    RecordingRefusal,
)
from orchestrator.workflow.engine.report_refusal_notices import (
    explains_the_refusal as _explains_the_refusal,
    last_message_note,
    snapshot_placement_note,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# The debt of a report this workflow could not deliver, kept apart from the park
# that announced it, since a later park replaces that one's reason.
OWED_REPORT = "developer_report_owed"

# The park reason of a report this workflow cannot deliver, whose notice says
# what clears it.
UNDELIVERABLE_REPORT = "report_undeliverable"

# Every record `owes_a_report` reads, for a guarded write whose decision rests
# on whether a report is owed and has to land only while none of them moved.
REPORT_DEBT = (
    _records.DELIVERED_REPORT,
    _records.PENDING_REPORT,
    _pinned_keys.PARK_REASON,
    OWED_REPORT,
)

# Committed work on the issue's branch that no record of this issue's
# describes.
UNREPORTED_WORK = "developer_report_unreported_work"

# The fresh review budget a requirements edit earned on an approved pull
# request, recorded where a publication answering that edit is still to come.
OWED_ROUND_RESET = "developer_report_owed_round_reset"

# What recording a report may write on every road: the delivery, and the park
# reason and the two debt flags it may retire (`records_the_report`). Decided on
# everything the record was minted from.
_RECORDING = _commits.ReportWrite(
    owned=frozenset((
        _records.DELIVERED_REPORT, _pinned_keys.PARK_REASON, OWED_REPORT, UNREPORTED_WORK,
    )),
    decided_on=_minting.MINTED_FROM,
)

# What this owner's park may write: its two flags, the debt, the work no report
# describes, and whatever a run's consumed input advances. Which of those keep
# another road's moves beside these is `ReportCommit._kept`'s to say. Decided on
# what a report is minted from; a road whose refusal was judged on more adds
# that.
PARKING = _commits.ReportWrite(
    owned=frozenset((
        _pinned_keys.AWAITING_HUMAN, _pinned_keys.PARK_REASON, OWED_REPORT, UNREPORTED_WORK,
        *_consumed_values.CONSUMABLE_FIELDS,
    )),
    decided_on=_minting.MINTED_FROM,
)

# What "nothing was published" leaves standing, on each road that records a
# report. An initial publication has no pull request yet, while work under
# review is already on an open one and a park withholds only what the run just
# added -- so the initial notice would tell a human the pull request they are
# reading does not exist.
_NOTHING_OPENED = (
    "the commit is still in the worktree, the branch is untouched, and no "
    "pull request was opened"
)

_NOTHING_ADDED = (
    "whatever this run committed is still in the worktree, the branch is "
    "untouched, and the pull request still stands on the commit it already "
    "carried"
)

# Stages whose developer works on a pull request already open.
_UNDER_REVIEW = frozenset((
    WorkflowLabel.VALIDATING, WorkflowLabel.IN_REVIEW, WorkflowLabel.FIXING,
    WorkflowLabel.RESOLVING_CONFLICT,
))

_UNREPORTED_PARK = (
    "{mentions} this issue's developer run finished with committed work and "
    "no completion report this orchestrator can publish -- no report outcome "
    "at all, one that reached for the contract and missed, or one naming a "
    "report this orchestrator cannot hold against its own repository, whether "
    "because it is somebody else's or because the reading that would have "
    "proved it could not be taken. Nothing was published: {withheld}. "
    "Handing this work to review would send a reviewer an "
    "implementation nobody described, with no record of what was done and no "
    "session left to ask. Reply and the orchestrator resumes the session; the "
    "report it writes then is the one that gets published, and it needs no "
    "new commit to deliver it."
)


def owes_a_report(state: _pinned_state.PinnedState) -> bool:
    """Whether this issue still owes a pull request the report of a run.

    Both records, because the debt passes from the delivery to the transaction
    it is bound into.

    Asked of what the records CLAIM rather than of what they mean, so a record
    a hand edit truncated counts as a debt rather than as an issue that owes
    nothing. Why the debt flag is asked beside the park's reason is
    `OWED_REPORT`'s to say.
    """
    return (
        _delivery_state.carries_delivered_report(state)
        or _record_state.carries_pending_report(state)
        or state.get(_pinned_keys.PARK_REASON) == UNDELIVERABLE_REPORT
        or bool(state.get(OWED_REPORT))
    )


def recording_stops_the_tick(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    agent_result: AgentResult,
    route: WorkflowLabel | _records.HandedRun,
) -> bool:
    """Record what a finished run wrote, or hold the tick over what it wrote.

    True is a tick this owner ended, and there are three ways to end one: a
    run that finished on a report this build cannot record, and a run that
    finished and handed over no usable report at all, both of which record
    nothing and go to `parks_the_debt` -- and a record whose write was refused
    for anything but its room, or never confirmed, which parks nothing. False is
    a report now on the pinned comment, and every run that did not complete
    (`INCOMPLETE_RUNS`), which records and parks nothing: those are failures
    other roads answer, and a result a caller synthesized to publish what an
    earlier run committed has no developer to hold to the contract.

    A record this build will not store HOLDS rather than waving the code
    through. Every later tick would publish from the record, and the run that
    wrote the report has ended, so nothing here can ask it for another.

    Either park also marks the work undescribed (`UNREPORTED_WORK`) and carries
    the input the caller said this run's prompt delivered, both in its own
    write.
    """
    handed = route if isinstance(route, _records.HandedRun) else _records.HandedRun(route)
    commit = _commits.ReportCommit(gh, issue, state)
    delivered = _minting.delivered_report(gh, issue, state, agent_result, handed)
    if delivered is None:
        if _outcomes._report_outcome_of_run(agent_result) in _outcomes.INCOMPLETE_RUNS:
            return False
        log.error(
            "issue=#%d finished a developer run with committed work and no "
            "report this workflow can publish; publishing nothing and holding "
            "for a human", issue.number,
        )
        parks_the_unreported_work(
            commit, handed, note=snapshot_placement_note(agent_result) + last_message_note(agent_result),
        )
        return True
    refusal = records_the_report(commit, delivered, handed)
    if refusal is None:
        return False
    if isinstance(refusal, RecordingRefusal):
        staged = commit.staging()
        staged.set(UNREPORTED_WORK, True)
        handed.retired_onto(staged)
        parks_the_debt(commit, staged, _explains_the_refusal(
            issue.number, delivered, refusal,
            _NOTHING_ADDED if handed.route in _UNDER_REVIEW else _NOTHING_OPENED,
        ), handed.watermarks, parking=PARKING.behind(handed))
    return True


def records_the_report(
    commit: _commits.ReportCommit,
    delivered: _records.DeliveredReport,
    handed: _records.HandedRun,
    *,
    escaped_in_full: bool = False,
) -> RecordingRefusal | CommitOutcome | None:
    """Land one run's record over the fresh comment: None where it landed, or what stopped it.

    `escaped_in_full` measures the record, the candidate the commit sends, and
    the binding and settlement reserved behind it so
    (`report_record_state.fits_the_comment`).

    A `RecordingRefusal` is the record's own -- refused by its reading, or by
    the room it and the writes reserved behind it need, measured over the
    candidate the commit would send, or over the comment the tick holds where
    no comment at all could carry the record -- and is what the park explains.
    A comment that will not carry the candidate at all is that room refusal
    too, measured for the record's own write. Any other answer is the
    commit's, which no rewrite of the report answers: a write refused, or one
    sent and never confirmed, which may have landed.

    What the road retires (`HandedRun.retires`) is written in this very
    commit, and so is the drop of whichever of these stands: the undescribed-work
    flag, the debt flag, and the reason of a `report_undeliverable` park.
    """
    # What no comment's room changes is asked here, of the record alone: its
    # own reading, and whether any comment could carry it. The room of THIS
    # comment is asked of the candidate the commit sends, over the reading it
    # lands on.
    alone = _pinned_state.PinnedState()
    refusal = _delivery_state.stage_delivered_report(alone, delivered, escaped_in_full=escaped_in_full)
    if isinstance(refusal, CommentOverflow):
        refusal = _delivery_state.stage_delivered_report(
            commit.staging(), delivered, escaped_in_full=escaped_in_full,
        ) or refusal
    if refusal is not None:
        return refusal
    staged = commit.staging()
    staged.set(_records.DELIVERED_REPORT, alone.get(_records.DELIVERED_REPORT))
    handed.retired_onto(staged)
    if staged.get(_pinned_keys.PARK_REASON) == UNDELIVERABLE_REPORT:
        staged.set(_pinned_keys.PARK_REASON, None)
    for owing in (OWED_REPORT, UNREPORTED_WORK):
        if staged.get(owing):
            staged.set(owing, None)
    landed = commit.lands(staged, _RECORDING.behind(handed).admitting(
        lambda fresh: _delivery_state.stage_delivered_report(fresh, delivered, escaped_in_full=escaped_in_full),
    ))
    if not isinstance(landed, CommitOutcome):
        return landed
    if landed.refusal is CommitRefusal.OVERFLOW:
        return CommentOverflow(
            write=MeasuredWrite.RECORD, later=LaterWrites(),
            size=landed.length, limit=_pinned_wire_format.MAX_PINNED_BODY,
        )
    if landed.status is CommitStatus.COMMITTED:
        log.info(
            "issue=#%d recorded developer report revision %d before "
            "publishing the code it is about",
            commit.issue.number, delivered.report_revision,
        )
        return None
    log.error(
        "issue=#%d did not land developer report revision %d on its pinned "
        "comment (%s); publishing nothing, for a later tick to settle from "
        "what the comment carries", commit.issue.number,
        delivered.report_revision,
        (landed.refusal or landed.status).value,
    )
    return landed


def parks_the_unreported_work(
    commit: _commits.ReportCommit, handed: _records.HandedRun, *, note: str = "",
) -> None:
    """Hold committed work no report describes, parked for a human to have its developer write one.

    However the commits came to be undescribed, the reply the park asks for
    resumes a developer that can write the report.

    The park is what remembers the debt, since there is no report to record,
    and `UNREPORTED_WORK` beside it says that the newest commits on the branch
    are the undescribed ones.

    `handed` names the road the notice is worded for, the input the run's
    prompt delivered, and what the road retires, the last two written in the
    park's own write. `note` is appended to the notice.
    """
    staged = commit.staging()
    staged.set(UNREPORTED_WORK, True)
    handed.retired_onto(staged)
    notice = _UNREPORTED_PARK.format(
        mentions=config.HITL_MENTIONS,
        withheld=(
            _NOTHING_ADDED if handed.route in _UNDER_REVIEW
            else _NOTHING_OPENED
        ),
    )
    parks_the_debt(
        commit, staged, notice + note, handed.watermarks, parking=PARKING.behind(handed),
    )


def parks_an_undeliverable_report(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    notice: str,
    *,
    consumed: tuple = (),
) -> None:
    """Announce a report this workflow cannot deliver, unless its park already stands, and hold it.

    A park still STANDING --
    its reason on the comment and the issue still waiting on a human -- gets
    no second notice, while the resume a reply buys clears the waiting, so a
    failure of that attempt is announced again. Everything else
    goes into the write either way, the debt and what the caller staged
    included -- and a `withheld` state has none of it written.

    Written over the whole state the caller holds; `parks_the_debt` takes the
    same park through the guarded commit.

    `consumed` is what the run's prompt already delivered, and it rides THIS
    write rather than a caller's afterwards: a process dying between the two
    would leave the issue awaiting a human over input still marked unread.

    It is applied forward-only and BEFORE the notice, which is what the bounded
    walk needs: that walk starts at the issue-action boundary and crosses our
    own comments from there, so a boundary raised past the reply this round
    answered lets it cross our notice too.
    """
    _consumed_values.advance_consumed(state, consumed)
    if not _park_stands(issue, state):
        _guards._park_awaiting_human(
            gh, issue, state, notice, reason=UNDELIVERABLE_REPORT, keep_reason=True, bounded=True,
        )
    state.set(OWED_REPORT, True)
    gh.write_pinned_state(issue, state)


def parks_the_debt(
    commit: _commits.ReportCommit,
    staged: _pinned_state.PinnedState,
    notice: str,
    consumed: tuple = (),
    *,
    parking: _commits.ReportWrite = PARKING,
) -> None:
    """Take `parks_an_undeliverable_report`'s park through this domain's guarded commit.

    Written over the fresh comment rather than over the tick's whole state:
    `staged` is the tick's state as the road behind the park left it, and what
    the park writes lands beside what other roads moved meanwhile.
    Everything else is that park's: no second notice over one standing, bounded, the consumed
    input applied forward-only before the notice, and the debt set whether or
    not a notice is due.

    The notice goes out before the park is recorded, so the record is prepared
    first: a comment the park would be refused over, or one with no room for
    the park and its notice both, gets neither.
    Preparing is not landing, though: an edit that did not land behind the
    notice leaves that notice on the thread and no park recorded behind it.

    `parking` is the write the park lands as, `PARKING` unless the road behind
    it writes more or is decided on more. What that road retires or drops with
    the park is staged on `staged` and owned by `parking`
    (`ReportWrite.behind`, `ReportWrite.owning`), so the two land together or
    not at all.
    """
    _consumed_values.advance_consumed(staged, consumed)
    staged.set(OWED_REPORT, True)
    if not _park_stands(commit.issue, staged):
        staged.set(_pinned_keys.AWAITING_HUMAN, True)
        staged.set(_pinned_keys.PARK_REASON, UNDELIVERABLE_REPORT)
        if commit.prepares(staged, parking, notice=True).reading is None:
            log.error(
                "issue=#%d could not prepare the park over the developer "
                "report it owes; posting nothing", commit.issue.number,
            )
            return
        _guards._park_awaiting_human(
            commit.gh, commit.issue, staged, notice,
            reason=UNDELIVERABLE_REPORT, keep_reason=True, bounded=True,
        )
    landed = commit.lands(staged, parking)
    if landed.status is not CommitStatus.COMMITTED:
        log.error(
            "issue=#%d did not land the park over the developer report it "
            "owes (%s); holding the tick", commit.issue.number,
            (landed.refusal or landed.status).value,
        )


def _park_stands(issue: Issue, state: _pinned_state.PinnedState) -> bool:
    """Whether this owner's park is still standing, which a second notice says nothing new about."""
    standing = bool(
        state.get(_pinned_keys.PARK_REASON) == UNDELIVERABLE_REPORT and state.get(_pinned_keys.AWAITING_HUMAN),
    )
    if standing:
        log.warning(
            "issue=#%d still owes a developer report this workflow cannot "
            "deliver; holding the tick without a second notice", issue.number,
        )
    return standing
