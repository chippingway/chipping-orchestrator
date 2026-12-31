# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Proving a checkout is still the thing that was measured, and refusing it.

What a push sends is a COMMIT; what the handoff passes on is the CHECKOUT, which
the stages past it work from. So the proofs ask for the commit the checkout is
on and for a tree carrying nothing loose, and each refusal of theirs parks under
the one reason a moved checkout earns. `_still_its_own` asks whose checkout it
is, and parks nothing.

See `docs/workflow.md#the-size-gate-and-the-late-adjudication` ("The size gate a committed candidate passes").
"""
from __future__ import annotations

import logging
from pathlib import Path

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.measurement import commits as _measurement_commits
from orchestrator.git.verification import status as _worktree_status
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.workflow.engine import guards as _guards, messages as _messages
from orchestrator.workflow.stages.implementing import (
    late_approval_state as _late_approval_state,
    models as _models,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

_HEAD = "HEAD"

_MOVED_CHECKOUT_PARK = (
    "{mentions} this issue's worktree is on `{head}`, not the commit the size "
    "gate measured and approved (`{approved}`), so nothing was published: "
    "handing review a checkout the gate never saw is how an unmeasured "
    "implementation reaches a merge. Nothing was discarded and the branch is "
    "untouched. Put the worktree back on `{approved}` and it publishes by "
    "itself on the next tick, with nothing re-run and no agent spawned, or "
    "leave it where it is and reply with the change you want made."
)

# How many loose paths a refusal names before it starts counting instead.
_NAMED_PATHS = 10

_DIRTIED_BEFORE_PUSH_PARK = (
    "{mentions} this issue's worktree is on {commit} -- the commit this "
    "publication was about -- but {loose}, so nothing was published. What a "
    "push sends is the COMMIT, and every stage past the handoff reads the "
    "CHECKOUT: review would be handed a tree carrying work the pull request "
    "does not show, and the squash and the docs pass would commit it or "
    "destroy it. Nothing was discarded and the branch is untouched. Commit "
    "the loose work as its own candidate, or clear it, and this one publishes "
    "by itself on the next tick with nothing re-run and no agent spawned -- "
    "or leave it and reply with the change you want made."
)

_MOVED_AFTER_PUSH_PARK = (
    "{mentions} this issue's branch was published at `{published}` and its "
    "pull request carries it, but the worktree moved to `{head}` while that "
    "was happening -- so the issue was not handed to review. What review "
    "reads is the checkout, and every stage past the handoff rewrites it: a "
    "worktree left on a commit nobody measured reaches a merge through a "
    "squash or a docs pass, one force-push later. Nothing was discarded and "
    "the published branch is untouched. Put the worktree back on "
    "`{published}` and the handoff finishes by itself on the next tick, with "
    "nothing re-run and no agent spawned, or leave it where it is and reply "
    "with the change you want made."
)

_DIRTIED_AFTER_PUSH_PARK = (
    "{mentions} this issue's branch was published at `{commit}` and its pull "
    "request carries it, but {loose} -- so the issue was not handed to "
    "review. What review reads is the checkout, and every stage past the "
    "handoff rewrites it: uncommitted work beside a published branch is "
    "squashed away or committed on top, one force-push later, with nothing "
    "having measured it. Nothing was discarded and the published branch is "
    "untouched. Commit the loose work as its own candidate, or clear it, and "
    "the handoff finishes by itself on the next tick with nothing re-run and "
    "no agent spawned -- or leave it and reply with the change you want made."
)


def _park_for_the_checkout(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    message: str,
) -> None:
    """Hold the issue for a checkout nothing may be handed over from, under the reason a moved checkout earns.

    The quiet republication is keyed off an approved commit on the record
    (`checkout_recovery._restored_checkout`), so a park over a checkout that
    could not name one is not that road's to end.
    """
    _guards._park_awaiting_human(
        gh, issue, state, message, reason=_state._CANDIDATE_MOVED, keep_reason=True,
        bounded=True,
    )


def _loose_work(tree: _worktree_status._WorktreeStatus) -> str:
    """Say what a tree reading refused on, in the words the refusal needs.

    A reading that never HAPPENED names no paths, so a message built from the
    list alone would read as "0 uncommitted changes".
    """
    if not tree.paths:
        return (
            "its state could not be read (`git status` failed, or an index "
            "entry is marked `assume-unchanged`/`skip-worktree`)"
        )
    named = _messages._capped_paths(tree.paths, cap=_NAMED_PATHS, joiner=", ", closing="… ({} more)")
    return f"it now carries uncommitted changes: {named}"


def _moved_off_the_candidate(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    approved: _models._ApprovedWork,
    worktree: Path,
) -> bool:
    """Refuse a publication whose checkout is not the commit that was approved; True where it parked.

    False, with nothing read, where `approved` names no commit: the gate proved
    none, so there is nothing to compare a head to.
    """
    if not approved.candidate_sha:
        return False
    proved = _measurement_commits._prove_candidate_commit(worktree, _HEAD)
    head = proved.sha
    if proved.is_frozen and head == approved.candidate_sha:
        return False
    log.error(
        "issue=#%s worktree is on %s rather than the approved commit %s; "
        "refusing to hand an unmeasured checkout to review",
        issue.number, head or "an unreadable head", approved.candidate_sha,
    )
    _guards._park_awaiting_human(
        gh, issue, state,
        _MOVED_CHECKOUT_PARK.format(
            mentions=config.HITL_MENTIONS,
            approved=approved.candidate_sha,
            head=head or "an unreadable head",
        ),
        reason=_state._CANDIDATE_MOVED,
        keep_reason=True,
        bounded=True,
    )
    # What the refusal is waiting on, written where something can act on it.
    _late_approval_state._owes_a_publication(state, approved.candidate_sha)
    return True


def _dirtied_before_the_push(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    published: str,
    worktree: Path,
) -> bool:
    """Refuse a publication whose tree stopped being provably clean; True where it parked.

    The commit is not recorded here: the caller puts it on the record first.
    """
    tree = _worktree_status._worktree_status(worktree)
    if tree.is_clean:
        return False
    loose = _loose_work(tree)
    log.error(
        "issue=#%s worktree carries work no push would publish (%s) while on "
        "%s; refusing to publish an unproven checkout",
        issue.number, loose, published,
    )
    _park_for_the_checkout(
        gh, issue, state,
        _DIRTIED_BEFORE_PUSH_PARK.format(
            mentions=config.HITL_MENTIONS,
            commit=f"`{published}`",
            loose=loose,
        ),
    )
    return True


def _still_its_own(spec: _config_models.RepoSpec, issue_number: int, worktree: Path) -> bool:
    """Whether `worktree` is still proven the issue's own past a push; the refusal said where it is not.

    The proof a publication takes before its push (`creation._proven_checkout`),
    answered rather than raised, since by now the push has landed and a refusal
    is a handoff withheld rather than a publication refused. It needs no commit
    to compare against, and is asked as a resume asks it, so the issue's own
    checkout detached by an interrupted rebase of its branch still answers.
    """
    try:
        _worktree_creation._proven_checkout(spec, issue_number, worktree, rebasing=True)
    except _naming.BranchRefused:
        return False
    return True


def _moved_after_the_push(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    published: str,
    worktree: Path,
) -> bool:
    """Refuse the handoff when the checkout left the commit that was pushed; True where it parked.

    The publication stands, and what it is recorded as owing is the caller's.
    """
    proved = _measurement_commits._prove_candidate_commit(worktree, _HEAD)
    if proved.is_frozen and proved.sha == published:
        return False
    head = proved.sha or "an unreadable head"
    log.error(
        "issue=#%s worktree moved to %s after %s was pushed; refusing to hand "
        "an unmeasured checkout to review", issue.number, head, published,
    )
    _guards._park_awaiting_human(
        gh, issue, state,
        _MOVED_AFTER_PUSH_PARK.format(
            mentions=config.HITL_MENTIONS, published=published, head=head,
        ),
        reason=_state._CANDIDATE_MOVED,
        keep_reason=True,
        bounded=True,
    )
    return True


def _dirtied_after_the_push(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    published: str,
    worktree: Path,
) -> bool:
    """Refuse the handoff when the tree stopped being provably clean around the push; True where it parked."""
    tree = _worktree_status._worktree_status(worktree)
    if tree.is_clean:
        return False
    loose = _loose_work(tree)
    log.error(
        "issue=#%s worktree carries work no push published (%s) after %s went "
        "out; refusing to hand an unproven checkout to review",
        issue.number, loose, published,
    )
    _park_for_the_checkout(
        gh, issue, state,
        _DIRTIED_AFTER_PUSH_PARK.format(
            mentions=config.HITL_MENTIONS,
            commit=f"`{published}`",
            loose=loose,
        ),
    )
    return True
