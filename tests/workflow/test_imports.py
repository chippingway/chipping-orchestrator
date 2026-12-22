# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Clean-process import checks and package surface for the workflow package."""

from __future__ import annotations

import importlib
import pkgutil
import unittest
from importlib.util import find_spec
from types import MappingProxyType
from unittest.mock import patch

from orchestrator import workflow as _workflow
from orchestrator.workflow import state as _state, transition_guard as _transition_guard
from tests.support.import_probes import probe_import

_TICK = "tick"

_TICK_OWNER = f"orchestrator.workflow.engine.{_TICK}"

_ENGINE_OWNERS = (
    "terminal_reading",
    "terminal_context",
    "terminal_effects",
    "stage_targets",
    "poll_models",
    "run_limit_dispatch",
    "dispatch_guards",
    "poll_reading",
    "dispatch_closure",
    "cleanup_observation",
    "dispatch_partition",
    "contended_closes",
    "issue_processing",
    "dispatch_workers",
    "scheduled_dispatch",

    "retry_values",
    "retry_park_state",
    "retry_ledger",
    "retry_notices",
    "run_limit_values",
    "run_limit_state",
    "observation_state",
    "observation_receipts",
    "retiring_cycles",
    "publication_holds",

    "prompt_context",
    "delivery_fields",
    "delivery_records",
    "delivery_settlement",
    "prompt_delivery",
    "prompt_inputs",
    "park_watermarks",
    "content_hash",
    "prompt_notes",
    "conversation_prompts",
    "decomposition_prompts",
    "review_evidence_prompts",
    "run_requests",
    "run_reporting",
    "issue_usage",
    "run_budget_models",
    "run_budget_fields",
    "run_charge_state",
    "run_ledger_models",
    "run_ledger_values",

    "agent_diagnostics",
    "base_refresh",
    "base_rewrite",
    "comments",
    "community",
    "completion_routes",
    "completion_records",
    "completion_values",
    "completion_spelling",
    "completion_frozen",
    "completion_frozen_reads",
    "completion_state",
    "completion_commits",
    "completion_handoff",
    "completion_checkpoint",
    "completion_recovery_models",
    "completion_sources",
    "completion_prerequisites",
    "completion_evidence",
    "completion_admission",
    "completion_closes",
    "completion_recovery",
    "completion_verdicts",
    "developer_reply",
    "dispatch",
    "drift",
    "drift_delivery",
    "guards",
    "markdown_html_blocks",
    "markdown_paragraphs",
    "markdown_quoted_fences",
    "messages",
    "parallel",
    "pickup",
    "pinned_commit_models",
    "pinned_commit",
    "prompts",
    "report_binding",
    "report_checkout_evidence",
    "report_code_spans",
    "report_commits",
    "report_consumed_values",
    "report_delivery",
    "report_delivery_state",
    "report_evidence",
    "report_evidence_models",
    "report_fences",
    "report_html_literals",
    "report_link_fields",
    "report_locations",
    "report_markers",
    "report_minting",
    "report_outcome_models",
    "report_outcomes",
    "report_prose",
    "report_publication_evidence",
    "report_publishing",
    "report_record_fields",
    "report_record_reading",
    "report_record_room",
    "report_record_state",
    "report_record_values",
    "report_records",
    "report_redelivery",
    "report_remote_evidence",
    "report_replay_guards",
    "report_settled_reading",
    "report_settlement_state",
    "report_settling",
    "report_transaction",
    "retry_budget",
    "rewrite_evidence_proof",
    "rewrite_finish_models",
    "rewrite_finish_debt",
    "rewrite_finish_events",
    "rewrite_finish_notices",
    "rewrite_finish_writes",
    "rewrite_finish_captured",
    "rewrite_finish_evidence",
    "rewrite_finish_settlement",
    "rewrite_finish",
    "rewrite_landed",
    "rewrite_publication",
    "rewrite_recovery",
    "rewrite_retry",
    "review_findings",
    "review_findings_entries",
    "review_findings_failures",
    "review_findings_fences",
    "review_findings_pytest",
    "review_findings_pytest_regions",
    "review_findings_pytest_runs",
    "review_findings_pytest_shapes",
    "review_findings_summary",
    "run_budget",
    "run_circuit",
    "run_grant",
    "run_grant_request",
    "run_ledger",
    "run_limit",
    "task_snapshots",
    "terminals",
    _TICK,
    "usage",
    "verification_records",
    "final_docs_records",
    "verification_record_fields",
    "verification_settled_fields",
    "verification_history_fields",
    "verification_settlement_state",
    "verification_record_state",
    "verification_local_runs",
    "verification_world",
    "verification_subject",
    "verification_current",
    "verification_proof",
    "final_docs_claims",
    "final_docs_proof",
    "verification_carry_forward",
    "verification_carries",
    "verification_durable",
    "verification_live_work",
    "verification_settling",
    "verification_publishing",
    "verification_transaction",
)

# The late-split domain's owners. They sit beside the engine rather than under
# it: the state round trip reaches the GitHub pinned-state model and the
# telemetry reaches the analytics recorders, both of which import the `state`
# owner's vocabulary back, so each has to load on its own.
_LATE_SPLIT_OWNERS = (
    "exemption_reading",
    "ancestry",
    "rewrite_values",
    "rewrite_fields",
    "rewrite_reading",

    "phases",
    "obligations",
    "publication",
    "collapses",
    "encoding",
    "endings",
    "entitlement",
    "events",
    "exemption",
    "formats",
    "handoffs",
    "identity",
    "keys",
    "ledger_encoding",
    "ledgers",
    "models",
    "overrides",
    "payloads",
    "provenance",
    "records",
    "restart",
    "rewrites",
    "spends",
    "state",
    "telemetry",
    "validation",
)

_MODULES = (
    "orchestrator.workflow",
    "orchestrator.workflow.engine",
    *(f"orchestrator.workflow.engine.{owner}" for owner in _ENGINE_OWNERS),
    "orchestrator.workflow.late_split",
    *(
        f"orchestrator.workflow.late_split.{owner}"
        for owner in _LATE_SPLIT_OWNERS
    ),
    "orchestrator.workflow.state",
    "orchestrator.workflow.label_reading",
    "orchestrator.workflow.transitions",
    "orchestrator.workflow.transition_guard",
)

# What importing the package must leave out of `sys.modules`: the dispatcher,
# the tick loop, the stage-handler tree, the git and GitHub subsystems those
# reach, the analytics recorders under them, and the config package behind those.
_DEFERRED_MODULES = (
    "orchestrator.config",
    "orchestrator.git",
    "orchestrator.github",
    "orchestrator.observability.analytics.recording",
    "orchestrator.workflow.engine",
    "orchestrator.workflow.engine.dispatch",
    _TICK_OWNER,
    "orchestrator.workflow.stages",
)

# The vocabulary, label readings, transition graph, and guard are read by the
# GitHub and git layers, so each must import without any engine or subsystem.
_LAZY_IMPORTS = (
    "orchestrator.workflow",
    "orchestrator.workflow.state",
    "orchestrator.workflow.label_reading",
    "orchestrator.workflow.transitions",
    "orchestrator.workflow.transition_guard",
)

# The paths a second import site for anything under this package would take: a
# flat spelling of the drift owner or of the comment, message, prompt, and
# decomposition manifest owners, the shared-value and dependency leaves the
# owners hold their own copies of, the inventory plus resolver a lazy surface
# over them would be rebuilt from, and the flat spelling of the `state` owner
# itself -- which would be a second identity for the transition graph and the
# write guard live issues already run on.
_FLAT_MODULES = (
    "orchestrator._workflow_dependencies",
    "orchestrator._workflow_export_manifest",
    "orchestrator._workflow_exports",
    "orchestrator._workflow_state",
    "orchestrator.state_machine",
    "orchestrator.workflow_drift",
    "orchestrator.workflow_messages",
)

# The prompt-delivery owners, split by job. The vocabulary is read by owners
# that only name a pinned field or a surface, so it loads nothing from the
# GitHub layer or the rest of the engine. The records are what classification
# and settlement both build on, so they load neither owner, nor the comment
# trust rules the first needs, nor the pinned-state model the second writes.
_DELIVERY_FIELDS = "orchestrator.workflow.engine.delivery_fields"

_DELIVERY_RECORDS = "orchestrator.workflow.engine.delivery_records"

_FIELDS_HELD_FROM = ("orchestrator.github", "orchestrator.workflow.engine.")

_RECORDS_HELD_FROM = (
    "orchestrator.github.comments",
    "orchestrator.github.pinned_state",
    "orchestrator.workflow.engine.prompt_delivery",
    "orchestrator.workflow.engine.delivery_settlement",
)

# The pytest output reader's owners, from the top: the sections and the
# summary lines they go to, the walk settling where each line stands, where one
# line stands, and the line shapes and exception text both layers read. Each
# loads none of the owners above it.
_PYTEST_READER = tuple(
    f"orchestrator.workflow.engine.review_findings_pytest{layer}"
    for layer in ("", "_runs", "_regions", "_shapes")
)

# The vocabularies and transition guard retain one defining owner each.
_STATE_NAMES = ("ControlLabel", "WorkflowLabel")

_GUARD_NAMES = ("IllegalTransition", "guard_transition", "is_allowed_transition")

# The operator-facing log channels this package reports on. Every engine and
# stage owner spells the first literally, and the owners named below the rest:
# the transition guard its own, and the base refresh the one every git
# base-sync owner its routes run through reports on.
_WORKFLOW_CHANNEL = "orchestrator.workflow"

_OWNER_CHANNELS = MappingProxyType({
    "orchestrator.workflow.transition_guard": "orchestrator.state_machine",
    "orchestrator.workflow.engine.base_refresh": "orchestrator.base_sync",
})


class CleanProcessImportTest(unittest.TestCase):
    """The package, its subpackage, and each owner beneath them import alone.

    The engine owners import the GitHub and git layers, which import the `state`
    owner beside them and so run this initializer back. A recording per module
    gives each a clean `sys.modules` no other test has already populated,
    exposing an import-order cycle a package-first suite run would mask. The
    laziness check below is read off those same recordings, so the sweep costs
    one interpreter per module rather than one per question asked about it.
    """

    def test_each_module_imports_standalone(self) -> None:
        for module in _MODULES:
            with self.subTest(module=module):
                probe = probe_import(module)
                self.assertEqual(probe.returncode, 0, msg=probe.stderr)

    def test_import_reaches_no_engine_or_subsystem(self) -> None:
        # The package boundary is where an accidental eager binding is cheapest
        # to add and hardest to notice: an engine import in the initializer
        # would drag the stage tree or the analytics graph into every
        # `orchestrator.workflow` import -- and into the GitHub and git layers
        # that import the state owner beside it, which is the cycle those layers
        # would then fail to import through.
        for module in _LAZY_IMPORTS:
            with self.subTest(module=module):
                self._assert_nothing_resolved(module)

    def _assert_nothing_resolved(self, module: str) -> None:
        # The return code is read here as well as above, because a module that
        # fails to import plants nothing at all -- and an empty planted set
        # clears every name this check holds the import away from.
        probe = probe_import(module)
        self.assertEqual(probe.returncode, 0, msg=probe.stderr)
        self.assertEqual(
            [name for name in _DEFERRED_MODULES if name in probe.modules], [],
        )


class PublicSurfaceTest(unittest.TestCase):
    """The public labels, guards, and lazy tick retain their defining owners."""

    def test_names_belong_to_their_defining_modules(self) -> None:
        self.assertEqual(
            _workflow.__all__, tuple(sorted((*_STATE_NAMES, *_GUARD_NAMES, _TICK))),
        )
        for owner, names in ((_state, _STATE_NAMES), (_transition_guard, _GUARD_NAMES)):
            for name in names:
                with self.subTest(owner=owner.__name__, name=name):
                    self.assertIs(getattr(_workflow, name), getattr(owner, name))
                    self.assertEqual(getattr(owner, name).__module__, owner.__name__)

    def test_tick_drives_the_engine_owner(self) -> None:
        engine_tick = importlib.import_module(_TICK_OWNER)
        self.assertIsNot(_workflow.tick, engine_tick.tick)
        with patch.object(engine_tick, _TICK) as driven:
            _workflow.tick("gh", "spec", scheduler="scheduler")
            driven.assert_called_once_with(
                "gh", "spec", global_semaphore=None, scheduler="scheduler",
            )


class LoggerChannelTest(unittest.TestCase):
    """Every owner reports on the channel operators filter on.

    The name is spelled literally on each owner rather than derived from
    `__name__`, because it is what an operator's log filter and handler select
    on -- a module moved between packages must not move its own channel with it.
    """

    def test_every_owner_reports_on_its_channel(self) -> None:
        for module in self._modules_declaring_a_logger():
            with self.subTest(module=module.__name__):
                expected = _OWNER_CHANNELS.get(module.__name__, _WORKFLOW_CHANNEL)
                self.assertEqual(module.log.name, expected)

    def _modules_declaring_a_logger(self) -> list:
        found = [
            importlib.import_module(module.name)
            for module in pkgutil.walk_packages(
                _workflow.__path__, prefix=f"{_workflow.__name__}.",
            )
        ]
        return [module for module in found if hasattr(module, "log")]


class OwnerImportSiteTest(unittest.TestCase):
    """The engine owners are the only modules their surfaces answer on."""

    def test_no_flat_module_exists(self) -> None:
        # Anything importable at these paths would be a second identity for the
        # hash live issues are already parked on, the marker their comments are
        # stamped with, or the prompt text an agent is spawned with -- free to
        # drift from the owner silently and invisible to a patch aimed at it.
        # Resolving the spec rather than stat-ing one path catches a copy
        # planted anywhere the interpreter would find it.
        for module in _FLAT_MODULES:
            with self.subTest(module=module):
                self.assertIsNone(find_spec(module))


class DeliveryOwnerDirectionTest(unittest.TestCase):
    """The prompt-delivery owners depend one way: vocabulary, records, then classification and settlement."""

    def test_vocabulary_loads_no_github_or_engine(self) -> None:
        probe = probe_import(_DELIVERY_FIELDS)
        self.assertEqual(probe.returncode, 0, msg=probe.stderr)
        reached = [
            name for name in sorted(probe.modules)
            if name.startswith(_FIELDS_HELD_FROM) and name != _DELIVERY_FIELDS
        ]
        self.assertEqual(reached, [])

    def test_records_load_no_trust_or_pinned_state(self) -> None:
        probe = probe_import(_DELIVERY_RECORDS)
        self.assertEqual(probe.returncode, 0, msg=probe.stderr)
        self.assertEqual(
            [name for name in _RECORDS_HELD_FROM if name in probe.modules], [],
        )



class PytestReaderDirectionTest(unittest.TestCase):
    """The pytest output reader's owners depend one way: sections, then run structure, then line shapes."""

    def test_no_owner_loads_one_above_it(self) -> None:
        for depth, owner in enumerate(_PYTEST_READER):
            with self.subTest(owner=owner):
                probe = probe_import(owner)
                self.assertEqual(probe.returncode, 0, msg=probe.stderr)
                above = [name for name in _PYTEST_READER[:depth] if name in probe.modules]
                self.assertEqual(above, [])


if __name__ == "__main__":
    unittest.main()
