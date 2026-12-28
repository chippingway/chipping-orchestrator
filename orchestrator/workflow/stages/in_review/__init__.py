# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The stage where the orchestrator stops driving and a human merges: one
`in_review` tick decides whose turn it is -- `validating`'s for an approval
that no longer covers the work, `fixing`'s for fresh human feedback, the
developer's for a requirements edit nobody commented about, or a human's,
parked on a missing `pr_number` or an unmergeable head, or pinged once per
head and approval on a mergeable, approved, unvetoed one whose readiness is
proved at the ping -- reading the issue thread and the PR conversation each
against the cursors that have read it. Nothing here merges a PR or routes a
conflict. Callers import the owner they need, so this initializer binds and
imports nothing.
"""
