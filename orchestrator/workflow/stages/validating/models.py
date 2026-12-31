# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The records one validating tick hands between its owners.

Each carries something the owner downstream cannot re-derive. `_ReviewerRun`
holds the round the reviewer ran as and the worktree it ran in, or the one a
later tick restored for its verdict, so the approval gate verifies the checkout
that verdict is about. `_ReviewerDecision` folds the parsed verdict together
with the run, and its `feedback` falls back to the agent's whole last message
where nothing stands above the VERDICT line, so a reviewer that put its
reasoning below it still reaches the dev. `_DevFixRun` carries `before_sha`, the
pre-agent HEAD, for the reason `implementing/models` gives. What a returned
verdict and a parked reply lead to is in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.config import models as _config_models
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.workflow.engine import (
    comments as _comments,
    delivery_fields as _delivery_fields,
    delivery_records as _delivery_records,
    delivery_settlement as _delivery_settlement,
    review_evidence_prompts as _evidence_prompts,
    review_subjects as _review_subjects,
    review_verification_models as _verification_models,
)
from orchestrator.workflow.stages.implementing import resume_batch as _resume_batch
from orchestrator.workflow.stages.validating import state as _state
from orchestrator.workflow.state import WorkflowLabel


@dataclass(frozen=True)
class _ReviewerRun:
    wt: Path
    round_n: int
    pr_number: Any
    agent_result: AgentResult
    # The record of what this round's prompt quoted of the issue thread.
    delivery: _delivery_records.PromptDeliverySnapshot
    # The pull request, head, requirements, and report this round's prompt
    # handed the reviewer, which is what an approval of it covers.
    subject: _review_subjects.ReviewSubject
    # The pinned comment the round is measured against: as it was read once
    # that subject was resolved, with the round's own launch and its charge
    # written onto it, and from the return on as the tick last read or wrote
    # it (`review_comment`).
    resolved_over: dict
    # Whether a record the verdict stands on moved on the comment read again on
    # the reviewer's return (`review_comment._records_stand`).
    subject_moved: bool = False
    # The workflow verification evidence this round's prompt handed the
    # reviewer as current for its subject, which is the only evidence a
    # reuse may name.
    evidence: _evidence_prompts.HandedEvidence | None = None

    @property
    def verification_subject(self) -> _verification_models._VerificationSubject:
        """What a verification declaration of this run has to be about."""
        handed = self.evidence
        return _verification_models._VerificationSubject(
            commit=self.subject.commit,
            evidence_revision=None if handed is None else handed.revision,
        )

    def measured_over(self, comment: dict) -> _ReviewerRun:
        """This run, measured from here on against `comment` as the tick last read or wrote it."""
        return replace(self, resolved_over=dict(comment))

    def in_checkout(self, wt: Path) -> _ReviewerRun:
        """This run, finished in the checkout `wt` restored for it."""
        return replace(self, wt=wt)


@dataclass(frozen=True)
class _ReviewerDecision:
    run: _ReviewerRun
    verdict: str
    body: str
    # The one reading of the numbered findings of a live verdict's feedback (`findings.FindingsRead`), taken at its
    # first ask and shared by its review batch and its handoff's prompt; None where no live round took one.
    findings: Any = field(default=None, compare=False)

    @property
    def feedback(self) -> str:
        return (
            self.body.strip()
            or (self.run.agent_result.last_message or "").strip()
        )


@dataclass(frozen=True)
class _DevFixRun:
    worktree: Path
    agent_result: AgentResult
    before_sha: str
    after_sha: str | None = None
    # The state this run belongs to, for the size gate to record, where the issue in hand may still carry another
    # (`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`).
    stage: WorkflowLabel | None = None
    # The round bookkeeping this route owes, for the gate's own durable write (`rounds`).
    spends: Any = None
    # The remote head this publication was proved ahead of, where the route
    # could take that proof, or the one a caller names (`dev_fix._replaced_head`).
    published_head: str = ""
    # What the caller froze about the run, where its disposition holds the run
    # to the report contract. Unnamed, the run publishes code alone.
    handed: Any = None
    # The status of the checkout, where the caller read it ahead of the
    # report's handoff.
    tree: Any = None
    # The proof of where the branch stands against its publication, where the
    # caller took it ahead of the report's handoff with no head of its own to
    # name as the one the push replaces.
    evidence: Any = None

    @property
    def entered_head(self) -> str:
        """The publication head this run's candidate is being pushed over, as the size gate is named it.

        `published_head` wherever there is one. Without it, the head this run
        BEGAN at, where that read and the run's own head reads as another, and "" otherwise.
        Why the gate is named one, and what it does where the pull request
        stands on another, are in
        `docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
        """
        if not self.after_sha or self.after_sha == self.before_sha:
            return self.published_head
        return self.published_head or self.before_sha

    def entering(
        self, *, stage: WorkflowLabel | None = None, spends: Any = None, handed: Any = None,
    ) -> _DevFixRun:
        """This run, as a caller holding it enters a fix disposition: on its stage, round, and road."""
        return replace(self, stage=stage, spends=spends, handed=handed)


@dataclass(frozen=True)
class _RequestedChanges:
    """What a reviewer's change request hands the developer who answers it, beside the tick's own context.

    The checkout that developer resumes in, the round it answers, the pull
    request its feedback is posted on and its fix pushed to, and the feedback
    itself -- all a handoff needs, and nothing of the reviewer's run beyond
    them, so a later tick holding no decision builds one from the persisted
    verdict and the issue's checkout alone.
    """

    gh: _client.GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    state: _pinned_state.PinnedState
    wt: Path
    round_n: int
    pr_number: Any
    feedback: str
    # The live decision's reading of that feedback's findings; None where a later tick reads the record instead.
    findings: Any = None

    def in_checkout(self, wt: Path) -> _RequestedChanges:
        """This handoff, its developer resuming in the checkout `wt` restored for it."""
        return replace(self, wt=wt)


@dataclass(frozen=True)
class _AwaitingValidation:
    gh: _client.GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    state: _pinned_state.PinnedState
    park_reason: Any
    batch: _resume_batch._ReplyBatch

    @classmethod
    def build(
        cls, gh: _client.GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: _pinned_state.PinnedState,
    ) -> _AwaitingValidation:
        return cls(
            gh,
            spec,
            issue,
            state,
            _state._standing_park_reason(state),
            _resume_batch._freeze(gh, issue, state),
        )

    @property
    def comments(self) -> tuple:
        """The fresh trusted replies, which is what "a human replied" means."""
        return self.batch.comments

    def clear_park(self) -> None:
        """End the park this context was built on, and what it stood over.

        The drift claim goes with the park rather than outliving it: left
        standing past a recovery that published the commit itself, it would
        read the next unrelated park's reply as the edit's continuation.
        """
        self.state.clear_park()
        if self.state.get(_state._OPEN_DRIFT):
            self.state.set(_state._OPEN_DRIFT, None)

    def consume_comments(self) -> None:
        """Record the frozen batch as consumed, forward only, and no other surface's cursor."""
        self.batch.settle()

    def consume_command(self, command) -> None:
        """Record THIS command's words as read, and nothing else at all.

        Every other unfiltered comment goes in as an omission rather than being left out.
        Left out, a mark would cross them; held in, one written below the command stops
        the mark short of it and the words stay owed to a reader.

        What is marked delivered is the whole COMMENT, so a caller may only
        hand one whose whole body is the command
        (`awaiting._is_bare_command`).
        """
        answered = getattr(command, "id", None)
        _delivery_settlement.settle(
            replace(
                self.batch.delivery,
                requirements_revision=None,
                entries=tuple(
                    entry if entry.id == answered or entry.is_filtered
                    else entry.with_status(_delivery_fields.STATUS_OMITTED)
                    for entry in self.batch.delivery.entries
                ),
            ),
            self.state,
        )

    def already_answered(self, command) -> bool:
        """Whether a post of ours already stands above this control comment.

        What keeps an answered command from coming back forever is normally
        the mark that crossed it, but a command standing above guidance
        nobody delivered -- or written inside a comment of it -- is answered
        with the mark held below both. Our own posts are the other record
        that it WAS answered: the id ledger names them, and one written after
        the command is taken for this road's reply to it.

        By id rather than by the marker our posts carry, because the question
        is which comment a post of ours came after -- a marker says only that
        we posted something, and the park's own notice carries one from
        before the command was written.
        """
        spoken = getattr(command, "id", 0)
        ours = frozenset(_comments._orchestrator_ids(self.state))
        return any(
            seen.id in ours and seen.id > spoken for seen in self.batch.read
        )

    def bought_a_round(self, *, carries_requirements: bool) -> None:
        """Write down that this reply bought a reviewer round.

        The thread through it is what that round is due to hand its reviewer,
        and anything written after it is requirements the report it reviews
        never saw. A reply that `carries_requirements` is one of those itself:
        no reach is recorded, so the round is due the drift baseline alone and
        is held for the developer to answer the words first.
        """
        through = self.batch.delivery.requirements_revision
        _state._records_the_bought_round(self.state, None if carries_requirements else through)


@dataclass(frozen=True)
class _AwaitingDevAttempt:
    run: _DevFixRun
    paused: bool
