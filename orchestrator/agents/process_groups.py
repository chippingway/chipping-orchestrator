# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The process-group operations a child started into its own group is torn down through.

Why a teardown is never about one pid is in
`docs/architecture.md#agent-subprocess-agentsrunnerrun_agent` ("Timeout cleanup").
"""
from __future__ import annotations

import os
import signal
import subprocess
from contextlib import suppress


def communicate_bounded(
    proc: subprocess.Popen,
    timeout: float,
) -> tuple[str, str] | None:
    """Communicate within a wall-clock cap, returning ``None`` on timeout.

    The cap is what keeps a descendant holding a pipe open from blocking the
    caller for as long as it does.
    """
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        return None
    return stdout or "", stderr or ""


def process_group_alive(process_group_id: int) -> bool:
    """Probe whether a process group still has a member, one exited but not yet reaped included."""
    try:
        os.killpg(process_group_id, 0)
    except ProcessLookupError:
        return False
    return True


def sigkill_unless_group_gone(
    proc: subprocess.Popen,
    timeout: float,
) -> None:
    """Wait for the leader, then SIGKILL any surviving process group."""
    leader_exited = True
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        leader_exited = False
    if leader_exited and not process_group_alive(proc.pid):
        return
    with suppress(ProcessLookupError):
        os.killpg(proc.pid, signal.SIGKILL)


def terminate_process_group(proc: subprocess.Popen) -> None:
    """SIGTERM one process group, then SIGKILL it if anything survives."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    sigkill_unless_group_gone(proc, timeout=5)
