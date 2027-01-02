# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a finished dev run left behind, in the order it has to be read.

A shutdown interruption, a timeout, and a rebase still mid-flight are each
answered before HEAD is read: a HEAD that
moved during an unfinished rebase says nothing about whether the conflicts were
resolved. What each disposition parks as, and when a round is counted, is in
`docs/state-machine.md#_handle_resolving_conflict-label-workflowresolving_conflict`.
"""
from __future__ import annotations

from pathlib import Path

from orchestrator import config
from orchestrator.git.base_sync import pre_pr as _base_sync_pre_pr
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import naming as _naming
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import (
    checkout_parks as _checkout_parks,
    parks as _dev_parks,
    session_read as _session_read,
)
from orchestrator.workflow.dev_session.captured_report import withdraws_the_capture
from orchestrator.workflow.engine import guards as _guards, messages as _messages
from orchestrator.workflow.stages.conflicts import (
    models as _models,
    parks as _conflict_parks,
    transitions as _transitions,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_push as _late_push,
    late_records as _late_records,
)


def _post_conflict_resolution_result(
    ctx: _models._ConflictContext,
    run: _models._ConflictResumeRun,
    before_sha: str,
    conflict_round: int,
    *,
    force_with_lease: str | None = None,
) -> None:
    """Dispose of a finished resolution run, a fresh conflict's or a parked reply's.

    Writes nothing for a run the shutdown sweep interrupted
    (`_park_stalled_conflict_result`), so the state GitHub carries stays retryable.
    """
    wt = run.worktree
    parked = _guards._ParkedRun(
        run.dev_result,
        _guards._ROUTE_CONFLICT_RESUME,
        conflict_round=conflict_round,
        before_sha=before_sha,
    )
    if _park_stalled_conflict_result(ctx, run, parked):
        return

    after_sha = _verification_probes._head_sha(wt)
    if run.dev_result.unfinished_steps or not after_sha or after_sha == before_sha:
        _dev_parks._on_question(ctx.gh, ctx.issue, ctx.state, parked)
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return

    # A quota stop's resolution goes out only over a tree PROVED clean: a
    # status nobody could take lists no dirty paths.
    if _session_read._is_session_limit(run.dev_result) and not _worktree_status._worktree_status(wt).is_clean:
        _parks_a_quota_stop(ctx, parked)
        return
    dirty = _worktree_status._worktree_dirty_files(wt)
    if dirty:
        _checkout_parks._on_dirty_worktree(
            ctx.gh, ctx.issue, ctx.state, parked, dirty,
        )
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return

    _finalize_conflict_resolution(
        ctx, wt, after_sha, conflict_round, force_with_lease=force_with_lease,
    )


def _park_stalled_conflict_result(
    ctx: _models._ConflictContext,
    run: _models._ConflictResumeRun,
    parked: _guards._ParkedRun,
) -> bool:
    """Park (or silently drop) a conflict-resolution run answered ahead of any
    HEAD inspection. Returns True when the tick is fully handled.

    Covers three dispositions: a shutdown-sweep interruption (drop the result, return WITHOUT writing pinned
    state), an agent timeout, and a rebase left mid-flight -- the last two parked as a session limit where an
    account quota stopped the run. Returns False to let the caller inspect HEAD for a completed resolution.
    """
    dev_result = run.dev_result
    if _guards._ignore_if_interrupted(ctx.issue, dev_result):
        return True

    if dev_result.timed_out and _session_read._is_session_limit(dev_result):
        return _parks_a_quota_stop(ctx, parked)
    if dev_result.timed_out:
        _conflict_parks._park_conflict(
            ctx,
            f"{config.HITL_MENTIONS} dev agent timed out resolving rebase "
            f"conflicts after {config.AGENT_TIMEOUT}s; manual intervention "
            "needed.",
            reason="agent_timeout",
        )
        return True

    return _parks_an_unfinished_rebase(ctx, run, parked)


def _parks_an_unfinished_rebase(
    ctx: _models._ConflictContext,
    run: _models._ConflictResumeRun,
    parked: _guards._ParkedRun,
) -> bool:
    """Park a run that returned with the rebase still mid-flight; True where the tick ends on it.

    Nothing such a run left may be published, nor any report of it recorded: it
    would describe a branch that is not finished being written. A run an
    account quota stopped parks as the session limit it is.

    A report the drift road captured as its run returned is handed to
    nobody by this park, so the capture is withdrawn ahead of it
    (`dev_session/captured_report.withdraws_the_capture`); a withdrawal that
    does not settle parks nothing and holds the tick, its state withheld.
    """
    if not _base_sync_pre_pr._rebase_in_progress(run.worktree):
        return False
    if not withdraws_the_capture(ctx.gh, ctx.issue, ctx.state, run.dev_result):
        return True
    if _session_read._is_session_limit(run.dev_result):
        return _parks_a_quota_stop(ctx, parked)
    raw = run.dev_result.last_message.strip()
    quoted = ""
    if raw:
        quoted = f"\n\nAgent output:\n\n{_messages._as_blockquote(raw)}"
    _conflict_parks._park_conflict(
        ctx,
        f"{config.HITL_MENTIONS} rebase is still in progress after the "
        "dev agent returned; finish it manually or comment with "
        f"guidance to resume.{quoted}",
        reason="rebase_in_progress",
    )
    return True


def _parks_a_quota_stop(ctx: _models._ConflictContext, parked: _guards._ParkedRun) -> bool:
    """Park a run the account quota stopped through the shared question park; always True."""
    _dev_parks._on_question(ctx.gh, ctx.issue, ctx.state, parked)
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)
    return True


def _finalize_conflict_resolution(
    ctx: _models._ConflictContext,
    wt: Path,
    after_sha: str,
    conflict_round: int,
    *,
    force_with_lease: str | None = None,
) -> None:
    """Push a completed conflict resolution through the size gate and hand its round to `validating`.

    `force_with_lease` is the head the caller read before the agent ran. A held
    candidate ends the tick on whatever the gate made of it, and a failed push
    parks.
    """
    branch = _naming._resolve_branch_name(
        ctx.state, ctx.spec, ctx.issue.number,
    )
    published = _late_push._publishes(
        _late_records._gate(ctx.gh, ctx.spec, ctx.issue, ctx.state, wt),
        branch,
        _late_gate_models._Entered(
            head=force_with_lease or "",
            candidate=after_sha,
            spends=_transitions._settles_the_held_round(
                _transitions._AGENT_RESOLVED, after_sha,
            ),
        ),
    )
    if published.held:
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return
    if not published.landed:
        _conflict_parks._park_conflict(
            ctx,
            f"{config.HITL_MENTIONS} git push failed after conflict "
            "resolution; see orchestrator logs.",
            reason="push_failed",
        )
        return

    _transitions._hand_resolved_round_to_validating(
        ctx, conflict_round, ctx.state.get(_pinned_keys.PR_NUMBER),
        outcome=_transitions._AGENT_RESOLVED, sha=after_sha,
    )
