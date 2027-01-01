# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Poll umbrella children and guard completion against outstanding late-split work.

What the terminal waits on, what a park still settles, and which consumers
decide whether a snapshot may go are in
`docs/state-machine.md#_handle_umbrella-label-workflowumbrella`; where the
close latch is asked, and why there, is in
`docs/state-machine.md#stage-handlers` ("Closed-owner cleanup sweep").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    guards as _guards,
    record_admission as _record_admission,
    retiring_cycles as _retiring_cycles,
    usage as _usage,
)
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.decomposition import (
    activation as _activation,
    late_cancellation_state as _late_cancellation_state,
    late_cleanup as _late_cleanup,
    late_close_observation as _late_close_observation,
    late_publication as _late_publication,
    parents as _parents,
    state as _state,
    umbrella_terminal as _umbrella_terminal,
)
from orchestrator.workflow.stages.decomposition.models import _ChildScan
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


def _handle_empty_umbrella(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> None:
    if state.get(_pinned_keys.AWAITING_HUMAN):
        return
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} `{WorkflowLabel.UMBRELLA}` without "
        "recorded children; "
        "manual relabel suspected.",
        reason="umbrella_no_children",
    )
    gh.write_pinned_state(issue, state)


def _complete_umbrella(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
) -> None:
    """Say the umbrella is resolved, hand it `done`, and close it.

    One pinned write ahead of `done` stamps the resolution and retires the
    generation together. A close that ends a live cycle, or a superseded
    publication undone, stops the terminal in front of that write, and such a
    close observed by the time it returns stops it there (`_reinstated`); each
    leaves the owner on `umbrella`.
    """
    if state.get(_state._UMBRELLA_RESOLVED_AT) is None:
        _umbrella_terminal._resolution_said(gh, issue, state)
    if _late_close_observation._latched_close_ends(gh, spec, issue, state):
        return
    state.clear_park()
    state.set(_state._UMBRELLA_RESOLVED_AT, _usage._now_iso())
    if _late_close_observation._latched_close_ends(gh, spec, issue, state):
        return
    if _publication_holds_the_terminal(gh, issue, state):
        return
    live = _umbrella_terminal._retired_cycle(state)
    retiring = _retiring_cycles.retiring(spec.slug, issue.number, live.cycle_id, gh.repo_id)
    with retiring.held():
        gh.write_pinned_state(issue, state)
    if _reinstated(gh, issue, state, live, retiring):
        return
    _umbrella_terminal._finished_umbrella(gh, issue)


def _publication_holds_the_terminal(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Whether the change this split closed holds the terminal back, logged where it does.

    Asked in front of the retirement write, past which the publication group it
    is read off is gone and nothing would ask again. Writes nothing.
    """
    undone = _late_publication._release_undone(gh, issue, state)
    if not undone:
        return False
    log.error(
        "issue=#%s holds the terminal its children earned: %s",
        issue.number, undone,
    )
    return True


def _reinstated(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    live: LateGeneration,
    retiring: _retiring_cycles.RetiringCycle,
) -> bool:
    """Put back, cancelled, a cycle the retirement write dropped too early; False where none was.

    What was observed is read off the window rather than off the latch
    (`RetiringCycle.held`). An owner with no cycle to retire carries a
    window that advertised nothing and observed nothing.
    """
    if not retiring.observed:
        return False
    log.warning(
        "issue=#%s was observed closed as its settled late cycle %d was "
        "retired; putting that cycle back so the ending has something to "
        "run from",
        issue.number, live.cycle_id,
    )
    _late_cancellation_state._marked(gh, issue, state, live)
    return True


def _completed_or_cancelled(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    scan: _ChildScan,
) -> None:
    """Resolve this umbrella, unless its settlement is refused or a close ended its cycle meanwhile.

    A settlement refused keeps the label, which is the retry. The settlement is
    itself remote work, so the latch is asked AGAIN behind it.
    """
    if not _late_cleanup._settled_for_terminal(gh, spec, issue, state, scan):
        return
    if _late_close_observation._latched_close_ends(gh, spec, issue, state):
        return
    _complete_umbrella(gh, spec, issue, state)


def _handle_umbrella(gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue) -> None:
    """Reroute an edit to the umbrella, or park, release, or resolve by what its children read."""
    state = _record_admission.admitted_state(gh, issue)

    # An umbrella parent NEVER enters implementation, so no later stage's drift
    # check would meet an edit: without this route-back, an edited umbrella
    # would close to `done` against the stale manifest once the old children
    # finished.
    if _parents._route_parent_drift(gh, issue, state):
        return

    children = state.get(_state._CHILDREN) or []
    if not children:
        _handle_empty_umbrella(gh, issue, state)
        return

    scan = _parents._read_child_labels(gh, issue, children)
    if scan is None:
        return
    _acted_on_children(gh, spec, issue, state, scan)


def _acted_on_children(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    scan: _ChildScan,
) -> None:
    """Do what this reading of the children earns, if anything still may.

    A scan is a request per child, and everything here ACTS on what it found,
    so a close observed inside it is asked about first.
    """
    if _late_close_observation._latched_close_ends(gh, spec, issue, state):
        return
    if _parents._parked_on_children(gh, spec, issue, state, scan):
        # Settled here too, so a ref no consumer still needs does not wait on
        # the human this park asks. It decides no terminal.
        _late_cleanup._settle(gh, spec, issue, state, scan)
        return
    if all(label == _state._DONE for label in scan.labels.values()):
        _completed_or_cancelled(gh, spec, issue, state, scan)
        return
    held = _activation._activate_ready_children(
        gh, spec, issue, state, scan,
    )
    _activation._log_held_children(
        issue, _state._UMBRELLA, scan.children, scan.labels, held,
    )
