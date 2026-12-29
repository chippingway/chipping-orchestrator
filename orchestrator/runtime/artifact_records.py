# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The one bounded record a maintenance pass submits for a candidate it decided.

What one `terminal_artifact_cleanup` record counts, the fields it may carry,
and what never travels on it are in
`docs/observability.md#analytics-sink-analytics_log_path`
("`terminal_artifact_cleanup` records").
"""
from __future__ import annotations

import logging
from collections.abc import Iterable

from orchestrator.git.worktrees import naming as _naming
from orchestrator.git.worktrees.candidates import CandidateLayout
from orchestrator.git.worktrees.maintenance_results import MaintenanceOutcome, MaintenanceReason, MaintenanceResult
from orchestrator.observability.analytics.recording import events as _recording_events

# The channel `artifacts` reports the pass on, for the reason given there.
log = logging.getLogger("orchestrator.worktree_lifecycle")

CLEANUP_EVENT = "terminal_artifact_cleanup"

CLEANUP_PAYLOAD_FIELDS = ("outcome", "reason", "layout", "branch")

# What a refusal names in place of an issue number that is not a number.
_UNNAMED = "?"

# The reasons only ever spelled on a branch, whose subject is always one.
_BRANCH_REASONS = frozenset((
    MaintenanceReason.BRANCH_CHECKED_OUT,
    MaintenanceReason.REMOTE_DELETE_FAILED,
    MaintenanceReason.LOCAL_DELETE_FAILED,
))

# These three can be about either: the two tip readings are taken over a checkout
# and over a branch, and a retention names whatever kept the candidate, which can
# also be the issue, a label, or a pull request.
_EITHER_REASONS = frozenset((
    MaintenanceReason.UNPROVEN,
    MaintenanceReason.TIP_MOVED,
    MaintenanceReason.TIP_UNREADABLE,
))


def record_cleanup_results(answers: Iterable[MaintenanceResult]) -> None:
    """Submit one record to the analytics sink per answer `_recorded` can build one for."""
    for answer in answers:
        _recorded(answer)


def _recorded(answer: MaintenanceResult) -> None:
    """Attempt one candidate's record, logging an `Exception` instead of raising it.

    Total boundary, and it covers the payload as much as the write. A field
    that cannot prove itself a member of its own vocabulary produces no record
    rather than a record nobody should have written, and anything the write
    raises ends this one attempt -- in both cases the pass has already decided
    and acted, and the candidates behind this one are still attempted.

    The failure is named by its type rather than rendered, because an exception
    raised below is free to carry whatever it was handed in its message, and
    the log is the surface this record is bounded for.
    """
    named = _identity(answer)
    try:
        _recording_events.append_record(_recording_events.build_record(
            repo=answer.candidate.artifacts.spec.slug,
            issue=named,
            event=CLEANUP_EVENT,
            **_cleanup_payload(answer),
        ))
    except Exception as refused:  # noqa: BLE001 - a lost record may not cost the pass that had already acted
        log.warning(
            "issue=#%s artifact cleanup record was not written (%s); "
            "the pass and the candidates behind it are unaffected",
            named, type(refused).__name__,
        )


def _identity(answer: MaintenanceResult) -> object:
    """The issue number a record and a refusal may name, or a sentinel.

    Read before the record is attempted rather than inside it, so a refusal
    can say which candidate lost its record however it was refused -- and
    proved to be a number on the way, since a log line is the same surface the
    record is bounded for and a value the sink was protected from may not be
    written into it instead.
    """
    try:
        return int(answer.candidate.artifacts.issue_number)
    except Exception:  # noqa: BLE001 - an unreadable identity is reported, never raised
        return _UNNAMED


def _cleanup_payload(answer: MaintenanceResult) -> dict[str, str | None]:
    """The bounded fields one candidate's record carries beside the envelope.

    The vocabularies are proved again here rather than trusted to the dataclass
    they arrive on: a type annotation bounds nothing at runtime.
    """
    return {
        "outcome": _member(answer.outcome, MaintenanceOutcome),
        "reason": _member(answer.reason, MaintenanceReason),
        "layout": _member(answer.candidate.layout, CandidateLayout),
        "branch": _named_branch(answer),
    }


def _member(reported: object, vocabulary: type) -> str:
    """One field's own spelling, or a refusal that stops the whole record.

    A lookalike string is refused as squarely as prose: what makes the field
    safe to publish is that it came out of the closed set, not that it happens
    to read like a member of it.
    """
    if not isinstance(reported, vocabulary):
        raise TypeError(vocabulary.__name__)
    return str(reported)


def _named_branch(answer: MaintenanceResult) -> str | None:
    """The branch this answer is about, when it is this issue's own.

    What is published is the name derived from the repository and the issue
    number, and only where the result named exactly that. A `None` leaves the
    key off the record.
    """
    if not _names_a_branch(answer):
        return None
    artifacts = answer.candidate.artifacts
    published = _naming._branch_name(artifacts.spec, artifacts.issue_number)
    return published if published == answer.subject else None


def _names_a_branch(answer: MaintenanceResult) -> bool:
    """Whether what this answer is about can be named as a branch.

    The reason settles it outright for one only ever spelled on a branch, and
    for one never spelled on a branch. In between, a subject that is also one
    of this candidate's own checkouts is not published.
    """
    if answer.reason in _BRANCH_REASONS:
        return True
    if answer.reason not in _EITHER_REASONS:
        return False
    return answer.subject not in {
        str(worktree) for worktree in answer.candidate.artifacts.worktrees
    }
