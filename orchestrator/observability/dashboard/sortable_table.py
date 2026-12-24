# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The table an operator reorders by clicking a heading, written once.

Two panels -- per-session skill adoption and the invocation-level trigger
matrix -- are this table over different rows, so each is a declaration rather
than a copy: the columns it is read across, the class its markup and rules are
scoped to, the pair of query parameters its headings write, the counts among
its columns, the order it opens in, the row one read row is drawn as, and the
notice a window with no row renders instead. Everything a click moves is
decided here, once, so the two cannot drift apart on the next edit.

A column is its key, its heading, its alignment, and the reading a row is
ordered by when an operator clicks it, declared as one object so a header
cannot offer a sort the ordering does not know how to run. Which columns are
counts is declared beside them rather than inferred, since it is what decides
the direction a first click on a heading means.

A sort lives in the page URL rather than in session state, so a table an
operator sorted survives a rerun and can be handed to someone else as a link.
The link that writes it and the parse that reads it back take both parameter
names off the one declaration, and each table's are prefixed so two tables on
one page carry their own selections in the same URL without either reordering
the other. That makes the query parameters untrusted input: a column the
declaration no longer offers, a stale link, or a direction with no column
beside it reads back as the default order rather than raising on a page opened
to read a table.

Streamlit's own table cannot draw a header that re-sorts a hand-rolled panel,
so each heading is an anchor writing that pair. The link targets the current
tab, because a sort that opened a second copy of the page would lose the
filters the table was narrowed by. The active column offers the opposite of
what it is showing, so clicking it again reverses the table rather than
re-applying the same order, and it is the only column drawn with an arrow --
an indicator on every heading would say nothing about which one the rows are
actually in. An inactive column offers descending when it counts and ascending
when it names, because the interesting end of a count is the busiest row while
the interesting end of a name is the top of the alphabet. A heading is escaped
into the markup like every other value a panel writes, even though the
vocabulary it comes from is this repository's own.

The rows arrive in whatever order the read handed them back, so this is where
an order is decided: the clicked column when the page URL named one, and the
table's own default when it did not. The default is a reading of its own
because it may order on several keys at once, which no single clicked column
can express. Ordering here rather than in the read is what lets a click re-sort
the table without reissuing the query behind it, and a key no column offers
leaves the rows in the order the read returned them. Both orders are stable,
so rows a key reads as equal keep the read's order between them.

The stylesheet, header, and body a table is assembled into are the shared
compact table's; what is added on top is the weight the first column is drawn
in, the tone a quiet cell is drawn in, and the sortable heading, all scoped to
the declaring table's class so the tables beside it keep their own. A row
renderer draws a quiet cell under that class with a `-zero` suffix.
"""
from __future__ import annotations

import html
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from orchestrator.observability.dashboard import tables

_ASCENDING = "asc"

_DESCENDING = "desc"

_SORTABLE_RULES = """
  .{table} td.strong {{ font-weight: 600; color: var(--orch-ink); }}
  .{table}-zero {{ color: var(--orch-muted-soft); }}
  .{table} thead th a.{table}-h {{ color: inherit;
    text-decoration: none; cursor: pointer; }}
  .{table} thead th a.{table}-h:hover {{
    color: var(--orch-ink); text-decoration: underline; }}
  .{table}-sort {{ margin-left: 3px; color: var(--orch-accent); }}
"""

_EMPTY_NOTICE = (
    '<div class="{table}-empty" '
    'style="color:var(--orch-muted);font-size:12.5px;padding:8px 2px">'
    "{message}</div>"
)


@dataclass(frozen=True)
class SortableColumn:
    key: str
    label: str
    right_aligned: bool
    sort_value: Callable[[Any], object]


@dataclass(frozen=True)
class SortableTable:
    css_class: str
    sort_param: str
    dir_param: str
    columns: tuple[SortableColumn, ...]
    numeric_keys: frozenset[str]
    default_sort_value: Callable[[Any], object]
    row_html: Callable[[Any], str]
    empty_message: str


def parse_sort(
    table: SortableTable,
    query_params: Mapping[str, str],
) -> tuple[str | None, bool]:
    """Resolve the table's sort key and direction from query parameters."""
    sort_key = query_params.get(table.sort_param)
    if sort_key not in {column.key for column in table.columns}:
        return None, False
    return sort_key, query_params.get(table.dir_param) == _DESCENDING


def sorted_rows(
    table: SortableTable,
    rows: Sequence[Any],
    sort_key: str | None,
    descending: bool,
) -> list[Any]:
    """Order the rows by one column, or by the table's default without one."""
    if sort_key is None:
        return sorted(rows, key=table.default_sort_value)
    for column in table.columns:
        if column.key == sort_key:
            return sorted(rows, key=column.sort_value, reverse=descending)
    return list(rows)


def header_html(
    table: SortableTable,
    active_key: str | None,
    descending: bool,
) -> str:
    """Assemble the header row, one sort control per column."""
    cells = (
        _header_cell(table, column, active_key, descending)
        for column in table.columns
    )
    return "<thead><tr>{}</tr></thead>".format("".join(cells))


def _header_cell(
    table: SortableTable,
    column: SortableColumn,
    active_key: str | None,
    descending: bool,
) -> str:
    """Draw one heading as the link that writes its selection."""
    if column.key == active_key:
        direction = _ASCENDING if descending else _DESCENDING
        arrow = "▼" if descending else "▲"
        arrow_html = f'<span class="{table.css_class}-sort">{arrow}</span>'
    else:
        is_count = column.key in table.numeric_keys
        direction = _DESCENDING if is_count else _ASCENDING
        arrow_html = ""
    cell_class = ' class="r"' if column.right_aligned else ""
    return (
        f"<th{cell_class}>"
        f'<a class="{table.css_class}-h" '
        f'href="?{table.sort_param}={column.key}'
        f'&{table.dir_param}={direction}" target="_self">'
        f"{html.escape(column.label)}</a>{arrow_html}</th>"
    )


def table_html(
    table: SortableTable,
    rows: Sequence[Any],
    *,
    sort_key: str | None = None,
    descending: bool = False,
    empty_message: str | None = None,
) -> str:
    """Render the rows, ordered as asked, or the notice when there are none.

    A caller drawing one slice of a window's rows names its own
    `empty_message`, since a slice the window simply has none of is a
    different statement from a window with no row at all.
    """
    if not rows:
        if empty_message is None:
            empty_message = table.empty_message
        return _EMPTY_NOTICE.format(
            table=table.css_class, message=html.escape(empty_message),
        )
    return tables.table_html(
        table_class=table.css_class,
        css=tables.table_css(
            table.css_class,
            extra_rules=_SORTABLE_RULES.format(table=table.css_class),
        ),
        head=header_html(table, sort_key, descending),
        rows=[
            table.row_html(row)
            for row in sorted_rows(table, rows, sort_key, descending)
        ],
    )
