# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What an installed orchestrator carries for setting itself up and managing its service.
It owns the two ``.env`` templates shipped as package data, the setup commands
that write an installed ``.env`` and a repository's token, the ``check`` that
judges a setup in the environment the systemd user service runs with, the
commands that install, start, stop, and remove that service, and the
onboarding ``init`` runs at a terminal. Importing any of it loads no
configuration, so it answers on a host with none, and this initializer binds
nothing.
"""
