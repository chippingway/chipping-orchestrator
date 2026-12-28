# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The developer run a human's guidance earns, and the prompt it runs under.

The two entry points below -- the guidance that buys a developer run, and the
reply to a revision that stalled -- are the whole of what the stage calls, and
both ask `late_revision_obligations` first, ahead of the notice and the spawn.
The guidance consumed, the park cleared, and the session recorded are staged
in memory, and the write that keeps any of them is the one the
reconciliation itself makes. A run that finished on a report is captured on
its own (`late_revision_road`), and a launch the run circuit refuses writes
none of the staged changes: a spent allowance leaves the park that circuit
attempts from a fresh read, and its other refusals leave no park
(`run_circuit._charge_launch`).

The `ACK:` contract the prompt shares with the reconciliation, and what a
revision consumes and when, are in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What the humans
can still change while a candidate is frozen").
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.agents import models as _agent_models, provider_failures as _provider_failures
from orchestrator.git.worktrees import paths as _worktree_paths
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    delivery_records as _delivery_records,
    guards as _guards,
    messages as _messages,
    prompt_context as _prompt_context,
    prompt_notes as _prompt_notes,
    thread_delivery as _thread_delivery,
    usage as _usage,
)
from orchestrator.workflow.engine.prompt_inputs import IssueText
from orchestrator.workflow.stages.decomposition import (
    late_models as _late_models,
    late_owner as _late_owner,
    late_park_state as _late_park_state,
    late_parks as _late_parks,
    late_revision_obligations as _late_obligations,
    late_revision_reconciliation as _late_reconciliation,
    late_revision_road as _late_revision_road,
)
from orchestrator.workflow.stages.decomposition.late_content_models import _LateContentSettlement, _LateContentSignal
from orchestrator.workflow.stages.decomposition.late_result_models import _LateDisposition
from orchestrator.workflow.stages.implementing import (
    resume as _dev_resume,
    resume_request as _dev_resume_request,
    session_read as _session_read,
)

log = logging.getLogger("orchestrator.workflow")

_DECOMPOSING_STAGE = "decomposing"

_REVISING_NOTICE = (
    ":pencil2: resuming the developer against your guidance; the committed "
    "candidate is re-measured from whatever it ends on."
)

_REVISION_PROMPT = (
    "The human replied about this issue while your committed work was being "
    "adjudicated for its size, and the issue ITSELF may have been edited "
    "since you last read it. What follows is the current requirements, not "
    "the ones your session started from -- re-read all of it, decide what it "
    "means for the work you already committed, and COMMIT any further "
    "changes in your current worktree. Do NOT push -- the orchestrator "
    "measures whatever commit the worktree ends on and takes it from "
    "there.\n\n"
    "Issue title: {title!r}\n\n"
    "Issue body:\n\n{body}\n\n"
    "Guidance:\n{guidance}\n\n"
    "Leave the worktree CLEAN: anything uncommitted is not part of the "
    "candidate and stops the re-measurement.\n\n"
    "{commit_style}\n\n"
    "{report}\n\n"
    "If you committed a change, or your report has to change to answer the "
    "guidance, end with a report outcome. If instead your existing commits "
    "already satisfy the guidance, no further change is needed, and nothing "
    "your report says has to change, leave the commit exactly as it is and "
    "end your final message with EXACTLY this marker, alone on its own "
    "line:\n\n"
    "  ACK: <one-line justification>\n\n"
    "The marker is the only thing that lets an unchanged commit through: "
    "without it, a run that changed nothing is read as one that could not "
    "answer, and the orchestrator parks for a human instead of re-measuring. "
    "So use `ACK:` ONLY when you are certain the committed work covers the "
    "guidance, and never in the same message as a report outcome. If you "
    "have a clarification question or are unsure, do NOT use it -- reply "
    "with the question and the orchestrator will park awaiting a human, "
    "quoting what you asked.\n\n"
    "{foreground}"
)


def _revise_from_guidance(
    context: _late_models._LateContext, signal: _LateContentSignal,
) -> _LateContentSettlement:
    """Resume the locked developer session with this guidance, then remeasure.

    The park this answers is cleared here, staged, so a
    run that then fails re-parks with the reason it actually failed for rather
    than leaving the issue claiming it is still waiting to be told what the
    edit meant.
    """
    stranded = _late_obligations._stranded_by_effects(context)
    if stranded is not None:
        return stranded
    latched = _latched_close(context)
    if latched is not None:
        return latched
    _comments._post_issue_comment(
        context.gh, context.issue, context.state, _REVISING_NOTICE,
    )
    _late_parks._answer_park(context)
    return _resumed(context, signal.delivered())


def _resumed(
    context: _late_models._LateContext, signal: _LateContentSignal,
) -> _LateContentSettlement:
    """Start the developer this guidance bought, then read what it left.

    The reading is consumed once the run is back and past the latch asked
    then, and nowhere earlier.
    """
    latched = _latched_close(context)
    if latched is not None:
        return latched
    worktree, agent_result, paused = _dev_resume._resume_dev_with_text(_revision_request(context, signal))
    if paused or _guards._ignore_if_interrupted(context.issue, agent_result):
        return _LateContentSettlement(
            disposition=_LateDisposition.DEFERRED,
        )
    context.state.set(_pinned_keys.LAST_AGENT_ACTION_AT, _usage._now_iso())
    latched = _latched_close(context)
    if latched is not None:
        return latched
    repays = _read_by(context, signal, agent_result)
    if agent_result.timed_out:
        log.warning(
            "issue=#%d the developer revision timed out after %ds; reading "
            "the worktree it left anyway",
            context.issue.number, config.AGENT_TIMEOUT,
        )
    return _late_reconciliation._reconcile_revised_candidate(
        context, worktree, agent_result, repays=repays,
    )


def _read_by(
    context: _late_models._LateContext,
    signal: _LateContentSignal,
    agent_result: _agent_models.AgentResult,
) -> bool:
    """Stage the reading this run was handed as consumed, if it worked on it.

    Reports whether the run's answer may repay the replies it was quoted
    whole. It is an answer only once the reconciliation lands on it, so the
    repayment is that owner's to stage: a question over an unchanged commit,
    a dirty tree, or a measurement nothing could take parks with the replies
    still owed to the run the answer to that park buys.

    A CLI that stopped before it started -- a quota stop, any refusal its
    provider answered the turn with (an auth refusal or a rate limit as much
    as an outage), a failed exit with nothing said -- read none of it, so
    nothing is consumed and nothing owed is repaid: the park that run earns
    stands over guidance still unread. The quota stop and the refusal are
    asked ahead of the timeout, because each names why the CLI stopped and a
    run that also ran out its clock stopped for that reason all the same. Any
    other timeout did work on the reading, and what it left is reconciled as
    its answer, so its guidance is consumed the way every stage consumes a
    timed-out batch; what it was quoted whole stays owed, since a run stopped
    short has acted on none of it for certain. What it read is delivered too.
    """
    said = (agent_result.last_message or "").strip()
    if (
        _session_read._is_session_limit(agent_result)
        or _provider_failures.is_provider_refusal(agent_result)
        or (agent_result.exit_code != 0 and not said and not agent_result.timed_out)
    ):
        return False
    _late_park_state._consume_reading(context, signal)
    _thread_delivery.DeliveredThread.read(context.state).carry(
        signal.fingerprint.comment_watermark_id, context.gh, context.issue, context.state,
        frozenset(issue_comment.id for issue_comment in signal.guidance),
    )
    return not agent_result.timed_out


def _latched_close(
    context: _late_models._LateContext,
) -> _LateContentSettlement | None:
    """Whether a poll's own reading ends this revision instead of running it.

    It asks the latch alone. `persisted` is set because the mark it leaves
    IS a pinned write of its own, and the caller must not take it as an
    outcome it still owes one for.
    """
    if _late_owner._latch_stops(context) is None:
        return None
    return _LateContentSettlement(
        disposition=_LateDisposition.CANCELLED, persisted=True,
    )


def _retry_revision(
    context: _late_models._LateContext, signal: _LateContentSignal,
) -> _LateContentSettlement:
    """What a human's reply to a stalled revision earns.

    Guidance means the work still has to change and buys another developer
    run. A bare continue does not: the developer already finished, and what
    failed was the reading of what it left -- so the checkout is re-read, the
    commit re-frozen, and the size measured again, with no agent spawned at
    all.

    Unless guidance the park's notice withheld is still unread: then the
    continue buys the developer run instead, with those words quoted whole.
    """
    if signal.guidance or (signal.bare_continue and signal.withheld):
        return _revise_from_guidance(context, signal)
    if not signal.bare_continue:
        return _LateContentSettlement(disposition=_LateDisposition.PARKED)
    stranded = _late_obligations._stranded_by_effects(context)
    if stranded is not None:
        return stranded
    _late_park_state._consume_reading(context, signal)
    return _late_reconciliation._reconcile_revised_candidate(
        context,
        _worktree_paths._worktree_path(context.spec, context.issue.number),
    )


def _revision_request(
    context: _late_models._LateContext, signal: _LateContentSignal,
) -> _dev_resume_request._DevResumeRequest:
    issue_text = IssueText(context.issue.number, *signal.text)
    return _dev_resume_request._DevResumeRequest(
        context.gh,
        context.spec,
        context.issue,
        context.state,
        _revision_prompt(issue_text, signal.guidance),
        stage=_DECOMPOSING_STAGE,
        pause_guard=True,
        delivery=_delivery_records.IssuePromptDelivery(
            entries=(), issue_text=issue_text, requirements_revision=signal.requirements_hash,
            rendered_text=_prompt_context._thread_text(signal.read),
        ),
        completion=_late_revision_road.road(context, signal),
    )


def _revision_prompt(issue: IssueText, guidance: tuple) -> str:
    """The followup one developer revision is resumed with."""
    quoted = "\n\n".join(
        _prompt_context._quote_comment_line(issue_comment)
        for issue_comment in guidance
    )
    return _REVISION_PROMPT.format(
        title=(issue.title or "").strip() or f"#{issue.number}",
        body=_messages._as_blockquote(
            (issue.body or "").strip() or _prompt_notes._NO_BODY,
        ),
        guidance=quoted or f"(see issue #{issue.number})",
        commit_style=_prompt_notes._COMMIT_STYLE_NOTE,
        report=_prompt_notes._DEVELOPER_REPORT_NOTE,
        foreground=_prompt_notes._FOREGROUND_ONLY_NOTE,
    )
