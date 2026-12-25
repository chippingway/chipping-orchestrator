# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The wire keys the verification-evidence records add, each spelled once.

Four records carry them -- the pending transaction, current evidence, a history
entry, and the handoff -- written and read across four owners: the binding and
the transaction by `verification_record_fields`, current evidence by
`verification_settled_fields`, a history entry by
`verification_history_fields`, and the handoff through `handoff_fields`. Each
takes the keys only the evidence records write from here, and the rest from
`report_record_keys` as below, so a writer and its reader cannot spell one key
two ways. Which members each of them writes or reads is still its own to say.
The keys are a current format (C-03).

Only what the evidence records add is here. The members they write exactly as
a report record does -- the publication subject a binding carries, the
receipt, the revision, the content digest, and the handoff's pull request and
settling label -- are spelled by `report_record_keys`, since the binding's
subject is read by the report family's own reader and both handoffs through
one spelling (`handoff_fields`); spelled here as well, those keys would be
defined twice.

Constants only: this module imports nothing.
"""
from __future__ import annotations

# The run half of a binding: the review subject as `review_subjects` records
# it, who witnessed the run, the commit and tree the commands ran on, and the
# context they ran under.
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
