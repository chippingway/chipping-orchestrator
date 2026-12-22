# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Clean-process import checks and owner identity for the github package."""

from __future__ import annotations

import ast
import inspect
import unittest
from importlib.util import find_spec
from types import MappingProxyType, ModuleType

from orchestrator import github as _github
from orchestrator.github import (
    client as _github_client,
    comments as _comments,
    issue_polling as _issue_polling,
    pinned_admission as _pinned_admission,
    pinned_comments as _pinned_comments,
    pinned_state as _pinned_state,
    pinned_wire_format as _pinned_wire_format,
)
from tests.support.import_probes import probe_import

_TRUST_OWNER = "orchestrator.github.comments"

# The package and every owner module. The initializer imports the `client`
# owner, which pulls the whole mixin chain, and chain leaves import the package
# back for their sibling owners, so importing any owner first must run the
# initializer without re-entering a half-built one.
_MODULES = (
    "orchestrator.github",
    "orchestrator.github.aliases",
    "orchestrator.github.checks",
    "orchestrator.github.client",
    _TRUST_OWNER,
    "orchestrator.github.developer_reports",
    "orchestrator.github.event_log",
    "orchestrator.github.events",
    "orchestrator.github.issue_polling",
    "orchestrator.github.issues",
    "orchestrator.github.labels",
    "orchestrator.github.pinned_admission",
    "orchestrator.github.pinned_comments",
    "orchestrator.github.pinned_refusal",
    "orchestrator.github.pinned_state",
    "orchestrator.github.pinned_wire_format",
    "orchestrator.github.pull_requests",
    "orchestrator.github.pull_request_reads",
    "orchestrator.github.pull_request_reports",
    "orchestrator.github.pull_request_retirement",
    "orchestrator.github.pull_request_verification",
    "orchestrator.github.reviews",
    "orchestrator.github.verification_artifacts",
    "orchestrator.github.verification_compact_artifacts",
    "orchestrator.github.verification_evidence",
    "orchestrator.github.verification_payloads",
)

# The owner that read verification artifacts showing their evidence in view.
# Anything importable there would be a second reader of artifacts, taking
# commands from a comment's visible text where the compact reader takes them
# only from the hidden payload.
_RETIRED_MODULES = ("orchestrator.github.verification_legacy_artifacts",)

# Owner-only names the facade must not resolve: the domain surfaces each have an
# owner module callers import directly.
_OWNER_ONLY_NAMES = (
    "PINNED_STATE_MARKER",
    "WORKFLOW_LABELS",
    "hard_skip_control_label",
    "build_event_record",
    "filter_trusted",
    "is_trusted_author",
    "_iter_new_non_pr_issues",
    "_review_state_for_head",
    "_normalize_check_runs",
)

# The trust owner is what the git base-sync gates and the workflow stage leaves
# both ask, so it has to stay reachable without either of them: the stage tree
# and the process entrypoint.
_FORBIDDEN_PREFIXES = (
    "orchestrator.cli",
    "orchestrator.runtime",
    "orchestrator.workflow.stages",
)

# The allowlist gate the git base-sync eligibility check and the workflow stage
# leaves bind at import time.
_TRUST_NAMES = ("filter_trusted", "is_trusted_author")

# The three pinned-state owners and the names each defines: the model 350
# modules import, the comment wire format, and admission over both.
_PINNED_OWNERS = MappingProxyType({
    _pinned_state: ("AdmissionStatus", "PinnedEdit", "PinnedState", "SCHEMA_VERSION_KEY", "SUPPORTED_SCHEMA_VERSION"),
    _pinned_wire_format: (
        "MAX_PINNED_BODY",
        "PINNED_STATE_BODY_RE",
        "PINNED_STATE_MARKER",
        "PINNED_STATE_RE",
        "PINNED_STATE_TEMPLATE",
        "pinned_state_body",
    ),
    _pinned_admission: ("PinnedAdmission", "admit_pinned_comment", "pinned_state_from_comment"),
})

# What the model and the wire format may not import at any scope: admission,
# which reads both, and, for the model, PyGithub and the rest of this package.
_PINNED_HELD_FROM = MappingProxyType({
    _pinned_state: ("github.", "orchestrator.github."),
    _pinned_wire_format: (f"{_pinned_admission.__name__}.", f"{_pinned_state.__name__}."),
})


def _imported(module: ModuleType) -> frozenset[str]:
    """Every dotted target `module` imports, a `from` import reported down to the name it takes."""
    targets: set[str] = set()
    for node in ast.walk(ast.parse(inspect.getsource(module))):
        if isinstance(node, ast.ImportFrom):
            root = f"{node.module}."
            targets.update(f"{root}{alias.name}" for alias in node.names)
        if isinstance(node, ast.Import):
            targets.update(alias.name for alias in node.names)
    return frozenset(f"{target}." for target in targets)


def _defining_module(owner: ModuleType, name: str) -> str:
    """Where `owner`'s `name` was defined: a class's or routine's own module, a value's holder."""
    defined = getattr(owner, name)
    if inspect.isclass(defined) or inspect.isroutine(defined):
        return defined.__module__
    return owner.__name__


class CleanProcessImportTest(unittest.TestCase):
    """Each affected module imports standalone in a fresh interpreter.

    The owners are submodules of the same package, and both the `issues` owner
    and the mixin chain the initializer imports reach back into the package for
    their sibling owners, so importing the package or any of its submodules
    directly must run the initializer without a partially-initialized-module
    error. A recording per module gives each a clean `sys.modules` no other test
    has already populated, exposing an import-order cycle a package-first suite
    run would mask. The layering check below reads its planted set off that same
    recording, so the trust owner answers both questions for one interpreter.
    """

    def test_each_module_imports_standalone(self) -> None:
        for module in _MODULES:
            with self.subTest(module=module):
                probe = probe_import(module)
                self.assertEqual(probe.returncode, 0, msg=probe.stderr)


class RetiredGitHubModuleTest(unittest.TestCase):
    """No artifact reader answers beside the compact one."""

    def test_no_retired_module_exists(self) -> None:
        # Resolving the spec rather than stat-ing a path catches a copy
        # planted anywhere the interpreter would find it.
        for module in _RETIRED_MODULES:
            with self.subTest(module=module):
                self.assertIsNone(find_spec(module))


class LayeringTest(unittest.TestCase):
    """The trust owner reaches nothing above the GitHub domain."""

    def test_trust_owner_stays_in_its_layer(self) -> None:
        probe = probe_import(_TRUST_OWNER)
        self.assertEqual(probe.returncode, 0, msg=probe.stderr)
        for imported in sorted(probe.orchestrator_modules):
            with self.subTest(imported=imported):
                self.assertFalse(
                    imported.startswith(_FORBIDDEN_PREFIXES),
                    f"the trust owner inverts the dependency via {imported}",
                )


class PinnedOwnerTest(unittest.TestCase):
    """Admission reads the wire format and the model, and each name answers on its defining owner alone."""

    def test_imports_run_toward_the_model(self) -> None:
        for owner, held_from in _PINNED_HELD_FROM.items():
            for target in sorted(_imported(owner)):
                with self.subTest(owner=owner.__name__, target=target):
                    self.assertFalse(target.startswith(held_from), f"{owner.__name__} imports {target}")

    def test_each_name_answers_on_its_owner_alone(self) -> None:
        # Admission binds the model's and the wire format's names to use them,
        # so only the two owners below it are held to carrying nobody else's.
        for owner, names in _PINNED_OWNERS.items():
            lower = _PINNED_HELD_FROM.keys() - {owner}
            for name in names:
                with self.subTest(owner=owner.__name__, name=name):
                    self.assertEqual(_defining_module(owner, name), owner.__name__)
                    self.assertEqual([held.__name__ for held in lower if hasattr(held, name)], [])


class PublicSurfaceTest(unittest.TestCase):
    """The facade publishes a narrow `__all__` backed by owner identities.

    Everything past that surface stays reachable only through its owner.
    """

    def test_all_names_the_narrow_public_surface(self) -> None:
        self.assertEqual(
            _github.__all__,
            (
                "GitHubClient",
                "PinnedState",
            ),
        )

    def test_public_names_are_owner_re_exports(self) -> None:
        # Each public name resolves to the owning module's object rather than a
        # rebuilt copy, so a caller reaching through the facade sees the owner's
        # definition.
        self.assertIs(_github.GitHubClient, _github_client.GitHubClient)
        self.assertIs(_github.PinnedState, _pinned_state.PinnedState)

    def test_facade_hides_owner_only_names(self) -> None:
        for owner_only_name in _OWNER_ONLY_NAMES:
            with self.subTest(name=owner_only_name), self.assertRaises(AttributeError):
                getattr(_github, owner_only_name)

    def test_trust_owner_defines_the_gated_names(self) -> None:
        # The facade hides both names, so the owner is the one import site
        # every consumer gates on: it defines the policy rather than
        # re-exporting it, leaving a single object to patch.
        for trust_name in _TRUST_NAMES:
            with self.subTest(name=trust_name):
                self.assertEqual(
                    getattr(_comments, trust_name).__module__,
                    _comments.__name__,
                )

    def test_client_inherits_the_state_mixin_owner(self) -> None:
        # The pinned-state read/write and comment-watermark methods reach the
        # client through the owner's mixin, so the owner class stays in the MRO.
        self.assertIn(
            _pinned_comments.GitHubStateMixin,
            _github.GitHubClient.__mro__,
        )

    def test_client_inherits_the_polling_mixin_owner(self) -> None:
        # The repository-wide issue walk is what every tick is served from, and
        # it reaches the client by composition rather than through the issue
        # chain, so the owner class has to be named among the bases itself.
        self.assertIn(
            _issue_polling.GitHubIssuePollingMixin,
            _github.GitHubClient.__mro__,
        )


if __name__ == "__main__":
    unittest.main()
