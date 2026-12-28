# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Trajectory viewer owners: the file-backed page that reads the trajectory
JSONL directly, usage and cost included, and needs no Postgres -- the read
model over the file, the filters and totals a page narrows it to, the inline
HTML it is drawn as, and the widgets and card one run of the page is driven
by. Callers import the owner they need, so this initializer binds nothing,
and no owner here imports Streamlit: the owners that draw take it in as an
argument.
"""
