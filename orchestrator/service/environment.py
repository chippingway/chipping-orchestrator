# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The environment the systemd user service runs in, taken from a shell.

What crosses, and why nothing else the shell exports does, is in
`docs/configuration.md#checking-a-setup`. Applied to its own answer, either
function returns it unchanged.
"""
from __future__ import annotations

import os
from collections.abc import Mapping

# The shell's own values for the account the service runs as.
_CARRIED = ("HOME", "USER")


def captured_path(shell_path: str) -> str:
    """The absolute entries of ``shell_path``, in its order, as one ``PATH``."""
    return os.pathsep.join(
        entry for entry in shell_path.split(os.pathsep) if os.path.isabs(entry)
    )


def service_environment(shell: Mapping[str, str]) -> dict[str, str]:
    """``HOME``, ``USER``, and the captured ``PATH`` of ``shell``, and nothing else.

    ``HOME`` and ``USER`` are carried only when the shell sets them. ``PATH``
    is always set, empty when the shell has no absolute entry, so a ``.env``
    the service loads cannot supply one: the configuration keeps a value the
    environment already holds.
    """
    carried = {name: shell[name] for name in _CARRIED if name in shell}
    return {**carried, "PATH": captured_path(shell.get("PATH", ""))}
