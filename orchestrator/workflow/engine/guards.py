# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a finished agent run is allowed to leave behind, and the park that waits for a human.

The refusals and the park share one rule: the handler owns the
`gh.write_pinned_state` behind them. `_ignore_if_never_invoked`,
`_ignore_if_interrupted`, and `_paused_during_agent_run` say "not this
run" by returning True and letting the caller `return` without writing, so the
in-memory `PinnedState` mutations it already staged are dropped.
`_park_awaiting_human` posts the HITL comment, stages the park, and still
leaves the write to the caller, so a park composes with whatever else that
handler staged rather than committing ahead of it.

None of the refusals holds back the run's usage: the tracked spawn asked for its
accounting as the run returned (`usage._run_agent_tracked`), so "writing
nothing" here means nothing of the run's disposition.

The correlation vocabulary a park reports beside its reason is declared and
screened here too, for the stages' parks that emit for themselves as well. What
a mid-run hold withholds, and which roads ask about an uninvoked launch first,
are in `docs/state-machine.md#workflow-labels` ("Workflow labels") and
`docs/state-machine.md#pinned-state` ("The agent-run circuit").
"""
from __future__ import annotations

import contextlib
import logging
import math
from typing import Any, NamedTuple

from github.Issue import Issue

from orchestrator.agents.models import (
    AgentResult,
    is_shutdown_sweep_interrupted as _is_shutdown_sweep_interrupted,
)
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.github.labels import hard_skip_control_label
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import comments as _comments, park_watermarks as _park_watermarks
from orchestrator.workflow.state import stage_name

log = logging.getLogger("orchestrator.workflow")


def _ignore_if_interrupted(issue: Issue, agent_result: AgentResult) -> bool:
    """True when `agent_result` came from a run the shutdown sweep killed
    mid-flight (SIGTERM/SIGKILL), leaving durable pinned state untouched.

    Such a run carries no trustworthy outcome: no commit / question / timeout
    signal can be read from it. Which other results read the same way is
    `is_shutdown_sweep_interrupted`'s to say.

    Logs once at INFO so the interruption is visible without being mistaken
    for a real silence/timeout park.
    """
    if not _is_shutdown_sweep_interrupted(agent_result):
        return False
    log.info(
        "issue=#%d agent run interrupted by shutdown sweep; leaving durable "
        "state untouched for retry by the next process",
        issue.number,
    )
    return True


def _ignore_if_never_invoked(issue: Issue, agent_result: AgentResult) -> bool:
    """True when no process was ever invoked for `agent_result`.

    For a road that reads the worktree before it asks about interruption, which
    asks this first; what a park in such a launch's name would replace is in
    `docs/state-machine.md#pinned-state` ("The agent-run circuit").

    Nothing is logged loudly here: the refusal was already
    recorded where it was decided, and this is that decision arriving.
    """
    if agent_result.invoked:
        return False
    log.debug(
        "issue=#%d agent launch was refused before any process started; "
        "leaving durable state to whatever refused it",
        issue.number,
    )
    return True


def _paused_during_agent_run(
    gh: GitHubClient, issue: Issue, *, observe=None,
) -> bool:
    """True when a hard-skip control label (`paused` / `backlog`) was applied
    to `issue` while an agent run was in flight.

    The label is read from a FRESHLY fetched issue (`gh.get_issue`), never the
    stale handler `issue` whose labels were snapshotted before the run -- the
    whole point is to catch a label applied mid-run. A fetch failure returns
    False (publish as before): the guard is an additive safety net and must not
    itself strand a run that would otherwise have completed. `observe`, where
    given, is handed the issue that was fetched.
    """
    try:
        fresh = gh.get_issue(issue.number)
    except Exception:  # noqa: BLE001 - the guard is additive and must not strand a finished run
        log.debug(
            "issue=#%d not retrievable for post-agent pause check; proceeding",
            issue.number,
        )
        return False
    if observe is not None:
        observe(fresh)
    skip_label = hard_skip_control_label(fresh)
    if skip_label is None:
        return False
    log.info(
        "issue=#%d acquired %r during the agent run; leaving durable state "
        "untouched until the label is removed",
        issue.number, skip_label,
    )
    return True


# The values the `route` field below takes for a developer run, spelled once here so
# a literal cannot drift between the stages that name one. The road each names is in
# `docs/observability.md#audit-event-log-event_log_path`.
_ROUTE_DEV_RUN = "dev_run"
_ROUTE_DEV_DRIFT_RESUME = "dev_drift_resume"
_ROUTE_DEV_FIX = "dev_fix"
_ROUTE_DOCS_PASS = "docs_pass"
_ROUTE_CONFLICT_RESUME = "conflict_resume"
_ROUTE_CANDIDATE_PUBLICATION = "candidate_publication"
_ROUTE_REPORT_REFRESH = "report_refresh"


class _ParkedRun(NamedTuple):
    """A finished run handed to a park, and the road it came off.

    `conflict_round` is the round the run was given, None where its road names
    none, which both sinks drop. Why the route and that round travel with the
    run is in `docs/observability.md#audit-event-log-event_log_path`.
    """

    agent_result: AgentResult
    route: str
    conflict_round: int | None = None
    before_sha: str | None = None


ALLOWED_CORRELATION_FIELDS: frozenset[str] = frozenset((
    "route",
    "agent_role",
    "backend",
    "agent_spec",
    "session_id",
    "resume_session_id",
    "review_round",
    "retry_count",
    "pr_number",
    "conflict_round",
    "dirty_files",
    "exit_code",
    "timed_out",
    "sha",
    "reservation_id",
    "notice_id",
))


def _screened_correlation(correlation: dict[str, Any]) -> dict[str, Any]:
    """Return `correlation` once every field in it is one of the above.

    The allow-list is what keeps a `park_awaiting_human` record bounded. The
    audit log carries whatever a park hands it, so a field nobody declared
    would reach it unreviewed -- a free-form one with an agent transcript in
    it -- while the analytics record, which declares its fields, would be lost
    whole. Raising rather than dropping is what corrects the caller.
    """
    unsupported = set(correlation) - ALLOWED_CORRELATION_FIELDS
    if unsupported:
        raise TypeError(
            f"park_awaiting_human received unsupported correlation field(s): "
            f"{sorted(unsupported)}"
        )
    return correlation


def _safe_int(candidate: object) -> int | None:
    """Strictly normalize candidate to an int fail-open, dropping non-integers."""
    if isinstance(candidate, bool) or candidate is None:
        return None
    if isinstance(candidate, int):
        return candidate
    if isinstance(candidate, float) and math.isfinite(candidate) and candidate.is_integer():
        return int(candidate)
    if isinstance(candidate, str):
        with contextlib.suppress(ValueError, OverflowError):
            return int(candidate)
    return None


def _park_awaiting_human(
    *park: *tuple[GitHubClient, Issue, PinnedState, str],
    reason: str | None = None,
    bounded: bool = False,
    keep_reason: bool = False,
    **correlation: Any,
) -> None:
    """Post a message and mark the issue as awaiting a human reply.

    `park` is the client, the issue, its pinned state, and the message, in
    that order. Caller is responsible for `gh.write_pinned_state` afterwards.

    `reason` is what the emitted `park_awaiting_human` event says the park is
    for. `keep_reason=True` records it as the durable `park_reason` as well,
    for a park a later tick tells apart by that field. Left False,
    `park_reason` is cleared, so a transient park's reason (e.g. in_review
    `unmergeable`) never outlives a question or timeout park that follows it.
    The event is the same either way.

    Explicit bounded correlation fields passed via the remaining keyword
    arguments (`correlation`) forward to the emitted event. They go through
    `_screened_correlation` above, so an unsupported field raises `TypeError`
    before anything is posted or emitted.

    The watermark is the id of the notice this call POSTED, not the id the
    thread happens to end on afterwards. The two differ in exactly one case
    and it is the one that matters: a human replying between the post and this
    write. Read off the thread, their reply becomes the watermark and is
    skipped for good -- on a park whose whole point is waiting for a reply,
    that is the answer being thrown away by the question. Read off the comment
    we wrote, their reply is still there for the next poll.

    A post whose id nothing could read moves the mark nowhere. What a park
    may record itself as having read past is a comment actually posted and
    identified, and the thread's tip would cross whatever else stands on it.
    Our own unrecorded sentence then stays above the mark: a delivery record
    refuses it as forged (`prompt_delivery`), while a prompt's excerpt may
    keep it, as `prompt_inputs._prompt_comment_chunk` decides.

    `bounded=True` asks for the other answer, meant for a park that follows an
    agent RUN. The notice-id answer above is right for a refusal
    decided between two of one tick's own steps and wrong after minutes of
    somebody's compute: there the notice lands above whatever a human wrote
    while the agent was out, and crossing it is the answer being thrown away
    by the question. So a bounded park records the thread read only as far as
    `park_watermarks` can walk it -- through our own identified comments and
    no further, and nowhere at all where the walk has no floor, the post was
    never identified, or the thread cannot be re-read. Like `keep_reason` it is
    no correlation field: each decides a WRITE, so neither belongs to the event
    or the analytics payload. A park taken inside
    `park_watermarks.bounded_parks` is bounded without asking, which is how a
    disposition bounds a park several owners below the run it follows. Only a
    bounded park reads the ledger before posting: the walk needs it, and the
    ordinary park appends to that ledger without parsing what it already holds.
    """
    _screened_correlation(correlation)
    gh, issue, state, _ = park
    said_before = None
    if bounded or _park_watermarks._parks_bounded():
        said_before = _comments._orchestrator_ids(state)
    posted = _comments._post_issue_comment(*park)
    state.set(_pinned_keys.AWAITING_HUMAN, True)
    state.set(_pinned_keys.PARK_REASON, reason if keep_reason else None)
    if said_before is not None:
        _park_watermarks._stamp_read_this_far(gh, issue, state, said_before)
    elif getattr(posted, "id", None) is not None:
        state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, posted.id)
    # Nothing above moves the label, so it is still the one the park was taken under.
    gh.emit_event(
        "park_awaiting_human",
        issue_number=issue.number,
        stage=stage_name(gh.workflow_label(issue)),
        reason=reason,
        **correlation,
    )
