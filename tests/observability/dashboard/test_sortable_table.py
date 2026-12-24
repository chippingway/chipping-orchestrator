# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The table an operator reorders by clicking a heading.

The cases name what the shared table decides for every declaration: what a
page URL is read back as -- including the stale and half-written ones a shared
link can arrive as, and the selection a neighbouring table wrote into the same
URL -- what a heading offers on a click and the single arrow the active one
carries, the order the rows reach the table in, and what a window with no row
renders instead. A sort control that opened a second tab is here too, because
the filters the table was narrowed by live in the page it would leave behind.

Each case runs over both declared tables, with each table's class and
parameter names spelled out rather than read off its declaration: a sort an
operator bookmarked names those parameters and the page's stylesheet selects
on that class, so a rename has to fail here rather than pass against whatever
the declaration now holds.
"""

from __future__ import annotations

import unittest
from collections.abc import Callable
from dataclasses import dataclass

from orchestrator.observability.dashboard import sortable_table
from orchestrator.observability.dashboard.skill_adoption import (
    SKILL_ADOPTION_TABLE,
)
from orchestrator.observability.dashboard.skill_matrix import (
    SKILL_MATRIX_TABLE,
)
from tests.observability.dashboard import (
    skill_adoption_test_support as adopt,
    skill_matrix_test_support as matrix,
)

_ASCENDING = "asc"

_DESCENDING = "desc"

_SORT_KEY_REPO = "repo"

_UNKNOWN_COLUMN = "bogus"

_DEFAULT_ORDER = (None, False)

_SAME_TAB = 'target="_self"'

_TABLE_OPENING = "<table"

_ESCAPED_APOSTROPHE = "&#x27;"

_TRACK_SKILL_TRIGGERS = "TRACK_SKILL_TRIGGERS"

_SLICE_MESSAGE = "No <user>-level skill was recorded in this window."

_ESCAPED_SLICE_MESSAGE = (
    "No &lt;user&gt;-level skill was recorded in this window."
)


@dataclass(frozen=True)
class _TableCase:
    """One declared table, with the spellings a page and a link read it by."""

    table: sortable_table.SortableTable
    css_class: str
    sort_param: str
    dir_param: str
    other_sort_param: str
    count_key: str
    # Rows of repo B at the shared count, then of repo A at a busier one.
    quiet_then_busy: Callable[[], list[object]]
    # Two rows of repo A that read equal on the default order, then one of B.
    tied_then_later: Callable[[], list[object]]
    cell_fragment: Callable[[str], str]


_ADOPTION = _TableCase(
    table=SKILL_ADOPTION_TABLE,
    css_class="orch-skilladopt",
    sort_param="adopt_sort",
    dir_param="adopt_dir",
    other_sort_param="mtx_sort",
    count_key="sessions",
    quiet_then_busy=lambda: adopt.cells(
        adopt.CellCase(repo=adopt.REPO_B), adopt.CellCase(sessions=9),
    ),
    tied_then_later=lambda: adopt.cells(
        adopt.CellCase(skill=adopt.SKILL_BETA),
        adopt.CellCase(skill=adopt.SKILL_GAMMA),
        adopt.CellCase(repo=adopt.REPO_B),
    ),
    cell_fragment=adopt.cell_fragment,
)

_MATRIX = _TableCase(
    table=SKILL_MATRIX_TABLE,
    css_class="orch-skillmatrix",
    sort_param="mtx_sort",
    dir_param="mtx_dir",
    other_sort_param="adopt_sort",
    count_key="runs",
    quiet_then_busy=lambda: matrix.cells(
        matrix.CellCase(repo=matrix.REPO_B), matrix.CellCase(runs=9),
    ),
    tied_then_later=lambda: matrix.cells(
        matrix.CellCase(skill=matrix.SKILL_BETA),
        matrix.CellCase(skill=matrix.SKILL_GAMMA),
        matrix.CellCase(repo=matrix.REPO_B),
    ),
    cell_fragment=matrix.cell_fragment,
)

_TABLES = (_ADOPTION, _MATRIX)

# The repositories `quiet_then_busy` names, which both support modules spell
# the same way, in the order a click on its count column draws them each way.
_CLICKED_ORDERS = (
    (False, (adopt.REPO_B, adopt.REPO_A)),
    (True, (adopt.REPO_A, adopt.REPO_B)),
)


def _link(case: _TableCase, column_key: str, direction: str) -> str:
    """The selection a click on `column_key` writes into the page URL."""
    return (
        f'href="?{case.sort_param}={column_key}'
        f'&{case.dir_param}={direction}"'
    )


def _arrow_span(case: _TableCase) -> str:
    """The opening of the indicator only the active heading carries."""
    return f'<span class="{case.css_class}-sort">'


class ParseSortTest(unittest.TestCase):
    """What one page URL is read back as."""

    def test_a_column_without_desc_reads_ascending(self) -> None:
        # A link naming `desc` is read back for every heading below.
        for case in _TABLES:
            for query_params in (
                {case.sort_param: case.count_key},
                {case.sort_param: case.count_key, case.dir_param: _ASCENDING},
            ):
                with self.subTest(table=case.css_class, params=query_params):
                    self.assertEqual(
                        sortable_table.parse_sort(case.table, query_params),
                        (case.count_key, False),
                    )
            with self.subTest(table=case.css_class, by_name=True):
                self.assertEqual(
                    sortable_table.parse_sort(
                        table=case.table,
                        query_params={case.sort_param: case.count_key},
                    ),
                    (case.count_key, False),
                )

    def test_every_heading_reads_back_as_its_column(self) -> None:
        # A heading offering a sort the parse cannot read back is a click that
        # reopens the table in its default order. The column set each
        # declaration offers is pinned literally in its own suite.
        for case in _TABLES:
            for column in case.table.columns:
                query_params = {
                    case.sort_param: column.key, case.dir_param: _DESCENDING,
                }
                with self.subTest(table=case.css_class, column=column.key):
                    self.assertEqual(
                        sortable_table.parse_sort(case.table, query_params),
                        (column.key, True),
                    )

    def test_an_unreadable_link_opens_default(self) -> None:
        # A link written against a column the declaration no longer offers, a
        # direction with no column beside it, and the selection the other
        # table on the page wrote are all pages an operator opened to read
        # this table in its default order rather than a raise.
        for case in _TABLES:
            for query_params in (
                {},
                {case.sort_param: _UNKNOWN_COLUMN, case.dir_param: _DESCENDING},
                {case.dir_param: _DESCENDING},
                {case.other_sort_param: _SORT_KEY_REPO},
            ):
                with self.subTest(table=case.css_class, params=query_params):
                    self.assertEqual(
                        sortable_table.parse_sort(case.table, query_params),
                        _DEFAULT_ORDER,
                    )


class HeaderHtmlTest(unittest.TestCase):
    """What the header row offers, and what it says about the current order."""

    def test_an_untouched_row_stays_in_page_unmarked(self) -> None:
        for case in _TABLES:
            markup = sortable_table.header_html(case.table, None, False)
            with self.subTest(table=case.css_class):
                self.assertEqual(
                    markup.count(_SAME_TAB), len(case.table.columns),
                )
                self.assertNotIn(_arrow_span(case), markup)

    def test_only_the_active_column_carries_an_arrow(self) -> None:
        for case in _TABLES:
            markup = sortable_table.header_html(
                case.table, case.count_key, True,
            )
            with self.subTest(table=case.css_class):
                self.assertEqual(markup.count(_arrow_span(case)), 1)

    def test_the_active_column_shows_and_reverses(self) -> None:
        for case in _TABLES:
            descending = sortable_table.header_html(
                case.table, case.count_key, True,
            )
            ascending = sortable_table.header_html(
                case.table, _SORT_KEY_REPO, False,
            )
            with self.subTest(table=case.css_class):
                self.assertIn(f"{_arrow_span(case)}▼</span>", descending)
                self.assertIn(
                    _link(case, case.count_key, _ASCENDING), descending,
                )
                self.assertIn(f"{_arrow_span(case)}▲</span>", ascending)
                self.assertIn(
                    _link(case, _SORT_KEY_REPO, _DESCENDING), ascending,
                )


class SortedRowsTest(unittest.TestCase):
    """The order the rows are handed to the table in."""

    def test_an_unoffered_key_keeps_the_read_order(self) -> None:
        for case in _TABLES:
            rows = case.quiet_then_busy()
            with self.subTest(table=case.css_class):
                self.assertEqual(
                    sortable_table.sorted_rows(
                        case.table, rows, _UNKNOWN_COLUMN, True,
                    ),
                    rows,
                )

    def test_no_key_opens_on_the_default_keeping_ties(self) -> None:
        # Rows the default reads as equal stay in the order the read ranked
        # them, whichever way round that was.
        for case in _TABLES:
            first, second, later = case.tied_then_later()
            for tied in ((first, second), (second, first)):
                with self.subTest(table=case.css_class, tied=tied):
                    self.assertEqual(
                        sortable_table.sorted_rows(
                            case.table, [later, *tied], None, True,
                        ),
                        [*tied, later],
                    )


class TableHtmlTest(unittest.TestCase):
    """What one table renders to."""

    def test_a_window_with_no_row_renders_the_notice(self) -> None:
        for case in _TABLES:
            notice = sortable_table.table_html(case.table, [])
            with self.subTest(table=case.css_class):
                self.assertIn(f'<div class="{case.css_class}-empty"', notice)
                self.assertNotIn(_TABLE_OPENING, notice)
                self.assertIn(_ESCAPED_APOSTROPHE, notice)

    def test_a_slice_names_its_own_notice(self) -> None:
        # A slice the window simply has none of is no evidence about the
        # switch, so the table's own switch-naming notice gives way to it.
        for case in _TABLES:
            notice = sortable_table.table_html(
                case.table, (), empty_message=_SLICE_MESSAGE,
            )
            with self.subTest(table=case.css_class):
                self.assertIn(_ESCAPED_SLICE_MESSAGE, notice)
                self.assertNotIn(_TRACK_SKILL_TRIGGERS, notice)

    def test_the_rules_are_scoped_to_the_table(self) -> None:
        # The quiet tone, the first column's weight, the heading link, and its
        # arrow are each drawn under the declaring table's own class, so the
        # tables beside it keep theirs.
        for case in _TABLES:
            markup = sortable_table.table_html(
                case.table, case.quiet_then_busy(),
            )
            css = case.css_class
            with self.subTest(table=css):
                self.assertIn(f'<table class="{css}">', markup)
                self.assertIn(f".{css} td.strong ", markup)
                self.assertIn(f".{css}-zero ", markup)
                self.assertIn(f".{css} thead th a.{css}-h ", markup)
                self.assertIn(f".{css}-sort ", markup)

    def test_a_clicked_column_reorders_the_rows(self) -> None:
        for case in _TABLES:
            for descending, repos in _CLICKED_ORDERS:
                markup = sortable_table.table_html(
                    case.table,
                    case.quiet_then_busy(),
                    sort_key=case.count_key,
                    descending=descending,
                )
                positions = [
                    markup.index(case.cell_fragment(repo)) for repo in repos
                ]
                with self.subTest(table=case.css_class, descending=descending):
                    self.assertEqual(positions, sorted(positions))


if __name__ == "__main__":
    unittest.main()
