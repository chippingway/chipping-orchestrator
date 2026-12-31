# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The parks a reviewer run its provider stopped takes, ahead of any VERDICT.

A Codex reviewer turn its provider stops can leave no final message beside a
non-zero exit, which is a silent crash's shape: read as a verdict, that would park
under `reviewer_failed`, a transient reason the next quiet tick clears into a
fresh reviewer. What the usage-limit and cybersecurity-filter parks taken here
instead record, what answers each, and what a continue spends is in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Mapping

from github.Issue import Issue

from orchestrator import config
from orchestrator.agents import provider_failures as _provider_failures
from orchestrator.config import credentials as _credentials
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.github.comments import authored_by_us
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    agent_diagnostics as _agent_diagnostics,
    comments as _comments,
    guards as _guards,
    messages as _messages,
)
from orchestrator.workflow.stages.validating import (
    models as _models,
    review_writes as _review_writes,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

# What a log line quotes of the provider's message: enough for the sentence or
# two it ordinarily sends, short enough that one WARNING still fits a screen.
_LOGGED_MESSAGE_BUDGET = 400

# What a launch's start spends, staged on the reading that start is written over.
_Spend = Callable[[PinnedState], None]

# What both notices promise, after naming the stop.
_RETRY_PROMISE = (
    "a trusted `/orchestrator continue` retries the reviewer; no later poll or "
    "other reply does, and the pull request, worktree, and review round stay "
    "as they are."
)


def parks_a_provider_stop(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    reviewer_run: _models._ReviewerRun,
) -> bool:
    """Park `reviewer_run` where its provider stopped it; whether its provider did.

    True as well where the park's commit was refused or never confirmed.
    """
    review = reviewer_run.agent_result
    stopped = _provider_failures.codex_usage_limit_failure(review)
    if stopped is not None:
        limit_notice = (
            "reviewer stopped on the exhausted Codex usage limit, so this round "
            f"produced no review. Once the limit resets, {_RETRY_PROMISE}"
            f"{_agent_diagnostics._format_usage_limit_diagnostics(stopped)}"
        )
        _parks(gh, issue, state, reviewer_run, (_state._REASON_REVIEWER_USAGE_LIMIT, limit_notice))
        return True
    flagged = _provider_failures.codex_cyber_policy_failure(review)
    if flagged is None:
        return False
    log.warning(
        "issue=#%s reviewer stopped by Codex's cybersecurity filter; code=%s message=%r",
        issue.number,
        flagged.code,
        _agent_diagnostics._bounded(
            _credentials.redact_secrets(flagged.message).strip(), _LOGGED_MESSAGE_BUDGET,
        ),
    )
    flag_notice = (
        "reviewer stopped on Codex's cybersecurity filter, so this round "
        "produced no review. A fresh reviewer would be handed the same subject, "
        f"so none is spawned by itself: {_RETRY_PROMISE} No verdict or "
        "verification evidence is changed."
        f"{_agent_diagnostics._format_cyber_policy_diagnostics(flagged)}"
    )
    state.set(_state._CYBER_POLICY_NOTICE, flag_notice)
    _parks(gh, issue, state, reviewer_run, (_state._REASON_REVIEWER_CYBER_POLICY, flag_notice))
    return True


def answers_the_park(context: _models._AwaitingValidation) -> bool:
    """Whether the batch frozen under a provider stop's park buys its fresh reviewer.

    Any trusted `/orchestrator continue` the batch carries answers the usage
    limit's park. The cybersecurity filter's is answered only by the newest
    such command, and only where it was written after the comment the park's
    floor names; that command is staged as the floor, for the launch it buys
    to spend (`spends_the_continue`). While that park still owes its notice,
    nothing answers it: the tick delivers the notice instead
    (`_delivers_the_notice`).
    """
    commands = _messages._parse_orchestrator_continue(list(context.comments))
    if context.park_reason != _state._REASON_REVIEWER_CYBER_POLICY:
        return bool(commands)
    owed = context.state.get(_state._CYBER_POLICY_NOTICE)
    if owed:
        _delivers_the_notice(context, owed)
        return False
    floor = _guards._safe_int(context.state.get(_state._CYBER_POLICY_FLOOR)) or 0
    if not commands or commands[-1].id <= floor:
        return False
    context.state.set(_state._CYBER_POLICY_FLOOR, commands[-1].id)
    return True


def spends_the_continue(state: PinnedState, landed: Mapping[str, object]) -> _Spend | None:
    """What a reviewer launch spends by starting: the cyber-policy continue this tick honored, or nothing.

    `landed` is the comment as the launch's own write left it, which carries
    nothing else the tick staged (`review_writes.lands_the_launch`). A floor
    `state` holds past it is the command `answers_the_park` staged, which the
    run charge lands in the very write the reviewer's process follows
    (`run_charge_state.AgentRunBudget.spends`).
    """
    honored = _guards._safe_int(state.get(_state._CYBER_POLICY_FLOOR))
    standing = _guards._safe_int(landed.get(_state._CYBER_POLICY_FLOOR)) or 0
    if honored is None or honored <= standing:
        return None
    return lambda durable: durable.set(_state._CYBER_POLICY_FLOOR, honored)


def _parks(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    reviewer_run: _models._ReviewerRun,
    park: tuple[str, str],
) -> None:
    """Park `reviewer_run` under `park`'s reason, its notice `park`'s words under the operator mention.

    A reviewer the cybersecurity filter stopped reviewed nothing, so its park
    keeps the drift baseline the comment held as the run returned, where it
    held one, rather than the one the round settled.
    """
    baseline = reviewer_run.resolved_over.get(_pinned_keys.USER_CONTENT_HASH)
    if park[0] == _state._REASON_REVIEWER_CYBER_POLICY and baseline is not None:
        state.set(_pinned_keys.USER_CONTENT_HASH, baseline)
    correlation = {
        "agent_role": "reviewer",
        "session_id": reviewer_run.agent_result.session_id,
        "review_round": reviewer_run.round_n,
        "retry_count": _guards._safe_int(state.get(_pinned_keys.RETRY_COUNT)),
        "pr_number": _guards._safe_int(reviewer_run.pr_number),
    }
    _review_writes.parks_the_return(gh, issue, state, reviewer_run, (
        park[0], lambda: _says(gh, issue, state, park, correlation),
    ))


def _says(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    park: tuple[str, str],
    correlation: dict,
) -> None:
    """Post `park`'s notice under the operator mention and keep its reason, the park's event carrying `correlation`.

    A cyber-policy notice whose post this orchestrator identified is recorded
    as said (`_records_the_notice`); one it could not identify leaves what the
    park owes as it stands, for a later tick to read back off the thread.
    """
    reason, notice = park
    mentioned = f"{config.HITL_MENTIONS} {notice}"
    before = _comments._orchestrator_ids(state)
    _guards._park_awaiting_human(
        gh, issue, state, mentioned, reason=reason, keep_reason=True, bounded=True, **correlation,
    )
    if reason == _state._REASON_REVIEWER_CYBER_POLICY:
        _records_the_notice(state, _comments._orchestrator_ids(state) - before)


def _records_the_notice(state: PinnedState, said: set[int]) -> None:
    """Record the newest of `said`, the comments a cyber-policy park's notice went out as, as its floor; owed no longer.

    Nothing is recorded where `said` is empty. The floor only rises, so a
    continue a run charge already spent stays spent.
    """
    if not said:
        return
    floor = _guards._safe_int(state.get(_state._CYBER_POLICY_FLOOR)) or 0
    state.set(_state._CYBER_POLICY_FLOOR, max(floor, *said))
    state.set(_state._CYBER_POLICY_NOTICE, None)


def _delivers_the_notice(context: _models._AwaitingValidation, owed: str) -> None:
    """Say the notice the cyber-policy park `context` was built on still owes, or record the one already said.

    Read back first, off the thread as the batch read it: a notice posted
    under a park edit that never landed, or whose id nothing could read, is
    there already -- ours by its author, carrying the owed words, and written
    after the park's floor -- and is recorded rather than said twice. Only a
    thread without one is told again, under a bounded park. Either way the
    pinned comment is written.
    """
    state = context.state
    floor = _guards._safe_int(state.get(_state._CYBER_POLICY_FLOOR)) or 0
    bot_login = context.gh.bot_login
    said = {
        posted.id for posted in context.batch.read
        if posted.id > floor and owed in (posted.body or "")
        and authored_by_us(posted, bot_login=bot_login)
    }
    if said:
        _comments._track_orchestrator_comment(state, *said)
        _records_the_notice(state, said)
    else:
        _says(
            context.gh, context.issue, state, (_state._REASON_REVIEWER_CYBER_POLICY, owed), {"agent_role": "reviewer"},
        )
    context.gh.write_pinned_state(context.issue, state)
