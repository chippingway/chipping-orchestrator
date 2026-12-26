# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Route size-gate park recovery before another developer can run.

Repair the authorship ledger and restore a held authorization park before
reading replies. Measurement and restored-candidate recovery go through
`late_candidate_recovery`; authorization commands and their held watermarks
belong to `late_authorization_recovery`. The order prevents an unanswered
park from reaching the ordinary agent resume. The routing is in
`docs/state-machine.md#_handle_implementing-label-workflowimplementing`.
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.stages.implementing import (
    late_authorization_recovery as _late_authorization_recovery,
    late_authorship as _authorship,
    late_candidate_recovery as _late_candidate_recovery,
    late_rollback as _rollback,
)


def _recovers_a_late_park(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState
) -> bool:
    """Every park the size gate takes, answered before anything is spawned.

    True where the ledger repair or one of those parks took the tick, so
    nothing may be spawned behind it.
    """
    if _authorship._recovers_a_stranded_sentence(issue, state):
        gh.write_pinned_state(issue, state)
        return True
    if _rollback._restores_the_held_park(gh, issue, state):
        return True
    if _late_candidate_recovery._try_recover_late_measurement_park(gh, spec, issue, state):
        return True
    if _late_authorization_recovery._try_recover_unauthorized_exemption_park(gh, spec, issue, state):
        return True
    return _late_candidate_recovery._try_recover_moved_candidate_park(gh, spec, issue, state)
