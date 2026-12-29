# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How far behind its base each workflow owner reads a checkout, against real history."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

from orchestrator.workflow.engine import base_refresh
from orchestrator.workflow.stages.conflicts import divergence
from orchestrator.workflow.stages.fixing import drift
from tests.support.diverged_history import BASE_REF, BEHIND, ISSUE, DivergedHistoryCase

# A base no fetch ever wrote, so a count against it is a walk git refuses.
UNREAD_REMOTE = "never-fetched"


class BaseLagTest(DivergedHistoryCase):
    """The base refresh, the recovered push, and the parked fix each count the lag, and each reads a failure its way."""

    def test_a_plant_hides_no_lag(self) -> None:
        self.assert_plants_move_nothing(
            f"HEAD..{BASE_REF}", self._lags, (BEHIND, BEHIND, f"{BEHIND} commit(s) behind `{BASE_REF}`"),
        )

    def test_each_owner_keeps_its_unread_answer(self) -> None:
        # The refresh leaves the checkout alone, the recovered push goes on to
        # the rebase, and the park stands.
        self.assertEqual(self._lags(UNREAD_REMOTE), (None, 1, None))

    def _lags(self, remote: str = "origin") -> tuple:
        """What the refresh, the recovered push, and the parked fix say of the lag behind `remote`'s base."""
        base_ref = f"{remote}/main"
        spec = replace(self.spec, remote_name=remote)
        return (
            base_refresh._worktree_behind_base(spec, self.checkout, ISSUE),
            divergence._still_behind_base(self.checkout, base_ref),
            drift._fixing_drift_reason(SimpleNamespace(pr=None), self.checkout, base_ref),
        )
