# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Owner boundaries and the logger channel for the publication package."""

from __future__ import annotations

import inspect
import unittest
from importlib import import_module
from types import MappingProxyType

from tests.support.package_owners import package_owners

_PACKAGE = "orchestrator.git.publication"

# Every owner, read off the directory so a new one is held to the boundaries
# below the day it lands.
_OWNERS = package_owners(_PACKAGE)

# Bound at module scope, so collecting this file is what plants every owner in
# `sys.modules` rather than whichever publication test happened to run first.
_OWNER_MODULES = MappingProxyType({
    owner: import_module(f"{_PACKAGE}.{owner}") for owner in _OWNERS
})

# The channel operators filter a squash on. It is a name rather than a module
# path, so no module answers at the spelling it reads like.
_LOGGER_NAME = "orchestrator.branch_publication"

_LOGGER_OWNER = "rewrite"


# Where each owner's own definitions report they come from.
_HOMES = frozenset(module.__name__ for module in _OWNER_MODULES.values())


def _sibling_bindings(owner: str) -> tuple[str, ...]:
    """The functions and classes the owner binds that a sibling owner defines."""
    module = _OWNER_MODULES[owner]
    siblings = _HOMES - {module.__name__}
    return tuple(sorted(
        name for name, member in module.__dict__.items()
        if (inspect.isclass(member) or inspect.isroutine(member))
        and member.__module__ in siblings
    ))


class OwnerBoundaryTest(unittest.TestCase):
    """No owner is a second site a sibling's function or class resolves at.

    Each name answers on the owner that defines it, so a patch aimed there
    intercepts every call. The tree-wide layout check holds the flat spellings
    and the aggregates beside the package to the same rule.
    """

    def test_no_owner_binds_a_sibling_definition(self) -> None:
        # The owners reach each other by module rather than by name, so a
        # sibling never becomes a second binding site for a helper it only
        # calls. Every owner on disk is asked, and every binding it holds.
        for owner in _OWNERS:
            with self.subTest(owner=owner):
                self.assertEqual(_sibling_bindings(owner), ())


class LoggerChannelTest(unittest.TestCase):
    """The squash reports on the domain's channel, not on a module path."""

    def test_logger_keeps_its_operator_facing_name(self) -> None:
        # Operators filter and attach handlers on this prefix, so it is a
        # published name that outranks the module layout beneath it.
        self.assertEqual(_OWNER_MODULES[_LOGGER_OWNER].log.name, _LOGGER_NAME)


if __name__ == "__main__":
    unittest.main()
