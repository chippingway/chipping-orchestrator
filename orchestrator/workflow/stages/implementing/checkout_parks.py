# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Publication refusals for dirty or unreadable implementation checkouts.

A commit may publish only from a tree proved clean. The notice quotes the
result's message, and the reply watermark advances only over the owned notices
that the shared watermark reader can prove.

The event each refusal emits reports the tree it was taken on, never what the
run said about it: a typed reason for which half failed, the count of paths git
named where there is one, and the bounded correlation `park_correlation` builds.

The two refusals are in `docs/state-machine.md#_handle_implementing-label-workflowimplementing`.
"""
from __future__ import annotations

from typing import Any

from github.Issue import Issue

from orchestrator import config
from orchestrator.agents.models import AgentResult
from orchestrator.git.verification.status import _WorktreeStatus
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    guards as _guards,
    messages as _messages,
    park_watermarks as _park_watermarks,
)
from orchestrator.workflow.stages.implementing import park_correlation as _park_correlation, state as _state
from orchestrator.workflow.state import stage_name


def _on_unpublishable_tree(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    parked: _guards._ParkedRun,
    tree: _WorktreeStatus,
) -> None:
    """Park a tree a push may not be taken from, by which half of it failed.

    A status that named paths takes the dirty park, and one that named none the
    unreadable one (`status._WorktreeStatus`).
    """
    if tree.paths:
        _on_dirty_worktree(gh, issue, state, parked, list(tree.paths))
        return
    _on_unreadable_worktree(gh, issue, state, parked)


def _on_dirty_worktree(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    parked: _guards._ParkedRun,
    dirty: list[str],
) -> None:
    """Park instead of pushing when the tree carries paths git named.

    The record counts the paths and names none of them: a count says how much
    is loose, which is what an operator counting these refusals needs, while
    the paths themselves are repository content and belong in the notice on
    the thread rather than in two durable sinks.
    """
    _park_unpushable_tree(
        gh, issue, state,
        _dirty_worktree_message(parked.agent_result, dirty),
        _checkout_park_fields(
            state, parked, "dirty_worktree", dirty_files=len(dirty),
        ),
    )


def _on_unreadable_worktree(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    parked: _guards._ParkedRun,
) -> None:
    """Park instead of pushing when the tree could not be read at all.

    No `dirty_files` rides on this one, since nothing was counted.
    """
    _park_unpushable_tree(
        gh, issue, state,
        _unreadable_worktree_message(parked.agent_result),
        _checkout_park_fields(state, parked, "unreadable_worktree"),
    )


def _checkout_park_fields(
    state: PinnedState,
    parked: _guards._ParkedRun,
    reason: str,
    **extra: Any,
) -> dict[str, Any]:
    """The typed reason for a checkout refusal, and the payload beside it."""
    return {
        "reason": reason,
        **_park_correlation._correlated_fields(
            state, parked, timed_out=parked.agent_result.timed_out, **extra,
        ),
    }


def _park_unpushable_tree(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    message: str,
    reported: dict,
) -> None:
    """Post the refusal, hold the issue, and report it under its own reason."""
    said_before = _comments._orchestrator_ids(state)
    _comments._post_issue_comment(gh, issue, state, message)
    state.set(_pinned_keys.AWAITING_HUMAN, True)
    # Mirror `_on_question`: this needs human input, so stale transient state
    # must not auto-recover over it. Preserve failed-run execution attribution
    # evidence so a clean retry can still attribute the committed candidate.
    if state.get(_state._PRE_IMPLEMENT_SHA):
        state.set(_pinned_keys.PARK_REASON, _state._PARK_EXECUTION_FAILED)
    else:
        state.set(_pinned_keys.PARK_REASON, None)
    state.set(_state._SILENT_PARK_COUNT, 0)
    _park_watermarks._stamp_read_this_far(gh, issue, state, said_before)
    gh.emit_event(
        "park_awaiting_human",
        issue_number=issue.number,
        stage=stage_name(gh.workflow_label(issue)),
        **reported,
    )


def _unreadable_worktree_message(agent_result: AgentResult) -> str:
    last_msg = agent_result.last_message.strip()
    tail = ""
    if last_msg:
        quoted = _messages._as_blockquote(last_msg)
        tail = f"\n\n_Last agent message:_\n\n{quoted}"
    return (
        f"{config.HITL_MENTIONS} agent committed but this worktree's state "
        "could not be read (`git status` failed, or an index entry is marked "
        "`assume-unchanged`/`skip-worktree`); refusing to push a branch "
        "nothing here can prove matches the work. Clear what is blocking the "
        f"read, then reply and the orchestrator will resume the session.{tail}"
    )


def _dirty_worktree_message(
    agent_result: AgentResult, dirty: list[str],
) -> str:
    files_md = _messages._capped_paths(dirty, cap=10, joiner="\n", closing="- … ({} more)", bullet="- ")
    last_msg = agent_result.last_message.strip()
    tail = ""
    if last_msg:
        tail = f"\n\n_Last agent message:_\n\n{_messages._as_blockquote(last_msg)}"
    return (
        f"{config.HITL_MENTIONS} agent committed but left {len(dirty)} "
        f"uncommitted change(s); refusing to push an incomplete branch. "
        f"Reply with guidance and the orchestrator will resume the session.\n\n"
        f"{files_md}{tail}"
    )
