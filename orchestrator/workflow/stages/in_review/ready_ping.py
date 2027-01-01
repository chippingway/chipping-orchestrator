# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The ready ping's publication: armed before it is posted, found again rather than posted twice, recorded after.

The order its steps keep, the records each write is decided on, how a comment is
known for the ping, and what each interruption leaves are in
`docs/state-machine.md#_handle_in_review-label-in_review` ("The ready-ping
publication contract").
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from orchestrator import config
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    delivery_receipts as _receipts,
    pinned_commit_models as _commit_models,
    report_commits as _commits,
    report_delivery as _report_delivery,
    review_subjects as _review_subjects,
    terminal_reading as _terminal_reading,
)
from orchestrator.workflow.stages.in_review import models as _models
from orchestrator.workflow.stages.validating import review_comment as _review_comment

log = logging.getLogger("orchestrator.workflow")

_READY_PING_SHA = _review_subjects._READY_PING_SHA

_PENDING = _review_subjects._READY_PING_PENDING

# The members of the pending record: the head the ping names, and its receipt.
_HEAD = "sha"

_RECEIPT = "receipt"

_MARKER = "<!--orchestrator-ready-ping:receipt={receipt}-->"

# What every write of the ping is decided on: the records the readiness proof
# was read over, the docs stamps a head can qualify by, and the ping's own two
# fields.
_DECIDED_ON = frozenset((
    *_review_comment._IN_HAND_RECORDS,
    *_report_delivery.REPORT_DEBT,
    _pinned_keys.DOCS_FINAL_PROVENANCE,
    "docs_checked_sha",
    _pinned_keys.DOCS_VERDICT,
    _READY_PING_SHA,
    _PENDING,
))

_ARMING = _commits.ReportWrite(owned=frozenset((_PENDING,)), decided_on=_DECIDED_ON)

_SETTLING = _commits.ReportWrite(
    owned=frozenset((_READY_PING_SHA, _PENDING, _comments._ORCH_COMMENT_IDS)),
    decided_on=_DECIDED_ON,
)

_OPEN = "open"

_GOES_ON = frozenset((_commit_models.CommitStatus.PREPARED, _commit_models.CommitStatus.COMMITTED))


def recovers(ctx: _models._InReviewContext, head_sha: str) -> bool:
    """Ask for the settlement of a ping pending over `head_sha` that the thread already carries.

    Returns whether the tick is answered. A thread nobody could read answers it
    too, with nothing posted or written. False where no ping is pending over the
    head, or the thread reads without it.
    """
    receipt = _pending_receipt(ctx.state, head_sha)
    if receipt is None:
        return False
    readable, landed = _found(ctx, receipt)
    if not readable:
        log.info(
            "issue=#%d could not read its thread for the ready ping pending over %.8s; "
            "holding the ping for a later tick", ctx.issue.number, head_sha,
        )
        return True
    if landed is None:
        return False
    log.info(
        "issue=#%d finds the ready ping pending over %.8s already on its thread; not posting it again",
        ctx.issue.number, head_sha,
    )
    _Ping.over(ctx, head_sha).settles(landed)
    return True


def publishes(ctx: _models._InReviewContext, head_sha: str, proves: Callable[[], bool]) -> None:
    """Ask for the ping over `head_sha` to be posted and recorded, under the receipt armed for it.

    A ping already pending over the head keeps its own receipt; otherwise one is
    armed over whatever pending record stands. `proves` is the readiness proof,
    taken again ahead of the post. Nothing says what came of it.
    """
    ping = _Ping.over(ctx, head_sha)
    receipt = _pending_receipt(ctx.state, head_sha) or ping.arms()
    if receipt is not None:
        ping.posts(receipt, proves)


def _pending_receipt(state: PinnedState, head_sha: str) -> str | None:
    """The receipt of the ping `state` records as pending over `head_sha`; None for none, or one of another shape."""
    pending = state.get(_PENDING)
    if not isinstance(pending, dict) or pending.get(_HEAD) != head_sha:
        return None
    receipt = pending.get(_RECEIPT)
    return receipt if _receipts.well_formed(receipt) else None


def _found(ctx: _models._InReviewContext, receipt: str) -> tuple[bool, int | None]:
    """Whether the issue thread read, and the id of a comment of ours on it carrying `receipt`.

    The thread is read from its beginning, less the pinned comment, told by its
    id. The author is asked beside the marker, which anybody could paste.
    """
    gh, issue = ctx.gh, ctx.issue
    marker = _MARKER.format(receipt=receipt)
    try:
        thread = gh.comments_after(issue, None, state_comment_id=ctx.state.comment_id)
    except Exception:
        log.exception("issue=#%d could not read its thread for a ready ping", issue.number)
        return False, None
    landed = next(_receipts.carrying(gh, thread, marker), None)
    return True, None if landed is None else landed.id


def _stops(ctx: _models._InReviewContext, outcome: _commit_models.CommitOutcome, write: str) -> bool:
    """Whether `outcome`, of the ping's `write`, stops it: anything but a candidate measured or a write landed.

    A stop is logged, with the tick's state withheld from every whole-state write
    behind it.
    """
    if outcome.status in _GOES_ON:
        return False
    ctx.state.withheld = True
    log.warning(
        "issue=#%d its ready ping's %s came back %s; going no further, with the pinned comment left as "
        "it stands for the next tick to read",
        ctx.issue.number, write, (outcome.refusal or outcome.status).value,
    )
    return True


@dataclass(frozen=True)
class _Ping:
    """One ping over `head`: the tick deciding it, and the commit its writes land through."""

    ctx: _models._InReviewContext
    head: str
    commit: _commits.ReportCommit

    @classmethod
    def over(cls, ctx: _models._InReviewContext, head_sha: str) -> _Ping:
        """The ping `ctx`'s tick decides over `head_sha`, landing over the reading the tick last confirmed."""
        return cls(ctx, head_sha, _commits.ReportCommit(ctx.gh, ctx.issue, ctx.state))

    def arms(self) -> str | None:
        """Land a fresh receipt for the ping as a checkpoint; None where refused or unconfirmed."""
        receipt = _receipts.mint()
        staged = self.commit.staging()
        staged.set(_PENDING, {_HEAD: self.head, _RECEIPT: receipt})
        if _stops(self.ctx, self.commit.lands(staged, _ARMING), "arming"):
            return None
        return receipt

    def posts(self, receipt: str, proves: Callable[[], bool]) -> None:
        """Post the ping where every reading ahead of the post stands, and ask for its settlement.

        Refused or unread ahead of the post, nothing is posted and the arming
        stands. A post that raised is settled only where the thread then shows it.
        A settlement that does not land leaves the ping posted and still pending,
        for `recovers`.
        """
        stands = self.prepared("settlement's preparation") and proves()
        if not (stands and self.prepared("re-reading behind the proof") and self.still_open()):
            return
        ctx = self.ctx
        words = (
            f":bell: {config.HITL_MENTIONS} PR #{ctx.pr_number} is ready for review/merge."
            f"\n\n{_MARKER.format(receipt=receipt)}"
        )
        try:
            _comments._post_issue_comment(ctx.gh, ctx.issue, ctx.state, words)
        except Exception:
            log.exception("issue=#%d could not post its ready ping", ctx.issue.number)
            landed = _found(ctx, receipt)[1]
            if landed is not None:
                self.settles(landed)
            return
        self.settles(None)

    def prepared(self, step: str) -> bool:
        """Whether the settlement measures over the comment read afresh, each record it is decided on as held.

        Nothing is written; `step` names the reading for the log where it
        stops the ping.
        """
        prepared = self.commit.prepares(
            self.stamped(self.commit.staging()), _SETTLING, ledger_entry=True,
        )
        return not _stops(self.ctx, prepared, step)

    def still_open(self) -> bool:
        """Whether the pull request, read last, is still open on the head the ping names."""
        ctx = self.ctx
        linked = _terminal_reading._linked_pull_request(
            ctx.gh, ctx.issue, ctx.state, "reading the pull request last before posting a ready ping",
        )
        if linked.was_read and linked.state == _OPEN and linked.head == self.head:
            return True
        log.info(
            "issue=#%d its pull request, read last, is %s on %s rather than open on %.8s; not posting its ready ping",
            ctx.issue.number, linked.state if linked.was_read else "unread", linked.head, self.head,
        )
        return False

    def settles(self, landed: int | None) -> None:
        """Ask for the ping recorded as made, entering `landed`, where given, in the ledger."""
        state = self.ctx.state
        if landed is not None:
            _comments._track_orchestrator_comment(state, landed)
        settled = self.commit.lands(self.stamped(state), _SETTLING)
        _stops(self.ctx, settled, "settlement")

    def stamped(self, state: PinnedState) -> PinnedState:
        """`state` with this ping recorded as made, and nothing left pending."""
        state.set(_READY_PING_SHA, self.head)
        state.set(_PENDING, None)
        return state
