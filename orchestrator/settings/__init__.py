# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Settings formats every layer reads, owned below the configuration that resolves them.

``agent_backends`` names the agent backends -- the spellings ``*_AGENT``
settings start with, the runner dispatches on, and pinned state and analytics
rows record -- and the one error a name outside them is refused with.

The package sits at the bottom layer beside ``orchestrator.config`` but loads
nothing from it, or from anywhere else in the package: importing the
configuration resolves the settings and can exit, which ``orchestrator.service``
must not risk on a host that is not set up yet, so a format both need is owned
here instead. Callers import the owner they need, so this initializer binds
nothing.
"""
