# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The guarded commit an approval's tail lands each write through, and the client its squash is handed.

`lands` commits what the tail staged under the tick-state guard
(`report_commits.ReportCommit`), decided on the records each write declares. Why
the tail writes this way, and what a write refused or never confirmed leaves for
a later tick, are in `docs/state-machine.md#pinned-state` ("Pinned state").

The squash is handed its gate with a client that passes every call through, and
guards each write of the issue's own pinned comment and hands it on, once
it lands, as the one the tail last wrote (`handoff._Held`); one that did not land is
raised with everything it took in put back (`_FollowsItsWrites.write_pinned_state`).
Why those writes have to be followed, and what a reading left advanced would
cost, are in `docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

import copy
import logging
from collections.abc import Callable
from dataclasses import replace

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import pinned_commit_models as _commit_models, report_commits as _commits
from orchestrator.workflow.late_split import collapses as _collapses, handoffs as _late_handoffs

log = logging.getLogger("orchestrator.workflow")

# The collapse a squash records ahead of its rewrite, and the handoff its tail
# records for the label move it then owes.
COLLAPSE_RECORDS = frozenset((
    _collapses.LATE_COLLAPSE_HEAD,
    _collapses.LATE_COLLAPSE_BASE_SHA,
    _collapses.LATE_COLLAPSE_COUNT,
    _late_handoffs.LATE_COLLAPSE_HANDOFF,
))


class _Unwritten(RuntimeError):
    """A squash's write not shown to land: its records moved, the comment would not read, or no commit was confirmed."""


class _FollowsItsWrites:
    """`gh` for one squash of `issue`'s branch: every call passed through, each write of its comment guarded."""

    def __init__(
        self,
        gh: GitHubClient,
        issue: Issue,
        holds: Callable[[PinnedState], bool],
        lands: Callable[[PinnedState], bool],
        held,
    ) -> None:
        self._gh = gh
        self._issue_number = issue.number
        self._holds = holds
        self._lands = lands
        self._held = held

    def __getattr__(self, name: str):
        return getattr(self._gh, name)

    def write_pinned_state(self, issue: Issue, state: PinnedState) -> PinnedState:
        """Land `state` through `lands` where `holds` lets it; a write of another issue's comment passes through.

        One `holds` refuses, or whose commit is not confirmed, raises rather than
        being taken for a write that landed, with `state`'s fields, the reading it
        is synced with, and the comment as the tail last read it each put back as
        the write found them. A `state` the refusal withheld stays withheld.
        """
        if issue.number != self._issue_number:
            return self._gh.write_pinned_state(issue, state)
        fields = copy.deepcopy(state.state_data)
        synced, comment = state.synced, self._held.comment
        if not (self._holds(state) and self._lands(state)):
            state.state_data.clear()
            state.state_data.update(fields)
            state.synced = synced
            self._held.comment = comment
            raise _Unwritten(
                f"issue #{issue.number}'s pinned comment did not take the write its squash made: it no longer "
                "carries the report, pull-request, verdict, or evidence records the squash was taken under, "
                "or the guarded commit did not land",
            )
        return state


def followed(
    gate,
    holds: Callable[[PinnedState], bool],
    lands: Callable[[PinnedState], bool],
    held,
):
    """`gate` with a client asking `holds` before each write of its issue's comment, and landing it through `lands`.

    `held` is what the tail holds (`handoff._Held`), whose last reading of the
    comment a write refused or never confirmed leaves as it found it.
    """
    return replace(gate, gh=_FollowsItsWrites(gate.gh, gate.issue, holds, lands, held))


def lands(
    gh: GitHubClient, issue: Issue, state: PinnedState, write: _commits.ReportWrite,
) -> _commit_models.CommitOutcome:
    """Commit what `state` staged as `write` over the fresh comment; the commit's outcome.

    Where it is COMMITTED `state` reads as the comment does, and is synced
    with it. Where it is not -- refused, or sent and never confirmed -- whether
    `state` is kept out of the whole-state writes behind it is
    `report_commits.ReportCommit.withholds`'s to say.
    A candidate `write.admits` refused is answered as the refusal it is
    (INADMISSIBLE), its answer kept on the outcome.
    """
    landed = _commits.ReportCommit(gh, issue, state).lands(state, write)
    if not isinstance(landed, _commit_models.CommitOutcome):
        landed = _commit_models.CommitOutcome(
            _commit_models.CommitStatus.REFUSED,
            refusal=_commit_models.CommitRefusal.INADMISSIBLE,
            inadmissible=landed,
        )
    if landed.status is not _commit_models.CommitStatus.COMMITTED:
        log.warning(
            "issue=#%d its approval's write did not land (%s); posting, relabeling, "
            "and acting on nothing behind it", issue.number, (landed.refusal or landed.status).value,
        )
    return landed
