# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A pair this issue froze for a published pull request and never counted.

The reading a tick died over between the freeze and the count is taken here,
ahead of every handler, with the gate's own answers; a missing checkout and a
record entered on a stage the issue has left stop the tick instead. Ahead of
that reading it asks, in order, whether the work has ended (`late_terminal`),
whether the record is damaged (`late_claims`), and whether an approval still
owes a push (`late_debt`). This is
also where the record a settled transfer never got to report is made. The
protocol is in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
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
    "{mentions} this issue froze `{candidate}` for a size reading on "
    "`{frozen}` and never finished it, and the issue is on `{label}` now. The "
    "reading may not be re-entered from there -- it would be measured against "
    "a publication it was never taken on -- and that stage may not run over "
    "it either, since the candidate is unmeasured and unpushed. Nothing was "
    "pushed and nothing was discarded. Put the label back, or repair the "
    "pinned comment, and the same pair is measured again."
)


# What a reconciliation whose own push did not land is reported as.
_UNPUBLISHED_RECONCILIATION = (
    "the candidate this reading allowed could not be pushed onto pull "
    "request #{number}"
)


_UNPUBLISHED_PARK = (
    "{mentions} this issue froze `{candidate}` for a size reading it never "
    "finished, and the reading taken now says it may join pull request "
    "#{number} -- but the push did not land, so the pull request has not "
    "received it and no stage has been run over it. A push refused here is "
    "usually the lease doing its job, which means something landed on that "
    "pull request while the reading was outstanding. Reconcile the branch "
    "with what landed and the same commit is published from there, without "
    "re-running any agent."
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
    """Answer a pair this issue froze and never counted, before anything else.

    True is a tick this owner finished. False is every other issue on every
    other tick, and also the small candidate this call just published: the
    record is gone, the pull request carries the commit, the debt it earned is
    paid, and the handler below carries on with an issue whose size question
    is answered and whose branch is where that answer says it may be.
    """
    gate = _records._gate(
        gh, spec, issue, state,
        _worktree_paths._worktree_path(spec, issue.number),
    )
    _transfer_telemetry._reports_a_settled_transfer(gate)
    recorded = _late_state.read_late_generation(state)
    damage = _claims._unreadable_record(label, state)
    owed = _debt._owes_a_published_push(label, state)
    if not damage and not owed and not _claims._awaits_its_count(
        recorded,
    ):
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
    """Take the reading a pair frozen and never counted is owed, or refuse it."""
    if recorded.publication.source_stage != label:
        return _stranded_reading(gate, recorded, label)
    if not gate.worktree.exists():
        return _absent_checkout(gate, recorded)
    log.info(
        "issue=#%d records a frozen pair for pull request #%d with no count "
        "on it; measuring it before the stage runs",
        gate.issue.number, recorded.publication.published_pr_number,
    )
    return _settles_the_frozen_pair(gate, recorded)


def _settles_the_frozen_pair(
    gate: _Gate, recorded: _late_models.LateGeneration,
) -> bool:
    """Take the reading the crash interrupted, and spend what it earns.

    The effects come first and the stage runs behind them. Held is the tick
    this owner finished. Landed leaves the pull request carrying the commit,
    the debt paid, and the receipt written, so the handler runs over the same
    world the tick that froze the pair would have handed it. A push that was
    allowed and did not land is neither, and it stops the tick: the reading is
    settled but its effect is not, and the stage would run over a publication
    the branch never reached.

    What the hold owed is read BEFORE the call, because the retirement an
    allowed candidate earns drops the record those fields were written beside
    -- read after it they are gone. Which event closes them differs by exit: a
    routed hold spends inside the gate, ahead of the relabel it makes, and an
    allowed candidate is closed by the push it earns.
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
    )
    if published.held:
        # No handler runs behind this, so the write the park's own caller
        # would have made is this owner's: a park posts its notice and leaves
        # the flags in memory, and one that never reached the pinned comment
        # is a mention nobody can answer on an issue nothing is waiting on.
        gate.gh.write_pinned_state(gate.issue, gate.state)
        return True
    if not published.landed:
        return _unpublished_reconciliation(gate, recorded)
    return False


def _unpublished_reconciliation(
    gate: _Gate, recorded: _late_models.LateGeneration,
) -> bool:
    """Stop a tick whose reading was settled and whose push was not.

    The measurement is durable and the record it settled is gone, so nothing
    goes back for this on its own: what is left on the pinned comment is the
    approval naming the commit, and the retry publishes it from there. What
    may not happen meanwhile is the stage, which would work from a pull
    request the candidate never joined.
    """
    _late_park_notices._parked(
        gate, _records._reportable(gate, recorded),
        _UNPUBLISHED_RECONCILIATION.format(
            number=recorded.publication.published_pr_number,
        ),
        _UNPUBLISHED_PARK.format(
            mentions=config.HITL_MENTIONS,
            candidate=recorded.candidate_sha,
            number=recorded.publication.published_pr_number,
        ),
    )
    gate.gh.write_pinned_state(gate.issue, gate.state)
    return True


def _holds_absent_checkout(
    gh: GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    state: PinnedState,
) -> bool:
    """Whether a frozen pair with no checkout stops a publication outright."""
    recorded = _late_state.read_late_generation(state)
    if not _claims._awaits_its_count(recorded):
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

    The refusal owes a human, and owes them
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
        "issue=#%d records an unmeasured candidate entered on %s and is on "
        "%s now; refusing to run that stage over a reading nothing settled",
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
