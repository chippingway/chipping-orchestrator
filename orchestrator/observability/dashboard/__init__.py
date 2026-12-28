# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Analytics dashboard owners: the Streamlit page rendered over the operator's
Postgres target -- the window and filters a run of it carries, the reads a
load is staged from, the KPI, table, chart, and drill-down panels drawn from
them, and the visual theme they are drawn in. Streamlit and Plotly live in the
optional ``dashboard`` dependency group, so importing an owner here loads
neither: a panel is handed the page it draws onto, and a figure builder
imports Plotly inside its own call. Callers import the owner they need, so
this initializer binds nothing.
"""
