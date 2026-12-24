# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Inventory, surface, and layering checks for the chart owners."""
from __future__ import annotations

import unittest
from importlib import import_module
from types import MappingProxyType

from tests.observability.observability_test_support import (
    _imported_orchestrator_modules,
    _run_import_probe,
)

_DASHBOARD = "orchestrator.observability.dashboard"

from tests.support.import_probes import BACKEND_NAMES
from tests.support.package_owners import package_owners

_PACKAGE = f"{_DASHBOARD}.charts"

_COST_LAYOUT_OWNER = "cost_layout"

_COST_RANKING_OWNER = "cost_horizontal"

_COST_REPO_OWNER = "cost_repo"

_COST_REVIEW_OWNER = "cost_review"

_COST_STAGE_OWNER = "cost_stage"

_HEATMAP_OWNER = "heatmap"

_PRIMITIVES_OWNER = "primitives"

_THROUGHPUT_OWNER = "throughput"

_USAGE_OWNER = "usage"

_USAGE_AXIS_OWNER = "usage_axis"

_USAGE_BANDS_OWNER = "usage_bands"

_USAGE_OVERLAYS_OWNER = "usage_overlays"

_USAGE_SERIES_OWNER = "usage_series"

_USAGE_TRACES_OWNER = "usage_traces"

# Every owner, read off the directory so a new one is held to the checks
# below the day it lands.
_OWNERS = package_owners(_PACKAGE)

# What each owner answers for, declared rather than discovered so a second way
# to say "nothing matches this window", label a bar, frame and size the panel
# it sits in, describe the segments a token-share split is stacked into, rank
# a window's spend, name the repository one of those bars stands for, split a
# stage's stated spend by token share, split a review round's the same way
# across its two roles, bucket a token volume into
# a weekday cell, lay a window's rows over its calendar, count a day of usage
# or the per-backend read of it, fold its cost, scale the axis it is drawn
# against, stack it, mark it a
# subtotal or overlay its spend, or assemble the figure it is read off is a
# deliberate edit rather than a place two chart families could disagree. The
# two bar-sizing constants, the legend line and band padding, the panel
# margin, the token-share segment names,
# the empty-ranking height, the pinned call signature, the cache-shading factor
# and its hex base, the
# review-round labels, order, and row heights, the heatmap's weekday labels,
# hour span, and subtotal note, the strip's pinned height, the band names, the
# per-day table's alias, the overlay's filled-marker completeness and the words
# an unread day's cost reads as, and the usage grid-step and height constants
# are all invisible here because the check
# reads `__module__`, which only a class or a function carries.
_SURFACES = MappingProxyType({
    _COST_LAYOUT_OWNER: (
        "CostBarTrace",
        "HorizontalCostLayout",
        "TokenShareBars",
        "apply_horizontal_cost_layout",
        "cost_bar_trace",
        "token_share_traces",
    ),
    _COST_RANKING_OWNER: (
        "HorizontalBarRequest",
        "HorizontalBars",
        "RankedCost",
        "cost_horizontal_bars",
        "cost_item_sort_key",
        "horizontal_bars_data",
    ),
    _COST_REPO_OWNER: (
        "cost_by_repo",
        "repo_short_name",
    ),
    _COST_REVIEW_OWNER: (
        "ReviewCostBars",
        "cost_by_review_round",
        "review_cost_bars",
        "review_cost_layout",
        "review_cost_traces",
        "review_panel_height",
        "role_cost_bars",
    ),
    _COST_STAGE_OWNER: (
        "StageCostBars",
        "cost_by_stage",
        "lighten_hex",
        "stage_cost_bars",
        "stage_cost_layout",
        "stage_cost_sort_key",
        "stage_panel_height",
    ),
    _HEATMAP_OWNER: (
        "heatmap_hover_notes",
        "heatmap_layout",
        "heatmap_matrix",
        "hour_weekday_heatmap",
        "unknown_total_note",
        "valid_heatmap_point",
    ),
    _PRIMITIVES_OWNER: (
        "empty_figure",
        "horizontal_panel_height",
        "legend_band_height",
        "monospace_textfont",
        "stacked_legend",
        "two_line_y_ticks",
    ),
    _THROUGHPUT_OWNER: (
        "ThroughputSeries",
        "calendar_days",
        "done_per_day_bars",
        "throughput_series",
    ),
    _USAGE_OWNER: (
        "backend_per_day",
        "usage_over_time",
    ),
    _USAGE_AXIS_OWNER: (
        "nice_axis_max",
        "usage_axis_ranges",
        "usage_layout",
    ),
    _USAGE_BANDS_OWNER: (
        "BackendDailyTokens",
        "daily_cost_cohorts",
        "daily_token_total",
        "empty_token_bucket",
        "plotted_spend",
        "roll_up_time_series",
        "series_unknown_runs",
    ),
    _USAGE_OVERLAYS_OWNER: (
        "add_unknown_totals_trace",
        "add_unstated_cost_trace",
        "add_usage_cost_trace",
    ),
    _USAGE_SERIES_OWNER: (
        "UsageAxisRanges",
        "UsageChartData",
        "backend_names",
        "date_axis",
        "ensure_backend_days",
        "usage_stack_totals",
    ),
    _USAGE_TRACES_OWNER: (
        "add_backend_usage_traces",
        "add_token_stack_trace",
        "add_token_type_usage_traces",
        "add_usage_stack_traces",
        "prepare_usage_data",
    ),
})

# What an owner here may reach: the theme owners a figure is drawn with, which
# is one package up, the read models whose rows it is drawn from, which are
# under the analytics query owners, and the root package every import plants on
# its way in -- with the agent backend names the usage parsers behind those
# rows dispatch by. A color, a font stack, the layout every figure is merged
# with, and the shape of a row are answers already decided there, so a builder
# names those owners rather than restating a hue, a margin, or a field of its
# own.
_PERMITTED_PREFIXES = ("orchestrator.observability", "orchestrator._package")

# Plotly ships in the optional `dashboard` dependency group, so a figure is
# built with an import inside the call rather than at module scope. Both the
# package a page reaches these builders through and the owner behind it have to
# stay importable in the default install, which carries neither Plotly nor
# Streamlit -- the tree-wide sweep in `tests/repository/test_clean_imports.py`
# proves the import is refused there, and this probe proves it is not paid for
# in an install that does have the package.
_PLOTLY_PROBE = """
import sys
import {module}
loaded = [name for name in sys.modules if name.split('.')[0] == 'plotly']
sys.exit(', '.join(loaded) if loaded else 0)
"""


def _qualified(owner: str) -> str:
    return f"{_PACKAGE}.{owner}"


def _defined_here(owner: str) -> tuple[str, ...]:
    """Public names the owner defines, as opposed to ones it imported."""
    module = import_module(_qualified(owner))
    return tuple(sorted(
        name
        for name, member in module.__dict__.items()
        if not name.startswith("_")
        and getattr(member, "__module__", None) == module.__name__
    ))


class OwnerInventoryTest(unittest.TestCase):
    """Every owner on disk declares its surface."""

    def test_every_owner_on_disk_declares_a_surface(self) -> None:
        # `_SURFACES` declares each owner deliberately, so a new owner on disk
        # is an edit there and a removed one leaves no entry behind.
        self.assertEqual(tuple(sorted(_SURFACES)), _OWNERS)


class PublicSurfaceTest(unittest.TestCase):
    """Each owner answers for a narrow, declared surface."""

    def test_public_names_are_the_declared_ones(self) -> None:
        for owner, surface in _SURFACES.items():
            with self.subTest(owner=owner):
                self.assertEqual(_defined_here(owner), surface)

    def test_no_surface_is_declared_twice(self) -> None:
        # A name is reached on the owner that defines it, so no owner declares
        # a surface of its own; the tree-wide export check holds the marker
        # initializer above them.
        for owner in _OWNERS:
            with self.subTest(owner=owner):
                self.assertNotIn(
                    "__all__", import_module(_qualified(owner)).__dict__,
                )


class LayeringTest(unittest.TestCase):
    """The owners reach only the theme they draw with and the read models
    they are drawn from, and nothing here -- nor the package a page opens
    them through -- loads Plotly to be imported.
    """

    def test_no_owner_reaches_outside_observability(self) -> None:
        for owner in _OWNERS:
            planted = _imported_orchestrator_modules(_qualified(owner))
            for imported in planted:
                with self.subTest(owner=owner, imported=imported):
                    self.assertTrue(
                        imported.startswith(_PERMITTED_PREFIXES)
                        or imported == "orchestrator"
                        or imported in BACKEND_NAMES,
                        f"{owner} reaches {imported}",
                    )

    def test_no_import_here_loads_plotly(self) -> None:
        for module in (_DASHBOARD, _PACKAGE, *map(_qualified, _OWNERS)):
            completed = _run_import_probe(_PLOTLY_PROBE.format(module=module))
            with self.subTest(module=module):
                self.assertEqual(
                    completed.returncode, 0, msg=completed.stderr,
                )


if __name__ == "__main__":
    unittest.main()
