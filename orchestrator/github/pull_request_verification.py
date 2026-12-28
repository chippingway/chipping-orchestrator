# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Finding and posting the verification artifacts on a pull request.

The road is the developer report's own, `pull_request_reports`' `find_once` and
`publish_once`, which state when a post is licensed and why publication stays
idempotent and append-only.

What a retry finds is an artifact, not a body. A comment carrying the
transaction's receipt is this transaction's only when it is ours, reads back
as an artifact in the compact format, and that artifact equals the one asked
for in every member. Nothing compares it with what the writer would post now,
and the writer is not asked for a body until a reading says ABSENT. So a
comment an earlier attempt landed is found as it stands, even where the
writer's body for the same artifact would now differ or would not fit in one
comment.

`reread_verification_artifact` is the reading a caller relying on a settled
artifact takes: this owner's own thread read, scanned for the one comment the
settlement recorded, and answered with the artifact of ours it still is -- our
author and a body that re-renders exactly in the compact format -- or why it
is not. It does not go through the report owner's `reread_report_location`,
which proves a report by the digest of its body: an artifact is ours only as
an exact rendering, and what it is about is read off that rendering rather
than off a digest.

What is separate is the thread request and the post, which are this owner's
own seams: the shared in-memory double answers them for artifacts without
inheriting whatever a case has arranged for reports.

Recording the comment an artifact landed as is not something this owner can
discharge: the ledger of this orchestrator's own comments is pinned state,
which lives above here. A caller publishes through
`workflow/engine/verification_comments.py`, which takes that id off the
reading returned below -- so a post whose response was lost is still recorded
by the retry that finds the comment it landed. The marker in the rendering
says the comment is ours after its id ages out of that ledger; the id says so
after somebody edits the marker away.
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
        Its body is not compared with the one the writer would post now, and
        the writer is not asked here.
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
        another pull request. The body is rendered only once the thread was
        read without it: a comment an earlier attempt landed is recovered by
        the read alone, so a writer that would now render the same artifact
        otherwise, or past what one comment holds, neither rewrites it nor
        posts it again. A body that would not fit is `ArtifactRefusedError`
        there, before the post.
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

        For a reader relying on evidence a settlement recorded at that comment:
        PRESENT, with the artifact, where the comment is on the thread and
        reads back as one of ours, exact in the compact format; ABSENT where the
        thread no longer carries it; CHANGED where it does and it is no
        artifact of ours any more -- edited, or never one. What the artifact
        says it is about is the caller's to compare with what was recorded.
        UNCONFIRMED is a thread, or an author on it, nobody could read. Posts
        nothing.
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
