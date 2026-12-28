# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Analytics synchronization owners: the ingestion that fills the operator's
Postgres target from the project-local JSONL -- what one replay is asked for
and counted by, the translation between a record and a row, the deduplicating
insert, the database lifecycle around it, and the command an operator starts
the whole thing with. Callers import the owner they need, so this initializer
binds nothing.
"""
