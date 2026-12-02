# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The report a handed change request's developer may have left work for.

A change request handed to its developer is the one durable obligation that
launch leaves until the round records what the run did -- its report, or the
park that holds the commit for one. When the process dies before that write,
the request is all that says a commit on the branch is the reviewer's fix,
and the recovery that finds the launch may have run retires it
(`review_resume`). Retired alone, nothing on the comment holds that commit
any more: the fixing stage's no-feedback bounce would publish it with no
report and spend the round on it, and a relabel to `workflow:validating`
would publish it the same way.

So the debt that fix owes -- the commit undescribed, its report owed
(`fix_timeout.record_discovered_work`) -- is committed first, over the
comment read afresh, and the retirement waits on it. The publication gate
then holds the commit for its developer's report on every label, and the
reply that answers the hold resumes the developer on the work already there
rather than running one to find it again.
"""
from __future__ import annotations

from orchestrator.workflow.stages.validating import (
    fix_timeout as _fix_timeout,
    models as _models,
    stranded as _stranded,
)


def keeps_the_work(context: _models._RequestedChanges) -> bool:
    """Record the report debt of a commit the request's developer may have left; whether its retirement may go on.

    The branch is placed against its pull request first. A commit it carries
    that the pull request has not got -- stranded, or on a branch that
    diverged from a remote that moved past it too -- is recorded as
    undescribed work owing its report, once: a debt already on the comment is
    not written again. A branch proved in sync, or only behind a remote that
    moved past it, carries nothing the pull request has not got and owes no
    report here, and the stage's own road answers it. A reading that did not
    return, or a debt that did not land, keeps the request for a later tick,
    nothing retired.
    """
    branch = _stranded.branch_position(context.spec, context.wt, context.state, context.issue)
    if branch.unread:
        return False
    return not branch.unpublished or _fix_timeout.record_discovered_work(
        context.gh, context.issue, context.state, "", branch.unpublished,
    )
