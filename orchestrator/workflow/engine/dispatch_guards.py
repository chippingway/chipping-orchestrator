# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Apply pinned-state, cancellation, lifetime, and publication guards before dispatch.

The questions that can stop a dispatch here start from one read of the issue's
pinned comment, save the control label asked again past them
(`_parked_past_the_mark`). Most of them, with the section saying what each
holds, are in `docs/architecture.md#stage-handlers`.

The stage owners asked here are imported at module scope, which closes no cycle
only while no stage imports this module, directly or through another engine
owner; `tests/workflow/test_imports.py` holds the stages to that.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github import labels as _labels, pinned_state as _pinned_state
from orchestrator.github.client import GitHubClient
from orchestrator.workflow.engine import (
    dispatch_anchor as _dispatch_anchor,
    poll_models as _poll_models,
    report_rewrite_debt as _rewrite_debt,
    report_transaction as _report_transaction,
    rewrite_takeover_parks as _takeover_parks,
    run_limit_dispatch as _run_limit_dispatch,
    verification_transaction as _verification_transaction,
)
from orchestrator.workflow.engine.completion_recovery import capture_holds_the_tick
from orchestrator.workflow.stages.decomposition import (
    late_cancellation as _late_cancellation,
    late_close_observation as _late_close_observation,
    late_relabel as _late_relabel,
    late_restart as _late_restart,
    late_reuse as _late_reuse,
    split_seeds as _split_seeds,
)
from orchestrator.workflow.stages.implementing import late_reconcile as _late_reconcile
from orchestrator.workflow.stages.validating import squash_approval as _squash_approval
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# The roads past an approval: the final-docs pass and the ready ping a human
# merges on. `validating` is not one, since it is the stage that pays the debt.
_MERGE_ROADS = frozenset((WorkflowLabel.DOCUMENTING, WorkflowLabel.IN_REVIEW))


def _pinned_state_refuses(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    label: str | None,
    *,
    reading: _poll_models._PollReading = _poll_models._POLLED_OPEN,
) -> bool:
    """True when what this issue's own pinned comment records stops the tick.

    The read is admitted before any question is asked of it: one that failed,
    or a record admission refuses (`record_admission`), stops the tick with
    nothing written.

    The restart and the unfinished ending are asked ahead of the guards that
    can refuse indefinitely. An adjudication on `decomposing` steps past the
    stage guards only while the record carries a live generation
    (`late_relabel._adjudicating`); whether that generation names this issue
    is not asked here.
    """
    state = _late_relabel._dispatch_state(gh, issue)
    if state is None:
        return True
    # The poll's closed reading is applied here, never re-derived from the
    # refetched issue (`poll_models._PollReading`).
    if (
        reading.closed and _late_close_observation._mark_observed_close(
            gh, spec, issue, state, reading.read_at,
        )
    ) or _cycle_stops_the_tick(gh, spec, issue, label, state):
        return True
    if _run_limit_dispatch._run_limit_holds_the_tick(
        gh, spec, issue, state,
        _run_limit_dispatch._spent_work_has_ended(gh, issue, state, label, reading.closed),
    ) or _split_seeds.holds_unseeded(gh, issue, label, state):
        return True
    if label == WorkflowLabel.DECOMPOSING and _late_relabel._adjudicating(state):
        # The adjudication steps past the guards below because they are the
        # other stages' -- but not past the one that asks whether its own
        # record can be read. The publication group is the whole of what this
        # mode settles by and the one thing it cannot re-derive, so a partial
        # one is refused here rather than read as a candidate nothing had
        # published and routed back to `implementing` with the evidence
        # retired behind it. Nor past a standing auto-rebase anchor: a
        # measured generation is left for the decomposer the handler spawns,
        # and a replay no push published is no candidate for it to split --
        # unless the generation is the one adjudicating that very replay, which
        # the anchor's own reading hands over first, and which another owner's
        # park or a late retry may then hold (`rewrite_takeover_parks`). Nor
        # past a captured developer completion still pending.
        return _dispatch_anchor._anchor_holds_the_tick(
            gh, spec, issue, label, state,
        ) or (
            _labels.hard_skip_control_label(issue) is None
            and _takeover_parks.holds_the_adjudication(gh, issue, state)
        ) or _late_reconcile._reconciles_published_work(
            gh, spec, issue, label, state,
        ) or capture_holds_the_tick(gh, spec, issue, label, state)
    return _record_stops_the_tick(gh, spec, issue, label, state)


def _record_stops_the_tick(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    label: str | None,
    state,
) -> bool:
    """Whether a stage guard over this issue's pinned record stops the dispatch.

    The caller has already answered a restart and a cancelled cycle. The order
    is the contract: each reconciliation proves its evidence on the world the
    ones ahead of it leave, and the anchor is asked on both sides of the
    publication reconciliation because the late claim that released it may be
    the very record that one spends.
    """
    if _late_relabel._holds_the_label(gh, issue, state):
        log.warning(
            "repo=%s issue=#%s was relabelled %r while its committed candidate "
            "was under adjudication; not dispatching it",
            spec.slug, issue.number, label,
        )
        return True
    if _dispatch_anchor._anchor_holds_the_tick(
        gh, spec, issue, label, state,
    ) or _squash_approval.holds_the_dispatch(gh, spec, issue, label, state):
        return True
    if _late_reconcile._reconciles_published_work(
        gh, spec, issue, label, state,
    ) or _dispatch_anchor._anchor_holds_the_tick(gh, spec, issue, label, state):
        return True
    if _report_transaction._reconciles_pending_report(
        gh, spec, issue, label, state,
    ) or _verification_transaction._reconciles_pending_evidence(
        gh, spec, issue, label, state,
    ) or _rewrite_debt_holds_the_tick(
        spec, issue, label, state,
    ) or capture_holds_the_tick(gh, spec, issue, label, state):
        return True
    return (
        _late_reuse._refuses_reuse(gh, spec, issue, state)
        or _greeted_already(spec, issue, label, state)
    )


def _rewrite_debt_holds_the_tick(
    spec: _config_models.RepoSpec,
    issue: Issue,
    label: str | None,
    state: _pinned_state.PinnedState,
) -> bool:
    """Whether a rewritten head's report debt keeps this label's handler off.

    Only on the roads past an approval (`_MERGE_ROADS`), and over any claim,
    readable or not (`report_rewrite_debt.carries_rewrite_debt`). Why is in
    `docs/state-machine.md#pinned-state` ("The rewritten-head report debt").
    """
    if label not in _MERGE_ROADS or not _rewrite_debt.carries_rewrite_debt(state):
        return False
    log.warning(
        "repo=%s issue=#%s carries report debt for a rewritten pull-request "
        "head; holding the %r handler until validating settles a report of it",
        spec.slug, issue.number, label,
    )
    return True


def _greeted_already(
    spec: _config_models.RepoSpec,
    issue: Issue,
    label: str | None,
    state: _pinned_state.PinnedState,
) -> bool:
    """True when an unlabeled issue is one this orchestrator has already met.

    Its pinned comment is the record of having been met, and a greeting would write a second one
    that later reads never reach
    (`docs/state-machine.md#_handle_pickup-no-label--workflowdecomposing-or-workflowimplementing`).
    An authorized restart is answered ahead of this and does not come here.
    """
    if label is not None or state.comment_id is None:
        return False
    log.info(
        "repo=%s issue=#%s carries a pinned comment and no workflow label; "
        "leaving it where it was rather than greeting it a second time",
        spec.slug, issue.number,
    )
    return True


def _cycle_stops_the_tick(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    label: str | None,
    state: _pinned_state.PinnedState,
) -> bool:
    """Whether a late cycle's own business is the whole of this dispatch.

    The restart comes first: the refusal behind it would answer one a crash
    left between its label write and its retirement with `rejected` again
    (`docs/state-machine.md#pinned-state`, "Late generation state").
    """
    if _late_restart._restarts(gh, spec, issue, label, state):
        return True
    return _late_cancellation._refuses_cancelled(
        gh, spec, issue, label, state,
    )


def _parked_past_the_mark(spec: _config_models.RepoSpec, issue: Issue) -> bool:
    """Whether a control label the closed reading was let past applies again.

    What the closed reading waives the park for is the mark alone
    ("Closed-owner cleanup sweep" at `docs/state-machine.md#stage-handlers`).

    Costs no request: the labels are already on the object this was handed.
    """
    skip_label = _labels.hard_skip_control_label(issue)
    if skip_label is None:
        return False
    log.info(
        "repo=%s issue=#%s has %r and owns no cycle a close would end; "
        "skipping everything the park defers",
        spec.slug, issue.number, skip_label,
    )
    return True
