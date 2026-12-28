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

# The park: whether the issue waits on a human, and the reason it does.
AWAITING_HUMAN = "awaiting_human"
PARK_REASON = "park_reason"

# The branch the issue's work stands on, and the pull request it is published
# on. The live resolver refuses a record naming a pull request with no branch
# beside it.
BRANCH = "branch"
PR_NUMBER = "pr_number"

# The issue-wide response boundary: how far the issue thread has been acted on.
LAST_ACTION_COMMENT_ID = "last_action_comment_id"
# The in-review watermark over the issue thread and the pull request's
# conversation, which number their comments in one id space.
PR_LAST_COMMENT_ID = "pr_last_comment_id"
# When a stage last took up a developer's or decomposer's result: one a run just
# returned, or one a recovery finishes with no agent launched, off a captured
# completion or commits already standing in the checkout.
LAST_AGENT_ACTION_AT = "last_agent_action_at"

# The requirements baseline every stage's drift check compares against.
USER_CONTENT_HASH = "user_content_hash"

# The counters `MAX_REVIEW_ROUNDS` and `MAX_CONFLICT_ROUNDS` bound.
REVIEW_ROUND = "review_round"
CONFLICT_ROUND = "conflict_round"

# The attempts `MAX_RETRIES_PER_DAY` bounds: how many the open 24-hour window
# has counted, and when it opened.
RETRY_COUNT = "retry_count"
RETRY_WINDOW_START = "retry_window_start"

# When `in_review` handed the feedback being fixed to `fixing`. The validating
# route never sets it and records the anchor below instead.
PENDING_FIX_AT = "pending_fix_at"
# The validating route's replay anchor: the id of the reviewer-feedback comment
# a `/orchestrator continue` on a session-failure park replays.
PENDING_FIX_REVIEWER_COMMENT_ID = "pending_fix_reviewer_comment_id"

# The verdict a returned reviewer left and no disposition has dropped yet.
REVIEW_RETURNED_VERDICT = "review_returned_verdict"
# Whether a reviewer round a deferral stood down for is still owed. Written by
# the drift check when it defers and by the road that clears a reviewer-side
# park into a round, carried by whichever write goes out first, and dropped by
# the reviewer round that runs.
VALIDATING_REVIEWER_OWES_A_ROUND = "validating_reviewer_owes_a_round"

# The one field a captured developer completion lives in, whatever its stage.
DEVELOPER_COMPLETION = "developer_completion"
# The verification transaction the issue has outstanding, `null` once settled.
VERIFICATION_EVIDENCE_PENDING = "verification_evidence_pending"

# The final-documentation completion the issue recorded, absent for none.
DOCS_FINAL_PROVENANCE = "docs_final_provenance"
# The verdict a finished pass stamps beside `docs_checked_sha`: `no_change` for
# a pass that published nothing, `updated` for one that published a docs
# commit. Dropped as each pass begins and by every later approval, so one on
# the record is always the verdict of the pass that finished last for the
# approval it stands beside.
DOCS_VERDICT = "docs_verdict"

# The head the pull request stood on when the approval beside it
# (`late_approved_sha`) was written, for a candidate the size gate approved on
# the PUBLISHED side. It outlives the generation that froze it for exactly as
# long as the push it licenses is still owed, and it is what that push is
# leased against.
#
# Without it the retry after a failed push has nothing but the pull request's
# CURRENT head to pin to -- and the retry skips the measurement, because the
# commit is already approved -- so a head somebody moved in between would be
# adopted as the lease and force-overwritten by work measured against the head
# it used to be on. Recorded, the retry pins to what was frozen and git
# refuses the push, which is the answer a moved publication is owed.
#
# Written, dropped, and spent with the approval it belongs to, never on its
# own: an approval with no lease is a pre-publication one, which is what every
# implementing-seam approval is and what the push there correctly takes its
# own reading for.
LATE_APPROVED_LEASE = "late_approved_lease"

# How many children a split set out to create, written ahead of the first.
EXPECTED_CHILDREN_COUNT = "expected_children_count"

# How many agent runs the usage checkpoint has durably accounted on the issue.
# One whose accounting it refused, or that owes none, is not counted.
ISSUE_AGENT_RUNS = "issue_agent_runs"
