# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""From a landed push to the handoff: the report it owes, and the last readings.

The description is judged first, read afresh by number, because the
binding has to be told whether it names this implementation: a report verified
on a description that does not is the one report this stage can neither keep
nor route around. Then the report is bound and posted, or verified, by the
engine.

What follows is asked last, ahead of the handoff's own write, because all of it
is a human's to change at any moment: the requirements, the report, the
checkout, the description, and whether the checkout is still the issue's own.

What each holds on is in `docs/state-machine.md#_handle_implementing-label-workflowimplementing`.
"""
from __future__ import annotations

import logging
from dataclasses import replace

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import paths as _worktree_paths
from orchestrator.github import (
    client as _client,
    pinned_refusal as _pinned_refusal,
    pinned_state as _pinned_state,
    pull_request_reports as _pr_reports,
)
from orchestrator.workflow.engine import (
    drift as _engine_drift,
    report_binding as _report_binding,
    report_delivery as _report_delivery,
    report_delivery_state as _delivery_state,
    report_evidence as _report_evidence,
    report_record_state as _record_state,
    report_settled_reading as _settled_reading,
    report_settlement_state as _settlement,
)
from orchestrator.workflow.stages.implementing import (
    checkout_guards as _checkout,
    handoff as _handoff,
    pr_description as _pr_description,
)

log = logging.getLogger("orchestrator.workflow")

# A report the handoff waits on that no retry can deliver, and why.
_STUCK_REPORT_PARK = (
    "{mentions} this issue's code is published on PR #{pr}, and the developer "
    "report it owes cannot be delivered as things stand: {detail}. The work is "
    "held rather than handed to review. Reply and the orchestrator resumes the "
    "session; the report it writes then is the one that gets published, and "
    "it needs no new commit to deliver it."
)

_UNRECORDED = (
    "no report of it is recorded anywhere -- the session resumed to write one "
    "did not finish"
)

_UNSETTLEABLE = (
    "the report it went out as was edited, removed, or written by an author "
    "this deployment does not trust"
)

_MOVED_REQUIREMENTS = (
    "the issue's requirements have moved since the run that wrote it"
)


def _hands_on(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    reached: _report_binding.ReportPublication,
    spec: _config_models.RepoSpec,
) -> bool:
    """Deliver the report onto the publication, then relabel if all still holds.

    True is a handoff made. False is one withheld, for the caller to record as
    owed.

    A state the binding or the settlement left WITHHELD (`report_commits`)
    withholds the handoff ahead of all the last readings. Whose checkout it is
    gets asked ahead of the two checkout guards.
    """
    pr = reached.pull_request
    wt = _worktree_paths._worktree_path(spec, issue.number)
    described = _pr_description._names_the_implementation(gh, issue, state, pr)
    if described is not None:
        _report_binding.binds_and_publishes(
            gh, issue, state, replace(reached, describes_the_issue=described),
        )
    if state.withheld:
        return False
    if _remote_readings_hold(gh, issue, state, reached):
        return False
    if (
        not _checkout._still_its_own(spec, issue.number, wt)
        or _checkout._moved_after_the_push(gh, issue, state, reached.commit, wt)
        or _checkout._dirtied_after_the_push(gh, issue, state, reached.commit, wt)
    ):
        return False
    if (
        not _pr_description._names_the_implementation(gh, issue, state, pr)
        or not _checkout._still_its_own(spec, issue.number, wt)
    ):
        return False
    return _handoff._advance_to_validating(gh, issue, state, reached, spec)


def _remote_readings_hold(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    reached: _report_binding.ReportPublication,
) -> bool:
    """Hold the handoff on the report or the requirements; True where it held.

    A report still owed holds, and parks only where no retry can pay it: a debt
    with no record left to publish -- a resumed session that did not finish --
    or a transaction on this pull request that can never settle as its thread
    stands (`report_evidence.refuses_for_good`).

    With nothing owed the requirements are read afresh either way: against the
    report settled for this commit on this pull request, or, for a publication
    no such report covers, against the revision pinned state records.
    """
    number = getattr(reached.pull_request, "number", 0) or 0
    if not _report_delivery.owes_a_report(state):
        current = _settlement.read_current_report(state)
        if current is not None and (
            current.subject.pr_number, current.subject.source_sha,
        ) == (number, reached.commit):
            return _holds_a_moved_settlement(gh, issue, state, current)
        return _holds_moved_requirements(gh, issue, state)
    pending = _record_state.read_pending_report(state)
    recordless = not (
        _delivery_state.carries_delivered_report(state)
        or _record_state.carries_pending_report(state)
    )
    if recordless or (
        pending is not None
        and pending.subject.pr_number == number
        and _report_evidence.refuses_for_good(gh, pending, reached.pull_request)
    ):
        _report_delivery.parks_an_undeliverable_report(
            gh, issue, state, _STUCK_REPORT_PARK.format(
                mentions=config.HITL_MENTIONS, pr=number,
                detail=_UNRECORDED if recordless else _UNSETTLEABLE,
            ),
        )
    log.warning(
        "issue=#%s published %s on PR #%s and still owes it a developer "
        "report; holding the handoff for the tick that publishes one",
        issue.number, reached.commit, number,
    )
    return True


def _holds_moved_requirements(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
) -> bool:
    """Hold a publication no report covers whose issue moved; True where held.

    The issue is read again because the one in hand is the snapshot the tick
    opened with. A moved revision holds UNPARKED: the drift check at the top of
    the next tick is the road that answers an edit. A read nobody could take
    holds too.
    """
    try:
        moved = _engine_drift._detect_user_content_change(
            gh, gh.get_issue(issue.number), state,
        )
    except _pinned_refusal.RecordRefused:
        # A record admission refuses is the dispatcher's to answer, not this catch's.
        raise
    except Exception:
        log.exception(
            "issue=#%s could not be re-read for its requirements before the "
            "handoff; holding it rather than handing on unread", issue.number,
        )
        return True
    if moved is None:
        return False
    log.warning(
        "issue=#%s requirements moved since the run whose commit this "
        "publication carries; holding the handoff for the drift resume",
        issue.number,
    )
    return True


def _holds_a_moved_settlement(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    settled,
) -> bool:
    """Hold a settled report that no longer stands; True where it held.

    The requirements are read afresh first and the report where it settled
    second, so an edit to the report landing while the issue is read is still
    seen. A reading nobody could take holds silently; a definite refusal parks
    for a report-only reply, naming the report where that is what moved.
    """
    edited = _report_evidence.fresh_requirements_verdict(
        gh, issue, state, settled,
    )
    if edited is not None and edited.holds:
        return True
    presence = _settled_reading.still_carries(gh, state, settled)
    if presence is _pr_reports.ReportPresence.UNCONFIRMED:
        return True
    carried = presence is _pr_reports.ReportPresence.PRESENT
    if carried and edited is None:
        return False
    _report_delivery.parks_an_undeliverable_report(
        gh, issue, state, _STUCK_REPORT_PARK.format(
            mentions=config.HITL_MENTIONS, pr=settled.subject.pr_number,
            detail=_MOVED_REQUIREMENTS if carried else _UNSETTLEABLE,
        ),
    )
    return True
