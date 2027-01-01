# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Run settlement and manifest outcomes for a finished decomposer reply.

A finished run is settled, then its manifest acted on, corrected, or parked over, on either side
of the caller's check that the checkout is unchanged: steps 5 to 7 of
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing` ("`_handle_decomposing`").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.agents.models import AgentResult
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    agent_diagnostics as _agent_diagnostics,
    comments as _comments,
    decomposition_prompts as _decomposition_prompts,
    guards as _guards,
    messages as _messages,
    usage as _usage,
)
from orchestrator.workflow.stages.decomposition import (
    correction_notices as _correction_notices,
    correction_records as _correction_records,
    correction_road as _correction_road,
    correction_settlement as _correction_settlement,
    manifest as _manifest,
    split as _split,
    state as _state,
)
from orchestrator.workflow.stages.decomposition.models import _DecomposerRunPlan
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# What a question or silence asks of the correction road: nothing.
_NO_CORRECTION = _correction_road.CorrectionAsk()

# What a correction's own invalid manifest adds to the park it takes.
_CORRECTED = " after its one automatic correction"

# The longest stretch of the parser's error a park quotes -- the most a
# correction record keeps of one -- and what marks the rest left out: an
# invalid dependency's error spells the whole value it refused, which an
# answer can make longer than one comment.
_QUOTED_ERROR = _correction_records.MAX_DIAGNOSTIC
_ELIDED = "..."

# The role every park here is attributed to.
_ROLE = "decomposer"


def _park_unparsed_manifest(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    run_plan: _DecomposerRunPlan,
    given_up: _correction_records.CorrectionAttempt | None = None,
) -> None:
    """Park awaiting human when the decomposer produced no usable manifest.

    Either a malformed manifest (the parser names an error) OR no manifest at
    all (question / silence). `given_up` is an attempt armed with no launch granted. A park over it,
    or over the correction whose answer this is, may be withheld (`correction_settlement`,
    `correction_notices`), and what becomes of the attempt is `correction_settlement`'s to say.
    """
    if not _correction_settlement.parks(gh, issue, state, run_plan):
        return
    over = run_plan.correction or given_up
    error = _manifest._parse_manifest(run_plan.agent_result.last_message or "")[1]
    message, reason = _unparsed_notice(issue, run_plan, error)
    notice = _correction_notices.owing(gh, issue, state, over, message)
    if notice is None:
        return
    _guards._park_awaiting_human(
        gh, issue, state, notice,
        reason=reason,
        agent_role=_ROLE,
        session_id=run_plan.agent_result.session_id,
        retry_count=_guards._safe_int(state.get(_pinned_keys.RETRY_COUNT)),
    )
    if _correction_notices.recorded(gh, issue, state, over):
        _correction_settlement.spends_behind_park(gh, issue, state, run_plan, given_up)


def _unparsed_notice(issue: Issue, run_plan: _DecomposerRunPlan, error: str | None) -> tuple[str, str]:
    """What the park over an answer with no usable manifest says, and the reason its event names.

    A malformed manifest quotes the parser's `error` -- its first
    `_QUOTED_ERROR` characters, marked where it runs on -- and the rejected
    answer; a correction's own says it followed the one correction. No manifest at all is the
    decomposer's question, or its silence, and only the silent case carries stderr
    diagnostics, because an operator answering a real question does not need
    to read subprocess noise to do it.
    """
    decomposer_result = run_plan.agent_result
    last_msg = (decomposer_result.last_message or "").strip()
    if error is not None:
        corrected = "" if run_plan.correction is None else _CORRECTED
        if len(error) > _QUOTED_ERROR:
            error = error[:_QUOTED_ERROR] + _ELIDED
        invalid = (
            f"{config.HITL_MENTIONS} decomposer manifest invalid "
            f"({error}){corrected}; manual adjudication needed.\n\n"
            f"_Last decomposer message:_\n\n{_messages._as_blockquote(last_msg)}"
        )
        return invalid, "decomposer_invalid_manifest"
    if last_msg:
        return (
            f"{config.HITL_MENTIONS} decomposer needs your input to proceed:\n\n{_messages._as_blockquote(last_msg)}",
            "decomposer_question",
        )
    return _silent_notice(issue, decomposer_result), "decomposer_silent"


def _silent_notice(issue: Issue, decomposer_result: AgentResult) -> str:
    """What the park over a decomposer that said nothing says: its stderr tail and exit code.

    A run that wrote no stderr is quoted neither; the log line carries both.
    """
    log.warning(
        "issue=#%s decomposer produced no final message; "
        "exit_code=%d timed_out=%s stderr_tail=%r",
        issue.number,
        decomposer_result.exit_code,
        decomposer_result.timed_out,
        _agent_diagnostics._stderr_log_tail(decomposer_result),
    )
    quoted = _messages._as_blockquote("(decomposer produced no final message)")
    diag = _agent_diagnostics._format_stderr_diagnostics(decomposer_result, "Decomposer")
    return f"{config.HITL_MENTIONS} decomposer needs your input to proceed:\n\n{quoted}{diag}"


def _park_dirty_worktree(gh: GitHubClient, issue: Issue, state: PinnedState, run_plan: _DecomposerRunPlan) -> None:
    """Park a run that left commits or edits in its read-only checkout, the checkout kept by the caller.

    A correction's may be withheld (`correction_settlement`, `correction_notices`).
    """
    if not _correction_settlement.parks(gh, issue, state, run_plan):
        return
    message = (
        f"{config.HITL_MENTIONS} decomposer left commits or "
        "uncommitted changes in the worktree, but it must be "
        "read-only. Reset the worktree before resuming."
    )
    notice = _correction_notices.owing(gh, issue, state, run_plan.correction, message)
    if notice is None:
        return
    _guards._park_awaiting_human(
        gh, issue, state, notice,
        reason="decomposer_dirty",
        agent_role=_ROLE,
        session_id=run_plan.agent_result.session_id,
        retry_count=_guards._safe_int(state.get(_pinned_keys.RETRY_COUNT)),
    )
    if _correction_notices.recorded(gh, issue, state, run_plan.correction):
        _correction_settlement.spends_behind_park(gh, issue, state, run_plan)


def _finalize_single_decision(
    gh: GitHubClient, issue: Issue, state: PinnedState, parsed: dict,
) -> None:
    """Finalize a `single` manifest: post the rationale and flip to `ready`.

    The write clearing a rationale an earlier split recorded goes out while the issue still wears
    `decomposing`, because the flip sets the label before it writes and a pass that died between the
    two would leave that account standing on a `ready` issue.
    """
    _comments._post_issue_comment(
        gh, issue, state,
        _decomposition_prompts._build_single_decision_comment(parsed),
    )
    state.set("decomposed_at", _usage._now_iso())
    if state.get(_state._SPLIT_RATIONALE) is not None:
        state.set(_state._SPLIT_RATIONALE, None)
        gh.write_pinned_state(issue, state)
    gh.set_workflow_label(issue, WorkflowLabel.READY)
    gh.write_pinned_state(issue, state)


def _dispatch_decomposer_manifest(
    gh: GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    state: PinnedState,
    run_plan: _DecomposerRunPlan,
) -> bool:
    """Parse the decomposer's final message and route on the outcome; whether a correction's run now needs disposing.

    Makes nothing of a usable manifest `correction_settlement.clears` refuses. Otherwise
    finalizes a `single` decision to `ready`, or hands a `split` to its
    transaction (`split`).

    A refused manifest first asks for the one correction it may earn (`correction_road.requests`):
    where that launches, its run is laid onto `run_plan` and True asks the caller to dispose of it
    too. A tick the request holds ends here. `_park_unparsed_manifest` is called over a refused
    manifest the request neither held nor launched for, and over an answer with no manifest at all.
    """
    parsed, error = _manifest._parse_manifest(run_plan.agent_result.last_message or "")

    if parsed is None:
        asked = _NO_CORRECTION
        if error is not None:
            asked = _correction_road.requests(gh, spec, issue, state, run_plan)
        if asked.launched is not None:
            run_plan.corrected_by(asked.attempt, asked.launched, bounded=asked.bounded)
            return True
        if not asked.held:
            _park_unparsed_manifest(gh, issue, state, run_plan, asked.attempt)
        return False

    if not _correction_settlement.clears(gh, issue, state, run_plan):
        return False

    if parsed["decision"] == "single":
        _finalize_single_decision(gh, issue, state, parsed)
        return False

    split_plan = _split._create_child_issues(gh, spec, issue, state, parsed)
    if split_plan is not None:
        _split._finalize_split(gh, spec, issue, state, split_plan)
    return False


def _settle_decomposer_run(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    run_plan: _DecomposerRunPlan,
) -> bool:
    """Stamp this run and ask for a park on a timeout; hold on a live pause or unresolved accounting.

    A correction's park may be withheld (`correction_settlement`, `correction_notices`).
    Returns True when the caller must return (held or timed out), False
    to continue to the dirty-worktree check and manifest dispatch.

    What a run was handed off a tick's frozen read is settled here, past the
    holds, where `DecomposerReplies.settle` takes the run as having read it; the
    bounded park behind it starts its walk at the boundary that leaves. A
    correction's run settles none.
    """
    decomposer_result = run_plan.agent_result
    if decomposer_result.unaccounted or _guards._paused_during_agent_run(gh, issue):
        return True

    if run_plan.replies is not None and run_plan.correction is None:
        run_plan.replies.settle(state, decomposer_result)
    state.set(_pinned_keys.LAST_AGENT_ACTION_AT, _usage._now_iso())

    if decomposer_result.timed_out:
        if not _correction_settlement.parks(gh, issue, state, run_plan):
            return True
        timed_out = (
            f"{config.HITL_MENTIONS} decomposer timed out after "
            f"{config.AGENT_TIMEOUT}s, manual intervention needed."
        )
        notice = _correction_notices.owing(gh, issue, state, run_plan.correction, timed_out)
        if notice is None:
            return True
        _guards._park_awaiting_human(
            gh, issue, state, notice,
            reason="decomposer_timeout",
            agent_role=_ROLE,
            session_id=decomposer_result.session_id,
            retry_count=_guards._safe_int(state.get(_pinned_keys.RETRY_COUNT)),
        )
        if _correction_notices.recorded(gh, issue, state, run_plan.correction):
            _correction_settlement.spends_behind_park(gh, issue, state, run_plan)
        return True
    return False
