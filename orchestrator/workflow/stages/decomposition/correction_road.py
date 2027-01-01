# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The one correction a rejected initial decomposer answer earns: asked for at its rejection, and launched once.

What is written ahead of the arming, what refuses the launch, what its charge
pays, and how its parks are bounded is in
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing`.
"""
from __future__ import annotations

import dataclasses
import logging
from functools import partial

from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.config import models as _config_models
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    content_hash as _content_hash,
    park_watermarks as _park_watermarks,
    record_admission as _record_admission,
    run_charge_state as _run_charge_state,
    usage as _usage,
)
from orchestrator.workflow.stages.decomposition import (
    correction_budget as _budget,
    correction_checkpoint as _checkpoint,
    correction_live as _live,
    correction_records as _records,
    correction_source as _source,
    correction_standing as _standing,
)
from orchestrator.workflow.stages.decomposition.models import _DecomposerRunPlan

log = logging.getLogger("orchestrator.workflow")


@dataclasses.dataclass(frozen=True)
class CorrectionAsk:
    """What asking for a rejected answer's one correction came to.

    `launched` is the run of `attempt`'s correction, where its launch was
    asked -- a launch the circuit turned away included -- and `held` a tick
    that ends with nothing more, a retry-cap park the launch took among them.
    Neither is the ordinary park, `attempt` then naming one armed with no launch
    granted, where one was. `bounded` is whether every park the launch and its
    answer take is bounded (`bounds`).
    """

    attempt: _records.CorrectionAttempt | None = None
    launched: AgentResult | None = None
    held: bool = False
    bounded: bool = False


def requests(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState, run_plan: _DecomposerRunPlan,
) -> CorrectionAsk:
    """Ask for the one correction `run_plan`'s rejected answer earns: armed, and then launched where it may be.

    The run's own disposition so far is written first
    (`record_admission.strictly_written`), since the arming is decided on the
    comment carrying its session and baseline. That write or the arming leaving
    the caller's state withheld holds the tick, since no whole-state write may
    follow it.
    """
    source = _source.earned(issue, state, run_plan)
    if source is None:
        return CorrectionAsk()
    _checkpoint.read_back(gh, issue, state)
    if state.withheld or not _record_admission.strictly_written(gh, issue, state):
        log.warning(
            "issue=#%d the disposition its manifest correction is armed over did not land; holding the tick",
            issue.number,
        )
        return CorrectionAsk(held=True)
    armed = _checkpoint.arm(gh, issue, state, source)
    if state.withheld or not armed.settled:
        return CorrectionAsk(held=state.withheld)
    attempt = armed.reading.attempt
    if not armed.reading.grants:
        return CorrectionAsk(attempt)
    bounded = bounds(gh, issue, state, attempt.source)
    with _park_watermarks.bounded_parks(bounded):
        launched = launch(gh, spec, issue, state, attempt)
    return CorrectionAsk(attempt, launched, held=launched is None, bounded=bounded)


def bounds(gh: GitHubClient, issue: Issue, state: PinnedState, source: _records.CorrectionSource) -> bool:
    """Whether every park a correction launched on its rejected run's tick takes is bounded.

    Always inside a scope that already bounds the tick's parks -- a run handed a
    frozen read. Outside one, where the thread through the reply boundary `state`
    carries reads as `source`'s requirements: a park walking from there over our own
    comments leaves a reply written while the correction was out to the saved
    session's resume. There, a thread with no boundary, one that reads otherwise
    through it, or one nobody could read bounds nothing.
    """
    if _park_watermarks._parks_bounded():
        return True
    floor = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    if not isinstance(floor, int):
        return False
    try:
        thread = gh.comments_after(issue, None, state_comment_id=state.comment_id)
    except Exception:
        log.exception("issue=#%d could not be read for its manifest correction's reply boundary", issue.number)
        return False
    read = [seen for seen in thread if seen.id <= floor]
    ours = _comments._orchestrator_ids(state)
    return _content_hash._compute_user_content_hash(issue, ours, comments=read) == source.requirements


def launch(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    attempt: _records.CorrectionAttempt,
) -> AgentResult | None:
    """Launch `attempt`'s one correction on the daily retry it pays; None where it never reached the run circuit.

    A recorded attempt whose saved command or session no resume may take
    (`correction_source.launchable`) -- a record edited by hand since its
    arming -- is never launched.

    The launch is strict (`OwedLaunch.strict`), since its judge asks the issue
    behind a reading of the comment that grants it (`correction_live.uncontrolled`).
    """
    if not _source.launchable(attempt.source.command, attempt.source.session):
        log.warning("issue=#%d its manifest correction saved no session it may resume; launching nothing", issue.number)
        return None
    if not _still_owed(gh, issue, state, attempt):
        return None
    request = _source.resumed(spec, issue, attempt.source)
    resolves = partial(_live.resolves, gh, issue, state, attempt.source)
    if not _budget.admits(gh, issue, state, request, resolves):
        return None
    owed = _standing.owed_launch(issue.number, attempt, resolves)
    owed = dataclasses.replace(
        owed,
        stands=partial(_live.uncontrolled, owed.stands, resolves),
        pays=partial(_budget.pays, issue.number),
        strict=True,
    )
    budget = _run_charge_state.AgentRunBudget(issue=issue, state=state, owed=owed)
    return _usage._run_agent_tracked(gh, budget, request)


def _still_owed(gh: GitHubClient, issue: Issue, state: PinnedState, attempt: _records.CorrectionAttempt) -> bool:
    """Whether the comment, read back unmoved, still grants `attempt`, and the issue stands."""
    held = _checkpoint.read_back(gh, issue, state)
    if not held.settled or not held.reading.grants or held.reading.attempt != attempt:
        log.info("issue=#%d its manifest correction is not owed a launch on its comment; holding it", issue.number)
        return False
    live = _live.answers(gh, issue, state, attempt.source)
    if live is not _live.Live.STANDS or state.withheld:
        log.info("issue=#%d reads %s ahead of its manifest correction's launch; holding it", issue.number, live.value)
        return False
    return True
