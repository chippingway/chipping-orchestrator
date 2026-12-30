# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Mint the identity of each actual agent process invocation, and read the cycle it binds to.

What the identity names, and why neither a request's fingerprint nor a CLI
session id can stand for a process, are in
`docs/architecture.md#agent-subprocess-agentsrunnerrun_agent`.

Nothing is written here: the charge's own start is the durable record the
ordinal stands on. The count it carries is never refunded -- a restart keeps
it -- which is what orders an issue's invocations across ticks and cycles.
"""
from __future__ import annotations

import secrets

from orchestrator.agents.models import AgentInvocation
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_values as _pinned_values
from orchestrator.workflow.engine import run_ledger_values as _run_ledger_values
from orchestrator.workflow.late_split import keys as _late_keys

# The random half of an identity, in bytes; spelled as twice as many hex digits.
NONCE_BYTES = 8


def cycle_of(state: PinnedState) -> int | None:
    """The workflow cycle a pinned record is on: its late cycle identity, 0 where it names none, None where damaged.

    A restart rewrites the comment in place under a freshly minted cycle, so
    the comment id alone cannot tell the cycle an invocation ran in from the
    one the record has moved on to. Only an absent field is no cycle: a present
    one that is no positive whole number is damage.
    """
    if not state.carries(_late_keys.CYCLE_ID):
        return 0
    return _pinned_values.as_identity(state.get(_late_keys.CYCLE_ID))


def minted(started: PinnedState, issue_number: int) -> AgentInvocation:
    """The identity of the one process started over `started`, the reading its charge was started on.

    The repository is the one that reading was taken under, the comment the
    one the start was written on, and the ordinal the lifetime count its charge
    stands at (`run_ledger_values._runs_used`).
    """
    return AgentInvocation(
        repo=started.repo_slug or "",
        issue=issue_number,
        comment=started.comment_id,
        cycle=cycle_of(started),
        ordinal=_run_ledger_values._runs_used(started),
        nonce=secrets.token_hex(NONCE_BYTES),
    )
