# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The claim that a pull request is owed a report because this orchestrator rewrote its head.

This owner is the record, its reader, its retargeting, and its drop. The
record is read all-or-nothing: a claim short of a member, one carrying
another or a value that will not read, or one whose two heads are the same
commit is a claim nobody can describe, which `carries_rewrite_debt` still
reports and no reader here takes for either head.

Who records a debt, how a later rewrite moves it, what pays it, and what it
holds meanwhile are in `docs/state-machine.md#pinned-state` ("Pinned state" and
"The rewritten-head report debt").
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import (
    pinned_formats as _formats,
    pinned_keys as _pinned_keys,
    pinned_values as _pinned_values,
)
from orchestrator.workflow.engine import (
    record_round_trips as _round_trips,
    report_record_keys as _keys,
    report_record_state as _report_record_state,
    report_record_values as _record_values,
    report_records as _records,
    report_settlement_state as _settlement,
)

REWRITE_DEBT = "developer_report_rewrite_debt"

_MEMBERS = frozenset((_keys.PR, _keys.BRANCH, _keys.PREVIOUS_HEAD, _keys.REWRITTEN_HEAD))


@dataclass(frozen=True)
class RewriteDebt:
    """One rewrite of a pull request's head, recorded as owed a report about the head it published.

    `previous_head` is the head the rewrite replaced -- the first one, across a
    retargeting -- and `rewritten_head` the exact commit it published.
    """

    pr_number: int
    branch: str
    previous_head: str
    rewritten_head: str

    def recorded(self) -> dict:
        """The pinned object this debt is written as."""
        return {
            _keys.PR: self.pr_number,
            _keys.BRANCH: self.branch,
            _keys.PREVIOUS_HEAD: self.previous_head,
            _keys.REWRITTEN_HEAD: self.rewritten_head,
        }

    @classmethod
    def read(cls, recorded: object) -> RewriteDebt | None:
        """The debt a recorded object names, read whole, or None."""
        if not isinstance(recorded, dict) or set(recorded) != _MEMBERS:
            return None
        debt = cls(
            pr_number=_pinned_values.as_recorded_number(recorded[_keys.PR]),
            branch=_record_values.as_branch(recorded[_keys.BRANCH]),
            previous_head=_formats.as_hex(recorded[_keys.PREVIOUS_HEAD], _formats.COMMIT_LENGTHS),
            rewritten_head=_formats.as_hex(recorded[_keys.REWRITTEN_HEAD], _formats.COMMIT_LENGTHS),
        )
        read_whole = (
            debt.pr_number is not None,
            debt.branch is not None,
            debt.previous_head is not None,
            debt.rewritten_head is not None,
            # A rewrite that left the head where it was moved nothing a report
            # is owed for.
            debt.previous_head != debt.rewritten_head,
        )
        return debt if all(read_whole) else None

    def retargeted(self, state: PinnedState, rewrite: RewriteDebt) -> RewriteDebt | None:
        """What this debt becomes once `rewrite` is recorded over it in `state`, or None where it is refused.

        A rewrite that published the head this debt names, on its pull
        request and branch, is this debt unchanged whatever head it says it
        replaced: the replay of whichever write recorded or retargeted it.
        Every other rewrite has to be OF that head. Where the report `state`
        last settled is about it, whether or not it paid this debt, the
        rewrite's own debt takes this one's place, a rewrite back onto
        `previous_head` included. Otherwise this debt moves onto the head
        the rewrite published and keeps `previous_head` -- except onto that
        very head, which is refused: what pays this debt there is a settled
        report of it (`pays_the_debt`). A rewrite of any other head is refused,
        since recording it would say this orchestrator made a head somebody
        else pushed, and lose the debt that stands.
        """
        if (rewrite.pr_number, rewrite.branch, rewrite.rewritten_head) == (
            self.pr_number, self.branch, self.rewritten_head,
        ):
            return self
        chained = (rewrite.pr_number, rewrite.branch, rewrite.previous_head) == (
            self.pr_number, self.branch, self.rewritten_head,
        )
        if not chained:
            return None
        if rewrite.follows_the_report(state):
            return rewrite
        if rewrite.rewritten_head == self.previous_head:
            return None
        return replace(self, rewritten_head=rewrite.rewritten_head)

    def follows_the_report(self, state: PinnedState) -> bool:
        """Whether the report `state` last settled is about the head this rewrite replaced.

        On this rewrite's pull request and branch.
        """
        settled = self._settled_subject(state)
        return settled is not None and settled.source_sha == self.previous_head

    def explains(self, state: PinnedState, head: str) -> bool:
        """Whether this debt is exactly why the report `state` last settled is about another head than `head`.

        Only where the pull request `state` pins is the one this debt is
        about, `head` is the commit the rewrite published, and the settled
        report is of the head it replaced, on the same pull request and
        branch.
        """
        pinned = (pinned_pull_request(state), head) == (self.pr_number, self.rewritten_head)
        return pinned and self.follows_the_report(state)

    def owes_a_refresh(self, state: PinnedState, head: str, *, squashed: bool = False) -> bool:
        """Whether a fresh report of `head` is what this debt is owed.

        Only where `head` is the commit the rewrite published on the pull
        request `state` pins, and the settled report is on this debt's pull
        request and branch. Asked once that report is known not to pay
        (`pays_the_debt`), so one of either head the debt names is one only a
        fresh report of `head` replaces.

        A settled report of neither head is one this debt says nothing about.
        `squashed` asks what would be owed were it proved that this
        orchestrator turned the commit it is about into `previous_head`; the
        caller takes that proof itself, since it reads this record. Even then
        the report has to be written against the requirements the issue carries
        now, since one of older requirements is the report the reviewer road
        refuses as stale.
        """
        pinned = (pinned_pull_request(state), head) == (self.pr_number, self.rewritten_head)
        settled = self._settled_subject(state)
        if not pinned or settled is None:
            return False
        if settled.source_sha in {self.previous_head, self.rewritten_head}:
            return True
        return squashed and settled.requirements_revision == state.get(_pinned_keys.USER_CONTENT_HASH)

    def _settled_subject(self, state: PinnedState) -> _records.ReportSubject | None:
        """What the report `state` last settled is about, on this debt's pull request and branch, or None."""
        settled = _settlement.read_current_report(state)
        if settled is None:
            return None
        subject = settled.subject
        if (subject.pr_number, subject.branch) != (self.pr_number, self.branch):
            return None
        return subject


def carries_rewrite_debt(state: PinnedState) -> bool:
    """Whether this issue CLAIMS a rewrite's report debt, readable or not.

    Presence rather than meaning: `read_rewrite_debt` answers None both for an
    issue that owes nothing and for a claim nobody can describe. `null` is no
    claim, since it is what a paid debt leaves.
    """
    return state.get(REWRITE_DEBT) is not None


def read_rewrite_debt(state: PinnedState) -> RewriteDebt | None:
    """The debt this issue carries, or None for none readable."""
    return RewriteDebt.read(state.get(REWRITE_DEBT))


def records_rewrite(state: PinnedState, rewrite: RewriteDebt) -> bool:
    """Stage the debt `rewrite` leaves, or carry the standing one onto it; False, untouched, where neither may be.

    Refused unless `rewrite` reads back as exactly itself, and, over a claim
    already standing, unless that claim reads and `rewrite` is a replay of it
    or a rewrite of the head it names (`RewriteDebt.retargeted`). Measured
    against the comment it lands on, and refused rather than truncated where
    GitHub would refuse the write. The caller writes.
    """
    staged = rewrite if _round_trips.round_trips(RewriteDebt.recorded, RewriteDebt.read, rewrite) else None
    if staged is not None and carries_rewrite_debt(state):
        standing = read_rewrite_debt(state)
        staged = None if standing is None else standing.retargeted(state, rewrite)
    if staged is None:
        return False
    if not _report_record_state.fits_the_comment({**state.state_data, REWRITE_DEBT: staged.recorded()}):
        return False
    state.set(REWRITE_DEBT, staged.recorded())
    return True


def pinned_pull_request(state: PinnedState) -> int | None:
    """The pull request this issue pins, or None where it pins none readable."""
    return _pinned_values.as_identity(state.get(_pinned_keys.PR_NUMBER))


def pays_the_debt(state: PinnedState, head: str) -> bool:
    """Whether the report `state` last settled pays a rewrite's debt for `head`.

    A report about `head` on the pull request the issue pins, PUBLISHED, and
    against the requirements baseline the issue carries now; one settled with
    no mode recorded pays nothing. The claim itself is not asked: once
    such a report settles, the head a reviewer would be handed has its report,
    and a debt for any other is owed to nothing.

    The settled report is read as the pinned comment records it, not re-read
    at its location.
    """
    settled = _settlement.read_current_report(state)
    if settled is None or not head:
        return False
    subject = settled.subject
    return (subject.pr_number, subject.source_sha, subject.requirements_revision, settled.mode) == (
        pinned_pull_request(state), head,
        state.get(_pinned_keys.USER_CONTENT_HASH), _records.ReportMode.PUBLISH,
    )


def drops_rewrite_debt(state: PinnedState) -> bool:
    """Stage the end of the debt this issue claims, where it claims one; whether it did.

    `null` rather than the key's removal, so a reader can tell a debt that was
    paid from an issue that never carried one. The caller writes.
    """
    if not carries_rewrite_debt(state):
        return False
    state.set(REWRITE_DEBT, None)
    return True
