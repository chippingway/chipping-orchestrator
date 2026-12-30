# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""An idempotent supersession notice and the pull-request close it must precede."""
from __future__ import annotations

import logging

from github.PullRequest import PullRequest

from orchestrator.github import pull_request_reads as _pr_reads
from orchestrator.github.comments import carries_own_marker

log = logging.getLogger("orchestrator.github")



class GitHubPullRequestRetirement:
    """GitHubClient operations for retiring a superseded pull request."""

    def supersede_pr(
        self,
        pr: PullRequest,
        *,
        notice: str,
        marker: str,
        carries_marker: bool | None = None,
    ) -> bool:
        """Say once on a pull request that it is superseded, and close it.

        The notice goes first, so a pull request this closes says why on its
        thread.

        Without `carries_marker` the thread is searched, and the notice is posted
        only where no comment of OURS carries `marker`, which the caller scopes
        to the one episode it belongs to (`carries_own_marker`). A pull request
        that is not open gets no close.

        `carries_marker` is taken as that search's answer, and the thread is not
        read: a caller that just proved this pull request's state and head hands
        it over so that the search does not stand between its proof and the write
        (`docs/workflow.md#the-size-gate-and-the-late-adjudication`, "What a
        cleared split actually does").

        False is an attempt that raised, and the caller can retry the whole of it.
        Every exception out of the attempt is caught rather than only GitHub's,
        because a lazy pull request raises from an attribute read as readily as
        from the write, and a supersession that could not be made must hand the
        tick back rather than end it. The number the failure is logged under is
        read outside that boundary, so an error GitHub gives it leaves here.
        """
        try:
            self._supersede(pr, notice, marker, carries_marker)
        except Exception:
            log.warning(
                "could not supersede PR #%s", getattr(pr, "number", "?"),
                exc_info=True,
            )
            return False
        return True

    def _supersede(
        self,
        pr: PullRequest,
        notice: str,
        marker: str,
        carries_marker: bool | None,
    ) -> None:
        """Post the notice unless its marker is answered as carried, then close an open pull request."""
        if carries_marker is None:
            carries_marker = self._pr_carries_marker(pr, marker)
        if not carries_marker:
            pr.create_issue_comment(notice)
        if _pr_reads.pr_state(pr) == _pr_reads._ISSUE_STATE_OPEN:
            pr.edit(state=_pr_reads._ISSUE_STATE_CLOSED)

    def _pr_carries_marker(self, pr: PullRequest, marker: str) -> bool:
        """Whether a comment of OURS on this pull request carries `marker`."""
        return carries_own_marker(
            pr.get_issue_comments(),
            marker,
            bot_login=self.bot_login,
        )
