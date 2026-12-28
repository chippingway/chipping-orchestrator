# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The review loop between a pushed implementation and the final-docs hop.
The package owns the `workflow:validating` reviewer rounds and their verdicts,
the approval arc -- the local verify gate, the optional squash, and the
relabel to `workflow:documenting` -- the change requests whose developer
fixes run under `workflow:fixing` and publish through the size gate, the
silent retry of parks that clear without a human, and the hold that keeps the
reviewer off while the pull request is owed a developer report. This
initializer binds nothing; callers import the owner they need.
"""
