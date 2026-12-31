# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The round marks this stage reads and writes on the pinned comment, and a park reason of its own.

What the two round marks record, who writes each, and what takes the raised one down are
in `docs/state-machine.md#pinned-state` ("Pinned state", under its fix routing).
"""
from __future__ import annotations

from orchestrator.workflow.engine import report_records as _report_records

# What the no-feedback bounce files its own refusal under: not a fix that
# failed but a branch nothing could place against its pull request. It is none
# of the validating transient reasons, whose recovery answers any other reason
# `stuck` and so would hand the unread branch to the worktree-drift reroute.
_REASON_UNPROVED_BRANCH = "stranded_unproved"

# The mark a settled fixing round's report leaves for the relabel it cannot make.
_SETTLED_ROUND = _report_records.SETTLED_ROUND

# The receipt of the transaction a hand-back last closed a round on.
_HANDED_BACK_RECEIPT = "fixing_round_handed_back"
