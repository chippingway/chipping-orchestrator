# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a tick that died mid-split left behind, and what the next one may do.

Respawning the decomposer is the one thing recovery must never do. A crashed
split has already opened real GitHub issues, and a second manifest would not
reproduce the first, so the children it creates land beside the orphans rather
than instead of them. Every path here therefore ends in finalize or park, and
the two persistent markers `split` writes are what tells them apart:
`expected_children_count` goes down before the first child is created, and
`children` grows after each one is.

Nothing here asks a manifest's rules again: the manifest is not kept, and
every child in it was held to them -- its `depends_on` list stated -- before
the first marker went down. The `dep_graph` the split wrote beside those
markers is the dependency reading its children were created under, and the
parent's walk releases them by it once this finalizes.

Those same two markers are written by the late split transaction, which owns
them for as long as its generation is live -- so a live generation stops this
recovery outright rather than finalizing a split that has not finished
snapshotting, superseding, or recording what the remote is owed. The tick ends
having changed nothing, which is what leaves the transaction free to resume
from its own durable facts.

Equal counts mean the loop finished and only its finalize was lost, so the
parent finalizes to whatever the manifest asked for, posting first the summary
the split owes (`split_summary`) -- quoting the rationale the split recorded
beside its markers, which is the only account of the split left once no
decomposer may run, and the one the split's own summary quotes. Fewer mean
the loop stopped short: the one child a crash can leave created and
unrecorded is adopted by its receipt (`split_receipts`), and anything short
of that parks, since the manifest that declared the rest is not kept to
create them from. Markers with no whole count among them -- `children` with
none beside it, or a count that is no integer -- are neither: no split this
build makes leaves them, so they park before any child is adopted, repaired,
or summarized, keeping every recorded child as it stands.

Finalizing repairs every recorded child first, against the lineage the
parent's record proves (`ReplacementLineage.repair`): a missing parent link
or ancestry is seeded -- a child started without its ancestry would be read
by its size gate as a fresh root at depth 0 -- a lost consumer slot is
restored ahead of the seed, and the seeding write lifts the park the missing
seed earned. It writes no drift baseline: the split's seed hashed one off the
create's answer, which no recovery holds, so a baseline that seed landed is
kept as it stands, and a child seeded here without one -- an adopted one
included -- is finalized with it missing rather than given one hashed off
whatever its body says by now. A lineage no longer proved, or a child this
split cannot recognize as its own (see `split_repair`), parks instead of
finalizing, which keeps every child of that split unstarted.

Each child is repaired under its own writer claim or not at all: one another
poller on this host is writing stops the recovery there without a park, and
the next tick resumes it. So does a child whose own pinned record, read under
that claim, admission refuses: nothing is written to it, the refusal is said
only in the log, and no summary or finalize is published past it, since what
it needs is a human disposing of that record rather than a reply to a park of
this split's. That is also how a split that met such a child at its seed is
completed: it creates and records every child, leaves that one unseeded, and
stops short of its summary, its finalize, and its first release. This recovery
seeds that child and makes the first two once that poller lets go, or once a
record admission takes is back on it, and the parent's next dependency walk
the release. A child adopted by its receipt is recorded on the parent alone
and seeded here like any other, so one whose record admission refuses stays
recorded and unwritten.

A split parked awaiting a human is that human's, and this recovery holds it --
save one no reading shows a child of: nothing recorded, a whole count, and no
issue this orchestrator's account opened since the parent that could be this
split's, by its author rather than by a receipt a human may have rewritten. A
reply answering that park is let through to the resume it is owed
(`_release_an_empty_split`), and the split's markers go with it.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import guards as _guards
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.stages.decomposition import (
    child_claims as _child_claims,
    drift as _drift,
    late_relabel as _late_relabel,
    replacement_lineage as _replacement_lineage,
    split_receipts as _split_receipts,
    split_repair as _split_repair,
    split_summary as _split_summary,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

# The marker every body carries, so the walk for one answers every issue this
# orchestrator's account opened -- by author, the one thing about an issue no
# edit removes -- or, on a client with no login of its own, every issue.
_EVERY_BODY = ""


def _park_incomplete_decomposition(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    expected,
    adoption: _split_receipts.Adoption,
) -> None:
    stranded = "" if adoption.stranded is None else f"; {adoption.stranded}"
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} decomposition crashed mid-way: "
        f"{len(adoption.children)} of {expected} children recorded{stranded} "
        "(an orphan child issue may exist on GitHub if the crash landed "
        "between `create_child_issue` returning and the parent state write "
        "of a split whose children carry no receipt); manual intervention "
        "needed (close any partial children and re-decompose, or finish "
        "creating the missing ones).",
        reason="decomposition_crash",
    )
    gh.write_pinned_state(issue, state)


def _parked_uncounted(gh: GitHubClient, issue: Issue, state: PinnedState, expected, children) -> bool:
    """Park a split whose markers carry no whole count to read its register against; whether it did.

    Every split this build makes, ordinary or late, puts the count down before
    its first create, so a register standing without one -- or beside a count
    that is no integer -- cannot say whether its loop finished. Finalizing
    would hand the parent on over a split that may be short, and repairing
    would seed children nothing proves complete, so neither happens: the
    recorded children stay recorded and untouched for a human to dispose of.
    """
    if _pinned_values.whole_number(expected):
        return False
    recorded = _state._issue_ref_list(children) if isinstance(children, list) and children else "none"
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} decomposition's split record carries no whole "
        f"`expected_children_count` (children recorded: {recorded}), so nothing "
        "says whether the split finished; manual intervention needed (close "
        "any partial children and re-decompose, or record the count the split "
        "was made with).",
        reason="decomposition_crash",
    )
    gh.write_pinned_state(issue, state)
    return True


def _repair_recovered_child(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    child_number,
    lineage: _replacement_lineage.ReplacementLineage,
) -> bool:
    """Repair one recorded child under its own writer claim, or stop the recovery.

    The claim is taken in front of the read the repair decides on and held
    through its write, because both are the child's record. A child another poller on this host
    is writing is not one this tick may repair, and not one it may finalize
    past either -- so the recovery stops where it stands, parking nothing,
    and the next tick's recovery asks again. A child whose record admission
    refuses stops it the same way (`child_claims.ChildRefused`). The children
    repaired before it carry exactly what they were owed.
    """
    try:
        with _child_claims.held_child(gh, issue.number, child_number) as held:
            if not held:
                return False
            refusal = _split_repair._seed_orphan_child_state(gh, issue, state, child_number, lineage)
    except _child_claims.ChildRefused:
        return False
    except Exception:
        log.exception(
            "issue=#%s could not repair orphan child #%s during "
            "decomposition recovery", issue.number, child_number,
        )
        _guards._park_awaiting_human(
            gh, issue, state,
            f"{config.HITL_MENTIONS} could not repair child #{child_number} "
            "during decomposition recovery (seed `parent_number`, and any "
            "late lineage it inherits, on its pinned state); manual "
            "intervention needed (check orchestrator logs).",
            reason="child_seed_failed",
        )
        gh.write_pinned_state(issue, state)
        return False
    if refusal is not None:
        _replacement_lineage.park_unproved(gh, issue, state, refusal)
        return False
    return True


def _repair_recovered_children(
    gh: GitHubClient, spec: config.RepoSpec, issue: Issue, state: PinnedState, children: list,
) -> bool:
    """Repair every recorded child, or park where their lineage is unproved.

    The lineage is asked before any child is touched, because a repair that
    seeded some children and then refused the rest would leave a split half
    one lineage and half none -- and the park that refusal takes is what keeps
    all of them from being finalized into the walk that starts them. A child
    whose own ancestry is refused stops the walk the same way; the children
    seeded before it carry exactly what they were owed either way.
    """
    lineage = _replacement_lineage.read_replacement_lineage(state, issue, spec)
    if lineage.refusal is not None:
        _replacement_lineage.park_unproved(gh, issue, state, lineage.refusal)
        return False
    return all(
        _repair_recovered_child(gh, issue, state, child_number, lineage)
        for child_number in children
    )


def _markers_not_ours(issue: Issue, state: PinnedState) -> bool:
    """Whether these split markers belong to another owner's decision.

    Two owners can hold them. A human holds them once the issue is parked
    awaiting one: it is stopped either way, and there is nothing for a
    recovery to add. The late split transaction holds them for as long as its
    generation is live, because it writes the same two markers and resumes
    from its own durable facts -- finalizing on its behalf would hand a parent
    on before its snapshot, its supersession, or what the remote is owed had
    been settled.
    """
    if _late_relabel._adjudication_is_live(
        _late_state.read_late_generation(state),
    ):
        log.info(
            "issue=#%s carries a live oversized candidate; leaving its split "
            "markers to the late transaction that wrote them",
            issue.number,
        )
        return True
    return bool(state.get(_pinned_keys.AWAITING_HUMAN))


def _release_an_empty_split(gh: GitHubClient, issue: Issue, state: PinnedState) -> None:
    """Forget a split nothing says created a child, so a reply to the park it took reaches the decomposer.

    Asked only by a parked tick about to resume its session on a reply. The
    hold below (`_markers_not_ours`) leaves a parked split to its human
    because a decomposer run beside a created child would split again over
    it, and a create that raised may still have opened one. So the split is
    released only where every reading that could show a child shows none: no
    child recorded, a whole expected count, an attempt this build mints, no
    live late generation, and no issue this orchestrator's account opened
    since the parent that could be this split's -- every one it opened above
    the parent carries a whole receipt, and none carries any trace of this
    split's, wherever in its body. A receipt is text a human may rewrite or
    add to, so an issue of ours carrying none, or carrying this split's
    anywhere -- under another appended after it included -- keeps the hold; a
    client that cannot say which issues are ours
    counts every issue as ours, which keeps it too wherever anyone else has
    opened one since. That is evidence of absence rather than proof: an issue
    opened and then deleted, or transferred away, is in no reading at all. In
    memory only: the resumed run's own writes land the release, and a run
    held before any of them asks again.
    """
    attempt = state.get(_state._SPLIT_ATTEMPT)
    counted = (
        not state.get(_state._CHILDREN)
        and _pinned_values.whole_number(state.get(_pinned_keys.EXPECTED_CHILDREN_COUNT))
    )
    minted = isinstance(attempt, str) and _split_receipts._ATTEMPT.fullmatch(attempt) is not None
    if not (counted and minted) or _late_relabel._adjudication_is_live(_late_state.read_late_generation(state)):
        return
    this_split = f"{_split_receipts._RECEIPT}issue={issue.number}:attempt={attempt}:"
    bodies = [
        seen.body or ""
        for seen in gh.find_issues_carrying(_EVERY_BODY) if seen.number > issue.number
    ]
    if all(_split_receipts.final_receipt(body) and this_split not in body for body in bodies):
        log.info(
            "issue=#%s its parked split shows no child anywhere; releasing it to the reply that answers the park",
            issue.number,
        )
        _drift._drop_split(state)


def _recover_stale_manifest(
    gh: GitHubClient, spec: config.RepoSpec, issue: Issue, state: PinnedState
) -> bool:
    """Half-finished decomposition recovery / stale manifest cleanup.

    Returns True when a recovery path took over and the caller must
    return; False when no manifest markers are present and the caller
    should proceed to spawn the decomposer.

    Two persistent markers signal a prior tick crashed mid-split:
      * `expected_children_count` is written BEFORE any child is created,
        so a SIGKILL after `create_child_issue` returns but before the
        parent records the new child number leaves the parent with this
        marker AND one child fewer recorded than exist on GitHub.
        Re-running the decomposer here would emit a different manifest and
        create duplicate children alongside the orphan, so the orphan is
        found by the receipt naming this split's attempt and that slice,
        and recorded.
      * `children` is written incrementally after each successful create +
        parent-state flush. Its presence covers a crash after at least one
        child was recorded.
    Either marker present without the parent label having flipped to
    `blocked` means we cannot safely respawn the decomposer. Branch by
    whether the recorded count matches expectations once any orphan is
    adopted: equal -> finalize to `blocked`; less, or an orphan that may not
    be adopted -> park awaiting human. Markers with no whole count among
    them park too (`_parked_uncounted`), before any child is touched.
    """
    expected_raw = state.get(_pinned_keys.EXPECTED_CHILDREN_COUNT)
    children_recorded = state.get(_state._CHILDREN) or []
    if expected_raw is None and not children_recorded:
        return False
    if _markers_not_ours(issue, state) or _parked_uncounted(gh, issue, state, expected_raw, children_recorded):
        return True
    if len(children_recorded) < expected_raw:
        adoption = _split_receipts.adopt_unrecorded(gh, spec, issue, state, children_recorded)
        if adoption.stranded is not None or len(adoption.children) < expected_raw:
            _park_incomplete_decomposition(gh, issue, state, expected_raw, adoption)
            return True
        children_recorded = adoption.children
    # Before finalizing to `blocked`, repair any child whose pinned
    # state was never seeded -- one a claimed split left to this recovery
    # because another poller held it, or one a crash left. A SIGKILL between
    # the parent's incremental `children` write and the child-state write at
    # the LAST child satisfies `len(children) == expected_children_count`
    # but leaves that child orphaned: no `parent_number`, no late
    # ancestry, and likely already parked with `awaiting_human=True` by a
    # prior `_handle_blocked` tick that saw it as "unattributed blocked".
    # Without repair, the parent's later walk flips the orphan to
    # `ready`, but `_handle_implementing` reads the stale park and
    # sits waiting for a human reply that never comes -- and a size gate
    # that did reach it would mint it a fresh lineage at depth 0.
    if not _repair_recovered_children(gh, spec, issue, state, children_recorded):
        return True
    # The summary the split never posted -- one that left a held child to
    # this recovery deferred it on purpose, and a crash may have cut it off
    # -- goes out ahead of the label flip, as the split's own finalize posts
    # it, and only where the thread carries no receipt for this attempt.
    finalize_label = _split_summary.recovered(gh, issue, state, children_recorded)
    gh.set_workflow_label(issue, finalize_label)
    gh.write_pinned_state(issue, state)
    return True
