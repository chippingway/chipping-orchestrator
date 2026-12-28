# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Analytics query owners: the read side of the operator's Postgres target --
the connection a read dials and reuses, the one selection a filtered read
narrows by and the clause it becomes, and the read families answered off the
events table, the day-bucketed rollup, the breakdowns whose grouping key that
rollup threw away, the skill facts in an `agent_exit` row's `extras`, and the
review observations linked to the runs they name, each over frozen read
models. Callers import the owner they need, so this initializer binds
nothing, and a read model imports no driver.
"""
