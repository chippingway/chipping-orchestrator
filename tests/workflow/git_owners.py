# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The git module each name a workflow test intercepts is defined on.

Which module a mock has to land on is a property of the caller, not of the
name: a stage that imports its git owner can only be intercepted on that owner,
and a mock left anywhere else would let the real command run. Recording the
defining module once here keeps every test that holds the same probe pointed at
the same owner, and gives `patch_context` beside it one table to resolve its
hermetic mocks against.
"""
from __future__ import annotations

from types import MappingProxyType
from unittest.mock import DEFAULT, patch

from orchestrator.git import (
    branch_transport as _branch_transport,
    commands as _commands,
    commit_counts as _commit_counts,
)
from orchestrator.git.base_sync import pre_pr as _base_sync_pre_pr, rewrite_facts as _rewrite_facts
from orchestrator.git.measurement import (
    additions as _measurement,
    commits as _measurement_commits,
    fingerprint as _measurement_fingerprint,
)
from orchestrator.git.publication import (
    commits as _publication_commits,
    probes as _publication_probes,
    titles as _publication_titles,
)
from orchestrator.git.snapshots import refs as _snapshot_refs
from orchestrator.git.verification import (
    objects as _verification_objects,
    probes as _verification_probes,
    runner as _verify_runner,
    status as _worktree_status,
)
from orchestrator.git.worktrees import (
    anchoring as _anchoring,
    cleanup as _worktree_cleanup,
    creation as _worktree_creation,
    decomposition as _worktree_decomposition,
    naming as _naming,
    paths as _worktree_paths,
    recovery as _worktree_recovery,
    terminal as _worktree_terminal,
)

GIT_SEAM_OWNERS = MappingProxyType({
    "_amend_commit_message": _publication_commits,
    "_anchor_pr_worktree": _anchoring,
    "_authed_fetch": _branch_transport,
    "_authed_target_fetch": _branch_transport,
    "_base_object_present": _measurement_commits,
    "_branch_divergence": _publication_probes,
    "_branch_has_unpushed_commits": _worktree_recovery,
    "_branch_tip_sha": _worktree_recovery,
    "_cleanup_decompose_worktree": _worktree_decomposition,
    "_cleanup_question_worktree": _worktree_terminal,
    "_cleanup_terminal_branch": _worktree_terminal,
    "_commit_contains": _verification_probes,
    "_commit_count": _commit_counts,
    "_commit_message": _publication_commits,
    "_commit_present": _verification_probes,
    "_object_kind": _verification_objects,
    "_committed_paths_since": _verification_probes,
    "_count_added_lines": _measurement,
    "_decompose_worktree_path": _worktree_decomposition,
    "_descends": _verification_objects,
    "_delete_local_issue_branch": _worktree_cleanup,
    "_ensure_decompose_worktree": _worktree_decomposition,
    "_ensure_pr_worktree": _worktree_creation,
    "_ensure_worktree": _worktree_creation,
    "_fingerprint_contribution": _measurement_fingerprint,
    "_first_commit_subject": _publication_titles,
    "_fork_point": _publication_probes,
    "_freeze_base_commit": _measurement_commits,
    "_git": _commands,
    "_git_hardened": _commands,
    "_has_new_commits": _worktree_creation,
    "_head_on_branch": _verification_probes,
    "_head_sha": _verification_probes,
    "_infer_subject_prefix": _publication_titles,
    "_local_branch_present": _worktree_cleanup,
    "_measure_candidate": _measurement,
    "_prove_candidate_commit": _measurement_commits,
    "_push_branch": _branch_transport,
    "_rebase_base_into_worktree": _base_sync_pre_pr,
    "_rebase_in_progress": _base_sync_pre_pr,
    "_reads_the_checkout": _rewrite_facts,
    "_remote_branch_read": _branch_transport,
    "_remote_branch_tip": _branch_transport,
    "_remove_issue_worktree": _worktree_cleanup,
    "_resolve_branch_name": _naming,
    "_revision_contains_path": _verification_probes,
    "_run_verify_commands": _verify_runner,
    "_standing_on_the_remote_base": _rewrite_facts,
    "_tree_sha": _verification_probes,
    "_worktree_dirty_files": _worktree_status,
    "_worktree_path": _worktree_paths,
    "_worktree_status": _worktree_status,
    "create_snapshot_ref": _snapshot_refs,
    "delete_snapshot_ref": _snapshot_refs,
    "prove_snapshot_ref": _snapshot_refs,
})


def seam_patch(seam: str, replacement=DEFAULT):
    """Patch one git name on the owner that defines it.

    Omitting `replacement` neutralizes the seam with a fresh mock, which is
    what a caller that only has to keep the real command from running wants.
    """
    return patch.object(GIT_SEAM_OWNERS[seam], seam, replacement)
