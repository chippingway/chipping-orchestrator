# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the analytics and trajectory sinks share on the way to disk.

One owner for everything the two JSONL files answer the same way: the envelope
every record satisfies, the encoding and locking discipline one line reaches
disk under, the fail-open answer to a filesystem that refuses the write, and
the channel a refusal is reported on.

*Which* file a record lands in is the caller's, which is why the path arrives
as an argument rather than being read here.

This owner sits above every write package -- recording, trajectories, and
observations -- and imports nothing from any of them; the module map behind
`docs/architecture.md#observability` says why, and why each sink has its own lock.
"""

from __future__ import annotations

import datetime
import json
import logging
import threading
import typing
from pathlib import Path

log = logging.getLogger("orchestrator.analytics")

ANALYTICS_FILE_LOCK = threading.Lock()

TRAJECTORY_FILE_LOCK = threading.Lock()


def build_record(
    *,
    repo: str,
    issue: int,
    event: str,
    stage: str | None = None,
    **extras: typing.Any,
) -> dict:
    """Build a single analytics record.

    `ts` is the current UTC time at second precision in ISO-8601 form.
    `stage` and any extra whose value is None are dropped so callers can
    pass optional context unconditionally without polluting records that
    don't carry them.
    """
    rec: dict[str, typing.Any] = {
        "ts": datetime.datetime.now(datetime.UTC).isoformat(
            timespec="seconds",
        ),
        "repo": repo,
        "issue": int(issue),
        "event": event,
    }
    if stage is not None:
        rec["stage"] = stage
    for key, field_value in extras.items():
        if field_value is not None:
            rec[key] = field_value
    return rec


def append_jsonl_record(
    path: Path | None,
    lock: threading.Lock,
    record: dict,
) -> None:
    """Append one JSONL line to `path` under `lock`; no-op when `path` is
    None.

    OSError is logged and swallowed so a misconfigured path (read-only mount, disk full, permission failure)
    cannot stop the per-issue tick from making progress.

    `lock` covers the open and the write, so no prune in this process swaps
    the file between them (`retention_rewrite`).
    """
    if path is None:
        return
    serialized = json.dumps(record, sort_keys=True)
    try:
        write_jsonl_lines(path, lock, (serialized,))
    except OSError as error:
        log.warning("could not write record to %s: %s", path, error)


def write_jsonl_lines(
    path: Path,
    lock: threading.Lock,
    lines: typing.Sequence[str],
) -> None:
    """Append already serialized JSONL lines to `path` under `lock`, in one write.

    The filesystem half of `append_jsonl_record`, taken under the same lock
    and reached directly by a writer whose own failure boundary has to see
    the `OSError`, which this one raises.
    """
    joined = "".join(f"{line}\n" for line in lines)
    with lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(joined)
