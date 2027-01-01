# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which rejected initial decomposer answer earns a manifest correction, and how its conversation is resumed.

The error is asked of the parser again rather than carried from the caller,
so the one a correction is handed is the parser's refusal of the run's own final
answer. The requirements are the baseline the record carries
once the run's own settlement is staged -- the revision a frozen read handed
it, or the one the drift check measured its tick by -- since the arming is
held to that baseline reading as this very digest.

Which answers earn one, and what the resumed session is handed, is in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import logging
import re
from typing import NoReturn

from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.config import environment as _environment, models as _config_models
from orchestrator.git.worktrees import decomposition as _worktree_decomposition
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    decomposition_prompts as _prompts,
    run_requests as _run_requests,
)
from orchestrator.workflow.stages.decomposition import (
    correction_records as _records,
    manifest as _manifest,
    models as _models,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

# A saved session a resume may name: a single token that starts with a letter
# or a digit, so it is never read as an option.
_SESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*")

# What a correction's launch is charged and attributed under: the initial
# decomposition's own stage and role, since it is that decomposition's answer.
STAGE = "decomposing"
_ROLE = "decomposer"


def earned(issue: Issue, state: PinnedState, run_plan: _models._DecomposerRunPlan) -> _records.CorrectionSource | None:
    """The rejected run `run_plan` describes, as the attempt it earns is armed for; None where it earns none."""
    run = run_plan.agent_result
    if run_plan.correction is not None or not _completed(run):
        return None
    parsed, diagnostic = _manifest._parse_manifest(run.last_message or "")
    if parsed is not None or diagnostic is None:
        return None
    saved = _saved(state, run.session_id)
    if saved is None:
        log.info("issue=#%d its rejected manifest saved no conversation to correct; parking it", issue.number)
        return None
    return _records.CorrectionSource(run.invocation, state.get(_pinned_keys.USER_CONTENT_HASH), *saved, diagnostic)


def resumable(command: str) -> tuple[str, tuple[str, ...]] | None:
    """The backend and arguments a pinned decomposer `command` resumes under, or None where it parses to none."""
    try:
        return _environment.parse_agent_spec(_state._DECOMPOSER_AGENT, command, _refuse)
    except ValueError:
        return None


def resumed(
    spec: _config_models.RepoSpec, issue: Issue, source: _records.CorrectionSource,
) -> _run_requests._AgentRunRequest:
    """`source`'s saved session resumed under its pinned command, in the issue's read-only checkout, asked to correct.

    The command has to be one `resumable` parses.
    """
    backend, extra_args = resumable(source.command)
    checkout = _worktree_decomposition._decompose_worktree_path(spec, issue.number)
    if not checkout.exists():
        checkout = _worktree_decomposition._ensure_decompose_worktree(spec, issue.number)
    return _run_requests._AgentRunRequest(
        agent_role=_ROLE,
        stage=STAGE,
        backend=backend,
        prompt=_prompts._build_correction_prompt(source.diagnostic),
        cwd=checkout,
        agent_spec=source.command,
        resume_session_id=source.session,
        extra_args=extra_args,
    )


def launchable(command: object, session: object) -> bool:
    """Whether a correction may resume `session` under `command`: the command parses, and the session is one token.

    The resume hands the session on as a bare argument, so a saved value
    `_SESSION` does not match would select some other conversation, or none.
    """
    if not isinstance(command, str) or not isinstance(session, str):
        return False
    return resumable(command) is not None and _SESSION.fullmatch(session) is not None


def _saved(state: PinnedState, returned: str | None) -> tuple[str, str] | None:
    """The pinned decomposer command and session a correction would resume, or None where either is no resumable one.

    The pinned session has to be the one the rejected run itself `returned`:
    a run that surfaced no session id, or another, leaves standing a pin some
    earlier conversation wrote, which is not the conversation that answer was
    given in, and resuming it would correct the wrong decomposition.
    """
    command = state.get(_state._DECOMPOSER_AGENT)
    session = state.get(_state._DECOMPOSER_SESSION_ID)
    if returned is None or returned != session:
        return None
    return (command, session) if launchable(command, session) else None


def _completed(run: AgentResult) -> bool:
    """Whether `run` is a completed, accounted process whose answer is its own to stand by."""
    if not run.invoked or run.interrupted or run.timed_out:
        return False
    if run.exit_code != 0 or run.terminal_failure is not None or run.unfinished_steps:
        return False
    return not run.unaccounted and run.invocation is not None


def _refuse(message: str) -> NoReturn:
    """Raise where the pinned command does not parse, rather than abort the process as a setting would."""
    raise ValueError(message)
