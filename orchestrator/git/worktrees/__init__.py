# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Worktree lifecycle: the per-issue checkouts an agent runs in and the
branches beside them -- their naming, creation, recovery, and teardown -- the
read-only inventory of which issues the artifacts a host holds name, the
classification of which of those a finished issue may have reclaimed, and
the bounded maintenance pass that spends one classification. This initializer
binds nothing: callers import the owner they need.
"""
