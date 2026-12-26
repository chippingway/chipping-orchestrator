# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Layering checks for the dashboard owners."""
from __future__ import annotations

import unittest

from tests.observability.observability_test_support import (
    _imported_orchestrator_modules,
    _run_import_probe,
)
from tests.support.import_probes import BACKEND_NAMES
from tests.support.package_owners import package_owners

_PACKAGE = "orchestrator.observability.dashboard"

_CSS_OWNER = "css"

_LAYOUT_OWNER = "layout"

_PALETTE_OWNER = "palette"

_TOKENS_OWNER = "tokens"

# Every owner, read off the directory so a new one is held to the checks
# below the day it lands.
_OWNERS = package_owners(_PACKAGE)

# The two owners that render a surface out of the tokens rather than declaring
# any: the Plotly defaults every figure is merged with, and the stylesheet the
# chrome around those figures is drawn by.
_RENDERED_SURFACES = (_CSS_OWNER, _LAYOUT_OWNER)

# What an owner here may reach: its siblings, plus the analytics owners named
# by the ones that touch a database. Each of those is one answer already
# decided elsewhere, so the owner that needs it names the owner that gives it
# rather than a facade in front of one: the extent a preset anchors at is a
# read's answer, whether there is a database to read at all is one knob's, the
# socket a read runs on is the connection cache's, the exception a failed read
# arrives as is the connection owner's, the two unfiltered reads a page opens
# with are the raw read family's, the seven a headline or lifecycle section is
# drawn from are the rollup, breakdown, and raw families' -- with the ordering
# one of them asks for spelled by the issue-summary owner that reads it -- the
# six a comparison panel is drawn from are the rollup and breakdown families',
# the compaction total is the breakdown family's, typed against the class its
# own query owner answers with,
# the three a skill panel is drawn from are the skill family's, and the totals
# a banner is raised over and a spend is worded from -- and the window totals a tile
# reports, the pair of windows the strip beneath it is reduced from, the issue
# rows a table is ranked from, the cohort rows the trigger-rate panel beneath it
# reports, the adoption cells and the matrix cells each table's declaration
# reads and draws -- and the panel owner
# above all three of those tables is handed a window's worth of each -- the
# per-backend and per-cost-source rows the two card owners weigh and size, and
# the run rows the listing under all of them is projected from -- are the rows
# those reads hand back, and the trace under that listing names the raw family
# for the per-issue read it is the only page caller of.
# The two cost-comparison panels are handed four of
# those row families for the same reason and issue no read of their own: each
# is what the section it draws is typed against, and what it draws that section
# with -- a header, a ranking, a table, a card, a bar, a figure -- is the
# sibling owner that already decided it, down to the toolbar every figure is
# configured by.
# The page-state owner names two of those result
# families for the same reason without issuing a read of its own: the extent a
# page opened on and the window totals a comparison panel reports are what the
# shapes it threads are typed against, and the owner holding the two states a
# page leaves through with the line it ends on names the same pair, since the
# banner an un-ingested database is answered with and the footer a drawn page
# closes on are typed
# against those two readings. That owner is also the one place a sibling render
# is called rather than a shape: an empty window hands the page on to the trace
# at the foot of it, which is scoped by an issue rather than by the cache key
# the reads it skipped share. The owner at the top of the page names no result
# family at all, because what a run is narrowed by is decided out of the
# selections an operator made rather than out of anything read back: its whole
# reach is six siblings -- the bar the days are picked in and the window that
# bar resolves to, the normalization and default offset a selection is read
# through, the knob deciding how the load is issued and the plan staging it,
# and the shapes all of it is threaded on as. The panel below those two is typed
# against the shapes rather than the rows, so the page state is the only
# vocabulary it names, while the grid beneath it is back to the rows and names
# the activity family for the weekday-by-hour points it draws. The owner
# drawing the chrome between the two waves names one result family without
# issuing a read either -- the window aggregate its banner, filter line, Cost
# details section, strip, and failure banner are all reduced from, the section
# naming the cohort and cost-source rows it states -- while the two that only order
# the panels beneath name no
# result family at all, since every row they hand on arrived with the load:
# their whole reach is the panels themselves plus the shapes those are typed
# against, and the second of the two names the first because one call has to
# draw the page's whole order. One sibling is a
# package rather than a
# module: the four owners that draw a figure inside a card name the chart
# families that build it -- the hero card one, the paired lifecycle bars two,
# the repository ranking beside the run-health tiles two more, and that grid
# one --
# since a panel is the card and the figure together and a handle passed in
# would let them be assembled from different families, which for a pairing
# pinned to one shared height is two panels measured apart.
_PERMITTED_PREFIXES = ("orchestrator.observability", "orchestrator._package")

# The driver the reads behind these windows are issued over. Nothing here
# dials anything, so a caller that only resolves a preset, hashes a filter set,
# or reads a color must not pay for it -- nor be unable to do any of the three
# on a machine with no Postgres client installed.
_DRIVER_PROBE = """
import sys
import {module}
driver = [name for name in sys.modules if name.split('.')[0] == 'psycopg']
sys.exit(', '.join(driver) if driver else 0)
"""


def _qualified(owner: str) -> str:
    return f"{_PACKAGE}.{owner}"


class LayeringTest(unittest.TestCase):
    """The owners reach only siblings, nothing dials, and each rendered
    surface is built from the tokens rather than restating them.
    """

    def test_no_owner_reaches_outside_the_package(self) -> None:
        # The agent backend names come with the usage parsers that dispatch by
        # them, from an owner that imports nothing.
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

    def test_no_owner_plants_the_driver(self) -> None:
        for owner in _OWNERS:
            completed = _run_import_probe(
                _DRIVER_PROBE.format(module=_qualified(owner)),
            )
            with self.subTest(owner=owner):
                self.assertEqual(
                    completed.returncode, 0, msg=completed.stderr,
                )

    def test_a_rendered_surface_names_the_tokens(self) -> None:
        # A CSS variable and a figure's gridline are the same value seen twice,
        # so both surfaces have to read it off the owners that hold it: a hue
        # or a radius restated in either place is a page whose chrome and
        # charts drift apart on the next edit.
        for owner in _RENDERED_SURFACES:
            planted = _imported_orchestrator_modules(_qualified(owner))
            for token_owner in (_PALETTE_OWNER, _TOKENS_OWNER):
                with self.subTest(owner=owner, token_owner=token_owner):
                    self.assertIn(_qualified(token_owner), planted)


if __name__ == "__main__":
    unittest.main()
