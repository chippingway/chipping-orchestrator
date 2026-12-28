# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What tells one comment of evidence apart on a pull request's conversation.

A developer report and a verification artifact are each a comment posted at
most once, under a receipt naming its transaction. `EvidenceComment` is what
the search for either one needs, and the two kinds differ only in what is
filled in here: how a refusal and a log line name them, which exception refuses
them, and what a comment of ours has to read as to be the one that landed. The
search and the post themselves are `pull_request_reports`' `find_once` and
`publish_once`.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import partial
from operator import attrgetter
from typing import Any

from orchestrator.github import (
    comments as _comments,
    developer_reports as _reports,
    verification_artifacts as _artifacts,
    verification_evidence as _evidence,
)


@dataclass(frozen=True)
class EvidenceComment:
    """One comment of evidence, as a thread is searched for it.

    A claimant is a comment of ours carrying `receipt_scope`, and the landed
    one is the first claimant that `reads_as` turns into what `expected`
    answers. `refused` is the exception that keeps this evidence off a pull
    request it does not name.

    `expected` is asked once per thread read, whether or not anything on the
    thread claims the receipt. It may raise, and then the thread answers
    nothing: evidence that cannot be spelled is not known to be absent.
    """

    kind: str
    revision: int
    pr_number: int
    receipt_scope: str
    bot_login: str | None
    refused: type[Exception]
    expected: Callable[[], Any]
    reads_as: Callable[[Any], Any]

    @property
    def named(self) -> str:
        """How a log line names this evidence."""
        return f"{self.kind} revision {self.revision}"

    def on_thread(self, thread: Iterable[Any]) -> tuple[list[Any], Any | None]:
        """Every claimant one read thread carries, and the landed one or None.

        Against a `bot_login`, the author of every comment carrying the receipt
        is read before any claimant is matched, so a read that raises leaves
        here even beside a comment that did land. With no login no author is
        read, and the receipt alone makes a claimant.
        """
        expected = self.expected()
        claimants = [
            posted for posted in thread
            if _comments.carries_own_marker(
                (posted,), self.receipt_scope, bot_login=self.bot_login,
            )
        ]
        landed = next(
            (posted for posted in claimants if self.reads_as(posted) == expected),
            None,
        )
        return claimants, landed


def report_comment(
    report: _reports.DeveloperReport, *, bot_login: str | None,
) -> EvidenceComment:
    """`report` as a comment of ours, landed only where a body is exactly its rendering."""
    return EvidenceComment(
        kind="developer report",
        revision=report.report_revision,
        pr_number=report.pr_number,
        receipt_scope=report.receipt_scope,
        bot_login=bot_login,
        refused=_reports.ReportRefusedError,
        expected=partial(_reports.render_developer_report, report),
        reads_as=attrgetter("body"),
    )


def artifact_comment(
    artifact: _artifacts.VerificationArtifact, *, bot_login: str | None,
) -> EvidenceComment:
    """`artifact` as a comment of ours, landed where a comment reads back as an equal artifact.

    The writer is not asked for a body here, so what it would post for the same
    artifact now decides nothing about a comment that already landed.
    """
    return EvidenceComment(
        kind="verification artifact",
        revision=artifact.artifact_revision,
        pr_number=artifact.pr_number,
        receipt_scope=artifact.receipt_scope,
        bot_login=bot_login,
        refused=_evidence.ArtifactRefusedError,
        expected=lambda: artifact,
        reads_as=partial(_artifacts.verification_artifact_from_comment, bot_login=bot_login),
    )
