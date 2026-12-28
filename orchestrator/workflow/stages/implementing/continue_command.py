# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""`/orchestrator continue` on a parked issue, and why it is not a comment.

A bare `/orchestrator continue` is an operator retrying a stopped session, not
new requirements, and it is recognized here before any drift or resume
processing for exactly that reason: read as an ordinary comment it would shift
the user-content hash and resume the dev as though the issue had been edited.

Which parks it answers is the point. `agent_silent`, `agent_timeout`, and
`agent_execution_failed` are session failures an operator can retry once the
quota resets, the timeout is understood, or an unfinished command exits; a real
question park is not, so a continue that carries no guidance
is refused rather than replayed into a session that asked for words. The
refresh-time auto-rebase parks own their own retry comment, so this declines
them outright, and a continue that arrives ALONGSIDE genuine guidance is left
to the normal resume path, which feeds that guidance to the dev.

The spent spawn budget is the park asked ahead of all of that, and the one
where the command is the ONLY thing on a thread that means anything: what
stopped the issue is a budget rather than a missing answer, so words beside
the command are guidance for a developer nothing here can pay to run -- taken
with it rather than read instead of it -- and the classifier below would
refuse the one command that can lift the park as carrying no guidance. It is
also the one park that holds the tick with no command on the thread at all --
falling through, an ordinary reply would reach the resume, which takes the
flag down as a side effect and starts a session no budget was charged for.

What it classifies is the tick's one frozen batch (`_parked_batch`), which a
passthrough hands on to the drift check and the resume, because whether a
thread is all bare commands and whether a developer would be handed prose are
one question: a park notice of ours lands above a command a human wrote while
the agent was out, and counted as somebody's words here it turns an explicit
retry into a generic resume.

The retry itself does not hand the command text to the agent: the poisoned
session already carries the issue context in its transcript, or the resume
rotates it to a fresh spawn re-grounded off that same freeze's conversation,
less the commands the retry consumes. The command comments are marked consumed
up front so the retry cannot re-fire next tick -- safe only because every
fresh reply being a bare continue is the retry's own precondition, so nothing
with content is dropped. `user_content_hash` is deliberately left alone:
masking it here would swallow a real body edit that landed in the same window.
The mark is staged, not written: a retry a live hold keeps writes nothing, and
the road it was frozen on (`completion_roads.retry_road`) carries the mark in
the capture of a report it finished on, for its recovery to settle.
"""
from __future__ import annotations

from dataclasses import dataclass

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.base_sync import state as _base_sync_state
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.git.worktrees import naming as _naming
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    guards as _guards,
    messages as _messages,
    park_watermarks as _park_watermarks,
    prompt_notes as _prompt_notes,
    usage as _usage,
)
from orchestrator.workflow.stages.implementing import (
    disposition as _disposition,
    models as _models,
    resume as _resume,
    resume_batch as _resume_batch,
    resume_request as _resume_request,
    retry_cap as _retry_cap,
    worktree as _worktree,
)
from orchestrator.workflow.stages.implementing.completion_roads import RoadCheckout, retry_road


def _retry_parked_dev_session(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    batch: _resume_batch._ReplyBatch,
) -> None:
    """Resume the locked dev session as an intentional `/orchestrator continue`
    retry of a session-failure park (`agent_silent` / `agent_timeout` /
    `agent_execution_failed`), then
    dispose the result exactly like the awaiting-human resume path.

    Unlike the generic human-reply resume this does NOT feed the bare command
    text to the dev (`_prompt_notes._DEVELOPER_CONTINUE_RETRY_PROMPT` instead): the poisoned
    session already carries the issue context in its transcript, or
    `_resume_dev_with_text` rotates it to a re-grounded fresh spawn. The
    command comment(s) are marked consumed up front so the retry does not
    re-fire next tick -- every fresh reply is a bare continue here (the
    classifier's retry precondition), so this drops no guidance. The mark
    lands on the last of THOSE rather than on the thread tip, and a fresh
    spawn is handed the batch's own conversation less those commands, so what
    the agent reads and what the mark says it read are one reading.
    `user_content_hash` is deliberately NOT refreshed: a bare continue never
    shifts it, and masking it here would swallow a real body edit that landed
    in the same window before the dev could see it.
    """
    wt = _worktree._ensure_resume_worktree(spec, issue, state)
    state.set(
        _pinned_keys.LAST_ACTION_COMMENT_ID,
        max(comment.id for comment in batch.comments),
    )
    checkout = RoadCheckout(
        wt,
        _naming._resolve_branch_name(state, spec, issue.number),
        _verification_probes._head_sha(wt),
    )
    wt, agent_result, paused = _resume._resume_dev_with_text(_resume_request._DevResumeRequest(
        gh, spec, issue, state, _prompt_notes._DEVELOPER_CONTINUE_RETRY_PROMPT,
        pause_guard=True,
        regrounding=batch.retrying,
        completion=retry_road(batch, checkout),
    ))
    state.set(_pinned_keys.LAST_AGENT_ACTION_AT, _usage._now_iso())
    state.set(_pinned_keys.BRANCH, checkout.branch)
    # A shutdown-killed or live-paused resume leaves durable state untouched so
    # the next process re-detects and re-runs the retry (mirrors the drift and
    # fresh-spawn dispositions) -- past the charge, the accounting, and the
    # capture of an eligible return, which the recovery finishes once nothing
    # holds it.
    if _guards._ignore_if_interrupted(issue, agent_result):
        return
    if paused:
        return
    _disposition._dispose_agent_result(
        gh, spec, issue, state,
        _models._PreparedDevRun(agent_result, checkout.before_sha, False, wt),
    )


def _handle_parked_continue_command(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    batch: _resume_batch._ReplyBatch | None,
) -> bool:
    """Handle an operator `/orchestrator continue` on a parked `implementing`
    issue BEFORE generic user-content-drift / resume processing.

    `/orchestrator continue` is the recovery signal for a dev session that hit
    a session/usage limit, a transient provider refusal, a silent failure, or
    an unfinished command (`_park_session_limit` / `_park_provider_unavailable` /
    `_park_silent_failure` tag all three `agent_silent`; an implementer timeout
    tags `agent_timeout`; an unfinished command tags `agent_execution_failed`).
    Counted as an ordinary comment, the bare command would route through
    "issue body/content changed" drift handling and resume the dev for the
    wrong reason; a bare continue does not shift `user_content_hash`, and this
    handler routes it deliberately instead.

    Returns True when the command was fully handled this tick (an intentional
    retry ran, or a refusal was posted) and the caller must return. Returns
    False to fall through to the normal flow: the issue is not parked, the park
    belongs to the refresh-time rebase loop, there is no new comment, no
    continue command is present, or the command arrived alongside genuine
    guidance (which the normal resume / drift path feeds to the dev).

    The spent-budget park is asked first and answers for its own command, so
    the classifier below never sees one: it would read a continue there as a
    nudge at a park waiting for guidance and refuse it, which is the wrong
    thing to tell an operator whose command is the only reply that park can
    act on. That question also holds the tick whenever the park stands
    unanswered, so False past it is an issue this budget is not stopping.

    `batch` is the tick's one frozen read of a parked thread, None on a tick
    that is not parked. It is the caller's rather than this road's own,
    because a passthrough hands the same batch on to the drift check and the
    resume: read again there, a command or reply landing between the two
    reads would change who owns the tick and what the developer is handed.
    """
    if _retry_cap._park_owns_the_tick(gh, issue, state):
        return True
    decision = _parked_continue_decision(state, batch)
    if decision is None:
        return False
    if decision.action == "refuse":
        _park_watermarks._refuse_parked_continue(
            gh, issue, state, decision.comments,
        )
        gh.write_pinned_state(issue, state)
    else:
        _retry_parked_dev_session(
            gh, spec, issue, state, decision.batch,
        )
    return True


def _parked_batch(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> _resume_batch._ReplyBatch | None:
    """The one read a parked tick answers from, or None on a tick not parked.

    Frozen here, the first road to read it, and handed on by the handler to
    the drift check and the resume behind this one.
    """
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return None
    return _resume_batch._freeze(gh, issue, state)


@dataclass(frozen=True)
class _ParkedContinueDecision:
    """What the classifier answered, and the one frozen read it answered off."""

    action: str
    batch: _resume_batch._ReplyBatch

    @property
    def comments(self) -> list:
        """The replies classified, which are the replies an answer consumes."""
        return list(self.batch.comments)


def _parked_continue_decision(
    state: PinnedState, batch: _resume_batch._ReplyBatch | None,
) -> _ParkedContinueDecision | None:
    if batch is None or not state.get(_pinned_keys.AWAITING_HUMAN):
        return None
    park_reason = state.get(_pinned_keys.PARK_REASON)
    # Refresh-time auto-rebase parks own their operator retry comment.
    if park_reason in _base_sync_state._AUTO_REBASE_PARK_REASONS:
        return None
    # Classified off the batch a developer would be HANDED: our own notice
    # above a command, a pasted marker, or an answered run-grant command read
    # here as somebody speaking would pass the batch through to a resume that
    # spends the command as prose.
    #
    # Nothing to decide, and a batch that is not this road's to decide about.
    # The measurement park's own road would re-measure on one of these, and
    # this read comes after it handed the tick back -- so a command landing
    # between the two is in this batch and in nobody else's. Classified here
    # it is a continue on a park needing real guidance: refused, and consumed
    # past the refusal, so the operator's retry is gone and the reading they
    # asked for is one nothing will ever take. The freeze reserves it -- and
    # an authorization park's last command -- for the road that owns it.
    if batch.reserved or not batch.comments:
        return None
    action = _messages._continue_command_action(list(batch.comments), park_reason)
    if action == "passthrough":
        return None
    return _ParkedContinueDecision(action, batch)
