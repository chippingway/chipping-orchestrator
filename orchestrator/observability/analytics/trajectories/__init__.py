# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Trajectory sink owners: the opt-in, default-off per-run reasoning sink,
from the caps a record is measured against, the redaction and truncation its
free text passes through, and the request usage it carries -- a Codex run's
read off its native session log -- to the fail-open write and the bare append
that put it on disk. Callers import the owner they need, so this initializer
binds nothing.
"""
