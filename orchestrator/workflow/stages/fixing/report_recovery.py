# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A report this issue recorded and never bound, and the round it closes.

Why it is asked ahead of the scan, what hands a round back, and what each reading of the checkout licenses are in
`docs/state-machine.md#_handle_fixing-label-workflowfixing`.
"""
from __future__ import annotations

import logging

from orchestrator import config as _config
from orchestrator.git.verification import (
    probes as _verification_probes,
    status as _worktree_status,
)
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming, paths as _worktree_paths
from orchestrator.workflow.engine import (
    report_commits as _commits,
    report_delivery as _report_delivery,
    report_delivery_state as _delivery_state,
    report_record_state as _record_state,
    report_records as _records,
)
from orchestrator.workflow.stages.fixing import (
    models as _models,
    reporting as _reporting,
    round_marks as _round_marks,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

_UNREADABLE_PARK = (
    "{mentions} this issue records a developer report it still owes its pull "
    "request, and the record cannot be read: a field is missing, or is not the "
    "shape this orchestrator writes. Nothing was published and nothing was "
    "discarded -- the branch, the pull request, and every other record are "
    "exactly as they were. The workflow is held here rather than carried on, "
    "because the input that run consumed rides the same record: read past it, "
    "this issue pays a second developer to answer feedback the first one "
    "already answered and replaces the first report with the second. Repair "
    "the pinned comment -- or clear the `developer_report_delivery` field to "
    "abandon the report -- and the next tick resumes on its own."
)

# What the release of a report no road on this host can publish writes: the
# park's own fields, and the delivery and the transaction it superseded that it
# drops in that same write -- decided on every report record the park is.
_RELEASING = _report_delivery.PARKING.owning(
    _records.DELIVERED_REPORT, _records.PENDING_REPORT,
)

_UNPUBLISHABLE_PARK = (
    "{mentions} this issue recorded a developer report its pull request never "
    "received, and the worktree it was written in cannot say whether the code "
    "it describes got there: the checkout is either no longer on this host or "
    "carrying uncommitted changes, and no road here will publish a report over "
    "a checkout in that state. Nothing was published, because doing it on a "
    "guess would hand a reviewer a description of work that may not be there "
    "-- and that recorded report is RELEASED here rather than left waiting, "
    "since restoring or cleaning the checkout would otherwise be enough on its "
    "own to publish it and send the issue back to review, which is the one "
    "thing this notice is asking a human to decide. The branch, the pull "
    "request, and the debt are untouched: this issue still owes its pull "
    "request a report, and the review stays held until one is there. Clean up "
    "or restore the checkout if you want that commit published, then reply: "
    "the orchestrator resumes the developer, and the report that session "
    "writes is the one that gets published. It needs no new commit to deliver "
    "it."
)


def _answers_a_report_first(ctx: _models._FixingContext) -> bool:
    """What this issue's report obligation owes this stage, before anything scans.

    In order: a hand-back that was WRITTEN and is still owed its relabel, and
    nothing more; a round whose report has SETTLED; and a report still owed and
    never BOUND.

    True is a tick this call ended. Each of the three hands the round back
    or binds a report over the issue's branch and the checkout at its path, so
    where one is owed both are admitted first, reading only: a refusal
    raises `naming.BranchRefused` with nothing bound, posted, or relabelled.
    """
    hand_back = _round_marks._hand_back_left_unlanded(ctx.state)
    if hand_back or ctx.state.get(_state._SETTLED_ROUND) or _delivery_state.carries_delivered_report(ctx.state):
        _naming._resolve_branch_name(ctx.state, ctx.spec, ctx.issue.number)
        _worktree_creation._retained_checkout(ctx.spec, ctx.issue.number, rebasing=True)
    if hand_back:
        ctx.gh.set_workflow_label(ctx.issue, WorkflowLabel.VALIDATING)
        return True
    return (
        _finishes_a_settled_round(ctx)
        or _recovers_an_unbound_delivery(ctx)
    )


def _finishes_a_settled_round(ctx: _models._FixingContext) -> bool:
    """Hand back the round a raised mark says just settled, if it is one.

    False is every round this stage may not end here, and the mark is RETIRED
    on the way out wherever one is standing that `round_marks` cannot place.
    """
    if not ctx.state.get(_state._SETTLED_ROUND):
        return False
    if not _round_marks._places_the_round_in_hand(ctx.state):
        ctx.state.set(_state._SETTLED_ROUND, None)
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return False
    _reporting._hands_the_round_back(ctx)
    return True


def _recovers_an_unbound_delivery(ctx: _models._FixingContext) -> bool:
    """Bind the report this issue recorded and never bound, or release it where no road here can publish it.

    True is a tick this call ended. A record nothing can read parks untouched
    (why it still counts: `report_delivery.owes_a_report`).

    A checkout nobody could READ ends the tick with nothing written. The report
    over a missing one, or one carrying loose work, has its release attempted,
    and the tick carries ON unless that left the tick's state withheld
    (`report_commits`).
    """
    if not _delivery_state.carries_delivered_report(ctx.state):
        return False
    delivered = _delivery_state.read_delivered_report(ctx.state)
    if delivered is None:
        _report_delivery.parks_an_undeliverable_report(
            ctx.gh, ctx.issue, ctx.state,
            _UNREADABLE_PARK.format(mentions=_config.HITL_MENTIONS),
        )
        return True
    published = _published_checkout(ctx)
    if published is None:
        return True
    if not published:
        _releases_an_unpublishable_report(ctx, delivered)
        return ctx.state.withheld
    return _binds_the_recovered_report(ctx, published)


def _binds_the_recovered_report(
    ctx: _models._FixingContext, published: str,
) -> bool:
    """Put the recovered report on its publication; True is a tick ended here.

    The relabel is asked for through the mark, never taken from the settling
    itself, since the record that settles here can be another route's.

    False is a delivery still unbound -- a pull request standing somewhere
    else, say, a thread that has ended, or a comment too full. The record is
    kept for a later tick, and this one carries on to the roads behind it.

    A pull request this poll could not READ ends the tick with nothing written.
    A state the binding or the settlement left withheld (`report_commits`) ends
    it with nothing more written.
    """
    hold = _reporting._holds_an_unpublished_report(ctx, published)
    if hold.unread or ctx.state.withheld:
        return True
    if _delivery_state.carries_delivered_report(ctx.state):
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return False
    if hold.owed:
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
    else:
        _finishes_a_settled_round(ctx)
    return True


def _releases_an_unpublishable_report(
    ctx: _models._FixingContext, delivered,
) -> None:
    """Announce a report no road on this host is going to get out, once.

    Taken where the caller found no checkout, or a tree carrying something. The park's own
    guarded commit (`report_delivery.parks_the_debt`) drops the record and
    applies the pairs it froze, read off `delivered`; the debt stays. The transaction
    it SUPERSEDED goes with it, or the reconciliation would publish text this
    issue has already replaced.

    Which transaction that is, is held to the REVISION rather than to
    presence: a record is numbered above every readable one it supersedes
    (`report_minting.minted_report`), so a transaction at or above this
    delivery's is one this delivery never replaced. A transaction nobody can
    READ is left standing too: the reconciliation parks such a record rather
    than publishing from it.
    """
    commit = _commits.ReportCommit(ctx.gh, ctx.issue, ctx.state)
    staged = commit.staging()
    superseded = _record_state.read_pending_report(staged)
    if (
        superseded is not None
        and superseded.report_revision < delivered.report_revision
    ):
        _record_state.clear_pending_report(staged)
    _delivery_state.clear_delivered_report(staged)
    _report_delivery.parks_the_debt(
        commit, staged,
        _UNPUBLISHABLE_PARK.format(mentions=_config.HITL_MENTIONS),
        delivered.watermarks, parking=_RELEASING,
    )


def _releases_a_round_nothing_can_publish(
    ctx: _models._FixingContext, worktree,
) -> bool:
    """End a live reported round on the terminal park its checkout earns.

    True where the release was attempted. Left to the push tail, a dirty tree
    takes a park of that road's own and KEEPS the record, and the next tick
    posts a SECOND notice for the one condition.

    A status that cannot vouch for the tree is not that refusal and buys
    nothing here, one that named paths included: the road behind this caller
    answers it on its own terms.
    """
    tree = _worktree_status._worktree_status(worktree)
    if not tree.readable or tree.is_clean:
        return False
    delivered = _delivery_state.read_delivered_report(ctx.state)
    if delivered is None:
        return False
    _releases_an_unpublishable_report(ctx, delivered)
    return True


def _published_checkout(ctx: _models._FixingContext) -> str | None:
    """The commit a clean checkout PROVED it is standing on, "", or None.

    "" is no checkout found at the issue's path, or a tree a readable status
    named something in. Both are answers rather than failed readings, and the
    caller attempts the report's release over either.

    None is a reading that proved nothing: a status that cannot vouch for the
    tree, one that named paths included, and a head that would not resolve.
    Neither says anything about the branch, so neither may be spent on -- not on
    a publication, and not on a notice telling a human this issue is stuck.
    """
    worktree = _worktree_paths._worktree_path(ctx.spec, ctx.issue.number)
    if not worktree.exists():
        return ""
    tree = _worktree_status._worktree_status(worktree)
    if not tree.readable:
        log.info(
            "issue=#%d could not read the checkout holding the report it "
            "owes; holding it for a tick that can", ctx.issue.number,
        )
        return None
    if not tree.is_clean:
        return ""
    head = _verification_probes._head_sha(worktree)
    if head:
        return head
    log.info(
        "issue=#%d could not read the head of the checkout holding the report "
        "it owes; holding it for a tick that can", ctx.issue.number,
    )
    return None
