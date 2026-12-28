# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether the refresh may touch a discovered worktree at all, asked in order.

The refresh walks a directory of checkouts knowing nothing about any of them,
so before a rewrite can be considered something has to say which directories
name an issue, whether that issue still reads, and whether anything on it
holds its branch still. Those answers live together because they are one kind
of answer -- a refusal that ends the sync before any rewrite is attempted --
and because the order they are asked in is a property of its own: an
operator's hard-skip comes first, then every record that costs no read of the
checkout, then the read-only conversation stages and the parks they leave
behind, and last the one gate that does pay for a read, so an issue some
cheaper answer already froze never pays for it.

Which records freeze a branch, and what ends each freeze, is the `frozen`
owner's -- a captured developer completion nothing has resolved among them,
which keeps the commit its report is about where the run left it until the
dispatcher's recovery, behind this refresh on every tick, has decided about
it, beside an interrupted attempt's anchor as everywhere else. What is added
here is where in that order each is asked and -- for the two no write ever
ends -- whether the stage that still has to act on the commit holds the
issue.

Every question past the hard-skip reads the pinned record, so the workflow's
refresh admits that record before it asks any of them
(`workflow/engine/base_refresh.py`): one admission refuses reads back empty,
which here would answer as a record that holds nothing, and the refresh
routes no worktree over it at all.
"""
from __future__ import annotations

from pathlib import Path

from github.Issue import Issue

from orchestrator.git.base_sync import frozen as _frozen
from orchestrator.git.base_sync.state import (
    _PENDING_PUSH_SHA,
    log,
)
from orchestrator.github import (
    client as _client,
    labels as _labels,
    pinned_state as _pinned_state,
)
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.state import WorkflowLabel

_READ_ONLY_STAGE_LABELS: tuple[str, ...] = (
    str(WorkflowLabel.QUESTION), str(WorkflowLabel.DISCUSSION),
)

# The stages that still have to ACT on a commit their own records name: the
# size gate under `implementing`, and the adjudication that writes an
# exemption a relabel has not carried out of `decomposing` yet. Past them the
# issue belongs to review, where a pushed branch is kept in step with base by
# the PR-aware sync rather than by holding it still.
_DECIDED_STAGE_LABELS: tuple[str, ...] = (
    str(WorkflowLabel.IMPLEMENTING), str(WorkflowLabel.DECOMPOSING),
)


def _issue_worktree_number(worktree: Path) -> int | None:
    """Return an issue number only for a valid issue worktree directory."""
    if not worktree.is_dir() or not worktree.name.startswith("issue-"):
        return None
    try:
        return int(worktree.name[len("issue-"):])
    except ValueError:
        return None


def _base_sync_issue(
    gh: _client.GitHubClient, issue_number: int,
) -> Issue | None:
    """Return the issue for a worktree, or None when it is not retrievable."""
    try:
        return gh.get_issue(issue_number)
    except Exception:  # noqa: BLE001 - an unretrievable issue is skipped, not raised through
        log.debug(
            "issue=#%d not retrievable; skipping base sync", issue_number,
        )
        return None


def _issue_skips_base_sync(
    issue: Issue,
    issue_number: int,
    state: _pinned_state.PinnedState,
    worktree: Path,
) -> bool:
    """Apply dispatcher hard-skips and the conversation stage gate.

    Neither conversation stage builds anything in its checkout, so the tree
    under one of their labels is something to read rather than work in
    progress: an inspection target an unsafe park left for an operator, and --
    in the discussion stage, which keeps its tree on every exit short of the
    terminal that finishes the issue -- the tree the next round opens on.
    Rebasing `origin/<base>` over either would rewrite the state someone was
    parked to look at.

    The discussion stage does push, once: the plan its humans confirmed, on the
    branch and at the SHA its own check read. That is the sharper reason to
    stand down rather than a reason not to. A rebase between that reading and
    the push would move the branch off the commit that was validated, and the
    same rebase after publication would move it off the tip the PR is open
    against and the record vouches for.

    The label answers that only while the stage still holds the issue, so the
    park is consulted beside it. An operator's relabel takes the label away a
    full tick before the implementing guard reads the recorded round tip and
    rules on the branch, and this refresh runs first in that tick: a rebase in
    the gap moves the tip off the anchor and the guard convicts a branch
    nobody touched. Its refusal then asks for a reset back to that same
    anchor, which only hands the next tick the same rebase to redo. The
    checkout therefore stays frozen until the guard's own write clears the
    park, from which tick on the branch syncs normally again.

    The records that freeze a branch on their own, the two parks that freeze
    one with no record behind them, and the two that freeze only while the
    checkout still stands on the commit they name are all the `frozen`
    owner's; what belongs here is where in the order they are asked, and --
    for the last two -- whether the stage that has to act on that commit still
    has the issue.
    A discussion round or publication left in flight freezes the branch on the
    same terms and without any park at all. Those records are written before
    the thing they describe, so a tick that died mid-round leaves one standing
    with `awaiting_human` false -- and the commit it died holding is on the
    branch. Rebasing over it moves the tip off the anchor its own stage will
    measure it against, and on a PR-backed issue the PR-aware route would push
    that rewrite over a plan PR the publication may already have opened.

    Clearing the park does not end the freeze, because the guard replaces it
    with `read_only_baseline_sha` -- the tip it certified, which the dev run
    is measured against until that run commits something. A rebase would move
    the branch off that SHA while the inherited commits it names are still
    there, and the spawn path would then read them as a dev run whose
    publication was interrupted and push them without an agent ever running.
    The baseline is retired the moment there is committed work to publish, so
    this holds for the ticks the dev spends answering rather than building.

    The accepted commit is asked LAST, because it is the only gate here that
    costs a read of the checkout: an exemption on an issue some cheaper answer
    already froze never pays for it.
    """
    if _hard_skipped(issue, issue_number) or _state_holds_the_branch(
        issue_number, state,
    ):
        return True
    if _in_a_read_only_stage(issue, issue_number, state):
        return True
    return _stands_on_an_unhanded_commit(
        issue, worktree, issue_number, state,
    )


def _hard_skipped(issue: Issue, issue_number: int) -> bool:
    """Whether an operator's control label keeps the refresh off this issue."""
    skip_label = _labels.hard_skip_control_label(issue)
    if skip_label is None:
        return False
    log.debug(
        "issue=#%d has %r; skipping base sync", issue_number, skip_label,
    )
    return True


def _in_a_read_only_stage(
    issue: Issue, issue_number: int, state: _pinned_state.PinnedState,
) -> bool:
    """Whether a conversation stage, or a park one left, holds the tree.

    The park is set aside beside an auto-rebase anchor, for the reason the
    approval leased to one is: the anchor is this refresh's own interrupted
    work, the dispatcher holds every handler that could take the park down
    while it stands, and a park that also froze the recovery out would leave
    neither to move.
    """
    parked = state.get(_pinned_keys.AWAITING_HUMAN) and not state.get(_PENDING_PUSH_SHA)
    park_reason = state.get(_pinned_keys.PARK_REASON) if parked else None
    for stage_label in _READ_ONLY_STAGE_LABELS:
        if _labels.issue_has_workflow_label(issue, stage_label):
            log.debug(
                "issue=#%d has %r label; skipping base sync (read-only stage)",
                issue_number,
                stage_label,
            )
            return True
        if isinstance(park_reason, str) and park_reason.startswith(f"{stage_label}_"):
            log.debug(
                "issue=#%d carries an unconsumed %r park; skipping base sync",
                issue_number,
                park_reason,
            )
            return True
    return False


def _stands_on_an_unhanded_commit(
    issue: Issue,
    worktree: Path,
    issue_number: int,
    state: _pinned_state.PinnedState,
) -> bool:
    """Whether a commit this issue still owes a step holds its branch still.

    The records that name a COMMIT rather than a step are the `frozen`
    owner's, and so is the reading that asks the checkout for one. What
    belongs here is the half that owner cannot ask: whether the stage which
    has to act on the commit still has the issue.

    Neither of those records is ended by a write -- an exemption is never
    cleared at all, and a publication record is overwritten rather than spent
    -- so on their own they take a branch out of the base refresh for the rest
    of its issue's life. Past the handoff that is exactly wrong: the commit is
    on the remote with a pull request over it, and keeping that in step with
    base is the PR-aware sync's own job, which is the only route that can move
    it without stranding the reviewer's SHA. So the freeze lasts as long as
    the stage that reads these records does -- the gate that must not
    re-measure an accepted commit, and the handoff that has to find the pushed
    one where it left it when its relabel did not land -- and ends with the
    label that hands the issue on.
    """
    if not any(
        _labels.issue_has_workflow_label(issue, stage_label)
        for stage_label in _DECIDED_STAGE_LABELS
    ):
        return False
    return _frozen._stands_on_a_decided_commit(worktree, issue_number, state)


def _state_holds_the_branch(
    issue_number: int, state: _pinned_state.PinnedState,
) -> bool:
    """Whether the pinned comment alone holds this branch still.

    The answers that cost no read of the checkout, together because they are
    the same kind of answer: an unspent record some stage wrote before the
    thing it describes, and the two parks that are waiting on this branch's
    own commit. Those are parks rather than records because neither can leave
    one -- a size refusal that came before any commit could be named has none
    to write, and a timeout's watermark names the tip the run started at
    rather than anything it produced -- and a branch rebased under either
    leaves its recovery with nothing it can be answered from.

    Beside an auto-rebase anchor only the late claims hold it. The anchor is
    this refresh's own interrupted work, and the dispatcher keeps every stage
    handler back while it stands -- save, on a label this refresh drives, the
    reconciliation ahead of them,
    which answers those claims and asks the hold again once it has run. A
    generation measured past its ceiling over the anchor's own replay is the
    one claim no reconciliation spends, and the dispatcher hands that replay to
    it ahead of the hold (`workflow/engine/rewrite_takeover.py`), so the
    adjudication is the road left rather than neither side moving. Every
    other record and park here is ended by a handler that hold keeps back, so
    one that froze the recovery out as well would leave neither to move; and
    none of them is holding a branch still against a rebase any more, since
    the anchor says one already ran. The recovery over them pushes the replay
    its record names or puts the branch back on the anchor and asks a human,
    and each is left for the owner that spends it. A recovery that takes the
    anchor down and lets the tick go on is no rebase of that attempt's any
    more, so the coordinator asks this whole selection again, unanchored,
    before the rebase behind it (`workflow/engine/base_rewrite.py`).

    A captured developer completion nothing has resolved holds it beside an
    anchor too, like the late claims, and for their reason: an owner ahead of
    the anchor's hold answers it. The anchor's recovery resets the checkout
    onto the anchor, or pushes a replay over it, whenever it cannot prove the
    attempt -- an unreadable remote is enough -- and either takes the commit
    the captured report is about off the branch before anything decided on
    that capture. So the dispatcher decides the capture first, ahead of the
    anchor's hold (`workflow/engine/completion_recovery.py`), and on its own
    road retires it there as invalidated, since no road may hand a report on
    over a rewrite no recovery has finished; the next refresh then recovers
    the anchor as it always would, and the two never wait on each other. A
    capture waiting through a dependency hold, the `ready` decision, or an
    unlabeled issue is left captured and keeps the branch here; none of those
    labels is one this refresh drives, so the dispatcher's hold answers the
    anchor itself there, by a clear or a park that resets nothing, and the
    stage runs once it is down. A capture nobody can
    read, and an anchor that reads as no commit, are held on both sides until
    a human repairs or removes them, as damage is everywhere. A capture is
    taken only by a handler the anchor's hold keeps back, and a capture holds
    every walk that would pin an anchor, so the two meet only on a record
    somebody edited.
    """
    anchored = bool(state.get(_PENDING_PUSH_SHA))
    held = (
        _frozen._late_claims(state) + _frozen._completion_unresolved(state) if anchored
        else _frozen._held_records(state)
    )
    if held:
        log.debug(
            "issue=#%d holds unspent read-only state (%s); skipping base sync",
            issue_number, ", ".join(held),
        )
        return True
    if not anchored and _frozen._awaits_a_commit_of_its_own(state):
        log.debug(
            "issue=#%d is parked on %r, which is waiting on a commit of this "
            "branch's own; skipping base sync until it is answered",
            issue_number, state.get(_pinned_keys.PARK_REASON),
        )
        return True
    return False
