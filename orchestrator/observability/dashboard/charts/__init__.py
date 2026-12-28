# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Figure builders for the analytics dashboard: the Plotly figures its panels
are drawn as, split by chart family, together with the pieces those families
share. Plotly lives in the optional ``dashboard`` dependency group, so
importing an owner here does not load it: an owner that assembles a figure
imports Plotly inside that call. Callers import the owner they need, so this
initializer binds nothing.
"""
