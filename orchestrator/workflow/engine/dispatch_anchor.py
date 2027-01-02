# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Hold a dispatch behind an auto-rebase anchor no recovery has ended.

Whether the anchor holds the tick and what a held tick is owed are
`auto_rebase/recovery_holds`' answers, asked here once a captured completion beside the anchor is
decided and a live adjudication of the replay is offered it. Where this guard
stands among the others is `dispatch_guards.py`'s to order, and its stage owner
is bound at module scope under the rule that module states.

What the anchor protects, and what the handoff and the hold leave behind, are
in `docs/state-machine.md#base-refresh` ("Base refresh").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.base_sync import state as _base_sync_state
from orchestrator.github import labels as _labels
from orchestrator.github.client import GitHubClient
from orchestrator.workflow.auto_rebase import recovery_holds as _recovery_holds
from orchestrator.workflow.engine import rewrite_takeover as _takeover
from orchestrator.workflow.engine.completion_recovery import capture_holds_the_tick
from orchestrator.workflow.engine.rewrite_landing_moved import abandons_unproved
from orchestrator.workflow.stages.decomposition import late_relabel as _late_relabel

log = logging.getLogger("orchestrator.workflow")

_ANCHOR = _base_sync_state._PENDING_PUSH_SHA

# The handoffs of a replay whose write was refused or never confirmed, which
# leave the comment for the next tick to read again.
_UNLANDED_HANDOFFS = frozenset((
    _takeover.TakeoverOutcome.REFUSED, _takeover.TakeoverOutcome.UNCONFIRMED,
))


def _anchor_holds_the_tick(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    label: str | None,
    state,
) -> bool:
    """Whether a standing auto-rebase anchor stops this tick, answered if so.

    A captured developer completion beside the anchor is decided first
    (`completion_recovery.capture_holds_the_tick`), so that the anchor's
    recovery does not take the captured commit off the branch before anything
    decided on it.

    A live adjudication beside it is then offered the replay
    (`rewrite_takeover`), except under an operator's hard-skip. A handoff whose
    write was refused or never confirmed stops the tick, for the next one to
    prove again over the comment as it then reads; one the proof refuses is
    left to the hold.

    Whether the anchor then holds the tick, and what a held tick is owed, are
    `auto_rebase/recovery_holds`' to say.
    """
    if state.get(_ANCHOR) and capture_holds_the_tick(gh, spec, issue, label, state):
        return True
    beside_an_adjudication = (
        bool(state.get(_ANCHOR))
        and _labels.hard_skip_control_label(issue) is None
        and _late_relabel._adjudicating(state)
    )
    if beside_an_adjudication and _takeover.takes_over(gh, issue, state) in _UNLANDED_HANDOFFS:
        log.warning(
            "repo=%s issue=#%s could not land the handoff of its auto-rebase "
            "replay to the live adjudication; holding the %r handler for the "
            "next tick to prove it again",
            spec.slug, issue.number, label,
        )
        return True
    held = _recovery_holds._held_anchor_context(gh, spec, issue, state, label)
    if not _recovery_holds._recovery_holds_dispatch(
        issue, label, state, held.worktree,
    ):
        return False
    log.info(
        "repo=%s issue=#%s carries an auto-rebase anchor no recovery has "
        "ended; holding the %r handler so no agent runs over an "
        "unpublished replay",
        spec.slug, issue.number, label,
    )
    _recovery_holds._answers_a_held_anchor(held, abandons_unproved)
    return True
