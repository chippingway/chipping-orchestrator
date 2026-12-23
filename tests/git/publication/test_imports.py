# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Owner boundaries and the logger channel for the publication package."""

from __future__ import annotations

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

# The divergence probe, named once because it recurs across the owner surface
# below.
_DIVERGENCE = "_branch_divergence"

# What each owner defines: the whole publication surface, split by the module a
# patch aimed at one of these names has to land on. An owner absent here
# defines nothing a caller reaches for.
_DEFINED = MappingProxyType({
    "commits": (
        "_AUTHOR_RE",
        "_Amendment",
        "_PARENT_RE",
        "_REPLACEMENT_REFLOG",
        "_TREE_RE",
        "_amend_commit_message",
        "_commit_message",
        "_commit_parts",
        "_orchestrator_commit_env",
        "_orchestrator_git",
        "_replacement",
    ),
    "planning": (
        "_SquashPlan",
        "_SquashPreparationError",
        "_prepare_squash",
        "_squash_base_sha",
        "_squash_commit_count",
        "_squash_message",
        "_squash_subjects",
    ),
    "models": ("_SquashOutcome",),
    "pr_references": (
        "_REFERENCE_NUMBER_RE",
        "_TRAILING_REFERENCES_RE",
        "_split_trailing_references",
        "_subject_ending_in_references",
        "_subject_owes_the_reference",
        "_subject_with_pr_reference",
        "_subject_without_issue_reference",
    ),
    "probes": (
        "_BranchDivergence",
        _DIVERGENCE,
        "_fork_point",
    ),
    "rewrite": (
        "_SquashCommitError",
        "_SquashResetError",
        "_create_squash_commit",
        "_rewrite_squash",
        "_rollback_squash",
        "log",
    ),
    "resume": (
        "_ABSENT_END",
        "_MISCOUNTED_HISTORY",
        "_UNEQUAL_COLLAPSE",
        "_UNPROVABLE_TREE",
        "_VANISHED_COLLAPSE",
        "_UNBURIED_COLLAPSE",
        "_UNCOLLAPSED_BRANCH",
        "_UNCOLLAPSED_PARENTS",
        "_UNREADABLE_SHAPE",
        "_UNRELATED_PAIR",
        "_is_ancestor",
        "_unaccountable_branch",
        "_unprovable_claim",
        "_unrecovered_collapse",
    ),
    "standing": (
        "_where_the_branch_stands",
    ),
    "titles": (
        "_CONVENTIONAL_RE",
        "_CONVENTIONAL_TYPES",
        "_CONVENTIONAL_TYPES_ALT",
        "_PREFIXED_RE",
        "_PREFIX_TOKEN_RE",
        "_first_commit_subject",
        "_infer_subject_prefix",
        "_is_conventional_subject",
        "_is_prefixed_subject",
        "_pr_title_from_commit_or_issue",
        "_recent_base_subjects",
        "_subject_prefix",
    ),
})

# The functions and classes among those, which carry the module that defines
# them; the rest are the subject vocabulary, the compiled patterns, and the
# logger, none of which report one.
_DEFINED_CALLABLES = MappingProxyType({
    owner: tuple(
        name for name in names
        if callable(getattr(_OWNER_MODULES[owner], name))
    )
    for owner, names in _DEFINED.items()
})

# The owner each name is defined on, which every sibling owes an
# `AttributeError` for.
_OWNER_OF = MappingProxyType({
    name: owner for owner, names in _DEFINED.items() for name in names
})

# Each name paired with a sibling owner that must not answer for it.
_FOREIGN_LOOKUPS = tuple(
    (sibling, name)
    for name, owner in _OWNER_OF.items()
    for sibling in _OWNERS
    if sibling != owner
)

# The channel operators filter a squash on. It is a name rather than a module
# path, so no module answers at the spelling it reads like.
_LOGGER_NAME = "orchestrator.branch_publication"

_LOGGER_OWNER = "rewrite"


def _defined_here(owner: str) -> tuple:
    """The functions and classes the owner's own module defines."""
    module = _OWNER_MODULES[owner]
    return tuple(sorted(
        name for name, member in module.__dict__.items()
        if getattr(member, "__module__", None) == f"{_PACKAGE}.{owner}"
    ))


class OwnerBoundaryTest(unittest.TestCase):
    """No sibling answers for a name, and every owner's names are declared.

    Each name answers on the owner that defines it, so what this class holds to
    is that nothing in the package's own layer becomes a second site the same
    name resolves at. The tree-wide layout check holds the flat spellings and
    the aggregates beside the package to the same rule.
    """

    def test_no_sibling_answers_for_a_foreign_name(self) -> None:
        # The owners reach each other by module rather than by name, so a
        # sibling never becomes a second binding site for a helper it only
        # calls.
        for sibling, name in _FOREIGN_LOOKUPS:
            with self.subTest(sibling=sibling, name=name):
                self.assertFalse(hasattr(_OWNER_MODULES[sibling], name))

    def test_defined_names_report_their_owner(self) -> None:
        # A helper lifted off a sibling would resolve here just as well, so the
        # defining module is what separates an owner from an importer of one --
        # and comparing both ways over every owner on disk keeps the inventory
        # above complete, so a helper added to an owner, old or new, is an edit
        # here rather than a silent gap.
        for owner in _OWNERS:
            with self.subTest(owner=owner):
                self.assertEqual(
                    _defined_here(owner),
                    tuple(sorted(_DEFINED_CALLABLES.get(owner, ()))),
                )


class LoggerChannelTest(unittest.TestCase):
    """The squash reports on the domain's channel, not on a module path."""

    def test_logger_keeps_its_operator_facing_name(self) -> None:
        # Operators filter and attach handlers on this prefix, so it is a
        # published name that outranks the module layout beneath it.
        self.assertEqual(_OWNER_MODULES[_LOGGER_OWNER].log.name, _LOGGER_NAME)


if __name__ == "__main__":
    unittest.main()
