# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Settings formats every layer reads, owned below the configuration that resolves them.
The package owns the agent backend names and the error a name outside them is
refused with. Nothing here imports from the rest of the package, so a setup
reads them on a host where importing the configuration would exit; callers
import the owner they need, and this initializer binds nothing.
"""
