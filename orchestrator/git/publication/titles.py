# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a published subject line may say, and which one gets written.

The tracked issue's trailing reference is taken off every line the title
selection reuses, and no reference is appended: a title is picked before the
request has a number. Which lines carry such a reference, and why it goes, is in
`docs/workflow.md#commit-subject-contract-in-commit-producing-prompts` ("The
commit-subject contract in commit-producing prompts").
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git import commands
from orchestrator.git.publication import pr_references

_CONVENTIONAL_TYPES = (
    "feat", "fix", "chore", "docs", "refactor",
    "test", "perf", "build", "ci", "style", "revert",
)

_PREFIXED_RE = re.compile(r"^[a-z][a-z0-9-]*(?:\([^)]+\))?!?:\s+\S")

_PREFIX_TOKEN_RE = re.compile(r"^([a-z][a-z0-9-]*)(?:\([^)]+\))?!?:\s+\S")


def _first_commit_subject(spec: _config_models.RepoSpec, worktree: Path) -> str:
    """Subject line of the oldest commit in `<remote>/<base>..HEAD`, or ''."""
    log_result = commands._git(
        "log", "--reverse", "--format=%s",
        f"{spec.remote_name}/{spec.base_branch}..HEAD",
        cwd=worktree,
    )
    if log_result.returncode != 0:
        return ""
    lines = (log_result.stdout or "").splitlines()
    return lines[0].strip() if lines else ""


def _is_prefixed_subject(subject: str) -> bool:
    """True if `subject` is a reusable `<token>: <subject>` line.

    Any prefix of lowercase letters, digits, and hyphens that starts with a
    letter counts, a repo-local `event:` / `career:` included.
    """
    return bool(_PREFIXED_RE.match(subject or ""))


def _subject_prefix(subject: str) -> str | None:
    """Bare prefix token of a `<token>[(scope)][!]: ...` subject, or None."""
    prefix_match = _PREFIX_TOKEN_RE.match(subject or "")
    return prefix_match.group(1) if prefix_match else None


def _recent_base_subjects(
    spec: _config_models.RepoSpec, worktree: Path, limit: int = 30
) -> list[str]:
    """Subjects of the most recent non-merge base-branch commits (newest
    first), or `[]` on git error.

    Reads `<remote>/<base>` so the sample reflects the repo's own commit
    history rather than the topic branch under construction. Merge commits
    are excluded so their `Merge pull request #...` subjects don't drown
    out the real prefix style.
    """
    log_result = commands._git(
        "log", "--no-merges", f"--max-count={limit}", "--format=%s",
        f"{spec.remote_name}/{spec.base_branch}",
        cwd=worktree,
    )
    if log_result.returncode != 0:
        return []
    return [
        line.strip()
        for line in (log_result.stdout or "").splitlines()
        if line.strip()
    ]


def _infer_subject_prefix(
    spec: _config_models.RepoSpec, worktree: Path, issue: Issue
) -> str:
    """Fallback `<type>` prefix for an orchestrator-synthesized subject.

    The most common prefix of recent base-branch history where that is
    repo-local (outside the Conventional Commits allowlist), and otherwise
    `fix` for an issue labelled `bug` or `fix` and `feat` everywhere else.
    """
    counts: Counter[str] = Counter()
    for subject in _recent_base_subjects(spec, worktree):
        prefix = _subject_prefix(subject)
        if prefix:
            counts[prefix] += 1
    if counts:
        # `most_common` breaks ties by first insertion; subjects arrive
        # newest-first, so the most recent of any tied prefixes wins.
        dominant = counts.most_common(1)[0][0]
        if dominant not in _CONVENTIONAL_TYPES:
            return dominant
    label_names = {
        (getattr(issue_label, "name", "") or "").lower()
        for issue_label in (issue.labels or [])
    }
    if {"bug", "fix"} & label_names:
        return "fix"
    return "feat"


def _pr_title_from_commit_or_issue(
    issue: Issue, first_subject: str, fallback_prefix: str = "feat",
) -> str:
    """Pick a PR title (also reused as the squash subject).

    Prefer the agent's first commit subject when it already carries a
    reusable `<prefix>:` form (so the PR title matches the commit history),
    then the issue title when it does, and only otherwise synthesize a
    `<fallback_prefix>: <issue title>`.

    Each candidate sheds the tracked issue's trailing reference before it is
    weighed. Stripping ahead of the prefix test rather than after it is what
    keeps a line that was only a reference (`feat: (#12)`) from being reused
    as a title with nothing left after the colon.
    """
    subject = pr_references._subject_without_issue_reference(
        (first_subject or "").strip(), issue.number,
    )
    if _is_prefixed_subject(subject):
        return subject
    issue_title = pr_references._subject_without_issue_reference(
        (issue.title or "").strip(), issue.number,
    )
    if _is_prefixed_subject(issue_title):
        return issue_title
    body = issue_title or f"address issue #{issue.number}"
    return f"{fallback_prefix}: {body}"
