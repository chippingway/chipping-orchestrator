# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The publication a gate call taken PAST the first push is entered on.

What is HERE is the entry -- the three facts a call taken
past publication has that one taken before it does not, and the refusals that
make freezing them fail closed rather than open -- and whether that pull
request has ended, read fail-OPEN where a tick hands itself back and
fail-CLOSED immediately before a push. What the entry freezes, and why, is
in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from orchestrator import config
from orchestrator.git.verification import status as _worktree_status
from orchestrator.github.client import GitHubClient
from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.implementing import (
    late_approval_reading as _late_approval_reading,
    late_gate_models as _late_gate_models,
    late_park_notices as _late_park_notices,
    late_publication_state as _late_publication_state,
    late_records as _records,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel
from orchestrator.workflow.transitions import publishes_onto_a_pull_request

log = logging.getLogger("orchestrator.workflow")


# What a pull request has to be for a candidate to be measured against it.
_OPEN = "open"


# What the moved-publication refusal is logged and reported as. It is not a
# reading that failed but a reading nothing may be taken over, so it is named
# rather than borrowing one of the measurement failures.
_MOVED_HEAD = "the pull request moved under the frozen pair"


# Why an entry could not be frozen, spelled as the park comment reads it.
_NO_SOURCE_STAGE = (
    "it is not on a workflow state that publishes onto a pull request the "
    "remote already carries"
)


_NO_PULL_REQUEST = "it records no pull request to measure against"


_UNREADABLE_PULL_REQUEST = "pull request #{number} could not be read"


_CLOSED_PULL_REQUEST = "pull request #{number} is {state} rather than open"


# What a pull request open on some other branch is refused as. The record's
# own two fields disagreeing is exactly the shape this catches, so both are
# named: the branch the push is about to take, and the one the pull request
# the SAME record points at is open on.
_DISAGREEING_BRANCH = (
    "pull request #{number} is open on `{read}` rather than on `{expected}`, "
    "which is the branch this publication would push"
)


# What a pull request whose head lives somewhere else is refused as. A fork
# can carry the same ref name at the same commit, so neither of the two below
# tells it from this repository's own publication.
_FOREIGN_REPOSITORY = (
    "pull request #{number} has its head in `{read}` rather than in "
    "`{expected}`, so it is not a publication this issue could have made"
)


_UNREADABLE_HEAD = (
    "pull request #{number} names no head this reading could use"
)


_UNNAMEABLE_HEAD = (
    "the head this call was entered on is not a whole object id, so there is "
    "nothing to pin a push against"
)


_DISAGREEING_HEAD = (
    "this call was entered on `{expected}` and pull request #{number} stands "
    "at `{read}`, so the two do not describe the same publication"
)


_UNPROVABLE_TREE = (
    "the worktree is not provably clean, so the diff a push would publish is "
    "not the diff anything here could measure"
)


_ENTRY_PARK = (
    "{mentions} the commit in this issue's worktree has not been pushed: "
    "before a candidate joins a pull request the remote already carries, what "
    "that pull request would come to is measured against a ceiling of "
    "{threshold} -- and this issue could not be entered into that reading "
    "because {refusal}. Nothing was pushed and nothing was discarded. Clear "
    "what the entry needs and the next tick takes the reading again."
)


# How a frozen publication can fail to be the one this tick reads. Each is
# spelled as the park comment reads it, because what an operator has to
# reconcile differs by which of them moved.
_DAMAGED_PUBLICATION = (
    "the record says it was entered on a publication and cannot name all of "
    "it, so there is nothing to compare this one against"
)


_PR_CHANGED = (
    "it was measured against pull request #{frozen} and this issue now "
    "records #{read}"
)


_STAGE_CHANGED = (
    "it was entered from `{frozen}` and this issue is on `{read}`"
)


_HEAD_CHANGED = (
    "pull request #{number} was standing at `{frozen}` and stands at "
    "`{read}` now"
)


_MOVED_PUBLICATION_PARK = (
    "{mentions} this issue's committed candidate was measured against a "
    "publication this tick cannot confirm is the same one: {disagreement}. "
    "The pair this issue froze no longer describes what that pull request "
    "would come to, so nothing was pushed and nothing was discarded. "
    "Reconcile the branch with what landed -- or repair the pinned comment -- "
    "then commit again so the candidate is measured afresh."
)


def _frozen_entry(
    gate: _late_gate_models._Gate, entered: _late_gate_models._Entered,
) -> _late_gate_models._PublicationEntry:
    """The publication this call is entered on, or the reason there is none.

    Read in the order the refusals matter in, so a park names the first thing
    that was missing rather than a later step standing in for it: the tree,
    then the stage, then the pull request and the head on it. The stage and
    the head are the CALLER's where it has them, and are checked all the same.
    """
    if not _worktree_status._worktree_status(gate.worktree).is_clean:
        return _late_gate_models._PublicationEntry(refusal=_UNPROVABLE_TREE)
    stage = entered.stage or gate.gh.workflow_label(gate.issue)
    if not publishes_onto_a_pull_request(stage):
        return _late_gate_models._PublicationEntry(refusal=_NO_SOURCE_STAGE)
    number = _pinned_values.as_identity(gate.state.get(_state._PR_NUMBER))
    if not number:
        return _late_gate_models._PublicationEntry(refusal=_NO_PULL_REQUEST)
    return _entered_on(
        gate, stage, number, entered,
        _this_issues_own(gate, entered, number),
    )


def _this_issues_own(
    gate: _late_gate_models._Gate, entered: _late_gate_models._Entered, number: int,
) -> frozenset:
    """The commits a publication standing here would be this issue's own push.

    Three ways to be one, and every one of them is a DURABLE record
    of a push this workflow decided on or made: the commit an approval says is
    still owed a push, the candidate a frozen record is being reconciled
    against, and a receipt of the candidate in hand pushed from the head this
    call was entered on onto the pull request it is freezing. The caller's own
    candidate alone is never one of them.
    """
    recorded = _late_state.read_late_generation(gate.state)
    receipt = _late_publication_state._publication_from(gate.state, entered.head, number)
    return frozenset(filter(None, (
        _late_approval_reading._approved_commit(gate.state),
        recorded.candidate_sha,
        receipt if receipt == entered.candidate else "",
    )))


def _entered_on(
    gate: _late_gate_models._Gate,
    stage: WorkflowLabel,
    number: int,
    entered: _late_gate_models._Entered,
    landed: frozenset,
) -> _late_gate_models._PublicationEntry:
    """Freeze the pull request this call is entered on, or say why not.

    A pull request that is not open, or whose head lives in another
    repository, refuses whoever named the head.
    """
    reading = _PublicationReading.taken(gate.gh, number)
    if reading.refusal:
        return reading.refusal
    if reading.state != _OPEN:
        return _late_gate_models._PublicationEntry(
            refusal=_CLOSED_PULL_REQUEST.format(
                number=number, state=reading.state,
            ),
        )
    if not gate.gh.is_own_repository(reading.head_repo):
        return _late_gate_models._PublicationEntry(
            refusal=_FOREIGN_REPOSITORY.format(
                number=number,
                read=reading.head_repo,
                expected=gate.gh.repo_slug,
            ),
        )
    return reading.standing_head(number, stage, entered, landed)


@dataclass(frozen=True)
class _PublicationReading:
    """One pull request as this tick found it, or the refusal that found none.

    Both facts together because both are requests and both fail together: what
    a caller may act on is a reading where every one of them came back, and a
    reading where any did not is one refusal rather than a state with a head
    missing from it.

    Taken through the constructor below rather than by a caller reading the
    fields off a fetched object, because a fetched pull request is LAZY: the
    lookup asks GitHub nothing and the requests that can fail are the
    attribute accesses behind it. A `try` around the lookup alone leaves those
    two to raise out of a gate whose whole contract is to fail closed, and an
    exception on the road to a park is a park nobody takes.
    """

    state: str = ""
    head: str | None = None
    # The branch that head is the tip OF, which is the other half of naming a
    # publication: a pull request standing on the commit in hand says nothing
    # about where a push would land unless it is the branch that push names.
    head_branch: str | None = None
    # The repository that branch lives in, which is what makes the two above
    # identify anything at all: a fork carries the same ref names over the same
    # commits, so a pull request from one satisfies every other term here while
    # pointing at a branch no push of this issue's has ever touched.
    head_repo: str | None = None
    # The fetched pull request the three above were read off, for the one
    # caller that needs the OBJECT rather than a fact about it. Carried out of
    # the guarded read instead of fetched again beside it, because a second
    # lookup is a second moment: a pull request this reading proved open can
    # be closed by the time another answers, and the object that answer hands
    # back is one nothing here checked. Out of the comparison, since two
    # readings of one pull request describe the same publication however
    # PyGithub spells the object.
    pull_request: object | None = field(default=None, compare=False)
    refusal: _late_gate_models._PublicationEntry | None = None

    def standing_head(
        self,
        number: int,
        stage: WorkflowLabel,
        entered: _late_gate_models._Entered,
        landed: frozenset,
    ) -> _late_gate_models._PublicationEntry:
        """The head this call freezes, or why the two readings name none.

        A pull request open on another branch than the push names, a head
        either reading cannot name as a whole object id, and two heads that
        differ where the tip is not in `landed` each refuse, preferring
        neither reading.

        What is frozen is what the publication is STANDING on, which is what
        the caller's head was checked against rather than a second name for
        it. The two are one commit on every ordinary call; where the carve-out
        let them differ, the tip is what says whether the push has anything
        left to send.
        """
        if entered.branch and self.head_branch != entered.branch:
            return _late_gate_models._PublicationEntry(
                refusal=_DISAGREEING_BRANCH.format(
                    number=number, read=self.head_branch,
                    expected=entered.branch,
                ),
            )
        observed = _formats.as_hex(self.head, _formats.COMMIT_LENGTHS)
        if not observed:
            return _late_gate_models._PublicationEntry(
                refusal=_UNREADABLE_HEAD.format(number=number),
            )
        named = _formats.as_hex(entered.head, _formats.COMMIT_LENGTHS)
        if entered.head and not named:
            return _late_gate_models._PublicationEntry(refusal=_UNNAMEABLE_HEAD)
        if named and named != observed and observed not in landed:
            return _late_gate_models._PublicationEntry(
                refusal=_DISAGREEING_HEAD.format(
                    expected=named, number=number, read=observed,
                ),
            )
        return _late_gate_models._PublicationEntry(
            stage=stage, pr_number=number, published_sha=observed,
        )

    @classmethod
    def is_over(cls, gh: GitHubClient, number: int) -> bool:
        """Whether this pull request has already merged or been closed.

        Read fail-OPEN: an unreadable pull request, and a caller naming none
        at all, answer False and leave the tick to the road that takes its own
        reading and parks with the reason it fails for.
        """
        reading = cls._of(gh, number)
        return reading is not None and reading.state != _OPEN

    @classmethod
    def still_open(cls, gh: GitHubClient, number: int) -> bool:
        """Whether this pull request is one a push may still land on.

        The same reading as `is_over` beside it and the opposite failure
        direction: a reading that did not come back answers False, and so
        does a caller naming no pull request.

        The OPEN state and nothing else, which is all a barrier about endings
        has to know. A caller acting on the pull request itself asks
        `standing_exactly_on` below instead, since where a publication is
        standing is a different question from whether it has ended.
        """
        reading = cls._of(gh, number)
        return reading is not None and reading.state == _OPEN

    @classmethod
    def standing_exactly_on(
        cls, gh: GitHubClient, number: int, branch: str, head: str,
    ):
        """The pull request `number` still standing exactly there, or None.

        The object handed back is the one the reading was taken OFF, not a
        second fetch of the same number: a caller that checked one answer and
        then acted on another has acted on a pull request nothing proved, and
        the window between the two is exactly where somebody moves it.

        None for every disagreement and for a reading that did not come back.

        Every term the freeze and the delivery proof are held to, asked once
        more off this one reading: open, in this repository, on the branch the
        push named, and standing on the commit it sent.
        """
        reading = cls._of(gh, number)
        if reading is None:
            return None
        observed = _formats.as_hex(reading.head, _formats.COMMIT_LENGTHS)
        stands = (
            reading.state == _OPEN
            and gh.is_own_repository(reading.head_repo)
            and reading.head_branch == branch
            and observed == head
        )
        return reading.pull_request if stands else None

    @classmethod
    def taken(cls, gh: GitHubClient, number: int) -> _PublicationReading:
        """Ask the remote for a pull request's state and head, or refuse."""
        try:
            return cls._facts(gh, number)
        except Exception:
            log.warning(
                "pull request #%d could not be read for the size gate",
                number, exc_info=True,
            )
        return cls(
            refusal=_late_gate_models._PublicationEntry(
                refusal=_UNREADABLE_PULL_REQUEST.format(number=number),
            ),
        )

    @classmethod
    def _of(cls, gh: GitHubClient, number: int) -> _PublicationReading | None:
        """One numbered pull request as it reads now, or None for no reading.

        The shared half of the two answers above, so each of them spells only
        the direction it fails in. None is "this host cannot say", which
        covers a caller naming no pull request at all and a request that did
        not come back.
        """
        if not number:
            return None
        reading = cls.taken(gh, number)
        return reading if reading.refusal is None else None

    @classmethod
    def _facts(cls, gh: GitHubClient, number: int) -> _PublicationReading:
        """The lookup and the lazy reads behind it, as one reading."""
        pull_request = gh.get_pr(number)
        head = getattr(pull_request, "head", None)
        return cls(
            pull_request=pull_request,
            state=gh.pr_state(pull_request),
            head=getattr(head, "sha", None),
            head_branch=getattr(head, "ref", None),
            head_repo=getattr(
                getattr(head, "repo", None), "full_name", None,
            ),
        )


def _refused_entry(
    gate: _late_gate_models._Gate,
    recorded: LateGeneration,
    entry: _late_gate_models._PublicationEntry,
) -> bool:
    """Park a call that could not be entered, and publish nothing.

    Reported under the record the issue already has, or under an identity
    minted for the report alone and never persisted as a generation.

    The record it goes down against carries no publication group, and that is
    the honest answer rather than a gap: the entry is what would have said
    which pull request the reading was about, and it is the thing that just
    failed to prove itself. A refusal claiming a publication it could not
    describe is the record this domain refuses at its own boundary.
    """
    log.error(
        "issue=#%d cannot be entered into the size gate for the pull request "
        "it already has (%s); refusing to push a candidate nobody measured",
        gate.issue.number, entry.refusal,
    )
    return _late_park_notices._parked(
        gate, _records._reportable(gate, recorded), entry.refusal,
        _ENTRY_PARK.format(
            mentions=config.HITL_MENTIONS,
            threshold=config.MAX_ADDED_LINES,
            refusal=entry.refusal,
        ),
    )


def _moved_publication(
    gate: _late_gate_models._Gate,
    recorded: LateGeneration,
    entry: _late_gate_models._PublicationEntry,
) -> bool:
    """Refuse a live record whose publication is not the one it was frozen on.

    Pull request, stage and head are all compared because the head alone is not
    an identity: a branch reused across two pull requests can put the same
    commit at the tip of both, and a count taken against one would be settled
    against the other under the same generation.

    A record that carries the MARKER and cannot show all three is refused
    rather than skipped. That is the case a comparison has nothing to compare
    -- a hand edit, an older write, a field that would not type, a stage no
    publication is entered from -- and skipping it is what lets the entry this
    tick read be stamped over the evidence the reading was actually taken on,
    so an old count is acted on under a publication nobody measured it
    against.

    Refused, the record is left exactly as it stands. Not re-entered:
    overwriting the group with what was read now would hide the very
    disagreement this exists to catch. A record with no marker at all is one
    nothing was frozen for, which is every pre-publication generation.
    """
    if not recorded.publication.post_publication:
        return False
    disagreement = _publication_disagreement(recorded, entry)
    if not disagreement:
        return False
    log.error(
        "issue=#%d was frozen on a publication this tick cannot confirm "
        "(%s); refusing to measure or push against it",
        gate.issue.number, disagreement,
    )
    return _late_park_notices._parked(
        gate, _records._reportable(gate, recorded), _MOVED_HEAD,
        _MOVED_PUBLICATION_PARK.format(
            mentions=config.HITL_MENTIONS, disagreement=disagreement,
        ),
    )


def _publication_disagreement(
    recorded: LateGeneration, entry: _late_gate_models._PublicationEntry,
) -> str:
    """How the frozen publication differs from the one read now, or "".

    Named rather than counted, because the park has to tell a human which one
    moved -- a pull request somebody pushed to, a number the issue was
    repointed at, and a stage a relabel moved are three different things to
    reconcile.
    """
    if not recorded.publication.is_complete:
        return _DAMAGED_PUBLICATION
    if recorded.publication.published_pr_number != entry.pr_number:
        return _PR_CHANGED.format(
            frozen=recorded.publication.published_pr_number, read=entry.pr_number,
        )
    if recorded.publication.source_stage != entry.stage:
        return _STAGE_CHANGED.format(
            frozen=recorded.publication.source_stage, read=entry.stage,
        )
    if recorded.publication.published_sha != entry.published_sha:
        return _HEAD_CHANGED.format(
            number=entry.pr_number,
            frozen=recorded.publication.published_sha,
            read=entry.published_sha,
        )
    return ""
