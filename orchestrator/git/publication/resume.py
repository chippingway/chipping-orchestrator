# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Git evidence for an interrupted squash.

A record is believed only over a checkout proven clean, and where the recorded
history exists here with the recorded ancestry and count.
A recovered squash also needs the original tree and the recorded base as its
sole parent. What each refusal protects is in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
"""
from __future__ import annotations

from pathlib import Path

from orchestrator.git import commands, commit_counts
from orchestrator.git.measurement import commits as _measurement_commits
from orchestrator.git.publication import planning
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status

# Which recorded end a reading could not produce, so an operator told the
# record names an object nobody holds knows which one.
_RECORDED_HEAD = "the head it says it collapsed"

_RECORDED_BASE = "the base it says it collapsed over"

# Why a resumed collapse could not be finished, spelled as the park comment
# reads it: what an operator has to reconcile differs by which of them it is.
_VANISHED_COLLAPSE = (
    "this issue records a squash of `{head}` and the branch carries nothing "
    "over its base at all, so there is no rewrite here to finish and no "
    "history left to rewrite afresh"
)


_UNPROVABLE_TREE = (
    "the worktree is not provably clean, so what a resumed push would publish "
    "is not what this record is about"
)


_ABSENT_END = "{side} (`{end}`) is not a commit this host holds"


_MISCOUNTED_HISTORY = (
    "the record says `{head}` was rewritten over `{base}` from a history of "
    "length {recorded} and this host walks {counted}"
)


_UNEQUAL_COLLAPSE = (
    "the branch stands on `{squashed}`, which does not carry the tree `{head}` "
    "left, so it is not the collapse this record describes"
)


_UNCOLLAPSED_PARENTS = (
    "the branch stands on `{squashed}`, which was made on {parents} rather "
    "than on the `{base}` this record says was collapsed over -- the same "
    "tree over another base is a commit that reverts whatever that base added"
)


_UNREADABLE_SHAPE = (
    "neither the tree `{head}` carries nor the shape of `{squashed}` could be "
    "read, so nothing here can say the branch is the collapse recorded"
)


_UNRELATED_PAIR = (
    "the record says `{head}` was collapsed over `{base}`, and `{base}` is "
    "not a commit `{head}` was ever built on"
)


_UNCOLLAPSED_BRANCH = (
    "the record says `{head}` was rewritten from a history of length "
    "{recorded} and the branch is standing on that head over {standing} -- so "
    "something rewrote it while the record went on naming the tip it had "
    "before"
)


_UNBURIED_COLLAPSE = (
    "the record says `{head}` was collapsed and the branch stands on "
    "`{standing}`, which was not built on it -- so the collapse was replaced "
    "rather than buried, and squashing afresh would take it with the rest"
)


_BURIED_COLLAPSE = (
    "the record says `{head}` was collapsed and the branch stands on "
    "`{standing}`, which was committed on top of it -- so something moved "
    "this branch on while the collapse was outstanding, and nothing here "
    "accounts for what it added"
)


def _unaccountable_branch(worktree: Path, plan: planning._SquashPlan, recorded) -> str:
    """Why this branch is not one the record may simply be dropped over, or "".

    Only the branch the record still describes exactly may be: standing on the
    head it names, over the number of commits it counted.
    """
    if plan.original_head == recorded.head:
        if plan.count == recorded.count:
            return ""
        return _UNCOLLAPSED_BRANCH.format(
            head=recorded.head, recorded=recorded.count, standing=plan.count,
        )
    if not plan.count:
        return _VANISHED_COLLAPSE.format(head=recorded.head)
    if not _verification_probes._commit_contains(worktree, recorded.head, plan.original_head):
        return _UNBURIED_COLLAPSE.format(
            head=recorded.head, standing=plan.original_head,
        )
    return _BURIED_COLLAPSE.format(
        head=recorded.head, standing=plan.original_head,
    )


def _unrecovered_collapse(worktree: Path, recorded, squashed: str) -> str:
    """Why the commit on the branch is not the collapse recorded, or "".

    Asked once the record has proved its own claims. The commit has to carry
    the TREE of the recorded head and have the recorded base as its ONE parent.
    A reading that did not happen refuses, since an unreadable repository would
    otherwise prove any commit is the collapse of any other.
    """
    made = commands._git_hardened(
        "log", "-1", "--format=%T %P", "--end-of-options", squashed,
        cwd=worktree,
    )
    replaced = commands._git_hardened(
        "rev-parse", "--verify", "--end-of-options",
        f"{recorded.head}^{{tree}}", cwd=worktree,
    )
    shape = (made.stdout or "").split()
    carried = (replaced.stdout or "").strip()
    if made.returncode != 0 or replaced.returncode != 0 or not shape:
        return _UNREADABLE_SHAPE.format(squashed=squashed, head=recorded.head)
    if not carried or shape[0] != carried:
        return _UNEQUAL_COLLAPSE.format(
            squashed=squashed, head=recorded.head,
        )
    if tuple(shape[1:]) != (recorded.base_sha,):
        return _UNCOLLAPSED_PARENTS.format(
            squashed=squashed, base=recorded.base_sha,
            parents=" ".join(shape[1:]) or "nothing",
        )
    return ""


def _unprovable_claim(worktree: Path, recorded) -> str:
    """Why this repository cannot show the record's own claims, or "".

    The TREE comes first because it invalidates the rest: a classification
    made over a checkout nothing could describe is not a classification. Then
    both ENDS have to be commits this host holds, the base one the head was
    built on, and the walk between them as long as the record counts.
    """
    if not _worktree_status._worktree_status(worktree).is_clean:
        return _UNPROVABLE_TREE
    for side, end in (
        (_RECORDED_HEAD, recorded.head), (_RECORDED_BASE, recorded.base_sha),
    ):
        proved = _measurement_commits._prove_candidate_commit(
            worktree, end,
        )
        if not proved.is_frozen:
            return _ABSENT_END.format(side=side, end=end)
    if not _verification_probes._commit_contains(worktree, recorded.base_sha, recorded.head):
        return _UNRELATED_PAIR.format(
            base=recorded.base_sha, head=recorded.head,
        )
    # A walk that did not happen counts None, which no record agrees with.
    counted = commit_counts._commit_count(worktree, f"{recorded.base_sha}..{recorded.head}")
    if counted != recorded.count:
        return _MISCOUNTED_HISTORY.format(
            head=recorded.head, recorded=recorded.count,
            base=recorded.base_sha, counted=counted,
        )
    return ""
