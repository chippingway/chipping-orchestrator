# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The publication a late generation was entered ON, seeded for a settlement.

A verdict taken past the first push is a claim about one pull request standing
on one head, and both are recorded on the generation rather than looked up. So
a test about that side seeds the pair together: the record carrying the whole
publication group, and the pull request it names.
"""
from __future__ import annotations

from dataclasses import replace

from orchestrator.github.developer_reports import content_digest
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.late_split.publication import PublicationContext
from tests.support.fakes import (
    FakeComment,
    FakeGitHubClient,
    FakePR,
    FakePRRef,
    FakePRRepo,
    FakeUser,
)
from tests.workflow.report_values import _recovered_report
from tests.workflow.stages.decomposition.late_test_support import (
    PUBLISHED_BRANCH,
    PUBLISHED_HEAD_SHA,
    PUBLISHED_PR_NUMBER,
    PUBLISHED_SOURCE_STAGE,
    late_generation,
)

# The PR comment a verified fix report is read from.
_VERIFIED_COMMENT_ID = 47_945


def published_generation(
    *, stage: str = PUBLISHED_SOURCE_STAGE, replay_sha: str = "", **overrides,
) -> LateGeneration:
    """The same oversized generation, entered on a pull request that exists.

    `replay_sha` is the auto-rebase replay the generation took over, where a
    case says it took one over.
    """
    entered = PublicationContext.enter(
        stage=stage,
        pr_number=PUBLISHED_PR_NUMBER,
        published_sha=PUBLISHED_HEAD_SHA,
    )
    return late_generation(**{
        **overrides,
        "publication": replace(entered, replay_sha=replay_sha),
    })


def seed_published_pr(
    github: FakeGitHubClient,
    *,
    head: str = PUBLISHED_HEAD_SHA,
    pr_state: str = "open",
    head_branch: str = PUBLISHED_BRANCH,
    head_repo: str = "",
) -> FakePR:
    """Add the pull request a post-publication verdict is measured against.

    Open on the branch this issue's own publication pushes, which is the only
    pairing a tick can produce: the handoff that opened it records the number
    and the branch together. `head_branch` moves it off that branch, which is
    the one shape where the pinned comment's own two fields disagree, and
    `head_repo` moves it into somebody else's copy of this repository, which is
    the shape that agrees on both while naming a publication nothing here made.
    """
    published = FakePR(
        number=PUBLISHED_PR_NUMBER,
        head_branch=head_branch,
        head=FakePRRef(sha=head, repo=FakePRRepo(full_name=head_repo)),
        state=pr_state,
    )
    github.add_pr(published)
    return published


def restore_fix_report(github: FakeGitHubClient, issue, source: str) -> None:
    """Restore the report of the accepted fix while keeping its recorded size decision."""
    state = github.read_pinned_state(issue)
    state.state_data.update(_recovered_report(issue, route="workflow:fixing", source_sha=source))
    state.set("developer_report_unreported_work", False)
    github.write_pinned_state(issue, state)


def verify_fix_report(github: FakeGitHubClient, issue, pull_request: FakePR, source: str) -> FakeComment:
    """Restore the accepted fix's report as one VERIFIED on a comment the issue's author wrote on `pull_request`."""
    comment = FakeComment(id=_VERIFIED_COMMENT_ID, body="Report on the fix.", user=FakeUser(issue.user.login))
    pull_request.issue_comments.append(comment)
    restore_fix_report(github, issue, source)
    state = github.read_pinned_state(issue)
    report = state.get("developer_report_delivery")
    report.pop("report")
    report.update(
        mode="verify", location_pr=pull_request.number, location_comment=comment.id,
        content=content_digest(comment.body),
    )
    state.set("developer_report_delivery", report)
    github.write_pinned_state(issue, state)
    return comment
