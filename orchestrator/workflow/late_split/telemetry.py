# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The dual emission one late event is written to both sinks by.

One call, two independent writes: the audit stream through the client's own
`emit_event`, and the analytics stream through the recording package's
envelope and append. Both carry the identical bounded payload the `records`
owner built, so an operator analyzing the JSONL audit copy offline reaches the
same answers as the database over the analytics sink -- which is the point of
writing twice rather than choosing one.

How each write and a refused build fail open, and what a refusal and `stage`
may say, are in `docs/observability.md#audit-event-log-event_log_path`
("Late-split records (both sinks)").
"""
from __future__ import annotations

import logging
from types import MappingProxyType
from typing import Any

from orchestrator.github.client import GitHubClient
from orchestrator.observability.analytics.recording import events as _recording_events
from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow import state as _workflow_state
from orchestrator.workflow.late_split import events as _events, records as _records
from orchestrator.workflow.late_split.models import LateGeneration

log = logging.getLogger("orchestrator.workflow")

# Every name a caller may give a stage by, mapped to the tag the sinks record:
# the bare stage tag each handler names its state by, and the canonical label.
_STAGE_TAGS = MappingProxyType({
    name: _workflow_state.stage_name(member)
    for member in _workflow_state.WorkflowLabel
    for name in (str(member), _workflow_state.stage_name(member))
})


def emit_late_event(
    gh: GitHubClient,
    event: _events.LateEvent,
    generation: LateGeneration,
    *,
    stage: str | None = None,
) -> dict[str, Any]:
    """Write one late event to the audit and analytics sinks, and return it.

    `stage` is the state the issue sits in, named as either its canonical
    workflow label or the bare tag under it; what reaches the sinks is always
    the tag.

    Returns the payload both sinks were handed, or an empty one when the
    contract refused it and nothing was written.
    """
    try:
        recordable = _recordable(event, generation, stage)
    except Exception as refused:  # noqa: BLE001 - a refused record may not break the tick that emitted it
        _report_refusal(event, generation, refused)
        return {}
    payload, tag = recordable
    family = str(event.family)
    _emit_audit(gh, family, generation.current_issue, tag, payload)
    _emit_analytics(gh, family, generation.current_issue, tag, payload)
    return payload


def _report_refusal(
    event: _events.LateEvent,
    generation: LateGeneration,
    refused: Exception,
) -> None:
    """Log a refused record without quoting what it was refused for.

    The issue and the family are reported only if they validate, as a
    sentinel otherwise, and the failure only through `_reported`.
    """
    issue_number = _pinned_values.as_identity(
        getattr(generation, "current_issue", None),
    )
    family = getattr(event, "family", None)
    log.error(
        "issue=#%s: %s refused as a late record (%s); nothing emitted",
        issue_number or _formats.UNNAMED,
        family if isinstance(family, _events.LateEventFamily) else _formats.UNNAMED,
        _reported(refused),
    )


def _reported(refused: Exception) -> str:
    """What a refusal may say about why it happened.

    This domain's own refusals are built from field names, vocabularies, and
    type names, so their message is safe to repeat and is the useful half of
    the line. Anything else is named by its type alone.
    """
    if isinstance(refused, _formats.InvalidLateValue):
        return str(refused)
    return type(refused).__name__


def _recordable(
    event: _events.LateEvent,
    generation: LateGeneration,
    stage: str | None,
) -> tuple:
    """The payload and the stage tag, or the refusal one of them raises."""
    return (
        _records.build_late_payload(event, generation), _stage_tag(stage),
    )


def _stage_tag(stage: str | None) -> str | None:
    """Return the bare stage tag a caller named, or refuse anything else.

    Looked up in the known stage names rather than trusted, so the closed set
    of workflow states is the whole of what either sink can be told an issue
    was in. A stage tag and an exact canonical label are known; everything
    else, prose included, is refused.
    """
    if stage is None:
        return None
    tag = _STAGE_TAGS.get(stage) if isinstance(stage, str) else None
    if tag is None:
        raise _formats.InvalidLateValue(
            f"stage is not a workflow state ({type(stage).__name__})",
        )
    return tag


def _emit_audit(
    gh: GitHubClient,
    family: str,
    issue_number: int,
    stage: str | None,
    payload: dict[str, Any],
) -> None:
    try:
        gh.emit_event(
            family,
            issue_number=issue_number,
            stage=stage,
            **payload,
        )
    except Exception:
        log.exception(
            "issue=#%s: %s audit emission failed; continuing",
            issue_number,
            family,
        )


def _emit_analytics(
    gh: GitHubClient,
    family: str,
    issue_number: int,
    stage: str | None,
    payload: dict[str, Any],
) -> None:
    try:
        _recording_events.append_record(
            _recording_events.build_record(
                repo=getattr(gh, "_repo_slug", None) or "",
                issue=issue_number,
                event=family,
                stage=stage,
                **payload,
            ),
        )
    except Exception:
        log.exception(
            "issue=#%s: %s analytics record failed; continuing",
            issue_number,
            family,
        )
