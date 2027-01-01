# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The dep-graph walk that decides which children may start next.

A close, a hold on the parent, and a lapse each latch (`_ChildActivation.stopped`): a
licence does not come back inside one walk, so none of the rest is released.

What a child is released on, what holds it alone, what releases none of them, and
what parks the parent are in
`docs/state-machine.md#_handle_blocked-label-workflowblocked`; where the walk asks
the close latch is in `docs/state-machine.md#stage-handlers` ("Closed-owner cleanup
sweep").
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github import GitHubClient, PinnedState, labels as _labels
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import observations as _observations
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.stages.decomposition import (
    child_claims as _child_claims,
    late_child_content as _late_child_content,
    late_publication as _late_publication,
    models as _models,
    parents as _parents,
    replacement_lineage as _replacement_lineage,
    split_seeds as _split_seeds,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

_UNSEEDED_CHILD = (
    "child #{child} would be released without exactly what its split owes it -- its `parent_number` does not "
    "name this issue, its late ancestry is missing or no longer whole, or it carries a snapshot pointer this "
    "split no longer keeps for it (the ref no longer held, or `late_consumers` no longer recording the child). "
    "Released like that, its handler, size gate, or reuse instructions would act on a record nothing vouches "
    "for, so no further child is started while that stands. Repair the child's seed or record it as a consumer "
    "again, or close it."
)


@dataclass
class _ChildActivation:
    gh: GitHubClient
    owner: Issue
    slug: str
    state: PinnedState
    scan: _models._ChildScan
    held: list[_state._HeldChild]
    lineage: _replacement_lineage.ReplacementLineage | None = None
    refusal: str | None = None
    relabeled: bool = False
    stopped: bool = False

    @classmethod
    def start(
        cls,
        gh: GitHubClient,
        spec: _config_models.RepoSpec,
        owner: Issue,
        state: PinnedState,
        scan: _models._ChildScan,
    ) -> _ChildActivation:
        lineage = _release_lineage(spec, owner, state, scan)
        refusal = None if lineage is None else lineage.refusal
        return cls(gh, owner, spec.slug, state, scan, [], lineage, refusal)

    def parent_is_gone(self) -> bool:
        """Whether this walk is stopped, or a poll saw the parent closed, which stops it.

        Nothing is written here: what a close ends on the parent's record is
        not this shared walk's to decide.
        """
        if self.stopped:
            return True
        if not _observations.close_observed(self.slug, self.owner.number):
            return False
        log.warning(
            "repo=%s issue=#%s was observed closed while its children were "
            "being released; releasing none of the rest",
            self.slug, self.owner.number,
        )
        self.stopped = True
        return True

    def licence_lapsed(self) -> bool:
        """Whether this walk is stopped, or stops on the parent's hold or on its publication undone.

        Latched with the close, because re-asking past the first refusal spends
        a request to be told what it already knows. What `_parent_hold` answers
        is said at INFO: an operator's word is no fault, and a read that failed
        is logged there.
        """
        if self.stopped:
            return True
        held = _parent_hold(self.gh, self.owner)
        lapsed = held or _late_publication._release_undone(self.gh, self.owner, self.state)
        if not lapsed:
            return False
        log.log(
            logging.INFO if held else logging.ERROR,
            "repo=%s issue=#%s may release no child: %s",
            self.slug, self.owner.number, lapsed,
        )
        self.stopped = True
        return True

    def entitlement_lapsed(self, child: Issue, number: int, child_state: PinnedState) -> bool:
        """Whether this walk is stopped, or stops on a child its split's lineage does not vouch for.

        Read off `child_state`, the admitted reading taken under the child's
        claim, since any of it may have changed since the split wrote it. A child
        whose record does not link to this parent may not start, nor one
        `ReplacementLineage.repair` refuses or would have to repair, nor one
        `split_seeds.stamp_lapse` refuses.
        On a walk with no lineage (`_release_lineage`) none lapses. A lapse latches,
        and leaves in `refusal` what the parent's park says of it.
        """
        if self.stopped:
            return True
        if self.lineage is None:
            return False
        texts = (getattr(child, "title", None), getattr(child, "body", None))
        seed = self.lineage.repair(
            self.state, self.owner.number, number, child_state, _late_child_content._named_snapshots(*texts),
        )
        refusal = seed.refusal or _split_seeds.stamp_lapse(
            self.gh, self.owner, self.state, child, self.lineage.ancestry,
        )
        linked = _state._links_to(child_state.get(_state._PARENT_NUMBER), self.owner.number)
        if linked and refusal is None and seed == _replacement_lineage.SeedRepair():
            return False
        log.error(
            "repo=%s issue=#%s may release no child: #%s is not as its split's lineage owes it",
            self.slug, self.owner.number, number,
        )
        self.refusal = refusal or _UNSEEDED_CHILD.format(child=number)
        self.stopped = True
        return True

    def releasable_now(self, number: int) -> Issue | None:
        """The child to relabel, as GitHub answers for it right now, where this walk may still release it; or None.

        Every request since the claimed re-read -- the records, an earlier
        sibling's own barriers -- is a window an operator's hold or another
        move can land in, and a child this reading shows moved or held, or that
        will not read, is held alone: its siblings may start all the same.

        The close latch is asked behind the lookups as well as in front of them,
        since each is the kind of window a poll observes a close inside: every
        barrier here belongs immediately in front of
        the effect it licenses, and the cheapest one can afford to be the
        barrier twice.
        """
        if self.parent_is_gone():
            return None
        current = _parents._read_child_labels(self.gh, self.owner, [number])
        if current is None or not current.startable(number):
            log.info(
                "repo=%s issue=#%s holds child #%s: read again ahead of its release, it is no longer open, "
                "`blocked`, and free of a hold",
                self.slug, self.owner.number, number,
            )
            return None
        if self.licence_lapsed() or self.parent_is_gone():
            return None
        return current.issues[number]

    def consider(self, idx: int, child_number) -> int | None:
        """The child at this index, if open, `blocked`, free of a hold, and its dependencies done.

        None otherwise: an open `blocked` one is held, waiting on a dependency
        or on a `paused` or `backlog`, and any other is passed over.
        """
        number = int(child_number)
        if not self.scan.waiting(number):
            return None
        pending = _pending_dependencies(self.state, self.scan, idx)
        if pending or not self.scan.startable(number):
            self.held.append((number, pending))
            return None
        return number

    def release(self, releasable: list[int]) -> None:
        """Relabel `ready` each child still releasable, once every one of them is vouched for.

        Every child of an ordinary split this walk would release is held to its split's
        lineage before the first is relabelled (`_release_lineage` says why a late
        split's own register is not), because the refusal parks the parent
        and a walk that parks is meant to start none of them: one that
        released as it checked would start the children in front of the one
        that lapsed. Each relabel is still licensed on its own, immediately in
        front of it, and made on the child read again there -- see
        `releasable_now`.

        Each is vouched for off a reading taken under its own writer claim, held
        until the walk ends. In that first check a refused claim, a failed read, a
        child no longer startable, or a record admission refuses releases none of
        them, as a lapse does, and parks nothing, since none is one. What
        `releasable_now` meets past it, in front of one relabel, leaves the ones
        already made.
        """
        with _child_claims.held_children(self.gh, self.owner.number, releasable) as claimed:
            current = _parents._read_child_labels(self.gh, self.owner, releasable) if claimed else None
            if current is None or not all(map(current.startable, releasable)):
                self.held.extend((number, []) for number in releasable)
                return
            records = _child_claims.admitted_children(
                self.gh, self.owner.number, {number: current.issues[number] for number in releasable},
            )
            if records is None or any(
                self.entitlement_lapsed(current.issues[number], number, records[number]) for number in releasable
            ):
                self.held.extend((number, []) for number in releasable)
                return
            for number in releasable:
                child = self.releasable_now(number)
                if child is None:
                    self.held.append((number, []))
                else:
                    self.gh.move_workflow_label(child, WorkflowLabel.READY)
                    self.relabeled = True


def _pending_dependencies(state: PinnedState, scan: _models._ChildScan, idx: int) -> list[int]:
    dep_graph = state.get("dep_graph") or {}
    dependencies = dep_graph.get(str(idx), [])
    dep_numbers = [
        int(scan.children[int(dep_idx)])
        for dep_idx in dependencies
        if int(dep_idx) < len(scan.children)
    ]
    return [
        number for number in dep_numbers
        if scan.labels.get(number) != _state._DONE
    ]


def _activate_ready_children(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    scan: _models._ChildScan,
) -> list:
    """Relabel `ready` the `blocked` children this walk may release, and return those it held.

    Pinned state is written where at least one child was relabeled, and with
    the park a refusal takes. The held come back as `[(child_number,
    pending_dep_numbers)]`, none where the parent's lineage refused the walk
    before any child was considered.
    """
    activation = _ChildActivation.start(gh, spec, issue, state, scan)
    if activation.refusal is None:
        found = map(activation.consider, range(len(scan.children)), scan.children)
        activation.release([releasable for releasable in found if releasable is not None])
    # Parked once: a parent already awaiting a human is held, not re-parked.
    if activation.refusal is not None and not state.get(_pinned_keys.AWAITING_HUMAN):
        _replacement_lineage.park_unproved(gh, issue, state, activation.refusal)
    elif activation.relabeled:
        gh.write_pinned_state(issue, state)
    return activation.held


def _activate_created_children(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    children: list[int],
) -> None:
    """Release children a split created this tick, on the scan and parks a later poll takes."""
    scan = _parents._usable_child_scan(gh, spec, issue, state, children)
    if scan is not None:
        _activate_ready_children(gh, spec, issue, state, scan)


def _release_lineage(
    spec: _config_models.RepoSpec, issue: Issue, state: PinnedState, scan: _models._ChildScan,
) -> _replacement_lineage.ReplacementLineage | None:
    """The decision an ordinary split's children here are released on, asked afresh, or None.

    A late split's own register answers None: what licenses releasing those
    children is that split's own, asked by `licence_lapsed`.
    """
    register = _late_state.read_late_generation(state).split_children
    if tuple(int(number) for number in scan.children) == register:
        return None
    return _replacement_lineage.read_replacement_lineage(state, issue, spec)


def _parent_hold(gh: GitHubClient, owner: Issue) -> str:
    """What holds the parent's releases as GitHub answers for it now: its `paused` or `backlog`, or no answer; or "".

    A parent nobody could fetch holds them too, until a walk can say the hold
    is off.
    """
    try:
        current = gh.get_issue(owner.number)
    except Exception:
        log.exception("issue=#%s could not be read for a hold ahead of a release; releasing nothing", owner.number)
        return "the parent could not be read for a hold"
    hold = _labels.hard_skip_control_label(current)
    return "" if hold is None else f"the parent carries {str(hold)!r}"


def _log_held_children(
    issue: Issue, parent_kind: str, children: list, child_labels: dict,
    held: list,
) -> None:
    """Surface which children a walk held under a parent and the unfinished
    dependencies it found gating each -- none for one held on anything else --
    so an operator can see at a glance why a decomposed parent is not advancing.

    Logged rather than parked, since a child waiting on its siblings is no
    fault: they run while the parent waits, which is what drives the tree to
    completion. Logged only when something is held to keep a healthy parent
    from spamming the tick log.
    """
    if not held:
        return
    done_count = sum(
        1 for lbl in child_labels.values() if lbl == _state._DONE
    )
    summary = "; ".join(
        f"#{cn} waits on {_state._issue_ref_list(pending)}" for cn, pending in held
    )
    log.info(
        "issue=#%s %s parent: %d/%d children done, %d held: %s",
        issue.number, parent_kind, done_count, len(children), len(held),
        summary,
    )
