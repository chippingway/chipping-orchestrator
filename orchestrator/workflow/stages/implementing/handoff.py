# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Handing a published implementation on: one write, then the label.

Reached only where the push landed, the pull request carries it, and the
checkout was proved twice over to still be the thing that was measured -- so
nothing here parks. What is left is a record to spend and a claim to give up,
in that order, with one question between them: the record's write is a
request, so the checkout is proven the issue's own once more before the label
moves, and a tree switched onto the flat branch while it ran keeps the issue
here with the record down and the handoff owed.

The record names `pr_number` AND `branch` together, because a state that
arrived without a branch (an awaiting-human resume that opened the pull request
without passing the fresh-spawn persist site) would leave the next tick's
branch resolution refusing a record that names a pull request and no branch,
while the live pull request sits on the branch this push just published.

Resetting the counters belongs to that same write rather than sitting beside
it: the issue moved forward, so the review round, the retry budget, the
silent-park streak, and the timeout watermark are all spent, and any of them
left behind would mis-fire a later hop back into implementing.

WHEN this is reached is the publication owner's, which is once both proofs
taken around the push have passed. This owner decides only what the last write
says and what goes out after it.
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import paths as _worktree_paths
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    report_binding as _report_binding,
    report_delivery as _report_delivery,
    retry_values as _retry_values,
)
from orchestrator.workflow.stages.discussion.state import (
    _PLAN_SHA as _DISCUSSION_PLAN_SHA,
)
from orchestrator.workflow.stages.implementing import (
    checkout_guards as _checkout,
    late_approval_state as _late_approval_state,
    late_park_state as _late_park_state,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel

# The park reasons this write spends, because what each of them was waiting for
# is what reaching this line means happened.
_SPENT_PARK_REASONS = frozenset((
    _state._AGENT_TIMEOUT,
    _state._AGENT_SILENT,
    _state._PARK_EXECUTION_FAILED,
    _report_delivery.UNDELIVERABLE_REPORT,
))


def _advance_to_validating(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    reached: _report_binding.ReportPublication,
    spec: _config_models.RepoSpec,
) -> bool:
    """Record the published PR/branch, reset the per-PR budgets, and hand off
    to `validating`; whether the label moved.

    The docs pass runs only as the final-docs handoff after the reviewer agent
    approves, so a fresh commit goes straight to validating.

    What this staged goes out DURABLY before the label does, and that ordering
    is the whole of why the write is here rather than left to the caller. The
    label is the last thing on this road that another stage reads, and past it
    the issue is no longer implementing's: nothing here runs on it again. So
    every record this line spends -- the plan SHA, the certified baseline, the
    handoff anchor, the three an authorization handoff carries while it is
    still in flight, and above all the commit an approval said was still owed
    a push -- has to be spent before the label, or a tick that died in between
    strands it on an issue that has moved on. A stranded approval is the
    sharpest: nothing under `validating` spends it, implementing never sees
    the issue again, and the record goes on freezing the branch out of the
    ordinary base refresh for the rest of the issue's life.

    The cost is one pinned write per publication, and the window it leaves is
    the one the commit this line records exists for. A relabel that failed --
    or a process that died between the two -- leaves an implementing issue
    whose branch is pushed and whose pull request is open, and whose every
    gate record is already spent. Read as work nobody has ruled on, that
    branch is measured again on the next tick, against a base that has moved
    or a ceiling that was retuned since, and an oversized answer would route
    it to adjudication with the push and the pull request already made. So the
    pushed commit goes down in this same write: the next tick recognizes it,
    publishes it without a reading, reuses the pull request that already
    carries it, and finishes the relabel this one could not.

    Between the write and the label the checkout is proven the issue's own
    again (`checkout_guards._still_its_own`), because the write is a request
    and a tree switched onto the flat branch while it ran would be handed to
    review. Refused, the label stays and False tells the caller to record the
    handoff as owed, which that same next tick finishes over the restored
    checkout.
    """
    state.set(_pinned_keys.PR_NUMBER, reached.pull_request.number)
    # Whatever this issue's recorded PR was before, it is an implementation's
    # now. The `discussion` stage records the commit its plan PR carried so
    # implementing's merged-PR terminal does not read a design being agreed to
    # as work having landed; that record is spent here. It is hygiene rather
    # than the guard itself -- the guard asks the PR's head, so it answers
    # right even for the tick that pushed and died before reaching this line.
    state.set(_DISCUSSION_PLAN_SHA, None)
    _spend_records_the_label_ends(state)
    # Persist the pushed branch alongside `pr_number` so the next tick's
    # `_resolve_branch_name` reads it directly. Without this, a state that
    # lacked `branch` going in (e.g. an awaiting-human resume that opened the
    # PR here without first passing through the fresh-spawn branch-persist
    # site) would leave `pr_number` set with `branch` unset, a record the
    # resolver refuses -- holding every downstream tick while the live PR is
    # on the branch this push just published.
    state.set(_pinned_keys.BRANCH, reached.branch)
    _reset_implementing_counters(state)
    gh.write_pinned_state(issue, state)
    if not _checkout._still_its_own(spec, issue.number, _worktree_paths._worktree_path(spec, issue.number)):
        return False
    gh.set_workflow_label(issue, WorkflowLabel.VALIDATING)
    return True


def _spend_records_the_label_ends(state: _pinned_state.PinnedState) -> None:
    """Drop every record that stops being true the moment the label moves.

    The certified baseline and the anchor beside it say the relabel INTO this
    stage was accepted and nothing has published since, which stops being true
    on the line that calls this: the baseline is what freezes base sync for
    the branch, the anchor is what has the reconcile keep re-anchoring the
    checkout onto the plan pull request, and an issue leaving for `validating`
    still carrying them would take both with it.

    The other two are what an authorization handoff carries while it is in
    FLIGHT. They say a call into the publication seam has not come back yet,
    so the poll that finds them puts the park, its reason and its watermark
    back the way that call found them. Reaching here is that call having come
    back the one way it never has to: the branch is published and the label is
    about to move. Left set, an issue bounced into implementing again later
    would have a spent authorization park restored over it -- waiting on a
    command whose watermark was consumed before the push this write records,
    and holding a published implementation behind a decision nobody can make
    twice.

    The reading that handoff staged beside them is SPENT here rather than
    dropped, and that is the difference between the four and the fifth. Two of
    the seam's roads publish without ever reading the thread, so the reply
    that ended the park is still above the watermark on this line -- and past
    it the stage this issue moves to reads that reply as somebody's fresh
    feedback and pays for a developer to answer a command nothing there can
    act on.

    All five for the same reason, which is the reason they are settled HERE:
    nothing under `validating` drops any of them and implementing never sees
    the issue again on this road, so a record left standing is one nothing
    will ever come back for -- and a boundary applied after this write is one
    a crash in the window it opens loses for good.
    """
    state.set(_state._READ_ONLY_BASELINE_SHA, None)
    state.set(_state._HANDOFF_ANCHOR_SHA, None)
    state.set(_state._HELD_PUBLICATION, None)
    state.set(_state._HELD_PARK, None)
    _late_park_state._spends_a_held_reading(state)


def _reset_implementing_counters(state: _pinned_state.PinnedState) -> None:
    # Reset the review counter every time we (re-)open a PR so the validating
    # handler starts fresh on the new branch state.
    state.set(_pinned_keys.REVIEW_ROUND, 0)
    # Issue moved forward; reset the implementing retry budget so any future
    # bounce back into implementing (e.g. validating -> implementing in a
    # later stage) starts with a fresh window.
    state.set(_pinned_keys.RETRY_COUNT, 0)
    state.set(_pinned_keys.RETRY_WINDOW_START, None)
    # The attempts a continuation left go with the accounting they replaced:
    # they are what a human bought this issue under the budget just reset, and
    # kept past that they would hold a shipped issue to the grant rather than
    # to the budget it now has again.
    state.set(_retry_values.RETRY_CAP_CONTINUED, None)
    # The session just produced commits, so it isn't poisoned -- reset the
    # silent-park streak so a future blip doesn't tip an otherwise-healthy
    # session past the fresh-session threshold. A conversation retired as
    # failed stays retired, a quota stop that committed first included: its
    # record (`session_retirement`) is none of these counters.
    state.set(_state._SILENT_PARK_COUNT, 0)
    # The commit shipped, so any agent-timeout, silent or quota, or retryable
    # execution-failure park watermark is spent -- clear it (and the stale reason)
    # so it cannot linger into `validating` or mis-fire the next-tick timeout
    # recovery or a failed run's commit attribution on a later implementing hop.
    # The report this publication could not deliver is spent the same way and for
    # the same reason: it named a report that has since reached the pull request,
    # so carried into another stage it is a park nothing is waiting on, and
    # carried back here it would silence the notice a NEW undeliverable report
    # owes the thread.
    if state.get(_pinned_keys.PARK_REASON) in _SPENT_PARK_REASONS:
        state.set(_pinned_keys.PARK_REASON, None)
    state.set(_state._PRE_IMPLEMENT_SHA, None)
    # The commit an approval said was still owed a push: this IS that push,
    # so the debt is paid -- and the head it was pinned against with it, since
    # a lease outliving the publication it was frozen for would pin the next
    # one to a head this push has already moved. Spent here rather than after
    # the relabel because past the relabel the issue belongs to another stage,
    # and a record left behind would freeze this branch out of the base
    # refresh with nothing in implementing ever coming back to drop it.
    _late_approval_state._forget_approval(state)
