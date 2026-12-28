# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Operator-applied `discussion` label: a decomposer-led design conversation.
A round runs the agent the conversation pinned from `DECOMPOSE_AGENT` in the
issue's own worktree and posts an analysis the humans answer on the thread;
once a human confirms the design, a round may commit the one plan file, which
the stage publishes as a pull request whose merge ends the issue `done` and
whose unmerged close ends it `rejected`, as does closing the issue before any
plan reached a pull request. The package owns those rounds, their parks, the
plan's publication and its crash recovery, the terminals, and the pinned keys
they share. Callers import the owner they need; this initializer binds nothing.
"""
