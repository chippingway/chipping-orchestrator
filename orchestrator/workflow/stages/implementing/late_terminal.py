# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether the work a late record still owes a push for has already ended.

Asked ahead of the damage, debt, and frozen-pair roads of the published
reconciliation: the issue object and the pull request the record names, the
pull request read fail-open. `_answered_ahead` also holds the tick over a branch
or a checkout no live work may use. Why, and why behind the record
questions, is in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.issues import issue_is_closed
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.dev_session import worktree as _dev_worktree
from orchestrator.workflow.stages.implementing import late_overflow as _overflow

log = logging.getLogger("orchestrator.workflow")


def _work_has_ended(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Whether anything a push could still join is left, or the tick hands back.

    The issue is asked first because it costs nothing and the answer is
    already in hand; the pull request is the request, and it is spent only
    where the free reading did not already settle it.
    """
    if issue_is_closed(issue):
        log.info(
            "issue=#%d is closed; leaving whatever its record still owes to "
            "the stage terminal rather than publishing onto an issue nobody "
            "wants",
            issue.number,
        )
        return True
    if not _overflow._PublicationReading.is_over(
        gh, _pinned_values.as_identity(state.get(_pinned_keys.PR_NUMBER)),
    ):
        return False
    log.info(
        "issue=#%d records a pull request that has merged or been closed; "
        "leaving whatever its record still owes to the stage terminal rather "
        "than publishing onto work nobody can merge",
        issue.number,
    )
    return True


def _answered_ahead(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
) -> bool | None:
    """What the reconciliation answers before taking any road: False, True, or None where a road is taken.

    False over work that has ended (`_work_has_ended`), for the stage terminal
    to drain whatever the record pins -- its teardown keeps a branch that is
    not the issue's current one. True over a record naming no branch live work
    may use, or a tree at the issue's path not proven the issue's own
    (`worktree._refuses_live_work`), which holds the tick with nothing parked,
    posted, measured, or pushed, since every road behind this acts on that
    branch and that checkout.
    """
    if _work_has_ended(gh, issue, state):
        return False
    if _dev_worktree._refuses_live_work(spec, issue, state):
        return True
    return None
