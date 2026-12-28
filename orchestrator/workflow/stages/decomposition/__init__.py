# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How one issue becomes a manifest, and what that manifest becomes.
The package answers for the four labels that share that artifact: the
decomposer's run and the manifest it answers with on `workflow:decomposing`,
the child issues a split creates, the walk that releases them while their
parent waits under `workflow:blocked` or `workflow:umbrella`, and the
requirements check `workflow:ready` makes before anything implements. Under
`decomposing` it also owns the late adjudication of a committed change
measured past the size ceiling. Callers import the owner they need, so this
initializer binds nothing.
"""
