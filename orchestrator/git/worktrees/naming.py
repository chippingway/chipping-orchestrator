# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Repository-safe segments and the issue branch identity this orchestrator owns.

Only the repository-scoped `_branch_name` derivation is an owned artifact
name: a flat `orchestrator/issue-<n>`, an `orchestrator/` prefix, or a pinned
value alone attributes nothing to an issue and licenses no cleanup. Which
records the live resolver refuses, and what a refusal leaves standing, are in
`docs/state-machine.md#per-tick-flow-workflowengineticktick` ("Branch refusal").
"""
from __future__ import annotations

import hashlib
import logging
import re

from orchestrator.config import models as _config_models
from orchestrator.github import pinned_refusal as _pinned_refusal
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys

log = logging.getLogger("orchestrator.worktree_lifecycle")

_SLUG_SAFE_RE = re.compile(r"[^A-Za-z0-9_.-]")

_SAFE_CHAR = "_"

_SLUG_DIGEST_LEN = 16

# The namespace every issue branch this orchestrator publishes lives under. It
# attributes no branch to an issue: the live resolver below honors only the
# exact current-layout name inside it.
_OWNED_NAMESPACE = "orchestrator/"


def _sanitize_slug(slug: str) -> str:
    """Turn an `owner/name` repo slug into a single filesystem-safe segment.

    `/` collapses to `__`, and any other character outside `[A-Za-z0-9_.-]`
    becomes `_`, so two slugs can share one segment. A leading `.` is escaped
    to `_.` so the per-repo subdir is never a dotfile-hidden directory. An
    empty input falls back to `_` rather than to the bare WORKTREES_DIR.
    """
    cleaned = _SLUG_SAFE_RE.sub(_SAFE_CHAR, (slug or "").replace("/", "__"))
    if not cleaned:
        return _SAFE_CHAR
    if cleaned.startswith("."):
        cleaned = _SAFE_CHAR + cleaned
    return cleaned


def _slug_digest(slug: str) -> str:
    """Return a short content digest of the untransformed slug."""
    encoded_slug = (slug or "").encode("utf-8")
    slug_hash = hashlib.sha1(encoded_slug)
    return slug_hash.hexdigest()[:_SLUG_DIGEST_LEN]


def _sanitize_branch_segment(slug: str) -> str:
    """Make a slug safe for use as a single git branch-name segment.

    Layers on top of `_sanitize_slug` (filesystem-safe single segment)
    the additional `git check-ref-format` rules:

    * Collapse any run of two or more dots to a single `_` so the
      segment never carries the forbidden `..` sequence. A single
      `.` mid-segment is allowed by git and left alone.
    * Replace a trailing `.lock` with `_lock` -- git rejects any
      slash-separated component ending in `.lock` (reserved for
      git's own lock files).
    * Replace any trailing `.` with `_` -- git rejects refs ending
      in `.`.

    Whenever those rules change the filesystem-safe form, the segment carries a
    `__h<digest>` suffix, so slugs they would collapse keep branches apart
    (`docs/configuration.md#repos-syntax`). Two slugs still share a segment
    where `_sanitize_slug` collapses them and no rule above applies, or where
    one spells another's suffixed form out.
    """
    sanitized_path = _sanitize_slug(slug)
    sanitized_segment = sanitized_path
    sanitized_segment = re.sub(r"\.{2,}", _SAFE_CHAR, sanitized_segment)
    if sanitized_segment.endswith(".lock"):
        trimmed = sanitized_segment[: -len(".lock")]
        sanitized_segment = f"{trimmed}_lock"
    while sanitized_segment.endswith("."):
        sanitized_segment = sanitized_segment[:-1] + _SAFE_CHAR
    # Defensive fallbacks: `_sanitize_slug` answers with neither an empty
    # nor a leading-dot string, and no rewrite above makes one of it.
    if not sanitized_segment:
        sanitized_segment = _SAFE_CHAR
    if sanitized_segment.startswith("."):
        sanitized_segment = _SAFE_CHAR + sanitized_segment
    if sanitized_segment == sanitized_path:
        return sanitized_segment
    digest = _slug_digest(slug)
    return f"{sanitized_segment}__h{digest}"


def _branch_name(spec: _config_models.RepoSpec, issue_number: int) -> str:
    """Per-issue branch name namespaced by the spec's git-ref-safe slug."""
    return (
        f"orchestrator/{_sanitize_branch_segment(spec.slug)}"
        f"/issue-{issue_number}"
    )


class BranchRefused(_pinned_refusal.RecordRefused):
    """Live work met a branch this issue cannot be trusted to stand on.

    Raised over a record naming no branch live work may use, over a branch that
    is not the issue's current-layout name, and over a checkout or a checkout
    path that is not proven the issue's own. A `RecordRefused`, so an `except`
    clause for a refused record takes this one too. The refusal has been said
    in a local line by the time it is raised.
    """


def _admitted_branch(
    state: PinnedState, spec: _config_models.RepoSpec, issue_number: int,
) -> str | None:
    """The branch this record lets live work use, or None where it names none.

    Two records answer, and both with the current-layout derivation: one that
    pins exactly that name, and one that pins nothing and records no pull
    request, which is fresh work. No name is derived in place of any other pin,
    since it would move publication onto a branch the record never named, nor
    for a recorded pull request with no branch pinned beside it: that says
    nothing about where the pull request's commits are.
    """
    current = _branch_name(spec, issue_number)
    pinned = state.get(_pinned_keys.BRANCH)
    if pinned is None:
        return current if state.get(_pinned_keys.PR_NUMBER) is None else None
    return current if pinned == current else None


def _resolve_branch_name(
    state: PinnedState, spec: _config_models.RepoSpec, issue_number: int,
) -> str:
    """The branch `_admitted_branch` names for live work, or `BranchRefused`.

    A refusal is said once on the lifecycle channel with what the record holds.
    """
    branch = _admitted_branch(state, spec, issue_number)
    if branch is not None:
        return branch
    log.warning(
        "issue=#%d records branch %r and pull request %r, naming no branch "
        "live work may use (its current branch is %r); refusing every "
        "checkout, launch, and push and leaving its branches, checkout, and "
        "pull request for a human",
        issue_number, state.get(_pinned_keys.BRANCH), state.get(_pinned_keys.PR_NUMBER),
        _branch_name(spec, issue_number),
    )
    raise BranchRefused(f"issue #{issue_number} records no branch live work may use")
