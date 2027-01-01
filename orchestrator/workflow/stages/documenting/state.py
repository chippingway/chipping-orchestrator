# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pinned-state keys the documenting owners share.

What each means, and what sets and drops it, is in
`docs/state-machine.md#pinned-state` ("Pinned state", under its final-docs handoff).
"""
from __future__ import annotations

_UNWIND_PENDING = "docs_drift_unwind_pending"

_UNWIND_ASKED_AT = "docs_drift_unwind_asked_at"

_CHECKED_DOCS_SHA = "docs_checked_sha"

_LAUNCHED_DOCS_SHA = "docs_launched_sha"

_SETTLED_DOCS_SHA = "docs_settled_sha"

_SETTLED_DOCS_LEASE = "docs_settled_lease"
