# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The handoff an issue `ready` found unchanged takes to implementation, behind the checkpoint licensing it.

The order is the crash contract: prepare, announce, read, land, relabel, launch. What each step
rests on, and what one that fails leaves for the next tick, is in
`docs/state-machine.md#_handle_ready-label-workflowready--workflowimplementing` ("`_handle_ready`").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    content_hash as _content_hash,
    pinned_commit_models as _commit_models,
    record_admission as _record_admission,
    report_commits as _commits,
    usage as _usage,
)
from orchestrator.workflow.engine.completion_recovery import capture_holds_the_tick
from orchestrator.workflow.stages.decomposition import ready_readings as _readings, state as _state
from orchestrator.workflow.stages.implementing import handler as _implementing
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

_PICKUP_COMMENT_ID = "pickup_comment_id"

PICKUP_NOTICE = ":robot: orchestrator picking this up; starting implementation."

# What the ready decision reads before it hands an issue on or reroutes it: the
# baseline and the observed reading compared against, the parent link that
# says whether an issue with neither is rerouted, and the reroute a crash may
# have left owed. Each has to read as the tick last synced it for either to land.
DECIDED_ON = frozenset((
    _pinned_keys.USER_CONTENT_HASH,
    _content_hash.OBSERVED_USER_CONTENT_HASH,
    _state._PARENT_NUMBER,
    _state._READY_REROUTE,
))

# The handoff: the baseline it lands, the pickup anchor and stamp, the ratchet,
# and the ledger entry its notice adds -- decided on the pickup anchor as well,
# which says whether a pickup is owed at all.
_HANDING_OFF = _commits.ReportWrite(
    owned=frozenset((
        _pinned_keys.USER_CONTENT_HASH,
        _PICKUP_COMMENT_ID,
        _state._CREATED_AT,
        _pinned_keys.LAST_ACTION_COMMENT_ID,
        _comments._ORCH_COMMENT_IDS,
    )),
    decided_on=DECIDED_ON | {_PICKUP_COMMENT_ID},
)

# A record read with no field of it held to the tick's own: one asked only
# which comment it is.
_NO_FIELDS: frozenset = frozenset()

_GOES_ON = frozenset((_commit_models.CommitStatus.PREPARED, _commit_models.CommitStatus.COMMITTED))


def hands_off(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState, comments: list,
) -> str | None:
    """Announce, consume, and land the handoff staged on `state`, then relabel and run the implementer.

    `state` is the claimed reading the ready decision found unchanged, with
    whatever baseline that decision staged on it, and `comments` the thread
    reading it compared. Answers the fingerprint of requirements that moved
    ahead of the relabel, for the decision to reroute on, and None where the
    issue was handed on or the handoff stopped.
    """
    commit = _commits.ReportCommit(gh, issue, state)
    if state.get(_PICKUP_COMMENT_ID) is None:
        current, moved = _picks_up(gh, issue, commit, comments)
        if current is None:
            return moved
    consumed = _readings.thread(gh, issue, state)
    if consumed is None:
        return None
    current, moved = _readings.compared(gh, issue, state, consumed)
    if current is None:
        return moved
    return _starts(gh, spec, issue, commit, consumed)


def lands(issue: Issue, commit: _commits.ReportCommit, write: _commits.ReportWrite, named: str) -> bool:
    """Land the state `commit` holds as `write`, the ready decision's `named` write; whether it stands confirmed.

    An issue that pinned no comment gets its first record from the whole-state writer, behind a
    fresh reading that still finds none.

    A write stands confirmed once the issue's record, read back behind it, is the comment it wrote
    and still spells every field `write` is decided on as the tick holds it: a child's baseline a
    human took off since would be replaced by the implementer's own first reading. False withholds
    the tick's state, whichever of these stopped it.
    """
    state = commit.state
    if state.comment_id is not None:
        if stops(issue, state, commit.lands(state, write), named):
            return False
    elif not _pinned_as(issue, commit, None):
        return False
    elif not _record_admission.written(commit.gh, issue, state):
        state.withheld = True
        log.warning("issue=#%d its ready %s pinned nothing; going no further", issue.number, named)
        return False
    return _pinned_as(issue, commit, state.comment_id, write.decided_on)


def stops(issue: Issue, state: PinnedState, outcome: _commit_models.CommitOutcome, write: str) -> bool:
    """Whether `outcome`, of the ready decision's `write`, stops it: anything but a candidate measured or landed.

    Logged, with the tick's state withheld from every whole-state write
    behind it. What each outcome says of the comment is `pinned_commit_models`'s.
    """
    if outcome.status in _GOES_ON:
        return False
    state.withheld = True
    log.warning(
        "issue=#%d its ready %s came back %s; going no further, with the pinned comment left as it stands "
        "for the next tick to read",
        issue.number, write, (outcome.refusal or outcome.status).value,
    )
    return True


def _picks_up(
    gh: GitHubClient, issue: Issue, commit: _commits.ReportCommit, comments: list,
) -> tuple[Issue | None, str | None]:
    """Anchor the pickup the handoff announces, found on `comments` or posted now; what `ready_readings.compared` says.

    The issue, where the handoff goes on; otherwise None, beside the
    fingerprint the requirements moved to where they moved. Posted only once
    the handoff is prepared over the record as it stands (`_prepared`), and only
    where the issue fetched right ahead of it still reads unchanged over `comments`.
    A post answered without an id anchors nothing, and the handoff goes on.
    """
    state = commit.state
    if not state.get(_state._CREATED_AT):
        state.set(_state._CREATED_AT, _usage._now_iso())
    found = _readings.found(gh, state, comments, PICKUP_NOTICE)
    compared = (issue, None)
    if found is None:
        reserved = commit.staging()
        reserved.set(_PICKUP_COMMENT_ID, _pinned_values.MAX_RECORDED_NUMBER)
        if not _prepared(issue, commit, reserved):
            return None, None
        compared = _readings.compared(gh, issue, state, comments)
        if compared[0] is None:
            return compared
        found = getattr(_comments._post_issue_comment(gh, issue, state, PICKUP_NOTICE), "id", None)
    else:
        _comments._track_orchestrator_comment(state, found)
    if found is not None:
        state.set(_PICKUP_COMMENT_ID, int(found))
    return compared


def _starts(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, commit: _commits.ReportCommit, consumed: list,
) -> str | None:
    """Consume `consumed`, land the handoff, then relabel and run the implementer, the issue fetched again at each.

    Answers the fingerprint the requirements moved to where the issue fetched
    ahead of the relabel reads changed, and None otherwise.
    `last_action_comment_id` moves past every comment on `consumed`, never
    below where it stands: nothing there is a reply to anything. No request
    stands between that fetch and the relabel made on it, so a hold applied
    before it is not written away by labels read earlier.
    """
    state = commit.state
    latest = max((posted.id for posted in consumed), default=None)
    prior = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    if isinstance(prior, int) and isinstance(latest, int):
        latest = max(latest, prior)
    if isinstance(latest, int):
        state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, latest)
    if not lands(issue, commit, _HANDING_OFF, "handoff"):
        return None
    current, moved = _readings.compared(gh, issue, state, consumed)
    if current is None:
        return moved
    gh.set_workflow_label(current, WorkflowLabel.IMPLEMENTING)
    current = _readings.fresh(gh, issue)
    if current is not None and not capture_holds_the_tick(gh, spec, current, WorkflowLabel.IMPLEMENTING, state):
        _implementing._handle_implementing(gh, spec, current)
    return None


def _prepared(issue: Issue, commit: _commits.ReportCommit, reserved: PinnedState) -> bool:
    """Whether the handoff `reserved` stages would land over the record as it stands; nothing is written.

    Over a pinned comment, the guarded commit's own preparation. Over an
    issue that pinned none, a fresh reading that still finds none. False
    withholds the tick's state.
    """
    state = commit.state
    if state.comment_id is not None:
        return not stops(issue, state, commit.prepares(reserved, _HANDING_OFF, notice=True), "handoff's preparation")
    return _pinned_as(issue, commit, None)


def _pinned_as(
    issue: Issue, commit: _commits.ReportCommit, expected: int | None, fields: frozenset = _NO_FIELDS,
) -> bool:
    """Whether the issue's record, read now, is the comment `expected` names, spelling `fields` as the tick holds them.

    None names no pin at all. A record nobody could read, one admission does
    not take, and any other record withhold the tick's state.
    """
    try:
        fresh = commit.gh.read_pinned_state(issue)
    except Exception:
        log.exception("issue=#%d could not read its pinned comment ahead of a ready effect", issue.number)
        fresh = None
    held = commit.state.state_data
    if fresh is not None and fresh.supported and fresh.comment_id == expected and all(
        _commit_models.spelled(fresh.state_data, field) == _commit_models.spelled(held, field) for field in fields
    ):
        return True
    commit.state.withheld = True
    if fresh is None or not _record_admission.refuses(fresh, "going no further"):
        log.warning(
            "issue=#%d reads another pinned record than its ready decision expects; going no further", issue.number,
        )
    return False
