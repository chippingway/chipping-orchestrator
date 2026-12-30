# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Classify how far a rebase's exemption transfer reached.

What each handoff stands for is in `docs/state-machine.md#pinned-state` ("Late
generation state").
"""
from __future__ import annotations

from enum import StrEnum


class _Handoff(StrEnum):
    """How far the exemption an interrupted rebase was carrying got."""

    NOTHING = "nothing"
    UNRECORDED = "unrecorded"
    OUTSTANDING = "outstanding"
    SETTLED = "settled"
    UNVOUCHED = "unvouched"


def _is_settled(authorization) -> bool:
    """Whether this record says the receipt behind its push has landed."""
    from orchestrator.workflow.late_split import (
        rewrite_values as _rewrite_values,
    )
    return authorization.phase == _rewrite_values.LateRewritePhase.PUBLISHED
