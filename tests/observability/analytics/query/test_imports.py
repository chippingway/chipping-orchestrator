# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Layering, import-cost, and annotation checks for the query owners."""
from __future__ import annotations

import unittest
from importlib import import_module
from types import MappingProxyType
from typing import get_type_hints

from tests.observability.observability_test_support import (
    _imported_orchestrator_modules,
)
from tests.support.import_probes import BACKEND_NAMES
from tests.support.package_owners import package_owners

_PACKAGE = "orchestrator.observability.analytics.query"

_ACTIVITY_MODELS_OWNER = "activity_models"

_COST_MODELS_OWNER = "cost_models"

_OVERVIEW_MODELS_OWNER = "overview_models"

_RUN_MODELS_OWNER = "run_models"

_SKILL_MODELS_OWNER = "skill_models"

_CACHE_SHARES_OWNER = "cache_shares"

_COST_COHORTS_OWNER = "cost_cohorts"

_REVIEW_MODELS_OWNER = "review_models"

_USEFULNESS_MODELS_OWNER = "usefulness_models"

# The result families, kept as their own group because what importing one
# costs and whether its annotations resolve are checked for them alone.
_MODEL_OWNERS = (
    _ACTIVITY_MODELS_OWNER,
    _COST_MODELS_OWNER,
    _OVERVIEW_MODELS_OWNER,
    _REVIEW_MODELS_OWNER,
    _RUN_MODELS_OWNER,
    _SKILL_MODELS_OWNER,
    _USEFULNESS_MODELS_OWNER,
)

# Every owner, read off the directory so a new one is held to the checks
# below the day it lands.
_OWNERS = package_owners(_PACKAGE)

# What an owner here may reach: its siblings and the configuration owner both
# connection paths resolve an omitted `db_url=` through. The agent backend
# names come with the usage parsers that dispatch by them, from an owner that
# imports nothing.
_REACHABLE_PREFIXES = (
    _PACKAGE,
    "orchestrator.observability.analytics.config",
    "orchestrator.observability",
    "orchestrator._package",
)

# The sibling a result family is typed by, where it has one, and the package
# that sibling's evidence is read from.
_COSTED_SIBLINGS = frozenset((f"{_PACKAGE}.{_COST_COHORTS_OWNER}",))

_SPLIT_SIBLINGS = _COSTED_SIBLINGS | {f"{_PACKAGE}.{_CACHE_SHARES_OWNER}"}

# A run is also typed by the process it names, which is the analytics owner's
# identity reader: plain code that names nothing behind it.
_IDENTITY_SIBLINGS = frozenset(("orchestrator.observability.analytics.invocation_identity",))

_RUN_SIBLINGS = _SPLIT_SIBLINGS | _IDENTITY_SIBLINGS

# A review's linked records name the processes they came from, and the
# usefulness rows beside them hold those records, and each run's cost cohort.
_USEFULNESS_SIBLINGS = _COSTED_SIBLINGS | _IDENTITY_SIBLINGS | {f"{_PACKAGE}.{_REVIEW_MODELS_OWNER}"}

_MODEL_SIBLINGS = MappingProxyType({
    _COST_MODELS_OWNER: _SPLIT_SIBLINGS,
    _OVERVIEW_MODELS_OWNER: _COSTED_SIBLINGS,
    _RUN_MODELS_OWNER: _RUN_SIBLINGS,
    _REVIEW_MODELS_OWNER: _IDENTITY_SIBLINGS,
    _USEFULNESS_MODELS_OWNER: _USEFULNESS_SIBLINGS,
})

# The usage package a cost cohort's evidence is read from, which comes with the
# agent backend names its parsers dispatch by.
_USAGE_TREE = "orchestrator.observability.usage"

# Everything an import inside this tree plants before the owner's own module:
# the root package and the three above the owner. A result model is what the
# import-cost check reads against it.
_PACKAGE_CHAIN = frozenset((
    "orchestrator",
    "orchestrator.observability",
    "orchestrator.observability.analytics",
    _PACKAGE,
))

def _qualified(owner: str) -> str:
    return f"{_PACKAGE}.{owner}"


def _defined_here(owner: str) -> tuple[str, ...]:
    """Public names the owner defines, as opposed to ones it imported."""
    module = import_module(_qualified(owner))
    return tuple(sorted(
        name
        for name, member in module.__dict__.items()
        if not name.startswith("_")
        and getattr(member, "__module__", None) == module.__name__
    ))


class LayeringTest(unittest.TestCase):
    """The owners reach only what they compose, and never the driver."""

    def test_no_owner_reaches_past_what_it_composes(self) -> None:
        for owner in _OWNERS:
            planted = _imported_orchestrator_modules(_qualified(owner))
            for imported in planted:
                with self.subTest(owner=owner, imported=imported):
                    self.assertTrue(
                        imported.startswith(_REACHABLE_PREFIXES)
                        or imported == "orchestrator"
                        or imported in BACKEND_NAMES,
                        f"{owner} reaches {imported}",
                    )


class ResultModelImportCostTest(unittest.TestCase):
    """A result model is a plain dataclass, so importing one reaches nothing.

    Not a weaker restatement of the layering check above: that one bounds
    where an owner may reach, while a page or a test that only consumes the
    rows must not pay for a connection factory, the configuration behind an
    omitted `db_url=`, or the driver those two stand in front of. The cost,
    overview, run, review, and usefulness models are the families typed by a
    sibling: a window's, an issue's, or a group's spend is a cost cohort and a
    run's is that cohort's evidence, which is the usage owner's -- plain code
    with none of the three behind it -- a stage's or a review round's split by
    token share is the token-share owner's bands, a run's or a review record's
    process is the identity owner's, and a usefulness row holds the review
    records beside each run's cohort. So those families pay for the cohort
    owner, the token-share owner where they split, the identity owner, the
    review records where they hold them, and the usage package exactly where a
    cohort types them, and nothing else.
    """

    def test_a_model_owner_costs_its_chain_only(self) -> None:
        for owner in _MODEL_OWNERS:
            planted = _imported_orchestrator_modules(_qualified(owner))
            usage = {name for name in planted if name.startswith(_USAGE_TREE) or name in BACKEND_NAMES}
            siblings = _MODEL_SIBLINGS.get(owner, frozenset())
            with self.subTest(owner=owner):
                self.assertEqual(
                    planted - usage,
                    _PACKAGE_CHAIN | {_qualified(owner)} | siblings,
                )
                self.assertEqual(bool(usage), _COSTED_SIBLINGS <= siblings)



class ResultModelAnnotationTest(unittest.TestCase):
    """A result model's annotations resolve at runtime, a sibling's type included.

    A caller reading a row back may resolve its annotations with
    `typing.get_type_hints`, which evaluates their postponed text in the
    defining module's globals: a name bound only for a type checker surfaces
    there as a NameError, so every type a model is annotated in -- a run's
    process identity among them -- is bound at import.
    """

    def test_every_result_model_resolves_its_hints(self) -> None:
        for owner in _MODEL_OWNERS:
            module = import_module(_qualified(owner))
            for name in _defined_here(owner):
                with self.subTest(model=f"{owner}.{name}"):
                    self.assertIsInstance(get_type_hints(getattr(module, name)), dict)


if __name__ == "__main__":
    unittest.main()
