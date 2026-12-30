# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How many lines a candidate adds over its base, counted across every path.

The count is the prospective pull request's own diff -- the frozen base
against the exact candidate commit, three-dot, so a base that moved on since
the branch forked is not read as work this branch did. Every path counts, for
the reasons `docs/configuration.md#cadence-and-budgets` gives at
`MAX_ADDED_LINES`. Which inputs the reading is pinned against, and which two it
refuses because no pin reaches them, is in
`docs/architecture.md#hardened-local-git-gitcommands_git_hardened`.

A diff that failed and a record this build cannot account for are both typed
failures with no number beside them, for the reason `measurement.models` gives.
"""
from __future__ import annotations

import logging
import os
import stat
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

from orchestrator.config import models as _config_models
from orchestrator.git import commands
from orchestrator.git.measurement import commits
from orchestrator.git.measurement.models import (
    AdditionMeasurement,
    MeasurementFailure,
)

log = logging.getLogger("orchestrator.git_plumbing")

# What the diff is asked for and how it comes back. `--numstat` is the only
# form that reports per-path counts machine-readably AND says outright that a
# path was binary.
_NUMSTAT = "--numstat"

_NO_RENAMES = "--no-renames"

_NUL_DELIMITED = "-z"

_IGNORE_SUBMODULES_NONE = "--ignore-submodules=none"

# Named because the same two commits can count 4 additions per path under
# `myers` and 7 under `histogram`.
_DIFF_ALGORITHM = "--diff-algorithm=myers"

# `diff.relative` restricts a diff to the directory it is run from and reports
# what survives under relative names. Every call here runs at the root of the
# worktree, so it changes nothing today -- and it is stated anyway, because
# "across every path" is the whole of what this count claims and no config in
# the checkout may narrow it.
_NO_RELATIVE = "--no-relative"

# The user-level attributes file, which lives at its own default path
# (`~/.config/git/attributes`) and is therefore still consulted with global and
# system CONFIG detached. A `* -diff` line planted there by anything running as
# this user would have every path report as binary. Pointed at nothing here.
_NO_ATTRIBUTES_FILE = ("-c", f"core.attributesFile={os.devnull}")

# Git's own default for the size at which it stops looking for lines and calls
# a blob binary, restated so the value cannot come from the shared
# repository's config -- which the agent's worktree can write, and where a
# threshold of `1` makes every file in the candidate binary.
_DEFAULT_BIG_FILE_THRESHOLD = ("-c", "core.bigFileThreshold=512m")

_ATTRIBUTE_SOURCE = "GIT_ATTR_SOURCE"

_NO_SYSTEM_ATTRIBUTES = MappingProxyType({"GIT_ATTR_NOSYSTEM": "1"})

_INFO_ATTRIBUTES = "info/attributes"

# The keys of a diff driver an attribute can assign to a path: `binary` is what
# declares the path binary, and the other two are refused beside it. Global and
# system config are detached by the hardened envelope, so a match is the
# repository's own.
_BINARY_DRIVER_CONFIG = r"^diff\..*\.(binary|textconv|command)$"

# The field layout of one `--numstat -z` record: added, deleted, and the path,
# tab-separated, with `-` in both count fields when git has nothing textual to
# report for it.
_NUMSTAT_FIELDS = 3

_COUNT_FIELDS = 2

_FIELD_SEPARATOR = "\t"

_BINARY_COUNT = "-"

_NUL_SEPARATOR = "\0"


def _measure_candidate(
    spec: _config_models.RepoSpec, worktree: Path, revision: str,
) -> AdditionMeasurement:
    """Measure what `revision` adds over the frozen remote base, or say why not.

    The whole measurement in the order its steps have to be taken: freeze the
    base the remote names, prove the candidate is a commit this host can read,
    then count between the two ids that survived. Each step is asked only once
    the one before it succeeded, so a failure names the first thing that was
    missing rather than a diff error standing in for a missing token.

    What was established before the stop is carried on the result. A candidate
    that could not be proved still reports the base that was frozen for it.
    """
    base = commits._freeze_base_commit(spec, worktree)
    if not base.is_frozen:
        return AdditionMeasurement(
            failure=base.failure, detail=base.detail,
        )
    candidate = commits._prove_candidate_commit(worktree, revision)
    if not candidate.is_frozen:
        return AdditionMeasurement(
            base_sha=base.sha,
            failure=candidate.failure,
            detail=candidate.detail,
        )
    return _count_added_lines(worktree, base.sha, candidate.sha)


def _count_added_lines(
    worktree: Path, base_sha: str, candidate_sha: str,
) -> AdditionMeasurement:
    """Count the lines `candidate_sha` adds against `base_sha`.

    Nothing here consults a ref, so neither the branch moving nor the base
    advancing changes what a frozen pair says.

    Every failure carries both commits and is logged. An input
    `_unpinnable_diff_inputs` finds refuses the reading as `DIFF_UNPINNABLE`
    before the diff is taken.
    """
    unpinnable = _unpinnable_diff_inputs(worktree)
    if unpinnable:
        log.error(
            "refusing to measure %s...%s in %s: the diff would be decided by "
            "%s, which no override here reaches",
            base_sha, candidate_sha, worktree, unpinnable,
        )
        return AdditionMeasurement(
            base_sha=base_sha,
            candidate_sha=candidate_sha,
            failure=MeasurementFailure.DIFF_UNPINNABLE,
        )
    diff_result = commands._git_hardened(
        *_NO_ATTRIBUTES_FILE,
        *_DEFAULT_BIG_FILE_THRESHOLD,
        "diff", _NUMSTAT, _NO_RENAMES, _NUL_DELIMITED,
        _IGNORE_SUBMODULES_NONE, _DIFF_ALGORITHM, _NO_RELATIVE,
        f"{base_sha}...{candidate_sha}",
        cwd=worktree,
        env_extra=_pinned_attributes(candidate_sha),
    )
    if diff_result.returncode != 0:
        log.warning(
            "the diff %s...%s could not be taken in %s: %s",
            base_sha, candidate_sha, worktree,
            (diff_result.stderr or "").strip(),
        )
        return AdditionMeasurement(
            base_sha=base_sha,
            candidate_sha=candidate_sha,
            failure=MeasurementFailure.DIFF_FAILED,
        )
    additions = _added_lines(diff_result.stdout or "")
    if additions is None:
        log.warning(
            "the diff %s...%s in %s reported a record this build cannot "
            "count, so the candidate has no measured size",
            base_sha, candidate_sha, worktree,
        )
        return AdditionMeasurement(
            base_sha=base_sha,
            candidate_sha=candidate_sha,
            failure=MeasurementFailure.DIFF_UNREADABLE,
        )
    return AdditionMeasurement(
        base_sha=base_sha, candidate_sha=candidate_sha, additions=additions,
    )


def _pinned_attributes(candidate_sha: str) -> Mapping[str, str]:
    """The environment one diff reads its attributes under.

    The system attributes are turned off here because no `-c` answers for them.
    """
    return {_ATTRIBUTE_SOURCE: candidate_sha, **_NO_SYSTEM_ATTRIBUTES}


def _unpinnable_diff_inputs(worktree: Path) -> str:
    """The diff-driver config and attributes file this reading is refused over, or "" for neither.

    The two findings are joined rather than one shadowing the other, since an
    operator clearing one has to clear both.
    """
    found = []
    drivers = commands._git_hardened(
        "config", "--get-regexp", _BINARY_DRIVER_CONFIG, cwd=worktree,
    )
    driver_config = (drivers.stdout or "").strip()
    if drivers.returncode == 0 and driver_config:
        found.append(f"repository diff-driver config ({driver_config})")
    planted = _planted_attributes(worktree)
    if planted:
        found.append(planted)
    return "; ".join(found)


def _planted_attributes(worktree: Path) -> str:
    """What refuses this reading over the repository-local attributes file, or "" for nothing.

    Located through git rather than assembled from the worktree path, because
    a linked worktree keeps its own git directory while `info/` stays in the
    shared one -- so the file an agent plants from the issue's checkout is the
    file every other checkout of that clone is measured under.

    Fail-closed at every step: a git directory that cannot be located, an entry
    that is not a regular file, a link included, and one that cannot be stat-ed
    are all named as blocking. "" is an empty regular file at that path, or
    nothing at all.
    """
    located = commands._git_hardened(
        "rev-parse", "--git-path", _INFO_ATTRIBUTES, cwd=worktree,
    )
    answered = (located.stdout or "").strip()
    if located.returncode != 0 or not answered:
        return f"an unlocatable {_INFO_ATTRIBUTES}"
    attributes_path = Path(answered)
    if not attributes_path.is_absolute():
        attributes_path = worktree / attributes_path
    try:
        planted = attributes_path.lstat()
    except FileNotFoundError:
        return ""
    except OSError as error:
        return f"an unreadable {attributes_path} ({error})"
    if not stat.S_ISREG(planted.st_mode):
        return f"a {attributes_path} that is not a regular file"
    return f"the attributes in {attributes_path}" if planted.st_size else ""


def _added_lines(numstat_stdout: str) -> int | None:
    """Total the added lines a numstat report names, or None if one is unread.

    None on the first record that cannot be accounted for, rather than a total
    over the rest of them: a partial count is a number that looks exactly like
    a whole one.
    """
    total = 0
    for record in numstat_stdout.split(_NUL_SEPARATOR):
        if not record:
            continue
        added = _record_additions(record)
        if added is None:
            return None
        total += added
    return total


def _record_additions(record: str) -> int | None:
    """The lines one numstat record adds, 0 for binary, None if unreadable.

    Unreadable is a record short of a field, an added count that is not a whole
    number, a negative one included, or a record naming no path at all.

    Only the two counts are split off the front. A path is bytes, and a tab is
    one of the bytes it may contain -- under `-z` it arrives unquoted, so a
    record split on every tab would report four fields for a perfectly legal
    filename.
    """
    fields = record.split(_FIELD_SEPARATOR, _COUNT_FIELDS)
    if len(fields) != _NUMSTAT_FIELDS or not fields[-1]:
        return None
    if fields[0] == _BINARY_COUNT:
        return 0
    if not fields[0].isascii() or not fields[0].isdigit():
        return None
    return int(fields[0])
