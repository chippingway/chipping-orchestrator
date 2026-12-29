# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How many tokens a set of agent runs spent, each counted once, and how many runs' totals stay unknown.

The sync stores each `agent_exit` row's `total_tokens` as `usage.token_evidence` defines it, NULL where the evidence
leaves it unknown. A row stored before the column existed is NULL too.

A sum over those totals is therefore of the known ones alone, so each fragment selects two cells: the summed known
totals, and the runs whose total is unknown. A reader that shows the first owes the second beside it, so a subtotal
never reads as the whole. The fragment is spelled once per scan target: the agent-run view holds only runs, the events
table holds other events whose NULL total states nothing, and the rollup carries the unknown runs pre-counted.
"""

from __future__ import annotations

RUN_TOKEN_TOTAL_SQL = (
    "COALESCE(SUM(total_tokens), 0), "
    "COALESCE(SUM(CASE WHEN total_tokens IS NULL THEN 1 ELSE 0 END), 0)"
)

EVENT_TOKEN_TOTAL_SQL = (
    "COALESCE(SUM(total_tokens), 0), "
    "COALESCE(SUM(CASE WHEN event = 'agent_exit' AND total_tokens IS NULL THEN 1 ELSE 0 END), 0)"
)

ROLLUP_TOKEN_TOTAL_SQL = (
    "COALESCE(SUM(total_tokens), 0), "
    "COALESCE(SUM(total_tokens_unknown_runs), 0)"
)
