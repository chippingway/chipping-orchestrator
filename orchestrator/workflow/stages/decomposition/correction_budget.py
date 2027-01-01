# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The daily retry a manifest correction's launch pays, charged in the write that reserves its run.

Why it rides that write rather than the run's disposition is
`run_charge_state.OwedLaunch.pays`'s to say, and when a spent budget parks
instead is in `docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import copy
import logging
from collections.abc import Callable
from functools import partial

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    record_admission as _record_admission,
    retry_budget as _retry_budget,
    retry_ledger as _retry_ledger,
    run_ledger as _run_ledger,
    run_requests as _run_requests,
)
from orchestrator.workflow.stages.decomposition import correction_source as _source

log = logging.getLogger("orchestrator.workflow")


def admits(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    request: _run_requests._AgentRunRequest,
    still: Callable[[], bool],
) -> bool:
    """Whether `request`'s launch may go on to its charge, asking for a retry-cap park where not.

    A reservation of this very launch standing unstarted has paid already
    (`OwedLaunch.pays`), so it is admitted as it stands. The budget is asked of
    a copy of `state`, so an admitted launch stages nothing on the caller: what
    it pays is staged with its charge (`pays`) and laid back only once that
    write lands. Each edit of a refused one's park, and its notice, goes out
    only while the comment reads as `state` last synced with it and the issue
    `still` stands.
    """
    if _run_ledger._read_ledger(state).pending_for(request.fingerprint):
        return True
    trial = PinnedState(state_data=copy.deepcopy(state.state_data))
    if _retry_ledger._consume_retry_slot(trial, stage=_source.STAGE).allowed:
        return True
    guard = _retry_budget.ParkGuard(
        writes=partial(_record_admission.strictly_written, still=still),
        posts=partial(_record_admission.stands, gh, issue, state, still),
    )
    _retry_budget._charge_or_park(gh, issue, state, stage=_source.STAGE, guard=guard)
    if not state.withheld:
        _record_admission.strictly_written(gh, issue, state, still=still)
    return False


def pays(issue_number: int, reading: PinnedState) -> bool:
    """Stage the daily retry the launch pays on `reading`, the one its charge is written over; whether one is left.

    Decided again on that reading rather than carried from the caller's: a slot
    another road spent since the caller read the comment refuses the charge with
    nothing written, and the park is a later tick's to decide.
    """
    if _retry_ledger._consume_retry_slot(reading, stage=_source.STAGE).allowed:
        return True
    log.info(
        "issue=#%d its daily retry budget reads spent where its manifest correction is charged; charging nothing",
        issue_number,
    )
    return False
