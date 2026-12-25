# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The wire keys the final-documentation completion adds, each spelled once.

The completion (`docs_final_provenance`) is written and read by
`final_docs_records`, and the base refresh reads its evidence member to hold a
branch while the transaction it names is owed (`git/base_sync/frozen.py`).
Both take the members' keys from here. The evidence member names a
verification transaction by the receipt and revision every evidence record
is written under, so those two are spelled by `report_record_keys`, beside the
evidence records' own. The keys are a current format (C-03).

Constants only: this module imports nothing.
"""
from __future__ import annotations

# The approved review subject the pass followed.
APPROVED = "approved"

# The head the pull request stood on as the pass was entered, and the head it
# completed on.
ENTRY_HEAD = "entry_head"
FINAL_HEAD = "final_head"

# How the final head is verified.
VERIFICATION = "verification"

# The transaction that verification rests on, `null` for none.
EVIDENCE = "evidence"
