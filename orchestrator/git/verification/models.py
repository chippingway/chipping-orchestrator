# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Verification result models, transcript records, and the output budget.

What each refusing status parks an issue under, and why, is in
`docs/configuration.md#local-verification-gate` ("Failure modes").
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

_VERIFY_OUTPUT_BUDGET = 4096

# Folded into every context revision. A change to what a run executes under that
# leaves its configuration alone -- the child environment policy, the readings
# taken after each command -- has to bump it, so that evidence recorded under
# the earlier rules stops matching.
_CONTEXT_SCHEME = "verify-context-v1"

VERIFY_STATUS_OK = "ok"
VERIFY_STATUS_FAILED = "failed"
VERIFY_STATUS_TIMEOUT = "timeout"
VERIFY_STATUS_DIRTY = "dirty"
VERIFY_STATUS_HEAD_CHANGED = "head_changed"
VERIFY_STATUS_TREE_CHANGED = "tree_changed"
VERIFY_STATUS_NOT_RUN = "not_run"

VERIFY_STATUSES = (
    VERIFY_STATUS_OK,
    VERIFY_STATUS_FAILED,
    VERIFY_STATUS_TIMEOUT,
    VERIFY_STATUS_DIRTY,
    VERIFY_STATUS_HEAD_CHANGED,
    VERIFY_STATUS_TREE_CHANGED,
    VERIFY_STATUS_NOT_RUN,
)


def _context_revision(commands: tuple[str, ...], timeout: int) -> str:
    """Revision of the verification context `commands` and `timeout` define.

    Under one `_CONTEXT_SCHEME`, two runs share one when they share the
    configuration: the same commands, in the same order, under the same
    per-command timeout. Lowercase hex is a token the verification artifact
    header carries verbatim.
    """
    canonical = json.dumps(
        {"scheme": _CONTEXT_SCHEME, "commands": list(commands), "timeout": timeout},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


@dataclass(frozen=True)
class VerifyCommandOutcome:
    """What one attempted verify command did, read after it finished.

    `status` takes the `VerifyResult` values other than ``"not_run"``, and is
    ``"ok"`` only when the command exited 0 and every reading after it matched
    the baseline. `head_before` / `tree_before` are the commit and tree the run
    started on. `head_after` / `tree_after` are what was read once the command
    exited: ``""`` where it could not be read, the tree of an unreadable HEAD
    included, and None for a timed-out command, after which neither is read.
    `dirty_files` are the paths the status read named.
    """

    command: str
    status: str
    exit_code: int | None = None
    output: str = ""
    dirty_files: tuple[str, ...] = ()
    head_before: str | None = None
    head_after: str | None = None
    tree_before: str | None = None
    tree_after: str | None = None


@dataclass(frozen=True)
class VerifyResult:
    """Outcome and evidence transcript of running configured `VERIFY_COMMANDS`.

    `status` is one of:

    * ``"ok"``           -- every command exited 0 and left HEAD, its tree,
                            and a clean worktree exactly as the run found them.
    * ``"failed"``       -- a command exited non-zero, or the commit and tree
                            to verify could not be read, in which case no
                            command ran.
    * ``"timeout"``      -- a command hit the per-command wall-clock cap.
    * ``"dirty"``        -- the worktree could not be proven clean
                            (`status._WorktreeStatus.is_clean`), either
                            before the first command (then none ran) or after
                            a command that exited 0.
    * ``"head_changed"`` -- a command exited 0 over a clean worktree and `HEAD`
                            no longer reads as the tested commit: it moved
                            (`git commit`, `git reset`), or the read failed.
    * ``"tree_changed"`` -- HEAD still names the tested commit, but its tree
                            no longer reads as the one recorded before the
                            run. Refused like a moved HEAD, since evidence
                            has to describe one tree.
    * ``"not_run"``      -- the commands tuple was empty, so nothing ran and
                            nothing was read.

    `commit` and `tree_identity` are the commit this run verified and its full
    tree, both read before the first command. They are None when the run never
    had both: ``"not_run"``, or a ``"failed"`` run that could not read one.
    `configured_commands` is the exact ordered `VERIFY_COMMANDS` tuple, and
    `attempted_commands` holds one outcome per command that ran, in order: the
    commands after a refusal never run and have no outcome.
    `timeout` is the configured per-command cap in seconds, and
    `context_revision` is the `_context_revision` those commands and that
    timeout mint.

    The refusal fields (`command`, `exit_code`, `output`, `dirty_files`,
    `head_before` / `head_after`, `tree_before` / `tree_after`) restate what a
    caller switching on `status` reports: the refusing command's outcome, or,
    for a refusal before any command ran, the readings that refused it, with
    `command` None. An ``"ok"`` or ``"not_run"`` result leaves them empty.

    `output`, here and on every `VerifyCommandOutcome`, is already redacted
    (via `credentials.redact_secrets`) AND truncated to at most the last
    `_VERIFY_OUTPUT_BUDGET` UTF-8 bytes.
    """

    status: str
    commit: str | None = None
    tree_identity: str | None = None
    configured_commands: tuple[str, ...] = ()
    attempted_commands: tuple[VerifyCommandOutcome, ...] = ()
    timeout: int | None = None
    context_revision: str | None = None
    command: str | None = None
    exit_code: int | None = None
    output: str = ""
    dirty_files: tuple[str, ...] = ()
    head_before: str | None = None
    head_after: str | None = None
    tree_before: str | None = None
    tree_after: str | None = None

    @property
    def is_reusable(self) -> bool:
        """Whether this result is passing evidence another reader may rely on.

        Only an ``"ok"`` run qualifies, and only when the record proves it on
        its own: the tested commit and tree, a positive timeout, the context
        revision its commands and timeout mint, and a transcript naming exactly
        the configured commands in order, each of which passed on that same
        commit and tree. A record missing any of it is not evidence, whatever
        its status says.
        """
        if self.status != VERIFY_STATUS_OK or not (self.commit and self.tree_identity):
            return False
        if not self.configured_commands or self.timeout is None or self.timeout <= 0:
            return False
        if self.context_revision != _context_revision(self.configured_commands, self.timeout):
            return False
        ran = tuple(outcome.command for outcome in self.attempted_commands)
        return ran == self.configured_commands and all(
            _passed_on(outcome, self.commit, self.tree_identity)
            for outcome in self.attempted_commands
        )


def _passed_on(outcome: VerifyCommandOutcome, commit: str, tree: str) -> bool:
    """Whether `outcome` exited 0 clean and read `commit` and `tree` on both sides."""
    if outcome.status != VERIFY_STATUS_OK or outcome.exit_code != 0 or outcome.dirty_files:
        return False
    readings = (outcome.head_before, outcome.head_after, outcome.tree_before, outcome.tree_after)
    return readings == (commit, commit, tree, tree)
