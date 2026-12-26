# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Layering checks for the trajectory-viewer owners."""
from __future__ import annotations

import unittest

from tests.observability.observability_test_support import (
    _imported_orchestrator_modules,
    _under,
)
from tests.support.import_probes import BACKEND_NAMES
from tests.support.package_owners import package_owners

_PACKAGE = "orchestrator.observability.trajectory_viewer"

# Every owner, read off the directory so a new one is held to the checks
# below the day it lands.
_OWNERS = package_owners(_PACKAGE)

# The page owners: `page_render`, which composes the page, and the two empty
# states it draws. They name the read, filter, and markup owners under them,
# so an owner beneath them that loaded one back would invert that direction,
# and pay for the page chrome, the sink's knob, and the analytics stylesheet
# they reach.
_PAGE_OWNERS = frozenset(("page_render", "page_setup", "picker"))

# The page owners that compose a sibling page owner: `page_render` draws both
# empty states, and `picker` draws the one `page_setup` holds.
_PAGE_COMPOSERS = frozenset(("page_render", "picker"))

# The tree an owner here may reach into: its theme, run record, and analytics
# reads live there. Beside it an owner may plant only the root package every
# import plants on its way in, and the agent backend names the usage parsers
# behind a run's evidence dispatch by, from an owner that imports nothing.
_OBSERVABILITY = "orchestrator.observability"

# The usage parsers' package. Naming it pays for the whole package, whose
# initializer publishes its parsers, with the agent backend names they
# dispatch by: every owner that names a usage record's models pays for it,
# since a usage summary carries its evidence typed by those owners, and so
# does every owner reaching the dashboard's `cost_text`, which words that
# evidence. The five below name no usage record and stay free of it.
_USAGE_TREE = "orchestrator.observability.usage"

_USAGE_FREE = frozenset((
    "coercion",
    "constants",
    "css",
    "filter_models",
    "log_paths",
))


def _qualified(owner: str) -> str:
    return f"{_PACKAGE}.{owner}"


class LayeringTest(unittest.TestCase):
    """The owners point away from the page, stay inside observability, and pay
    for the usage parsers only where they name what those parsers type.

    Each rule is read off the clean-interpreter recording of each owner on
    disk, so it holds what an import really loads, at any depth.
    """

    def test_only_a_composer_loads_a_page_owner(self) -> None:
        for owner in sorted(frozenset(_OWNERS) - _PAGE_COMPOSERS):
            loaded = _imported_orchestrator_modules(_qualified(owner))
            for page_owner in sorted(_PAGE_OWNERS - {owner}):
                with self.subTest(owner=owner, page_owner=page_owner):
                    # Asked as a truth value, so a failure names the pair
                    # rather than printing the whole planted set.
                    self.assertFalse(
                        _qualified(page_owner) in loaded,
                        f"{owner} loads {page_owner}",
                    )

    def test_no_owner_reaches_outside_observability(self) -> None:
        for owner in _OWNERS:
            planted = _imported_orchestrator_modules(_qualified(owner))
            for imported in sorted(planted):
                with self.subTest(owner=owner, imported=imported):
                    self.assertTrue(
                        _under(imported, (_OBSERVABILITY,))
                        or imported == "orchestrator"
                        or imported in BACKEND_NAMES,
                        f"{owner} reaches {imported}",
                    )

    def test_only_the_usage_free_owners_skip_usage(self) -> None:
        for owner in _OWNERS:
            planted = _imported_orchestrator_modules(_qualified(owner))
            usage = {
                name for name in planted
                if _under(name, (_USAGE_TREE,)) or name in BACKEND_NAMES
            }
            with self.subTest(owner=owner):
                self.assertEqual(bool(usage), owner not in _USAGE_FREE)


if __name__ == "__main__":
    unittest.main()
