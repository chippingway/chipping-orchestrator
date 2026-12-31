# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one finished dev fix leaves behind, whichever road started it: the publishable reading and the push.

The questions a publication asks are the same whatever prompted the run: did the run produce
something publishable, and is the tree clean enough to push. The order they are asked in is
`fix_disposition`'s, and the proof of where the branch stands against its remote
`stranded`'s. What the push behind them is measured and leased against is in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
"""
from __future__ import annotations

from dataclasses import replace as _replace

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import naming as _naming
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import guards as _guards
from orchestrator.workflow.stages.implementing import (
    checkout_parks as _checkout_parks,
    late_gate_models as _late_gate_models,
    late_push as _late_push,
    late_records as _late_records,
    parks as _dev_parks,
    session_read as _session_read,
)
from orchestrator.workflow.stages.validating import (
    models as _models,
    state as _state,
    stranded as _stranded,
)


def _park_dev_fix_timeout(
    gh: GitHubClient, issue: Issue, state: PinnedState, before_sha: str,
) -> None:
    """Park a fix round whose agent the timeout killed, bounded by our ledger, and stage the head it began at."""
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} agent timed out after {config.AGENT_TIMEOUT}s, "
        "manual intervention needed.",
        reason=_state._REASON_AGENT_TIMEOUT,
        keep_reason=True,
        bounded=True,
    )
    state.set(_state._PRE_DEV_FIX_SHA, before_sha or "")


def _publishable_dev_fix(
    spec: _config_models.RepoSpec, issue: Issue, state: PinnedState, run: _models._DevFixRun,
) -> _models._DevFixRun | None:
    """The run a fix publishes, carrying the head it was decided on, or None.

    The head decided on travels on the answer, because the decision and the
    push have to be about the same commit. Where the caller names no head,
    the remote tip is proved for a run that committed too, because it is the
    head the push replaces; where that proof refuses, the gate is named the
    head the run began at, if that one read (`_DevFixRun.entered_head`).

    None is every no-publish reading: a run with steps left unfinished, a checkout that
    could not name its head, one whose head is what the run started on with nothing
    proved stranded on the branch, and one standing on the head the caller named.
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
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    run: _models._DevFixRun,
    after_sha: str,
) -> str:
    """The head the candidate's push replaces, or "" where nothing names one.

    A head the CALLER names is that head, and the size gate is handed it whatever
    the remote reads as afterwards. Proved again here, a remote somebody
    moved while the agent was out reads as the tip the candidate is stranded
    on wherever the candidate still descends from it, and the gate would be
    handed a head the caller never read. What the gate makes of it, and what the
    push is leased to in the end, are in
    `docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
    Rewriting published commits, by a rebase say, can also leave the branch ahead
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
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    run: _models._DevFixRun,
) -> bool:
    """Push what a finished dev fix left, once the size gate lets it through; True only where the push landed.

    False is a tree or a failed push this parks, or a candidate the publication seam held.

    The tree is proved clean BEFORE the push, by this owner: a status that named paths
    and one nobody could take both refuse it. A status the caller already read ahead of
    the report's handoff (`_DevFixRun.tree`) is the one proved here. A run an account
    quota stopped parks over such a tree as that session limit instead.
    """
    tree = run.tree or _worktree_status._worktree_status(run.worktree)
    if not tree.is_clean:
        parked = _guards._ParkedRun(run.agent_result, _guards._ROUTE_DEV_FIX)
        if _session_read._is_session_limit(run.agent_result):
            _dev_parks._on_question(gh, issue, state, parked)
        else:
            _checkout_parks._on_unpublishable_tree(gh, issue, state, parked, tree)
        return False
    # The silent-park streak comes down once the tree is proved clean -- after
    # the refusals, which reset it themselves or, for a quota stop, advance it
    # from where it stood.
    state.set("silent_park_count", 0)
    branch = _naming._resolve_branch_name(state, spec, issue.number)
    published = _late_push._publishes(
        _late_records._gate(gh, spec, issue, state, run.worktree), branch,
        _late_gate_models._Entered(
            stage=run.stage,
            head=run.entered_head,
            spends=run.spends or _late_gate_models._SPENDS_NOTHING,
            # The head this route read and decided to publish on.
            candidate=run.after_sha or "",
        ),
    )
    if published.held:
        return False
    if published.landed:
        state.set("pre_implement_sha", None)
        return True
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} git push failed; see orchestrator logs.",
        reason=_state._REASON_PUSH_FAILED,
        keep_reason=True,
        bounded=True,
    )
    return False
