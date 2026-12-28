# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Observation domain owners: the project-local analytics sink and everything
downstream of it, the provider-payload parsers that meter an agent run -- whose
stream and tool-lifecycle readers the agent layer also reads a run's outcome
through -- and the two pages drawn over them, each in a subpackage of its own.
What the analytics surfaces record stays off the workflow's decision path, and
no owner imports the workflow engine, a stage, or an application entrypoint.
Streamlit and Plotly live in an optional dependency group, so importing an
owner here loads neither. Callers import the owner they need, and this
initializer binds nothing.
"""
