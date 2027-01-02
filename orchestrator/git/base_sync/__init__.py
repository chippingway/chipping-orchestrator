# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Base synchronization: the git half of keeping each issue worktree on its
base -- the pre-PR rebase, the proof a checkout is still the issue's own, and
for a pushed branch its fetch with the heads read behind it, and the candidate
and its leased push. The refresh itself, what one auto-rebase attempt may touch,
records, parks over, and recovers by, and every finish of what landed are the
workflow's. This initializer binds nothing: callers import the owner they need.
"""
