# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Settle the size verdict, approve accepted work, or route oversized work to adjudication.

Measured and unmeasured verdicts retire their answered parks, account for
route spends, and coordinate generation retirement with publication debt.
Routing records the unpublished candidate before its notice and relabel.
What each verdict earns is in
`docs/state-machine.md#_handle_implementing-label-workflowimplementing`.
"""
from __future__ import annotations

import logging
from dataclasses import replace

from orchestrator.workflow.engine import (
    comments as _comments,
)
from orchestrator.workflow.late_split import (
    state as _late_state,
)
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.implementing import (
    late_approval_state as _late_approval_state,
    late_authority as _authority,
    late_consent as _consent,
    late_measurement_state as _late_measurement_state,
    late_park_retirement as _late_park_retirement,
    late_park_state as _late_park_state,
    late_verdict_debt as _late_verdict_debt,
    late_verdict_retirement as _late_verdict_retirement,
)
from orchestrator.workflow.stages.implementing.late_approval_reading import LateApprovalBasis
from orchestrator.workflow.stages.implementing.late_gate_models import _HELD, _Gate, _GateVerdict
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

_ROUTED_NOTICE = (
    ":triangular_ruler: this issue's committed implementation adds "
    "{additions} lines against a ceiling of {threshold}, so it is being "
    "adjudicated for its size before anything is published. Nothing has been "
    "pushed and no pull request carries it -- the commit `{candidate}` stays "
    "exactly where it is while `{label}` decides whether it ships as one "
    "change or becomes child issues."
)

# The same hold where a pull request already carries the work. What the notice
# may not repeat is the sentence above it: something HAS been pushed, and a
# reader told otherwise would go looking for a branch that is on the remote.
# What it says instead is the number the count is about -- everything the pull
# request would come to once this commit joined it -- and the head it is still
# standing on, so the diff a human opens to check the reading is the one the
# adjudication is about.
_ROUTED_ON_PUBLICATION_NOTICE = (
    ":triangular_ruler: pushing `{candidate}` would take this issue's pull "
    "request #{pull_request} to {additions} added lines against a ceiling of "
    "{threshold}, so it is being adjudicated for its size before that push. "
    "Nothing was pushed -- the pull request still stands on `{published}` and "
    "the commit stays exactly where it is while `{label}` decides whether it "
    "ships as one change or becomes child issues."
)

def _settled(gate: _Gate, generation: LateGeneration) -> bool:
    """What a measured candidate earns: adjudication, or the ordinary push.

    Strictly past the ceiling, which is the record's own comparison: a
    candidate exactly at the configured value publishes, so the trigger cannot
    move by one line when the threshold is retuned. An oversized one goes to
    the adjudication or, where an exemption already names it, waits for the
    authorization `late_consent` owns.

    A count in hand is what a measurement park was waiting for, so this is
    where one is retired -- here and at the unmeasured verdict beside it, and
    nowhere earlier.

    The record of what that park SAID goes with the flag, and it goes here
    for the same reason: every step a reading can stop at is behind this line,
    so the member describes a refusal that is over. It is dropped before the
    record is settled on rather than after, because an oversized candidate's
    record survives the settlement to be adjudicated from -- and a step a
    human was told about, carried into an adjudication where nothing is
    refusing anything, is a sentence the announce-once guard would read as
    still standing on a thread whose park this very verdict retired.
    """
    _late_park_retirement._retire_spent_park(gate.state)
    settled = _late_measurement_state._measured(generation)
    if not settled.is_oversized:
        _late_park_retirement._retire_authorized_park(gate.state)
        return _accepted(gate, settled)
    if not _authority._unauthorized_exemption(gate, settled.candidate_sha):
        return _routed(gate, settled)
    if not _consent._authorizes_the_park(gate, settled):
        return True
    return _authorized(gate, settled)


def _accepted(gate: _Gate, generation: LateGeneration) -> bool:
    """Retire the generation a small candidate never needed, and publish.

    The debt it leaves is recorded as this gate's own READING, which is what
    makes spending it a repeat rather than a bypass: the count came back at or
    below the ceiling, so nobody's permission was involved and the tick that
    comes back after a crash owes nobody a question before it pushes. The
    owner granting an approval is the only one that can say that, which is why
    the basis is written here rather than inferred by whoever reads it.
    """
    log.info(
        "issue=#%d candidate %s adds %d lines against a ceiling of %d; "
        "publishing it as one change",
        gate.issue.number, generation.candidate_sha, generation.additions,
        generation.threshold,
    )
    _late_approval_state._approve(
        gate.state,
        generation.candidate_sha,
        _late_verdict_debt._frozen_lease(gate),
        LateApprovalBasis.READING,
    )
    return _late_verdict_retirement._retired(gate, generation, _late_state.read_late_spends(gate.state))


def _authorized(gate: _Gate, generation: LateGeneration) -> bool:
    """Retire the generation an operator authorized past the ceiling, and publish.

    The debt it leaves rests on `AUTHORIZATION` rather than `READING`.

    True stops the publication, as it does everywhere else: a close ended this
    cycle inside the write, so nothing is pushed, opened, or handed on.
    """
    log.info(
        "issue=#%d publishes candidate %s at %d lines past a ceiling of %d "
        "on an operator's own authorization; retiring cycle %d ahead of it",
        gate.issue.number, generation.candidate_sha, generation.additions,
        generation.threshold, generation.cycle_id,
    )
    _late_approval_state._approve(
        gate.state,
        generation.candidate_sha,
        _late_verdict_debt._frozen_lease(gate),
        LateApprovalBasis.AUTHORIZATION,
    )
    return _late_verdict_retirement._retired(gate, generation, _late_state.read_late_spends(gate.state))


def _routed(gate: _Gate, generation: LateGeneration) -> bool:
    """Hand an oversized candidate to the adjudication, publishing nothing.

    The measurement is made durable first, because the label is what makes
    another handler read this issue: a tick that dies between the two leaves a
    live oversized generation under `workflow:implementing`, which the
    dispatcher's own relabel guard puts back where the adjudication left it.
    The reverse order would hand the coordinator an issue whose record cannot
    say what is being adjudicated.

    Nothing is pushed and no pull request is opened. The commit stays in the
    developer's worktree, which is where the adjudicator reads it and where a
    settlement that publishes it unsplit would publish it from.
    """
    log.warning(
        "issue=#%d candidate %s adds %d lines against a ceiling of %d; "
        "holding it unpublished and routing it to %s",
        gate.issue.number, generation.candidate_sha, generation.additions,
        generation.threshold, WorkflowLabel.DECOMPOSING,
    )
    # Whatever commit this issue was owed a publication for, it is not owed
    # one now: the branch carries a candidate under adjudication, and the
    # record naming it is what the coordinator reconciles from here. Left
    # standing, an approval this candidate was committed on top of would hold
    # the branch out of the base refresh for the whole adjudication and park
    # every later tick on a host that no longer has that commit.
    _late_approval_state._forget_approval(gate.state)
    _late_park_retirement._retire_superseded_park(gate.state)
    _late_verdict_debt._spent(gate)
    _late_park_state._persisted(gate, generation)
    _comments._post_issue_comment(
        gate.gh, gate.issue, gate.state, _routed_notice(generation),
    )
    gate.gh.write_pinned_state(gate.issue, gate.state)
    gate.gh.set_workflow_label(gate.issue, WorkflowLabel.DECOMPOSING)
    return True


def _unmeasured_verdict(
    gate: _Gate,
    recorded: LateGeneration,
    admitted: _GateVerdict = _HELD,
) -> _GateVerdict:
    """Publish a candidate this gate did not measure -- unless a close beat it.

    The three ways past the measurement, and they share the step that is easy
    to miss: a record may still be standing. The switch being off does not
    retire what an earlier tick froze, and an exemption names one commit
    rather than ending the generation that granted it -- so the retirement
    that has to land before the push runs here too, and with it the close
    protocol it carries. Held is the answer where a close ended the cycle: an
    issue nobody wants gets no branch, no pull request, and no relabel.

    `admitted` is the answer its caller reached, handed in whole rather than
    as loose terms: every field on it is something only that caller knows, and
    what comes back is the same answer with the hold taken off. The default is
    the empty one, which is the road that proved no commit at all.
    """
    _late_park_retirement._retire_spent_park(gate.state)
    _late_verdict_debt._supersedes_approval(gate, admitted.candidate_sha)
    if _late_verdict_retirement._superseded(gate, recorded):
        return _HELD
    _late_park_retirement._retire_authorized_park(gate.state)
    _late_verdict_debt._owed_by_an_unmeasured_push(
        gate, admitted.candidate_sha, _late_verdict_debt._frozen_lease(gate), admitted.basis,
    )
    return replace(admitted, held=False)


def _routed_notice(generation: LateGeneration) -> str:
    """What the hold tells the thread, on the side of publication it is on.

    The record is what decides, rather than the caller: a generation carrying
    the publication group was entered on work the remote already has, and one
    without it was entered before anything went out. Read off the group as a
    whole, so a half-damaged one describes the hold it can actually vouch for
    instead of naming a pull request the record cannot show.
    """
    if not generation.publication.is_complete:
        return _ROUTED_NOTICE.format(
            additions=generation.additions,
            threshold=generation.threshold,
            candidate=generation.candidate_sha,
            label=WorkflowLabel.DECOMPOSING,
        )
    return _ROUTED_ON_PUBLICATION_NOTICE.format(
        additions=generation.additions,
        threshold=generation.threshold,
        candidate=generation.candidate_sha,
        pull_request=generation.publication.published_pr_number,
        published=generation.publication.published_sha,
        label=WorkflowLabel.DECOMPOSING,
    )
