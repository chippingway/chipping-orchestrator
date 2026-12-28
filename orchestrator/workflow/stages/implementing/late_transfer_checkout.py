# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Prove the transfer checkout, lease, open owner, and remote-backed rewritten base.

The owner is re-read after the close latch and must retain its stage and
controls. A clean checkout names the rewritten commit, and the remote
base must contain the base used for its contribution. The permit these
terms belong to is on `docs/state-machine.md#pinned-state` ("Exemption
identity and rotation").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.git.measurement import (
    commits as _measurement_commits,
)
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.github import labels as _labels
from orchestrator.workflow.engine import observations as _observations
from orchestrator.workflow.late_split import (
    rewrite_values as _rewrite_values,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


_HEAD = "HEAD"

# The state a GitHub issue has to report for a transfer to be granted.
_OPEN = "open"

_UNPROVABLE_TREE = (
    "the worktree is not provably clean, so the contribution it would be "
    "fingerprinted over is not the one a push would publish"
)

_MOVED_CHECKOUT = (
    "the rewrite produced `{rewritten}` and the checkout stands on `{head}`"
)

_UNPROVABLE_LEASE = (
    "the head this push is leased against (`{lease}`) is not a commit this "
    "host holds"
)

_UNREADABLE_OWNER = "this issue could not be read again"

_CLOSED_OWNER = "this issue is {state} rather than open"

_CONTROLLED_OWNER = "this issue carries `{control}`"

_RELABELLED_OWNER = (
    "the rewrite was entered from `{frozen}` and this issue is on `{read}` now"
)

_LATCHED_CLOSE = (
    "a poll observed this issue closed and nothing has settled the reading"
)

# What a freeze that established nothing is reported as where it named no
# failure of its own, so the line an operator reads always says something.
_UNNAMED_BASE = "the remote named nothing"

_UNFROZEN_BASE = (
    "the commit the remote says `{branch}` is at could not be frozen, so "
    "nothing here can say which base the rewritten contribution is read over "
    "({failure})"
)

_FOREIGN_BASE = (
    "the rewritten contribution is read over `{base}`, which this host does "
    "not show `{branch}` carrying as of `{tip}`"
)


def _unproven_checkout(
    gate: _late_gate_models._Gate, rewrite: _rewrite_values.LateRewrite,
) -> str:
    """Why the checkout is not provably the rewritten commit, or "".

    Both halves, because a transfer is a claim about what the checkout will
    publish. A tree carrying anything loose, or one `git status` could not
    establish as clean, is one whose contribution may not be the one a push
    would send. And a head that is not the rewritten commit, or one this host
    cannot peel, is a checkout the rewrite's own before-and-after says nothing
    about.
    """
    if not _worktree_status._worktree_status(gate.worktree).is_clean:
        return _UNPROVABLE_TREE
    proved = _measurement_commits._prove_candidate_commit(
        gate.worktree, _HEAD,
    )
    if proved.is_frozen and proved.sha == rewrite.to_sha:
        return ""
    return _MOVED_CHECKOUT.format(
        rewritten=rewrite.to_sha, head=proved.sha or "an unreadable head",
    )


def _unproven_lease(
    gate: _late_gate_models._Gate, rewrite: _rewrite_values.LateRewrite,
) -> str:
    """Why the head this push is leased against is not one to lease on, or "".

    The one end of the evidence nothing else here reads as an OBJECT. The
    checkout proves the rewritten commit, and the two fingerprints prove both
    ends of both contributions by reading every byte they name -- but the
    lease is compared as an id and never asked for, and it is deliberately
    allowed to differ from the accepted commit, so nothing else would catch a
    whole-looking object id this repository does not hold.

    That gap matters because of what the lease IS: the head the pull request
    was standing on, which this branch was on before the rewrite collapsed it.
    An id the remote reports and this host cannot peel is a fetch that brought
    nothing back or work made somewhere else -- so the agreement between the
    entry and the record is two readings of a commit neither of them can
    produce, and a permit resting on it would skip the measurement on evidence
    nobody can check.

    Peeled rather than looked up, for the reason
    `_measurement_commits._prove_candidate_commit` gives.
    """
    proved = _measurement_commits._prove_candidate_commit(
        gate.worktree, rewrite.lease,
    )
    if proved.is_frozen:
        return ""
    return _UNPROVABLE_LEASE.format(lease=rewrite.lease)


def _unconfirmed_owner(
    gate: _late_gate_models._Gate, rewrite: _rewrite_values.LateRewrite,
) -> str:
    """Why this issue is not the one the rewrite was made on, or "".

    The issue is re-read rather than taken off the tick's snapshot, latch
    first, as every owner read in this domain is
    (`docs/workflow.md#the-size-gate-and-the-late-adjudication`, "The owner
    read a finished run has to pass"). Refused where it is closed, carries
    `paused` or `backlog`, or is no longer on the stage the rewrite recorded;
    why is under "The size gate a committed candidate passes" there.

    It fails closed like those reads: an exception -- the fetch and every
    attribute behind it -- or a state GitHub does not report is unreadable.
    """
    if _observations.close_observed(gate.spec.slug, gate.issue.number):
        return _LATCHED_CLOSE
    try:
        return _moved_issue(
            gate.gh.get_issue(gate.issue.number), rewrite.source_stage,
        )
    except Exception:
        log.warning(
            "issue=#%d could not be re-read before carrying its exemption "
            "onto a rewritten commit", gate.issue.number, exc_info=True,
        )
    return _UNREADABLE_OWNER


def _moved_issue(fetched: Issue, source_stage: WorkflowLabel | None) -> str:
    """Why this reading is not the open, unpaused issue that stage owns.

    Read off the FETCHED issue, never the one the tick opened with
    (`_unconfirmed_owner` says why).
    """
    owner_state = getattr(fetched, "state", "")
    if owner_state != _OPEN:
        return _CLOSED_OWNER.format(state=owner_state or "unreadable")
    controlled = _labels.hard_skip_control_label(fetched)
    if controlled:
        return _CONTROLLED_OWNER.format(control=controlled)
    stage = _labels.workflow_label(fetched)
    if stage != source_stage:
        return _RELABELLED_OWNER.format(frozen=source_stage, read=stage)
    return ""


def _unproven_base(
    gate: _late_gate_models._Gate, rewrite: _rewrite_values.LateRewrite,
) -> str:
    """Why the base the rewrite was read over is not the branch's, or "".

    The base branch is frozen from the REMOTE and the recorded base is held
    to being a commit that tip's history contains -- reachability rather than
    equality; why is under "The size gate a committed candidate passes" on
    `docs/workflow.md#the-size-gate-and-the-late-adjudication`.

    Asked of the REWRITTEN pair alone; the accepted pair proves itself where
    it is fingerprinted (`late_transfer_contribution._accepted_contribution`).

    A tip this host cannot establish refuses like everything else here, and
    what it costs is the transfer rather than the decision: the exemption
    stays where it is. A base this store cannot read refuses the same way,
    since a commit nothing can walk has not been shown to be on the branch
    whatever it is really named.

    One authenticated read, on a tick that has an exemption to carry and a
    rewrite claiming to carry it. A caller that froze the same branch for
    itself pays it twice, and it is asked here anyway: what a permit may not
    do is take the base a rewrite was measured over from the rewrite.
    """
    frozen = _measurement_commits._freeze_base_commit(gate.spec, gate.worktree)
    if not frozen.is_frozen:
        return _UNFROZEN_BASE.format(
            branch=gate.spec.base_branch,
            failure=frozen.failure or _UNNAMED_BASE,
        )
    if _verification_probes._commit_contains(
        gate.worktree, rewrite.to_base_sha, frozen.sha,
    ):
        return ""
    return _FOREIGN_BASE.format(
        base=rewrite.to_base_sha,
        branch=gate.spec.base_branch,
        tip=frozen.sha,
    )
