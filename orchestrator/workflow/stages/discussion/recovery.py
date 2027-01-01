# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Carrying a publication a tick died in the middle of to an ending.

While the publication marker stands it answers for the branch itself. What each
reading of it means, and why it is taken ahead of the turn-taking gate, is in
`docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`").
"""
from __future__ import annotations

import logging

from orchestrator.git import branch_transport as _branch_transport
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.github import pull_request_reads as _pr_reads
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.stages.discussion import (
    artifact as _artifact,
    models as _models,
    publication as _publication,
    publication_parks as _publication_parks,
    records as _records,
    session as _session,
    settled_prs as _settled_prs,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")


def _finish_interrupted_publication(run: _models._DiscussionRun) -> bool:
    """Settle a publication a tick died in the middle of; whether the tick ends there.

    One parked as a failed push is left to the reply that park asks for.
    """
    if run.state.get(_pinned_keys.PARK_REASON) == _state._DISCUSSION_PUSH_FAILED:
        return False
    return _settle_pending_publication(run)


def _settle_pending_publication(
    run: _models._DiscussionRun, replies: tuple = (),
) -> bool:
    """Carry a publication THIS stage began as far as this tick can, or answer False.

    False means no publication is left in flight and the caller's own reading
    of the branch is what applies. `replies` is the batch that drove this tick,
    staged as consumed only where the commit the marker names is handed back to
    `publication._publish_plan`.
    """
    in_flight = run.state.get(_state._PUBLISHING_SHA)
    if not in_flight:
        return False
    artifact = _artifact._plan_artifact(run)
    if artifact.head_sha == str(in_flight) and artifact.publishable:
        _session._consume_replies(run, list(replies))
        _publication._publish_plan(run, artifact)
        return True
    return _settle_moved_marker(run, artifact, str(in_flight))


def _settle_moved_marker(
    run: _models._DiscussionRun,
    artifact: _models._PlanArtifact,
    in_flight: str,
) -> bool:
    """Decide a marker whose commit the checkout cannot publish; False only once spent.

    A pull request found merged, or open on a head built past the commit, goes to
    `_record_landed_plan`, and a lookup GitHub could not answer holds. Behind both, a
    checkout back at the round's anchor where `_publication_on_the_branch` answers
    False is taken for an operator's reset and spends the marker. Otherwise a pull
    request found closed goes to `_record_landed_plan` too, and anything else is
    refused.
    """
    landed = _settled_prs._settled_plan_pr(run, artifact, in_flight)
    if landed is _pr_reads.PR_LOOKUP_UNREADABLE:
        log.warning(
            "issue=#%s holding a publication in flight on %s: GitHub could "
            "not say whether it is already on a pull request",
            run.issue.number, in_flight,
        )
        return True
    if landed is not None and run.gh.pr_state(
        landed,
    ) != _settled_prs._CLOSED_PR_STATE:
        _records._record_landed_plan(run, artifact, landed)
        return True
    published = _publication_on_the_branch(run, artifact, in_flight)
    if not published and artifact.head_sha == str(
        run.state.get(_state._ROUND_SHA) or "",
    ):
        # Cleared rather than refused on, or the refusal would hold the
        # conversation shut against the reset it asked for -- and staged, so
        # whatever this tick writes next carries it.
        run.state.set(_state._PUBLISHING_SHA, None)
        return False
    if landed is not None:
        _records._record_landed_plan(run, artifact, landed)
        return True
    _refuse_stale_publication(run, artifact, in_flight, published)
    return True


def _publication_on_the_branch(
    run: _models._DiscussionRun,
    artifact: _models._PlanArtifact,
    in_flight: str,
) -> bool:
    """Whether the remote branch is taken as still carrying the commit the marker names.

    False where the remote has no such branch, or an ancestry walk does not find
    the commit behind its tip, a walk git failed among those.

    A remote that could not be asked, or a tip nothing could bring into this
    store, establishes nothing and answers True: a record dropped on a reading
    nobody could take is a plan nothing goes looking for again.
    """
    remote_tip = _branch_transport._remote_branch_tip(
        run.spec, artifact.worktree, artifact.branch,
    )
    if remote_tip is None:
        return True
    if not remote_tip:
        # Not a merge that took the branch with it: the caller records that
        # pull request rather than asking this.
        return False
    if remote_tip == in_flight:
        return True
    if not _artifact._readable_remote_tip(run, artifact, remote_tip):
        return True
    return _verification_probes._commit_contains(
        artifact.worktree, in_flight, remote_tip,
    )


def _refuse_stale_publication(
    run: _models._DiscussionRun,
    artifact: _models._PlanArtifact,
    in_flight: str,
    published: bool,
) -> None:
    """Park the publication in flight as stale, unless that park already stands."""
    if run.state.get(_pinned_keys.PARK_REASON) == _state._DISCUSSION_STALE_PUBLISH:
        return
    _publication_parks._park_stale_publication(
        run, artifact, in_flight, published,
    )
