# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Workflow stage-handler owners: every per-label stage handler, held in stage
subpackages of responsibility-named owners on which the label dispatch finds
the handler its label is paired with. Callers import, and patch, the owner
they need, so this initializer binds and imports nothing.
"""
