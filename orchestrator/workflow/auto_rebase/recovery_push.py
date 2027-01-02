# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The candidate an interrupted attempt left for a recovery to publish or finish, read in the attempt's own terms.

Nothing here decides, pushes, or writes. What a retry and the finish of a
landing each do with that candidate is in
`docs/architecture.md#push-path-gitbranch_transport_push_branch`.
"""
from __future__ import annotations

from orchestrator.git.base_sync import rewrite_facts as _rewrite_facts
from orchestrator.git.base_sync.models import (
    _AutoRebaseRecoveryContext,
    _AutoRebaseRecoverySnapshot,
)
from orchestrator.git.base_sync.rewrite_handoffs import _RewriteAttempt, _RewriteCandidate
from orchestrator.git.ref_transport import _RefRead
from orchestrator.workflow.auto_rebase import replay_evidence as _replay_evidence

# Why a push that landed could not be finished, in the operator's own terms.
_UNROTATED = (
    "the push went out and the verdict did not move with it, so the "
    "permission granted for `{published}` is still outstanding"
)


def _recovered_candidate(
    context: _AutoRebaseRecoveryContext,
    completed: _AutoRebaseRecoverySnapshot,
) -> _RewriteCandidate:
    """The candidate `completed` stands for, read in the attempt's own terms.

    The anchor is the lease, as it was for the push the crash interrupted, so
    a pull request somebody moved off it rejects a retry instead of being
    overwritten. The publication and stage are the ones the attempt recorded
    before git ran, and the tick's own only where that record does not declare
    them. The remote is the head `completed` carries, "" where nobody read one
    (`_RewriteCandidate`), and the checkout is read afresh, so a checkout that moved
    since is a candidate naming another commit than `completed` does.
    """
    recorded = context.pending_rewrite
    attempt = _RewriteAttempt(
        anchor=context.pending_pre_rebase_sha,
        pr_number=recorded.pr_number if recorded.is_declared else context.pr_number,
        stage=recorded.stage if recorded.is_declared else _replay_evidence._recovered_stage(context.label),
    )
    return _rewrite_facts._prepares_the_candidate(
        context.spec, context.worktree, attempt, completed.branch,
        remote=_RefRead(sha=completed.remote_head),
    )
