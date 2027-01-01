# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One agent round of a discussion, opening or resumed, and what it records.

The round's checkout is left standing behind it, since an operator reading a park
and the round their reply resumes look at the tree the discussion read. What is
written before the spawn, what is only staged behind it, and why, are in
`docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`").
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.git import branch_transport as _branch_transport
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.git.worktrees import (
    creation as _worktree_creation,
    naming as _naming,
)
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    run_charge_state as _run_charge_state,
    usage as _usage,
)
from orchestrator.workflow.stages.discussion import models as _models, session as _session, state as _state

log = logging.getLogger("orchestrator.workflow")


def _ensure_round_worktree(run: _models._DiscussionRun, branch: str) -> Path:
    """Prepare the checkout the round reads, restoring a pruned one in place."""
    if _publication_on_the_remote(run, branch):
        return _worktree_creation._ensure_pr_worktree(
            run.spec, run.issue.number, branch=branch,
        )
    return _worktree_creation._ensure_worktree(
        run.spec, run.issue.number, branch=branch,
    )


def _publication_on_the_remote(
    run: _models._DiscussionRun, branch: str,
) -> bool:
    """True when this issue's branch may carry commits only the remote has.

    A remote nobody could read answers True as well: that is not absence, and
    reading it as one would rebuild over a plan that may well be published.
    """
    if run.state.get(_pinned_keys.PR_NUMBER) is not None:
        return True
    if not run.state.get(_state._PUBLISHING_SHA):
        return False
    remote_tip = _branch_transport._remote_branch_tip(
        run.spec, run.spec.target_root, branch,
    )
    return remote_tip != ""


def _open_round_checkout(
    run: _models._DiscussionRun, *, resumed: bool,
) -> tuple[Path, str]:
    """Prepare the checkout the round reads, and stage what it opened on.

    A standing checkout not proven the issue's own raises `naming.BranchRefused`
    with nothing staged.
    """
    branch = _naming._resolve_branch_name(
        run.state, run.spec, run.issue.number,
    )
    retained = (
        _worktree_creation._retained_checkout(run.spec, run.issue.number)
        if resumed else None
    )
    worktree = retained or _ensure_round_worktree(run, branch)
    head_before = _verification_probes._head_sha(worktree)
    run.state.set(_state._ROUND_BRANCH, branch)
    run.state.set(_state._ROUND_SHA, head_before)
    run.state.set(_state._ROUND_OPEN, True)
    run.state.set(_state._BASE_SHA, _pinned_base_sha(run, worktree))
    if not resumed and run.state.get(_state._DISCUSSION_SESSION_KEY):
        run.state.set(_state._DISCUSSION_SESSION_KEY, None)
    # Left standing, a marker would have a later tick refuse whatever THIS round
    # goes on to commit for not being the commit it names.
    run.state.set(_state._PUBLISHING_SHA, None)
    return worktree, head_before


def _pinned_base_sha(run: _models._DiscussionRun, worktree: Path) -> str:
    """The base commit this round's work will be measured against, or "" for none."""
    base_sha = _branch_transport._remote_branch_tip(
        run.spec, worktree, run.spec.base_branch,
    ) or ""
    if not base_sha or _base_object_available(run, worktree, base_sha):
        return base_sha
    log.warning(
        "issue=#%s base %s of %s is not in the local object store even after "
        "a fetch; the round opens with no base to be measured against",
        run.issue.number, base_sha, run.spec.base_branch,
    )
    return ""


def _base_object_available(
    run: _models._DiscussionRun, worktree: Path, base_sha: str,
) -> bool:
    """True when `base_sha` is readable here, fetching the base once if it is not.

    Why the store is asked again whatever the fetch reports is on
    `git/measurement/commits._base_object_present`.
    """
    if _verification_probes._commit_present(worktree, base_sha):
        return True
    _branch_transport._authed_target_fetch(run.spec, run.spec.base_branch)
    return _verification_probes._commit_present(worktree, base_sha)


def _open_discussion_round(
    run: _models._DiscussionRun, replies: list | None = None,
) -> _models._DiscussionRound:
    """Run one discussion prompt, recording what it opened on.

    `replies` is the trusted batch a resumed round answers, never empty, and
    `None` on a round opened fresh.
    """
    session = _session._locked_discussion_session(run.state)
    worktree, head_before = _open_round_checkout(
        run, resumed=replies is not None,
    )
    run.state.set(_state._DISCUSSION_AGENT_KEY, session.spec)
    run.gh.write_pinned_state(run.issue, run.state)
    round_prompt = _session._build_round_prompt(run, session, replies)
    _session._consume_replies(run, round_prompt.consumed)
    discussion_result = _usage._run_agent_tracked(
        run.gh,
        _run_charge_state.AgentRunBudget(issue=run.issue, state=run.state),
        agent_role=_state._DECOMPOSER_ROLE,
        stage=_state._DISCUSSION_STAGE,
        backend=session.backend,
        prompt=round_prompt.text,
        cwd=worktree,
        agent_spec=session.spec,
        resume_session_id=session.session_id if replies else None,
        extra_args=session.extra_args,
    )
    _record_round_session(run, discussion_result, opened_fresh=replies is None)
    return _models._DiscussionRound(
        agent_result=discussion_result, head_before=head_before,
    )


def _record_round_session(
    run: _models._DiscussionRun, discussion_result, *, opened_fresh: bool,
) -> None:
    """Stage the conversation the NEXT round resumes, or the absence of one.

    A resumed round that hands back nothing keeps the pin it ran under: the
    session it continued is still the one to resume. A round opened fresh
    overwrites it either way, absence included.
    """
    if discussion_result.session_id:
        run.state.set(
            _state._DISCUSSION_SESSION_KEY, discussion_result.session_id,
        )
    elif opened_fresh:
        run.state.set(_state._DISCUSSION_SESSION_KEY, None)
