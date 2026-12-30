# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Hardened reads of loose, ignored, and suppressed worktree paths.

An index entry hidden by skip-worktree or assume-unchanged makes the reading
unproven; ignored paths are a separate, bounded teardown gate. Why a status
names its tree, keeps NUL framing, covers submodules, and takes no optional
lock, and why the index bits are read beside it, is in
`docs/architecture.md#hardened-local-git-gitcommands_git_hardened`.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import islice
from pathlib import Path

from orchestrator.git import commands as _commands
from orchestrator.git.verification import probes as _probes

# What a read has to say for itself, because the config a checkout reads is
# agent-writable and answers otherwise: `status.showUntrackedFiles=no` hides
# untracked paths from a status that asks for defaults.
_UNTRACKED_ALL = "--untracked-files=all"

# What has `status` report the paths its ignore rules hide, how each of those
# is spelled in the report, and the untracked mode they are asked for beside.
#
# The mode is stated for two reasons at once. `status.showUntrackedFiles=no`
# in the repository the checkouts share stops the untracked walk, and this
# half of the report is what that walk turned up and then classified -- so
# asked for defaults it comes back empty over any number of hidden files. And
# `all` is what expands an ignored DIRECTORY into every file beneath it, so a
# tree carrying a dependency root would answer with a hundred thousand paths
# where `normal` answers with the root.
_IGNORED_ENTRIES = "--ignored"

_IGNORED_STATUS = "!! "

_UNTRACKED_NORMAL = "--untracked-files=normal"

# How many hidden paths are carried back: what is past a handful is weight in a
# log line rather than information, however the collapse above went.
_IGNORED_LIMIT = 10

# What keeps a `git status` READ from writing the index back.
_NO_OPTIONAL_LOCKS = "--no-optional-locks"

# What porcelain's two status columns say when an entry came from somewhere
# else. Under `-z` the path it came FROM is its own record, following the one
# naming where it is now -- so a reader that did not expect the pair would take
# a bare path for a status line and cut three bytes off the front of it.
_RENAMED_STATUS = frozenset(("R", "C"))

# What `git ls-files -v` tags an index entry with when git has been told to
# stop comparing it against the working tree: `S` for skip-worktree, and a
# LOWERCASE tag of any letter for assume-unchanged.
_SKIP_WORKTREE_TAG = "S"


@dataclass(frozen=True)
class _WorktreeStatus:
    """What `git status` said about a worktree, or that it could not say.

    `readable` is False when the reading cannot vouch for the tree, and it is a
    separate field rather than an empty path list because the two mean
    opposite things to a caller that must not push over unproven state. A
    command that failed names no paths; an index entry git was told to stop
    comparing withholds `readable` and is named in `paths` too.
    """

    readable: bool
    paths: tuple[str, ...] = ()

    @property
    def is_clean(self) -> bool:
        """Whether git answered for the tree and named nothing modified or untracked in it."""
        return self.readable and not self.paths


def _worktree_status(worktree: Path) -> _WorktreeStatus:
    """Read the worktree's modified and untracked paths, failure included.

    Detaching the global and system config also drops a `core.excludesFile` set
    there from the untracked filter. A `.gitignore`, the clone's `info/exclude`,
    and its own `core.excludesFile` still apply, the last falling back to the
    user's default `git/ignore` only where the clone sets none, and what one hides
    is `_ignored_paths`'s to report.

    Index entries git was told to stop comparing are read separately, and
    answered as `_WorktreeStatus` says.
    """
    status_result = _commands._git_hardened(
        _commands._work_tree_arg(worktree),
        _NO_OPTIONAL_LOCKS,
        "status", "--porcelain", _probes._NUL_DELIMITED,
        _UNTRACKED_ALL, _probes._IGNORE_SUBMODULES_NONE,
        cwd=worktree,
    )
    if status_result.returncode != 0:
        return _WorktreeStatus(readable=False)
    suppressed = _suppressed_index_paths(worktree)
    if suppressed is None:
        return _WorktreeStatus(readable=False)
    reported = _reported_paths(status_result.stdout or "")
    if suppressed:
        return _WorktreeStatus(
            readable=False,
            paths=tuple(dict.fromkeys(reported + list(suppressed))),
        )
    return _WorktreeStatus(readable=True, paths=tuple(reported))


def _ignored_paths(worktree: Path) -> tuple[str, ...] | None:
    """What this tree carries that its own ignore rules hide, or None.

    Bounded and collapsed rather than exhaustive: a whole directory the rules
    cover comes back as the directory, and no more than a handful of entries
    come back at all.

    The one thing `_worktree_status` cannot report, and it is left out of that
    answer rather than folded into it because the two are spent differently: a
    caller deciding whether to publish is right to pass over ignored output,
    and a caller deciding whether to DELETE a tree is not. An unforced removal
    does not refuse over it (`worktrees.reclaim._remove_recognized_worktree`), so
    this is the read that stands between a reclamation and somebody's `.env`.

    `None` is the read that established nothing, which is not the empty answer
    of a tree git listed no hidden path in.
    """
    listed = _commands._git_hardened(
        _commands._work_tree_arg(worktree),
        _NO_OPTIONAL_LOCKS,
        "status", "--porcelain", _probes._NUL_DELIMITED,
        _IGNORED_ENTRIES, _UNTRACKED_NORMAL, _probes._IGNORE_SUBMODULES_NONE,
        cwd=worktree,
    )
    if listed.returncode != 0:
        return None
    return tuple(islice(
        (
            record[len(_IGNORED_STATUS):]
            for record in (listed.stdout or "").split(_probes._NUL_SEPARATOR)
            if record.startswith(_IGNORED_STATUS)
        ),
        _IGNORED_LIMIT,
    ))


def _reported_paths(status_stdout: str) -> list[str]:
    """Every path a NUL-delimited porcelain-v1 report names, in its own order.

    Both halves of a rename are reported, since a caller permitting exactly one
    path is entitled to know that a file left another one behind.
    """
    paths: list[str] = []
    renamed_from = False
    for record in status_stdout.split(_probes._NUL_SEPARATOR):
        if renamed_from:
            renamed_from = False
            paths.append(record)
        elif len(record) > 3 and record[2] == " ":
            renamed_from = bool(_RENAMED_STATUS & set(record[:2]))
            paths.append(record[3:])
    return [path for path in paths if path]


def _suppressed_index_paths(worktree: Path) -> tuple[str, ...] | None:
    """Index entries git has been told not to compare, or None if unreadable.

    The paths are named so a refusal can quote them: what an operator has to
    clear is a bit on a specific entry.
    """
    listed = _commands._git_hardened(
        _commands._work_tree_arg(worktree),
        "ls-files", "-v", _probes._NUL_DELIMITED, "--full-name",
        cwd=worktree,
    )
    if listed.returncode != 0:
        return None
    # `-v -z` writes one `<tag> <path>` record per entry, NUL-terminated and with
    # the path unquoted -- so the first space is the separator whatever the path
    # itself contains.
    suppressed = []
    for record in (listed.stdout or "").split(_probes._NUL_SEPARATOR):
        tag, _, path = record.partition(" ")
        if len(tag) == 1 and path and (
            tag == _SKIP_WORKTREE_TAG or tag.islower()
        ):
            suppressed.append(path)
    return tuple(suppressed)


def _worktree_dirty_files(worktree: Path) -> list[str]:
    """Paths git considers modified or untracked in the worktree.

    A failed read answers with no paths, even where `git status` named some and the
    index read behind it failed, while an index entry git
    was told to stop comparing is named. So no path named proves nothing: whether
    the tree is clean is
    `_WorktreeStatus.is_clean`'s to answer.
    """
    return list(_worktree_status(worktree).paths)
