# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Keep a close read while another poller holds the issue, tied to a cycle only by proof.

A contender writes nothing, so the latch is the whole of what it keeps. What
ties it to a cycle, and when it is held unresolved instead, is in
`docs/state-machine.md#per-tick-flow-workflowengineticktick`.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.issues import issue_is_closed
from orchestrator.github.pinned_state import PinnedState
from orchestrator.scheduler import claim_notes as _claim_notes
from orchestrator.workflow.engine import observations as _observations, record_admission as _record_admission
from orchestrator.workflow.late_split import endings as _endings, state as _late_state
from orchestrator.workflow.stages.decomposition import late_close_reading as _late_close_reading

log = logging.getLogger("orchestrator.workflow")

# How many issue reads a contender takes behind its record, waiting for the
# record to name the same cycle either side of one.
_CONFIRMING_READS = 3

# What a contender does over a record admission refuses.
_CLOSE_UNTIED = f"tying the close it read to no cycle, {_record_admission.LEFT_STANDING}"


def _kept_contended_close(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue,
) -> None:
    """Keep a close this poll read on an issue whose writer claim it was refused.

    Latched in this process and nowhere else: the receipt that would make it
    durable is a post, and a post is the holder's to make. Which closes add
    nothing, and which are held UNRESOLVED, is in the section the module links.
    Every latch it keeps is a `fresh` reading.

    The holder's retirement note is asked before the first read and again
    behind each issue read and admitted record read, for a holder that entered its
    retirement window meanwhile -- and every note found is kept for the rest of
    the reads, since a holder that lets go during them stamps its release over
    the note it left, and a confirmation that forgot it would read the retired
    cycle as ending nothing. A holder that notes and lets go between two asks
    leaves no note any of them sees, which is why a record that stops naming
    its cycle is held unresolved rather than read as ending nothing.
    """
    issue_number = int(issue.number)
    notes = {_claim_notes.noted_retirement(gh.repo_id, issue_number)}
    try:
        cycle, standing = _read_behind_the_record(gh, spec, issue, notes)
    except Exception:
        log.exception(
            "repo=%s issue=#%d observed closed while its writer claim was "
            "refused, and it could not be confirmed behind its record; holding "
            "the observation unresolved for the next pass that holds the claim",
            spec.slug, issue_number,
        )
        _observations.observe_close(spec.slug, issue_number, fresh=True)
        return
    if cycle is None:
        return
    _observations.observe_close(spec.slug, issue_number, fresh=True)
    if not standing:
        log.info(
            "repo=%s issue=#%d observed closed while its writer claim was "
            "refused, and open again behind its record; holding the "
            "observation unresolved, since cycle %d may have started after it",
            spec.slug, issue_number, cycle,
        )
        return
    _observations.scope_close(spec.slug, issue_number, cycle)
    log.info(
        "repo=%s issue=#%d observed closed, but its writer claim was refused; "
        "holding the observation of cycle %d and sweeping it on the next "
        "polling pass",
        spec.slug, issue_number, cycle,
    )


def _read_behind_the_record(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, notes: set[int | None],
) -> tuple[int | None, bool]:
    """The cycle a close on the issue's record ends, and whether the issue still reads closed behind it.

    The answer stands only where the record read behind the
    issue ends the cycle the one before it did; otherwise the newer record is
    taken as the first and the issue read again behind it. A record that never
    holds still across `_CONFIRMING_READS` issue reads raises, holding the
    close unresolved rather than tying it to a cycle no read confirmed -- and
    so does one that named a cycle and names none behind the next issue read,
    since the close standing there may be that cycle's. `notes` gathers every
    retirement note found on the claim along the way.
    """
    issue_number = int(issue.number)
    cycle = _ended_cycle(gh, spec, issue_number, gh.read_pinned_state(issue), notes)
    for _ in range(_CONFIRMING_READS):
        standing = issue_is_closed(gh.get_issue(issue_number))
        notes.add(_claim_notes.noted_retirement(gh.repo_id, issue_number))
        confirmed = _ended_cycle(gh, spec, issue_number, gh.read_pinned_state(issue), notes)
        if confirmed == cycle:
            return cycle, standing
        if confirmed is None:
            raise RuntimeError(f"issue #{issue_number}'s record stopped naming cycle {cycle} behind an issue read")
        cycle = confirmed
    raise RuntimeError(f"issue #{issue_number}'s record moved behind every issue read")


def _ended_cycle(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    state: PinnedState,
    notes: set[int | None],
) -> int | None:
    """Which cycle a close on this record would end, as a contender can see it.

    The record's own answer, as an ordinary poll takes it. Where the record
    names no cycle at all, the holder may be retiring one, so the cycle the
    record says a retirement last dropped stands in -- but only where a note
    this refusal found on the claim agrees, or a close this process already
    holds is scoped to that cycle. The note standing behind the read of `state`
    joins `notes` first.

    A record admission refuses raises instead, since it reads back with no
    cycle, and the close is held unresolved for the pass under the claim, which
    refuses the record in turn.
    """
    if _record_admission.refuses(state, _CLOSE_UNTIED):
        raise RuntimeError(f"issue #{issue_number}'s record is one admission refuses")
    notes.add(_claim_notes.noted_retirement(gh.repo_id, issue_number))
    cycle = _late_close_reading._ending_cycle(spec, issue_number, state)
    if cycle is not None or _late_state.read_late_generation(state).is_present:
        return cycle
    retired = _endings.read_retired_cycle(state)
    if retired is None or retired not in notes:
        return None
    return retired
