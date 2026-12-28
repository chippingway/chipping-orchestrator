# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a finished dev run left behind, in the order it has to be read.

Three dispositions precede any look at HEAD, and the order is load-bearing. A
shutdown-sweep interruption comes first because a killed run's output cannot be
trusted at all -- it returns without writing pinned state, so the whole tick's
in-memory bookkeeping is discarded and the next process re-runs from durable
state. Then a timeout, then a rebase still mid-flight, because a HEAD that
moved during an unfinished rebase says nothing about whether the conflicts were
resolved. Where an account quota is what stopped the run, either of those two
takes the question park's session-limit branch instead of its own park: the
quota is what a human has to wait out, and `/orchestrator continue` after the
reset resumes a developer on the rebase, where the unfinished-rebase park
would refuse that command.

Only after those does the HEAD comparison mean anything: unchanged is a
question or silence and parks like the implementing handler does, a dirty tree
refuses to publish an incomplete branch, and a real new commit is pushed. The
`conflict_round` bump lives on the success path alone -- a human-reply resume
that lands cleanly should consume a slot, but a timeout or push failure on the
same counter should not, or the cap would fire on rounds that never ran.
"""
from __future__ import annotations

from pathlib import Path

from orchestrator import config
from orchestrator.git.base_sync import pre_pr as _base_sync_pre_pr
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import naming as _naming
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import guards as _guards, messages as _messages
from orchestrator.workflow.stages.conflicts import (
    models as _models,
    parks as _conflict_parks,
    transitions as _transitions,
)
from orchestrator.workflow.stages.implementing import (
    checkout_parks as _checkout_parks,
    late_gate_models as _late_gate_models,
    late_push as _late_push,
    late_records as _late_records,
    parks as _dev_parks,
    session_read as _session_read,
)
from orchestrator.workflow.stages.implementing.captured_report import withdraws_the_capture


def _post_conflict_resolution_result(
    ctx: _models._ConflictContext,
    run: _models._ConflictResumeRun,
    before_sha: str,
    conflict_round: int,
    *,
    force_with_lease: str | None = None,
) -> None:
    """Common post-agent handling for both fresh conflict resolution
    and the awaiting-human resume path.

    Calls `gh.write_pinned_state` before returning on every branch EXCEPT
    the shutdown-sweep-interrupted short-circuit (inside
    `_park_stalled_conflict_result`), which returns without writing so
    durable GitHub state stays retryable. The caller returns immediately
    after invoking this helper either way. Increments `conflict_round`
    only on the success path -- failure paths leave the counter alone so a
    human-reply resume that lands cleanly still consumes a slot, but a
    timeout/dirty/push-failure on the same counter does not. A successful
    push hands straight back to `validating` so the reviewer re-runs
    against the resolved branch; the single docs pass is deferred to the
    post-approval handoff to `documenting` in `_handle_validating`.
    """
    wt = run.worktree
    # The round this resume was given, not the one pinned state carries: the
    # increment below is on the success path alone, so a park here would
    # otherwise report the round before the one that just ran.
    parked = _guards._ParkedRun(
        run.dev_result,
        _guards._ROUTE_CONFLICT_RESUME,
        conflict_round=conflict_round,
        before_sha=before_sha,
    )
    # Interrupt / timeout / still-mid-rebase dispositions park (or, for the
    # shutdown-sweep interrupt, silently drop) and signal the caller to stop.
    if _park_stalled_conflict_result(ctx, run, parked):
        return

    after_sha = _verification_probes._head_sha(wt)
    if run.dev_result.unfinished_steps or not after_sha or after_sha == before_sha:
        # Agent did not finish the rebase. Treat as an execution-failure /
        # question / silence park, mirroring the implementing handler.
        _dev_parks._on_question(ctx.gh, ctx.issue, ctx.state, parked)
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return

    # A quota stop's resolution goes out only over a tree PROVED clean: a
    # status nobody could take lists no dirty paths, and a reading that
    # established nothing is no clean tree to push from.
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
    """Park (or silently drop) a conflict-resolution run that never landed
    a usable commit. Returns True when the tick is fully handled.

    Covers the three dispositions that precede any HEAD inspection: a
    shutdown-sweep interruption (drop the result, return WITHOUT writing
    pinned state so the rebase re-runs from durable state), an agent
    timeout, and a rebase left mid-flight -- the last two parked as the
    session limit `parked` is where an account quota stopped the run.
    Returns False to let the caller inspect HEAD for a completed resolution.
    """
    dev_result = run.dev_result
    # Shutdown-sweep interruption: a conflict-resolution run the orchestrator
    # killed mid-flight has no trustworthy result, so ignore it and return
    # WITHOUT writing pinned state -- the caller's in-memory watermark /
    # session mutations are discarded and the next process re-runs the rebase
    # from durable state. Must precede the timeout / unfinished-rebase branches.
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
    """Park a run that returned with the rebase still mid-flight; True where it did.

    A HEAD that moved during an unfinished rebase says nothing about whether
    the conflicts were resolved, so nothing it left may be published -- nor
    any report of it recorded, which would describe a branch that is not
    finished being written. Asked by the resolution funnel above and by the
    road a body edit's resume and the reply behind it take
    (`resume_reports`), each handing the park its own road as `parked`.

    A run an account quota stopped mid-rebase parks as the session limit it
    is rather than as `rebase_in_progress`: that reason refuses a bare
    `/orchestrator continue`, which is the one reply a quota stop needs once
    the quota resets.

    A report the drift road captured as its run returned is handed to
    nobody by this park, so the capture is withdrawn ahead of it
    (`implementing/captured_report.withdraws_the_capture`); a withdrawal that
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
    """Park a stalled run the account quota stopped through the shared question park; always True.

    That park sends it to the session-limit branch -- `agent_silent` pinned,
    `agent_session_limit` reported, and the reset and diagnostics in the
    notice -- and the rebase stays as the run left it for the developer the
    continue resumes.
    """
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
    """Push a completed conflict resolution and flip to `validating`.

    Parks on push failure; on success bumps `conflict_round`, emits the
    `agent_resolved` audit event, and hands to `validating` so the
    reviewer re-runs against the resolved branch. Writes pinned state on
    every exit.

    A resolution is a candidate for a pull request the remote already carries
    like any other -- an agent resolving conflicts writes code, and a rebase
    onto a base that has moved changes what the branch adds to it -- so the
    size gate stands in front of this push too. A held candidate ends the tick
    here: the gate has parked the issue or handed it to the adjudication, and
    the hand to `validating` below would move it off the state the gate just
    set. The lease stays the CALLER's, because both callers read the head
    their push replaces before the agent ran and the gate reads that pull
    request again after it: a fresh conflict names the pre-rebase head it
    rebased from, and a resumed park names the tip the pull request was
    fetched at. Left to the reading taken afterwards, a push that landed
    while the agent was out would become the lease this force-push replaces.
    """
    branch = _naming._resolve_branch_name(
        ctx.state, ctx.spec, ctx.issue.number,
    )
    published = _late_push._publishes(
        _late_records._gate(ctx.gh, ctx.spec, ctx.issue, ctx.state, wt),
        branch,
        _late_gate_models._Entered(
            head=force_with_lease or "",
            # The commit the resolution left, so a checkout something moved
            # between that read and the gate's own is refused rather than
            # measured and pushed as this round's resolution.
            candidate=after_sha,
            # The round this resolution earned, handed to the gate for the
            # exit where this caller never reaches the tail: a hold relabels to
            # the adjudication, and the resumed tick would read the published
            # commit as a branch already carrying its base -- the no-op flip,
            # which resolves nothing and stamps no `last_conflict_resolved_at`.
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

    # Pushed branch diff (fresh conflict resolution OR awaiting-human resume
    # that landed a commit) -> hand straight back to validating; the single
    # docs pass runs after final reviewer approval.
    _transitions._hand_resolved_round_to_validating(
        ctx, conflict_round, ctx.state.get(_pinned_keys.PR_NUMBER),
        outcome=_transitions._AGENT_RESOLVED, sha=after_sha,
    )
