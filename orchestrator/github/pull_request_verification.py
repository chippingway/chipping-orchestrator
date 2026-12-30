# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Finding and posting the verification artifacts on a pull request.

Both go through `pull_request_reports`, over a thread request and a post of this
owner's own. The transaction an artifact is published by is in
`docs/state-machine.md#pinned-state` ("The verification-evidence transaction").

What a retry finds is an artifact, not a body: a comment of ours under the
transaction's receipt that reads back as an artifact equal to the one asked for
in every member, even where the writer's body for the same artifact would now
differ or not fit in one comment.
"""
from __future__ import annotations

import logging
from collections.abc import Iterable
from functools import partial
from typing import Any

from github.IssueComment import IssueComment
from github.PullRequest import PullRequest

from orchestrator.github import pull_request_evidence as _pr_evidence, verification_artifacts as _artifacts
from orchestrator.github.pull_request_reports import ReportLookup, ReportPresence, find_once, publish_once

log = logging.getLogger("orchestrator.github")


class GitHubPullRequestVerification:
    """GitHubClient operations for the verification artifacts a pull request carries."""

    def find_verification_artifact(
        self, pr: PullRequest, artifact: _artifacts.VerificationArtifact,
    ) -> ReportLookup:
        """Whether `artifact` is already on this pull request's conversation, as `find_once` answers.

        PRESENT needs a comment of ours that reads back, in the compact format,
        as an artifact equal to this one: the whole identity, every command with
        its status and transcript, and so the evidence digest taken over them.
        """
        return find_once(
            pr,
            _pr_evidence.artifact_comment(artifact, bot_login=self.bot_login),
            read=self._verification_thread,
        )

    def publish_verification_artifact(
        self, pr: PullRequest, artifact: _artifacts.VerificationArtifact,
    ) -> ReportLookup:
        """Post `artifact` onto this pull request once, as `publish_once` does.

        `ArtifactRefusedError` before any request when the artifact names
        another pull request, and before the post when the reading says ABSENT
        and its body would not fit in one comment.
        """
        return publish_once(
            pr,
            _pr_evidence.artifact_comment(artifact, bot_login=self.bot_login),
            read=self._verification_thread,
            render=partial(_artifacts.render_verification_artifact, artifact),
            post=self._post_verification_artifact,
        )

    def reread_verification_artifact(
        self, pr: PullRequest, comment_id: int,
    ) -> tuple[ReportPresence, _artifacts.VerificationArtifact | None]:
        """The artifact of ours one comment on this pull request carries NOW.

        PRESENT, with the artifact, where the comment is on the thread and
        reads back as one of ours, exact in the compact format; ABSENT where the
        thread no longer carries it; CHANGED where it does and it is no
        artifact of ours any more -- edited, or never one. What the artifact
        says it is about is the caller's to compare with what was recorded.
        UNCONFIRMED is a thread, or an author on it, nobody could read.
        `reread_report_location` would not do, since it proves a digest of the
        body and an artifact is ours only as an exact rendering.
        """
        bot_login = self.bot_login
        try:
            found, artifact = _artifact_at(
                self._verification_thread(pr), comment_id, bot_login=bot_login,
            )
        except Exception:
            log.warning(
                "could not re-read comment %s on PR #%s for a verification artifact",
                comment_id, getattr(pr, "number", None), exc_info=True,
            )
            return ReportPresence.UNCONFIRMED, None
        if found is None:
            return ReportPresence.ABSENT, None
        if artifact is None:
            return ReportPresence.CHANGED, None
        return ReportPresence.PRESENT, artifact

    def _verification_thread(self, pr: PullRequest) -> list[IssueComment]:
        """Every conversation comment on one pull request, read in full."""
        return list(pr.get_issue_comments())

    def _post_verification_artifact(
        self, pr: PullRequest, body: str,
    ) -> IssueComment:
        """Append one conversation comment to one pull request."""
        return pr.create_issue_comment(body)


def _artifact_at(
    thread: Iterable[Any], comment_id: int, *, bot_login: str | None,
) -> tuple[Any, _artifacts.VerificationArtifact | None]:
    """The comment `comment_id` names on one read thread, and the artifact it is.

    `(None, None)` where the thread carries no such comment, and the comment
    with None where it is no artifact of ours. The ids and the author are lazy
    reads, so the caller holds this under its boundary.
    """
    found = next((posted for posted in thread if posted.id == comment_id), None)
    if found is None:
        return None, None
    return found, _artifacts.verification_artifact_from_comment(found, bot_login=bot_login)
