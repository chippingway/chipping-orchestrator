# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A finished docs pass's completion, the relabel behind it, and the handoff that brought it here.

Every completion keeps one order (`_completes`): stamp, prepare, announce,
land, relabel. The relabel is the one effect that takes the issue off the stage
that could finish what a crash interrupted, so only a write GitHub confirmed
licenses it.

What a later tick finishes, what the write is decided on, and what `validating` can still owe an
issue handed here are in `docs/state-machine.md#_handle_documenting-label-workflowdocumenting`
("`_handle_documenting`").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    pinned_commit_models as _commit_models,
    report_commits as _commits,
    verification_records as _evidence_records,
)
from orchestrator.workflow.late_split import handoffs as _late_handoffs
from orchestrator.workflow.stages.documenting import (
    failed_pass as _failed_pass,
    models as _models,
    state as _state,
)
from orchestrator.workflow.stages.implementing.state import _APPROVED_SHA
from orchestrator.workflow.stages.validating import (
    approved_evidence as _approved_evidence,
    review_comment as _review_comment,
    review_coverage as _review_coverage,
    review_verdicts as _verdicts,
    watermarks as _validating_watermarks,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# The verdict a pass that published nothing is stamped with.
_NO_CHANGE = "no_change"

# What a finished pass stamps: the head its verdict was formed against, the
# verdict, the silent-park streak it resets, the park it ends, and the
# receipt, its lease, and the launch record it consumes. Each has to land as
# stamped, so each is decided on as well: one staged as the reading already
# spelled it is no move of the write's, and would otherwise be kept as whatever
# the comment carries by then.
_STAMPED = frozenset((
    _state._CHECKED_DOCS_SHA,
    _pinned_keys.DOCS_VERDICT,
    "silent_park_count",
    _pinned_keys.AWAITING_HUMAN,
    _pinned_keys.PARK_REASON,
    _state._SETTLED_DOCS_SHA,
    _state._SETTLED_DOCS_LEASE,
    _state._LAUNCHED_DOCS_SHA,
))

# The completion of a finished pass, landed as a checkpoint over the reading
# the tick last confirmed.
_COMPLETION = _commits.ReportWrite(
    owned=_STAMPED | {_pinned_keys.PR_LAST_COMMENT_ID, _comments._ORCH_COMMENT_IDS},
    decided_on=frozenset((
        *_STAMPED,
        *_review_comment._IN_HAND_RECORDS,
        _pinned_keys.REVIEW_RETURNED_VERDICT,
        _late_handoffs.LATE_COLLAPSE_HANDOFF,
        _APPROVED_SHA,
        _pinned_keys.LATE_APPROVED_LEASE,
    )),
).on_the_publication()

_GOES_ON = frozenset((_commit_models.CommitStatus.PREPARED, _commit_models.CommitStatus.COMMITTED))


def _in_review_watermark(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> int | None:
    """The `pr_last_comment_id` the completion ratchets to, or None where there is nothing to ratchet.

    The higher of the one recorded and what the walk `validating` seeds one by
    reaches (`validating/watermarks.py`, which says where that stops), so a recorded
    one past the walk's end is kept.

    A PR fetch failure is treated as best-effort: log and answer None, so the
    docs handoff itself still advances and in_review reads that span again at
    worst. A thread the walk cannot read raises. Nothing is staged here.
    """
    pr_number = state.get(_pinned_keys.PR_NUMBER)
    if pr_number is None:
        return None
    try:
        pr = gh.get_pr(int(pr_number))
    except Exception as error:  # noqa: BLE001 - an unreadable PR leaves the watermark to in_review
        log.warning(
            "issue=#%s could not fetch PR #%s to ratchet "
            "`pr_last_comment_id` on the final-docs handoff: %s",
            issue.number, pr_number, error,
        )
        return None

    candidate, _ = _validating_watermarks._latest_pr_comment_ids(
        gh, issue, pr, state,
    )
    prev_wm = state.get(_pinned_keys.PR_LAST_COMMENT_ID)
    if isinstance(prev_wm, int):
        candidate = (
            prev_wm if candidate is None
            else max(candidate, prev_wm)
        )
    return candidate


def _hands_back_what_validating_owes(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Send the issue back to `validating` over what only that stage answers; True where the tick is handled.

    That is a returned verdict or a squash handoff still on the comment, or an
    approval that no longer stands (`_approval_still_stands`). The label goes
    back and nothing else is written. A reading of that approval nobody could
    take proves nothing either way, and holds the tick without moving the
    label. A relabel that fails raises.
    """
    owed = (
        _verdicts.read_returned_verdict(state) is not None
        or bool(_late_handoffs.read_settled_handoff(state))
    )
    standing = owed or _approval_still_stands(gh, issue, state)
    if standing is None:
        log.info(
            "issue=#%s could not read the developer report or verification "
            "evidence its approval rests on; holding the docs pass for the "
            "next tick", issue.number,
        )
        return True
    if not owed and standing:
        return False
    log.info(
        "issue=#%s carries a reviewer verdict, a squash handoff, or an "
        "approval of what it no longer carries, which `validating` still owes "
        "an answer; handing it back there ahead of the docs pass",
        issue.number,
    )
    gh.set_workflow_label(issue, WorkflowLabel.VALIDATING)
    return True


def _approval_still_stands(gh: GitHubClient, issue: Issue, state: PinnedState) -> bool | None:
    """Whether the approval that moved the label here still covers what the comment carries; None where unread.

    The pinned comment is read last, behind the report and the evidence, and
    the approval does not stand where a record those readings were taken over
    has moved. Whatever else another road wrote is carried onto the state
    (`review_comment._records_stand`), so no write the docs pass makes puts it
    back.
    """
    standing = _review_coverage._approval_stands(gh, state) and _approved_evidence.stands(gh, state)
    if not standing:
        return standing
    read = dict(state.state_data)
    reread = _review_comment._records_stand(gh, issue, state, read, persisted=True)
    if reread is None:
        return None
    return reread.stood and not _review_comment._moved(
        reread.read, read, (*_evidence_records.EVIDENCE_RECORDS, *_review_comment._APPROVAL_RECORDS),
    )


def _hand_off_to_in_review(
    ctx: _models._DocumentingContext,
    checked_sha: str,
    notice: str,
    write: _commits.ReportWrite,
) -> None:
    """Stamp a pass that published nothing, land it as a checkpoint, then move the issue to `in_review`.

    `checked_sha` is the head its `no_change` was formed against, and `notice`
    what the pull request is told. No ratchet walk is taken here: the caller's
    proof took it ahead of itself (`retention._retains`).
    """
    _stamp_docs_verdict(ctx.state, checked_sha, _NO_CHANGE)
    _completes(ctx, write, notice, WorkflowLabel.IN_REVIEW, walks=False)


def _completes(
    ctx: _models._DocumentingContext,
    write: _commits.ReportWrite,
    notice: str,
    label: WorkflowLabel,
    *,
    walks: bool = True,
) -> None:
    """Land the completion staged on the tick's state as `write`, announcing `notice`, then relabel to `label`.

    It is prepared over the fresh comment ahead of the notice. The notice is
    best-effort: a comment failure must not strand a branch already published.
    The ratchet's walk behind the notice (`walks`) is what can carry the
    watermark over it, and one that raises leaves the notice posted with
    nothing landed; a caller that took the walk itself stages what it reached.

    A refused preparation, or a write refused or never confirmed, stops the
    handoff there (`_stops`).
    """
    commit = _commits.ReportCommit(ctx.gh, ctx.issue, ctx.state)
    reserved = commit.staging()
    reserved.set(_pinned_keys.PR_LAST_COMMENT_ID, _pinned_values.MAX_RECORDED_NUMBER)
    if _stops(ctx, commit.prepares(reserved, write, ledger_entry=True), "announcing"):
        return
    try:
        _comments._post_pr_comment(ctx.gh, int(ctx.pr_number), ctx.state, notice)
    except Exception:
        log.exception(
            "issue=#%s could not post docs notice to PR #%s",
            ctx.issue.number, ctx.pr_number,
        )
    if walks:
        walked = _in_review_watermark(ctx.gh, ctx.issue, ctx.state)
        if walked is not None:
            ctx.state.set(_pinned_keys.PR_LAST_COMMENT_ID, walked)
    if _stops(ctx, commit.lands(ctx.state, write), "relabelling"):
        return
    ctx.gh.set_workflow_label(ctx.issue, label)


def _stamp_docs_verdict(
    state: PinnedState, checked_sha: str, verdict: str,
) -> None:
    """Stamp the docs watermarks after a terminal success: record the
    evaluated head, the verdict, and reset the silent-park counter.

    The verdict is `no_change` for a pass that published nothing and
    `updated` for one that published a docs commit (`final_completion`). The counter
    goes so that a streak from before a pass that succeeded cannot rotate a healthy
    session. The receipt, its lease, and a launch record are consumed with the
    verdict, and a park the pass answered is ended.
    """
    state.set(_state._CHECKED_DOCS_SHA, checked_sha)
    state.set(_pinned_keys.DOCS_VERDICT, verdict)
    state.set("silent_park_count", 0)
    state.set(_state._SETTLED_DOCS_SHA, None)
    if state.get(_pinned_keys.AWAITING_HUMAN):
        state.set(_pinned_keys.AWAITING_HUMAN, False)
    # Only where set, so an issue that never carried one is not given the key.
    for carried in (_state._SETTLED_DOCS_LEASE, _pinned_keys.PARK_REASON):
        if state.get(carried) is not None:
            state.set(carried, None)
    _failed_pass._forget(state)


def _stops(ctx: _models._DocumentingContext, outcome: _commit_models.CommitOutcome, before: str) -> bool:
    """Whether `outcome` stops the handoff ahead of `before`: anything but a candidate measured or landed.

    Logged, with the tick's state withheld from every whole-state write behind
    it, even for a refusal for room, which the guarded commit alone can leave
    writable (`ReportCommit.withholds`): nothing behind the handoff in this tick
    is owed that room, and the state can carry the stamp the comment refused.
    """
    if outcome.status in _GOES_ON:
        return False
    ctx.state.withheld = True
    log.warning(
        "issue=#%d its final-docs completion came back %s; %s nothing, with the pinned comment left as it stands "
        "for the next tick to read",
        ctx.issue.number, (outcome.refusal or outcome.status).value, before,
    )
    return True
