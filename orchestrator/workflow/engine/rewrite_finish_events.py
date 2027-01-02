# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The `base_rebased` event a landed base rewrite's finish files, unless it finds the event filed already.

The event goes out ahead of the mark that says it did, and no write lands in
the same breath as it: the event stream is not the pinned comment. So until the
mark is down a finish asks the stream before it files (`files`), and files only
behind a guarded write recording the event on the attempt. What a reading of
the stream proves, with an audit log and without one, and what the attempt's
record says beside it, is in `docs/state-machine.md#pinned-state` ("Pinned
state", under `pending_auto_base_rebase_announced_event`).
"""
from __future__ import annotations

import copy
import logging
from dataclasses import replace

from orchestrator.github import events as _github_events
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import state as _base_sync_state
from orchestrator.workflow.engine import (
    owed_events as _owed_events,
    pinned_commit as _commit,
    rewrite_finish_writes as _writes,
)
from orchestrator.workflow.engine.rewrite_finish_models import FinishOutcome, FinishRoad, LandedFinish
from orchestrator.workflow.state import stage_name

log = logging.getLogger("orchestrator.workflow")

# The attempt's record of the `base_rebased` event a finish files for its head.
_FILED = _base_sync_state._PENDING_ANNOUNCED_EVENT

_REBASED = "base_rebased"


def method(finish: LandedFinish) -> str:
    """How the landed head reached its finish, as the `base_rebased` event names it."""
    if not finish.pushed:
        return "crash_recovery_relabel_only"
    if finish.road is FinishRoad.PUBLICATION:
        return "auto_clean_rebase"
    return "crash_recovery_pushed"


def files(finish: LandedFinish, staged: PinnedState) -> FinishOutcome | None:
    """File `finish`'s `base_rebased` event unless it is filed already, recorded on the attempt ahead; None to go on.

    The event stream is asked first, whatever the attempt records, and
    nothing is filed where it carries the event; HELD where it would not read.
    With no audit log, an attempt recording the event is taken as having
    filed it, save where this process owes it (`owed_events.unfiled`); a record
    refused outright leaves no debt this call noted. `staged` is the
    checkpoint's own state, which carries the record too. Where the record's
    own write was refused or never confirmed, nothing is filed and its outcome
    is the answer.
    """
    named = {"issue_number": finish.issue.number, "sha": finish.head}
    found = _github_events.filed(finish.gh, _REBASED, **named)
    if found is None:
        log.warning(
            "issue=#%d could not read the event stream back for the base_rebased event of %.8s, which may "
            "already be filed; holding the finish with nothing filed",
            finish.issue.number, finish.head,
        )
        return FinishOutcome.HELD
    recorded = finish.state.get(_FILED) == finish.head
    if found or (recorded and not _owed_events.unfiled(finish.gh, _REBASED, **named)):
        log.info(
            "issue=#%d finds the base_rebased event of %.8s already on the event stream, or recorded with no "
            "audit log to ask; not filing it again",
            finish.issue.number, finish.head,
        )
        return None
    anew = _owed_events.owes(finish.gh, _REBASED, **named)
    stopped = None if recorded else _records(finish, staged)
    if stopped is FinishOutcome.REFUSED and anew:
        _owed_events.pays(finish.gh, _REBASED, **named)
    if stopped is not None:
        return stopped
    finish.gh.emit_event(
        _REBASED,
        issue_number=finish.issue.number,
        stage=stage_name(finish.label),
        pr_number=finish.pr_number,
        sha=finish.head,
        method=method(finish),
        review_round=0,
        retry_count=finish.state.get(_pinned_keys.RETRY_COUNT),
    )
    _owed_events.pays(finish.gh, _REBASED, **named)
    return None


def prepares_the_record(finish: LandedFinish) -> FinishOutcome | None:
    """None where the record of `finish`'s event would land now, or the attempt already carries it; REFUSED otherwise.

    Measured over the comment read afresh, with the round as the tick read it:
    the checkpoint behind it resets that, so a comment with room for the
    checkpoint can still have none for the record.
    """
    if finish.state.get(_FILED) == finish.head:
        return None
    return _writes.prepares(finish, _recording(finish), _writes.ANNOUNCED_EVENT)


def _records(finish: LandedFinish, staged: PinnedState) -> FinishOutcome | None:
    """Record on the attempt that `finish`'s event is being filed, in a write of its own; None where it landed.

    Landed over a copy of the tick's state, so the tick and `staged` take in
    the record alone: every other field the checkpoint is decided on stays as
    the tick read it, so a record that reads otherwise before the checkpoint
    still refuses the checkpoint behind it. What else the tick staged and had
    not written lands here too, and again with the checkpoint
    (`docs/state-machine.md#base-refresh`, "The base-rewrite finalization
    contract", under **Open**).
    """
    held = copy.deepcopy(finish.state)
    recorded = _recording(finish)
    stopped = _writes.lands(replace(finish, state=held), recorded, _writes.ANNOUNCED_EVENT)
    finish.state.withheld = finish.state.withheld or held.withheld
    if stopped is None:
        finish.state.set(_FILED, finish.head)
        _commit.takes_in(finish.state, {_FILED: finish.head}, (_FILED,))
        staged.set(_FILED, finish.head)
    return stopped


def _recording(finish: LandedFinish) -> PinnedState:
    """A copy of the tick's state with the record of `finish`'s event staged on it: all the record's write carries."""
    recorded = _writes.staging(finish)
    recorded.set(_FILED, finish.head)
    return recorded
