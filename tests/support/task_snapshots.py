# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Task snapshot and finding assessment lines, and the observation and review records a test sink received."""
from __future__ import annotations

import json
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

DESCRIPTION = "Add a foo flag to the CLI so users can turn foo on."
PROSE_LINE = "ANALYTICS: nothing else changed."
AREA_REPORT = f"What changed, by area:\nWORKFLOW: gate holds.\n{PROSE_LINE}\nDOCS: updated."
SCHEMA_PROSE = "ANALYTICS: schema v2 adds a column."
QUESTION_OPTIONS = "Two options:\nANALYTICS: keep the event name\nWORKFLOW: rename it\nWhich one?"
PLACEMENT_NOTE = "Move it before the first `REPORT:` line"


# What a developer handed a change request of one item answers it with, and what its prompt asks.
SCORES = 'ANALYTICS: finding-assessments v1 {"1": {"score": 4, "explanation": "Caught a real bug."}}'
ASKED = "items 1 to 1"


def snapshot_line(description: str = DESCRIPTION) -> str:
    """The attachment line carrying `description`."""
    payload = json.dumps({"description": description})
    return f"ANALYTICS: task-snapshot v1 {payload}"


@contextmanager
def collection(enabled: bool) -> Iterator[Path | None]:
    """An independent sink for one run with the specified collection setting."""
    with tempfile.TemporaryDirectory() as directory:
        yield Path(directory) / "analytics.jsonl" if enabled else None


def check_collection(case, check, *inputs) -> None:
    """Exercise a stage assertion once per collection setting, each with a fresh sink."""
    for enabled in (True, False):
        with case.subTest(collection=enabled), collection(enabled) as path:
            check(path, *inputs)


def observations(path: Path | None) -> list[dict]:
    if path is None or not path.exists():
        return []
    records = map(json.loads, path.read_text(encoding="utf-8").splitlines())
    return [record for record in records if record["event"] in {"task_snapshot", "observation_diagnostic"}]


def verdicts(path: Path | None) -> list[tuple[str, str]]:
    outcomes = []
    for row in observations(path):
        kind = row.get("category", row["event"])
        outcomes.append((kind, row["report_outcome"]))
    return outcomes


# The events a review batch and its findings are recorded as.
_REVIEW_EVENTS = ("review_batch", "review_finding")


def reviews(path: Path | None, events: tuple[str, ...] = _REVIEW_EVENTS) -> list[dict]:
    """The records of `events`, by default a review's, on the sink at `path`, oldest first."""
    if path is None or not path.exists():
        return []
    records = map(json.loads, path.read_text(encoding="utf-8").splitlines())
    return [record for record in records if record["event"] in events]


def scored(path: Path | None) -> list[tuple]:
    """Each finding assessment on the sink at `path` as its finding and score, and each of its diagnostics' category."""
    if path is None or not path.exists():
        return []
    records = map(json.loads, path.read_text(encoding="utf-8").splitlines())
    kept = [
        record for record in records
        if "rubric_version" in record or record.get("item") == "finding-assessments"
    ]
    return [
        (record.get("finding_ref"), record.get("score", record.get("category")))
        for record in kept
    ]
