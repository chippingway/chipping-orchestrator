# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Verification-artifact requests for the in-memory GitHub client.

The policy is the real client's, inherited: which reading licenses a post,
what a request that raised is answered with, that an artifact goes only onto
the pull request it names, and that nothing is ever edited. What this supplies
is the two requests, answered from the pull requests the client holds. The post
is the report service's own append, reached under this owner's name, so a case
that replaces one kind's post leaves the other's alone.

The ways GitHub leaves them unanswered are the ones already named per pull
request on `report_failures`, because there is one conversation behind both:
a thread nobody can read is unreadable for an artifact exactly as it is for a
report, and a case that refuses one refuses the other.
"""
from __future__ import annotations

from orchestrator.github.pull_request_verification import GitHubPullRequestVerification
from tests.support.github.models import FakeComment
from tests.support.github.pull_request_models import FakePR
from tests.support.github.report_service import _PullReportService

# What an unanswered read raises. The real client catches whatever a request
# raises, so the double need not spell PyGithub's exceptions to be answered alike.
_READ_REFUSED = "GitHub did not answer the read"


class _PullVerificationService(GitHubPullRequestVerification):
    """Answer verification-artifact requests from the pull requests this client holds."""

    def _verification_thread(self, pr: FakePR) -> list[FakeComment]:
        if pr.number in self.report_failures.unreadable:
            raise RuntimeError(_READ_REFUSED)
        return list(pr.issue_comments)

    def _post_verification_artifact(self, pr: FakePR, body: str) -> FakeComment:
        return self._append_evidence_comment(pr, body)


class _PullEvidenceService(_PullReportService, _PullVerificationService):
    """The two append-only evidence surfaces one pull request carries.

    Grouped here rather than at the composition root because the artifact
    requests are answered out of the failures the report service names, and
    posted through its append: one conversation, one way GitHub leaves its
    requests unanswered.
    """
