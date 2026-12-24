# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The invocation-level trigger matrix's declaration, and what one of its cells says.

The columns, the counts among them, the class, and the two query parameters are
spelled out here rather than read off the declaration, because each is a
contract with something that already exists: a sort an operator bookmarked or
pasted into a chat names `mtx_sort` and `mtx_dir` by those spellings, a column
dropped out of the middle of the set is one of those links quietly reopening
the matrix in its default order, a key declared a count changes which way a
first click on its heading orders, and the page's stylesheet selects on the
class. A case that derived its expectations from the declaration would stay
green through any of them, which is the one thing it must not do.

The orders a click can select are here as far as they are this matrix's own --
the case-insensitive names, the level that keeps one name's definitions apart,
and the repository-then-rate default, pinned as the key it sorts on as well as
through a rendered table, because it orders on two readings at once and a
table can agree with it for the wrong reason.

The cell cases lead with the cohort that reached for a skill on none of its
runs, because that cell is the reason the panel pairs a catalog with the
triggers at all: it is toned down rather than dropped, and its denominator is
not, since the cohort's own run total is what the zero is read against. Beside
it are the whole-point rate a busy cell reports, the source level that keeps
two definitions of one name apart, the label an empty category is bucketed
under, and the escaping every naming column arrives needing.
"""

from __future__ import annotations

import unittest
from typing import NamedTuple

from orchestrator.observability.dashboard import skill_matrix, sortable_table
from orchestrator.observability.dashboard.skill_trigger_table import UNKNOWN
from tests.observability.dashboard import skill_matrix_test_support as matrix

_TABLE = skill_matrix.SKILL_MATRIX_TABLE

_ASCENDING = "asc"

_DESCENDING = "desc"


class _Column(NamedTuple):
    """One column as an operator reads it and as a first click orders it."""

    key: str
    label: str
    right_aligned: bool
    first_click: str


# The eight columns in the order an operator reads them across. A first click
# on a count opens on its busiest row and on a name at the top of the alphabet.
_COLUMNS = (
    _Column("repo", "Repo", False, _ASCENDING),
    _Column("role", "Role", False, _ASCENDING),
    _Column("backend", "Backend", False, _ASCENDING),
    _Column("skill", "Skill", False, _ASCENDING),
    _Column("level", "Level", False, _ASCENDING),
    _Column("runs", "Runs", True, _DESCENDING),
    _Column("skill_runs", "Runs with skill", True, _DESCENDING),
    _Column("rate", "Trigger rate", True, _DESCENDING),
)

_NUMERIC_KEYS = frozenset(("runs", "skill_runs", "rate"))

_TABLE_CLASS = "orch-skillmatrix"

_SORT_PARAM = "mtx_sort"

_DIR_PARAM = "mtx_dir"

_SORT_KEY_REPO = "repo"

_SORT_KEY_LEVEL = "level"

# A repository the sink capitalized differently from its siblings, so an
# ordering is read off a name an operator sees as one repository.
_SHOUTED_REPO = "A/REPO"

# The rate the shared cell case carries: one of its four runs reached for the
# skill.
_CELL_RATE = 0.25

# Two cells of one repository whose rates differ, so the default order's second
# key is exercised alongside its first.
_HOT_SKILL_RUNS = 3

_QUIET_CELL = matrix.CellCase(skill_runs=0)

# Three of the shared cell's four runs reached for the skill, so the rounded
# rate is readable off the markup.
_BUSY_SKILL_RUNS = 3

_BUSY_RATE = ">75%<"

_MUTED_ZERO = '<span class="orch-skillmatrix-zero">0</span>'

_MUTED_ZERO_RATE = '<span class="orch-skillmatrix-zero">0%</span>'

_PLAIN_COHORT_TOTAL = '<td class="r">4</td>'

_NAME_WITH_MARKUP = "a/<r&>"

_ESCAPED_NAME = "a/&lt;r&amp;&gt;"

# Every naming column of a cell the sink recorded no categories for.
_NAMING_COLUMNS = 5


def _row(case: matrix.CellCase) -> str:
    """The row that cell is drawn as."""
    return skill_matrix.skill_matrix_row_html(matrix.cell(case))


class SkillMatrixDeclarationTest(unittest.TestCase):
    """The columns, class, URL, and notice the matrix is declared with."""

    def test_the_eight_columns_are_in_order(self) -> None:
        self.assertEqual(
            tuple(
                (column.key, column.label, column.right_aligned)
                for column in _TABLE.columns
            ),
            tuple(
                (column.key, column.label, column.right_aligned)
                for column in _COLUMNS
            ),
        )

    def test_the_class_and_parameters_are_named(self) -> None:
        self.assertEqual(
            (_TABLE.css_class, _TABLE.sort_param, _TABLE.dir_param),
            (_TABLE_CLASS, _SORT_PARAM, _DIR_PARAM),
        )

    def test_a_first_click_counts_down_names_up(self) -> None:
        markup = sortable_table.header_html(_TABLE, None, False)
        positions = [markup.index(f">{column.label}</a>") for column in _COLUMNS]
        self.assertEqual(positions, sorted(positions))
        for column in _COLUMNS:
            link = (
                f'href="?{_SORT_PARAM}={column.key}'
                f'&{_DIR_PARAM}={column.first_click}"'
            )
            with self.subTest(column=column.key):
                self.assertIn(link, markup)

    def test_the_counts_are_the_numeric_columns(self) -> None:
        self.assertEqual(_TABLE.numeric_keys, _NUMERIC_KEYS)

    def test_the_notice_names_the_switch(self) -> None:
        # A panel nobody turned tracking on for would otherwise read as a bug
        # on a page opened to find out what ran.
        self.assertIn(
            "TRACK_SKILL_TRIGGERS", sortable_table.table_html(_TABLE, []),
        )


class SkillMatrixOrderTest(unittest.TestCase):
    """The orders this matrix's own columns and default select."""

    def test_a_name_orders_case_insensitively(self) -> None:
        shouted, plain = matrix.cells(
            matrix.CellCase(repo=_SHOUTED_REPO),
            matrix.CellCase(repo=matrix.REPO_B),
        )
        self.assertEqual(
            sortable_table.sorted_rows(
                _TABLE, [plain, shouted], _SORT_KEY_REPO, False,
            ),
            [shouted, plain],
        )

    def test_the_level_orders_one_name_apart(self) -> None:
        # The only column that separates a repository's own definition from a
        # same-named one installed for the operator, so an ordering reading
        # the name instead would leave both where the read put them.
        user, project = matrix.cells(
            matrix.CellCase(level=matrix.LEVEL_USER),
            matrix.CellCase(level=matrix.LEVEL_PROJECT),
        )
        self.assertEqual(
            sortable_table.sorted_rows(
                _TABLE, [user, project], _SORT_KEY_LEVEL, False,
            ),
            [project, user],
        )

    def test_the_default_key_is_repo_up_rate_down(self) -> None:
        self.assertEqual(
            skill_matrix.skill_matrix_default_sort_key(
                matrix.cell(matrix.CellCase(repo=_SHOUTED_REPO)),
            ),
            (_SHOUTED_REPO.lower(), -_CELL_RATE),
        )

    def test_an_unsorted_matrix_opens_on_the_default(self) -> None:
        # Repository ascending, then trigger rate descending inside it, so the
        # skills a repository's runs actually reached for lead its rows.
        markup = matrix.rendered(
            matrix.CellCase(repo=matrix.REPO_B),
            matrix.CellCase(skill=matrix.SKILL_BETA),
            matrix.CellCase(skill=matrix.SKILL_GAMMA, skill_runs=_HOT_SKILL_RUNS),
        )
        self.assertLess(
            markup.index(matrix.cell_fragment(matrix.SKILL_GAMMA)),
            markup.index(matrix.cell_fragment(matrix.SKILL_BETA)),
        )
        self.assertLess(
            markup.index(matrix.cell_fragment(matrix.REPO_A)),
            markup.index(matrix.cell_fragment(matrix.REPO_B)),
        )


class SkillMatrixQuietCellTest(unittest.TestCase):
    """The offered-but-never-triggered cell the panel exists to report."""

    def test_the_zero_is_toned_and_the_total_is_not(self) -> None:
        # The count and the rate carry the finding, while the cohort total is
        # the denominator that zero is read against rather than part of it --
        # toning that one too would report the cohort itself as quiet.
        markup = _row(_QUIET_CELL)

        self.assertIn(_MUTED_ZERO, markup)
        self.assertIn(_MUTED_ZERO_RATE, markup)
        self.assertIn(_PLAIN_COHORT_TOTAL, markup)


class SkillMatrixCellReadingsTest(unittest.TestCase):
    """What a cell that did trigger reports, and how it is labelled."""

    def test_a_rate_is_reported_in_whole_points(self) -> None:
        self.assertIn(
            _BUSY_RATE, _row(matrix.CellCase(skill_runs=_BUSY_SKILL_RUNS)),
        )

    def test_the_source_level_is_its_own_column(self) -> None:
        # A repository's own definition and a same-named one installed for
        # the operator are two rows, so a row that dropped the level would
        # report them as one another's duplicate.
        self.assertIn(
            matrix.cell_fragment(matrix.LEVEL_USER),
            _row(matrix.CellCase(level=matrix.LEVEL_USER)),
        )

    def test_an_empty_category_reads_unknown(self) -> None:
        markup = _row(
            matrix.CellCase(repo="", skill="", role="", backend="", level=""),
        )
        self.assertEqual(
            markup.count(matrix.cell_fragment(UNKNOWN)), _NAMING_COLUMNS,
        )

    def test_every_naming_column_is_escaped(self) -> None:
        markup = _row(
            matrix.CellCase(
                repo=_NAME_WITH_MARKUP,
                skill=_NAME_WITH_MARKUP,
                role=_NAME_WITH_MARKUP,
                backend=_NAME_WITH_MARKUP,
                level=_NAME_WITH_MARKUP,
            ),
        )
        self.assertEqual(markup.count(_ESCAPED_NAME), _NAMING_COLUMNS)
        self.assertNotIn(_NAME_WITH_MARKUP, markup)


if __name__ == "__main__":
    unittest.main()
