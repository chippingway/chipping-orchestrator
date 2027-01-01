# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The parks the documenting stage takes itself, and the reply boundary an unwind's park holds back.

The dirty-tree and question parks defer to the implementing owner rather than
composing their own notice, because both carry state this stage does not model
-- the classified reason and the silent-park streak that eventually rotates a
poisoned session, and the dirty-file count that rides on the event. A park
taken here makes its own pinned write.

What earns each park, and what a bare `/orchestrator continue` does with it, is in
`docs/state-machine.md#_handle_documenting-label-workflowdocumenting` ("`_handle_documenting`").
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator import config
from orchestrator.agents.models import AgentResult
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import guards as _guards
from orchestrator.workflow.stages.documenting import (
    failed_pass as _failed_pass,
    models as _models,
    state as _state,
)
from orchestrator.workflow.stages.implementing import checkout_parks as _checkout_parks, parks as _dev_parks
from orchestrator.workflow.state import WorkflowLabel

# A retryable reason: a bare continue reruns the docs pass on it.
_AGENT_SILENT = "agent_silent"


def _park_documenting(
    ctx: _models._DocumentingContext, message: str, reason: str,
) -> None:
    """Park the docs pass awaiting a human, `reason` kept as the durable
    `park_reason`.

    A park taken while a drift UNWIND is pending holds the reply boundary
    back instead of carrying it (`_holds_the_reply_boundary`). Writes pinned state.
    """
    boundary = ctx.state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    _guards._park_awaiting_human(
        ctx.gh, ctx.issue, ctx.state, message, reason=reason, keep_reason=True,
    )
    if ctx.state.get(_state._UNWIND_PENDING):
        _holds_the_reply_boundary(ctx.state, boundary)
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)


def _asked_since(state: PinnedState) -> int | None:
    """The comment a parked tick reads its replies from.

    A parked drift unwind's own boundary where one is recorded
    (`_holds_the_reply_boundary`), since that road puts the reply boundary back
    where it was; ordinarily the reply boundary.
    """
    asked_at = state.get(_state._UNWIND_ASKED_AT)
    if isinstance(asked_at, int):
        return asked_at
    return state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)


def _holds_the_reply_boundary(state: PinnedState, boundary) -> None:
    """Put back the reply boundary an unwind's park, or a continue refused on
    one, just moved, before the write that would make it durable.

    What the park's mark is still needed for is the silence that road keeps
    while nothing fresh has happened, so it is kept as the unwind's own
    boundary and the reply boundary goes back where it was. Both go down in
    the write the park was going to make anyway: a correction in a SECOND
    write is one a crash between them loses, and it loses it in the direction
    that strands the input -- a boundary on our notice, no unwind boundary
    beside it, and a gate that then falls back to the reply boundary and
    waits for a comment nobody has any reason to write.
    """
    asked_at = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    if isinstance(asked_at, int):
        state.set(_state._UNWIND_ASKED_AT, asked_at)
    state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, boundary)


def _park_documenting_without_pr(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> None:
    """Park a `documenting` issue that has no pinned `pr_number`.

    Documenting only runs against an existing PR worktree. Without a
    pinned `pr_number` we cannot anchor on the dev's branch and must not
    branch off the base (that would orphan the docs commit from the
    implementing PR). Parks once: one already awaiting a human is left as it is.
    """
    if state.get(_pinned_keys.AWAITING_HUMAN):
        return
    # The relabel instruction names the label verbatim: it is what the human
    # reading this has to type into GitHub, so it carries the namespace even
    # though the prose around it names the stage.
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} `{WorkflowLabel.DOCUMENTING}` without a "
        "pinned `pr_number`; the documenting stage runs against an existing "
        f"PR worktree. Relabel back to `{WorkflowLabel.IMPLEMENTING}` "
        "(the dev's PR opens there) after fixing.",
        reason="missing_pr_number",
    )
    gh.write_pinned_state(issue, state)


def _park_documenting_dirty(
    ctx: _models._DocumentingContext, documentation_result: AgentResult, dirty,
) -> None:
    """Park an uncommitted docs edit via `_on_dirty_worktree`; writes pinned
    state. The reported route names the docs pass, which only the caller can say.
    """
    _checkout_parks._on_dirty_worktree(
        ctx.gh, ctx.issue, ctx.state,
        _guards._ParkedRun(
            documentation_result, _guards._ROUTE_DOCS_PASS,
        ),
        dirty,
    )
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)


def _park_documenting_unvouched(ctx: _models._DocumentingContext, ahead: int) -> None:
    """Park `agent_silent` over a docs launch whose outcome nothing recorded.

    The launch record is dropped in the same write: the park now answers for
    it. Writes pinned state.
    """
    _failed_pass._forget(ctx.state)
    _park_documenting(
        ctx,
        f"{config.HITL_MENTIONS} a docs pass was launched on this branch and "
        "its outcome was never recorded as a success -- it failed while this "
        "issue was paused, its account quota stopped it, or the orchestrator "
        "stopped before recording it -- so nothing it left is published or "
        f"rerun unasked; this branch carries {ahead} docs commit(s) its pull "
        "request does not. Once whatever stopped it has cleared -- an "
        "exhausted account quota, once it resets -- reply with exactly "
        "`/orchestrator continue` to rerun the docs pass over this checkout; "
        "only a pass that succeeds publishes anything or advances the issue.",
        _AGENT_SILENT,
    )


def _park_documenting_question(
    ctx: _models._DocumentingContext,
    documentation_result: AgentResult,
    *,
    before_sha: str | None = None,
) -> None:
    """Park a quota stop, a failed run, or an unknown verdict via `_on_question`;
    writes pinned state.
    """
    _dev_parks._on_question(
        ctx.gh, ctx.issue, ctx.state,
        _guards._ParkedRun(
            documentation_result,
            _guards._ROUTE_DOCS_PASS,
            before_sha=before_sha,
        ),
    )
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)
