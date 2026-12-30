# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Pinned-state keys, park reasons, and detour labels for one rebase attempt.

What each key records, who writes it, and which crash window it closes are in
`docs/state-machine.md#pinned-state` ("Pinned state").

Importing this owner loads none of the PyGithub types the attempt's context
models annotate their fields with.
"""
from __future__ import annotations

import logging

from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger('orchestrator.base_sync')

_PR_REFRESH_DETOUR_LABELS = frozenset(
    (
        WorkflowLabel.VALIDATING, WorkflowLabel.DOCUMENTING,
        WorkflowLabel.IN_REVIEW, WorkflowLabel.FIXING,
    ),
)

# The publication a conflict episode's body-edit resume recorded beside its report.
_CONFLICT_RESUME_KEYS = (
    "conflict_resume_from_sha",
    "conflict_resume_to_sha",
    "conflict_resume_pr_number",
)

_PENDING_PUSH_SHA = "pending_auto_base_rebase_push_sha"

_PENDING_REWRITE_PR = "pending_auto_base_rebase_rewrite_pr"

_PENDING_REWRITE_STAGE = "pending_auto_base_rebase_rewrite_stage"

_PENDING_REWRITE_SHA = "pending_auto_base_rebase_rewrite_sha"

_PENDING_REWRITE_BASE = "pending_auto_base_rebase_rewrite_base"

_PENDING_ANNOUNCED_SHA = "pending_auto_base_rebase_announced_sha"

_PENDING_ANNOUNCED_EVENT = "pending_auto_base_rebase_announced_event"

_PENDING_EVIDENCE_RECEIPT = "pending_auto_base_rebase_evidence_receipt"

_PENDING_RELABELLED = "pending_auto_base_rebase_relabelled"

_REASON_AUTO_BASE_REBASE_FAILED = "auto_base_rebase_failed"

_REASON_AUTO_BASE_REBASE_PUSH_FAILED = "auto_base_rebase_push_failed"

_REASON_AUTO_BASE_REBASE_UNRECORDED_DEBT = "auto_base_rebase_unrecorded_debt"

_ERROR_SNIPPET_LEN = 120

_AUTO_REBASE_PARK_REASONS = frozenset(
    (
        _REASON_AUTO_BASE_REBASE_FAILED,
        "auto_base_rebase_dirty",
        _REASON_AUTO_BASE_REBASE_PUSH_FAILED,
        _REASON_AUTO_BASE_REBASE_UNRECORDED_DEBT,
    ),
)
