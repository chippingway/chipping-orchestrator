# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a landed base rewrite's finish says about it on the pull request, and the once-only post of that notice.

What is said depends on whose push put the remote where it stands. The tick
that published its own rebase reports how far the pull request was behind the
base and the head it now stands on, and a recovery the head it pushed. A head
this tick sent nothing for -- one a recovery observed, or a publication refused
because the remote already stood on it, whichever road reached it -- is
reported as already published. Both recovery notices say so where the base has
advanced past that head since, in which case another rebase comes first. The
texts are the ones live pull requests already carry, and `_found` recognizes an
announcement by how every road's opens and names the head.

`announces` posts a landing's notice only where the conversation does not already
carry it, since the mark that says it was made lands only behind it. How a lost
notice or event is recovered is in `docs/state-machine.md#pinned-state` ("The
verification-evidence transaction", under base-rewrite evidence, handed off).
`failure` only words the notice of a failed verification, which
`rewrite_finish_failures` records and posts.
"""
from __future__ import annotations

import logging

from orchestrator.git.verification.models import VerifyResult
from orchestrator.github import comments as _github_comments
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    comments as _comments,
    messages as _messages,
    rewrite_finish_events as _filing,
    verify_failure_notices as _verify_failures,
)
from orchestrator.workflow.engine.rewrite_finish_models import FinishOutcome, FinishRoad, LandedFinish
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# How much of a commit id a notice names.
_SHORT_SHA = 8

# How every road's announcement of a landing opens.
_ANNOUNCES = ":mag:"


def announces(finish: LandedFinish, staged: PinnedState) -> FinishOutcome | None:
    """Say `finish`'s landing once -- its notice, then its `base_rebased` event; None to land the checkpoint.

    The notice's comment is recorded on `staged`, the state the announcement
    write is made from, by its id: the one found on the conversation, or this
    tick's own post's, unless that came back with none
    (`comments._post_pr_comment`). HELD, with nothing filed, where the
    conversation would not read, or where the post raised and the
    conversation read again does not show it; the event's outcome otherwise.
    """
    readable, found = _found(finish)
    if readable and found is None:
        try:
            _comments._post_pr_comment(finish.gh, finish.pr_number, staged, notice(finish))
        except Exception:
            log.exception(
                "issue=#%s could not post the notice of its landed base rewrite to PR #%s",
                finish.issue.number, finish.pr_number,
            )
            found = _found(finish)[1]
            if found is None:
                return FinishOutcome.HELD
            _comments._track_orchestrator_comment(staged, found)
        return _filing.files(finish, staged)
    if not readable:
        return FinishOutcome.HELD
    _comments._track_orchestrator_comment(staged, found)
    log.info(
        "issue=#%d finds the notice of its landed base rewrite of %.8s already on PR #%d; not posting it again",
        finish.issue.number, finish.head, finish.pr_number,
    )
    return _filing.files(finish, staged)


def notice(finish: LandedFinish) -> str:
    """The pull-request notice `finish`'s landing is announced with."""
    if finish.pushed and finish.road is FinishRoad.PUBLICATION:
        return _published(finish)
    short_head = finish.head[:_SHORT_SHA]
    if finish.pushed:
        said = (
            f":mag: Recovered an interrupted auto-rebase for PR #{finish.pr_number}; "
            f"pushed the recovered head `{short_head}`."
        )
        current = f"{said} Routing `{finish.label}` -> `{WorkflowLabel.VALIDATING}`."
    else:
        said = (
            f":mag: Recovered an interrupted auto-rebase for PR #{finish.pr_number}; "
            f"the new head `{short_head}` was already published before the orchestrator restart."
        )
        current = (
            f"{said} Routing `{finish.label}` -> `{WorkflowLabel.VALIDATING}` "
            "so the reviewer re-runs against the rewritten branch."
        )
    if not finish.behind:
        return current
    return (
        f"{said} Base advanced again by {finish.behind} commit(s) since the interrupted "
        f"rebase; rebasing once more before routing to `{WorkflowLabel.VALIDATING}`."
    )


def failure(finish: LandedFinish, run: VerifyResult) -> str:
    """The pull-request notice of the configured verification `finish`'s landed head failed.

    The output is quoted as the runner left it, already redacted and cut
    (`git/verification/output._truncate_verify_output`).
    """
    short_head = finish.head[:_SHORT_SHA]
    said = (
        ":x: The configured verification failed on the rebased head "
        f"`{short_head}`: {_verify_failures._verify_failure_detail(run)}. Nothing is recorded "
        f"as verification evidence for it; routing to `{WorkflowLabel.VALIDATING}`, where the "
        "fresh reviewer runs the verification itself."
    )
    output = (run.output or "").rstrip()
    if not output:
        return said
    return f"{said}\n\n_Verify output (tail):_\n\n{_messages._as_blockquote(output)}"


def _found(finish: LandedFinish) -> tuple[bool, int | None]:
    """Whether `finish`'s pull-request conversation read, and the id of a comment of ours announcing its head on it.

    An announcement is a comment of this orchestrator's -- its author held to
    this deployment (`github.comments.authored_by_us`) -- opening as every
    road's notice opens and naming the landed head as every road's notice names
    it, whichever road's wording it carries.
    """
    gh = finish.gh
    try:
        thread = gh.pr_conversation_thread(gh.get_pr(finish.pr_number))
    except Exception:
        log.exception(
            "issue=#%d could not read PR #%d for an announcement of its landed base rewrite of %.8s",
            finish.issue.number, finish.pr_number, finish.head,
        )
        return False, None
    short_head = finish.head[:_SHORT_SHA]
    named = f"`{short_head}`"
    announced = (
        posted.id for posted in thread
        if (posted.body or "").startswith(_ANNOUNCES) and named in posted.body
        and _github_comments.authored_by_us(posted, bot_login=gh.bot_login)
    )
    return True, next(announced, None)


def _published(finish: LandedFinish) -> str:
    """The notice of a rebase this tick published itself, worded as routed to review."""
    spec = finish.spec
    short_head = finish.head[:_SHORT_SHA]
    return (
        f":mag: PR was {finish.lag} commit(s) behind `{spec.remote_name}/{spec.base_branch}`; "
        "orchestrator auto-rebased the branch and re-pushed it. "
        f"Routing `{finish.label}` -> `{WorkflowLabel.VALIDATING}` so the reviewer re-runs "
        f"against the new head (`{short_head}`)."
    )
