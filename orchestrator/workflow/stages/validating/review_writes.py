# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The guarded commits a reviewer round's launch and return, a returned verdict, and its parks land through.

Each is a `ReportWrite` landed over a fresh reading
(`report_commits.ReportCommit`), and one more than one owner lands is declared
here.

What each is decided on, fields of its own included, and what a refused or
unconfirmed one leaves to the next tick, are in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import logging
from collections.abc import Callable

from github.Issue import Issue

from orchestrator import config
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    pinned_commit_models as _commit_models,
    report_commits as _commits,
    review_subjects as _review_subjects,
    review_verdict_records as _verdict_records,
    run_ledger_values as _run_ledger_values,
    verification_records as _evidence_records,
)
from orchestrator.workflow.stages.validating import (
    models as _models,
    review_comment as _review_comment,
    review_records as _review_records,
    review_verdicts as _verdicts,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

# What a returned run leaves on the comment. Its usage is the accounting checkpoint's to write.
_RETURNED = frozenset((
    _review_records._LAST_REVIEW_SESSION_ID,
    _review_records._LAST_REVIEW_AT,
    _review_subjects.RETURNED_SUBJECT,
))

# What a park writes: its flags, what posting its notice adds, and a `reviewer_cyber_policy` park's floor and notice.
_PARKED = frozenset((
    _pinned_keys.AWAITING_HUMAN,
    _pinned_keys.PARK_REASON,
    _pinned_keys.LAST_ACTION_COMMENT_ID,
    _comments._ORCH_COMMENT_IDS,
    _state._CYBER_POLICY_FLOOR,
    _state._CYBER_POLICY_NOTICE,
))

# A park's flags. A write that sets them is decided on them as well.
_PARK_FLAGS = frozenset((_pinned_keys.AWAITING_HUMAN, _pinned_keys.PARK_REASON))

# What a returned verdict stands on, the evidence its claim is judged over included.
VERDICT_STANDS_ON = frozenset((*_review_comment._VERDICT_RECORDS, *_evidence_records.EVIDENCE_RECORDS))

# What a returned run's records are decided on, the subject they stage included.
_RETURN_DECIDED_ON = frozenset((*_review_comment._VERDICT_RECORDS, _review_subjects.RETURNED_SUBJECT))

# The launch: the reviewer spec and the subject it is handed.
_LAUNCH_RECORDS = frozenset((_review_records._REVIEW_AGENT, _review_subjects.REVIEW_SUBJECT))

_LAUNCH = _commits.ReportWrite(
    owned=_LAUNCH_RECORDS,
    decided_on=frozenset(_review_comment._VERDICT_RECORDS) | _LAUNCH_RECORDS,
)

# The one reviewer backend a provider's cybersecurity filter stops
# (`provider_failures.codex_cyber_policy_failure`), and so the one whose launch
# is measured beside the park that stop takes.
_FLAGGABLE_REVIEWER = "codex"

# The launch measured beside the charge behind it and the park its reviewer's
# return may take, each as wide as reserved, with the owed round that return
# discharges (`review_records.beside_a_park`).
_LAUNCH_BESIDE_A_PARK = _LAUNCH.owning(
    *_RETURNED,
    *_PARKED,
    _pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND,
    _state._ROUND_BOUGHT_THROUGH,
    _run_ledger_values.AGENT_RUNS_USED,
    _run_ledger_values.AGENT_RUN_RESERVATION,
    _run_ledger_values.AGENT_RUN_FINGERPRINT,
)

# A returned run's records alone, with no verdict and no park beside them.
RETURN = _commits.ReportWrite(owned=_RETURNED, decided_on=_RETURN_DECIDED_ON)

_RETURN_PARK = _commits.ReportWrite(owned=_RETURNED | _PARKED, decided_on=_RETURN_DECIDED_ON | _PARK_FLAGS)

# A verdict persisted beside the run that returned it, with the transaction its
# claim was minted as -- recorded into the evidence records, a superseded
# transaction retired into history and the revision floor raised.
_VERDICT = _commits.ReportWrite(
    owned=_RETURNED | {
        _pinned_keys.REVIEW_RETURNED_VERDICT,
        _pinned_keys.VERIFICATION_EVIDENCE_PENDING,
        _evidence_records.EVIDENCE_HISTORY,
        _evidence_records.REVISION_FLOOR,
    },
    decided_on=VERDICT_STANDS_ON | {_review_subjects.RETURNED_SUBJECT},
)

# The end of a verdict held.
DROP = _commits.ReportWrite(owned=frozenset((_pinned_keys.REVIEW_RETURNED_VERDICT,)), decided_on=VERDICT_STANDS_ON)

# A verdict's park: its own fields, the verdict it drops, and the records of
# the run it parks where they ride it.
PARK = _commits.ReportWrite(
    owned=_RETURNED | _PARKED | {_pinned_keys.REVIEW_RETURNED_VERDICT},
    decided_on=VERDICT_STANDS_ON | _PARK_FLAGS | {_review_subjects.RETURNED_SUBJECT},
)

# A persisted change request answered by its developer's run: the request
# retired beside what the round left -- its park, or the hand-back to review
# behind its report. A report recorded after the issue was pointed at another
# pull request would be delivered there as an answer to a review of this one.
ANSWERED = _commits.ReportWrite(
    owned=frozenset((_pinned_keys.REVIEW_RETURNED_VERDICT,)),
    decided_on=_PARK_FLAGS | {
        _pinned_keys.REVIEW_RETURNED_VERDICT,
        _pinned_keys.PR_NUMBER,
        _pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID,
        *_run_ledger_values.OWED_START_FIELDS,
    },
)

# What a verdict's commit answers where the candidate has no room for the
# verdict at its handoff and its transaction settled beside it.
_NO_ROOM = "no room for the verdict at its handoff"


def lands(gh: GitHubClient, issue: Issue, state: PinnedState, write: _commits.ReportWrite) -> bool:
    """Commit what `state` staged as `write` over the fresh comment; whether it landed.

    Where it landed `state` reads as the comment does, and is synced with it.
    A write refused, `write.admits` refusing the candidate it sends included,
    changed nothing on the comment; one sent and never confirmed may have landed.
    Either way `state` is withheld from every whole-state write behind it where
    the comment may have moved (`report_commits.ReportCommit.withholds`).
    """
    landed = _commits.ReportCommit(gh, issue, state).lands(state, write)
    # What `write.admits` refused the candidate with, where it did.
    why = landed
    if isinstance(landed, _commit_models.CommitOutcome):
        if landed.status is _commit_models.CommitStatus.COMMITTED:
            return True
        why = (landed.refusal or landed.status).value
    log.warning(
        "issue=#%d its reviewer round's write did not land (%s); writing and "
        "acting on nothing behind it", issue.number, why,
    )
    return False


def lands_the_launch(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    handover: _review_comment._ResolvedSubject,
) -> dict | None:
    """Commit the reviewer spec and the subject `handover` hands over; the comment as it landed, or None.

    Captured over the reading the subject was bound to
    (`handover.resolved_over`) rather than
    over `state`: what the tick staged there for the round's own write is
    left out of the launch's. None where the commit was refused or never
    confirmed. Nor is a Codex reviewer's launch committed where the comment has
    no room beside it for the charge behind it and the park a reviewer its
    cybersecurity filter stopped takes (`review_records.beside_a_park`): that
    reviewer would leave a park nothing could record, and the next poll would
    spawn another.
    """
    bound = state.copied(state_data=dict(handover.resolved_over))
    commit = _commits.ReportCommit(gh, issue, bound)
    staged = commit.staging()
    _review_records._records_the_launch(staged, handover.subject)
    landed = None
    if config.REVIEW_AGENT == _FLAGGABLE_REVIEWER:
        landed = commit.prepares(_review_records.beside_a_park(staged), _LAUNCH_BESIDE_A_PARK, notice=True)
    if landed is None or landed.status is _commit_models.CommitStatus.PREPARED:
        landed = commit.lands(staged, _LAUNCH)
    if landed.status is _commit_models.CommitStatus.COMMITTED:
        return bound.state_data
    log.warning(
        "issue=#%d could not record its reviewer's launch (%s); launching no "
        "reviewer this tick", issue.number, (landed.refusal or landed.status).value,
    )
    return None


def stages_the_return(state: PinnedState, run: _models._ReviewerRun) -> None:
    """Stage on `state` what `run`'s reviewer left: its session, when it returned, and what it read."""
    _review_records._records_the_return(state, run.agent_result.session_id, run.subject)


def parks_the_return(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    run: _models._ReviewerRun,
    park: tuple[str | None, Callable[[], None]],
) -> None:
    """Park `run`, which left no verdict, with what it returned, in one guarded commit behind its notice.

    `park` is the reason the park is kept under, None for none, and what
    posts its notice (`guards._park_awaiting_human`), staging its flags and the
    thread read through it on `state`. The record is prepared before the
    notice: a comment that will not read, moved under the records the return
    was decided on, or has no room for the park beside the run's records posts
    nothing. A commit refused behind the notice leaves the notice, and the
    event `posts` offers beside it, with no park recorded, save the one below.

    A `reviewer_cyber_policy` park is landed ahead of its notice as well, with
    the run's records and, where there is room, the notice it owes
    (`state._CYBER_POLICY_NOTICE`): another reviewer would be handed the subject that
    was flagged, so one refused or never confirmed there posts nothing, and one
    that landed stands whatever becomes of the notice and the commit behind it.
    """
    reason, posts = park
    stages_the_return(state, run)
    prepared = _prepares_the_park(_commits.ReportCommit(gh, issue, state), reason, None, _RETURN_PARK)
    if prepared.status is not _commit_models.CommitStatus.PREPARED:
        return
    if reason == _state._REASON_REVIEWER_CYBER_POLICY:
        state.set(_pinned_keys.AWAITING_HUMAN, True)
        state.set(_pinned_keys.PARK_REASON, reason)
        if not lands(gh, issue, state, _RETURN_PARK):
            return
    posts()
    state.set(_pinned_keys.PARK_REASON, reason)
    lands(gh, issue, state, _RETURN_PARK)


def lands_the_verdict(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    returned: _verdict_records.ReturnedVerdict,
    pending: _evidence_records.PendingEvidence | None,
) -> bool | None:
    """Persist `returned` with the transaction `pending` it claims, beside what `state` staged; whether it landed.

    Staged on a copy (`review_verdicts.records_the_verdict`), so neither is laid
    on `state` wherever the commit is not confirmed, though that may withhold
    `state` from later writes (`ReportCommit.withholds`); where it is, `state`
    reads as the comment does. The room the verdict's handoff and the
    transaction's settlement reserve is asked of the very candidate the commit
    sends (`review_verdicts.fits_beside`). None where the verdict would not stage, or the
    commit found no such room; False where it was otherwise refused or never confirmed.
    """
    commit = _commits.ReportCommit(gh, issue, state)
    staged = commit.staging()
    if not _verdicts.records_the_verdict(staged, returned, pending):
        return None
    landed = commit.lands(staged, _VERDICT.admitting(
        lambda candidate: None if _verdicts.fits_beside(candidate, returned, pending) else _NO_ROOM,
    ))
    if landed == _NO_ROOM or landed.refusal in _commits._ROOM:
        return None
    if landed.status is _commit_models.CommitStatus.COMMITTED:
        return True
    log.warning(
        "issue=#%d did not persist its reviewer's verdict (%s); publishing and "
        "acting on nothing", issue.number, (landed.refusal or landed.status).value,
    )
    return False


def parks_over(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    run: _models._ReviewerRun,
    park: tuple,
) -> PinnedState | None:
    """The state the verdict park `park` is taken over, prepared before its notice; None to post and write nothing.

    `park` is as `review_parks.parks_over_the_subject` takes it. `state` where
    the park fits beside what the returned run staged. Where only room refused
    it, the comment as it stands, with the run's records left unrecorded -- a
    smaller loss than a park that never lands --
    where it still carries what the verdict stands on as `run.resolved_over`
    does, and has room for the park. Anything else posts nothing.
    """
    reason, held = park[0], park[3]
    prepared = _prepares_the_park(_commits.ReportCommit(gh, issue, state), reason, held, PARK)
    if prepared.status is _commit_models.CommitStatus.PREPARED:
        return state
    if prepared.refusal not in _commits._ROOM:
        return None
    fresh = _review_comment._read(gh, issue, state, "park a verdict with no room for what its run staged")
    if fresh is None:
        return None
    if _review_comment._moved(fresh.state_data, run.resolved_over, VERDICT_STANDS_ON):
        log.warning(
            "issue=#%d its pinned comment moved what its reviewer's verdict stands "
            "on before the %s park was posted; posting and writing nothing", issue.number, reason,
        )
        return None
    taken = _prepares_the_park(_commits.ReportCommit(gh, issue, fresh), reason, held, PARK)
    return fresh if taken.status is _commit_models.CommitStatus.PREPARED else None


def _prepares_the_park(
    commit: _commits.ReportCommit,
    reason: str | None,
    held: _verdict_records.ReturnedVerdict | None,
    write: _commits.ReportWrite,
) -> _commit_models.CommitOutcome:
    """The park's record prepared over the fresh comment, its notice reserved; or why it would not land, logged.

    Staged on a copy of `commit.state`: the park's flags under `reason`, and
    `held` dropped -- only where it is still the verdict waiting, so the park
    is measured keeping any other. A `reviewer_cyber_policy` park is measured
    with its floor at the widest a comment id is
    recorded at. One with no room for the notice it owes as well is prepared
    without it, and `commit.state` drops it. The launch was held to room for
    the park without it (`lands_the_launch`).
    """
    staged = commit.staging()
    _verdicts.drops_the_verdict(staged, only=held)
    staged.set(_pinned_keys.AWAITING_HUMAN, True)
    staged.set(_pinned_keys.PARK_REASON, reason)
    if reason == _state._REASON_REVIEWER_CYBER_POLICY:
        staged.set(_state._CYBER_POLICY_FLOOR, _pinned_values.MAX_RECORDED_NUMBER)
    prepared = commit.prepares(staged, write, notice=True)
    if prepared.refusal in _commits._ROOM and staged.get(_state._CYBER_POLICY_NOTICE):
        log.warning(
            "issue=#%d has no room for the notice its %s park owes; parking without it",
            commit.issue.number, reason,
        )
        staged.set(_state._CYBER_POLICY_NOTICE, None)
        commit.state.set(_state._CYBER_POLICY_NOTICE, None)
        prepared = commit.prepares(staged, write, notice=True)
    if prepared.status is not _commit_models.CommitStatus.PREPARED:
        log.error(
            "issue=#%d could not prepare its park (%s) over the pinned comment (%s); "
            "posting nothing over it", commit.issue.number, reason or "awaiting a human",
            prepared.refusal.value,
        )
    return prepared
