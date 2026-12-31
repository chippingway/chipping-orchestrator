# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One reading of a fix branch against its publication, and what it proved.

It is one reading rather than one per road because the refusals are the whole
contract: a route that reimplemented the shape could be one refusal short of
the others without anything saying so. With none, a commit an earlier run stranded can stay off the pull request
while the issue ping-pongs between awaiting-human parks; why an unmoved head does not rule one out is in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.

What each refusal is, and why a push is pinned to both ends of the count, are in
`docs/state-machine.md#_handle_fixing-label-workflowfixing`.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git import branch_transport as _branch_transport
from orchestrator.git.publication import probes as _publication_probes
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import naming as _naming
from orchestrator.github.pinned_state import PinnedState

# The branch is carrying a commit the remote pull-request branch has not got,
# and is behind nothing: the one finding that proves work to publish.
_STRANDED = "stranded"

# The branch and its remote agree exactly: nothing is waiting to be published.
_IN_SYNC = "in_sync"

# The checkout's status did not read, or git was told not to compare an index entry.
_UNREADABLE_TREE = "unreadable_tree"

_LOOSE_TREE = "loose_tree"

_FETCH_FAILED = "fetch_failed"

_UNREADABLE_DIVERGENCE = "unreadable_divergence"

# The branch may be ahead of the remote as well.
_REMOTE_MOVED = "remote_moved"

# The checkout's own HEAD did not read, is not the commit the counts are about, or
# is another commit than the remote tip it counted in sync with.
_MOVED_CHECKOUT = "moved_checkout"

# The refusals that may be one request that did not return -- a status nobody
# could take, a fetch that failed, a count git would not take, a checkout that
# moved while it was read -- rather than something on the branch somebody has
# to act on, so a reading taken again may prove where the branch stands.
_UNREAD = frozenset((_UNREADABLE_TREE, _FETCH_FAILED, _UNREADABLE_DIVERGENCE, _MOVED_CHECKOUT))

# Why each refusal stopped a road, worded once so two roads never word one condition differently.
_REFUSAL_DETAILS = MappingProxyType({
    _UNREADABLE_TREE: (
        "this orchestrator could not read the state of the checkout the "
        "branch is in"
    ),
    _LOOSE_TREE: (
        "the checkout is carrying work nothing has committed, so what would "
        "be published is not the whole of what is there"
    ),
    _FETCH_FAILED: "the pull request's branch could not be fetched",
    _UNREADABLE_DIVERGENCE: (
        "git would not say how far the checkout stands from the pull "
        "request's branch"
    ),
    _REMOTE_MOVED: (
        "the pull request's branch carries commits this checkout has not "
        "got, so nothing here may be pushed over it"
    ),
    _MOVED_CHECKOUT: (
        "the checkout moved while it was being read, so nothing this "
        "orchestrator counted is about the commit it is standing on now"
    ),
})


@dataclass(frozen=True)
class _StrandedEvidence:
    """Where one reading proved a fix branch stands against its publication.

    `finding` is the whole answer and is deliberately not a bool: only
    `stranded` and `in_sync` place the branch, and a caller that took a
    refusal for either could publish over a head nobody reconciled or hand a
    reviewer a head the pull request never received.

    `head` is the remote tip the reading was taken against, and `candidate` the
    LOCAL commit the ahead/behind count was taken over: what a push replaces, and
    what it sends. Both are empty on every refusal.
    """

    finding: str
    head: str = ""
    candidate: str = ""

    @property
    def stranded(self) -> str:
        """The remote head an unpublished commit is proved to be ahead of."""
        return self.head if self.finding == _STRANDED else ""

    @property
    def in_sync(self) -> str:
        """The head the checkout and its remote are proved to AGREE on."""
        return self.head if self.finding == _IN_SYNC else ""

    @property
    def settled(self) -> bool:
        """Whether the branch proved it is carrying nothing unpublished.

        Not `not self.stranded`, which every refusal answers too.
        """
        return bool(self.in_sync)

    @property
    def refusal(self) -> str:
        """Why this reading proved nothing, or "" where it proved something."""
        return _REFUSAL_DETAILS.get(self.finding, "")

    @property
    def unread(self) -> bool:
        """Whether this reading stopped on what the next one may not meet, not on what the branch holds (`_UNREAD`)."""
        return self.finding in _UNREAD

    @property
    def unread_tree(self) -> bool:
        """Whether this reading stopped on a checkout status that cannot vouch for the tree.

        The one unread reading that stops a commit already in hand as well:
        nothing may be pushed out of a checkout nobody could read.
        """
        return self.finding == _UNREADABLE_TREE


def _stranded_evidence(
    spec: _config_models.RepoSpec, wt: Path, state: PinnedState, issue: Issue
) -> _StrandedEvidence:
    """Read where this checkout stands against the branch its pull request is on.

    Fail-closed at every step: each reading has to have HAPPENED and to say
    what the next one is asked on top of. The tree is proved clean because a
    branch published out of a checkout holding loose work publishes less than
    what is there; the local commit is FROZEN before anything counts it, so
    the numbers and the commit handed on are the same one; the fetch has to
    have returned, because the counts below are taken against the ref it
    writes; and the divergence has to be one git counted rather than one it
    declined. The tree and the commit are then both proved AGAIN, since
    everything between the two readings is time the checkout is writable in.
    """
    unclean = _tree_refusal(wt)
    if unclean:
        return _StrandedEvidence(unclean)
    frozen = _verification_probes._head_sha(wt)
    if not frozen:
        return _StrandedEvidence(_MOVED_CHECKOUT)
    branch = _naming._resolve_branch_name(state, spec, issue.number)
    fetch = _branch_transport._authed_fetch(
        spec,
        f"+refs/heads/{branch}:refs/remotes/{spec.remote_name}/{branch}",
        cwd=wt,
    )
    if fetch.returncode != 0:
        return _StrandedEvidence(_FETCH_FAILED)
    return _counted_against_the_remote(spec, wt, branch, frozen)


def _tree_refusal(wt: Path) -> str:
    """Why this checkout may not be published from, or "" where it may."""
    tree = _worktree_status._worktree_status(wt)
    if not tree.readable:
        return _UNREADABLE_TREE
    return _LOOSE_TREE if tree.paths else ""


def _counted_against_the_remote(
    spec: _config_models.RepoSpec, wt: Path, branch: str, frozen: str,
) -> _StrandedEvidence:
    """Count one frozen commit against the fetched tip, and re-prove it.

    `behind` is answered before `ahead` because it outranks it: a branch that
    is ahead AND behind is carrying unpublished work over a head nobody
    reconciled, and publishing it would lose the remote's own commits.

    The count names `frozen` rather than `HEAD` (`probes._BranchDivergence.taken`).
    """
    divergence = _publication_probes._branch_divergence(
        spec, wt, branch, frozen,
    )
    if not divergence.readable:
        return _StrandedEvidence(_UNREADABLE_DIVERGENCE)
    if divergence.behind:
        return _StrandedEvidence(_REMOTE_MOVED)
    return _placed_at(divergence, frozen, wt)


def _placed_at(
    divergence: _publication_probes._BranchDivergence, frozen: str, wt: Path,
) -> _StrandedEvidence:
    """Name the two ends one count placed the branch between, or refuse.

    A checkout that is no longer standing on the commit the count was taken
    over is the ground moving between two commands rather than a branch
    standing still -- and the refusal is the whole point of freezing: the
    count is sound either way, but the caller's push would go out over a
    worktree nothing here has read. A HEAD that does not read answers the
    same, since the re-proof is what it was for.

    The TREE is re-proved beside it.

    On the in-sync finding the frozen commit is an identity claim as well as
    an end, and it is asserted rather than assumed: zero both ways means the
    two ARE the same commit, so a tip that says otherwise is a count nothing
    here can make sense of.
    """
    head = _verification_probes._head_sha(wt)
    if head != frozen or (not divergence.ahead and frozen != divergence.tip):
        return _StrandedEvidence(_MOVED_CHECKOUT)
    unclean = _tree_refusal(wt)
    if unclean:
        return _StrandedEvidence(unclean)
    return _StrandedEvidence(
        _STRANDED if divergence.ahead else _IN_SYNC, divergence.tip, frozen,
    )
