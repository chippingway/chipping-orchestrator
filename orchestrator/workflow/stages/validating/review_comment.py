# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pinned comment a review is bound to, and read against when it returns.

A report another road settles once a tick has read its state is recorded on the
pinned comment and nowhere in hand, while the one the tick resolved for its
reviewer still reads, exactly as it settled, where it was: only the records on
the comment tell the two apart.

Each reading of the comment here is taken afresh, measured against the records
in hand or against an earlier reading as the comment's JSON spells them
(`_moved`), and nothing here writes the comment, parks, or posts. One that will
not read or parse, or is no longer the comment the state was read from, carries
nothing onto the state (`_read`). When a review takes each reading, what one
that moved leads to, and the guarded commit behind it, are in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from dataclasses import dataclass, replace
from types import MappingProxyType

from github.Issue import Issue

from orchestrator import config
from orchestrator.github import PinnedState, client as _client
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    pinned_commit as _pinned_commit,
    report_records as _records,
    review_evidence_prompts as _evidence_prompts,
    review_subjects as _review_subjects,
    review_verdict_records as _verdict_records,
    usage_checkpoint as _usage_checkpoint,
    verification_records as _evidence_records,
)
from orchestrator.workflow.stages.validating import (
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

# The developer report's records: one in flight, the delivery it binds, and the settled pair a settlement replaces.
_REPORT_RECORDS = (
    _records.PENDING_REPORT,
    _records.DELIVERED_REPORT,
    _records.CURRENT_REPORT,
    _records.REPORT_HANDOFF,
)

# What a subject is bound to beyond the report when it is resolved: the pull
# request the issue points at, which it was resolved at.
_BOUND_RECORDS = (*_REPORT_RECORDS, _pinned_keys.PR_NUMBER)

# What a persisted verdict stands on in the comment beyond the report: the
# pull request the issue points at, and the returned verdict itself. The
# evidence it claims is judged by the claim.
_VERDICT_RECORDS = (*_BOUND_RECORDS, _pinned_keys.REVIEW_RETURNED_VERDICT)

# The records an approval and the evidence it rests on answer through.
_APPROVAL_RECORDS = (
    _review_subjects.REVIEW_SUBJECT,
    _review_subjects.RETURNED_SUBJECT,
    _review_subjects.APPROVED_SUBJECT,
    _verdict_records.APPROVED_EVIDENCE,
)

# What `_records_in_hand` holds a road acting on an approval to.
_IN_HAND_RECORDS = (*_BOUND_RECORDS, *_evidence_records.EVIDENCE_RECORDS, *_APPROVAL_RECORDS)

# What `_records_stand` watches, by its `persisted`.
_WATCHED = MappingProxyType({False: _BOUND_RECORDS, True: _VERDICT_RECORDS})

# What a field the comment does not carry reads as, apart from one it carries
# as `null`.
_ABSENT = object()

# A park as the pinned comment records it: whether one stands, and why.
_PARK = (_pinned_keys.AWAITING_HUMAN, _pinned_keys.PARK_REASON)


@dataclass(frozen=True)
class _ResolvedSubject:
    """A subject a reviewer may be handed, and the comment it was resolved over."""

    subject: _review_subjects.ReviewSubject
    # The pinned comment as read once the subject was resolved, which a later reading is measured against.
    resolved_over: dict
    # The workflow verification evidence proved current for that subject,
    # handed over beside it once the launch is recorded; None for none.
    evidence: _evidence_prompts.HandedEvidence | None = None

    def lays_over(self, state: PinnedState, read: dict) -> None:
        """Carry onto `state` what the comment this subject was bound to changed since the tick read it as `read`.

        Every later reading of the round is measured from this one, so what is left out
        of `state` here none would see move. A field both changed is decided as
        `_Reread.lays_over` decides one where the records stood. A field
        the comment already spells as `state` does -- one
        this tick wrote earlier in the tick -- has nothing to carry.
        """
        fields = {*read, *self.resolved_over, *state.state_data}
        agreed = fields.difference(_moved(self.resolved_over, state.state_data, fields))
        since = {field: spelled for field, spelled in read.items() if field not in agreed}
        since.update(
            (field, self.resolved_over[field]) for field in agreed if field in self.resolved_over
        )
        _Reread(stood=True, read=self.resolved_over).lays_over(state, since)

    def carrying(self, before: dict, state: PinnedState) -> _ResolvedSubject:
        """This subject, over its comment with every field `state` changed since `before` taken into it.

        For a write that lands on `state` only the fields it wrote on the
        comment -- the run circuit's launch charge -- whatever `state` changed
        since `before` is what the comment says now.
        """
        comment = dict(self.resolved_over)
        for field in _moved(state.state_data, before, {*before, *state.state_data}):
            written = state.state_data.get(field, _ABSENT)
            if written is _ABSENT:
                comment.pop(field, None)
            else:
                comment[field] = written
        return replace(self, resolved_over=comment)


@dataclass(frozen=True)
class _Reread:
    """What reading the comment again against the one a subject was measured over found."""

    # Whether the records the subject stands on are where they were.
    stood: bool
    # The comment as this reading found it, which is what a later reading of
    # the same run is measured against: this one already took in every move
    # the comment made up to here, and a move this tick kept over another
    # road's, measured again from the older comment, would be decided again.
    read: dict

    def lays_over(self, state: PinnedState, since: dict) -> None:
        """Carry onto `state` what the comment changed since `since`, as the write behind this reading has to keep it.

        Every field the comment changed, save one `state` changed too: that
        keeps both changes where they only advance
        (`state._keeps_both_moves`), and is otherwise this tick's own where
        the records stood and the comment's where they moved. A usage total
        both changed is the comment's (`usage_checkpoint.ACCOUNTING`).
        The ledger of the orchestrator's own comments is merged instead, every
        entry either side holds that names no comment dropped.
        """
        fields = _moved(
            self.read, since, {*since, *self.read} - {_comments._ORCH_COMMENT_IDS},
        )
        _pinned_commit.takes_in(
            state, self.read, {*fields, _comments._ORCH_COMMENT_IDS},
        )
        # The usage accounting is never this tick's own to keep: the checkpoint is its one writer.
        for field in _moved(state.state_data, since, set(fields).difference(_usage_checkpoint.ACCOUNTING)):
            if _state._keeps_both_moves(state, field, self.read, since) or self.stood:
                fields.remove(field)
        for field in fields:
            written = self.read.get(field, _ABSENT)
            if written is _ABSENT:
                state.state_data.pop(field, None)
            else:
                state.set(field, written)
        # The ledger is a set every road adds to, so it is merged rather than
        # carried or kept whole: an id either side recorded is a comment every
        # later prompt has to know as the orchestrator's.
        own = state.get(_comments._ORCH_COMMENT_IDS)
        if isinstance(own, list):
            state.set(_comments._ORCH_COMMENT_IDS, [entry for entry in own if _pinned_values.whole_number(entry)])
        elif own is not None:
            state.state_data.pop(_comments._ORCH_COMMENT_IDS)
        ledger = self.read.get(_comments._ORCH_COMMENT_IDS)
        if not isinstance(ledger, list):
            ledger = []
        _comments._track_orchestrator_comment(state, *sorted(
            entry for entry in ledger if _pinned_values.whole_number(entry)
        ))

    def parks_anew(
        self, gh: _client.GitHubClient, issue: Issue, since: dict, posted: set[int],
    ) -> bool | None:
        """Whether another road recorded a park on this reading since the comment read as `since`; None untold.

        `posted` is the orchestrator's comments this reading carries that the
        road asking never recorded -- another road's posts. A park recorded is
        its flags moved (`_PARK`), one cleared there included. One standing with its flags as `since` had
        them may have been recorded again, which shows only in its notice: one of `posted` that opens by
        naming the human (`config.HITL_MENTIONS`) is that notice or another road's status line, and
        answers None, as does a thread that will not read.
        """
        if _moved(self.read, since, _PARK):
            return True
        if not (posted and self.read.get(_PARK[0])):
            return False
        try:
            thread = gh.comments_after(issue, min(posted) - 1)
        except Exception:
            log.exception(
                "issue=#%d could not read the comments another road posted while "
                "its park was answered, to tell a park's notice among them", issue.number,
            )
            return None
        addressed = any(
            said.id in posted and (said.body or "").startswith(config.HITL_MENTIONS)
            for said in thread
        )
        if addressed:
            log.warning(
                "issue=#%d another road posted a comment naming the human while its "
                "park was answered, which may be a park's notice; writing nothing", issue.number,
            )
            return None
        return False

    def keeps_the_park(self, state: PinnedState) -> None:
        """Put the park on `state` as this reading spells it, a flag it does not carry dropped."""
        _pinned_commit.takes_in(state, self.read, _PARK)
        for field in _PARK:
            state.state_data.pop(field, None)
            spelled = self.read.get(field, _ABSENT)
            if spelled is not _ABSENT:
                state.set(field, spelled)

    def keeps_the_flagged_park(self, state: PinnedState) -> None:
        """Put a `reviewer_cyber_policy` park a continue cleared this tick back on `state`, as this reading has it."""
        _state._keeps_the_flagged_park(state, self.read)


def _resolved_over(
    gh: _client.GitHubClient,
    issue: Issue,
    state: PinnedState,
    purpose: str = "bind the report its reviewer is handed",
) -> dict | None:
    """The comment a subject resolved from `state` is bound to, or None.

    None where the comment will not read or parse, is not the one `state` was
    read from, or carries another report record, pull request, or returned
    verdict than `state` does (`_VERDICT_RECORDS`).
    `purpose` is what the caller was about to do, for the log.
    """
    durable = _read(gh, issue, state, purpose)
    if durable is None:
        return None
    if not _moved(durable.state_data, state.state_data, _VERDICT_RECORDS):
        return dict(durable.state_data)
    log.warning(
        "issue=#%d its pinned comment does not carry the records this tick "
        "holds -- the developer report's, the pull request it points at, or "
        "a reviewer's returned verdict -- so it will not %s; writing nothing "
        "this tick", issue.number, purpose,
    )
    return None


def _records_in_hand(
    gh: _client.GitHubClient,
    issue: Issue,
    state: PinnedState,
    purpose: str,
    beside: tuple[str, ...] = (),
) -> bool:
    """Whether the comment carries the report, evidence, and approval records `state` does, and points where it does.

    False where it moved any of them (`_IN_HAND_RECORDS`), will not read or parse, or is
    no longer the comment `state` was read from. `purpose` is what the road was about to
    do, for the log, and `beside` any record the road also acts on and writes back, held
    to the same reading.
    """
    durable = _read(gh, issue, state, purpose)
    if durable is None:
        return False
    if not _moved(durable.state_data, state.state_data, (*_IN_HAND_RECORDS, *beside)):
        return True
    log.warning(
        "issue=#%d its pinned comment does not carry the developer report, "
        "pull request, verification evidence, approval, or other records this "
        "tick holds, so it will not %s; writing nothing this tick", issue.number, purpose,
    )
    return False


def _records_stand(
    gh: _client.GitHubClient,
    issue: Issue,
    state: PinnedState,
    resolved_over: dict,
    *,
    persisted: bool = False,
) -> _Reread | None:
    """Whether the comment still carries the records a verdict stands on (`_WATCHED`) as `resolved_over` spells them.

    Its answer is `stood`. Either way what the comment changed since `resolved_over` is carried onto `state`
    (`_Reread.lays_over`), the evidence records a persisted verdict's claim is judged over included. None where the
    comment will not read or parse, or is
    not the one `state` was read from, which carries nothing -- a record read
    back empty is no settlement to keep. `persisted` watches the returned
    verdict on the comment beside the records every caller is held to
    (`_VERDICT_RECORDS`).
    """
    durable = _read(
        gh, issue, state, "see whether a report settled while the reviewer ran",
    )
    if durable is None:
        return None
    reread = _Reread(
        stood=not _moved(durable.state_data, resolved_over, _WATCHED[persisted]),
        read=dict(durable.state_data),
    )
    reread.lays_over(state, resolved_over)
    if not reread.stood:
        log.warning(
            "issue=#%d the records its reviewer's verdict stands on moved on the "
            "pinned comment since its subject was resolved; keeping them and not "
            "acting on the verdict", issue.number,
        )
    return reread


def _read(
    gh: _client.GitHubClient, issue: Issue, state: PinnedState, purpose: str,
) -> PinnedState | None:
    """The comment `state` was read from, read afresh and admitted, or None logged.

    None as well where the fresh reading is another comment -- the pinned
    comment replaced, or gone -- since a whole-state write goes to the comment
    `state` names, or, that one gone, pins a new one, beside any that
    replaced it.
    """
    try:
        durable = gh.read_pinned_state(issue)
    except Exception:
        log.exception(
            "issue=#%d could not read its pinned comment to %s; ending the "
            "tick with nothing written", issue.number, purpose,
        )
        return None
    if not durable.supported:
        log.error(
            "issue=#%d its pinned comment is refused admission (%s) where it is "
            "read to %s; ending the tick with nothing written",
            issue.number, durable.admission_status.value, purpose,
        )
        return None
    if durable.comment_id != state.comment_id:
        log.warning(
            "issue=#%d its pinned comment is %s where this tick read %s, so it "
            "will not %s; ending the tick with nothing written",
            issue.number, durable.comment_id, state.comment_id, purpose,
        )
        return None
    return durable


def _moved(durable: dict, in_hand: dict, fields: Iterable[str]) -> list[str]:
    """The fields two readings of the comment spell differently.

    Compared as the comment's JSON spells them rather than as Python values,
    for the reason `pinned_commit_models` gives.
    """
    return [
        field for field in fields
        if (field in durable, json.dumps(durable.get(field), sort_keys=True))
        != (field in in_hand, json.dumps(in_hand.get(field), sort_keys=True))
    ]
