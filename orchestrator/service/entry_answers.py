# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The ``REPOS`` entry a setup command's answers make, each validator's refusal naming its option.

Each field's check, and what is read off the clone where no answer gives it,
are in `docs/configuration.md#setup-checks-and-clone-defaults`.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from orchestrator.service.clone_defaults import clone_entry
from orchestrator.service.repos_entry import (
    RepositoryEntry,
    validate_parallel_limit,
    validate_remote,
    writable_field,
)
from orchestrator.service.validation import (
    FieldError,
    validate_branch,
    validate_clone,
    validate_repository,
)


def checked[Valid](
    option: str,
    validator: Callable[..., Valid],
    answer: str | None,
    *context: str,
) -> Valid | None:
    """What ``validator`` makes of ``answer``, a refusal naming ``option``.

    An answer not given stays ``None``, for the caller to default.
    """
    if answer is None:
        return None
    try:
        return validator(answer, *context)
    except FieldError as refused:
        raise FieldError(f"{option}: {refused}") from refused


def answered_entry(
    clone: str,
    repo: str | None = None,
    base_branch: str | None = None,
    *,
    remote: str | None = None,
    parallel: str | None = None,
) -> RepositoryEntry:
    """The entry ``clone`` makes with the answers given, every other field but the parallel limit read off it.

    The names are the options the answers were given as. Every answer given
    passes its field's validator before the clone is read for the rest. Whether
    the entry can carry the clone's path and the base branch is checked only
    after that read, so a clone that does not give the rest is refused first.
    """
    chosen_clone = checked("--clone", validate_clone, clone)
    chosen = {
        "repository": checked("--repo", validate_repository, repo),
        "base_branch": checked("--base-branch", validate_branch, base_branch),
        "remote": checked("--remote", validate_remote, remote),
    }
    parallel_limit = checked("--parallel", validate_parallel_limit, parallel)
    entry = clone_entry(chosen_clone, **chosen)
    checked("--clone", writable_field, str(entry.clone))
    checked("--base-branch", writable_field, entry.base_branch)
    return replace(entry, parallel_limit=parallel_limit)
