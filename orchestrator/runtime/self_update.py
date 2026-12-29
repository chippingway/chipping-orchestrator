# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Git probes for detecting self-modifying upstream merges.

Which checkouts they run in, whose base branch they probe, and which merges end
the run are in `docs/architecture.md#process-model` ("Self-restart guard").
"""
from __future__ import annotations

import subprocess

from orchestrator import config
from orchestrator.service import paths as _service_paths

_RUNTIME_SOURCE_PREFIX = "orchestrator/"


def git(*args: str) -> subprocess.CompletedProcess:
    """Run a captured git command against the orchestrator checkout."""
    return subprocess.run(
        ["git", *args],
        cwd=str(config.REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )


def own_head_sha() -> str | None:
    """Return the orchestrator source checkout's HEAD when resolvable.

    Outside a source checkout no HEAD is asked for, so an enclosing
    repository's never stands in, and the ``None`` returned there keeps the
    loop from probing for a merge at all.
    """
    if not _service_paths.is_source_checkout(config.REPO_ROOT):
        return None
    head_revision = git("rev-parse", "HEAD")
    return (
        head_revision.stdout.strip()
        if head_revision.returncode == 0
        else None
    )


def self_modifying_merge_happened(start_sha: str) -> bool:
    """Detect a forward upstream move that touched runtime source files."""
    git("fetch", "--quiet", "origin", config.ORCHESTRATOR_BASE_BRANCH)
    current_sha = git(
        "rev-parse",
        f"origin/{config.ORCHESTRATOR_BASE_BRANCH}",
    ).stdout.strip()
    if not current_sha or current_sha == start_sha:
        return False
    if git(
        "merge-base",
        "--is-ancestor",
        start_sha,
        current_sha,
    ).returncode != 0:
        return False
    changed_paths = git(
        "diff",
        "--name-only",
        start_sha,
        current_sha,
    ).stdout
    return any(
        changed_path.startswith(_RUNTIME_SOURCE_PREFIX)
        for changed_path in changed_paths.splitlines()
    )
