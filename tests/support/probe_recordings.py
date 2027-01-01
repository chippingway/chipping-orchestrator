# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One recording per key across every process of a parallel run.

The processes of one run each keep their own memo, so without this the same
question would launch an interpreter in every process that asks it. The runner
names a directory it made for the run and removes after it
(`RECORDINGS_DIRECTORY`), and the first process to ask holds the key's lock
while it takes the recording, so the others wait for that one rather than take
their own. A process killed while it holds the lock gives it up with nothing
recorded, and the next one to ask takes the recording itself.

A run that names no directory -- a plain `pytest` -- shares nothing: each
recording is taken where it is asked for.
"""
from __future__ import annotations

import fcntl
import json
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

RECORDINGS_DIRECTORY = "PARALLEL_RUN_RECORDINGS"

_ENCODING = "utf-8"


def recorded[Fields](key: str, take: Callable[[], Fields]) -> Fields:
    """What `take` answers for `key`, read back where a process of this run already took it.

    The answer has to survive JSON unchanged, since that is how the other
    processes read it. `key` names a file, so it holds no path separator.
    """
    directory = os.environ.get(RECORDINGS_DIRECTORY)
    if not directory:
        return take()
    recording = Path(directory, f"{key}.json")
    with _held(Path(directory, f"{key}.lock")):
        if recording.exists():
            return json.loads(recording.read_text(encoding=_ENCODING))
        answer = take()
        # Renamed into place, so a process killed mid-write leaves no half a
        # recording for the next holder of the lock to read.
        unfinished = recording.with_suffix(".unfinished")
        unfinished.write_text(json.dumps(answer), encoding=_ENCODING)
        unfinished.replace(recording)
        return answer


@contextmanager
def _held(lock: Path) -> Iterator[None]:
    """Hold `lock` against every other process, and every other thread of this one."""
    with lock.open("w", encoding=_ENCODING) as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        yield
