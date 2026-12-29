# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one read of the trajectory file comes back with, and what it survives.

A blank line, a line with a JSON syntax error, and a record
belonging to another producer are each skipped rather than raised over: one
hand-edited or half-written entry costs its own row instead of the whole view.
A line that is not UTF-8, nests too deep, or holds an integer past Python's digit limit still raises.

Runs come back newest first, and the position a line was counted off with is
the tiebreak. Timestamps are second-precision, so two records of the same
second have no order of their own -- but the file is append-only, which makes
the one appended later the more recent.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from orchestrator.observability.trajectory_viewer import parsing
from orchestrator.observability.trajectory_viewer.runs import TrajectoryRun

log = logging.getLogger("orchestrator.trajectory_reader")


def parse_trajectory_line(line: str, *, sequence: int) -> TrajectoryRun | None:
    if not line.strip():
        return None
    try:
        record_object = json.loads(line)
    except json.JSONDecodeError:
        return None
    return parsing.parse_record(record_object, sequence=sequence)


def read_trajectory_file(path: Path) -> list[TrajectoryRun]:
    runs: list[TrajectoryRun] = []
    with path.open("r", encoding="utf-8") as trajectory_file:
        for sequence, line in enumerate(trajectory_file):
            run = parse_trajectory_line(line, sequence=sequence)
            if run is not None:
                runs.append(run)
    return runs


def read_trajectories(log_path: Path | None) -> list[TrajectoryRun]:
    if log_path is None:
        return []
    try:
        runs = read_trajectory_file(log_path)
    except FileNotFoundError:
        return []
    except OSError as error:
        log.warning("could not read trajectory log %s: %s", log_path, error)
        return []
    runs.sort(key=run_sort_key, reverse=True)
    return runs


def run_sort_key(run: TrajectoryRun) -> tuple[str, int]:
    return run.ts, run.seq
