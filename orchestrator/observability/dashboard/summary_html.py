# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The chrome a page opens with, and the four tiles beneath it."""
from __future__ import annotations

import html
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date

from orchestrator.observability.analytics.query.cost_cohorts import CostCohort
from orchestrator.observability.analytics.query.overview_models import DataExtent
from orchestrator.observability.dashboard import sparkline_html, spend_text


@dataclass(frozen=True)
class TopbarRequest:
    """One banner as the caller asked for it: its span, counts, spend, and format."""

    extent: DataExtent
    distinct_repos: int
    total_events: int
    spend_in_range: CostCohort
    fmt_num: Callable[[int], str]

    def range_label(self) -> str:
        """The span of recorded data the banner reports under its title."""
        if self.extent.min_ts is None or self.extent.max_ts is None:
            return "no data recorded yet"
        first_day = self.extent.min_ts.date().isoformat()
        last_day = self.extent.max_ts.date().isoformat()
        return f"{first_day} → {last_day} available"

    def spend_html(self) -> str:
        """The window's spend figure, and the status qualifying it wherever there is one."""
        figure = html.escape(spend_text.spend_figure(self.spend_in_range))
        note = spend_text.spend_status(self.spend_in_range)
        note_html = f'<span class="note">{html.escape(note)}</span>' if note else ""
        return f'<span class="value">{figure}</span>{note_html}'


def plural_s(count: int) -> str:
    """The suffix a counted noun beside one of these figures takes."""
    return "" if count == 1 else "s"


def delta_style(delta_value: float, invert: bool) -> tuple[str, str]:
    """Pick a move's tone and arrow: a rise reads as a cost unless `invert`, and the arrow keeps the value's sign."""
    if delta_value > 0:
        return ("down" if invert else "up"), "▲"
    return ("up" if invert else "down"), "▼"


def delta_pill(delta: float | None, *, invert: bool = False, note: str = "") -> str:
    """Render a KPI delta pill, or nothing for a move that is None or zero."""
    # A placeholder in this slot would read as a control that does nothing.
    if not delta:
        return ""
    css_class, arrow = delta_style(delta, invert)
    reading = " · ".join(filter(None, (
        format(abs(delta), ".1%"),
        html.escape(note),
    )))
    return f'<span class="orch-delta {css_class}">{arrow} {reading}</span>'


def topbar_html(
    *,
    extent: DataExtent,
    distinct_repos: int,
    total_events: int,
    spend_in_range: CostCohort,
    fmt_num: Callable[[int], str],
) -> str:
    """Render the topbar: the span of recorded data, and the window's repo and event counts and spend."""
    request = TopbarRequest(
        extent=extent,
        distinct_repos=distinct_repos,
        total_events=total_events,
        spend_in_range=spend_in_range,
        fmt_num=fmt_num,
    )
    range_label = request.range_label()
    subtitle = (
        f"{html.escape(range_label)} · "
        f"{request.distinct_repos} repo{plural_s(request.distinct_repos)} · "
        f"{request.fmt_num(request.total_events)} events"
    )
    spend = request.spend_html()
    return (
        '<div class="orch-topbar"><div class="orch-brand">'
        '<span class="orch-brand-mark">OA</span><div>'
        f'<h1>Orchestrator Analytics</h1><p class="orch-sub">{subtitle}</p>'
        '</div></div><div class="orch-spend">'
        '<span class="label">Spend in range</span>'
        f"{spend}</div></div>"
    )


def filter_meta_html(
    *,
    from_d: date,
    to_d: date,
    days: int,
    runs: int,
    fmt_num,
) -> str:
    """Restate the window a run of the filter bar actually selected."""
    return (
        '<div class="orch-filter-meta">'
        f"{from_d.isoformat()} → {to_d.isoformat()} · "
        f"{days} day{plural_s(days)} · {fmt_num(runs)} runs</div>"
    )


def kpi_strip_html(kpis: Sequence[dict]) -> str:
    """Render the four-tile KPI strip."""
    cells = []
    for kpi in kpis:
        delta_html = delta_pill(
            kpi.get("delta"),
            invert=kpi.get("invert", False),
            note=kpi.get("delta_note", ""),
        )
        note_html = (
            f'<div class="kpi-note">{html.escape(kpi["note"])}</div>'
            if kpi.get("note") else ""
        )
        spark_html = ""
        if kpi.get("spark") is not None:
            spark_html = sparkline_html.sparkline_svg(
                kpi["spark"],
                color=kpi.get("spark_color", "#5b54e0"),
            )
        cells.append(
            '<div class="orch-kpi"><div class="kpi-top">'
            f'<span class="kpi-label">{html.escape(kpi["label"])}</span>'
            f"{delta_html}</div>"
            f'<div class="kpi-value">{html.escape(str(kpi["value"]))}</div>'
            f"{note_html}"
            '<div class="kpi-foot">'
            f'<span>{html.escape(str(kpi.get("sub", "")))}</span>'
            f"{spark_html}</div></div>"
        )
    return '<div class="orch-kpis">{}</div>'.format("".join(cells))
