# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one finished dev fix leaves behind, whichever route started it.

The reviewer feedback route, the awaiting-human resume, and the drift resume
all end here, because the questions after a dev run are the same three
regardless of what prompted it: did the run produce something publishable, is
the tree clean enough to push, and does the reviewer owe the branch another
look. Only the disposition order differs, and `_dispose_dev_fix_result` fixes
it -- an interrupted run first, so a shutdown-killed agent parks nothing and
the next tick simply retries it, then the timeout park, then the question.

`stranded.py` beside this owns the proof of where the branch stands against
its remote, which every reading here takes: it is what lets a no-commit run
publish work an earlier tick left, and it is the head the push replaces
whichever run made the commit. The fixing handler's no-feedback bounce and its
ACK fast path ask the same question off no dev run at all. What it refuses is
what the reading here inherits: an unreadable status, a tree holding loose
work, a failed fetch, a divergence git would not count, a remote that moved,
and a checkout something moved between the count and the read of its own HEAD
each prove nothing, because pushing over a head nobody reconciled is worse
than one more park.

`rounds.py` beside this owns the counter every landed fix pays into. It sits there
rather than beside any one caller because all three routes owe it for the
same reason -- the head the reviewer approved or rejected no longer exists,
so the round it spent does not count against the cap.
"""
from __future__ import annotations

from dataclasses import replace as _replace

from github.Issue import Issue

from orchestrator import config
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import naming as _naming
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import guards as _guards, report_delivery as _report_delivery, report_outcomes
from orchestrator.workflow.stages.implementing import (
    checkout_parks as _checkout_parks,
    late_gate_models as _late_gate_models,
    late_push as _late_push,
    late_records as _late_records,
    parks as _dev_parks,
    session_read as _session_read,
)
from orchestrator.workflow.stages.validating import (
    fix_timeout,
    models as _models,
    state as _state,
    stranded as _stranded,
)
from orchestrator.workflow.state import WorkflowLabel


def _park_dev_fix_timeout(
    gh: GitHubClient, spec: config.RepoSpec, issue: Issue, state: PinnedState, run: _models._DevFixRun,
) -> None:
    """Park a fix round whose agent the timeout killed, bounded by our ledger.

    Bounded for the reason implementing's counterpart is: the notice lands
    above anything a human wrote during the run, and the transient recovery
    that retries this park fires only on a thread with nothing new on it.
    """
    timeout = f"{config.HITL_MENTIONS} agent timed out after {config.AGENT_TIMEOUT}s"
    notice = f"{timeout}, manual intervention needed."
    state.set(_state._PRE_DEV_FIX_SHA, run.before_sha or "")
    if fix_timeout.is_requested_fix(state, run.stage or gh.workflow_label(issue)):
        candidate = fix_timeout.candidate_after_run(spec, issue, state, run)
        fix_timeout.mark_work(state, run.before_sha, candidate)
        if state.get(_report_delivery.UNREPORTED_WORK):
            notice = f"{timeout}. {_report_delivery.HELD_FIX_NOTICE}"
        elif candidate is None:
            notice = (
                f"{timeout}. If recovery finds an unpublished fix, it will stay in the worktree until it has "
                "a developer report. Reply to resume the developer."
            )
    if _session_read._is_session_limit(run.agent_result):
        _dev_parks._on_question(gh, issue, state, _guards._ParkedRun(
            run.agent_result, _guards._ROUTE_DEV_FIX, before_sha=run.before_sha,
        ))
        return
    _guards._park_awaiting_human(
        gh, issue, state, notice,
        reason=_state._REASON_AGENT_TIMEOUT,
        bounded=True,
    )
    state.set(_state._PARK_REASON, _state._REASON_AGENT_TIMEOUT)


def _publishable_dev_fix(
    spec: config.RepoSpec, issue: Issue, state: PinnedState, run: _models._DevFixRun,
) -> _models._DevFixRun | None:
    """The run a fix publishes, carrying the head it was decided on, or None.

    The head is read ONCE and travels on the answer, because the decision and
    the push have to be about the same commit. Between this reading and the
    proof the size gate takes for itself the worktree is writable -- another
    tick, an operator, a stray descendant -- and a commit landing there is a
    different candidate: measured, pushed, and receipted while the route that
    reached this answer goes on as if the head it read had gone out. Handed on
    instead of dropped, the two are one decision and a checkout standing
    anywhere else refuses.

    The remote tip is proved for EVERY candidate rather than only for the one
    a run committed nothing towards, because it is the head the push replaces
    in both shapes and a run that committed is no evidence about where the
    pull request stands. A tick that commits over work an earlier one
    stranded begins at that stranded commit, which the pull request has never
    carried: pinned to it, the gate reads a publication it cannot name and
    parks unmeasured, so the accumulated code and the report describing it
    stay in the checkout however many times the resume is retried.

    What the proof refuses leaves a run that committed pinned to the head it
    began at, which is the ordinary in-sync reading and the one the gate then
    refuses on if the pull request has moved at all. A fetch that failed, a
    divergence git would not count, a remote that moved, and a checkout that
    moved under the count itself are all answered that way: none of them is
    evidence against the commit in hand, and the push they produce is leased to
    a head a remote that really moved rejects rather than being overwritten.
    The TREE is the refusal that is not about the remote at all, and
    `_publish_dev_fix` behind this one is where it stops the publication:
    nothing may be pushed out of a checkout nobody could read, whatever the
    size gate is set to.

    None is every no-publish reading: a checkout that could not name its head
    at all, and one whose head is exactly what the run started on with nothing
    of that run's stranded on the branch unpushed.

    A head the CALLER names is the head the push replaces, and this proof is
    not asked at all (`_replaced_head`); a candidate standing on that head
    publishes nothing over it.
    """
    if run.agent_result.unfinished_steps:
        return None
    after_sha = run.after_sha
    if after_sha is None:
        after_sha = _verification_probes._head_sha(run.worktree)
    if not after_sha:
        return None
    published = _replaced_head(spec, issue, state, run, after_sha)
    if not published and (after_sha == run.before_sha or run.published_head):
        return None
    return _replace(run, after_sha=after_sha, published_head=published)


def _replaced_head(
    spec: config.RepoSpec,
    issue: Issue,
    state: PinnedState,
    run: _models._DevFixRun,
    after_sha: str,
) -> str:
    """The head the candidate's push replaces, or "" where nothing names one.

    A head the CALLER names is that head, and nothing read afterwards replaces
    it. It is one that caller read before the run and proved a force-push may
    replace -- the head the conflict stage's body-edit resume began at, in
    sync with its remote, or the pull request's head ahead of a reply over a
    branch its divergence guard admitted. Proved again here, a remote somebody
    moved while the agent was out reads as the tip the candidate is stranded
    on wherever the candidate still descends from it, and the push would be
    leased to the newer head and overwrite it; named, the gate compares the
    caller's head with the one the pull request stands on and refuses. It is
    also the one shape this proof cannot read: a rebase leaves the branch ahead
    of the head it replaced and behind it, which reads here as a remote that
    moved. A candidate standing ON the named head has nothing to publish over
    it, and answers "".

    Otherwise the remote tip is proved, as the publishable fix above says --
    or answered on the proof the caller already took (`_DevFixRun.evidence`).
    """
    if run.published_head:
        return "" if run.published_head == after_sha else run.published_head
    evidence = run.evidence or _stranded._stranded_evidence(spec, run.worktree, state, issue)
    return evidence.stranded


def _publish_dev_fix(
    gh: GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    state: PinnedState,
    run: _models._DevFixRun,
) -> bool:
    """Push what a finished dev fix left, once it is small enough to push.

    The one seam every fix route publishes through, which is what makes the
    size gate between the tree read and the push a contract rather than a
    check: a candidate that would take the pull request past `MAX_ADDED_LINES`
    is held here whether the run came from reviewer feedback, a human's reply,
    or an edited issue body. Held means the gate has already done everything
    this tick does with the candidate -- parked it, or handed the issue to the
    adjudication under `workflow:decomposing` -- so the caller reads it as
    every other no-publish exit: nothing is pushed and no label is advanced.

    The push is named and pinned by what the gate handed back rather than by
    the checkout it is run in: the measured commit goes out even if `HEAD`
    moved since, and the head the entry froze is the lease, so a pull request
    somebody pushed to in that same window rejects this push instead of being
    overwritten by work measured against the head it used to be on.

    The state the gate freezes is the run's own where it carries one. A route
    that relabels remotely and then publishes in the same tick names the state
    it moved to, because an issue object that relabel did not go through
    still carries the state the issue has left -- and a settled adjudication
    continues at whatever the record names.

    The approval the gate leaves behind is spent HERE, on the push that pays
    it. It says one commit is still owed a publication, and a record left
    standing past the push that made it would freeze this branch out of the
    pre-tick base refresh with nothing coming back to drop it.

    The tree is proved BEFORE the push and by this owner, in both halves. A
    status that named paths is the plain refusal -- pushing would publish a
    branch that omits them -- and a status nobody could take is the same
    refusal rather than a clean tree: it establishes nothing about what the
    checkout carries. Left to the gate, only the first is covered on every
    install: the size gate freezes its entry on the tree, and `DECOMPOSE=off`
    keeps candidates out of that reading entirely -- so the unreadable half
    would reach the remote and be answered by the proof taken AFTER the push,
    which holds the handoff over a commit the pull request already has. A
    status the caller already read ahead of the report's handoff
    (`_DevFixRun.tree`) is the one proved here. A
    run an account quota stopped parks over such a tree as that session limit
    instead, whose bare continue the tree park would refuse.
    """
    tree = run.tree or _worktree_status._worktree_status(run.worktree)
    if not tree.is_clean:
        parked = _guards._ParkedRun(run.agent_result, _guards._ROUTE_DEV_FIX)
        if _session_read._is_session_limit(run.agent_result):
            _dev_parks._on_question(gh, issue, state, parked)
        else:
            _checkout_parks._on_unpublishable_tree(gh, issue, state, parked, tree)
        return False
    # A tree proved clean is a session that produced publishable work, so
    # its silent-park streak comes down -- after the refusals, which reset it
    # themselves or, for a quota stop, advance it from where it stood.
    state.set("silent_park_count", 0)
    branch = _naming._resolve_branch_name(state, spec, issue.number)
    published = _late_push._publishes(
        _late_records._gate(gh, spec, issue, state, run.worktree), branch,
        _late_gate_models._Entered(
            stage=run.stage,
            # The head the pull request is standing on under this candidate.
            # Left for the gate to read afterwards, a pull request somebody
            # pushed to while the agent was out becomes the lease and the
            # force-push overwrites them with work measured against the head
            # it used to be on.
            head=run.entered_head,
            spends=run.spends or _late_gate_models._SPENDS_NOTHING,
            # The head this route read and decided to publish on. The gate
            # proves the checkout again, and a commit landing between the two
            # reads would otherwise be measured, pushed, and receipted here
            # while the route behind this call reports the fix it read as
            # published.
            candidate=run.after_sha or "",
        ),
        check_fix_report=(run.stage or gh.workflow_label(issue)) == WorkflowLabel.FIXING,
    )
    if published.needs_report:
        if report_outcomes._reached_for_a_report(run.agent_result):
            _report_delivery.parks_an_undeliverable_report(
                gh, issue, state,
                f"{config.HITL_MENTIONS} commit `{run.after_sha}` is still in the worktree. "
                f"The developer report could not be used for this commit on PR #{state.get('pr_number')}. "
                "Reply to have the developer write a fresh report or verify the correct report on that PR.",
            )
        else:
            _dev_parks._on_question(gh, issue, state, _guards._ParkedRun(
                run.agent_result, _guards._ROUTE_DEV_FIX, before_sha=run.before_sha,
            ))
        return False
    if published.held:
        return False
    if published.landed:
        state.set("pre_implement_sha", None)
        return True
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} git push failed; see orchestrator logs.",
        reason=_state._REASON_PUSH_FAILED,
        bounded=True,
    )
    state.set(_state._PARK_REASON, _state._REASON_PUSH_FAILED)
    return False


def _dispose_dev_fix_result(
    gh: GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    state: PinnedState,
    run: _models._DevFixRun,
) -> bool:
    if _guards._ignore_if_interrupted(issue, run.agent_result):
        return False
    if run.agent_result.timed_out:
        _park_dev_fix_timeout(gh, spec, issue, state, run)
        return False
    publishable = _publishable_dev_fix(spec, issue, state, run)
    if publishable is None:
        _dev_parks._on_question(gh, issue, state, _guards._ParkedRun(
            run.agent_result, _guards._ROUTE_DEV_FIX, before_sha=run.before_sha,
        ))
        return False
    return _publish_dev_fix(gh, spec, issue, state, publishable)


def _handle_dev_fix_result(
    gh: GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    *context_args,
    **fields,
) -> bool:
    """Post-agent handling for a dev fix during validating.

    Returns True if a fix was committed, pushed, and the caller should
    advance the label (validating routes the issue back to `validating`
    on True so the reviewer re-runs against the new head; any stale
    approval state must be reset by the caller before relabeling). A
    no-new-commit run also returns True when it published a stranded fix
    a prior parked run had committed (see `stranded._stranded_evidence`).
    Returns False if the run produced no fix (timeout, no-new-commit, dirty
    tree, or push failure); caller should write state and return.
    A shutdown-killed (interrupted) run also returns False WITHOUT parking,
    posting, or publishing, so the next tick re-runs the dev cleanly.

    `after_sha`, when provided, is the post-agent HEAD the caller already
    read (e.g. the fixing handler's ACK fast path); passing it avoids a
    redundant `_head_sha` call. When None it is read here.
    """
    state, run = _models._dev_fix_run(context_args, fields)
    return _dispose_dev_fix_result(gh, spec, issue, state, run)
