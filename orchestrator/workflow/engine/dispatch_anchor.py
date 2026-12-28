# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Hold a dispatch behind an auto-rebase anchor no recovery has ended.

Whether the anchor holds the tick and what a held tick is owed are the base
sync's answers, asked here once a captured completion beside the anchor is
decided and a live adjudication of the replay is offered it. Where this guard
stands among the others is `dispatch_guards.py`'s to order, and its stage owner
is bound at module scope under the rule that module states.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.base_sync import recovery_holds as _recovery_holds, state as _base_sync_state
from orchestrator.github import labels as _labels
from orchestrator.github.client import GitHubClient
from orchestrator.workflow.engine import rewrite_takeover as _takeover
from orchestrator.workflow.engine.completion_recovery import capture_holds_the_tick
from orchestrator.workflow.engine.rewrite_landing_moved import abandons_unproved
from orchestrator.workflow.stages.decomposition import late_relabel as _late_relabel

log = logging.getLogger("orchestrator.workflow")

# The anchor an auto rebase pins before git runs, spelled by the base sync.
_ANCHOR = _base_sync_state._PENDING_PUSH_SHA

# The handoffs of a replay whose write did not land, which leave the comment
# for the next tick to read again.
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

    Whether it holds, and what a held tick is owed, are the base sync's to say -- a missing checkout restored where the
    refresh drives the label, and the refresh's own ineligible answer where it
    does not. This is where the two meet, so every place the dispatcher asks
    it takes the same road.

    An anchor beside a live adjudication is offered to it first
    (`rewrite_takeover`), because the hold is the one owner that can strand
    the two: the generation freezes the refresh that would end the attempt,
    and the ineligible answer under `decomposing` parks a replay a human cannot
    route back, since putting the label back is undone by the adjudication's
    own guard. A pair whose handoff a crash interrupted, or that an earlier
    build stranded, is handed over here -- its attempt's park with it -- and
    the anchor is gone before the hold is asked. A handoff whose write was
    refused or never confirmed stops the tick with nothing else done, for the
    next tick to prove again over the comment as it then reads; one the proof
    refuses is left to the hold, whose park says what a human has to reconcile.
    Nothing is handed over under an operator's hard-skip, which the hold
    releases for too: the one thing a parked issue may still have done is a
    close recorded. The handoff takes down only the park the attempt's own
    road left; one it leaves standing is somebody else's question, and the
    adjudication's road holds behind it (`rewrite_takeover_parks`) rather than
    run a verdict over it on this tick or any later one.

    A captured developer completion beside the anchor is decided before any
    of it (`completion_recovery.capture_holds_the_tick`). The base refresh
    holds the branch for an unresolved capture, anchor or not, so the anchor's
    recovery -- which resets the checkout onto the anchor or pushes a replay
    whenever it cannot prove the attempt -- never takes the captured commit
    off the branch before anything decided on it; and on its own road the
    capture is retired here, since no road may hand a report on over an
    unfinished rewrite, so the next refresh recovers the anchor and neither
    waits on the other. A capture waiting through a dependency hold, the
    `ready` decision, or an unlabeled issue is left captured, and the hold
    below answers the anchor on those labels, none of which the refresh
    drives, by a clear or a park that moves no checkout. A retirement that
    did not land, a capture nobody can read, or an anchor that reads as no
    commit stops the tick with the anchor left as it stands.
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
