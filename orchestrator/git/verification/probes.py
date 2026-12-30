# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""HEAD, tree identity, committed-object, and committed-path probes.

Reads use the git command owner's hardened, non-interactive envelope. Commit
comparisons take established object IDs from the caller so they describe one
candidate even if a branch moves between reads. A read git refuses answers no,
"", or no paths; for an object's presence and for ancestry, `objects` tells that
from git's own no. Why publishing a plan asks what it does of a commit is in
`docs/state-machine.md#_handle_discussion-label-discussion`.
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from orchestrator.git import commands as _commands

# Why a read of paths spells these out is in
# `docs/architecture.md#hardened-local-git-gitcommands_git_hardened`.
_IGNORE_SUBMODULES_NONE = "--ignore-submodules=none"

_NUL_DELIMITED = "-z"

# What `-z` separates records with, spelled once: a typo would read a whole
# report as one record.
_NUL_SEPARATOR = "\0"

# What a tree entry has to be for a caller asking whether a document is at a
# path: the two modes git gives a regular file, and the object type that goes
# with them. A symlink (`120000`) and a gitlink (`160000`) are entries at the
# same path that are not the file anybody would read there.
_BLOB_TYPE = "blob"

_COMMIT_TYPE = "commit"

_REGULAR_FILE_MODES = frozenset(("100644", "100755"))


def _head_sha(worktree: Path) -> str:
    """HEAD commit SHA of the worktree, or '' if it cannot be read."""
    head_result = _commands._git_hardened("rev-parse", "--verify", "HEAD", cwd=worktree)
    if head_result.returncode != 0:
        return ""
    return (head_result.stdout or "").strip()


def _tree_sha(worktree: Path, revision: str) -> str:
    """Tree SHA of the commit `revision` names in `worktree`, or '' if unreadable.

    The revision is the object id the caller already read rather than `HEAD`: a
    tree read from that moving name a moment later may be another commit's.
    An empty revision (a HEAD that could not be read) answers '' without
    asking git.
    """
    if not revision:
        return ""
    target = f"{revision}^{{tree}}"
    tree_result = _commands._git_hardened("rev-parse", "--verify", target, cwd=worktree)
    if tree_result.returncode != 0:
        return ""
    return (tree_result.stdout or "").strip()


def _head_on_branch(worktree: Path, branch: str) -> bool:
    """True when this checkout's HEAD IS `branch` rather than a bare commit.

    Answered from `symbolic-ref` rather than by comparing SHAs, because the two
    are different facts: a branch that happens to point at the same commit is
    not a HEAD that will move with it.
    """
    ref_result = _commands._git_hardened(
        "symbolic-ref", "--quiet", "HEAD", cwd=worktree,
    )
    if ref_result.returncode != 0:
        return False
    return (ref_result.stdout or "").strip() == f"refs/heads/{branch}"


def _revision_contains_path(
    worktree: Path, revision: str, path: str,
) -> bool:
    """True when `revision`'s tree carries `path` as a regular file.

    A symlink, a gitlink, and a directory at that path each answer no. Both
    regular modes are accepted, since an executable bit on a Markdown file is
    odd rather than a different kind of artifact.
    """
    entry_result = _commands._git_hardened(
        "ls-tree", _NUL_DELIMITED, "--full-tree", revision, "--", path,
        cwd=worktree,
    )
    if entry_result.returncode != 0:
        return False
    # Each record is `<mode> SP <type> SP <object> TAB <path>`, and one path was
    # asked about: anything but a single record answers about something else,
    # and no record at all is the path being absent.
    records = [
        record for record in (entry_result.stdout or "").split(_NUL_SEPARATOR) if record
    ]
    if len(records) != 1:
        return False
    fields = records[0].split("\t", 1)[0].split()
    if len(fields) < 2:
        return False
    return fields[1] == _BLOB_TYPE and fields[0] in _REGULAR_FILE_MODES


def _commit_present(
    worktree: Path,
    revision: str,
    env_extra: Mapping[str, str] | None = None,
    *,
    peeled: bool = True,
) -> bool:
    """True when `revision` names a commit this repository can actually read.

    By default an annotated tag answers for the commit it points at.
    `peeled` False asks the stricter question, for a caller that recorded an id
    AS a commit: whether the object the id names is a commit in its own right,
    since `^{tree}` would read the pointed-at commit's tree under a tag's id.

    A filtered clone answers for an id it is missing by fetching it, so a
    caller that has to say whether this store already held the object turns
    that off through `env_extra`.
    """
    if not peeled:
        typed = _commands._git_hardened(
            "cat-file", "-t", revision, cwd=worktree, env_extra=env_extra,
        )
        return typed.returncode == 0 and (typed.stdout or "").strip() == _COMMIT_TYPE
    object_result = _commands._git_hardened(
        "cat-file", "-e", f"{revision}^{{commit}}",
        cwd=worktree,
        env_extra=env_extra,
    )
    return object_result.returncode == 0


def _commit_contains(worktree: Path, ancestor: str, revision: str) -> bool:
    """True when `revision`'s history contains `ancestor`.

    An ancestor this repository does not have answers False, like any other
    walk that established nothing.
    """
    ancestry_result = _commands._git_hardened(
        "merge-base", "--is-ancestor", ancestor, revision, cwd=worktree,
    )
    return ancestry_result.returncode == 0


def _committed_paths_since(
    worktree: Path, base_sha: str, revision: str,
) -> list[str]:
    """Paths `revision` changes against the commit `base_sha` names.

    Three-dot, for the reason `measurement.additions` gives. `--no-renames`,
    so a renamed file is reported by both its paths, the old and the new.

    A failed read answers "no paths", which is also what a commit that changes
    nothing answers.
    """
    diff_result = _commands._git_hardened(
        "diff", "--name-only", "--no-renames", _NUL_DELIMITED,
        _IGNORE_SUBMODULES_NONE,
        f"{base_sha}...{revision}",
        cwd=worktree,
    )
    if diff_result.returncode != 0:
        return []
    return [path for path in (diff_result.stdout or "").split(_NUL_SEPARATOR) if path]
