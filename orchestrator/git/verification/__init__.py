# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Local verification: how a configured verify run is sequenced and the
evidence it records, how one command is spawned, torn down, and judged, the
redact-then-truncate pass its captured output goes through, and the reads
that classify what an agent run left in a worktree -- its HEAD, trees,
objects, and status. This initializer binds nothing: callers import the owner
they need.
"""
