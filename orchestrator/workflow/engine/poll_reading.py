# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Classify workflow labels and operator controls while preserving observed-close cleanup.

A paused or backlogged issue still ends a close already observed. An open
dependency walk is left out on the ticks its polling cadence skips. A failed
label read keeps its issue and names no label; where that issue goes is the
partition's to decide (`poll_models._PollablePartitionBuilder`).
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.issues import (
    issue_is_closed,
)
from orchestrator.github.labels import hard_skip_control_label
from orchestrator.workflow.engine import (
    poll_models as _poll_models,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# The labels whose open handler polls a dependency graph and spawns nothing, so
# a pass that finds nothing moved is pure request cost.
_DEPENDENCY_POLL_LABELS = frozenset((
    WorkflowLabel.BLOCKED, WorkflowLabel.UMBRELLA,
))


def _dependency_poll_deferred(
    gh: GitHubClient, issue: Issue, label: str | None,
) -> bool:
    """Whether this tick leaves an open dependency walk to a later one.

    Counted on the enumeration's own poll counter, the way the closed sweep
    counts: the first poll is due and every Nth after it. Only an OPEN issue
    is deferred -- a closed one on these labels is here for its cleanup, which
    the sweep already puts on its own cadence and which no skipped walk may
    cost it.
    """
    if label not in _DEPENDENCY_POLL_LABELS or issue_is_closed(issue):
        return False
    cadence = config.DEPENDENCY_POLL_EVERY_N_TICKS
    return cadence > 1 and (gh._pollable_calls - 1) % cadence != 0



def _cleanup_sweep_only(issue: Issue, label: str | None) -> bool:
    """True when this issue is here for its ledger and nothing else.

    The closed reading is asked with the label, which still names a stage
    handler that would resume the workflow a human closed.
    """
    return label in _poll_models._CLEANUP_ROUTE_LABELS and issue_is_closed(issue)


def _reopened_since_polled(issue: Issue, reading: _poll_models._PollReading) -> bool:
    """Whether the poll admitted this pass as closed work and its refetch reads the issue open again."""
    return reading.closed and not issue_is_closed(issue)


def _outside_its_lane(issue: Issue, label: str | None, reading: _poll_models._PollReading) -> bool:
    """Whether the stage a pass's refetch reads -- moved since the poll -- is outside its lane."""
    if reading.lane == _poll_models._FANOUT_LANE:
        return _poll_models._drains_in_family_bucket(label, issue_is_closed(issue))
    return reading.lane == _poll_models._WALK_LANE and label not in _poll_models._CAP_EXEMPT_FAMILY_LABELS


def _read_issue_routing(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue,
) -> tuple[bool, str | None]:
    """Return ``(skip, label)`` from the issue's control / workflow labels.

    The label is reported whether or not the issue is skipped, because a
    caller that keeps a skipped one still has to bucket it -- and a parked
    issue answered `None` would read as the unlabeled pickup, whose
    family-aware route can flip the whole bucket cap-counted.
    """
    label = gh.workflow_label(issue)
    if _dependency_poll_deferred(gh, issue, label):
        log.debug(
            "repo=%s issue=#%s %s is not due for its dependency poll this "
            "tick; skipping", spec.slug, issue.number, label,
        )
        return True, label
    return _hard_skipped(spec, issue, label, _poll_models._POLLED_OPEN), label


def _hard_skipped(
    spec: _config_models.RepoSpec,
    issue: Issue,
    label: str | None,
    reading: _poll_models._PollReading,
) -> bool:
    """Whether a control label parks this issue outside the state machine.

    ``backlog`` / ``paused`` park everything, with one exception: an issue
    somebody observed CLOSED, since the pass this would drop is the one that
    marks the cycle the close ends. What the control label defers behind that
    mark is in `docs/state-machine.md#stage-handlers` ("Closed-owner cleanup
    sweep").

    Any of the three readings counts, because each is a close somebody saw:
    the bound cleanup route, the bound closed reading behind a label that
    names an ordinary terminal, and this tick's own look at a closed issue on
    a cleanup-swept label.
    """
    skip_label = hard_skip_control_label(issue)
    if skip_label is None:
        return False
    if reading.cleanup_only or reading.closed or _cleanup_sweep_only(
        issue, label,
    ):
        log.info(
            "repo=%s issue=#%s has %r and was observed closed; ending its "
            "late cycle and deferring everything else",
            spec.slug, issue.number, skip_label,
        )
        return False
    log.info(
        "repo=%s issue=#%s has %r; skipping",
        spec.slug, issue.number, skip_label,
    )
    return True


def _classify_pollable_issue(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue,
) -> tuple[bool, str | None]:
    """Read one pollable issue's workflow label for the family / fanout split.

    Returns ``(skip, label)``. ``skip=True`` marks a hard-skip control label
    (``backlog`` / ``paused``) or an open dependency walk not due this tick, so
    the caller can drop it BEFORE the partition
    (`docs/state-machine.md#workflow-labels`, under the control labels).

    A label-read failure (including one raised by ``hard_skip_control_label``
    itself) is reported as ``(False, None)``, so the issue is kept, as one with
    no label, for its caller to route. The label read runs on the caller thread
    so bucketing needs no extra worker-side round-trip.
    """
    try:
        return _read_issue_routing(gh, spec, issue)
    except Exception:
        log.exception(
            "repo=%s issue=#%s label read failed; routing to family bucket "
            "so per-issue exception isolation can pick up any sustained "
            "failure", spec.slug, issue.number,
        )
        return False, None
