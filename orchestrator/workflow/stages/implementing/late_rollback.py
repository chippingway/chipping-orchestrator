# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One handoff into the publication seam, and what it is held across.

The seam's refusals park under reasons of their own and move the watermark
past whatever they find, so the park is held across the call and put back
after it, and held on the RECORD rather than in the frame that made the
call. Why, and how the reply that ended the park is spent, is on
`docs/state-machine.md#pinned-state` ("Held authorization park" and "Held
authorization reading").
"""
from __future__ import annotations

import logging
import secrets

from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import paths as _worktree_paths
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.stages.implementing import (
    candidate_recovery as _candidate_recovery,
    checkout_recovery as _checkout_recovery,
    late_authorship as _authorship,
    late_command as _late_command,
    models as _models,
    session_read as _session_read,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

# What the recovered work is described as where the seam wants a run to
# dispose. No agent produced it: what this hands over is a commit an
# operator authorized, and the sentence says which road it came down.
_AUTHORIZED_RECOVERY = (
    "(orchestrator recovery: publishing the candidate an operator authorized)"
)

# What says who is waiting on this issue and for what, plus how far the thread
# they are waiting on has been read. The three travel together because a park
# put back without its watermark is one whose command has been consumed.
_PARK_FIELDS = (
    _state._AWAITING_HUMAN,
    _state._PARK_REASON,
    _state._LAST_ACTION_COMMENT_ID,
)


def _restores_the_held_park(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Take this park back off the seam, on the record rather than in memory.

    Owning the tick is the point of returning True. What this restores is the
    world the next poll is supposed to read, and acting on it in the same
    breath would act on a reading taken before any of it was true.

    The boundary staged beside the park is DROPPED rather than spent, on the
    same reading of what this record means. The write that publishes spends it
    ahead of the label, so one still standing under a held park is a reading
    whose call never got there -- and consuming to it would take the very
    command being put back.
    """
    held = state.get(_state._HELD_PARK)
    if not isinstance(held, dict) or not held:
        return False
    log.info(
        "issue=#%d comes back to a handoff that never finished; putting the "
        "park, its reason and its watermark back where the seam found them "
        "so a decision already made is not asked for twice", issue.number,
    )
    for field in _PARK_FIELDS:
        state.set(field, held.get(field))
    state.set(_state._HELD_PARK, None)
    state.set(_state._HELD_COMMAND, None)
    gh.write_pinned_state(issue, state)
    return True


def _settles_the_park(
    issue: Issue, state: PinnedState, held: dict,
) -> None:
    """What the seam's outcome leaves of this park, and of the reply behind it.

    The park, its reason and its watermark go back exactly as this call
    found them wherever it did not publish, whatever the record says now and
    whatever the seam refused for. The notice the seam posted stays on the
    thread, which is what tells the operator what to fix, and the boundary
    staged beside the park is DROPPED rather than spent: consuming to it would
    take the very command being put back.
    """
    if state.get(_state._HELD_PARK) is None:
        return
    log.info(
        "issue=#%d came back from the publication seam with nothing "
        "published (%s); putting the park, its reason and its watermark back "
        "where the seam found them so a decision already made is not asked "
        "for twice",
        issue.number, state.get(_state._PARK_REASON) or "no park at all",
    )
    for field in _PARK_FIELDS:
        state.set(field, held.get(field))
    state.set(_state._HELD_COMMAND, None)


def _holds_what_the_call_may_lose(
    state: PinnedState, held: dict, answer: _late_command._Answer | None,
) -> None:
    """Write down what the seam can take from this park before it is entered.

    A tick with no reply to spend records no boundary, which is the road a
    receipt still owed comes down. Its handoff has a park to put back and
    nothing to consume, and a boundary written from nothing would be one the
    next reading is measured against.
    """
    state.set(_state._HELD_PARK, held)
    state.set(
        _state._HELD_COMMAND, None if answer is None else answer.watermark,
    )


def _publishes_under_the_park(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    answer: _late_command._Answer | None,
) -> None:
    """Hand the committed work to the seam, and keep this park whatever it does.

    The checkout is named here rather than handed in, and that is not a
    convenience: the guard above read a tree, and the seam reads it again, so
    nothing about the earlier reading survives the call. What both name is the
    same path, which is a fact about this issue rather than about either read.
    """
    held = {key: state.get(key) for key in _PARK_FIELDS}
    # All three go down BEFORE the call, because every window it opens is
    # already open by the time it returns: the seam writes its own refusal,
    # posts its own first sentence, and moves the label before anything here
    # gets an answer back. What the park WAS is what a later poll puts back;
    # how far its reading got is what the write past the label spends; and the
    # commitment is what a later poll finds the sentence by, which it can only
    # do if it was recorded before the seam could say anything at all.
    #
    # The sentences after the first mint and record their own, one at a time,
    # inside the client below: a single secret could not tell two of our own
    # apart afterwards.
    opening = secrets.token_hex(_authorship._PROOF_BYTES)
    _holds_what_the_call_may_lose(state, held, answer)
    _authorship._records_a_commitment(state, _authorship._commits_to(opening))
    gh.write_pinned_state(issue, state)
    saying = _authorship._StampsWhatItPosts(gh, issue, state, opening)
    _candidate_recovery._publish_committed_work(
        saying, spec, issue, state,
        _models._RecoveredWork(
            AgentResult(
                session_id=_session_read._read_dev_session(state).session_id,
                last_message=_AUTHORIZED_RECOVERY,
                exit_code=0,
                timed_out=False,
                stdout="",
                stderr="",
                invoked=False,
            ),
            _worktree_paths._worktree_path(spec, issue.number),
            _checkout_recovery._the_parked_candidate(state),
        ),
    )
    _settles_the_park(issue, state, held)
    # The held park goes; the receipts do NOT. Each is dropped by the write
    # that records the id of the comment it went out on, so one still standing
    # here is a sentence of ours the seam said and no id accounts for -- the
    # one API call a crash can land in. Cleared with the park, nothing would
    # ever put that comment in the authorship ledger, and the next poll reads
    # the orchestrator's own notice as a human asking for a change: a
    # developer paid to answer it, and the watermark moved past whatever a
    # human wrote underneath. What answers them instead is the repair the next
    # poll runs ahead of its own routing.
    state.set(_state._HELD_PARK, None)
    saying.forgets_an_unspoken_promise()
    gh.write_pinned_state(issue, state)
