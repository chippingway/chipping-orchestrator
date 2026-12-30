# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Squash planning: the preconditions gathered before the branch rewrite.

Every probe here runs before this squash rewrites anything, so a caller stopped
by `_SquashPreparationError` has nothing to undo. The plan also pins
`original_head`, so the rewrite never has to re-read a HEAD its own reset has
already moved. Which branches are owed a rewrite, and under which subject, is
in `docs/configuration.md#cadence-and-budgets` (`SQUASH_ON_APPROVAL`,
`PR_REF_IN_SUBJECT`).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git import commands
from orchestrator.git.publication import pr_references, titles
from orchestrator.git.verification import probes as verification_probes, status as _worktree_status


class _SquashPreparationError(RuntimeError):
    """A probe failed before this squash rewrote anything."""


@dataclass(frozen=True)
class _SquashPlan:
    """Inputs that remain stable across the destructive squash rewrite.

    `count` is how many commits are on the branch over its base. `subjects` may
    be fewer, since a commit with an empty message contributes none.
    """

    base_sha: str
    original_head: str
    subjects: tuple[str, ...] = ()
    message: str = ""
    count: int = 0

    @property
    def rewrites(self) -> bool:
        """Whether this plan has a rewrite for the branch at all.

        Read off the message, so no plan can claim a rewrite it has no message
        to commit.
        """
        return bool(self.message)


def _squash_base_sha(spec: _config_models.RepoSpec, worktree: Path) -> str:
    """Return the topic branch merge base or raise a preparation error."""
    base_ref = f"{spec.remote_name}/{spec.base_branch}"
    merge_base_result = commands._git(
        "merge-base", base_ref, "HEAD", cwd=worktree,
    )
    if merge_base_result.returncode != 0:
        detail = (merge_base_result.stderr or "").strip()
        raise _SquashPreparationError(f"merge-base failed: {detail}")
    base_sha = (merge_base_result.stdout or "").strip()
    if not base_sha:
        raise _SquashPreparationError("merge-base returned empty")
    return base_sha


def _squash_subjects(worktree: Path, base_sha: str) -> tuple[str, ...]:
    """Return ordered topic-commit subjects or raise on an unreadable log."""
    log_result = commands._git(
        "log", "--reverse", "--pretty=%s", f"{base_sha}..HEAD",
        cwd=worktree,
    )
    if log_result.returncode != 0:
        detail = (log_result.stderr or "").strip()
        raise _SquashPreparationError(f"git log failed: {detail}")
    return tuple(
        output_line
        for output_line in (log_result.stdout or "").splitlines()
        if output_line.strip()
    )


def _squash_commit_count(worktree: Path, base_sha: str) -> int:
    """Return how many commits the branch carries over its base.

    A walk that did not happen, or one whose output is not a number, raises
    rather than defaulting: reading it as zero would report a branch full of
    approved work as having nothing to squash.
    """
    counted = commands._git_hardened(
        "rev-list", "--count", f"{base_sha}..HEAD", cwd=worktree,
    )
    if counted.returncode != 0:
        detail = (counted.stderr or "").strip()
        raise _SquashPreparationError(f"rev-list failed: {detail}")
    try:
        return int((counted.stdout or "").strip())
    except ValueError:
        raise _SquashPreparationError(
            "rev-list did not report a commit count",
        ) from None


def _squash_message(
    spec: _config_models.RepoSpec,
    worktree: Path,
    issue: Issue,
    planned: _SquashPlan,
    pr_number: int | None,
) -> str:
    """The subject-only message `planned`'s rewrite commits, or "" for none.

    No message is owed over no commits at all, nor over a single commit whose
    subject the shared normalization would hand back as written.

    The subject is the branch's first where that carries a reusable prefix, and
    otherwise the one `titles` selects. None as `pr_number` commits it exactly
    as it was picked, and leaves a single commit alone.
    """
    if not planned.count:
        return ""
    first_subject = planned.subjects[0] if planned.subjects else ""
    if planned.count == 1 and not pr_references._subject_owes_the_reference(
        first_subject, pr_number, issue.number,
    ):
        return ""
    if titles._is_prefixed_subject(first_subject):
        subject = first_subject
    else:
        fallback_prefix = titles._infer_subject_prefix(spec, worktree, issue)
        subject = titles._pr_title_from_commit_or_issue(
            issue, first_subject, fallback_prefix,
        )
    if pr_number is not None:
        subject = pr_references._subject_with_pr_reference(
            subject, pr_number, issue.number,
        )
    return f"{subject}\n"


def _prepare_squash(
    spec: _config_models.RepoSpec,
    worktree: Path,
    issue: Issue,
    pr_number: int | None,
) -> _SquashPlan:
    """Collect every precondition before the branch rewrite begins.

    An unreadable merge base, HEAD, count, or log, and a worktree
    `_worktree_dirty_files` names any path in, each raise
    `_SquashPreparationError`. A None `pr_number` adds no reference to the
    message.
    """
    base_sha = _squash_base_sha(spec, worktree)
    original_head = verification_probes._head_sha(worktree)
    if not original_head:
        raise _SquashPreparationError("could not read original HEAD")
    if _worktree_status._worktree_dirty_files(worktree):
        raise _SquashPreparationError("worktree has uncommitted changes")
    planned = _SquashPlan(
        base_sha,
        original_head,
        count=_squash_commit_count(worktree, base_sha),
        subjects=_squash_subjects(worktree, base_sha),
    )
    return replace(
        planned,
        message=_squash_message(spec, worktree, issue, planned, pr_number),
    )
