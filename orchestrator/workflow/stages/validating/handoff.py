# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What an approved review posts on its pull request, what it seeds after, and what its writes are held to.

The approval comment is the one post nothing is owed for. It carries no count,
no later step depends on it, and a thread that would not take it is no reason
to hold a verified branch out of `documenting` -- so its failure is logged and
the road carries on.

What an approval's tail writes, save the record of what it posted (`_POSTED`), is
held to the records it rests on twice: by a reading of the comment ahead of the
write, `_holds_its_records` for most, and by the guarded commit it lands as
(`_Held.lands`), decided on `HELD_ON` and owning what the write declares beside what
the tick staged. Which records those are, and what a move of each leaves, is in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import copy
import logging
from dataclasses import dataclass, replace
from functools import partial

from github.Issue import Issue

from orchestrator import config
from orchestrator.git.verification import (
    models as _verify_models,
    probes as _probes,
    status as _worktree_status,
)
from orchestrator.github import PinnedState, client as _client
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    pinned_commit_models as _commit_models,
    report_commits as _commits,
    report_delivery as _report_delivery,
    review_subjects as _review_subjects,
    review_verdict_records as _verdict_records,
    verification_records as _evidence_records,
)
from orchestrator.workflow.stages.validating import (
    approved_evidence as _approved_evidence,
    models as _models,
    review_comment as _review_comment,
    review_verdicts as _verdicts,
    squash_writes as _squash_writes,
    watermarks as _watermarks,
)

log = logging.getLogger("orchestrator.workflow")

# The records the tail's writes are held to as the state in hand spells them: the
# report, pull-request, returned-verdict, and verification-evidence records.
_HELD_RECORDS = (*_review_comment._VERDICT_RECORDS, *_evidence_records.EVIDENCE_RECORDS)

# What a write the squash makes is about to do, for the log where the records
# moved under it and it is refused.
_SQUASH_WRITE = "let its squash write the state in hand over it"

# What reading the comment again behind a write it refused is for.
_UNLANDED = "record what it posted behind a write the comment refused"

# The refusals a comment's room earns: a candidate past what one comment holds,
# and one the write's own check of its room refused.
_NO_ROOM = frozenset((_commit_models.CommitRefusal.OVERFLOW, _commit_models.CommitRefusal.INADMISSIBLE))

# A park's flags, which the handoff clears and a failed squash's park sets.
_PARK_FLAGS = frozenset((_pinned_keys.AWAITING_HUMAN, _pinned_keys.PARK_REASON))

# What the approval answers through beside the records in hand, measured from
# the comment as the tail last read or wrote it: the review subjects and its
# evidence claim, and the report debt a review subject stands only without --
# a report owed is one the pull request does not carry as the approval read it.
_APPROVED_OVER = (*_review_comment._APPROVAL_RECORDS, _report_delivery.OWED_REPORT)

# The records the approval was proved over, whose move refuses everything it
# holds and retires the verdict it finishes (`_holds_its_records`).
_PROVED_OVER = frozenset((*_HELD_RECORDS, *_APPROVED_OVER))

# What another road moving on its own holds the tail with its verdict kept: a park,
# which a human answers, and a collapse record or its handoff, which the squash
# recovery answers. Measured, as `_APPROVED_OVER` is, from the comment as the
# tail last read or wrote it, since the tail clears a park and ends a collapse
# itself.
_HELD_APART = frozenset((*_PARK_FLAGS, *_squash_writes.COLLAPSE_RECORDS))

# What each guarded write of the tail but `_POSTED` is decided on, exactly as the
# reading it was decided over spells it: the records `_holds_its_records` holds the tail
# to, with every record a report debt is read from. A write
# staging one of them unchanged -- a park over a reading already parked, a drop
# of a verdict another road replaced -- would otherwise land beside another
# road's move of it unseen.
HELD_ON = frozenset((*_PROVED_OVER, *_HELD_APART, *_report_delivery.REPORT_DEBT))

# A write the squash makes of its own: the collapse it records ahead of its
# rewrite, or drops behind a rollback, and the size gate's records, which ride
# it as what the tick staged.
_THROUGH = _commits.ReportWrite(owned=_squash_writes.COLLAPSE_RECORDS, decided_on=HELD_ON)

# The end of the verdict the approval holds, beside whatever the tick staged.
RETIRES = _commits.ReportWrite(owned=frozenset((_pinned_keys.REVIEW_RETURNED_VERDICT,)), decided_on=HELD_ON)

# The handoff ahead of the label move, which `_Held.settles` widens by what the evidence owes.
HANDOFF = _commits.ReportWrite(
    owned=frozenset((
        _pinned_keys.REVIEW_RETURNED_VERDICT,
        _review_subjects.APPROVED_SUBJECT,
        _verdict_records.APPROVED_EVIDENCE,
        *_PARK_FLAGS,
        *_squash_writes.COLLAPSE_RECORDS,
    )),
    decided_on=HELD_ON,
)

# What the evidence the approval rests on owes a head, recorded in a write of
# its own -- the carry, or the evidence invalidated with the handoff over it.
CARRIED = _commits.ReportWrite(owned=frozenset(), decided_on=HELD_ON)

# What a tail whose records moved still writes over the comment as it stands:
# its posts' ledger entries, merged, and the end of the verdict it holds, only
# where that is still the one waiting.
_POSTED = _commits.ReportWrite(
    owned=frozenset((_comments._ORCH_COMMENT_IDS, _pinned_keys.REVIEW_RETURNED_VERDICT)),
    decided_on=frozenset((_pinned_keys.REVIEW_RETURNED_VERDICT,)),
)

# The park a failed squash takes: its flags, the verdict it retires, and the
# ledger entry and the issue-thread mark that posting its notice moves.
SQUASH_PARK = _commits.ReportWrite(
    owned=frozenset((
        _pinned_keys.REVIEW_RETURNED_VERDICT,
        *_PARK_FLAGS,
        _pinned_keys.LAST_ACTION_COMMENT_ID,
        _comments._ORCH_COMMENT_IDS,
    )),
    decided_on=HELD_ON,
)


@dataclass
class _Held:
    """What an approval's tail holds across the requests and writes it makes.

    `verdict` is the returned verdict the approval behind the tail finishes --
    the approval its own run returned, of that round and subject -- and the
    only one any of its writes retires: None where none waits. `subject` is the
    review subject that approval was of, as recorded, and `gate_run` the run its
    verify gate made this tick; the recovery of a squash an earlier tick did not
    finish holds none of the three. `comment` is the pinned comment as the tail
    last read or wrote it, which the next reading is measured from; None where
    that reading takes the state in hand whole over the comment instead.
    """

    verdict: _verdict_records.ReturnedVerdict | None
    subject: dict | None = None
    comment: dict | None = None
    gate_run: _verify_models.VerifyResult | None = None

    @classmethod
    def of_the_approval(
        cls, state: PinnedState, run: _models._ReviewerRun, gate_run: _verify_models.VerifyResult | None = None,
    ) -> _Held:
        """What the approval `run` returned holds.

        Its subject, the verdict `state` has waiting if it is that, and
        `gate_run`, the run its verify gate made.
        """
        waiting = _verdicts.read_returned_verdict(state)
        subject = run.subject.recorded()
        if waiting is not None and (waiting.round_n, waiting.verdict, waiting.subject) != (
            run.round_n, _verdict_records.APPROVED, subject,
        ):
            waiting = None
        return cls(waiting, subject, gate_run=gate_run)

    def lands(
        self, gh: _client.GitHubClient, issue: Issue, state: PinnedState, write: _commits.ReportWrite,
    ) -> bool | None:
        """Commit what `state` staged as `write` over `issue`'s pinned comment, guarded; whether it landed.

        What landed is the comment the tail last wrote: a
        copy to its depth, since the state in hand goes on being staged on
        after the write, and a record it changes in place would otherwise read
        as the comment having changed it. None where the comment
        has no room for the candidate it would send -- past what one comment
        holds, or refused by the write's own check of its room
        (`write.admits`) -- and False where the commit was refused otherwise, or
        never confirmed. A refusal naming a record the
        tail holds that moved under the commit itself is answered as a move
        `_holds_its_records` catches: what the tail posted is recorded over
        the comment read again, where it reads, and the verdict it holds retired
        where that record is one the approval was proved over.
        """
        landed = _squash_writes.lands(gh, issue, state, write)
        if landed.status is _commit_models.CommitStatus.COMMITTED:
            self.comment = copy.deepcopy(state.state_data)
            return True
        if landed.refusal in _NO_ROOM:
            return None
        durable = None
        if HELD_ON.intersection(landed.fields):
            durable = _review_comment._read(gh, issue, state, _UNLANDED)
        if durable is not None:
            proved = _PROVED_OVER.intersection(landed.fields)
            kept = self if proved else replace(self, verdict=None)
            _records_what_it_posted(gh, issue, state, durable, kept)
        return False

    def settles(
        self, gh: _client.GitHubClient, issue: Issue, state: PinnedState, carried, write: _commits.ReportWrite,
    ) -> bool:
        """Land `write` with what `carried` owes the head staged beside it; whether it landed.

        `carried` is the decision on the evidence the approval rests on
        (`squash_evidence.SquashEvidence`), staged onto `state` and owned by
        the write that carries it. A carry the complete candidate has no room to
        record or settle (`SquashEvidence.admits`) is
        invalidated in its place, in a commit of its own over `state` as it
        stood before the carry was staged (`SquashEvidence.without_room`),
        which carries no transaction and so may fit where the carry did not.
        A decision with no carry is not retried.
        """
        unstaged = copy.deepcopy(state.state_data)
        carried.stages(state, issue.number)
        carrying = write.owning(*carried.writes).admitting(carried.admits)
        landed = self.lands(gh, issue, state, carrying)
        if landed is not None or carried.carry is None:
            return bool(landed)
        state.state_data = unstaged
        carried = carried.without_room()
        carried.stages(state, issue.number)
        carrying = write.owning(*carried.writes)
        return bool(self.lands(gh, issue, state, carrying))

    def follows(self, gate):
        """`gate`, its client holding each write of its issue's pinned comment to the records in hand, and following it.

        Each write is held first to the comment still carrying those records
        (`_holds_its_records`), then landed as a guarded commit owning the squash's
        own records beside what the tick staged (`_THROUGH`). Why a squash is
        handed such a client is `squash_writes`'s.
        """
        holds = partial(_holds_its_records, gate.gh, gate.issue, purpose=_SQUASH_WRITE, held=self)
        lands = partial(self.lands, gate.gh, gate.issue, write=_THROUGH)
        return _squash_writes.followed(gate, holds, lands, self)

    def checkout_stands(self, gate) -> bool | None:
        """Whether the gate's checkout still stands on the head the approval was of, clean; None where unread.

        True where the tail holds no subject.
        """
        reviewed = _review_subjects.ReviewSubject.commit_recorded_in(self.subject)
        if reviewed is None:
            return True
        head = _probes._head_sha(gate.worktree)
        tree = _worktree_status._worktree_status(gate.worktree)
        if not head or not tree.readable:
            return None
        if head == reviewed and tree.is_clean:
            return True
        log.info(
            "issue=#%s its checkout stands on %s%s, not the %s its approval "
            "was of; not acting on that approval this tick", gate.issue.number,
            head, "" if tree.is_clean else " with uncommitted changes", reviewed,
        )
        return False

    def evidence_stands(self, gate) -> bool | None:
        """Whether the evidence the verdict held here was proved over still proves; None where it could not be read.

        Proved as `approved_evidence.refusal` proves it. True where the tail holds no claim.
        """
        claim = None if self.verdict is None else self.verdict.evidence
        if claim is None:
            return True
        refusal = _approved_evidence.refusal(gate.gh, gate.spec, gate.issue, gate.state, claim)
        if refusal:
            log.info(
                "issue=#%s the verification evidence its approval was proved "
                "over no longer proves: %s", gate.issue.number, refusal,
            )
        return None if refusal is None else not refusal

    def records_the_approval(self, state: PinnedState, subject) -> None:
        """Stage the approval this tail finishes: its subject, and the evidence its verdict was proved over."""
        _review_subjects.record_approved(state, subject)
        _approved_evidence.records(state, None if self.verdict is None else self.verdict.evidence)


def _post_approval_comment(
    gh: _client.GitHubClient,
    issue: Issue,
    state: PinnedState,
    reviewer_run: _models._ReviewerRun,
) -> None:
    if reviewer_run.pr_number is None:
        return
    try:
        _comments._post_pr_comment(
            gh,
            int(reviewer_run.pr_number),
            state,
            f":white_check_mark: {config.REVIEW_AGENT} review approved.",
        )
    except Exception:
        log.exception(
            "issue=#%s could not post approval to PR #%s",
            issue.number,
            reviewer_run.pr_number,
        )


def _squash_notice_posted(
    gh: _client.GitHubClient,
    issue: Issue,
    state: PinnedState,
    pr_number,
    squashed_count: int,
) -> bool:
    """Tell the pull request how much history the force-push replaced; False where posting a notice it owed raised.

    Nothing is owed where no history was replaced by less of it -- a count of 1
    is a commit rewritten for its subject alone -- and an
    issue with no pull request has nowhere to say it.
    """
    if pr_number is None or squashed_count <= 1:
        return True
    try:
        _comments._post_pr_comment(
            gh, int(pr_number), state,
            f":package: squashed {squashed_count} commits to 1",
        )
    except Exception:
        log.exception(
            "issue=#%s could not post squash notice to PR #%s; leaving the "
            "collapse recorded so a later tick can announce it",
            issue.number, pr_number,
        )
        return False
    return True


def _holds_its_records(
    gh: _client.GitHubClient, issue: Issue, state: PinnedState, purpose: str, held: _Held,
) -> bool:
    """Whether the comment still carries the records the tail holds, as `state` or its last reading spells them.

    `purpose` names the write this is asked ahead of. The records of
    `_HELD_RECORDS` are read against `state`; those of `_APPROVED_OVER` and
    `_HELD_APART`, some of which the tail stages, clears, or ends itself, against
    `held.comment`, the comment as the tail last read or wrote it -- while that
    is None, the first of the two against `state` and the second not at all.

    Where the records stand, `state` is laid over the comment as read,
    measured from `held.comment` -- or, where that is None, taken whole over
    it, only the ledger of the orchestrator's own comments merged
    (`review_comment._Reread.lays_over`) -- and that reading is what the next
    one is measured from. Where they moved, nothing `state` holds is written
    over them but what the tail posted -- and the end of the verdict it holds,
    where a record the approval was proved over moved
    (`_records_what_it_posted`) -- and `state` is withheld from every
    whole-state write behind this. A comment that will not read, or is no
    longer the one `state` was read from, is left as it stands.
    """
    durable = _review_comment._read(gh, issue, state, purpose)
    if durable is None:
        return False
    measured = state.state_data if held.comment is None else held.comment
    proved = _review_comment._moved(durable.state_data, state.state_data, _HELD_RECORDS) or _review_comment._moved(
        durable.state_data, measured, _APPROVED_OVER,
    )
    apart = held.comment is not None and _review_comment._moved(
        durable.state_data, held.comment, _HELD_APART,
    )
    if proved or apart:
        log.warning(
            "issue=#%s its pinned comment does not carry the developer report, "
            "pull request, verdict, verification evidence, review subject, approval "
            "claim, report debt, park, or collapse records this tick holds, so it will "
            "not %s; recording only the comments it posted, and retiring the verdict it "
            "holds where what moved is a record its approval was proved over",
            issue.number, purpose,
        )
        state.withheld = True
        _records_what_it_posted(
            gh, issue, state, durable, held if proved else replace(held, verdict=None),
        )
        return False
    read = dict(durable.state_data)
    _review_comment._Reread(stood=True, read=read).lays_over(
        state, read if held.comment is None else held.comment,
    )
    held.comment = read
    return True


def _records_what_it_posted(
    gh: _client.GitHubClient, issue: Issue, state: PinnedState, durable: PinnedState, held: _Held,
) -> None:
    """Write over `durable` only the comments `state` records as posted, and the end of the verdict `held` holds.

    A post is owed its entry whatever moved, since that ledger is how a later
    prompt tells an orchestrator comment, while a verdict another road put in the
    place of the one held stays for that road. An entry naming no comment is
    nobody's post. Committed guarded by `durable` (`_POSTED`), and not attempted
    where neither changes the comment.
    """
    ledger = durable.get(_comments._ORCH_COMMENT_IDS)
    posted = state.get(_comments._ORCH_COMMENT_IDS)
    if not isinstance(posted, list):
        posted = []
    ours = sorted(entry for entry in posted if _pinned_values.whole_number(entry))
    _comments._track_orchestrator_comment(durable, *ours)
    retired = _verdicts.drops_the_verdict(durable, only=held.verdict)
    if durable.get(_comments._ORCH_COMMENT_IDS) != ledger or retired:
        _squash_writes.lands(gh, issue, durable, _POSTED)


def _seed_in_review_handoff_watermarks(
    gh: _client.GitHubClient, issue: Issue, state: PinnedState, pr_number,
) -> None:
    """Seed the in_review watermarks off a snapshot of both threads, or leave every one as persisted.

    A pull request or a thread that will not answer is not fatal. The
    snapshot is abandoned and nothing is seeded rather than an approved
    branch being stranded on a read: each watermark stays exactly as
    persisted, an unset one included, and one still unset when in_review runs is its
    to initialize (`in_review/watermarks.py`). Nothing is written in its place,
    since a value nobody walked to would claim feedback read that no run
    received, or hide the unset field the initialization is keyed on.
    """
    if pr_number is None:
        return
    try:
        walked = _watermarks._latest_pr_comment_ids(gh, issue, gh.get_pr(int(pr_number)), state)
    except Exception as error:  # noqa: BLE001 - an unread snapshot leaves the watermarks to in_review's initialization
        # Surface the failure but skip the traceback -- it adds no signal.
        log.warning(
            "issue=#%s could not snapshot PR #%s for in_review "
            "handoff: %s", issue.number, pr_number, error,
        )
        return
    _seed_in_review_pr_watermarks(state, *walked)


def _seed_in_review_pr_watermarks(
    state: PinnedState, issue_wm: int | None, review_wm: int | None,
) -> None:
    """Ratchet the three in_review watermarks to what the snapshot's walk reached.

    The walk answers None for the inline surface (`watermarks._latest_pr_comment_ids`)
    and no summary value is seeded; `_ratchet_watermark` turns each unset one into 0.
    """
    state.set(
        _pinned_keys.PR_LAST_COMMENT_ID,
        _watermarks._ratchet_watermark(state.get(_pinned_keys.PR_LAST_COMMENT_ID), issue_wm),
    )
    state.set(
        "pr_last_review_comment_id",
        _watermarks._ratchet_watermark(state.get("pr_last_review_comment_id"), review_wm),
    )
    state.set(
        "pr_last_review_summary_id",
        _watermarks._ratchet_watermark(state.get("pr_last_review_summary_id"), None),
    )
