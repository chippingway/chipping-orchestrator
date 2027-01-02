# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which records hold a per-issue checkout still, and for how long.

Most records here hold until the step that consumes them drops them. An exemption
and a publication record are answered by the checkout instead, and two parks by the
reason they carry. Why presence is no test of an exemption or a publication
record, what each record protects, and what ends its freeze are in
`docs/state-machine.md#base-refresh` ("Base refresh").
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.git.base_sync.state import _PENDING_PUSH_SHA
from orchestrator.git.verification import probes as _probes
from orchestrator.github import pinned_state as _pinned_state
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    completion_state as _completion_state,
    final_docs_keys as _final_docs_keys,
    report_record_keys as _record_keys,
)

log = logging.getLogger("orchestrator.base_sync")

# A key `typed_values/pinned_keys.py` holds is read from there; the rest are
# spelled here, since what this gate pins down is how the refresh reads state
# written by stages it never calls into.
_LATE_READING_KEYS: tuple[str, ...] = (
    "late_cycle_id",
    "late_generation",
    "late_root_issue",
    "late_current_issue",
    "late_candidate_sha",
    "late_base_sha",
    "late_threshold",
    "late_additions",
    "late_phase",
    "late_post_publication",
    "late_source_stage",
    "late_published_pr_number",
    "late_published_sha",
)


# A push is still owed for the approved commit. Why this freeze is also the remedy
# for the park that refuses an unpublishable checkout is in
# `docs/state-machine.md#pinned-state` ("Late generation state").
_LATE_APPROVAL_KEYS: tuple[str, ...] = (
    "late_approved_sha",
    _pinned_keys.LATE_APPROVED_LEASE,
)


_FROZEN_BY_KEYS: tuple[str, ...] = (
    "read_only_baseline_sha",
    "discussion_round_open",
    "discussion_publishing_sha",
)


# The late groups, held whole: any key carrying anything but `null` holds the
# branch, save in the approval `_claimed_by` sets aside. That is the damage guard's
# own test (`late_claims`), and the two have to agree or the freeze covers less than
# the refusal it exists to make reachable -- a count of `0` is what a candidate
# adding nothing really measures to, and a marker reading `false` is what a hand
# edit leaves. A group an edit took the commit out of is held by what is left of it,
# since that guard parks it only at dispatch, behind this refresh.
_LATE_CLAIM_KEYS: tuple[str, ...] = (
    _LATE_READING_KEYS + _LATE_APPROVAL_KEYS
)


# A developer report this issue recorded and has not finished publishing.
_REPORT_IN_FLIGHT_KEYS: tuple[str, ...] = (
    "developer_report_delivery",
    "developer_report_pending",
)


# A docs launch nothing answered for, and a finished pass's receipt. A launch
# whose head could not be read records an empty string, which still names one.
_LAUNCH_IN_FLIGHT_KEYS: tuple[str, ...] = (
    "docs_launched_sha",
    "docs_settled_sha",
)


_PENDING = "pending"


# The terms a squash-on-approval records before it rewrites the branch.
_LATE_COLLAPSE_KEYS: tuple[str, ...] = (
    "late_collapse_head",
    "late_collapse_base_sha",
    "late_collapse_count",
)

# These hold only while the checkout stands on the commit, or cannot
# say where it stands. The labels they hold under are `refresh_selection`'s.
_HEAD_HELD_KEYS: tuple[str, ...] = (
    "late_exempt_sha",
    "implementing_published_sha",
)


# The park a size gate takes on a reading it could not complete. A transport
# miss the gate retries quietly takes no park, and what holds the branch through
# those ticks is the reading group above: each such miss writes the generation it
# was lost over back with its count, candidate included, and its base where the
# remote named one (`late_parks._lost_reading`).
_MEASUREMENT_PARK_REASON = "late_measurement_failed"

# The park an implementer timeout leaves. The PR-aware route stands down on it
# of its own accord, so what this adds is the issue that records no PR number.
_TIMEOUT_PARK_REASON = "agent_timeout"

_PARKED_ON_A_COMMIT: tuple[str, ...] = (
    _MEASUREMENT_PARK_REASON,
    _TIMEOUT_PARK_REASON,
)


def _held_records(state: _pinned_state.PinnedState) -> tuple[str, ...]:
    """The records on this issue that freeze its branch whatever commit its checkout stands on.

    The read-only baseline and the two discussion records hold while they carry
    something true. A report in flight and a docs launch or receipt hold by any
    value but `null`, one their own owners cannot read included, and the late
    groups as `_late_claims` answers for them.

    The collapse group is read one step stricter still -- the key being on the
    comment at all, `null` included -- because the squash's own reader counts
    a member spelled that way as a claim it refuses to resume. Anything this
    refresh rebased there would be a branch that owner then declines to touch.
    """
    held = tuple(key for key in _FROZEN_BY_KEYS if state.get(key))
    held += _late_claims(state)
    held += tuple(
        key for key in _REPORT_IN_FLIGHT_KEYS + _LAUNCH_IN_FLIGHT_KEYS if state.get(key) is not None
    )
    held += _docs_verification_owed(state) + _completion_unresolved(state)
    return held + tuple(
        key for key in _LATE_COLLAPSE_KEYS if key in state.state_data
    )


def _completion_unresolved(state: _pinned_state.PinnedState) -> tuple[str, ...]:
    """The captured completion, where the comment carries one its own reader does not read as resolved; else nothing.

    Read for the key being there at all, as the capture's own state reader
    tells a claim from an absence, and released only by a handed-off or
    retired capture that reader takes whole.
    """
    if _pinned_keys.DEVELOPER_COMPLETION not in state.state_data:
        return ()
    captured = _completion_state.read(state)
    return () if captured is not None and captured.stage != _PENDING else (_pinned_keys.DEVELOPER_COMPLETION,)


def _docs_verification_owed(state: _pinned_state.PinnedState) -> tuple[str, ...]:
    """The completion record, where the transaction it names as its evidence is still owed; else nothing.

    The record names that transaction by its receipt, and the pending
    transaction carries its own: one receipt read on both sides is the
    completion's run still unsettled, and any other road's transaction leaves the
    branch to whatever else holds it.
    """
    # Named by the owners the writers take them from, since a second spelling
    # here could release a branch over a completion whose writer moved the key.
    final = state.get(_pinned_keys.DOCS_FINAL_PROVENANCE)
    pending = state.get(_pinned_keys.VERIFICATION_EVIDENCE_PENDING)
    named = final.get(_final_docs_keys.EVIDENCE) if isinstance(final, dict) else None
    if not (isinstance(named, dict) and isinstance(pending, dict)):
        return ()
    receipt = named.get(_record_keys.RECEIPT)
    owed = receipt is not None and receipt == pending.get(_record_keys.RECEIPT)
    return (_pinned_keys.DOCS_FINAL_PROVENANCE,) if owed else ()


def _late_claims(state: _pinned_state.PinnedState) -> tuple[str, ...]:
    """The late keys `_claimed_by` names that the comment carries anything but `null` under."""
    return tuple(
        key for key in _claimed_by(state) if state.get(key) is not None
    )


def _claimed_by(state: _pinned_state.PinnedState) -> tuple[str, ...]:
    """Which late keys freeze this branch, given what else is pinned beside them.

    Every one of them, except that an approval leased to the anchor still pinned is
    set aside, as the one this refresh's own interrupted push leaves has to be. The
    lease is the whole test, and does not say whose commit the approval names
    (`git/base_sync/transfer_publication._foreign_debt`). The reading group is never
    set aside.
    """
    anchor = state.get(_PENDING_PUSH_SHA)
    if anchor and state.get(_pinned_keys.LATE_APPROVED_LEASE) == anchor:
        return _LATE_READING_KEYS
    return _LATE_CLAIM_KEYS


def _awaits_a_commit_of_its_own(state: _pinned_state.PinnedState) -> bool:
    """Whether a park about this branch's own commit holds it still.

    Read as parks rather than as records, and both halves are asked: a reason
    can remain after the flag beside it is cleared, and alone it must not
    freeze a branch nothing is waiting on.
    """
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    return state.get(_pinned_keys.PARK_REASON) in _PARKED_ON_A_COMMIT


def _stands_on_a_decided_commit(
    worktree: Path, issue_number: int, state: _pinned_state.PinnedState,
) -> bool:
    """Whether a commit already decided about is what this checkout is on.

    Where a record names such a commit, a head that cannot be READ holds the branch
    as well, since nothing then says the checkout is off it. Where none does, the
    head is not asked about, and `refresh_selection` asks this only under the labels
    it names.
    """
    decided = tuple(key for key in _HEAD_HELD_KEYS if state.get(key))
    if not decided:
        return False
    head = _probes._head_sha(worktree)
    if not head:
        log.debug(
            "issue=#%d records %s and its head cannot be read; skipping base "
            "sync rather than rewriting a checkout nobody can ask about",
            issue_number, ", ".join(decided),
        )
        return True
    standing = [key for key in decided if state.get(key) == head]
    if not standing:
        log.debug(
            "issue=#%d records %s and stands on %s, so those cover nothing "
            "here and base sync proceeds",
            issue_number, ", ".join(decided), head,
        )
        return False
    log.debug(
        "issue=#%d stands on %s, which %s names; skipping base sync",
        issue_number, head, ", ".join(standing),
    )
    return True
