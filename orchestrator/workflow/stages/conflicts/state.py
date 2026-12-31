# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pinned keys the conflict owners key their decisions on, and the park reasons no human can answer.

What each group records, what writes it, and what drops it is in
`docs/state-machine.md#pinned-state` ("Pinned state", under conflict rounds).
The key of the head a counted round hands on is `git/base_sync/handed_claim`'s.
"""
from __future__ import annotations

# A reading, or a write, that did not happen: a later tick may take it again.
_REASON_FETCH_FAILED = "fetch_failed"

_REASON_UNREADABLE_DIVERGENCE = "unreadable_divergence"

_REASON_UNREADABLE_HEAD = "unreadable_head"

_REASON_UNREADABLE_WORKTREE = "unreadable_worktree"

_REASON_UNPINNABLE_RECOVERY = "unpinnable_recovery"

_REASON_UNRECORDED_DEBT = "unrecorded_report_debt"

_TRANSIENT_PARKS = frozenset((
    _REASON_FETCH_FAILED,
    _REASON_UNREADABLE_DIVERGENCE,
    _REASON_UNREADABLE_HEAD,
    _REASON_UNREADABLE_WORKTREE,
    _REASON_UNPINNABLE_RECOVERY,
    _REASON_UNRECORDED_DEBT,
))

# The replay a rebase made; the commit it produced is stamped once there is one.
_REPLAY_FROM_SHA = "conflict_replay_from_sha"

_REPLAY_FROM_BASE_SHA = "conflict_replay_from_base_sha"

_REPLAY_TO_SHA = "conflict_replay_to_sha"

_REPLAY_PR_NUMBER = "conflict_replay_pr_number"

_REPLAY_KEYS = (
    _REPLAY_FROM_SHA,
    _REPLAY_FROM_BASE_SHA,
    _REPLAY_TO_SHA,
    _REPLAY_PR_NUMBER,
)

_SETTLED_OUTCOME = "conflict_settled_outcome"

_SETTLED_SHA = "conflict_settled_sha"

# The head a recovered push that precedes a rebase publishes.
_PREAMBLE_SHA = "conflict_preamble_sha"

# The publication a body edit's resume (or the reply that finishes it) owes.
_RESUME_FROM_SHA = "conflict_resume_from_sha"

_RESUME_TO_SHA = "conflict_resume_to_sha"

_RESUME_PR_NUMBER = "conflict_resume_pr_number"

_RESUME_KEYS = (_RESUME_FROM_SHA, _RESUME_TO_SHA, _RESUME_PR_NUMBER)
