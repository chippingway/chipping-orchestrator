# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How many sessions loaded each skill they were offered, declared as a sortable table.

This is the page's primary skill metric, counted per logical agent session
rather than per run, so a session that reached for one skill a dozen times
still counts once and a talkative run cannot outweigh a quiet one. Everything
a click moves is the shared sortable table's; what is declared here is what
this table reads and says.

Its ten columns are five naming ones, ordered case-insensitively because a
repository or skill an operator reads as one name should not split into two
runs of rows over how the sink happened to capitalize it, and five counts,
ordered as numbers so `10` lands above `9` rather than beside `1`. The source
level a skill was defined at is one of the naming columns rather than a
qualifier on the name beside it, because it is what separates two rows a name
alone would read as one: a repository's own `develop` and a same-named global
one are different definitions with different adoption, and ordering by it
gathers every definition from one level together. Two of the counts are
diagnostics rather than the metric -- a skill some session loaded without
reporting it available, and a `SKILL.md` a run only mentioned in passing --
and both are columns of their own so neither can be read into the rate beside
them, orderable like the rest because a window's incidental references are a
finding an operator sorts to the top rather than a footnote.

Its headings write `adopt_sort` and `adopt_dir`, prefixed so the matrix above
it can carry its own selection in the same URL. A table nobody sorted opens on
repository ascending, then adoption rate descending, so each repository's rows
lead with the skills its sessions actually loaded while the repositories
themselves stay in an order an operator can scan.

A cell pairs one `(repo, role, backend, skill, level)` cohort with how many of
its sessions had the skill available and how many loaded it, so the two ways
of being quiet are different answers and are drawn as different things. A
cohort no session had the skill available in has no denominator, so its rate
is undefined and reads as an em-dash; a cohort offered the skill that loaded it
in none of its sessions has a real `0%`, the offered-but-ignored signal the
panel exists to surface. Both are toned down rather than dropped, as is every
zero count beside them, so a row an operator is scanning past reads as quiet
without the rate claiming something the sessions do not say. The rate is
rounded to whole points, since the column is compared down the table rather
than read off a single row. A category the sink recorded nothing for --
including a level no record classified -- is labelled through the same
`unknown` the aggregate panel reads a missing role or backend under, so every
table on the page buckets an empty category the same way. All five naming
columns arrive off the sink rather than out of this repository, so all five
are escaped into the markup a browser is asked to interpret.

A window with no cell at all is the one window not worth a table: it renders
the notice instead, and the message names the opt-in switch, because a quiet
panel on a page opened to find out what ran would otherwise read as a bug
rather than as tracking nobody turned on. A caller drawing one slice of a
window's cells names its own message in that slot, since a slice the window
simply has none of is no evidence about the switch. A window that produced
cells always renders the table, however quiet they are, since an
offered-but-never-loaded skill is the finding rather than a row to drop.
"""
from __future__ import annotations

import html

from orchestrator.observability.analytics.query.skill_models import (
    SkillAdoptionRow,
)
from orchestrator.observability.dashboard.skill_trigger_table import UNKNOWN
from orchestrator.observability.dashboard.sortable_table import (
    SortableColumn,
    SortableTable,
)

_TABLE_CLASS = "orch-skilladopt"

SKILL_ADOPTION_EMPTY_MESSAGE = (
    "No per-session skill adoption for this window. The table counts, per "
    "logical agent session, how many had each skill available and how many "
    "loaded it; it fills in once `TRACK_SKILL_TRIGGERS` (default off) has "
    "recorded at least one session's available and loaded skills."
)


def muted_zero_html(text: str) -> str:
    """The tone a quiet count and an undefined or zero rate are drawn in."""
    return f'<span class="{_TABLE_CLASS}-zero">{text}</span>'


def adoption_count_html(count: int) -> str:
    """Draw one count, toned down when there is nothing to report."""
    if count == 0:
        return muted_zero_html("0")
    return str(count)


def adoption_rate_html(row: SkillAdoptionRow) -> str:
    """Draw the rate, distinguishing an undefined one from a real zero."""
    if row.sessions == 0:
        return muted_zero_html("—")
    if row.adopted == 0:
        return muted_zero_html("0%")
    rate_percentage = row.adoption_rate * 100
    return f"{rate_percentage:.0f}%"


def skill_adoption_row_html(row: SkillAdoptionRow) -> str:
    """Render one cell as a row of the adoption table."""
    return (
        "<tr>"
        f'<td class="strong">{html.escape(row.repo or UNKNOWN)}</td>'
        f"<td>{html.escape(row.agent_role or UNKNOWN)}</td>"
        f"<td>{html.escape(row.backend or UNKNOWN)}</td>"
        f"<td>{html.escape(row.skill or UNKNOWN)}</td>"
        f"<td>{html.escape(row.level or UNKNOWN)}</td>"
        f'<td class="r">{adoption_count_html(int(row.sessions))}</td>'
        f'<td class="r">{adoption_count_html(int(row.adopted))}</td>'
        f'<td class="r">{adoption_rate_html(row)}</td>'
        f'<td class="r">{adoption_count_html(int(row.load_rows))}</td>'
        f'<td class="r">{adoption_count_html(int(row.incidental))}</td>'
        "</tr>"
    )


def skill_adoption_default_sort_key(
    row: SkillAdoptionRow,
) -> tuple[str, float]:
    """Repository ascending, then adoption rate descending within it."""
    repo = (row.repo or "").lower()
    rate = -row.adoption_rate
    return repo, rate


SKILL_ADOPTION_TABLE = SortableTable(
    css_class=_TABLE_CLASS,
    sort_param="adopt_sort",
    dir_param="adopt_dir",
    columns=(
        SortableColumn("repo", "Repo", False, lambda row: (row.repo or "").lower()),
        SortableColumn("role", "Role", False, lambda row: (row.agent_role or "").lower()),
        SortableColumn("backend", "Backend", False, lambda row: (row.backend or "").lower()),
        SortableColumn("skill", "Skill", False, lambda row: (row.skill or "").lower()),
        SortableColumn("level", "Level", False, lambda row: (row.level or "").lower()),
        SortableColumn("sessions", "Sessions", True, lambda row: int(row.sessions)),
        SortableColumn("adopted", "Sessions using skill", True, lambda row: int(row.adopted)),
        SortableColumn("rate", "Adoption rate", True, lambda row: row.adoption_rate),
        SortableColumn("loads", "Invocation loads", True, lambda row: int(row.load_rows)),
        SortableColumn("incidental", "Incidental references", True, lambda row: int(row.incidental)),
    ),
    numeric_keys=frozenset(
        ("sessions", "adopted", "rate", "loads", "incidental"),
    ),
    default_sort_value=skill_adoption_default_sort_key,
    row_html=skill_adoption_row_html,
    empty_message=SKILL_ADOPTION_EMPTY_MESSAGE,
)
