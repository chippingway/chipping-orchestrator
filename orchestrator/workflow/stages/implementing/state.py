# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pinned-state keys and park reasons the implementing owners share.

Every field name here is a key of the pinned comment, which
`docs/contracts.md#c-03-persisted-and-externally-consumed-formats` governs. What
each one means, what writes it, and what an absent one reads as are in
`docs/state-machine.md#pinned-state` ("Pinned state", "Late generation state").
The developer session's own are in `dev_session/state`.
"""
from __future__ import annotations

# How many consecutive readings one candidate may lose to the transport before
# the size gate stops retrying quietly and hands the issue to a human.
_MEASUREMENT_MISSES_BEFORE_PARK = 3

# The receipt on a sentence not yet recorded as posted; never evidence that some comment is ours.
_HELD_RECEIPT = "late_held_authorization_receipt"

# What a handoff into the publication seam promised to say and has not accounted for: one
# digest per comment.
_HELD_PUBLICATION = "late_held_authorization_publication"

# What the authorization park was before a handoff to that seam.
_HELD_PARK = "late_held_authorization_park"

# How far the reading behind that handoff got.
_HELD_COMMAND = "late_held_authorization_command"

_AGENT_TIMEOUT = "agent_timeout"

# The park of a checkout off the commit its publication names, not provably clean on it, or unable to name one.
_CANDIDATE_MOVED = "late_candidate_moved"

# The commit whose publication this issue still owes: its push, or the handoff behind one.
_APPROVED_SHA = "late_approved_sha"

# What the approval beside it rests on.
_APPROVED_BASIS = "late_approved_basis"

# The commit the last gated push carried, whichever stage made it.
_PUBLISHED_SHA = "implementing_published_sha"

# The head the recorded publication replaced.
_PUBLISHED_LEASE = "implementing_published_lease"

# The pull request the recorded publication went onto.
_PUBLISHED_PR = "implementing_published_pr"

# The head taken as what a developer run that did not complete left, and so owed no report.
_INCOMPLETE_RUN_SHA = "implementing_incomplete_run_sha"

# The tip a read-only stage's relabel certified as "what the branch already carried".
_READ_ONLY_BASELINE_SHA = "read_only_baseline_sha"

# The plan PR head an accepted handoff read, recorded before it moves the branch: there, or onto base once merged.
_HANDOFF_ANCHOR_SHA = "read_only_anchor_sha"

# The refusal a pre-session edit earns where the branch carries commits no
# session explains.
_STALE_RECOVERED_WORK = "stale_recovered_work"

# What a detected requirements edit leaves the rest of the tick: the answer the
# handler returns on, and the edit the fresh spawn it falls through to settles.
# Process-local, never pinned.
_EDIT_OWNS_THE_TICK = "owns_the_tick"
_EDIT_OWED_BY_THE_SPAWN = "owed_by_the_spawn"

_REASON_STUCK = "stuck"

_PR_BODY_AGENT_MESSAGE_CAP = 60000

_PR_BODY_TRUNCATION_MARKER = "_…(message truncated)_"
