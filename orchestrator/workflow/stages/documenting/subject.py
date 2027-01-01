# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pull-request reference a docs commit's subject is amended to end in.

The amendment is a NEW commit, which is why it comes first: the gate measures
the candidate it is handed, leaves that id as a hold's receipt, and pushes it
by id, and the stamp records it as documented -- amended after any of those,
each would name a commit the branch no longer carries.

It is bound to the commit this pass read, never to HEAD. How HEAD is moved and read back, and
which references a subject keeps, are in
`docs/state-machine.md#_handle_documenting-label-workflowdocumenting` ("`_handle_documenting`").
"""
from __future__ import annotations

import logging
from functools import partial

from orchestrator import config
from orchestrator.git.publication import (
    commits as _publication_commits,
    pr_references as _pr_references,
)
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.workflow.stages.documenting import (
    models as _models,
    parks as _parks,
)

log = logging.getLogger("orchestrator.workflow")


# What a docs commit whose subject could not be given its pull request's
# reference parks as. That commit has not been published by then, so a retry
# that publishes it amends it first like any other.
_SUBJECT_AMEND_FAILED = "subject_amend_failed"

# The byte an editor writing CR LF line endings leaves at the end of a line.
_CARRIAGE_RETURN = "\r"


def _referenced_docs_commit(
    ctx: _models._DocumentingContext, wt, after_sha: str,
) -> str | None:
    """The docs commit to publish, its subject ending in its PR's reference.

    `after_sha` comes back untouched with the switch off -- no message read --
    and wherever the normalization hands its subject back as written.

    Returns None where the issue was parked instead. No failure here may
    fall through to publishing the commit as it stands, which would put a
    subject without the reference on the pull request.
    """
    if not config.PR_REF_IN_SUBJECT:
        return after_sha
    message = _publication_commits._commit_message(wt, after_sha)
    if message is None:
        _park_unreferenced(ctx, "its message could not be read")
        return None
    referenced = _message_with_reference(
        message, int(ctx.pr_number), ctx.issue.number,
    )
    if referenced == message:
        return after_sha
    return _amended_docs_commit(ctx, wt, after_sha, referenced)


def _message_with_reference(
    message: str, pr_number: int, issue_number: int,
) -> str:
    """`message` with its subject normalized, all else as written.

    The ending the subject line was written with goes back too, so a message
    the normalization does not change comes back equal to itself.
    """
    line, separator, rest = message.partition("\n")
    subject = line.removesuffix(_CARRIAGE_RETURN)
    ending = line[len(subject):]
    return "".join((
        _pr_references._subject_with_pr_reference(
            subject, pr_number, issue_number,
        ),
        ending,
        separator,
        rest,
    ))


def _amended_docs_commit(
    ctx: _models._DocumentingContext, wt, after_sha: str, message: str,
) -> str | None:
    """Replace `after_sha` with a commit carrying `message`, or park and return None.

    The replacement's own id is what comes back, because the move onto it is
    what proved HEAD was still `after_sha`. HEAD read back is asked only whether
    it is standing on that id: handing the gate the id HEAD reads instead
    would carry the race the move closed straight to it.

    A checkout not proven the issue's own immediately before the move raises
    `naming.BranchRefused` with nothing amended or parked.
    """
    amended = _publication_commits._amend_commit_message(
        wt, after_sha, message,
        ahead_of_the_move=partial(_worktree_creation._proven_checkout, ctx.spec, ctx.issue.number, wt),
    )
    if not amended.sha:
        log.error(
            "issue=#%s could not give docs commit %s its reference: %s",
            ctx.issue.number, after_sha, amended.error,
        )
        _park_unreferenced(ctx, (
            f"the checkout moved off `{after_sha}` before its replacement "
            "landed, so nothing was amended"
            if amended.moved else "git could not create its replacement"
        ))
        return None
    standing = _verification_probes._head_sha(wt)
    if standing != amended.sha:
        log.error(
            "issue=#%s checkout stands on %s rather than %s, the replacement "
            "of docs commit %s",
            ctx.issue.number, standing or "an unreadable head", amended.sha,
            after_sha,
        )
        _park_unreferenced(
            ctx, f"HEAD did not read back as its replacement `{amended.sha}`",
        )
        return None
    return amended.sha


def _park_unreferenced(
    ctx: _models._DocumentingContext, failure: str,
) -> None:
    """Park a docs commit whose subject could not be given its reference; `failure` says why."""
    _parks._park_documenting(
        ctx,
        f"{config.HITL_MENTIONS} the docs commit's subject could not be given "
        f"this pull request's reference (#{ctx.pr_number}): {failure}. Nothing "
        "was pushed; see orchestrator logs.",
        _SUBJECT_AMEND_FAILED,
    )
