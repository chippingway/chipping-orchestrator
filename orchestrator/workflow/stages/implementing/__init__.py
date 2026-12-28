# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""An issue's developer sessions, from the first spawn, through each rotation
onto a fresh one, to the PR they hand off. The package owns the
`workflow:implementing` tick, the developer launch and resume that other stages
reuse, the late size gate committed work passes through (with its parks, its
recoveries, and the gated push onto an open pull request), the publication and
handoff to `workflow:validating`, and what arrives between runs: a body edit,
`/orchestrator continue`, a spent spawn budget's park, and a `question` or
`discussion` relabel. This initializer binds nothing; callers import the owner
they need.
"""
