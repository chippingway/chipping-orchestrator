# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One fixing tick, in the order its questions have to be asked.

The order, what each question answers, and what the no-feedback bounce does with
a branch it cannot place are in
`docs/state-machine.md#_handle_fixing-label-workflowfixing`.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming
from orchestrator.github.client import GitHubClient
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    guards as _guards,
    record_admission as _record_admission,
    report_delivery as _report_delivery,
    terminals as _terminals,
)
from orchestrator.workflow.stages.fixing import (
    bookmarks as _bookmarks,
    feedback as _feedback,
    models as _models,
    parked as _parked,
    report_recovery as _report_recovery,
    reporting as _reporting,
    resume as _resume,
    state as _state,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_publication_state as _late_publication_state,
    late_push as _late_push,
    late_reconcile as _late_reconcile,
    late_records as _late_records,
)
from orchestrator.workflow.stages.validating import review_resume as _review_resume, stranded as _stranded
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

_UNPROVED_BRANCH_PARK = (
    "{mentions} this issue has nothing left to act on and cannot be handed "
    "back for review, because {detail}. A commit this checkout is carrying "
    "and the pull request is not would be published on this step, and that "
    "cannot be established as things stand -- so nothing was pushed, nothing "
    "was consumed, and the branch and the pull request are exactly as they "
    "were. Clear the checkout, or reconcile it with the pull request's "
    "branch, and the next tick publishes whatever is outstanding and returns "
    "the issue to review; reply and the orchestrator resumes the session on "
    "your words instead."
)


def _park_fixing_without_pr(gh: GitHubClient, issue: Issue, state) -> None:
    """Park a `fixing` issue that carries no pinned `pr_number`.

    Both routes hold the PR before they relabel here, so the notice suspects a
    manual relabel. A no-op when the issue is already awaiting human input.
    """
    if state.get(_pinned_keys.AWAITING_HUMAN):
        return
    _guards._park_awaiting_human(
        gh, issue, state,
        # The two names the human has to type into GitHub are the labels
        # verbatim; the prose before them names the stage.
        f"{config.HITL_MENTIONS} `{WorkflowLabel.FIXING}` without a pinned "
        "`pr_number`; manual relabeling suspected. Set the workflow "
        f"label back to `{WorkflowLabel.IN_REVIEW}` (or "
        f"`{WorkflowLabel.VALIDATING}`) after attaching a PR.",
        reason="missing_pr_number",
    )
    gh.write_pinned_state(issue, state)


def _fixing_preflight(gh: GitHubClient, spec: config.RepoSpec, issue: Issue, state):
    """Fetch the PR and run the pre-rescan guards: the PR-state terminals, a
    closed issue with no resolvable PR, and a `fixing` label with no pinned
    `pr_number`.

    Returns the fetched PR to continue the fix loop on, or ``None`` when
    the tick is fully handled -- a terminal finalized, a closed issue was
    left alone, an issue with no PR was parked or already awaits a human, or
    the PR fetch failed.
    """
    pr_number = state.get(_pinned_keys.PR_NUMBER)
    pr = None

    # Ahead of any rescan, so a closed issue whose PR merged finalizes on this
    # tick instead of sitting closed + `fixing` forever. A failed fetch ends the
    # tick with nothing written: no watermark moved, so the next one starts over.
    if pr_number is not None:
        try:
            pr = gh.get_pr(int(pr_number))
        except Exception:
            log.exception(
                "issue=#%s could not fetch PR #%s in fixing terminal "
                "branch; falling through", issue.number, pr_number,
            )
            pr = None
        if _terminals._drain_review_pr_terminals(
            gh, spec, issue, state, pr, stage="fixing",
        ):
            return None

    if getattr(issue, "state", "open") == "closed":
        log.info(
            "repo=%s issue=#%s closed fixing issue with no resolvable PR; "
            "leaving alone (relabel manually to finalize)",
            spec.slug, issue.number,
        )
        return None

    if pr_number is None:
        _park_fixing_without_pr(gh, issue, state)
        return None

    if pr is None:
        return None

    return pr


def _publish_stranded_fix(
    gh: GitHubClient, spec: config.RepoSpec, issue: Issue, state, spends,
) -> _models._StrandedPublication:
    """Push a commit the worktree carries and the pull request's branch does not.

    `spends` is what the gate closes for a candidate it routes or lands. A
    failed push leaves the commit on disk and claims nothing.

    The branch is resolved before any of it, the absent checkout's answer
    included: a record naming no branch live work may use raises
    `naming.BranchRefused`, so a pull request recorded with no branch beside
    it is never handed back to review with its round's bookkeeping cleared.
    A checkout standing at the issue's path is held to that branch next,
    reading only (`creation._retained_checkout`, as the seam behind this
    proves it): a tree on any other branch refuses before it is fetched for,
    and before an in-sync reading of it could hand the pull request back.
    """
    branch = _naming._resolve_branch_name(state, spec, issue.number)
    wt = _worktree_creation._retained_checkout(spec, issue.number, rebasing=True)
    if wt is None:
        # Pushing nothing is the ordinary answer, whatever the branch still
        # carries, and it is not the whole one: a pair this issue froze and
        # never counted has no checkout to be measured in either, and bouncing
        # on it would hand the reviewer a head the pull request never received.
        return _models._StrandedPublication(
            held=_late_reconcile._holds_absent_checkout(gh, spec, issue, state),
        )
    evidence = _stranded._stranded_evidence(spec, wt, state, issue)
    stranded = evidence.stranded
    if not stranded:
        return _models._StrandedPublication(
            unproved=not evidence.settled, refusal=evidence.refusal,
        )
    published = _late_push._publishes(
        _late_records._gate(gh, spec, issue, state, wt), branch,
        _late_gate_models._Entered(
            spends=spends,
            # Both ends the reading placed the branch between, so the gate is
            # handed what it proved, not a head that moved since on either side.
            head=stranded,
            candidate=evidence.candidate,
        ),
    )
    if published.held:
        return _models._StrandedPublication(held=True)
    if published.landed:
        return _models._StrandedPublication(pushed=True)
    log.warning(
        "repo=%s issue=#%s could not push the stranded fix on the "
        "no-feedback bounce; leaving it on the branch",
        spec.slug, issue.number,
    )
    return _models._StrandedPublication()


def _binds_the_stranded_report(ctx: _models._FixingContext) -> bool:
    """Publish the report the push this bounce made is for; say if this ends.

    True is a road that is over: a report still OWED, whose label and bookmarks
    stay for the settlement to come, or a settlement that raised this route's
    mark, handed back or retired by the correlation (`round_marks`). False is a
    settlement that closed NOTHING of this route's -- its record was another
    route's -- so the round this push earned is still the caller's to spend.
    """
    if _reporting._holds_an_unpublished_report(
        ctx, _late_publication_state._published_commit(ctx.state),
    ).owed:
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return True
    if not ctx.state.get(_state._SETTLED_ROUND):
        return False
    _report_recovery._finishes_a_settled_round(ctx)
    return True


def _holds_an_unproved_branch(
    ctx: _models._FixingContext, refusal: str,
) -> None:
    """Hold the bounce over a branch nothing could prove, and say so once.

    A park already standing is left as it is, for the reason
    `reporting._holds_a_stalled_report` leaves one. BOUNDED, since the rescan
    was taken before the branch reading and a human may have written between.
    """
    if ctx.state.get(_pinned_keys.AWAITING_HUMAN):
        return
    _guards._park_awaiting_human(
        ctx.gh, ctx.issue, ctx.state,
        _UNPROVED_BRANCH_PARK.format(
            mentions=config.HITL_MENTIONS, detail=refusal,
        ),
        reason=_state._REASON_UNPROVED_BRANCH,
        keep_reason=True,
        bounded=True,
    )
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)


def _bounce_without_feedback(
    gh: GitHubClient, spec: config.RepoSpec, issue: Issue, state, pr,
) -> None:
    """Drop the route bookkeeping and hand the issue back to `validating`.

    A stranded commit's push is attempted first, and a report still owed is
    bound only behind one that landed. This exit relabels nothing over a
    candidate held, a branch nothing could place, or a report still owed; what
    each outcome of that push leaves is in the docs section the module links.
    """
    ctx = _models._FixingContext(gh, spec, issue, state, pr)
    pending_fix_at_was_set = state.get(_pinned_keys.PENDING_FIX_AT) is not None
    owed = _resume._spends_fix_round(state, pending_fix_at_was_set)
    # The record of a report this route owes carries the same bookkeeping, so the
    # gate is handed NOTHING to close while any is owed: a receipt write that
    # cleared the bookmarks would leave a report that did not go out with no
    # batch for a continue to replay.
    reporting = _report_delivery.owes_a_report(state)
    stranded = _publish_stranded_fix(
        gh, spec, issue, state,
        _late_gate_models._SPENDS_NOTHING if reporting else owed,
    )
    if stranded.held:
        # A park posts its notice and leaves the flags in memory for its caller
        # to persist.
        gh.write_pinned_state(issue, state)
        return
    if stranded.pushed:
        if reporting and _binds_the_stranded_report(ctx):
            return
        _late_gate_models._spend(state, owed)
    elif stranded.unproved:
        # Ahead of the owed report below, whose park asks a human for a reply
        # where a later poll can answer this one.
        log.warning(
            "repo=%s issue=#%s could not prove where the branch stands "
            "against PR #%s on the no-feedback bounce; holding the relabel",
            spec.slug, issue.number, state.get(_pinned_keys.PR_NUMBER),
        )
        _holds_an_unproved_branch(ctx, stranded.refusal)
        return
    elif reporting:
        _reporting._holds_a_stalled_report(ctx)
        gh.write_pinned_state(issue, state)
        return
    else:
        # Cleared though nothing went out: a later in_review route must not mix
        # its own batch with these.
        _bookmarks._clear_pending_fix_bookmarks(state)
    _reporting._hands_the_round_back(ctx)


def _handle_fixing(gh: GitHubClient, spec: config.RepoSpec, issue: Issue) -> None:
    state = _record_admission.admitted_state(gh, issue)

    pr = _fixing_preflight(gh, spec, issue, state)
    if pr is None:
        return

    # Ahead of the scan, which filters out the reviewer's feedback a handed request is answered on.
    if _report_recovery._answers_a_report_first(
        _models._FixingContext(gh, spec, issue, state, pr),
    ) or _review_resume.finishes_a_handed_request(gh, spec, issue, state):
        return

    feedback = _feedback._rescan_fixing_feedback(gh, issue, pr, state)

    replay_batch: _models._FixingFeedback | None = None
    if state.get(_pinned_keys.AWAITING_HUMAN):
        parked = _parked._dispatch_parked_fixing(
            _models._FixingContext(gh, spec, issue, state, pr), feedback,
        )
        if parked.stop:
            return
        replay_batch = parked.replay_batch

    # Nothing unread, or nothing an owed report has not already answered.
    if not feedback.all_items or (
        replay_batch is None
        and _feedback._read_by_an_owed_report(state, feedback)
    ):
        _bounce_without_feedback(gh, spec, issue, state, pr)
        return

    if _feedback._fixing_debounce_open(feedback, replay_batch):
        return

    _resume._resume_fixing_and_dispatch_result(
        _models._FixingContext(gh, spec, issue, state, pr), feedback, replay_batch,
    )
