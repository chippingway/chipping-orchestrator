# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Sequencing owner for a configured `VERIFY_COMMANDS` run.

This module owns the baseline, the ordering, the fail-fast decision, and the
transcript the result records. When a run is owed, what its child environment
leaves out, and what a refusal parks under are in
`docs/configuration.md#local-verification-gate`.
"""
from __future__ import annotations

import functools
import os
from pathlib import Path

from orchestrator.agents import environment as _environment, process_groups as _process_groups, processes as _processes
from orchestrator.git.verification import (
    models as _models,
    probes as _probes,
    process as _process,
    status as _worktree_status,
)


def _run_verify_command(
    worktree: Path,
    command: str,
    timeout: int,
    child_env: dict[str, str],
    baselines: tuple[str, str],
) -> _models.VerifyCommandOutcome:
    """Run and classify one command while registering its process group."""
    proc = _process._spawn_verify_command(worktree, command, child_env)
    with _processes.registered(proc):
        drained = _process_groups.communicate_bounded(proc, timeout)
        if drained is None:
            return _process._timeout_verify_result(proc, command, baselines)
        return _process._completed_verify_result(
            proc, command, drained, worktree, baselines,
        )


def _run_command_sequence(
    worktree: Path,
    commands: tuple[str, ...],
    timeout: int,
    child_env: dict[str, str],
    baselines: tuple[str, str],
) -> tuple[_models.VerifyCommandOutcome, ...]:
    """Outcomes of `commands` in order, ending at the first that refused."""
    attempted: list[_models.VerifyCommandOutcome] = []
    for command in commands:
        outcome = _run_verify_command(
            worktree, command, timeout, child_env, baselines,
        )
        attempted.append(outcome)
        if outcome.status != _models.VERIFY_STATUS_OK:
            break
    return tuple(attempted)


def _run_verify_commands(
    worktree: Path,
    commands: tuple[str, ...],
    timeout: int,
) -> _models.VerifyResult:
    """Run each command sequentially in `worktree` with a bounded timeout.

    Every result carries the configuration it ran under and the context
    revision minted from it. Empty `commands` returns ``status="not_run"``
    without reading or running anything.

    Otherwise the commit and its tree are read first, and the worktree has to
    read clean before any command runs -- a command that cleaned up changes
    already there would otherwise pass over content no recorded tree holds.
    Either reading failing refuses before anything runs.

    The first outcome other than ``"ok"`` ends the run, since the gate is
    "everything passed" and the operator only needs the first failure to
    triage. What a command left behind is read before the next one starts, so it
    is not put down to the next one.
    """
    record = functools.partial(
        _models.VerifyResult,
        configured_commands=commands,
        timeout=timeout,
        context_revision=_models._context_revision(commands, timeout),
    )
    if not commands:
        return record(status=_models.VERIFY_STATUS_NOT_RUN)
    commit = _probes._head_sha(worktree)
    tree = _probes._tree_sha(worktree, commit)
    if not tree:
        return record(
            status=_models.VERIFY_STATUS_FAILED, head_before=commit, tree_before=tree,
        )
    return _run_from_baseline(
        worktree,
        commands,
        timeout,
        (commit, tree),
        functools.partial(record, commit=commit, tree_identity=tree),
    )


def _run_from_baseline(
    worktree: Path,
    commands: tuple[str, ...],
    timeout: int,
    baselines: tuple[str, str],
    record: functools.partial[_models.VerifyResult],
) -> _models.VerifyResult:
    """Run `commands` from the commit and tree in `baselines` once the worktree reads clean."""
    status = _worktree_status._worktree_status(worktree)
    if not status.is_clean:
        return record(
            status=_models.VERIFY_STATUS_DIRTY,
            dirty_files=status.paths,
            head_before=baselines[0],
            tree_before=baselines[1],
        )
    # Verify commands run operator-configured shell against code the agent just
    # produced. `allow_provider_auth=False` is stricter than the agent
    # subprocess case: the agent CLI needs its provider key to reach its model,
    # but the verify shell does not.
    child_env = _environment.filter_agent_env(
        dict(os.environ), allow_provider_auth=False,
    )
    attempted = _run_command_sequence(
        worktree, commands, timeout, child_env, baselines,
    )
    terminal = attempted[-1]
    if terminal.status == _models.VERIFY_STATUS_OK:
        return record(status=_models.VERIFY_STATUS_OK, attempted_commands=attempted)
    return record(
        status=terminal.status,
        attempted_commands=attempted,
        command=terminal.command,
        exit_code=terminal.exit_code,
        output=terminal.output,
        dirty_files=terminal.dirty_files,
        head_before=terminal.head_before,
        head_after=terminal.head_after,
        tree_before=terminal.tree_before,
        tree_after=terminal.tree_after,
    )
