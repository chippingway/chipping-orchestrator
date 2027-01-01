# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Reading a finished docs run, in the order the checks have to happen.

A run an account quota stopped is asked about before either check below
would park it (`_parks_a_quota_stop`). A timeout is answered next because
nothing the run left on disk can be trusted, and parks as `agent_timeout`. The
dirty-tree check is third and blocks every outcome after it, and a run that
fell short of success is refused every outcome past that. Only then is HEAD
compared with `before_sha` for a commit to publish.

What each outcome parks under or goes on to is in
`docs/state-machine.md#_handle_documenting-label-workflowdocumenting` ("`_handle_documenting`").
"""
from __future__ import annotations

from dataclasses import replace

from orchestrator import config
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import paths as _worktree_paths
from orchestrator.workflow.engine import completion_verdicts as _completion_verdicts
from orchestrator.workflow.stages.documenting import (
    failed_pass as _failed_pass,
    models as _models,
    parks as _parks,
    publication as _publication,
)
from orchestrator.workflow.stages.implementing import session_read as _session_read


def _dispose_documenting_clean(
    ctx: _models._DocumentingContext,
    wt,
    run: _models._DocumentingRun,
    after_sha: str,
) -> None:
    """No readable change of HEAD: answer a declared `DOCS: NO_CHANGE`, or park. That explicit
    marker is the only signal that confirms the diff was checked and nothing
    was needed; anything else, silence included, parks via `_on_question`."""
    verdict, body = _completion_verdicts._parse_documentation_verdict(
        run.agent_result.last_message or "",
    )
    if verdict == "no_change":
        _publication._route_documenting_no_change(ctx, wt, run, after_sha, body)
        return
    _parks._park_documenting_question(ctx, run.agent_result)


def _parks_a_quota_stop(
    ctx: _models._DocumentingContext, run: _models._DocumentingRun, wt,
) -> bool:
    """Park a run an account quota stopped as the session limit where a timeout or an unclean tree would park it.

    Returns True where it parked. Unclean is anything short of a status that
    PROVED the tree clean. The timeout's park would drop the quota,
    its reset, and the diagnostics. A quota stop that did not time out over a
    clean tree is left to the checks behind this one.
    """
    agent_result = run.agent_result
    if not _session_read._is_session_limit(agent_result):
        return False
    if not agent_result.timed_out and _worktree_status._worktree_status(wt).is_clean:
        return False
    _parks._park_documenting_question(ctx, agent_result, before_sha=run.before_sha)
    return True


def _dispose_documenting_outcome(
    ctx: _models._DocumentingContext, run: _models._DocumentingRun,
) -> None:
    """Route the post-agent outcome, in the order the module docstring gives.
    Every branch finishes the tick."""
    wt = _worktree_paths._worktree_path(ctx.spec, ctx.issue.number)
    # Dropped here so whichever write this disposition ends in carries the drop too.
    _failed_pass._forget(ctx.state)
    if _parks_a_quota_stop(ctx, run, wt):
        return
    if run.agent_result.timed_out:
        _parks._park_documenting(
            ctx,
            f"{config.HITL_MENTIONS} agent timed out after "
            f"{config.AGENT_TIMEOUT}s, manual intervention needed.",
            "agent_timeout",
        )
        return

    after_sha = _verification_probes._head_sha(wt)

    # A dirty worktree blocks every downstream outcome: a push omits the
    # uncommitted files, and neither a no-change completion nor a question park
    # says that docs edits were left behind on disk, where whoever merges never
    # sees them.
    dirty = _worktree_status._worktree_dirty_files(wt)
    if dirty:
        _parks._park_documenting_dirty(ctx, run.agent_result, dirty)
        return

    if _failed_pass._fell_short(ctx, run.agent_result):
        # Classified with no final message, as Antigravity hands back every
        # run it failed: a response its own nonzero exit followed is no answer
        # a human owes guidance on, so it parks as the retryable silent exit
        # rather than as a question a bare continue would be refused on.
        _parks._park_documenting_question(
            ctx, replace(run.agent_result, last_message=""), before_sha=run.before_sha,
        )
        return

    if after_sha and after_sha != run.before_sha:
        _publication._push_docs_and_advance(
            ctx, wt, after_sha,
            _publication._documenting_commit_notice(run.recovered),
            entered_head=run.entered_head,
        )
        return

    _dispose_documenting_clean(ctx, wt, run, after_sha)
