# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The parks a returned reviewer's verdict takes when it may not be acted on, and the funnel they go down through.

An approval that relies on no valid evidence parks under `reviewer_unverified` (`parks_unverified`), and a
verdict that could not be persisted under `reviewer_unrecorded` (`parks_unrecorded`). Both go down through
`parks_over_the_subject`, as the park a failed verify gate takes over an approval does, since each only means
anything while the reviewed subject stands. Each names the verdict it holds, the only one it may drop, rather
than taking whatever the comment has waiting. How a park is measured before its notice, and what a move behind
that notice does to the verdict, are in `docs/state-machine.md#pinned-state` ("Pinned state").

The park a failed squash takes (`parks_the_failed_squash`) is filed here too,
beside the funnel rather than through it: the recovery of a squash an earlier
tick did not finish reaches it with no reviewer run, so behind its notice it is
held to the records in hand (`handoff._holds_its_records`) rather than to a
run's reading.
"""
from __future__ import annotations

import logging
from dataclasses import replace

from github.Issue import Issue

from orchestrator import config
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    guards as _guards,
    park_watermarks as _park_watermarks,
    pinned_commit_models as _commit_models,
    report_commits as _commits,
    review_verdict_records as _verdict_records,
)
from orchestrator.workflow.stages.validating import (
    handoff as _handoff,
    models as _models,
    review_comment as _review_comment,
    review_coverage as _review_coverage,
    review_records as _review_records,
    review_verdicts as _verdicts,
    review_writes as _review_writes,
    state as _state,
)
from orchestrator.workflow.state import stage_name

log = logging.getLogger("orchestrator.workflow")

_RETRY = "reply `/orchestrator continue` to run a fresh reviewer."

# Why a returned verdict went unrecorded, in words for the park that answers it.
UNREADABLE = "its verdict would not read back as written (words UTF-8 cannot carry, for example)"

NO_ROOM = "the pinned comment has no room for its verdict or the verification evidence it declared"

_REVIEWER = "reviewer"

def parks_unverified(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    run: _models._ReviewerRun,
    refusal: str,
) -> None:
    """Park the approval `run` returned, relying on no valid evidence, `refusal` saying why.

    The approval this park holds is the verdict `state` has waiting, and only
    where that is this run's -- an approval of the round and subject `run` was
    handed: where none is, nothing is posted or written. Measured against
    `state` as the park begins: the verdict is persisted and proved over the
    comment it carries, with nothing staged beside it.
    """
    waiting = _verdicts.read_returned_verdict(state)
    returned = (run.round_n, _verdict_records.APPROVED, run.subject.recorded())
    if waiting is None or (waiting.round_n, waiting.verdict, waiting.subject) != returned:
        log.warning(
            "issue=#%d has no approval of its reviewer's round %s waiting to park "
            "as unverified; posting and writing nothing", issue.number, run.round_n,
        )
        return
    words = (
        "the reviewer approved without the verification evidence an approval "
        f"requires: {refusal}. The approval was not acted on; {_RETRY}"
    )
    parks_over_the_subject(
        gh, issue, state, replace(run, resolved_over=dict(state.state_data)),
        (_state._REASON_REVIEWER_UNVERIFIED, words, _REVIEWER, waiting),
    )


def parks_unrecorded(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    run: _models._ReviewerRun,
    why: str,
) -> None:
    """Park a verdict that could not be persisted, `why` -- `NO_ROOM` or `UNREADABLE` -- saying why, acting on nothing.

    The notice asks for room on the pinned comment only where room is what
    refused the verdict. The park holds no verdict, since none was recorded,
    so it drops none: one the comment has waiting stays exactly as it is.
    `run.resolved_over` is the comment as it was read when the run returned.
    """
    remedy = "free room on the pinned comment, then " if why == NO_ROOM else ""
    words = (
        f"the reviewer's verdict could not be recorded on the pinned comment: {why}. "
        f"Nothing it returned was published or acted on; {remedy}{_RETRY}"
    )
    parks_over_the_subject(gh, issue, state, run, (_state._REASON_REVIEWER_UNRECORDED, words, _REVIEWER, None))


def parks_over_the_subject(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    run: _models._ReviewerRun,
    park: tuple[str, str, str | None, _verdict_records.ReturnedVerdict | None],
) -> None:
    """File `park` over the subject `run` was handed, in one write, where it fits and that subject still stands.

    `park` is the reason, the notice's words, the agent role the park is
    reported as, with the round and pull request it ran for and the last
    reviewer session recorded -- a park of no agent's (None) reports none of
    them -- and the verdict the park holds, the only one it drops: named by the
    caller rather than read off whatever the comment has waiting, and None for a
    park that holds none, which drops nothing.

    `run.resolved_over` is the comment the park is measured against, with
    the report and verdict records the verdict was proved over. Behind the
    notice, a field the state in hand spells otherwise than that reading is
    this tick's own to write, and one the comment spells otherwise is another
    road's, carried. The park is reported only once its commit is confirmed.
    """
    reason = park[0]
    parked = _review_writes.parks_over(gh, issue, state, run, park)
    if parked is None:
        return
    # A park over the comment as it stands carries nothing the run staged,
    # so that reading is what it is measured against.
    baseline = dict(run.resolved_over if parked is state else parked.state_data)
    lands = _behind_the_notice(gh, issue, parked, replace(run, resolved_over=baseline), park)
    if lands is None or not _review_writes.lands(gh, issue, parked, _review_writes.PARK):
        log.error(
            "issue=#%d wrote nothing behind the notice of its %s park: its "
            "pinned comment would not read, moved what the park was decided "
            "on, or has no room for that write beside what moved there",
            issue.number, reason,
        )
        return
    if lands:
        gh.emit_event(
            "park_awaiting_human",
            issue_number=issue.number,
            stage=stage_name(gh.workflow_label(issue)),
            reason=reason,
            **_guards._screened_correlation({} if park[2] is None else {
                "agent_role": park[2],
                "session_id": state.get(_review_records._LAST_REVIEW_SESSION_ID),
                "review_round": run.round_n,
                "retry_count": _guards._safe_int(state.get(_pinned_keys.RETRY_COUNT)),
                "pr_number": _guards._safe_int(run.pr_number),
            }),
        )


def parks_the_failed_squash(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    words: str,
    held: _handoff._Held,
) -> None:
    """File the park a failed squash takes, in one write, where it fits and the records in hand stand behind its notice.

    `words` say where the failure left the branch, and `held` is what the
    squash's tail holds (`handoff._Held`), its verdict the only one the park
    retires. Where `held` names the approved subject, a push or an edit landing while the notice
    was posted is work nobody reviewed, so no park asks a human about it and
    the verdict is dropped; a subject nobody could read, or a notice that left
    no id over one that stands, lands no park either and keeps the verdict. It
    is never taken over the comment with less beside it: its write is what
    makes the squash's own record drop durable, so a comment with no room for
    it is not posted on. The park is reported only once its guarded commit has
    landed.
    """
    reason = _state._REASON_SQUASH_FAILED
    prepared = _review_writes._prepares_the_park(
        _commits.ReportCommit(gh, issue, state), reason, held.verdict, _handoff.SQUASH_PARK,
    )
    if prepared.status is not _commit_models.CommitStatus.PREPARED:
        return
    posted = _posts_the_notice(gh, issue, state, words)
    stands = True
    if held.subject is not None:
        stands = _review_coverage._subject_still_stands(gh, issue, state, held.subject)
    if not _handoff._holds_its_records(gh, issue, state, "park its failed squash over the records it holds", held):
        return
    lands = posted is not None and stands is True
    if lands:
        state.set(_pinned_keys.AWAITING_HUMAN, True)
        state.set(_pinned_keys.PARK_REASON, reason)
    else:
        log.warning(
            "issue=#%d landed no %s park: its notice left no id, or the subject "
            "its approval is about moved or would not read behind it; writing "
            "what the squash left without parking", issue.number, reason,
        )
    if lands or stands is False:
        _verdicts.drops_the_verdict(state, only=held.verdict)
    if held.lands(gh, issue, state, _handoff.SQUASH_PARK) and lands:
        gh.emit_event(
            "park_awaiting_human",
            issue_number=issue.number,
            stage=stage_name(gh.workflow_label(issue)),
            reason=reason,
        )


def _behind_the_notice(
    gh: GitHubClient,
    issue: Issue,
    parked: PinnedState,
    run: _models._ReviewerRun,
    park: tuple,
) -> bool | None:
    """Post the park's notice, then stage its write over the subject standing behind it; None to write nothing.

    `park` is as `parks_over_the_subject` takes it, the verdict it holds the
    only one it drops. True where the park is staged to land: the notice was posted
    and identified, the subject resolved again whole as the one `run` was
    handed, and no record the park stands on moved on the comment since `run`
    read it. False where it does not: that verdict is dropped where the
    subject or those records moved -- one another road put in its place is
    left for that road -- whether or not the notice left an id, and left as it
    waited where nothing proved a move and the subject would not read or the
    notice left no id.
    """
    posted = _posts_the_notice(gh, issue, parked, park[1])
    stands = _review_coverage._subject_still_stands(gh, issue, parked, run.subject.recorded())
    reread = _review_comment._records_stand(gh, issue, parked, run.resolved_over, persisted=True)
    if reread is None:
        return None
    # Evidence another road recorded or settled behind the notice is a subject
    # nobody reviewed, as surely as a push.
    moved = _review_comment._moved(reread.read, run.resolved_over, _review_writes.VERDICT_STANDS_ON)
    if not moved and stands is None:
        log.info(
            "issue=#%d could not read the subject its reviewer's verdict is "
            "about behind its park notice; keeping the verdict for a later "
            "tick rather than parking", issue.number,
        )
        return False
    if not moved and stands and posted is None:
        log.warning(
            "issue=#%d could not confirm the notice of its %s park was posted; "
            "keeping the verdict for a later tick rather than parking with "
            "nobody told", issue.number, park[0],
        )
        return False
    _verdicts.drops_the_verdict(parked, only=park[3])
    if moved or not stands:
        log.info(
            "issue=#%d the subject its reviewer's verdict is about moved while "
            "its park notice was posted; dropping the verdict for a fresh "
            "reviewer rather than parking", issue.number,
        )
        return False
    parked.set(_pinned_keys.AWAITING_HUMAN, True)
    parked.set(_pinned_keys.PARK_REASON, park[0])
    return True


def _posts_the_notice(gh: GitHubClient, issue: Issue, parked: PinnedState, words: str) -> int | None:
    """Post the park's notice and record the thread read as far as `park_watermarks` allows; the notice's id, or None.

    The mark crosses only the orchestrator's own comments, so it is harmless
    where no park lands behind the notice.
    """
    said_before = _comments._orchestrator_ids(parked)
    notice = _comments._post_issue_comment(gh, issue, parked, f"{config.HITL_MENTIONS} {words}")
    _park_watermarks._stamp_read_this_far(gh, issue, parked, said_before)
    return getattr(notice, "id", None)
