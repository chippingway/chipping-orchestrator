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

# The packages a stage handler is made of: the stage tree, and the developer
# session several of its stages share below it.
_STAGE_SIDE = ("orchestrator.workflow.dev_session", "orchestrator.workflow.stages")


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


def stage_side_modules() -> tuple[Path, ...]:
    """Every module a stage handler is made of, the initializers included, sorted.

    A rule on what a stage may reach reads these, so moving an owner out of one
    stage into the package below takes it out of no check.
    """
    roots = (Path(import_module(package).__file__).parent for package in _STAGE_SIDE)
    return tuple(module for root in roots for module in sorted(root.rglob("*.py")))
