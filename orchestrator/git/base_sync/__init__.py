# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Base synchronization: the git half of keeping each issue worktree on its
base -- which discovered worktrees the per-tick refresh may touch and which
records hold a branch still, the pre-PR rebase, and for a pushed branch the
gates, candidate, leased push, and crash-recovery readings, refusals, and
parks one auto-rebase attempt takes, with the pinned-state keys and records it
is threaded through. The refresh itself, the start of an attempt with its
conflict handoff and publication refusals, the order its routes ask these
owners in, and every finish of what landed are the workflow's. This
initializer binds nothing: callers import the owner they need.
"""
