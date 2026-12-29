# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The bar a run of the page picks its reported window in.

The dates an operator reads and types are inclusive -- `To` is the last day the
window covers -- while the reads underneath are bounded `ts < end`. So the end
picker is seeded one day back from the half-open boundary and the pair is
handed to ``windows.to_window``, which puts that day back.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from orchestrator.observability.dashboard import date_controls, windows


def initial_filter_window(
    preset_choice: str,
    extent: Any,
    extent_min_d: date,
    extent_max_d: date,
) -> windows.DateWindow:
    """The window the pickers open on: the preset's, or the whole extent where it names none."""
    return (
        windows.preset_window(preset_choice, extent)
        or windows.to_window(extent_min_d, extent_max_d)
    )


def render_date_inputs(
    st: Any,
    columns: date_controls.DateFilterColumns,
    initial_window: windows.DateWindow,
    extent_min_d: date,
    extent_max_d: date,
) -> tuple[date, date]:
    """Draw the two pickers on the inclusive days the window covers."""
    with columns.start:
        start_date = st.date_input(
            "From",
            value=initial_window.start.date(),
            min_value=extent_min_d,
            max_value=extent_max_d,
        )
    with columns.end:
        end_date = st.date_input(
            "To",
            value=(initial_window.end - timedelta(days=1)).date(),
            min_value=extent_min_d,
            max_value=extent_max_d,
        )
    return start_date, end_date


def render_date_filter_bar(
    *,
    st: Any,
    extent: Any,
    extent_min_d: date,
    extent_max_d: date,
) -> tuple[windows.DateWindow, Any]:
    """Draw the bar; return the window its pickers hold and the empty slot its filter line is written into."""
    if "preset" not in st.session_state:
        st.session_state.preset = windows.DEFAULT_PRESET
    with st.container(border=True):
        st.markdown(
            '<div class="orch-cardmark"></div>',
            unsafe_allow_html=True,
        )
        columns = date_controls.date_filter_columns(st)
        date_controls.render_date_filter_label(st, columns.label)
        preset_choice = date_controls.render_preset_choice(st, columns.preset)
        initial_window = initial_filter_window(
            preset_choice,
            extent,
            extent_min_d,
            extent_max_d,
        )
        dates = render_date_inputs(
            st,
            columns,
            initial_window,
            extent_min_d,
            extent_max_d,
        )
        with columns.meta:
            meta_slot = st.empty()
    st.session_state.preset = preset_choice
    return windows.to_window(*dates), meta_slot
