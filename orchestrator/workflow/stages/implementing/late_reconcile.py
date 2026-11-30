# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Reconcile unfinished publication on an existing pull request before dispatch.

The gate can resume an interrupted measurement, publish a fixing revision
returned by decomposition, or retry an approved push. Fixing handles its
own missing report. A stranded reading, unusable checkout or damaged record
holds the stage until the operator restores the evidence.

This dispatch seam also reports a settled transfer whose tick stopped after
recording its receipt.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.git.worktrees import naming as _naming, paths as _worktree_paths
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.late_split import models as _late_models, state as _late_state
from orchestrator.workflow.stages.implementing import (
    late_claims as _claims,
    late_debt as _debt,
    late_park_notices as _late_park_notices,
    late_park_retirement as _late_park_retirement,
    late_push as _push,
    late_records as _records,
    late_terminal as _terminal,
    late_transfer_telemetry as _transfer_telemetry,
)
from orchestrator.workflow.stages.implementing.late_gate_models import _Entered, _Gate, _Spends
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


# What the absent-checkout refusal is logged and reported as: not a reading
# that failed but one there is nowhere to take.
_ABSENT_CHECKOUT = "the checkout the frozen pair names is not on this host"


# What the stranded-reading refusal is logged and reported as.
_STRANDED_READING = "the frozen pair was entered on a stage this issue left"


_STRANDED_READING_PARK = (
    "{mentions} the publication of `{candidate}` belongs to `{frozen}`. "
    "Restore that label to finish publishing the frozen candidate on its recorded pull request. "
    "The issue is currently on `{label}`."
)


_ABSENT_CHECKOUT_PARK = (
    "{mentions} this issue froze `{candidate}` for pull request #{number} and "
    "has no checkout to measure it in, so nothing has been pushed and no "
    "stage has run over it: a candidate whose cumulative size is unknown is "
    "not a small one. The commit is on whichever host made it. Restore that "
    "worktree -- or repair the pinned comment if the work is gone -- and the "
    "same pair is measured again."
)


def _reconciles_published_work(
    gh: GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    label: WorkflowLabel | None,
    state: PinnedState,
) -> bool:
    """Finish the recorded stage's publication before running its handler.

    A frozen pair with no count resumes measurement. A fixing revision returned
    within the ceiling already has a count and reuses it on its recorded PR.
    After approval the durable commit and lease survive retirement of the pair.
    Both paths check the checkout and publication before sending the commit.

    A landed push or a fix awaiting its report lets the stage run. Terminal
    issues, foreign checkouts and unreadable claims go through their existing
    guards before recovery acts. A settled split leaves its PR coordinates for
    the umbrella and can release a measurement park left over from adjudication.

    A settled transfer can also owe a telemetry record even after its push has
    landed. Reporting it here covers a crash before any stage was dispatched.
    """
    gate = _records._gate(
        gh, spec, issue, state,
        _worktree_paths._worktree_path(spec, issue.number),
    )
    recorded = _late_state.read_late_generation(state)
    owed = _debt._owes_a_published_push(label, state)
    if owed or recorded.publication.source_stage == WorkflowLabel.FIXING:
        state.guard_writes = True
    _transfer_telemetry._reports_a_settled_transfer(gate)
    damage = _claims._unreadable_record(label, state)
    if not damage and not owed and not _claims._awaits_publication(recorded, label):
        if _late_park_retirement._retire_settled_park(state, recorded):
            log.info(
                "issue=#%d carried a measurement park over a split that has "
                "already become children; clearing it and letting the "
                "label's own handler run",
                issue.number,
            )
            gh.write_pinned_state(issue, state)
        return False
    answered = _terminal._answered_ahead(gh, spec, issue, state)
    if answered is not None:
        return answered
    if damage:
        return _claims._parks_the_damage(gate, damage)
    if owed:
        return _debt._publishes_the_debt(gate, label)
    return _answers_the_frozen_pair(gate, recorded, label)


def _answers_the_frozen_pair(
    gate: _Gate,
    recorded: _late_models.LateGeneration,
    label: WorkflowLabel | None,
) -> bool:
    """Take the reading a pair frozen and never counted is owed, or refuse it.

    Scoped by the record rather than by the label the issue happens to wear:
    only one recorded against the stage this issue is ON may be re-entered
    here, since a pair frozen on `fixing` and read while the issue sits
    somewhere else would be measured under a publication it was never taken
    on. And there is nothing to measure without a checkout, which is its own
    refusal rather than a reason to let the stage carry on.
    """
    if recorded.publication.source_stage != label:
        return _stranded_reading(gate, recorded, label)
    if not gate.worktree.exists():
        return _absent_checkout(gate, recorded)
    log.info(
        "issue=#%d settling a frozen candidate for pull request #%d before the stage runs",
        gate.issue.number, recorded.publication.published_pr_number,
    )
    return _settles_the_frozen_pair(gate, recorded)


def _settles_the_frozen_pair(
    gate: _Gate, recorded: _late_models.LateGeneration,
) -> bool:
    """Take the reading the crash interrupted, and spend what it earns.

    The whole gated call rather than its answer alone, because an allowed
    candidate earns a PUSH and this is the tick that owes it. Read for the
    answer only, the record retires naming a commit still owed a publication
    and the handler below runs over a pull request that never received it: the
    reviewer is spawned again over the head it already rejected, and an
    approval past that finds one commit on the branch, squashes nothing, and
    hands an unpushed head to the docs pass -- which reads it as recovered
    work and skips the pass it was relabelled for.

    False lets the handler run after the push has landed and its receipt
    is written. It also lets the fixing handler obtain a missing developer
    report. That hold occurs before measurement, so the pair stays frozen
    and the commit stays local. Other gate holds and failed pushes return
    True and stop dispatch.

    What the hold owed is read BEFORE the call, because the retirement an
    allowed candidate earns drops the record those fields were written beside
    -- read after it they are gone. Which event closes them differs by exit: a
    routed hold spends inside the gate, ahead of the relabel it makes, and an
    allowed candidate is closed by the push it earns.

    That push carries them, in the write the receipt already makes rather than
    in one behind it. There is no tick behind this push to do the closing, so
    a second write is a window: a process dying in it comes back to a
    published commit, a paid debt, and an uncounted round with nothing left on
    the comment saying one was owed. Every gated push closes what its caller
    owed the same way and for the same reason; what is particular here is only
    where the pairs come FROM -- the record, since no run behind this tick
    could re-derive them.
    """
    owed = _Spends(fields=_late_state.read_late_spends(gate.state))
    published = _push._publishes(
        gate,
        _naming._resolve_branch_name(
            gate.state, gate.spec, gate.issue.number,
        ),
        # What the tick that froze this pair said its hold owed. Restored
        # rather than re-derived, because there is no run behind this one to
        # derive it from: the reviewer round a fix spends, the bookmarks a
        # consumed batch clears, the head a finished docs pass produced, the
        # outcome a resolution earned. Without it an oversized retry routes to
        # the adjudication having closed none of it, and the stage the
        # settlement hands back to reruns a developer over feedback that was
        # already answered.
        _Entered(
            # The reading this call is answering is the one the pinned record
            # names, which is what the switch has nothing left to say about:
            # publishing the head here would publish the very commit whose
            # reading somebody asked for.
            reconciling=True, answering=True, spends=owed,
        ),
        check_fix_report=recorded.publication.source_stage == WorkflowLabel.FIXING,
    )
    if published.needs_report:
        return False
    if published.held:
        # No handler runs behind this, so the write the park's own caller
        # would have made is this owner's: a park posts its notice and leaves
        # the flags in memory, and one that never reached the pinned comment
        # is a mention nobody can answer on an issue nothing is waiting on.
        gate.gh.write_pinned_state(gate.issue, gate.state)
        return True
    if not published.landed:
        _debt._park_failed_push(gate, recorded)
        return True
    return False


def _holds_absent_checkout(
    gh: GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    state: PinnedState,
) -> bool:
    """Whether a frozen pair with no checkout stops a publication outright.

    The dispatcher asks the same question ahead of every handler, and this is
    the answer for the seam that reaches a missing checkout on its own: a
    publication that finds no worktree has always simply not published, and
    with a pair frozen and never counted that is not enough. The caller's next
    move -- the no-feedback bounce's relabel -- would hand the reviewer a head
    the pull request never received on a candidate nobody has read the size
    of, so the tick stops here instead.
    """
    recorded = _late_state.read_late_generation(state)
    if not _claims._awaits_publication(recorded, gh.workflow_label(issue)):
        return False
    return _absent_checkout(
        _records._gate(
            gh, spec, issue, state,
            _worktree_paths._worktree_path(spec, issue.number),
        ),
        recorded,
    )


def _stranded_reading(
    gate: _Gate,
    recorded: _late_models.LateGeneration,
    label: WorkflowLabel | None,
) -> bool:
    """Stop a tick whose frozen pair belongs to a stage the issue has left.

    The record names one publication and one stage, and both are the terms the
    reading was taken under. Re-entering it here would measure it under a
    publication it was never taken on; letting the handler run instead is
    worse, because the reading is still unresolved and the commit it named is
    still unpushed -- so whichever stage the label now names would work over
    an unmeasured candidate and, on the roads that publish, push it.

    Nothing this process can repair either: the label was moved by something
    outside the gate, and only a human can say whether it should go back or
    the record should be dropped. So the refusal owes a human, and owes them
    one notice rather than one per poll.
    """
    if _late_park_notices._already_parked(gate):
        log.warning(
            "issue=#%d still carries a frozen pair entered on %s while it is "
            "on %s; holding the tick without a second notice",
            gate.issue.number, recorded.publication.source_stage, label,
        )
        return True
    log.error(
        "issue=#%d records an unpublished candidate from %s and is on %s now",
        gate.issue.number, recorded.publication.source_stage, label,
    )
    _late_park_notices._parked(
        gate, _records._reportable(gate, recorded), _STRANDED_READING,
        _STRANDED_READING_PARK.format(
            mentions=config.HITL_MENTIONS,
            candidate=recorded.candidate_sha,
            frozen=recorded.publication.source_stage,
            label=label or "no workflow state",
        ),
    )
    gate.gh.write_pinned_state(gate.issue, gate.state)
    return True


def _absent_checkout(
    gate: _Gate, recorded: _late_models.LateGeneration,
) -> bool:
    """Stop a tick whose frozen pair has no checkout to be measured in.

    Fail closed rather than open, because open means the stage runs: the
    bounce relabels, the reviewer is handed a head the pull request never
    received, and the candidate the record still names goes on being one
    nobody has read the size of. Nothing here can be repaired by this process
    either -- the commit is on a host this one is not -- so what the refusal
    owes is a human.

    Announced ONCE. The park is durable and the condition is not one that
    clears on its own, so a checkout that stays gone would otherwise put a
    fresh notice on the thread every poll and bury the first one. A tick that
    finds the park already standing is held silently, and the moment the
    checkout is back the ordinary reading resumes: the measurement park is
    retired by the freeze that re-reads the pair it names.
    """
    if _late_park_notices._already_parked(gate):
        log.warning(
            "issue=#%d still has no checkout at %s for the pair it froze; "
            "holding the tick without a second notice",
            gate.issue.number, gate.worktree,
        )
        return True
    log.error(
        "issue=#%d records a frozen pair and has no checkout at %s to "
        "measure it in; refusing to run the stage over an unread candidate",
        gate.issue.number, gate.worktree,
    )
    _late_park_notices._parked(
        gate, _records._reportable(gate, recorded), _ABSENT_CHECKOUT,
        _ABSENT_CHECKOUT_PARK.format(
            mentions=config.HITL_MENTIONS,
            candidate=recorded.candidate_sha,
            number=recorded.publication.published_pr_number,
        ),
    )
    gate.gh.write_pinned_state(gate.issue, gate.state)
    return True
