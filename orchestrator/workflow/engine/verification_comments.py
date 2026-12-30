# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The verification artifact published as tracked orchestrator output.

A caller publishes through here rather than straight at the client, so that the
artifact's comment id, where it reads, is offered to the ledger beside the marker its
rendering carries. What each of the two is for is
`github/pull_request_verification`'s.

A guarded write of the ledger lays this domain's entries over the ledger the
comment carries when the write lands (`MERGED_LEDGER`) rather than putting back
the ledger the tick read. What the ledger keeps, of an offered id or a merged one, is
`comments._track_orchestrator_comment`'s.

The transaction an artifact is published for is in
`docs/state-machine.md#pinned-state` ("The verification-evidence transaction").
"""
from __future__ import annotations

from types import MappingProxyType
from typing import Any

from github.Issue import Issue
from github.PullRequest import PullRequest

from orchestrator.github import pull_request_reports as _pr_reports
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.verification_artifacts import VerificationArtifact
from orchestrator.typed_values import pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    pinned_adoption as _adoption,
    pinned_commit as _commit,
    pinned_commit_models as _commit_models,
    verification_durable as _durable,
)


def _publish_verification_artifact(
    gh: GitHubClient,
    pr: PullRequest,
    state: PinnedState,
    artifact: VerificationArtifact,
) -> _pr_reports.ReportLookup:
    """Publish one verification artifact onto `pr` and offer its comment id to the ledger.

    Offered where the reading shows the artifact on the thread and its id
    was read, a retry that finds an earlier post included, for the reason
    `report_publishing._publish_developer_report` offers a report's. On `state`
    only: committing it is `verification_settling`'s.
    The id is the one the lookup resolved (`ReportLookup.landed_id`).

    The marker is not appended here: the artifact's own format carries it
    (`verification_artifacts`).
    """
    lookup = gh.publish_verification_artifact(pr, artifact)
    posted_id = lookup.landed_id
    if lookup.presence is _pr_reports.ReportPresence.PRESENT and posted_id is not None:
        _comments._track_orchestrator_comment(state, posted_id)
    return lookup


def records_the_artifact(
    gh: GitHubClient, issue: Issue, state: PinnedState, comment_id: int,
) -> bool:
    """Offer `comment_id`, the artifact's, to the ledger in a commit of its own; True holds the tick.

    For a settlement that did not land: the artifact was posted all the
    same, and the tick that next proves the world may defer before it ever
    reads the thread again. Guarded by nothing but the comment `state` was
    read from, since recording our own comment is right whatever else moved.
    Where it lands, a copy of the reading it landed as becomes the state in
    hand (`pinned_adoption.adopts`). Where it does not, whether the tick holds is
    `verification_durable.refusal_of`'s to say, and the id is left for a retry
    that finds the post to offer again.
    """
    guard = _commit_models.PinnedCommit.capture(state, owned=MERGED_LEDGER)
    staged = PinnedState(state_data=dict(state.state_data))
    _comments._track_orchestrator_comment(staged, comment_id)
    outcome = _commit.commit(gh, issue, guard, staged.state_data, MERGED_LEDGER)
    if outcome.status is _commit_models.CommitStatus.COMMITTED:
        _adoption.adopts(state, outcome.reading)
        return False
    return _durable.refusal_of(outcome).holds


def _merged_ledger(fresh: Any, _captured: Any, staged: Any) -> Any:
    """The ledger `fresh` carries, with every comment id the caller staged tracked onto it.

    Every id rather than only the ones the caller added, for the reason
    `comments._track_orchestrator_comment` gives.
    """
    return _tracked(fresh, staged).get(_comments._ORCH_COMMENT_IDS, _commit_models.ABSENT)


def _reserved_ledger(fresh: Any, captured: Any, _staged: Any) -> Any:
    """The ledger `fresh` carries, every comment id the capture held tracked onto it, and one more entry reserved.

    For a measurement taken before the post, of the entry the artifact's id
    will take. The slot is chosen against this merged ledger rather than the
    reading the caller staged over, for the reason
    `comments._reserve_comment_slot` gives.
    """
    ledger = _tracked(fresh, captured)
    _comments._reserve_comment_slot(ledger, _pinned_values.MAX_RECORDED_NUMBER)
    return ledger.get(_comments._ORCH_COMMENT_IDS)


def _tracked(fresh: Any, offered: Any) -> PinnedState:
    """A state carrying the ledger `fresh`, with every whole number `offered` holds tracked onto it."""
    merged = PinnedState(state_data={})
    if fresh is not _commit_models.ABSENT:
        merged.set(_comments._ORCH_COMMENT_IDS, fresh)
    entries = offered if isinstance(offered, list) else []
    _comments._track_orchestrator_comment(merged, *(
        entry for entry in entries if _pinned_values.whole_number(entry)
    ))
    return merged


# The comment-id ledger as a guarded write of this domain commits it: merged
# over the fresh one rather than staged whole.
MERGED_LEDGER = MappingProxyType({_comments._ORCH_COMMENT_IDS: _merged_ledger})

# The same ledger as a measurement ahead of the post prepares it: merged over
# the fresh one, with the artifact's entry reserved against the result.
RESERVED_LEDGER = MappingProxyType({_comments._ORCH_COMMENT_IDS: _reserved_ledger})
