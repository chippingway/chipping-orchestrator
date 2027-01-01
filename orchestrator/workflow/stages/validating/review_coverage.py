# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether a verdict still covers the subject that stands when it is acted on.

A reviewer is handed a subject -- the pull request, the head it stands on, the
requirements revision, and the developer report -- and its verdict is of that
subject and nothing else. Every one of them can move between the spawn and the
moment the verdict is acted on. So a verdict is held here to the subject
standing NOW.

Nothing here parks, posts, or writes the comment. When each of these is asked
on the way from a returned verdict to the label move is in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

import logging
from collections.abc import Callable

from github.Issue import Issue

from orchestrator.github import pull_request_reports as _pr_reports
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    prompt_context as _prompt_context,
    report_settled_reading as _settled_reading,
    report_settlement_state as _settlement,
    review_report_refusals as _refusals,
    review_subjects as _review_subjects,
)
from orchestrator.workflow.stages.validating import (
    approved_evidence as _approved_evidence,
    review_comment as _review_comment,
    review_report as _review_report,
    squash_evidence as _squash_evidence,
)

log = logging.getLogger("orchestrator.workflow")


def _subject_still_stands(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    recorded: dict,
) -> bool | None:
    """Whether a verdict of the subject `recorded` names is of the one standing now; None where nobody could read it.

    The whole subject is resolved again (`review_report._reads_the_subject`), over the issue read
    afresh, and has to record as `recorded`, the `ReviewSubject.recorded` of the one the reviewer
    was handed. A reading nobody could take is no proof either way, and is told apart as None.

    The pull request the issue points at is asked first, off `state`: pointed
    at another than the subject records, the verdict is proved not to stand
    without a request.
    """
    pr_number = (_review_subjects.ReviewSubject.identity_recorded_in(recorded) or (None,))[0]
    pointed = _pinned_values.as_identity(state.get(_pinned_keys.PR_NUMBER))
    if pointed != pr_number:
        log.warning(
            "issue=#%d points at PR #%s now, not PR #%s its reviewer's verdict "
            "is about; not acting on the verdict", issue.number, pointed, pr_number,
        )
        return False
    requirements = _fresh_requirements(gh, issue, state)
    if requirements is None:
        return None
    standing, refusal = _review_report._reads_the_subject(
        gh, issue, state, pr_number, requirements,
    )
    if standing is not None and standing.recorded() == recorded:
        return True
    if standing is None and not refusal:
        return None
    log.warning(
        "issue=#%d reviewer approved a subject PR #%s no longer stands on as "
        "it was handed; not acting on the approval", issue.number, pr_number,
    )
    return False


def _verdict_still_stands(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    recorded: dict,
    resolved_over: dict,
) -> bool | None:
    """Whether a verdict of the subject `recorded` names still stands once the requests since it was last held are over.

    The whole subject is resolved again, and then -- since that
    resolution is requests of its own -- the comment is read against
    `resolved_over`, the comment the verdict was last held over, watching the
    verdict itself beside the records a subject is bound to
    (`review_comment._records_stand`), and carrying whatever another road
    changed there onto `state`. False only where something is proved to have
    moved -- the records, or the subject -- and None where the comment would
    not read, or where its records stand and the subject would not.
    """
    stands = _subject_still_stands(gh, issue, state, recorded)
    reread = _review_comment._records_stand(gh, issue, state, resolved_over, persisted=True)
    if reread is None:
        return None
    return stands if reread.stood else False


def _approval_stands(gh: GitHubClient, state: PinnedState) -> bool | None:
    """Whether the recorded approval still covers the report the pull request carries.

    The pinned records first -- `review_subjects.approval_covers_current`,
    and then the pair a settlement writes in one write, held to each other
    exactly as a reviewer spawn holds them (`review_report_refusals.settled_refusal`)
    -- and then the report itself at its location, which those
    records cannot see a human editing or deleting in place. True where all of
    it agrees, and where there is no report at all to read. False where the
    records refuse the approval or each other, or the location reads ABSENT
    or CHANGED. None where the reading could not be taken.

    Evidence the approval's squash carried onto the head it published is
    asked beside the records, since it answers for that head only on the
    approval's word: False where it goes unanswered
    (`squash_evidence.carry_unanswered`).
    """
    if not _review_subjects.approval_covers_current(state) or _squash_evidence.carry_unanswered(state):
        return False
    current = _settlement.read_current_report(state)
    if current is None:
        return True
    if _refusals.settled_refusal(
        state, current, _pinned_values.as_identity(state.get(_pinned_keys.PR_NUMBER)),
    ):
        return False
    presence = _settled_reading.still_carries(gh, state, current)
    if presence is _pr_reports.ReportPresence.UNCONFIRMED:
        return None
    return presence is _pr_reports.ReportPresence.PRESENT


def _approval_holds(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    head: str | None,
    evidence: Callable[[], bool | None] | None = None,
) -> bool | None:
    """Whether the recorded approval covers the evidence, report, requirements, and head standing now.

    The evidence it was proved over is asked first, by `evidence` where the
    approval rests on more than its own claim and by `approved_evidence.stands`
    otherwise -- then `_approval_stands`, then
    `_requirements_stand` over the issue read afresh, and then `_head_stands`
    over the pull request read afresh, which has to stand on `head` -- the
    commit the move is owed over. The first of them not to answer True is the
    answer: False where it does not hold, None where it could not be read.
    """
    proved = _approved_evidence.stands(gh, state) if evidence is None else evidence()
    if not proved:
        log.info(
            "issue=#%d the verification evidence its approval was proved over "
            "no longer stands, or could not be read; not acting on that "
            "approval this tick", issue.number,
        )
        return proved
    covered = _approval_stands(gh, state)
    if not covered:
        return covered
    fresh = _requirements_stand(gh, issue, state)
    if not fresh:
        return fresh
    return _head_stands(gh, issue, state, head)


def _requirements_stand(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool | None:
    """Whether the issue, read afresh, carries the requirements the approval was given.

    The revision the recorded approval names, and the one the drift baseline
    holds, both. An approval with no record read whole names no revision, so no
    reading stands for it. None where the issue could not be read again, which
    is no proof either way.
    """
    fresh = _fresh_requirements(gh, issue, state)
    if fresh is None:
        return None
    approved = _review_subjects.ReviewSubject.requirements_recorded_in(
        state.get(_review_subjects.APPROVED_SUBJECT),
    )
    if fresh == state.get(_pinned_keys.USER_CONTENT_HASH) and fresh == approved:
        return True
    log.info(
        "issue=#%d requirements moved past the approval it holds; not acting "
        "on that approval this tick", issue.number,
    )
    return False


def _head_stands(
    gh: GitHubClient, issue: Issue, state: PinnedState, head: str | None,
) -> bool | None:
    """Whether the pull request, read afresh, still stands on `head`.

    `head` is the commit an approval's move is owed over. An issue whose pinned pull request
    reads as none has nothing that could have moved, and the move is owed as recorded; a
    commit nobody named, or a pull request nobody could read, vouches for nothing, and the
    answer is None.
    """
    pr_number = _pinned_values.as_identity(state.get(_pinned_keys.PR_NUMBER))
    if pr_number is None:
        return True
    if not head:
        return None
    try:
        standing = gh.get_pr(pr_number).head.sha
    except Exception:
        log.exception(
            "issue=#%d could not read PR #%d again to see where it stands "
            "before acting on its approval", issue.number, pr_number,
        )
        return None
    if standing == head:
        return True
    log.info(
        "issue=#%d PR #%d stands on %s, not %s its approval's move is owed "
        "over; not acting on that approval this tick",
        issue.number, pr_number, standing, head,
    )
    return False


def _fresh_requirements(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> str | None:
    """The requirements revision of the issue read afresh, or None unread.

    Fingerprinted by the same read a reviewer's prompt is built from, so it is
    comparable with the revision the subject was handed; the issue in hand
    cannot show an edit made since it was fetched.
    """
    try:
        return _prompt_context._delivered_thread(
            gh, gh.get_issue(issue.number), state,
        ).requirements_revision or ""
    except Exception:
        log.exception(
            "issue=#%d could not read the issue again to compare the subject "
            "its reviewer approved", issue.number,
        )
        return None
