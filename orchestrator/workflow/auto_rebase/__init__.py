# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The auto-rebase protocol above git: how one attempt at rebasing a published
branch is anchored and run, what a failed one parks on and a conflicted one is
handed to its stage with, the refusals between a finished rebase and its push,
and the claim a counted conflict round hands to `validating`. The gates an
attempt is asked, the pinned-state keys and records it is threaded through, and
the git it runs are `git/base_sync`'s; the order its routes are asked in, and
every finish of what landed, are the engine's. This initializer binds nothing:
callers import the owner they need.
"""
