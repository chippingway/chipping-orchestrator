# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the auto-rebase owners a stage reads cost the stage that imports them."""

from __future__ import annotations

import unittest
from pathlib import Path

from orchestrator import workflow as _workflow
from tests.repository.import_test_support import every_import, names_any
from tests.support.import_probes import probe_import
from tests.support.package_owners import package_owners

_PACKAGE = "orchestrator.workflow.auto_rebase"

_HANDED_CLAIM = f"{_PACKAGE}.handed_claim"

_STATE_OWNER = f"{_PACKAGE}.state"

# All the state owner may load: itself, and the workflow vocabulary its detour
# labels are spelled in, whose owners import without the engine or stages.
_STATE_COST = frozenset((
    "orchestrator",
    "orchestrator.workflow",
    "orchestrator.workflow.state",
    "orchestrator.workflow.label_reading",
    "orchestrator.workflow.transitions",
    "orchestrator.workflow.transition_guard",
    _PACKAGE,
    _STATE_OWNER,
))

# The client library the keys and park reasons must cost nobody, by its import root.
_GITHUB_CLIENT_ROOT = "github"

# The route an attempt takes: the owners it is started, licensed, handed on,
# refused, checkpointed, and parked through, the engine modules it is driven from,
# and the stages it ends in.
_ROUTE = (
    f"{_PACKAGE}.startup",
    f"{_PACKAGE}.conflicts",
    f"{_PACKAGE}.guards",
    f"{_PACKAGE}.transfer_evidence",
    f"{_PACKAGE}.transfer_permits",
    f"{_PACKAGE}.checkpoints",
    f"{_PACKAGE}.persistence",
    "orchestrator.workflow.engine",
    "orchestrator.workflow.stages",
)


def _read_by_stages() -> tuple[str, ...]:
    """Every owner of the package a stage module names, at any scope."""
    stages = Path(_workflow.__file__).with_name("stages")
    named = {target for source in stages.rglob("*.py") for target in every_import(source)}
    owners = (f"{_PACKAGE}.{owner}" for owner in package_owners(_PACKAGE))
    return tuple(
        owner for owner in owners if any(names_any(target, (owner,)) for target in named)
    )


class StageReadOwnersTest(unittest.TestCase):
    """A stage reads what an attempt left without loading the route that runs one."""

    def test_state_owner_loads_only_the_vocabulary(self) -> None:
        probe = probe_import(_STATE_OWNER)
        self.assertEqual(probe.returncode, 0, msg=probe.stderr)
        self.assertEqual(sorted(probe.orchestrator_modules.difference(_STATE_COST)), [])
        self.assertNotIn(_GITHUB_CLIENT_ROOT, probe.modules)

    def test_no_owner_a_stage_reads_loads_the_route(self) -> None:
        # Read off the stages rather than listed, so an owner the next stage
        # names is held to this the day it is named.
        read = _read_by_stages()
        self.assertLessEqual({_HANDED_CLAIM, _STATE_OWNER}, set(read))
        for owner in read:
            with self.subTest(module=owner):
                probe = probe_import(owner)
                self.assertEqual(probe.returncode, 0, msg=probe.stderr)
                route = [name for name in probe.orchestrator_modules if names_any(name, _ROUTE)]
                self.assertEqual(sorted(route), [])
