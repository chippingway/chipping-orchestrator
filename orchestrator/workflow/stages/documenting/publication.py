# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a docs pass publishes onto its pull request, and which completion it earns.

The push comes before the verdict is stamped, and a failed one parks instead of
advancing, because a verdict over a commit that never reached the remote would
tell a later tick the docs are published when a human asked to merge would
never see them in the diff. That is also why a `DOCS: NO_CHANGE` verdict over a
recovered commit still routes through the push path rather than the clean one.

What the size gate in front of that push answers and leaves behind is in
`docs/state-machine.md#_handle_documenting-label-workflowdocumenting` ("`_handle_documenting`").
"""
from __future__ import annotations

from orchestrator import config
from orchestrator.workflow.engine import messages as _messages
from orchestrator.workflow.stages.documenting import (
    final_completion as _final_completion,
    models as _models,
    parks as _parks,
    retention as _retention,
    state as _state,
    subject as _subject,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_push as _late_push,
    late_records as _late_records,
)

# What a `DOCS: NO_CHANGE` verdict tells the pull request, with the agent's own
# justification quoted under it where it supplied one.
_NO_CHANGE_NOTICE = (
    ":books: documenting pass: no docs changes required.\n\n{justification}"
)


def _push_docs_and_advance(
    ctx: _models._DocumentingContext,
    wt,
    after_sha: str,
    notice: str,
    entered_head: str = "",
) -> None:
    """Push docs commit(s), and complete the pass into `in_review` over the head that went out.

    On push failure, park with `push_failed` instead of advancing. A held
    candidate completes nothing. `notice` is what the PR is told of a landed
    push; `entered_head` is the head it replaces. Every return finishes the
    tick.
    """
    candidate = _subject._referenced_docs_commit(ctx, wt, after_sha)
    if candidate is None:
        return
    anchored = ctx.state.get(_state._CHECKED_DOCS_SHA)
    if config.PR_REF_IN_SUBJECT:
        # Asked of the switch rather than of the id, since the recovered road
        # anchors no head of its own.
        ctx.state.set(_state._CHECKED_DOCS_SHA, candidate)
    published = _late_push._publishes(
        _late_records._gate(ctx.gh, ctx.spec, ctx.issue, ctx.state, wt),
        ctx.branch,
        _late_gate_models._Entered(
            candidate=candidate,
            head=entered_head,
            spends=_late_gate_models._Spends(fields=(
                (_state._SETTLED_DOCS_SHA, candidate),
                (_state._SETTLED_DOCS_LEASE, _entered_lease(ctx, entered_head)),
            )),
        ),
    )
    if published.held:
        if ctx.state.get(_state._SETTLED_DOCS_SHA) != candidate:
            # No receipt names the candidate, so the pass claims no commit.
            ctx.state.set(_state._CHECKED_DOCS_SHA, anchored)
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return
    if not published.landed:
        _parks._park_documenting(
            ctx,
            f"{config.HITL_MENTIONS} git push failed; see "
            "orchestrator logs.",
            "push_failed",
        )
        return
    _final_completion._completes_published(ctx, candidate, notice)


def _route_documenting_no_change(
    ctx: _models._DocumentingContext,
    wt,
    run: _models._DocumentingRun,
    after_sha: str,
    body: str,
) -> None:
    """Answer a `DOCS: NO_CHANGE` verdict with the publication or completion its head earns.

    A recovered local commit (`ahead > 0`) that the resumed dev added
    nothing to is a publication: it goes to the push, and any verification
    configured targets the head that landed.

    Otherwise a head the docs receipt names is completed as published, and any
    other completes only behind the proof that the approval's evidence still
    answers for it (`retention._retains`), which handles the tick itself where
    it refuses or holds. Every return finishes the tick.
    """
    if run.ahead > 0:
        _push_docs_and_advance(
            ctx, wt, after_sha,
            ":books: documenting pass: pushed recovered docs "
            "commit(s) after no-change confirmation.",
            entered_head=run.entered_head,
        )
        return
    notice = _NO_CHANGE_NOTICE.format(
        justification=_messages._as_blockquote(body.strip()) if body.strip()
        else "",
    ).rstrip()
    if ctx.state.get(_state._SETTLED_DOCS_SHA) == after_sha:
        # The head is a docs commit this approval's pass already published,
        # and the resumed pass found nothing to add to it: it is completed as
        # the publication it is, on its own head.
        _final_completion._completes_published(ctx, after_sha, notice)
        return
    if not _retention._retains(ctx, after_sha):
        return
    _final_completion._completes_unchanged(ctx, after_sha, notice)


def _entered_lease(ctx: _models._DocumentingContext, entered_head: str) -> str:
    """The head the pass whose commit replaces `entered_head` was entered on, which the docs receipt's lease records.

    Ordinarily `entered_head` itself. Where the docs receipt still standing
    names `entered_head` -- this approval's pass published that docs commit and
    is resumed over it -- the pass was entered on the head that receipt's lease
    names; the push itself is still leased against `entered_head`.
    """
    standing = ctx.state.get(_state._SETTLED_DOCS_LEASE)
    if entered_head and ctx.state.get(_state._SETTLED_DOCS_SHA) == entered_head and standing:
        return standing
    return entered_head


def _documenting_commit_notice(recovered: bool) -> str:
    """The `:books:` push notice, distinguishing a recovered commit from a
    fresh docs commit."""
    if recovered:
        return ":books: documenting pass: pushed recovered docs commit(s)."
    return ":books: documenting pass: pushed docs commit."
