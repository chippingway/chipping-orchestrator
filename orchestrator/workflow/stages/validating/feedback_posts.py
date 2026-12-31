# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A change request's reviewer-feedback post: its words, and the post a later tick finds.

A post is a line naming the review and its round (`posted`), then the
feedback, then the receipt naming the verdict it was posted for
(`receipted`), under the orchestrator's hidden comment marker (`comments._with_orch_marker`).
How a change request is handed over behind it, and what a later tick takes instead of posting
again, is in `docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

import hashlib
import json
import re
from functools import partial

from orchestrator import config
from orchestrator.github import client as _client, comments as _github_comments
from orchestrator.observability.analytics.observations import findings
from orchestrator.observability.analytics.observations.assessments import DeliveredFindings
from orchestrator.typed_values import pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    review_findings_fences as _fences,
    review_subjects as _review_subjects,
)
from orchestrator.workflow.stages.validating import review_verdicts as _verdicts

# The receipt a post closes on above the orchestrator's marker: the digest of
# the verdict it was posted for (`receipt_digest`).
_RECEIPT = "<!--orchestrator-review-feedback:sha256={digest}-->"

# The line a post opens on, as `posted` writes it: the review and its round,
# naming whichever reviewer and round cap were configured when it was posted.
_HEAD_RE = re.compile(r"\A:eyes: [^\n]* review \(round (?P<round>\d+)/\d+\) requested changes:\n\n")

# A post as `posted` writes it and the post appends its marker: the line naming
# the review, the findings, the receipt, and the marker -- all but the
# findings optional, so any body reads as findings at least.
_POST_RE = re.compile(
    "(?P<head>:eyes: [^\n]* requested changes:\n\n)?(?P<findings>.*?)"
    "(?P<receipt>\n\n<!--orchestrator-review-feedback:sha256=(?P<digest>[0-9a-f]{64})-->)?"
    f"(?P<marker>\n\n{re.escape(_comments._ORCH_COMMENT_MARKER)})?",
    re.DOTALL,
)


def posted(round_n: int, feedback: str) -> str:
    """The words the reviewer's `feedback` is posted in, for the review round `round_n` counted from 0."""
    round_display = round_n + 1
    return (
        f":eyes: {config.REVIEW_AGENT} review "
        f"(round {round_display}/{config.MAX_REVIEW_ROUNDS}) requested changes:\n\n"
        f"{feedback}"
    )


def receipt_digest(held: _verdicts.ReturnedVerdict) -> str:
    """The digest naming `held`, a verdict as persisted: its round, subject, evidence claim, verdict, and feedback.
    """
    claim = None if held.evidence is None else held.evidence.recorded()
    identity = json.dumps(
        {
            "round": held.round_n, "subject": held.subject, "evidence": claim,
            "verdict": held.verdict, "feedback": held.feedback,
        },
        sort_keys=True, separators=(",", ":"),
    )
    return hashlib.sha256(identity.encode()).hexdigest()


def delivered(
    held: _verdicts.ReturnedVerdict, read: findings.FindingsRead | None = None,
) -> DeliveredFindings | None:
    """What a prompt quoting `held`'s feedback delivers: its digest, its items, and the head and report it reviewed.

    Its items are counted off `read`, the reading of that feedback the live
    round took, or read off `held` where there is none. None where it failed.
    """
    reviewed = _review_subjects.ReviewSubject
    return DeliveredFindings.of(
        partial(receipt_digest, held),
        read or partial(findings.read_findings, held.feedback, _fences.markdown_code_blocks),
        head=reviewed.commit_recorded_in(held.subject),
        report=reviewed.identity_recorded_in(held.subject),
    )


def delivered_by(body: str, reviewed: object) -> DeliveredFindings | None:
    """What a prompt quoting the post `body` delivers: its receipt's digest and its items; None with no receipt.

    The head and report beside them are those of the subject `reviewed` records.
    None too where the items could not be read.
    """
    post = _POST_RE.fullmatch(body)
    digest = post["digest"]
    if digest is None:
        return None
    subject = _review_subjects.ReviewSubject
    return DeliveredFindings.of(
        partial(str, digest), partial(findings.read_findings, post["findings"], _fences.markdown_code_blocks),
        head=subject.commit_recorded_in(reviewed), report=subject.identity_recorded_in(reviewed),
    )


def receipted(words: str, held: _verdicts.ReturnedVerdict) -> str:
    """`words` with the receipt below them naming `held`, the persisted verdict they are posted for."""
    return f"{words}\n\n{_RECEIPT.format(digest=receipt_digest(held))}"


def finds(gh: _client.GitHubClient, pr_number: int, held: _verdicts.ReturnedVerdict) -> int | None:
    """The newest comment this orchestrator posted on the pull request for `held`; None for none.

    Only a body this orchestrator posts for `held` -- the line naming its round's review, the
    feedback it records, its receipt (`receipted`), and the marker it closes on -- is that post, and
    only in a comment of this orchestrator's own that carries a whole id: `/orchestrator continue`
    replays it to a developer as this orchestrator's, outside the author allowlist. The thread is
    read whole (`pr_conversation_thread`). A thread that will not read raises,
    and proves nothing either way.
    """
    accepted = _comments._with_orch_marker(receipted(held.feedback, held))
    own = gh.bot_login
    thread = gh.pr_conversation_thread(gh.get_pr(pr_number))
    found = (
        _stands(said, held.round_n, accepted) for said in thread
        if _github_comments.authored_by_us(said, bot_login=own)
    )
    return max((identified for identified in found if identified is not None), default=None)


def _stands(said: object, round_n: int, accepted: str) -> int | None:
    """The id of `said` where it is a post for round `round_n` reading as `accepted` under its opening line; or None.

    Its body opens on the line naming the review of that round, counted from
    0, whichever reviewer and round cap that line names, and `accepted` is
    the rest of it.
    """
    identified = _pinned_values.as_recorded_number(getattr(said, "id", None))
    head = _HEAD_RE.match(getattr(said, "body", None) or "")
    stands = None
    if head is not None and head["round"] == str(round_n + 1):
        stands = head.string[head.end():] == accepted
    return identified if stands else None
