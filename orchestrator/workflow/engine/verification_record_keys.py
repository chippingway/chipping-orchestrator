# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The wire keys the verification-evidence records add, each spelled once for the reason `report_record_keys` gives.

The keys are a current format (C-03).

Only what the evidence records add is here. The members they write exactly as
a report record does -- the publication subject a binding carries, the
receipt, the revision, the content digest, and the handoff's pull request and
settling label -- are spelled by `report_record_keys`.

Constants only: this module imports nothing.
"""
from __future__ import annotations

# The run half of a binding: the review subject as `review_subjects` records
# it, who witnessed the run, the commit and tree the commands ran on, and the
# configured verification context.
SUBJECT = "subject"
SOURCE = "source"
TESTED = "tested"
TREE = "tree"
CONTEXT = "context"

# A transaction's commands, each as the artifact carries it, and the receipt of
# the artifact a carry copied.
COMMANDS = "commands"
COPIED_FROM = "copied_from"

# What current evidence and a history entry say about the artifact: the comment
# it landed as, and whether its commands passed.
COMMENT = "comment"
PASSED = "passed"

# Why a history entry stopped being current or pending.
RETIRED = "retired"

# The pull request head a handoff's transaction answered for.
HEAD = "head"
