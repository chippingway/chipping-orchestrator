# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The versioned JSONL payloads an observation and its diagnostics are written as.

Two event kinds here, and the review kinds `reviews` builds on them, share
the analytics envelope (`sink.build_record`) and one payload version,
`observation_version`, which moves whenever a field here changes meaning.
What each field says is the Task snapshot records section behind
`docs/observability.md#analytics-sink-analytics_log_path`.

Identifiers are written whole and never cut; only a text is bounded, and the
record limit, like a line the redaction still finds a credential in, drops
texts rather than identifiers (`serialized`).
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from orchestrator.observability.analytics import invocation_identity, sink
from orchestrator.observability.analytics.observations import attachments, bounds

if TYPE_CHECKING:
    from orchestrator.agents.models import AgentInvocation

TASK_SNAPSHOT_EVENT = "task_snapshot"

DIAGNOSTIC_EVENT = "observation_diagnostic"

OBSERVATION_VERSION = 1

# The fields a record carries a bounded text in, which the record limit drops.
_TEXTS = (attachments.DESCRIPTION, "excerpt", "finding", "explanation")


@dataclass(frozen=True)
class ObservedRun:
    """The one invocation an observation is about, and what its road handed it.

    `invocation` is the process the reply came back from, `stage` the bare
    stage tag its records are attributed to, `route` the road it ran on, and
    `requirements_revision` the requirements the conversation the attempt ran
    in was handed -- None where the road holds none. `report_requirements`
    is the revision the run's report is stamped with, and spells the task
    reference. `report_outcome` is the verdict the workflow reached on the
    reply and hands to the recorder alongside the attachment.
    """

    invocation: AgentInvocation
    stage: str | None
    route: str
    requirements_revision: str | None
    report_requirements: str | None = None
    report_outcome: str | None = None


def task_reference(repo: str, issue: int, requirements_revision: str | None) -> str | None:
    """The reference a task snapshot is named by: `<repo>#<issue>@<requirements revision>`, or None.

    None where the repository or the revision is unknown: a reference
    missing either half names no task anybody could ask for.
    """
    if not repo or not requirements_revision:
        return None
    return f"{repo}#{issue}@{requirements_revision}"


def task_snapshot_record(run: ObservedRun, description: bounds.BoundedText) -> dict:
    """The `task_snapshot` record one attachment's description becomes."""
    return _observation(
        run,
        TASK_SNAPSHOT_EVENT,
        attachment_version=attachments.TASK_SNAPSHOT_VERSION,
        description=description.fields(),
    )


def diagnostic_record(
    run: ObservedRun,
    category: str,
    counts: dict,
    excerpt: bounds.BoundedText | None = None,
    **named: str | None,
) -> dict:
    """The `observation_diagnostic` record one problem becomes, about the task snapshot unless `named` says.

    `named` may add an `item`, a failed step's `error`, or an unscored entry's `finding_ref`.
    """
    fields = {"item": attachments.TASK_SNAPSHOT, **named}
    return _observation(
        run,
        DIAGNOSTIC_EVENT,
        category=category,
        counts=counts,
        excerpt=None if excerpt is None else excerpt.fields(),
        **fields,
    )


def serialized(record: dict, admits: Callable[[str], bool] = bounds.fits) -> str:
    """One record as its JSONL line, held to `bounds.RECORD_BYTES` and to `admits` by dropping its texts whole.

    Encoded exactly as the sink writes every other record, so the content
    hash the sync deduplicates by is the one it computes over the line.
    `admits` is the redaction's last look at the line as written
    (`redaction.Credentials.admits`): a line holding a credential keeps no
    text. A record still past the limit, or refused, with every text dropped
    is refused.
    """
    line = json.dumps(record, sort_keys=True)
    if bounds.fits(line) and admits(line):
        return line
    textless = {
        key: bounds.dropped(field) if key in _TEXTS else field
        for key, field in record.items()
    }
    line = json.dumps(textless, sort_keys=True)
    if not (bounds.fits(line) and admits(line)):
        raise ValueError(f"an observation record of {len(line)} bytes is refused with its texts dropped")
    return line


def _observation(run: ObservedRun, event: str, **fields: object) -> dict:
    """The envelope and the source every observation record carries, around `fields`."""
    invocation = run.invocation
    return sink.build_record(
        repo=invocation.repo,
        issue=invocation.issue,
        event=event,
        stage=run.stage,
        observation_version=OBSERVATION_VERSION,
        source=invocation_identity.invocation_fields(invocation),
        route=run.route,
        report_outcome=run.report_outcome,
        requirements_revision=run.requirements_revision,
        task_ref=task_reference(invocation.repo, invocation.issue, run.report_requirements),
        **fields,
    )
