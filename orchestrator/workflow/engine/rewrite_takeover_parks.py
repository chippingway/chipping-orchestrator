# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The parks on either side of an auto-rebase replay handed to its late generation.

A park stands for one of three owners. The attempt's own road takes the
`auto_base_rebase_*` reasons, and the handoff (`rewrite_takeover`) retires
such a park with the attempt. The late domain takes every reason spelled
under its `late_` prefix, the size gate's and the adjudication's alike, and
shares the spent spawn budget's `retry_cap` with other stages; the
adjudication answers those on its own road. Every other park is somebody
else's question, and the adjudication is held behind it.

Why it is held there, why the attempt's notice outlives its park, and what a
reply to either is taken for, are in `docs/state-machine.md#base-refresh`
("Base refresh").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import attempts as _attempts, state as _base_sync_state
from orchestrator.workflow.engine import (
    pinned_commit_models as _commit_models,
    report_commits as _commits,
    retry_values as _retry_values,
    rewrite_replies as _rewrite_replies,
)
from orchestrator.workflow.late_split import keys as _late_keys, state as _late_state
from orchestrator.workflow.late_split.models import LateGeneration

log = logging.getLogger("orchestrator.workflow")

# The prefix the late domain's own park reasons are spelled under.
_LATE_PREFIX = "late_"

_PARK = (_pinned_keys.AWAITING_HUMAN, _pinned_keys.PARK_REASON)

# The write that spends a retry read past the shared watermark after the handoff:
# the two marks a retry is recorded read on, decided on the generation that
# took the replay over and on no park standing.
_SPENT_RETRY = _commits.ReportWrite(
    owned=frozenset(_rewrite_replies.REPLY_FIELDS),
    decided_on=frozenset((*_late_keys.LATE_STATE_KEYS, *_PARK)),
)


def stands_for_another_owner(state: PinnedState) -> bool:
    """Whether the park standing on `state` is neither the attempt's own nor the late domain's."""
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    reason = str(state.get(_pinned_keys.PARK_REASON) or "")
    owned = reason.startswith(_LATE_PREFIX) or reason == _retry_values.PARK_RETRY_CAP
    return not owned and reason not in _base_sync_state._AUTO_REBASE_PARK_REASONS


def retires_its_park(gh: GitHubClient, issue: Issue, staged: PinnedState) -> bool:
    """Retire the park the attempt's road left, and stage the retry it was answered with read; whether a park stood.

    The replies are those past the shared watermark `staged` carries as the
    park goes down; the thread is read for them behind that.
    """
    answering = _rewrite_replies.AttemptReplies.past(staged)
    if not _attempts._retires_its_park(staged):
        return False
    _rewrite_replies.records_the_retry(gh, issue, staged, answering)
    return True


def holds_the_adjudication(gh: GitHubClient, issue: Issue, state: PinnedState) -> bool:
    """Whether the adjudication of a replay this issue's generation took over is held this tick.

    Behind somebody else's park until a reply stands past the shared
    watermark, which may be below that park's notice or unset. With no park
    standing, and before the adjudication first reads the thread, the retries
    leading the replies past it are spent first, and the tick is held only
    where that write was refused or never confirmed.
    """
    generation = _late_state.read_late_generation(state)
    if not generation.publication.replayed_as(generation.candidate_sha):
        return False
    if stands_for_another_owner(state):
        return _waits_for_a_reply(gh, issue, state)
    return _spends_a_late_retry(gh, issue, state, generation)


def _waits_for_a_reply(gh: GitHubClient, issue: Issue, state: PinnedState) -> bool:
    """Whether no reply stands past the shared watermark beside the park another owner left; logged where none does."""
    if _rewrite_replies.replied_past_the_watermark(gh, issue, state):
        return False
    log.warning(
        "issue=#%d took its auto-rebase replay over beside a %r park nothing on its label answers; "
        "holding the adjudication until a human replies to it",
        issue.number, state.get(_pinned_keys.PARK_REASON),
    )
    return True


def _spends_a_late_retry(gh: GitHubClient, issue: Issue, state: PinnedState, generation: LateGeneration) -> bool:
    """Record read the retries leading the replies past the watermark; whether that write was refused or unconfirmed.

    Only before the adjudication's first reading of the thread -- its baseline
    unrecorded -- and with no park standing.
    """
    if state.get(_pinned_keys.AWAITING_HUMAN) or generation.title_body_hash is not None:
        return False
    commit = _commits.ReportCommit(gh, issue, state)
    staged = commit.staging()
    _rewrite_replies.records_the_retry(gh, issue, staged, _rewrite_replies.AttemptReplies.past(staged))
    if staged.state_data == state.state_data:
        return False
    status = commit.lands(staged, _SPENT_RETRY).status
    log.info(
        "issue=#%d records a retry of its taken-over auto-rebase replay read ahead of the adjudication: %s",
        issue.number, status.value,
    )
    return status is not _commit_models.CommitStatus.COMMITTED
