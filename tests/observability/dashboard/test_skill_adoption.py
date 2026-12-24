# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The per-session adoption table's declaration, and what one of its cells says.

The columns, the counts among them, the class, and the two query parameters are
spelled out here rather than read off the declaration, because each is a
contract with something that already exists: a sort an operator bookmarked or
pasted into a chat names `adopt_sort` and `adopt_dir` by those spellings, a
column dropped out of the middle of the set is one of those links quietly
reopening the table in its default order, a key declared a count changes which
way a first click on its heading orders, and the page's stylesheet selects on
the class. A case that derived its expectations from the declaration would stay
green through any of them, which is the one thing it must not do.

The orders a click can select are here as far as they are this table's own --
the case-insensitive names, the level that keeps one name's definitions apart,
and the repository-then-rate default, pinned as the key it sorts on as well as
through a rendered table, because it orders on two readings at once and a
table can agree with it for the wrong reason.

The cell cases lead with the two ways a cell can be quiet, because keeping them
apart is the reason the panel counts sessions rather than runs: a skill nobody
was offered has no denominator and reports an undefined rate, while one that
was offered and loaded by nobody reports a real zero -- the offered-but-ignored
finding the panel exists to surface. Beside them are the whole-point rate a
busy cell reports, the two diagnostics that are counted apart so neither can be
read as adoption, the source level that keeps two definitions of one name
apart, the label an empty category is bucketed under, and the escaping every
naming column arrives needing.
"""

from __future__ import annotations

import unittest
from typing import NamedTuple

from orchestrator.observability.dashboard import skill_adoption, sortable_table
from orchestrator.observability.dashboard.skill_trigger_table import UNKNOWN
from tests.observability.dashboard import skill_adoption_test_support as adopt

_TABLE = skill_adoption.SKILL_ADOPTION_TABLE

_ASCENDING = "asc"

_DESCENDING = "desc"


class _Column(NamedTuple):
    """One column as an operator reads it and as a first click orders it."""

    key: str
    label: str
    right_aligned: bool
    first_click: str


# The ten columns in the order an operator reads them across. A first click on
# a count opens on its busiest row and on a name at the top of the alphabet,
# and the two diagnostics are counts like the session pair and the rate between
# them, so a first click on either opens on its busiest rows.
_COLUMNS = (
    _Column("repo", "Repo", False, _ASCENDING),
    _Column("role", "Role", False, _ASCENDING),
    _Column("backend", "Backend", False, _ASCENDING),
    _Column("skill", "Skill", False, _ASCENDING),
    _Column("level", "Level", False, _ASCENDING),
    _Column("sessions", "Sessions", True, _DESCENDING),
    _Column("adopted", "Sessions using skill", True, _DESCENDING),
    _Column("rate", "Adoption rate", True, _DESCENDING),
    _Column("loads", "Invocation loads", True, _DESCENDING),
    _Column("incidental", "Incidental references", True, _DESCENDING),
)

_NUMERIC_KEYS = frozenset(
    ("sessions", "adopted", "rate", "loads", "incidental"),
)

_TABLE_CLASS = "orch-skilladopt"

_SORT_PARAM = "adopt_sort"

_DIR_PARAM = "adopt_dir"

_SORT_KEY_REPO = "repo"

_SORT_KEY_LEVEL = "level"

# A repository the sink capitalized differently from its siblings, so an
# ordering is read off a name an operator sees as one repository.
_SHOUTED_REPO = "A/REPO"

# The rate the shared cell case carries: the skill was available to four
# sessions and loaded in one.
_CELL_RATE = 0.25

# Two cells of one repository whose rates differ, so the default order's second
# key is exercised alongside its first.
_HOT_ADOPTED = 3

# Nobody was offered the skill, so the cell exists only for its diagnostics.
_UNOFFERED_CELL = adopt.CellCase(sessions=0, adopted=0, incidental=1)

# The skill was offered to every session and loaded by none of them.
_IGNORED_CELL = adopt.CellCase(adopted=0)

# Three of the shared cell's four sessions loaded the skill, so the rounded
# rate is readable off the markup.
_ADOPTED_SESSIONS = 3

_BUSY_RATE = ">75%<"

_MUTED_ZERO = '<span class="orch-skilladopt-zero">0</span>'

_MUTED_ZERO_RATE = '<span class="orch-skilladopt-zero">0%</span>'

_MUTED_UNDEFINED_RATE = '<span class="orch-skilladopt-zero">—</span>'

_PLAIN_SESSION_TOTAL = '<td class="r">4</td>'

_PLAIN_ONE = '<td class="r">1</td>'

_NAME_WITH_MARKUP = "a/<r&>"

_ESCAPED_NAME = "a/&lt;r&amp;&gt;"

# Every naming column of a cell the sink recorded no categories for.
_NAMING_COLUMNS = 5


def _row(case: adopt.CellCase) -> str:
    """The row that cell is drawn as."""
    return skill_adoption.skill_adoption_row_html(adopt.cell(case))


class SkillAdoptionDeclarationTest(unittest.TestCase):
    """The columns, class, URL, and notice the table is declared with."""

    def test_the_ten_columns_are_in_order(self) -> None:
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
        # The two diagnostics are counts like the session pair and the rate
        # between them, so a first click on either opens on its busiest rows.
        self.assertEqual(_TABLE.numeric_keys, _NUMERIC_KEYS)

    def test_the_notice_names_the_switch(self) -> None:
        # A panel nobody turned tracking on for would otherwise read as a bug
        # on a page opened to find out which skills were used.
        self.assertIn(
            "TRACK_SKILL_TRIGGERS", sortable_table.table_html(_TABLE, []),
        )


class SkillAdoptionOrderTest(unittest.TestCase):
    """The orders this table's own columns and default select."""

    def test_a_name_orders_case_insensitively(self) -> None:
        shouted, plain = adopt.cells(
            adopt.CellCase(repo=_SHOUTED_REPO), adopt.CellCase(repo=adopt.REPO_B),
        )
        self.assertEqual(
            sortable_table.sorted_rows(
                _TABLE, [plain, shouted], _SORT_KEY_REPO, False,
            ),
            [shouted, plain],
        )

    def test_the_level_orders_one_name_apart(self) -> None:
        # The only column that separates a repository's own skill from a
        # same-named global one, so an ordering reading the name instead would
        # leave the two rows in whatever order the read handed them back.
        user, project = adopt.cells(
            adopt.CellCase(level=adopt.LEVEL_USER),
            adopt.CellCase(level=adopt.LEVEL_PROJECT),
        )
        self.assertEqual(
            sortable_table.sorted_rows(
                _TABLE, [user, project], _SORT_KEY_LEVEL, False,
            ),
            [project, user],
        )

    def test_the_default_key_is_repo_up_rate_down(self) -> None:
        self.assertEqual(
            skill_adoption.skill_adoption_default_sort_key(
                adopt.cell(adopt.CellCase(repo=_SHOUTED_REPO)),
            ),
            (_SHOUTED_REPO.lower(), -_CELL_RATE),
        )

    def test_an_unsorted_table_opens_on_the_default(self) -> None:
        # Repository ascending, then adoption rate descending inside it, so
        # the skills a repository's sessions actually loaded lead its rows.
        markup = adopt.rendered(
            adopt.CellCase(repo=adopt.REPO_B),
            adopt.CellCase(skill=adopt.SKILL_BETA),
            adopt.CellCase(skill=adopt.SKILL_GAMMA, adopted=_HOT_ADOPTED),
        )
        self.assertLess(
            markup.index(adopt.cell_fragment(adopt.SKILL_GAMMA)),
            markup.index(adopt.cell_fragment(adopt.SKILL_BETA)),
        )
        self.assertLess(
            markup.index(adopt.cell_fragment(adopt.REPO_A)),
            markup.index(adopt.cell_fragment(adopt.REPO_B)),
        )


class SkillAdoptionQuietCellTest(unittest.TestCase):
    """The two ways a cell reports that nobody loaded the skill."""

    def test_an_unoffered_skill_has_no_rate(self) -> None:
        # An em-dash rather than a percentage: with no session to divide by,
        # any number here would claim something the evidence does not say.
        markup = _row(_UNOFFERED_CELL)
        self.assertIn(_MUTED_UNDEFINED_RATE, markup)
        self.assertNotIn("%", markup)

    def test_an_ignored_skill_reports_a_real_zero(self) -> None:
        # The zero and its rate carry the offered-but-ignored finding, while
        # the offered total is the denominator that zero is read against
        # rather than part of it -- toning that one too would report the
        # cohort as unoffered.
        markup = _row(_IGNORED_CELL)

        self.assertIn(_MUTED_ZERO_RATE, markup)
        self.assertIn(_MUTED_ZERO, markup)
        self.assertIn(_PLAIN_SESSION_TOTAL, markup)


class SkillAdoptionCellReadingsTest(unittest.TestCase):
    """What a cell that was loaded reports, and how it is labelled."""

    def test_a_rate_is_reported_in_whole_points(self) -> None:
        self.assertIn(
            _BUSY_RATE, _row(adopt.CellCase(adopted=_ADOPTED_SESSIONS)),
        )

    def test_the_diagnostics_are_counted_apart(self) -> None:
        # A load a session never reported the skill available for, and a
        # `SKILL.md` only mentioned in passing, are each their own column, so
        # a cell nobody adopted still reports both without either raising it.
        markup = _row(
            adopt.CellCase(sessions=0, adopted=0, load_rows=1, incidental=1),
        )
        self.assertEqual(markup.count(_PLAIN_ONE), 2)
        self.assertIn(_MUTED_UNDEFINED_RATE, markup)

    def test_the_source_level_is_its_own_column(self) -> None:
        # Two cells can carry the same four other names and differ only in the
        # definition behind them, so a row that dropped the level would report
        # a repository's own skill and a global one as one another's duplicate.
        self.assertIn(
            adopt.cell_fragment(adopt.LEVEL_USER),
            _row(adopt.CellCase(level=adopt.LEVEL_USER)),
        )

    def test_an_empty_category_reads_unknown(self) -> None:
        markup = _row(
            adopt.CellCase(repo="", skill="", role="", backend="", level=""),
        )
        self.assertEqual(
            markup.count(adopt.cell_fragment(UNKNOWN)), _NAMING_COLUMNS,
        )

    def test_every_naming_column_is_escaped(self) -> None:
        markup = _row(
            adopt.CellCase(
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
