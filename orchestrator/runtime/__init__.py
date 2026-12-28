# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The polling process's own owners, one per thing a run is made of: the state
one run carries, the `run` command's flags, where it logs, what it is built
from, the passes it makes and the drain it always ends with, the artifact
maintenance and the host claim it runs under, the self-restart probes, and
the signal shutdown. The `run` command that composes them creates the state
and hands it to the owners that read it, and none of them imports that
composition; this initializer binds and imports nothing.
"""
