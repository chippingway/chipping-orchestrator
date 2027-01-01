# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One documenting tick, in the order its questions have to be asked.

The preconditions come first because each of them makes the spawn pointless or
unanchored. Drift comes ahead of the parked-no-input fast path, so a body
edit still unwinds an issue that is sitting parked -- the reverse order would
leave a stale approval standing behind a park nobody replied to.

After the run the order matters just as much: the interruption and live-pause
refusals both precede the disposition and both withhold it, so the mutations
the pass staged -- the advanced watermark, the pre-spawn `docs_checked_sha` --
are discarded and a later tick re-derives the pass from what durable state
still says. Only a launch never made asks for a write there
(`failed_pass._settle`).

What each question answers is in
`docs/state-machine.md#_handle_documenting-label-workflowdocumenting` ("`_handle_documenting`").
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.agents.models import AgentResult, TerminalFailure, is_signal_interrupted
from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming
from orchestrator.github.client import GitHubClient
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import guards as _guards, record_admission as _record_admission, usage as _usage
from orchestrator.workflow.stages.documenting import (
    drift as _drift,
    failed_pass as _failed_pass,
    handoff as _handoff,
    models as _models,
    outcomes as _outcomes,
    owed_completion as _owed_completion,
    preconditions as _preconditions,
    run as _run,
)


def _drive_documenting_pass(ctx: _models._DocumentingContext):
    """Prepare the worktree, run the docs pass, and return the run outcome.

    Returns a `_DocumentingRun` ready for disposition, or None when the tick
    is already fully handled and the caller must return without disposition.
    """
    wt = _worktree_creation._ensure_pr_worktree(
        ctx.spec, ctx.issue.number, branch=ctx.branch,
    )

    run = _documenting_run(ctx, wt)
    if run is None:
        return None

    ctx.state.set(_pinned_keys.LAST_AGENT_ACTION_AT, _usage._now_iso())

    if _ignores_the_run(ctx, run.agent_result):
        if not run.agent_result.invoked:
            _failed_pass._settle(ctx)
        return None

    # A live pause or a tick the shared resume withheld, whatever the pass did.
    if run.paused:
        return None

    return run


def _ignores_the_run(ctx: _models._DocumentingContext, agent_result: AgentResult) -> bool:
    """Whether the run is one no disposition may read: a shutdown-sweep kill, or a launch never made.

    The shared guard can take a backend's own cancellation for the sweep's
    kill. So a run carrying the backend's failure record is dropped here only
    where an OS signal killed its process, which is what the sweep sends; any
    other is left to the checks behind this one.
    """
    failure = getattr(agent_result, "terminal_failure", None)
    if isinstance(failure, TerminalFailure) and not is_signal_interrupted(agent_result):
        return False
    return _guards._ignore_if_interrupted(ctx.issue, agent_result)


def _documenting_run(ctx: _models._DocumentingContext, wt):
    """Prepare the checkout and produce the run this tick disposes.

    Returns None wherever there is nothing left for a disposition to act on.
    """
    standing = _run._prepare_documenting_worktree(ctx, wt)
    if standing is None:
        return None
    ahead, remote_head = standing
    if _owed_completion._finished_settled_docs(ctx, wt, ahead):
        return None
    return _run._run_documenting_dev(ctx, wt, ahead, remote_head)


def _handle_documenting(gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue) -> None:
    state = _record_admission.admitted_state(gh, issue)
    pr_number = state.get(_pinned_keys.PR_NUMBER)

    if _preconditions._documenting_preconditions_handled(
        gh, spec, issue, state, pr_number,
    ):
        return

    ctx = _models._DocumentingContext(
        gh, spec, issue, state,
        _naming._resolve_branch_name(state, spec, issue.number),
        pr_number,
    )

    if _owed_completion._finishes_an_owed_completion(ctx) or _handoff._hands_back_what_validating_owes(
        gh, issue, state,
    ):
        return

    if _drift._reconcile_documenting_drift(ctx):
        return

    if _preconditions._documenting_parked_no_input(gh, issue, state):
        return

    run = _drive_documenting_pass(ctx)
    if run is None:
        return

    _outcomes._dispose_documenting_outcome(ctx, run)
