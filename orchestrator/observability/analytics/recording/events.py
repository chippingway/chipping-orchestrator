# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The event families a run appends to the analytics sink.

One owner for `append_record` and the four producer-facing
recorders that reach it directly -- a stage entered, a stage evaluated, a human
park recorded, and a repo's skill catalog scanned.

Each recorder dispatches its own ``append_record`` on this module,
which is what makes ``patch.object(events, "append_record", ...)`` intercept
an internal append.

This is the bottom of the recording graph: its one sibling import is
``models``, which is what lets the ``agent_exit`` composition above it reach the
append here.
"""

from __future__ import annotations

import dataclasses
import typing

from orchestrator.observability.analytics import config as analytics_config, sink
from orchestrator.observability.analytics.recording.models import (
    ParkAwaitingHumanFields,
    RepoSkillCatalogFields,
)

# The envelope and the log channel are the shared sink owner's, republished
# here because this is the import site a producer reaches them at.
build_record = sink.build_record
log = sink.log


def append_record(record: dict) -> None:
    """Append one JSONL line to the configured analytics sink."""
    sink.append_jsonl_record(
        analytics_config.live_settings().log_path,
        sink.ANALYTICS_FILE_LOCK,
        record,
    )


def record_stage_enter(*, repo: str, issue: int, stage: str) -> None:
    """Append the `stage_enter` analytics record emitted alongside the audit
    event of the same name."""
    append_record(
        build_record(
            repo=repo,
            issue=int(issue),
            event="stage_enter",
            stage=stage,
        )
    )


def record_stage_evaluation(
    *,
    repo: str,
    issue: int,
    stage: str | None,
    duration_s: float,
    evaluation_result: str,
) -> None:
    """Append one `stage_evaluation` record; `evaluation_result` is written under the record's `result` key."""
    append_record(
        build_record(
            repo=repo,
            issue=int(issue),
            event="stage_evaluation",
            stage=stage,
            duration_s=duration_s,
            result=evaluation_result,
        ),
    )


def record_park_awaiting_human(park: ParkAwaitingHumanFields) -> None:
    """Append one `park_awaiting_human` analytics record for an issue.

    Carries the request's fields with the issue number
    coerced to `int`, dropping any whose value is None.
    """
    park_fields = _request_fields(park)
    park_fields["issue"] = int(park.issue)
    append_record(
        build_record(
            event="park_awaiting_human",
            **park_fields,
        )
    )


def record_repo_skill_catalog(catalog: RepoSkillCatalogFields) -> None:
    """Append one `repo_skill_catalog` analytics record for a spec.

    Repo-level, not issue-scoped, so `issue` is the sentinel `0`.
    """
    append_record(
        build_record(
            issue=0,
            event="repo_skill_catalog",
            **_request_fields(catalog),
        )
    )


def _request_fields(request: ParkAwaitingHumanFields | RepoSkillCatalogFields) -> dict[str, typing.Any]:
    """Each field of a request under its own name, in declaration order, values as given rather than copied."""
    return {
        request_field.name: getattr(request, request_field.name)
        for request_field in dataclasses.fields(request)
    }
