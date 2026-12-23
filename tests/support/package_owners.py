# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The owners a package holds, read off disk rather than declared.

A guard that holds every owner in a package to a rule takes its subjects from
here, so an owner added, moved, or renamed is held to the rule the day it lands
and owes the guard no edit: a tuple kept beside the guard would exempt exactly
the owner nobody remembered to add to it.
"""
from __future__ import annotations

from importlib import import_module
from pathlib import Path

_INITIALIZER = "__init__"


def package_owners(package: str) -> tuple[str, ...]:
    """The leaf name of every module directly under `package`, sorted.

    The initializer is left out -- it is the package rather than one of its
    owners -- and so is anything in a subpackage, which has guards of its own.
    """
    directory = Path(import_module(package).__file__).parent
    return tuple(sorted(
        module.stem
        for module in directory.glob("*.py")
        if module.stem != _INITIALIZER
    ))
