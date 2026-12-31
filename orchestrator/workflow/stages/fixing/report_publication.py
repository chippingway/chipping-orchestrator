# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The one fresh reading of the pull request a fixing report is about.

Read AFRESH rather than off the copy the preflight fetched, because that copy
can predate a developer's whole run: a push, a merge, a close and a description
edit in those minutes are each invisible in it.

What says the publication is the one a report is about is in
`docs/state-machine.md#pinned-state` ("The developer-report transaction").
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from orchestrator.git.worktrees import naming as _naming
from orchestrator.github import pull_request_reads as _pr_reads
from orchestrator.workflow.engine import report_locations as _report_locations
from orchestrator.workflow.stages.fixing import models as _models
from orchestrator.workflow.stages.implementing import dev_pr as _dev_pr

log = logging.getLogger("orchestrator.workflow")

# The one pull request state a report may be published onto. A merged or
# closed thread keeps the head it had, so nothing else this reading compares
# would notice that the publication it is about is over.
_PR_OPEN = "open"


@dataclass(frozen=True)
class _Standing:
    """What one fresh reading of this issue's pull request established.

    `pull_request` is the object the reading was taken ON, and its presence is
    the whole of what says the reading PROVED: this is the publication the
    record is about, it is open, it is on this repository's own branch, and it
    is standing on the commit the caller proved. It travels rather than being
    fetched again, so what a caller refuses on and what it writes to are one
    reading.

    `describes_the_issue` rides with it because it is a reading of the same
    object under the same boundary: whether the description still closes this
    issue and carries the attribution line (`dev_pr._dev_pr_attribution`).

    `unread` is the one refusal a caller may not act on. Every other answer
    here is a reading this call TOOK -- a thread that ended, a branch that
    disagrees, a fork, a head that moved. A request that failed says nothing
    about the branch, the description or the head.
    """

    pull_request: Any = None
    describes_the_issue: bool = True
    unread: bool = False


def _stands_on(ctx: _models._FixingContext, commit: str) -> _Standing:
    """Read this issue's pull request afresh and hold it to `commit`.

    One boundary around the whole reading: a caller is owed the same answer on
    any of it failing. The branch the head is held to is resolved ahead of that
    boundary, because a record naming no branch live work may use is no failed
    read: its `naming.BranchRefused` goes to the dispatcher rather than holding
    here as an unread request.
    """
    branch = _naming._resolve_branch_name(ctx.state, ctx.spec, ctx.issue.number)
    try:
        return _identified(ctx, ctx.gh.get_pr(ctx.pr.number), commit, branch)
    except Exception:
        log.exception(
            "issue=#%d could not read PR #%s to say whether it is the "
            "publication this round's report is about and standing on %s; "
            "holding everything where it stands for a tick that can",
            ctx.issue.number, getattr(ctx.pr, "number", None), commit,
        )
        return _Standing(unread=True)


def _identified(
    ctx: _models._FixingContext, published: Any, commit: str, branch: str,
) -> _Standing:
    """Prove the object that came back is the publication in hand.

    Refuses where any one fact `_Standing.pull_request` stands for is missing.
    """
    state = _pr_reads.pr_state(published)
    head = getattr(published, "head", None)
    standing = getattr(head, "sha", None)
    own_branch = getattr(head, "ref", None) == branch
    own_repo = ctx.gh.is_own_repository(
        getattr(getattr(head, "repo", None), "full_name", None),
    )
    if state != _PR_OPEN or standing != commit or not (own_branch and own_repo):
        log.warning(
            "issue=#%d proved its developer report on commit %s and PR #%s is "
            "%s, standing on %s, on this repository's own branch: %s; holding "
            "the report rather than publishing it onto a publication it is "
            "not about",
            ctx.issue.number, commit, getattr(published, "number", None),
            state, standing or "a head nothing could read",
            own_branch and own_repo,
        )
        return _Standing()
    return _Standing(
        pull_request=published,
        describes_the_issue=_report_locations.describes_the_issue(
            published, ctx.issue.number,
            _dev_pr._dev_pr_attribution(ctx.state), ctx.gh.repo_slug,
        ),
    )
