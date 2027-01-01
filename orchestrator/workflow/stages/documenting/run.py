# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Getting the branch ready, and the three shapes one docs pass arrives in.

Both spawning shapes go through the shared dev resume rather than a bare
agent call so the docs pass participates in session rotation and overflow
recovery instead of replaying the whole transcript untracked.

The divergence guard, and what each shape anchors and drops as it begins, are in
`docs/state-machine.md#_handle_documenting-label-workflowdocumenting` ("`_handle_documenting`").
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.agents.models import AgentResult
from orchestrator.git import branch_transport as _branch_transport
from orchestrator.git.publication import probes as _publication_probes
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.github.comments import filter_trusted
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    delivery_records as _delivery_records,
    prompt_context as _prompt_context,
    prompts as _prompts,
    thread_delivery as _thread_delivery,
)
from orchestrator.workflow.stages.documenting import (
    failed_pass as _failed_pass,
    models as _models,
    parks as _parks,
    state as _state,
)
from orchestrator.workflow.stages.implementing import (
    resume as _dev_resume,
    resume_request as _dev_resume_request,
    session as _dev_session,
    session_read as _dev_session_read,
)

log = logging.getLogger("orchestrator.workflow")


def _prepare_documenting_worktree(ctx: _models._DocumentingContext, wt):
    """Refresh `<remote>/<branch>` and guard against a diverged worktree.

    Refresh the remote-tracking ref BEFORE the ahead/behind check. A
    stale local remote-tracking ref would mis-classify a "remote moved
    out from under us" situation as in-sync.

    Returns the worktree's ahead count vs. `<remote>/<branch>` and the head
    that count was taken against, or None when a fetch failure, an unreadable
    divergence, or a diverged worktree parked the issue (the caller must return).
    """
    spec = ctx.spec
    branch = ctx.branch
    fetch_branch = _branch_transport._authed_fetch(
        spec,
        f"+refs/heads/{branch}:refs/remotes/{spec.remote_name}/{branch}",
        cwd=wt,
    )
    if fetch_branch.returncode != 0:
        log.error(
            "issue=#%d documenting branch fetch failed: %s",
            ctx.issue.number, (fetch_branch.stderr or "").strip(),
        )
        _parks._park_documenting(
            ctx,
            f"{config.HITL_MENTIONS} `git fetch {spec.remote_name} "
            f"{branch}` failed during documenting; see orchestrator logs.",
            "fetch_failed",
        )
        return None

    divergence = _publication_probes._branch_divergence(spec, wt, branch)
    if not divergence.readable:
        log.error(
            "issue=#%d documenting could not read how far its worktree "
            "stands from %s/%s; refusing to run or push over a branch "
            "nothing compared",
            ctx.issue.number, spec.remote_name, branch,
        )
        _parks._park_documenting(
            ctx,
            f"{config.HITL_MENTIONS} how far this issue's worktree stands "
            f"from `{spec.remote_name}/{branch}` could not be read, so "
            "nothing was run and nothing was pushed: a reading that did not "
            "happen answers the same as a branch in sync, and acting on it "
            "would push a stale worktree over the real PR head. See "
            "orchestrator logs; the next tick fetches and reads it again.",
            "unreadable_divergence",
        )
        return None
    if divergence.behind > 0:
        _parks._park_documenting(
            ctx,
            f"{config.HITL_MENTIONS} worktree on `{branch}` is "
            f"{divergence.ahead} ahead and {divergence.behind} behind "
            f"`{spec.remote_name}/{branch}`; refusing to push a stale "
            "documenting branch over the real PR head. Manual intervention "
            "needed.",
            "diverged_branch",
        )
        return None

    return (divergence.ahead, divergence.tip)


def _documentation_request(
    ctx: _models._DocumentingContext, delivery: _delivery_records.IssuePromptDelivery,
) -> _dev_resume_request._DevResumeRequest:
    """Render the documentation instructions over the issue and thread captured together."""
    prompt = _prompts._build_documentation_prompt(
        ctx.spec, delivery.issue_text, delivery.rendered_text, config.default_repo_specs(),
    )
    return _dev_resume_request._DevResumeRequest(
        ctx.gh, ctx.spec, ctx.issue, ctx.state, prompt, followup_has_tracked_repos=True, delivery=delivery,
    )


def _answered_reply(ctx: _models._DocumentingContext) -> _delivery_records.IssuePromptDelivery | None:
    """Move the reply boundary over the new trusted replies, and read the thread the resume's prompt quotes.

    None, moving nothing, where no trusted reply has arrived.

    The boundary and delivery are moved apart here because the prompt is
    bounded. The boundary goes over every new trusted reply -- the park is
    answered, and its next wait is for a reply above them -- while what the
    prompt delivered is the record of this read, which the resume settles
    once a process was launched with it (`thread_delivery.records_delivery`).
    """
    new_comments = filter_trusted(
        ctx.gh.comments_after(
            ctx.issue, ctx.state.get(_pinned_keys.LAST_ACTION_COMMENT_ID),
        ),
    )
    if not new_comments:
        return None
    ctx.state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, max(comment.id for comment in new_comments))
    return _prompt_context._delivered_thread(ctx.gh, ctx.issue, ctx.state)


def _resume_documenting_dev(
    ctx: _models._DocumentingContext, wt, ahead: int, remote_head: str,
):
    """Awaiting-human resume: rerun the FULL documentation prompt, not the new comments alone.

    Returns a `_DocumentingRun`, or None when there is no new trusted comment,
    or the record an Antigravity launch lands first did not land, and the tick
    should end without disposition.
    """
    delivered = _answered_reply(ctx)
    if delivered is None:
        return None
    # Read BEFORE the resume: read after it, HEAD would already be a commit the
    # run made, and the disposition would see no difference.
    before_sha = _verification_probes._head_sha(wt)
    ctx.state.set(_state._CHECKED_DOCS_SHA, before_sha or "")
    if not _failed_pass._armed(ctx, before_sha or ""):
        return None
    wt, documentation_result, paused = _dev_resume._resume_dev_with_text(_documentation_request(ctx, delivered))
    if documentation_result.invoked:
        _thread_delivery.records_delivery(ctx.state, delivered)
    return _models._DocumentingRun(
        wt, documentation_result, before_sha, False, paused, ahead,
        remote_head,
    )


def _recovered_documenting_run(
    ctx: _models._DocumentingContext, wt, ahead: int, remote_head: str,
):
    """Recovered worktree: synthesize a non-interrupted result for commits standing
    ahead of the remote, and skip the agent spawn.

    Empty `before_sha` makes the post-spawn check treat the recovered HEAD, where
    it can be read, as a fresh commit.
    """
    log.info(
        "issue=#%d documenting: %d recovered docs commit(s); "
        "skipping agent spawn and pushing",
        ctx.issue.number, ahead,
    )
    documentation_result = AgentResult(
        session_id=_dev_session_read._read_dev_session(ctx.state).session_id,
        last_message=(
            "(orchestrator restart: pushing previously committed docs)"
        ),
        exit_code=0,
        timed_out=False,
        stdout="",
        stderr="",
    )
    # No agent ran this tick (dispatch already gated the label at tick start),
    # so there is no live-pause window to observe here.
    return _models._DocumentingRun(
        wt, documentation_result, "", True, False, ahead, remote_head,
    )


def _fresh_documenting_run(
    ctx: _models._DocumentingContext, wt, ahead: int, remote_head: str,
):
    """Fresh docs pass: snapshot `before_sha`, stage it as `docs_checked_sha`
    beside the developer command, and resume the dev session with the docs prompt.

    Returns None, launching nothing, where the record an Antigravity launch
    lands first did not land (`failed_pass._armed`).
    """
    before_sha = _verification_probes._head_sha(wt)
    ctx.state.set(_state._CHECKED_DOCS_SHA, before_sha or "")
    _dev_session._pin_dev_command(ctx.state, _dev_session_read._read_dev_session(ctx.state).spec)
    if not _failed_pass._armed(ctx, before_sha or ""):
        return None
    wt, documentation_result, paused = _dev_resume._resume_dev_with_text(_documentation_request(
        ctx, _prompt_context.IssueRequirements.read(ctx.issue, ctx.state).conversation(),
    ))
    ctx.state.set(_pinned_keys.BRANCH, ctx.branch)
    return _models._DocumentingRun(
        wt, documentation_result, before_sha, False, paused, ahead,
        remote_head,
    )


def _run_documenting_dev(
    ctx: _models._DocumentingContext, wt, ahead: int, remote_head: str = "",
):
    """Run the docs pass and return its `_DocumentingRun` for disposition.

    A parked issue's reply comes first, then the park a launch with no recorded
    outcome earned (`failed_pass._unfinished_pass_owed`), then commits standing
    ahead of the remote (`ahead > 0`), then a fresh pass.

    Returns None where the park was taken, no trusted reply had arrived, or the
    launch's own record did not land, and the tick should end without
    disposition. A launch refused past that comes back as a run never invoked.
    """
    # Only where one stands, so an issue that never carried a verdict is given no key.
    if ctx.state.get(_pinned_keys.DOCS_VERDICT) is not None:
        ctx.state.set(_pinned_keys.DOCS_VERDICT, None)
    if ctx.state.get(_pinned_keys.AWAITING_HUMAN):
        return _resume_documenting_dev(ctx, wt, ahead, remote_head)
    if _failed_pass._unfinished_pass_owed(ctx):
        _parks._park_documenting_unvouched(ctx, ahead)
        return None
    if ahead > 0:
        return _recovered_documenting_run(ctx, wt, ahead, remote_head)
    return _fresh_documenting_run(ctx, wt, ahead, remote_head)
