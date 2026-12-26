# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Where the pull request a verdict was measured against has to be standing.

The deepest question a settled `single` asks, and the only one about a HEAD
rather than about which pull request the issue should carry. It is asked on the
published road alone: a candidate nothing had published has no head to be
compared against, and the search that finds its pull request belongs to the
reconciliation above.

Which heads qualify, and the records that vouch for this settlement's own
push having landed before a crash, are in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`
("An authorized settlement publishes, then continues at the stage it came
from").

The refusal is owned here as well. Every reconciliation that could not confirm
what it read ends in the same park -- publishing on the strength of a reading
nobody could confirm is the one thing all of this exists to prevent -- and it
sits with the deepest check rather than with the road above it, so the
dependency between the two runs one way.
"""
from __future__ import annotations

import logging

from orchestrator.typed_values import pinned_formats as _formats
from orchestrator.workflow.late_split.models import LateFailure
from orchestrator.workflow.stages.decomposition import (
    late_outcome as _late_outcome,
    late_park_state as _late_park_state,
    late_parks as _late_parks,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.implementing import (
    late_approval_reading as _late_approval_reading,
    late_publication_state as _late_publication_state,
)

log = logging.getLogger("orchestrator.workflow")

_MOVED_PUBLICATION_PARK = (
    "this issue's committed candidate was adjudicated as one coherent change "
    "against pull request #{number} standing at `{frozen}`, and it is "
    "standing at `{moved}` now. Something pushed to it during the "
    "adjudication, so what the verdict was taken over is not what the branch "
    "would come to -- and it was not handed on for publication. Reconcile the "
    "branch with what landed, then commit again so the candidate is measured "
    "afresh."
)


def _reconciled_head(
    context: _LateContext, observed: str | None, number: int,
) -> bool:
    """Prove the pull request is standing somewhere this verdict may act on.

    Two heads qualify and everything else is external movement. The frozen one
    is the ordinary answer: nothing has touched the pull request since the
    reading, and the push this verdict earns is still owed.

    The other is the ACCEPTED CANDIDATE where the RECORD says this road put
    it there, and it is this settlement's own push having already landed.
    """
    head = _formats.as_hex(observed, _formats.COMMIT_LENGTHS)
    if head and head == _this_settlements_own_push(context):
        log.info(
            "issue=#%d finds PR #%d already standing on the accepted "
            "candidate %s; finishing the settlement its push interrupted",
            context.issue.number, number, head,
        )
        context.already_published = True
    elif head != context.generation.publication.published_sha:
        return _moved_publication(context, number, head)
    return True


def _this_settlements_own_push(context: _LateContext) -> str:
    """The accepted candidate where a record vouches for its push, or "".

    Vouched for by the approval, or by the publication receipt read with the
    head this verdict was measured over and the pull request it was frozen on.
    """
    candidate = context.generation.candidate_sha
    vouched = (
        _late_approval_reading._approved_commit(context.state),
        _late_publication_state._publication_from(
            context.state,
            context.generation.publication.published_sha,
            context.generation.publication.published_pr_number,
        ),
    )
    return candidate if candidate and candidate in vouched else ""


def _moved_publication(
    context: _LateContext, number: int, head: str,
) -> bool:
    """Refuse a verdict whose pull request somebody else has moved."""
    frozen = context.generation.publication.published_sha
    log.error(
        "issue=#%d was adjudicated against PR #%d standing at %s and it "
        "stands at %s now; refusing to publish against a publication "
        "that moved",
        context.issue.number, number, frozen, head or "an unreadable head",
    )
    return _unreconciled(
        context,
        _MOVED_PUBLICATION_PARK.format(
            number=number,
            frozen=frozen,
            moved=head or "an unreadable head",
        ),
    )


def _unreconciled(context: _LateContext, message: str) -> bool:
    """Park rather than publish against a pull request nobody could confirm."""
    _late_outcome._emit_failure(context, LateFailure.PR_RECONCILE_FAILED)
    _late_parks._park(
        context, message, reason=_late_park_state.PARK_PR_UNRECONCILED,
    )
    return False
