# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a park that emits for itself reports beside its reason.

This owner keeps the `park_awaiting_human` records of the question park and the
two checkout refusals the same shape as those of the shared funnel in
`workflow/engine/guards.py`, screened through that funnel's own allow-list. Why
those parks emit for themselves, and what each record carries, are in
`docs/observability.md#audit-event-log-event_log_path`.

No reported field is any part of what the agent wrote.
"""
from __future__ import annotations

from typing import Any

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import guards as _guards

_DEVELOPER_ROLE = "developer"


def _correlated_fields(
    state: PinnedState, parked: _guards._ParkedRun, **extra: Any,
) -> dict[str, Any]:
    """The bounded payload one of these parks reports beside its reason.

    `exit_code` is the code the backend normalized the result to, not
    necessarily what the subprocess returned: an Antigravity failure whose CLI
    exited 0 reports 1 here.

    A `None` here is a field with nothing to report; both sinks drop it.
    """
    return _guards._screened_correlation({
        "route": parked.route,
        "agent_role": _DEVELOPER_ROLE,
        "session_id": parked.agent_result.session_id,
        "exit_code": parked.agent_result.exit_code,
        "conflict_round": parked.conflict_round,
        "retry_count": _guards._safe_int(state.get(_pinned_keys.RETRY_COUNT)),
        "pr_number": _guards._safe_int(state.get(_pinned_keys.PR_NUMBER)),
        **extra,
    })
