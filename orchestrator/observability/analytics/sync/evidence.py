# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What an `agent_exit` record's usage evidence fills on its row, beside the fields copied off it.

Each record is read through the usage readers the other surfaces share rather than re-derived in SQL, which keeps one
definition of a valid amount, a basis, and a non-overlapping total. What each column holds, and how a record without
evidence reads, is the usage evidence columns section behind
`docs/observability.md#analytics-database-analytics-db`.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from orchestrator.observability.analytics.sync.columns import (
    COL_EVENT,
    COST_AMOUNT_COLUMNS,
    COST_COMPLETENESS,
    RATE_DATE_COLUMNS,
    TOKEN_CACHE_OVERLAP,
    TOTAL_TOKENS,
)
from orchestrator.observability.usage import (
    cost_evidence as usage_cost,
    token_evidence as usage_tokens,
)

AGENT_EXIT_EVENT = "agent_exit"


def derived_columns(record: dict) -> dict[str, Any]:
    """The evidence columns one record fills; none for any event but `agent_exit`."""
    if record.get(COL_EVENT) != AGENT_EXIT_EVENT:
        return {}
    cost = usage_cost.recorded_cost(record)
    tokens = usage_tokens.recorded_tokens(record)
    return {
        COST_COMPLETENESS: cost.completeness,
        **cost_amount_cells(cost),
        **rate_date_cells(cost),
        TOKEN_CACHE_OVERLAP: tokens.cache_overlap,
        TOTAL_TOKENS: tokens.total(record),
    }


def cost_amount_cells(cost: usage_cost.CostEvidence) -> dict[str, float]:
    """Each contribution's amount under its basis's column, a zero included."""
    return {
        COST_AMOUNT_COLUMNS[contribution.basis]: contribution.amount_usd
        for contribution in cost.contributions
    }


def rate_date_cells(cost: usage_cost.CostEvidence) -> dict[str, list[date]]:
    """Each estimate's verification dates under its basis's column; a basis priced at no dated row has none."""
    return {
        RATE_DATE_COLUMNS[contribution.basis]: sorted(set(contribution.rates_verified_on))
        for contribution in cost.contributions
        if contribution.basis in RATE_DATE_COLUMNS and contribution.rates_verified_on
    }
