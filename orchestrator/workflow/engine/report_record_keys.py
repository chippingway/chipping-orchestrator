# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The wire keys the developer-report records are written under, each spelled once.

Each owner takes its keys from here, so a writer and its reader cannot spell
one key two ways; which members each of them writes or reads is still its own
to say. The evidence records (`verification_record_keys`) and the
final-documentation completion (`final_docs_keys`) take the members they share
with these from here. The keys are a current format (C-03).

Constants only: this module imports nothing.
"""
from __future__ import annotations

# The subject a transaction and a current report are about, which an evidence
# binding records too: the repository, the pull request, the branch, the commit,
# and the requirements revision. The pull request and the commit are also the
# handoff's, the pull request and the branch a rewrite debt's, and the
# requirements revision is a delivered report's own.
REPO = "repo"
PR = "pr"
BRANCH = "branch"
SHA = "sha"
REQUIREMENTS = "requirements"

# The exact place one report sits on a pull request: the pull request, and the
# comment id or `null` for the description.
LOCATION_PR = "location_pr"
LOCATION_COMMENT = "location_comment"

# How a record completes and the bookkeeping it owes: the mode, the route, and
# the two pair groups. The mode is also an additive member of the current
# report.
MODE = "mode"
ROUTE = "route"
WATERMARKS = "watermarks"
SPENDS = "spends"

# A publication's own half: the report text.
REPORT = "report"

# The digest of a report's or an artifact's content.
CONTENT_DIGEST = "content"

# What a transaction is recorded under and which revision it is.
RECEIPT = "receipt"
REVISION = "revision"

# The head a rewrite replaced and the head it published, which a rewrite debt
# records.
PREVIOUS_HEAD = "previous_head"
REWRITTEN_HEAD = "rewritten_head"

# The workflow label a settlement read off the issue ahead of its write, an
# additive member of both handoffs.
SETTLED_UNDER = "under"
