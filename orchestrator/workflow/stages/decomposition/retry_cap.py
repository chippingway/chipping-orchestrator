# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The spent-budget park an initial decomposition meets, and what lifts it.

A `decomposing` tick has three roads that would walk straight past a park, and
each of them is right for the park it was written against. The drift reset
wipes the manifest and clears the flags on a body edit, because an issue whose
requirements moved has to be re-planned against the new ones. The kill switch
clears the same flags and hands the issue to implementation, because an issue
nobody is decomposing any more belongs there. The awaiting-human resume reads
any trusted reply as the answer the issue was stopped for, because that is
what an agent's question is waiting on.

None of the three is an answer to THIS park. What its notice asked for is a
human deciding to spend more of this issue's day on it, and an edited body, a
setting an operator changed, and "any update?" are none of them -- so the park
is asked ahead of all three, and while it stands the tick ends here. Nothing
is spawned and nothing is written, which is what leaves the manifest, the
children already open on GitHub, the locked decomposer session and its spec,
the recorded pull request, and a late generation's whole record exactly as the
park found them. The refusal is still recorded, because a park nobody can see
going on refusing is one an operator reads as a workflow that stopped for no
reason.

The one thing that lifts it is a trusted `/orchestrator continue`: the renewal
the notice itself asks for, and the only reading of a thread that means "spend
another attempt here". The command is taken with whatever else the comment
carries -- a decision that arrives with an explanation is still the decision,
and the explanation reaches the fresh decomposer through the prompt's own
comment context -- while an untrusted account's copy of it buys nothing, since
what it would buy is agent time on somebody else's word.

A park taken in place of the fresh spawn a parked edit bought is bounded, so
its boundary stays below the replies that edit's read held, which no run read
-- and the stage-entry replay of its notice is bounded the same way
(`_replay_owed_notice`). Those replies predate the park's question, so the
command is read past the newest comment of ours as well as past the boundary.
The command moves no boundary either, so those replies and its own words reach
the fresh spawn it buys through that tick's one frozen read (`replies.py`),
whole, and are consumed only by a run that read them.

What one command buys is one attempt. `_grant_continuation` clears the park
and writes the grant down, and the tick falls through to the fresh spawn,
which spends it at the same gate that refused the last one. The grant
is durable before the spawn and the spend is not: a tick that dies -- or a run
a pause or a shutdown declines -- between the two leaves the attempt where the
human put it, unspent.

The hold itself -- the owed notice asked about before the thread is read,
the command looked for, the grant, the refusal recorded -- is the engine's
(`retry_hold`). What is here is this stage's answers to it: the replies that
count, the session a grant retires, and the write that lands both.
"""
from __future__ import annotations

from functools import partial

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.comments import filter_trusted
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    park_watermarks as _park_watermarks,
    retry_budget as _retry_budget,
    retry_hold as _retry_hold,
)
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.stages.decomposition import (
    late_relabel as _late_relabel,
    session as _session,
)


def _replay_owed_notice(gh: GitHubClient, issue: Issue, state: PinnedState) -> None:
    """Say the sentence a stranded retry-cap park still owes, bounded on an initial decomposition.

    The park an initial decomposition takes in place of the fresh spawn a
    parked edit bought is bounded, since the replies that edit's read held
    are below its notice and no run read them; a write lost behind that
    notice is repaired here, on the next tick, and has to stop where the
    delivery stopped rather than ratchet over them. A late adjudication's
    park is its road's own, and is replayed as that road delivers it.
    """
    initial = not _late_relabel._adjudication_is_live(_late_state.read_late_generation(state))
    with _park_watermarks.bounded_parks(initial):
        _retry_budget._replay_owed_notice(gh, issue, state)


def _park_owns_the_tick(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Whether a standing retry-cap park stops this tick where it is.

    The shared hold's question (`retry_hold.park_owns_the_tick`), asked with
    this stage's answers. True is the whole tick: the caller returns, having
    neither read a body, reconciled a manifest, routed a kill switch, nor
    resumed a session. False means either that this issue is not parked on
    its budget at all, or that a human has just bought it another attempt,
    already durable.
    """
    return _retry_hold.park_owns_the_tick(gh, issue, state, _retry_hold.RetryHold(
        role="decomposer",
        replies=partial(_trusted_replies, gh, issue, state),
        retire=partial(_retire_with_the_park, state),
        persist=partial(gh.write_pinned_state, issue, state),
    ))


def _retire_with_the_park(
    state: PinnedState, answered: list, reading: object,
) -> None:
    """Retire what a grant takes down beside the park.

    The grant moves no reply boundary, so neither the replies it was bought
    with nor the reading beside them are consumed here. The comments it was
    read out of -- the command, whatever its comment carries beside it, and
    every reply a bounded park held below its notice -- are what the attempt
    is spent on, so they stay past the boundary for the fresh spawn it buys:
    each tick spending the attempt reads its thread once
    (`replies.reads_the_thread`), hands them to the decomposer whole, and
    settles them only where its run read them. Consumed here, a reply the
    park held would reach that spawn only through the excerpt a decompose
    prompt cuts its thread to, and a run a pause or a refused launch declined
    would leave it consumed unread. Left there, the command buys nothing
    twice: with the park lifted nothing reads the thread for it, and the next
    park's question is asked above it.

    The decomposer session goes with the park. What the attempt buys is the
    fresh spawn the budget refused, and that spawn pins an id of its own only
    when the backend hands one back -- so an id left standing here is one a
    reply after a timeout or a question would resume, replaying the
    conversation that ran out of budget instead of the one a human paid for.
    The spec stays: a fresh spawn still has to land on the CLI this issue is
    locked to.

    Mutates in memory only; the grant and the retirement land in the one
    write the hold persists.
    """
    _session._retire_decomposer_session(state)


def _trusted_replies(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> tuple[list, None]:
    """What trusted humans have said since this park put its question.

    Read past the reply boundary, and then past the newest comment of ours on
    it: the boundary of a park taken in place of the fresh decomposition a
    parked edit bought stays below the replies that edit's read held, since no
    run read them (`replies.py`), and stands below this park's own notice too.
    Those replies were written before the question was asked, so none of them
    -- a bare `/orchestrator continue` among them -- is an answer to it. A park
    whose notice the boundary already stands on reads exactly what it always
    read. Nothing else is cut from the read: the grant spends no part of it.
    """
    thread = _retry_hold.read_or_hold(issue, partial(
        gh.comments_after, issue, state.get(_pinned_keys.LAST_ACTION_COMMENT_ID),
    ))
    if thread is None:
        return [], None
    ours = _comments._orchestrator_ids(state)
    asked = max(
        (seen.id for seen in thread if seen.id in ours),
        default=0,
    )
    return filter_trusted([seen for seen in thread if seen.id > asked]), None
