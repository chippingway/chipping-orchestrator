# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Resume an interrupted auto-rebase in the context its record is read into."""
from __future__ import annotations

from dataclasses import replace

from orchestrator.workflow.auto_rebase import attempt_records as _attempt_records
from orchestrator.workflow.auto_rebase.models import _AutoRebaseContext


def _recovery_context(
    context: _AutoRebaseContext, consumed_comment_id: int | None = None,
) -> _AutoRebaseContext:
    """`context`'s pinned attempt, resumed with the record it left and the reply it re-entered on.

    `consumed_comment_id` is the trusted human reply that released a park this
    refresh left, where one did.
    """
    return replace(
        context,
        recovering=True,
        pending_rewrite=_attempt_records._pending_rewrite(context.state),
        unparking_consumed_max=consumed_comment_id,
    )
