# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A finished docs pass completed straight into `in_review`, its final head recorded apart with how it is verified.

Neither completion -- of a pass that published a docs commit
(`_completes_published`), or of one that changed nothing
(`_completes_unchanged`) -- is a review: the approval, its evidence claim, its
report, and `review_round` stay as they stand.

How the final head is verified and recorded, and which answers park, hold, or hand a pass on
with its stamp alone, are in
`docs/state-machine.md#_handle_documenting-label-workflowdocumenting` ("`_handle_documenting`").
"""
from __future__ import annotations

import logging
from types import MappingProxyType

from orchestrator import config
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_formats as _formats, pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    final_docs_records as _final_docs,
    guards as _guards,
    report_commits as _commits,
    verify_failure_notices as _verify_failures,
)
from orchestrator.workflow.stages.documenting import (
    final_verification as _final_verification,
    handoff as _handoff,
    models as _models,
    parks as _parks,
    retention as _retention,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

_ROUTE = _final_verification.FinalRoute

# The verdict a pass that published a docs commit is stamped with.
_UPDATED = "updated"

# The completion of a pass that published a docs commit, recording how its
# head is verified.
_PUBLISHED = _handoff._COMPLETION.owning(*_final_verification.OWNED).deciding_on(
    *_final_verification.VERIFIED.decided_on,
)

# `retention.UNCHANGED`, recording the evidence that proof read as the one it rests on.
_UNCHANGED = _retention.UNCHANGED.owning(*_final_verification.OWNED)

# What a published pass held short of its completion lands: nothing of its
# own, only what the tick staged, decided on what the completion would be.
_HELD = _commits.ReportWrite(owned=frozenset(), decided_on=_PUBLISHED.decided_on)

# The reason a park over a docs commit whose run passed and binds nothing is
# filed under, beside those the approval gate files a failed run under.
_UNRECORDED_RUN = "verify_unrecorded"

_FAILED_RUN_PARKS = frozenset((*_verify_failures._VERIFY_STATUS_TO_REASON.values(), _UNRECORDED_RUN))

_UNRECORDED_RUN_FAILURE = (
    "the configured verification commands passed on it, but their run could not be recorded as this "
    "orchestrator's evidence of it -- its output does not fit a verification artifact -- so the pull request "
    "is not handed off to in_review."
)

# What the pull request is told of a published docs commit's verification.
_VERIFIED_NOTICE = (
    "{notice}\n\nThe docs commit `{commit}` {verified}. The approved review and its developer report stand as "
    "they were written, and the pull request goes on to `in_review`."
)

_FAILED_RUN_NOTICE = (
    "{mentions} the docs commit `{commit}` is on this pull request, and {failure}\n\n"
    "Reply with exactly `/orchestrator continue` to resume the docs pass over this commit; whatever it leaves is "
    "verified again before anything is offered for merge."
)

_VERIFIED = MappingProxyType({
    _final_docs.FinalVerification.EXECUTED: (
        "passed the configured verification commands, run on it by this orchestrator"
    ),
    _final_docs.FinalVerification.UNCONFIGURED: (
        "ran no verification, since no `VERIFY_COMMANDS` are configured"
    ),
})


def _completes_published(ctx: _models._DocumentingContext, checked_sha: str, notice: str) -> None:
    """Complete the published docs commit `checked_sha` into `in_review`, park, or hold, as its verification answers.

    `notice` is what the pull request is told about the publication; a
    verification the completion records is said beneath it. The head the pass
    was entered on is the docs receipt's lease (`_entry_head`); a receipt with
    none readable refuses the whole completion, the record left for a human to
    repair. Every return finishes the tick.
    """
    entry_head = _entry_head(ctx, checked_sha)
    if not entry_head:
        return
    outcome = _final_verification.verifies_final_head(ctx, entry_head, checked_sha)
    if _guards._paused_during_agent_run(ctx.gh, ctx.issue):
        # What the tick still holds staged is dropped unwritten.
        ctx.state.withheld = True
        return
    unrecorded_run = outcome.route is _ROUTE.UNBOUND and outcome.run is not None
    if outcome.route is _ROUTE.FAILED or unrecorded_run:
        _parks_the_run(ctx, checked_sha, outcome)
        return
    if outcome.route not in {_ROUTE.RECORDED, _ROUTE.UNBOUND}:
        _holds(ctx, checked_sha, outcome.route)
        return
    write = _PUBLISHED
    if outcome.final is None:
        write = _handoff._COMPLETION
        log.warning(
            "issue=#%d nothing a final-documentation completion could follow or rest on is recorded for the docs "
            "commit %s; handing it to `%s` on its stamp alone", ctx.issue.number, checked_sha, WorkflowLabel.IN_REVIEW,
        )
    else:
        notice = _VERIFIED_NOTICE.format(
            notice=notice, commit=checked_sha, verified=_VERIFIED[outcome.final.verification],
        )
    _handoff._stamp_docs_verdict(ctx.state, checked_sha, _UPDATED)
    _handoff._completes(ctx, write, notice, WorkflowLabel.IN_REVIEW)


def _completes_unchanged(ctx: _models._DocumentingContext, checked_sha: str, notice: str) -> None:
    """Record the completion of a pass that changed nothing at `checked_sha`, and hand it to `in_review`.

    Asked only behind the proof that the evidence the approval rests on still
    answers for `checked_sha` (`retention._retains`), so that evidence is
    what the completion names, retained as it stands. A completion the comment
    has no room for holds through the proof's own checkpoint; one with nothing
    to follow or rest on hands off on the stamp alone.
    """
    outcome = _final_verification.verifies_final_head(ctx, checked_sha, checked_sha)
    if outcome.route is _ROUTE.UNRECORDED:
        _retention._holds(ctx, checked_sha, "the pinned comment has no room for the final-documentation completion")
        return
    write = _retention.UNCHANGED if outcome.final is None else _UNCHANGED
    _handoff._hand_off_to_in_review(ctx, checked_sha, notice, write)


def _entry_head(ctx: _models._DocumentingContext, checked_sha: str) -> str | None:
    """The head the pass that published `checked_sha` was entered on, or None with the tick withheld.

    None for a receipt naming another commit, and for one with no whole commit
    id beside it: neither says which head the pass was entered on, and nothing
    is read off anything else in its place.
    """
    state = ctx.state
    lease = _formats.as_hex(state.get(_state._SETTLED_DOCS_LEASE), _formats.COMMIT_LENGTHS)
    if state.get(_state._SETTLED_DOCS_SHA) == checked_sha and lease:
        return lease
    state.withheld = True
    log.error(
        "issue=#%d the docs receipt for %s carries no readable `%s`, so the head the pass was entered on is "
        "unknown; holding its completion with the record left as it stands for a human to repair",
        ctx.issue.number, checked_sha, _state._SETTLED_DOCS_LEASE,
    )
    return None


def _parks_the_run(
    ctx: _models._DocumentingContext, checked_sha: str, outcome: _final_verification.FinalOutcome,
) -> None:
    """Park a docs commit whose run of the configured commands did not pass, or passed and binds nothing.

    A failed run is worded as the approval's own verify gate words one
    (`engine/verify_failure_notices._verify_failure_park`), under the reason it
    would carry. The receipt and its lease stay, so the commit is still the
    pass's to complete. Writes pinned state.
    """
    reason, message = _UNRECORDED_RUN, _UNRECORDED_RUN_FAILURE
    if outcome.route is _ROUTE.FAILED:
        reason, message = _verify_failures._verify_failure_park(outcome.run)
    _parks._park_documenting(ctx, _FAILED_RUN_NOTICE.format(
        mentions=config.HITL_MENTIONS, commit=checked_sha, failure=message,
    ), reason)


def _reruns_the_pass(state: PinnedState) -> bool:
    """Whether the issue is parked over a docs commit its own run did not pass or record."""
    parked = bool(state.get(_pinned_keys.AWAITING_HUMAN))
    return parked and state.get(_pinned_keys.PARK_REASON) in _FAILED_RUN_PARKS


def _holds(ctx: _models._DocumentingContext, checked_sha: str, route: _final_verification.FinalRoute) -> None:
    """Hold the completion of `checked_sha` for `route`, checkpointing only what the tick staged."""
    log.info(
        "issue=#%d holds the completion of its docs commit %s: verifying it came to %s; announcing and "
        "relabelling nothing, and leaving the receipt for the next tick", ctx.issue.number, checked_sha, route.value,
    )
    commit = _commits.ReportCommit(ctx.gh, ctx.issue, ctx.state)
    _handoff._stops(ctx, commit.lands(ctx.state, _HELD), "relabelling")
