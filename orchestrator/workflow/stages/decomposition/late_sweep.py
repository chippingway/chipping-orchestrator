# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The one pass that comes back to an owner nobody will dispatch again.

It is cleanup, not recovery: no agent is spawned, no workflow is resumed, no
child is created or activated, and no child that already exists is touched at
all. This module owns the re-read of the close, the one reading that says
whether there is a cycle to end at all, the `done` an umbrella's recorded
resolution still owes, and the label that keeps an owner still owing the
remote reachable; the ending itself is the cancellation owner's. The
trigger, what an observed close decides, and why each label is written are in
`docs/state-machine.md#stage-handlers` ("Closed-owner cleanup sweep").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.issues import issue_is_closed
from orchestrator.github.labels import hard_skip_control_label
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import observations as _observations, record_admission as _record_admission
from orchestrator.workflow.late_split import models as _late_models, state as _late_state
from orchestrator.workflow.stages.decomposition import (
    late_cancellation as _late_cancellation,
    late_cancellation_reading as _late_cancellation_reading,
    late_cancellation_state as _late_cancellation_state,
    late_close_observation as _late_close_observation,
    late_close_reading as _late_close_reading,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# What the pass does over a record admission refuses.
_CLEANUP_WITHHELD = f"running no cleanup over it, {_record_admission.LEFT_STANDING}"


def _handle_closed_owner_cleanup(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue,
) -> None:
    """Settle what one closed snapshot owner still owes the remote.

    An issue this pass finds open again is marked cancelled and nothing else
    is done to it, unless the close cannot be tied to its cycle
    (`_settled_elsewhere`). A record admission refuses stops the pass before
    anything is written, marked, relabelled, or reclaimed.
    """
    state = gh.read_pinned_state(issue)
    if _record_admission.refuses(state, _CLEANUP_WITHHELD):
        return
    generation = _late_state.read_late_generation(state)
    if not generation.is_present:
        generation = _late_close_observation._retired_close_adopted(
            gh, spec, issue, state,
        )
    if generation is None:
        _finished_terminal(gh, issue, state)
        return
    if _settled_elsewhere(gh, spec, issue, generation):
        return
    withheld = _withheld(issue)
    if withheld is not None:
        log.info(
            "issue=#%s carries a late cycle a close ended, and %s; marking "
            "the cancellation and doing nothing else this visit",
            issue.number, withheld,
        )
        _late_cancellation_state._marked(gh, issue, state, generation)
        return
    _late_cancellation._reconcile_closed_owner(
        gh, spec, issue, state, generation,
    )
    _kept_in_the_sweep(gh, issue, state)


def _kept_in_the_sweep(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> None:
    """Put a closed owner back under a label that will bring a tick back.

    The sweep queries four labels, and once the held observation is lost a
    closed owner outside all four is one nothing would bring a tick back to.

    Only while something is still OWED, and only from a label outside those
    four. An ending that finished wrote `rejected` and is meant to leave the
    sweep; an owner already on a queried label is already reachable and is
    left exactly where it is, terminal included.

    The label is `umbrella` or `decomposing`, as the record's umbrella flag says.

    Written UNGUARDED, because it is not a transition. A write
    GitHub refuses is logged rather than raised -- the observation this pass
    is still carrying is what brings the next tick back to try again.
    """
    if not _late_cancellation_reading._still_owed(
        _late_state.read_late_generation(state),
    ):
        return
    if gh.workflow_label(issue) in _late_close_reading._SWEPT_LABELS:
        return
    label = (
        WorkflowLabel.UMBRELLA if state.get(_state._UMBRELLA)
        else WorkflowLabel.DECOMPOSING
    )
    log.warning(
        "issue=#%s is closed with a cancelled cycle that still owes the "
        "remote, under a label no closed sweep queries; putting %r back so a "
        "later tick reaches it", issue.number, str(label),
    )
    try:
        gh.set_workflow_label(issue, label, guarded=False)
    except Exception:
        log.exception(
            "issue=#%s could not be put back under a swept label; the held "
            "observation is what brings the next tick back to it",
            issue.number,
        )


def _finished_terminal(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> None:
    """Write the terminal an umbrella earned and a crash took the label off.

    `done` is written here rather than left
    for a human, because the alternative is an issue this sweep yields on
    every pass forever.

    Anything else with no cycle is not this pass's: every umbrella the initial
    decomposer made carries no generation and no stamp, and a closed one is a
    hard human stop with nothing to finalize.

    A write GitHub refuses is logged rather than raised. The label staying put
    IS the retry -- the owner keeps `umbrella`, which is what this sweep asks
    for, so the next pass writes what this one could not.
    """
    if state.get(_state._UMBRELLA_RESOLVED_AT) is None:
        return
    if gh.workflow_label(issue) == WorkflowLabel.DONE:
        return
    log.info(
        "issue=#%s recorded its umbrella terminal and never got the label; "
        "writing it now", issue.number,
    )
    try:
        gh.set_workflow_label(issue, WorkflowLabel.DONE)
    except Exception:
        log.exception(
            "issue=#%s could not be handed the terminal its record already "
            "earned; it stays swept until it is", issue.number,
        )


def _settled_elsewhere(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    generation: _late_models.LateGeneration,
) -> bool:
    """Whether the close this visit was routed for cannot be tied to this cycle.

    Only an issue open again can answer yes: the cycle the record names may
    be a fresh one started after the close, which the mark below would end
    for a close that predates it. The held
    close reaches only the cycle it is scoped to, or one `close_ends` ties it
    to; anything else is settled out of the sweep with nothing marked, by the
    cleanup observation that finds the issue open. A closed issue is a close
    standing now, which ends whatever cycle the record names, so the visit
    scopes what it holds to that cycle and goes on.
    """
    if issue_is_closed(issue):
        _observations.scope_close(spec.slug, issue.number, generation.cycle_id)
        return False
    if _observations.close_ends(spec.slug, issue.number, generation.cycle_id, repo_id=gh.repo_id):
        return False
    log.info(
        "repo=%s issue=#%s is open again on cycle %d, and the close this "
        "visit was routed for ended an earlier cycle or was never tied to "
        "one; marking nothing",
        spec.slug, issue.number, generation.cycle_id,
    )
    return True


def _withheld(issue: Issue) -> str | None:
    """Why this visit may mark the cancellation and do nothing more.

    Two reasons, and neither of them is about the cycle: it ended when the
    close was observed, and that is what the mark records. What they defer is
    the external work the ending owes -- which is the whole of what a pass
    over an issue in either of these states may not do.

    An issue carrying `backlog` or `paused` is one an operator has parked
    outside the state machine, and a pass that closed its pull request or
    deleted its branch would be reacting exactly where they said not to. The
    mark costs nothing and loses nothing: it is a fact about a close that
    already happened, and the cleanup resumes on the tick the label comes off.
    """
    if not issue_is_closed(issue):
        return "is open again"
    skip_label = hard_skip_control_label(issue)
    if skip_label is None:
        return None
    return f"an operator has parked it with {skip_label!r}"
