# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pinned-state keys that several modules would otherwise each bind to a constant, bound once.

Every value is a current format (`docs/contracts.md`, C-03): live issues carry
it, so none changes in a refactor. The pinned-state reference
(`docs/state-machine.md#pinned-state`) names every key here but
`last_agent_action_at`, which is described beside its constant alone.

What puts a key here is that second constant, not a second reader or writer: a
key one module binds stays with that module, whoever else uses it. A member of
a nested record, or a field of an event or an analytics record, that shares a
spelling with one of these is not the key: the owner of that record spells it.

This owner holds constants alone and imports nothing from the package, so the
git, GitHub, and workflow layers read a key from here at no cost beyond it.
"""
from __future__ import annotations

AWAITING_HUMAN = "awaiting_human"
PARK_REASON = "park_reason"

BRANCH = "branch"
PR_NUMBER = "pr_number"

LAST_ACTION_COMMENT_ID = "last_action_comment_id"
PR_LAST_COMMENT_ID = "pr_last_comment_id"
# When a stage last took up a developer's or decomposer's result: one a run just
# returned, or one a recovery finishes with no agent launched, off a captured
# completion or commits already standing in the checkout.
LAST_AGENT_ACTION_AT = "last_agent_action_at"

USER_CONTENT_HASH = "user_content_hash"

REVIEW_ROUND = "review_round"
CONFLICT_ROUND = "conflict_round"

RETRY_COUNT = "retry_count"
RETRY_WINDOW_START = "retry_window_start"

PENDING_FIX_AT = "pending_fix_at"
PENDING_FIX_REVIEWER_COMMENT_ID = "pending_fix_reviewer_comment_id"

REVIEW_RETURNED_VERDICT = "review_returned_verdict"
VALIDATING_REVIEWER_OWES_A_ROUND = "validating_reviewer_owes_a_round"

DEVELOPER_COMPLETION = "developer_completion"
# `null` once its transaction is settled or abandoned.
VERIFICATION_EVIDENCE_PENDING = "verification_evidence_pending"

DOCS_FINAL_PROVENANCE = "docs_final_provenance"
DOCS_VERDICT = "docs_verdict"

LATE_APPROVED_LEASE = "late_approved_lease"

EXPECTED_CHILDREN_COUNT = "expected_children_count"

ISSUE_AGENT_RUNS = "issue_agent_runs"
