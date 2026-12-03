# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Issue #7's interrupted fixing replay, with the fix's developer report pinned beside it.

The retry cases (`rewrite_retry_test_support`) seed the attempt; this seeds
the report a held fix carries over it -- written on a given commit, and
optionally VERIFIED on a human's comment on PR #42, which every publication
re-reads before the size gate measures.
"""
from __future__ import annotations

from dataclasses import replace

from orchestrator.github.developer_reports import content_digest
from orchestrator.github.pull_request_reports import ReportLocation
from orchestrator.workflow.engine import report_delivery_state
from orchestrator.workflow.engine.report_records import ReportMode
from tests.git.base_sync import refresh_test_support as base
from tests.support.fakes import FakeComment, FakeUser
from tests.workflow.fixtures import LABEL_FIXING
from tests.workflow.report_values import _recovered_report

# The comment a human posted on PR #42 that the fix's report is verified on.
VERIFIED_COMMENT_ID = 123
VERIFIED_REPORT = "The replay has been reviewed."


def fix_report_on(case, source: str) -> None:
    """Park an interrupted fixing replay with a report written on the given commit."""
    case._fresh(
        label=LABEL_FIXING, pending_auto_base_rebase_rewrite_stage=LABEL_FIXING,
        awaiting_human=True, park_reason="report_undeliverable", last_action_comment_id=1,
    )
    issue = case.gh.get_issue(base.ISSUE)
    state = case.gh.read_pinned_state(issue)
    state.state_data.update(_recovered_report(issue, route=LABEL_FIXING, source_sha=source))
    case.gh.write_pinned_state(issue, state)


def verified_on_the_pr(case, **fields) -> None:
    """Turn the pinned report into one VERIFIED on a human's comment on PR #42, with `fields` set beside it."""
    issue = case.gh.get_issue(base.ISSUE)
    comment = FakeComment(id=VERIFIED_COMMENT_ID, body=VERIFIED_REPORT, user=FakeUser(base.HUMAN_LOGIN))
    case.gh.get_pr(base.PR_NUMBER).issue_comments.append(comment)
    state = case.gh.read_pinned_state(issue)
    report_delivery_state.record_delivered_report(state, replace(
        report_delivery_state.read_delivered_report(state),
        mode=ReportMode.VERIFY, report="",
        location=ReportLocation(base.PR_NUMBER, comment.id), content_revision=content_digest(comment.body),
    ))
    state.state_data.update(fields)
    case.gh.write_pinned_state(issue, state)
