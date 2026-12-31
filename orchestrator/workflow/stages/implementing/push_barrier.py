# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What may have ended between this tick's readings and the push it is about.

The initial publication's own barrier, asked between the checkout's last tree proof and the
push. Refusing writes nothing. What each ending costs is in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import observations as _observations
from orchestrator.workflow.stages.discussion.state import (
    _PLAN_PATH as _DISCUSSION_PLAN_PATH,
    _PLAN_SHA as _DISCUSSION_PLAN_SHA,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_overflow as _overflow,
    models as _models,
)

log = logging.getLogger("orchestrator.workflow")


def _ended_before_the_push(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
    approved: _models._ApprovedWork,
) -> bool:
    """Whether the work this push is about ended while the tick was working.

    A record that names a pull request and cannot produce one refuses ahead
    of both endings, unlike an ABSENT field, which is an issue with nothing published.

    The CLOSE is asked last and of the process-wide latch rather than of the
    issue object, which is the snapshot the tick opened with. Last because the
    reading above it is a request, which a close can land during.
    """
    recorded = _late_gate_models._RecordedPublication.named_by(
        state.get(_pinned_keys.PR_NUMBER),
    )
    if recorded.damaged:
        log.warning(
            "issue=#%d records a pull request this build cannot read as an "
            "identity; refusing the push rather than publishing as though the "
            "issue had never opened one",
            issue.number,
        )
        return True
    number = approved.delivered_pr or recorded.number
    if number and _publication_is_over(
        gh, issue, state, number, proved=bool(approved.delivered_pr),
    ):
        return True
    if not _observations.close_observed(spec.slug, issue.number):
        return False
    log.warning(
        "repo=%s issue=#%d was observed closed before its branch was pushed; "
        "refusing the push rather than putting work on an issue nobody wants",
        spec.slug, issue.number,
    )
    return True


def _publication_is_over(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    number: int,
    proved: bool,
) -> bool:
    """Whether the pull request this push would join has ended, or could not be read to say.

    A settled `discussion` plan, merged or closed, does not count as ended: the
    implementation it licenses gets a pull request of its OWN. A pull request
    this host could not READ is refused ahead of that carve-out.

    `proved` says the number was established by the caller rather than read
    off the record, and such a one is never offered the carve-out
    (`docs/workflow.md#the-size-gate-and-the-late-adjudication` says why).
    """
    reading = _overflow._PublicationReading.taken(gh, number)
    if reading.refusal is not None:
        log.warning(
            "issue=#%d could not read pull request #%d before the push that "
            "would join it; refusing rather than publishing onto whatever a "
            "request that failed was hiding",
            issue.number, number,
        )
        return True
    if reading.state == _overflow._OPEN:
        return False
    if not proved and _is_the_discussion_plan(state, reading):
        log.info(
            "issue=#%d records plan PR #%d, which the humans have settled; "
            "publishing the implementation onto a pull request of its own",
            issue.number, number,
        )
        return False
    log.warning(
        "issue=#%d records pull request #%d, which has ended; refusing the "
        "push rather than publishing onto a publication nobody can join",
        issue.number, number,
    )
    return True


def _is_the_discussion_plan(
    state: _pinned_state.PinnedState,
    reading: _overflow._PublicationReading,
) -> bool:
    """Whether the pull request just read is the design, not an implementation.

    The same two records the stage's own terminals tell them apart by, asked
    of the reading already in hand rather than of a second fetch. A reading that
    named no head answers on the path record alone.
    """
    if state.get(_DISCUSSION_PLAN_PATH):
        return True
    plan_sha = state.get(_DISCUSSION_PLAN_SHA)
    return bool(plan_sha) and reading.head == plan_sha
