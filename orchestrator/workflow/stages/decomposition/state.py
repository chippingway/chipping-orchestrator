# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pinned-state keys this stage's owners share, and how it names children.

Several owners in the package key the same durable fields, so they are spelled
here: a typo in `_CHILDREN` is a parent that forgets its children, and that
does not surface until an issue is already stuck. What they record is in
`docs/state-machine.md#pinned-state` ("Pinned state", "Late generation state").

The shared keys this stage reads and writes too, the park flags among them, are
in `typed_values/pinned_keys`.
"""
from __future__ import annotations

from typing import Any

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_values as _pinned_values
from orchestrator.workflow.stages.decomposition import late_result_payloads as _late_result_payloads

_CHILDREN = "children"

_UMBRELLA = "umbrella"

_SPLIT_LEDGER_SEALED = "split_ledger_sealed"

_UMBRELLA_RESOLVED_AT = "umbrella_resolved_at"

_PARENT_NUMBER = "parent_number"

_SPLIT_ATTEMPT = "split_attempt"

_SPLIT_RATIONALE = "split_rationale"

_CREATED_AT = "created_at"

_READY_REROUTE = "ready_reroute"

_DONE = "done"

_DECOMPOSER_AGENT = "decomposer_agent"

_DECOMPOSER_SESSION_ID = "decomposer_session_id"

_DECOMPOSER_CORRECTION = "decomposer_correction"

_DECOMPOSER_CORRECTION_NOTICE = "decomposer_correction_notice"

_HeldChild = tuple[int, list[int]]


def _ledger_is_sealed(sealed: Any, cycle_id: int) -> bool:
    """Whether a recorded seal is this cycle's own final register.

    A seal naming another cycle is a fact about a split this one never ran, and
    a value no attempt could have written -- a bare flag, a number that is not
    an identity -- names no cycle at all and is read as no seal, which proves
    nothing rather than releasing the ref.
    """
    if not _pinned_values.whole_number(sealed) or sealed <= 0:
        return False
    return sealed == cycle_id


def _names_an_issue(linked: Any) -> bool:
    """Whether a recorded `parent_number` is an issue number at all.

    Only one proves parentage: JSON carries `41.0` and `true` as values
    Python compares equal to 41 and 1, and neither is one any writer here
    produced, so each names no parent at all.
    """
    return _pinned_values.whole_number(linked) and linked > 0


def _links_to(linked: Any, parent: int) -> bool:
    """Whether a recorded `parent_number` is exactly `parent`'s issue number."""
    return _names_an_issue(linked) and linked == parent


def _split_rationale_text(raw: Any) -> str | None:
    """The text a split's rationale field carries, or None where it carries none a reader can use.

    Stripped, and cut to the bound and marker a late
    record keeps a decomposer's rationale at, since it sits in the pinned
    comment every stage shares and a write past that comment's size would
    refuse the split it explains.
    """
    if not isinstance(raw, str) or not raw.strip():
        return None
    return _late_result_payloads._bounded_rationale(raw.strip())


def _recorded_split_rationale(state: PinnedState) -> str | None:
    """The rationale this parent's latest split recorded, or None where it recorded none a reader can use."""
    return _split_rationale_text(state.get(_SPLIT_RATIONALE))


def _issue_ref_list(numbers: list) -> str:
    """Render issue/child numbers as a `#a, #b` comma-joined reference list."""
    return ", ".join(f"#{number}" for number in numbers)
