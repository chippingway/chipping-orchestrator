# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Live and recovered evidence for a conflict rebase's exact rewritten pairs.

Live evidence freezes the original head and its fork point. Recovery uses
the pinned replay record and requires its lease, publication, and output
commit to match before it hands the gate any evidence.

A body edit's resume can diverge the branch as a replay does, so its own
record (`resume_records`) is matched against a diverged checkout the same way,
for whose commits a force-push would drop and nothing else: it is no rewrite
evidence, and the gate is handed none for it.
What a transfer is granted on is in `docs/state-machine.md#pinned-state`
("Exemption identity and rotation").
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git.publication import probes as _publication_probes
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.typed_values import pinned_values as _pinned_values
from orchestrator.workflow.engine import report_delivery as _report_delivery
from orchestrator.workflow.late_split import rewrite_values as _rewrite_values
from orchestrator.workflow.stages.conflicts import (
    models as _models,
    replay_records as _replay_records,
    resume_records as _resume_records,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


def _replayed(
    spec: _config_models.RepoSpec, worktree: Path, head: str,
) -> _models._Replayed:
    """Read the contribution a rebase replaces, while the branch still has it.

    A head nothing could name is answered empty, without asking git anything.
    """
    if not head:
        return _models._Replayed()
    return _models._Replayed(
        head=head,
        base_sha=_publication_probes._fork_point(spec, worktree, head),
    )


def _rewritten(
    ctx: _models._ConflictContext,
    worktree: Path,
    replayed: _models._Replayed,
    rebased: str,
    pr_number,
) -> _rewrite_values.LateRewrite | None:
    """The evidence a replayed branch hands the gate, or None where it has none.

    Both pairs, the publication the rewrite was made against, and the head the
    push is pinned to. The fork point of the REBASED commit is read here
    rather than by the caller because it is the one end a reading taken now
    still answers for -- the branch is standing on it, having been
    replayed onto it.

    The stage is this owner's own, spelled rather than read back off the
    issue; the permit holds the issue to it
    (`late_transfer_checkout._unconfirmed_owner`).

    None wherever any one end is missing. A permit is granted on the whole of
    this record and refused the moment one field cannot be checked, so a
    partial one would only hide the record a crashed grant left, which is
    what a caller with no evidence of its own is answered from instead.
    """
    number = _pinned_values.as_identity(pr_number)
    if not (number and rebased and replayed.head and replayed.base_sha):
        return None
    base_sha = _publication_probes._fork_point(ctx.spec, worktree, rebased)
    if not base_sha:
        return None
    return _rewrite_values.LateRewrite(
        kind=_rewrite_values.LateRewriteKind.CONFLICT_REBASE,
        from_sha=replayed.head,
        from_base_sha=replayed.base_sha,
        to_sha=rebased,
        to_base_sha=base_sha,
        pr_number=number,
        source_stage=WorkflowLabel.RESOLVING_CONFLICT,
        lease=replayed.head,
    )


def _recovered(
    ctx: _models._ConflictContext,
    worktree: Path,
    lease: str,
    recovered: str,
    pr_number,
) -> _rewrite_values.LateRewrite | None:
    """The replay a recovery is finishing, or None where its record is about another push or an end will not read.

    The record has to name `recovered` as the commit it produced, `lease` as the head
    it replaced, and `pr_number`, the one the issue pins, as its pull request.
    """
    recorded = _replay_records._read_replay(ctx.state)
    if recorded is None or recorded.to_sha != recovered:
        return None
    if recorded.from_sha != lease:
        return None
    if recorded.pr_number != _pinned_values.as_identity(pr_number):
        return None
    return _rewritten(
        ctx, worktree,
        _models._Replayed(head=recorded.from_sha, base_sha=recorded.from_base_sha),
        recovered, recorded.pr_number,
    )


def _replays_the_publication(
    ctx: _models._ConflictContext, worktree: Path, pr,
) -> bool:
    """Whether the replay record matches this diverged branch and that head.

    Compared are the head replaced and the number with those of `pr` as
    fetched, and the commit produced with the head read off the checkout. The
    last two are both "" where the record is unfinished and that head would not
    read, so a match alone does not name a commit.
    """
    recorded = _replay_records._read_replay(ctx.state)
    if recorded is None:
        return False
    head = getattr(getattr(pr, "head", None), "sha", None) or ""
    if not head or recorded.from_sha != head:
        return False
    if recorded.pr_number != _pinned_values.as_identity(getattr(pr, "number", None)):
        return False
    return recorded.to_sha == _verification_probes._head_sha(worktree)


def _resumes_the_publication(
    ctx: _models._ConflictContext, worktree: Path, pr,
) -> bool:
    """Whether the record matches this diverged branch as the publication a resume still owes.

    Compares what `_replays_the_publication` compares, over the record that
    resume left, whose every end has to name a commit.

    Only while the issue owes a report (`report_delivery.owes_a_report`): where
    it owes none, the record licenses nothing.
    """
    recorded = _resume_records._read_candidate(ctx.state)
    if recorded is None or not _report_delivery.owes_a_report(ctx.state):
        return False
    lease, candidate, number = recorded
    head = getattr(getattr(pr, "head", None), "sha", None) or ""
    if lease != head:
        return False
    if number != _pinned_values.as_identity(getattr(pr, "number", None)):
        return False
    return candidate == _verification_probes._head_sha(worktree)
