# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How many lines a candidate adds over its base, counted across every path.

The count is the prospective pull request's own diff -- the frozen base
against the exact candidate commit, three-dot, so a base that moved on since
the branch forked is not read as work this branch did. Every path counts, a
moved file by its edit, as `docs/configuration.md#cadence-and-budgets` says at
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
from orchestrator.git.measurement import commits, diff_report, moves
from orchestrator.git.measurement.models import (
    AdditionMeasurement,
    MeasurementFailure,
)

log = logging.getLogger("orchestrator.git_plumbing")

# `--numstat` is the only form that reports per-path counts machine-readably AND
# says outright that a path was binary; the raw records beside it say what
# became of each path, and whether a pair is one blob. `--no-renames` leaves
# every path on its own, and clears a `diff.renames` that would widen a search
# for copies asked for after it to every unchanged file.
_REPORT = ("--raw", "--numstat", "--no-abbrev", "--no-renames", "-z")

# What is asked about the one range: every path on its own, and each new path
# beside the changed or deleted file it resembles. Copies are looked for because
# they show every destination that resembles one source, where rename detection
# hands the source to one of them and says nothing about the rest. The limit
# bounds at its square the sources times the destinations that are still
# unpaired once identical files are: an edited move of three thousand files, a
# little over half of that, took six seconds to compare. Past it git pairs
# identical files alone.
_LISTINGS = ((), ("--find-copies=50%", "-l4000"))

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

# Decides whether an attribute written for `A.PY` applies to `a.py`, and with it
# which of two paths is binary. Git's default, which a clone made on a
# case-insensitive file system does not carry.
_CASE_SENSITIVE_PATHS = ("-c", "core.ignoreCase=false")

_ATTRIBUTE_SOURCE = "GIT_ATTR_SOURCE"

_NO_SYSTEM_ATTRIBUTES = MappingProxyType({"GIT_ATTR_NOSYSTEM": "1"})

# A shallow boundary cuts a commit from its parents, and with that decides the
# merge base a three-dot range starts from. Both the one the environment names
# and the one in the shared repository can be written beside the work.
_SHALLOW_FILE = "GIT_SHALLOW_FILE"
_WHOLE_HISTORY = MappingProxyType({_SHALLOW_FILE: os.devnull})

_INFO_ATTRIBUTES = "info/attributes"

# The keys of a diff driver an attribute can assign to a path: `binary` is what
# declares the path binary, and the other two are refused beside it. Global and
# system config are detached by the hardened envelope, so a match is the
# repository's own.
_BINARY_DRIVER_CONFIG = r"^diff\..*\.(binary|textconv|command)$"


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

    Every failure carries both commits and is logged, and either of the two
    diffs failing is one: a count that could not ask which files moved is not a
    count. An input `_unpinnable_diff_inputs` finds refuses the reading as
    `DIFF_UNPINNABLE` before a diff is taken.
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
    reports = _take_diffs(worktree, base_sha, candidate_sha)
    if reports is None:
        return AdditionMeasurement(
            base_sha=base_sha,
            candidate_sha=candidate_sha,
            failure=MeasurementFailure.DIFF_FAILED,
        )
    try:
        additions = moves._added_lines(worktree, candidate_sha, *reports)
    except (diff_report.UnreadableReport, OSError, MemoryError) as unreadable:
        log.warning(
            "the diff %s...%s in %s cannot be counted, so the candidate has no "
            "measured size: %r",
            base_sha, candidate_sha, worktree, unreadable,
        )
        return AdditionMeasurement(
            base_sha=base_sha,
            candidate_sha=candidate_sha,
            failure=MeasurementFailure.DIFF_UNREADABLE,
        )
    return AdditionMeasurement(
        base_sha=base_sha, candidate_sha=candidate_sha, additions=additions,
    )


def _take_diffs(
    worktree: Path, base_sha: str, candidate_sha: str,
) -> list[bytes] | None:
    """What git reports for each of `_LISTINGS`, or None, logged, where one fails."""
    pinned = _pinned_environment(worktree, base_sha, candidate_sha)
    reports = []
    for listing in _LISTINGS:
        diff_result = commands._git_hardened_bytes(
            *_NO_ATTRIBUTES_FILE,
            *_DEFAULT_BIG_FILE_THRESHOLD,
            *_CASE_SENSITIVE_PATHS,
            "diff", *_REPORT, *listing,
            _IGNORE_SUBMODULES_NONE, _DIFF_ALGORITHM, _NO_RELATIVE,
            f"{base_sha}...{candidate_sha}",
            cwd=worktree,
            env_extra=pinned,
        )
        if diff_result.returncode != 0:
            log.warning(
                "the diff %s...%s could not be taken in %s: %s",
                base_sha, candidate_sha, worktree,
                (diff_result.stderr or b"").decode(
                    "utf-8", commands._UNDECODABLE_BYTES,
                ).strip(),
            )
            return None
        reports.append(diff_result.stdout or b"")
    return reports


def _pinned_environment(
    worktree: Path, base_sha: str, candidate_sha: str,
) -> Mapping[str, str]:
    """The environment both diffs read their attributes and their history under.

    The system attributes are turned off here because no `-c` answers for them.
    The history is the whole one wherever this store holds as much of it as the
    merge base takes. A clone that is shallow in fact does not, and a diff told
    to read past its boundary would fail, so that one is read to the boundary
    the clone itself records, whichever the environment names.
    """
    pinned = {_ATTRIBUTE_SOURCE: candidate_sha, **_NO_SYSTEM_ATTRIBUTES}
    whole = commands._git_hardened(
        "merge-base", base_sha, candidate_sha, cwd=worktree, env_extra=_WHOLE_HISTORY,
    )
    if whole.returncode == 0:
        return {**pinned, **_WHOLE_HISTORY}
    recorded = commands._git_hardened(
        "rev-parse", "--path-format=absolute", "--git-path", "shallow", cwd=worktree,
    )
    return {**pinned, _SHALLOW_FILE: recorded.stdout.strip()}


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
