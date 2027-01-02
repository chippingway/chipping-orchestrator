# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""An issue's implementation, from the first spawn to the PR it hands off. The
package owns the `workflow:implementing` tick, the late size gate committed work
passes through (with its parks, its recoveries, and the gated push onto an open
pull request), the publication and handoff to `workflow:validating`, and what
arrives between runs: a body edit, `/orchestrator continue`, a spent spawn
budget's park, and a `question` or `discussion` relabel. The developer session
it launches and resumes is `workflow/dev_session/`, which other stages share.
This initializer binds nothing; callers import the owner they need.
"""
