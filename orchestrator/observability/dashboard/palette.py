# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The colors the analytics page and the charts inside it share.

The categorical maps pin a dimension value to a hue: an event
kind, a workflow stage, a cost source, a token type, a backend, an agent role,
a review round. A map rather than a per-chart choice is what keeps a value the
same color on every panel and across sessions, so an operator reading two
panels side by side is reading one legend. A value no map covers falls through
to `color_for` and the ordered `CATEGORICAL_PALETTE` behind it.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import MappingProxyType

# Page chrome, straight off the mock's `:root` block: a cool gray page with
# white cards, and three ink tints the label, the value, and the caption on a
# card are separated by.
BACKGROUND = "#f4f5f8"
CARD_BG = "#ffffff"
SURFACE = "#f0f1f6"        # mock --chip-bg
TEXT = "#1c2030"           # mock --ink
MUTED_TEXT = "#565d72"     # mock --ink-2
MUTED_TEXT_SOFT = "#8a90a3"  # mock --ink-3
GRID = "#eef0f5"           # mock --grid
BORDER = "#e6e8ef"         # mock --border

# Brand / semantic colors used by KPI deltas and insight banners.
_INDIGO = "#5b6cf0"
_ORANGE = "#e0913a"
_RED = "#d9534a"
ACCENT = "#5b54e0"
PRIMARY = ACCENT
SECONDARY = "#8b5cf6"
SUCCESS = "#2f9e6b"        # mock --pos
WARNING = _ORANGE
DANGER = _RED               # mock --neg
NEUTRAL = "#6b7280"
INK = TEXT

# Token-type segments for the hero spend & token usage chart. The three hues
# are tuned to read against the cool gray page background.
TOKEN_TYPE_COLORS: Mapping[str, str] = MappingProxyType({
    "Input": _INDIGO,
    "Output": _ORANGE,
    "Cache": "#1aa39a",
})

# Agent backends. Keys match the strings the tracked-run accounting writes to
# `backend`. `unknown` covers NULL rows from the read model.
BACKEND_COLORS: Mapping[str, str] = MappingProxyType({
    "claude": ACCENT,
    "codex": _ORANGE,
    "unknown": NEUTRAL,
})

# Agent roles used by the review-cycle cost split. Keys match the `agent_role`
# a tracked run is recorded under.
AGENT_ROLE_COLORS: Mapping[str, str] = MappingProxyType({
    "developer": ACCENT,
    "reviewer": _ORANGE,
})

REVIEW_ROUND_COLORS: Mapping[str, str] = MappingProxyType({
    "0": _INDIGO,
    "1": "#e8a13a",
    "2": "#e07a3a",
    "3": "#dd6a3c",
    "4": _RED,
    "5": "#c33f37",
    "3-5": _RED,
    "6+": "#a8201e",
    "unknown": NEUTRAL,
})

# Fallback palette for dimensions without an explicit mapping. Order is significant:
# `color_for` indexes it by a value's place in its domain.
CATEGORICAL_PALETTE: tuple[str, ...] = (
    ACCENT,
    _INDIGO,
    _ORANGE,
    "#1aa39a",
    "#8b5cf6",
    _RED,
    "#d98a3a",
    "#6b7a99",
    "#0ea5e9",
    "#65a30d",
)

# Analytics event kinds written by the recording owners' `append_record`.
EVENT_COLORS: Mapping[str, str] = MappingProxyType({
    "stage_enter": ACCENT,
    "stage_evaluation": NEUTRAL,
    "agent_exit": SUCCESS,
})

# Workflow stages, each by the bare name `workflow.state.stage_name` gives its label.
STAGE_COLORS: Mapping[str, str] = MappingProxyType({
    "decomposing": "#8b5cf6",
    "blocked": NEUTRAL,
    "ready": _INDIGO,
    "umbrella": SECONDARY,
    "implementing": _INDIGO,
    "validating": _ORANGE,
    "documenting": "#1aa39a",
    "in_review": "#7c3aed",
    "fixing": _RED,
    "resolving_conflict": "#d98a3a",
    "question": "#6b7a99",
    "discussion": "#0ea5e9",
    "done": SUCCESS,
    "rejected": NEUTRAL,
})

# `cost_source` values from `observability/usage/metrics.py`'s `UsageMetrics`.
COST_SOURCE_COLORS: Mapping[str, str] = MappingProxyType({
    "reported": SUCCESS,
    "estimated": WARNING,
    "unknown-price": DANGER,
    "unknown": NEUTRAL,
    "no-usage": NEUTRAL,
})


def color_for(
    key: str,
    domain: Sequence[str] | None = None,
    *,
    explicit: Mapping[str, str] | None = None,
) -> str:
    """Resolve `key` to a hex color string.

    Lookup order:

    1. `explicit` (caller-supplied override, typically one of the
       module-level palettes such as `STAGE_COLORS`).
    2. The entry of `CATEGORICAL_PALETTE` at `key`'s place in `domain`,
       wrapping past the palette's length.
    3. A hash of `key`, stable only within one process: Python salts string
       hashes, so a color that has to match across processes needs `domain`.
    """
    if explicit is not None and key in explicit:
        return explicit[key]
    if domain is not None:
        try:
            idx = list(domain).index(key)
        except ValueError:
            idx = None
        if idx is not None:
            return CATEGORICAL_PALETTE[idx % len(CATEGORICAL_PALETTE)]
    return CATEGORICAL_PALETTE[hash(key) % len(CATEGORICAL_PALETTE)]
