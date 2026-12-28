# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a decomposed parent reads off its children before it acts on them.

The scan is one fresh read of every recorded child's issue and workflow label,
and fresh is all it is. The dispatcher serializes `decomposing`, `blocked`, and
`umbrella` into a single bucket on one worker thread, so nothing in this
process moves a child between this read and the writes that follow it -- but
another poller on this host can, so a write to a child is decided on a reading
taken again under that child's writer claim, never on the scan alone. A read
that raises abandons the whole tick for this parent rather than acting on a
partial picture -- the parent's next dependency poll retries.

Two child states end the parent's tick instead of advancing it, and both park
idempotently so they do not re-comment on every walk. A `rejected` child is a
human decision the parent cannot interpret. A child closed without a terminal
label is one the parent cannot read an ending off: the closed-issue sweep
finalizes only the stages with a terminal arc left to drain, so a child closed
on any other label keeps it for good and the parent would otherwise wait on it
forever. The exception is an external merge, which is why each candidate is
retried against the PR-merge finalize before it counts as manually closed --
under the child's own writer claim, since the finalize writes the child, and
off the child and its pinned record read again behind it. A closed child on a
swept label is dispatched on its own as well, so another poller may have
finalized, relabelled, or reopened it since the scan: it counts as it reads now
and is never finalized twice. A child that poller is still writing, and one
whose record admission refuses, counts as neither until a later walk.

An umbrella also re-checks the human's requirements here. Its own body may
have been edited while children were running, and unlike an implementing issue
there is no later stage to notice; the reroute back to `decomposing` re-derives
the manifest against what the body says now. The children it stops tracking are
orphaned rather than forgotten where a late split made them: that split's
generation survives the reroute, and its consumer ledger still names them --
replacements included, written there before the reroute drops them. A
`blocked` parent asks no such thing: it goes back to `ready` once its children
are done, and `ready` compares the requirements before anything implements.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    drift as _drift,
    guards as _guards,
    terminals as _terminals,
)
from orchestrator.workflow.stages.decomposition import (
    child_claims as _child_claims,
    drift as _decomposition_drift,
    ready_notice as _ready_notice,
    state as _state,
)
from orchestrator.workflow.stages.decomposition.models import _ChildScan
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# The labels a closed child may wear without the close being a human override:
# the two terminals, and the externally-merged transient the closed-in_review
# sweep finalizes on the next tick.
_ENDED_LABELS = (_state._DONE, "rejected", "in_review")


def _route_parent_drift(
    gh: GitHubClient, issue: Issue, state: PinnedState
) -> bool:
    """Route an `umbrella` parent back to `decomposing` on a user-content edit.

    Returns True when drift was detected and the issue was re-routed
    (caller must return); False when the content is unchanged.

    The hash baseline is initialized by `_detect_user_content_change`
    itself on the first encounter, so a legacy issue still missing the
    field is durably seeded (via the helper's own `write_pinned_state`)
    rather than silently absorbing the next edit as the new baseline. The
    reroute re-derives the manifest against the updated body, and the
    in-flight children are listed as orphans in the notice (the new
    manifest may overlap; the operator closes the obsolete ones manually).
    The notice is the one the `decomposing` reset and a `ready` reroute say
    (`ready_notice.changed`), posted ahead of the reset, which is the wipe a
    `decomposing` tick takes (`drift._clear_decomposition_manifest`) beside
    the new baseline: the locked decomposer spec and a late generation the
    split left survive it, and the orphans stay open on GitHub. An issue on
    `workflow:blocked` is never routed here: `_handle_blocked` does not ask,
    and the check answers one with nothing hashed or written, since its
    requirements wait for `ready`, which asks its own guarded decision
    rather than this one (`ready.py`).
    """
    new_hash = _drift._detect_user_content_change(gh, issue, state)
    if new_hash is None:
        return False
    orphans = _decomposition_drift._account_discarded(gh, issue, state)
    _comments._post_issue_comment(gh, issue, state, _ready_notice.changed(orphans))
    state.set(_pinned_keys.USER_CONTENT_HASH, new_hash)
    _decomposition_drift._clear_decomposition_manifest(state)
    gh.set_workflow_label(issue, WorkflowLabel.DECOMPOSING)
    gh.write_pinned_state(issue, state)
    return True


def _read_child_labels(
    gh: GitHubClient, issue: Issue, children: list,
) -> _ChildScan | None:
    """Fetch each recorded child issue and its current workflow label.

    Returns a child scan with issues and labels keyed by child number, or
    None if any child read raised (the caller returns and the walk retries
    on its next dependency poll). Labels are read fresh here, and fresh is
    all they are: the family-aware bucket (see
    `dispatch._FAMILY_AWARE_LABELS`) serializes decomposing / blocked /
    umbrella within one process's tick, but another poller on this host
    can move a child the moment this read returns. So a write to a child is
    never decided on this reading alone -- the release walk reads the child
    again under the child's own writer claim before relabelling it.
    """
    child_labels: dict[int, str | None] = {}
    child_issues: dict[int, Issue] = {}
    for child_number in children:
        try:
            child_issue = gh.get_issue(int(child_number))
        except Exception:
            log.exception(
                "issue=#%s could not read child #%d", issue.number, child_number,
            )
            return None
        child_issues[int(child_number)] = child_issue
        child_labels[int(child_number)] = gh.workflow_label(child_issue)
    return _ChildScan(children, child_issues, child_labels)


def _park_rejected_children(
    gh: GitHubClient, issue: Issue, state: PinnedState, child_labels: dict,
) -> bool:
    """Park the parent when any child carries the `rejected` label.

    Returns True when parked (caller must return); False otherwise.
    Idempotent by `awaiting_human` so a rejected child does not re-park
    on every walk.
    """
    rejected = [
        child_number
        for child_number, child_label in child_labels.items()
        if child_label == "rejected"
    ]
    if not rejected:
        return False
    if state.get(_pinned_keys.AWAITING_HUMAN):
        return True
    rejected_refs = _state._issue_ref_list(rejected)
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} child issue(s) rejected: "
        f"{rejected_refs}; "
        "decide whether to re-decompose or close.",
        reason="child_rejected",
    )
    gh.write_pinned_state(issue, state)
    return True


def _closed_by_hand(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    owner: Issue,
    scan: _ChildScan,
    number: int,
) -> bool:
    """Whether a closed candidate is one no merge explains, finalizing it where a merge does.

    Asked under the child's own writer claim, since a finalize writes the
    child's label, thread, and record, and asked of a reading taken behind
    that claim: the scan was read before any claim was, and another poller on
    this host may have finalized, relabelled, or reopened the child in
    between, so a finalize decided on the scan's reading would end a child a
    second time. The scan takes the fresh reading, and only a child it still
    reads closed on a label no ending explains is finalized or counted. One
    another poller holds, or one the read cannot reach, is left as the scan
    read it -- neither finalized nor counted as closed by hand -- so the parent
    waits on it rather than parking over it, and the next walk asks again.

    The finalize decides on the child's pinned record too -- the pull request
    it names -- so that record, read behind the same claim, is held to
    admission. One admission refuses is said locally and left the same way:
    nothing is finalized, closed, relabelled, posted, or torn down for it, and
    the parent neither counts it nor parks over it, since a pull request a
    record nobody can read names is not one anything can say is unmerged.
    """
    with _child_claims.held_child(gh, owner.number, number) as held:
        reread = held and scan.adopt(_read_child_labels(gh, owner, [number]))
        if not reread or not scan.closed_unended(number, _ENDED_LABELS):
            return False
        child_issue = scan.issues[number]
        try:
            reading = _child_claims.admitted_child(owner.number, child_issue, gh.read_pinned_state(child_issue))
        except _child_claims.ChildRefused:
            return False
        if _terminals._finalize_if_pr_merged(gh, spec, child_issue, reading):
            scan.labels[number] = _state._DONE
            return False
        return True


def _park_manually_closed_children(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
    scan: _ChildScan,
) -> bool:
    """Park the parent when a child was closed without reaching a terminal
    label.

    Returns True when parked (caller must return); False otherwise. On the
    way, each closed candidate is retried against the PR-merge finalize
    helper and its `child_labels` entry is flipped to `done` if the merge
    finalized -- so an externally-merged child whose label was never
    advanced past an in-flight stage no longer strands the aggregation.

    A child closed manually (e.g. via the GitHub UI) before reaching
    `in_review` keeps the label it was closed on. Where the closed-issue
    sweep queries that label for a terminal arc, the child's own dispatch --
    in this process or another poller's -- may finalize it at any moment,
    which is why each candidate is read again under its claim before it is
    counted; anywhere else nothing ever will, so without this branch the
    parent would read the stale label, neither the rejected nor the all-done
    branch would fire, and the parent would wait forever for a child that is
    gone. `in_review` is intentionally allowed: a state=closed/label=in_review
    child is the externally-merged transient that the closed-in_review sweep
    finalizes on the next tick, NOT a manual override.
    """
    candidates = [number for number in scan.issues if scan.closed_unended(number, _ENDED_LABELS)]
    manually_closed = [number for number in candidates if _closed_by_hand(gh, spec, issue, scan, number)]
    if not manually_closed:
        return False
    if state.get(_pinned_keys.AWAITING_HUMAN):
        return True
    closed_refs = _state._issue_ref_list(manually_closed)
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} child issue(s) closed without reaching "
        f"`done` or `rejected`: "
        f"{closed_refs}; "
        "decide whether to re-decompose or close.",
        reason="child_manually_closed",
    )
    gh.write_pinned_state(issue, state)
    return True


def _parked_on_children(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    scan: _ChildScan,
) -> bool:
    """Whether a child's disposition ends this parent's tick for a human.

    The two questions in the order they are asked, published apart from the
    scan they are asked of because one caller has something to do on the way
    out: an umbrella parked here is still the owner of whatever its split put
    on the remote, and every disposition that parks it -- a child rejected,
    a child closed by hand -- closed that child, which the reclamation rule
    reads as ended wherever the child is one the split recorded as a
    consumer. So the parent that stops for a human still settles its ledger,
    against the consumers that ledger records rather than the children
    scanned here, and the park itself is unchanged either way.
    """
    if _park_rejected_children(gh, issue, state, scan.labels):
        return True
    return _park_manually_closed_children(gh, spec, issue, state, scan)


def _usable_child_scan(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    children: list,
) -> _ChildScan | None:
    scan = _read_child_labels(gh, issue, children)
    if scan is None:
        return None
    if _parked_on_children(gh, spec, issue, state, scan):
        return None
    return scan
