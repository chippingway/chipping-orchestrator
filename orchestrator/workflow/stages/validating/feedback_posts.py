# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A change request's reviewer-feedback post: its words, and the post a later tick finds.

A change request's handoff (`review_handoffs`) posts the reviewer's feedback on
the pull request (`requested_changes._post_reviewer_feedback`) in the words
written here (`posted`): a line naming the review and its round, then the
feedback, then the receipt naming the verdict it was posted for
(`receipted`), the hidden marker every post of this orchestrator closes on
appended below. The id that post lands as is the anchor a failed run's
`/orchestrator continue` replays (`fixing/continue_command`), quoting the post
to a fresh developer. That feedback is formatted exactly once, when a live
reviewer's verdict returns (`review_disposition.VerdictInHand.returned_by`):
the persisted `ReturnedVerdict.feedback`, the post, the developer's prompt,
and that replay all carry those words unchanged.

A post GitHub took whose response was lost names no id, and neither does one
a later refusal left unanchored, so a later tick's handoff looks for the post
before it makes one (`finds`): a comment this orchestrator posted on the pull
request in the words the verdict it hands over posts, receipt and marker
included, is that post, and is anchored rather than posted twice. Of the line
naming the review only the round is held to the verdict's: which reviewer it
names, and how many rounds it counts to, are configuration a restart between
the post and its recovery may change, and a post passed over for either would
be posted twice. The receipt is a digest of the verdict's round, subject,
evidence claim, verdict, and the feedback as persisted, so the same findings
returned again over another subject -- a later report, a push, an edited
issue, fresh evidence, the round reset -- never take the earlier verdict's
receipted post. Analytics names the review by that digest too
(`receipt_digest`): a reviewer retried after its verdict's write was refused
is the same review only where its feedback and evidence claim are too -- a
retry whose verification declaration mints fresh evidence is another, even in
the same words -- and another where its feedback changed, so a finding's
number names the words its developer was shown.
The thread is read whole
for it, since findings may quote the pinned state's marker. The author is part
of it: the anchor is replayed to a developer as this orchestrator's own words,
outside the author allowlist, so a comment anybody else wrote in them is never
taken.

A developer prompt quoting the request delivers that digest and the items the
feedback numbers, counted as the review batch counts them: off the reading
the live round's review batch shares, or read once off the persisted request
(`delivered`) or the anchored post a replay quotes (`delivered_by`), a count
of none included, beside the head and report that review read.
"""
from __future__ import annotations

import hashlib
import json
import re
from functools import partial

from orchestrator import config
from orchestrator.github import comments as _github_comments
from orchestrator.github.client import GitHubClient
from orchestrator.observability.analytics.observations import findings
from orchestrator.observability.analytics.observations.assessments import DeliveredFindings
from orchestrator.workflow.engine import (
    comments as _comments,
    report_record_values as _record_values,
    review_findings_fences as _fences,
    review_subjects as _review_subjects,
)
from orchestrator.workflow.stages.validating import review_verdicts as _verdicts

# The receipt a post closes on above the orchestrator's marker: the digest of
# the verdict it was posted for -- its round, recorded subject, evidence claim,
# verdict, and feedback, as canonical JSON.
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

    The receipt a post closes on (`receipted`), and the review reference its
    analytics records carry (`review_observations`), an approval's included.
    The feedback is the formatted text persisted and posted, so a retry that
    returns other words is another review.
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
    round took, or read off `held` where there is none.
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


def finds(gh: GitHubClient, pr_number: int, held: _verdicts.ReturnedVerdict) -> int | None:
    """The newest comment this orchestrator posted on the pull request for `held`; None for none.

    Only a body this orchestrator posts for `held` -- the line naming its round's review, the
    feedback it records, its receipt (`receipted`), and the marker it closes on -- is that post -- and
    only a comment of this orchestrator's own, by the whole id it is addressed
    by. That line is read for the round alone (`_stands`), whatever reviewer
    and round cap it names. The thread is read whole
    (`pr_conversation_thread`): a reviewer's findings may quote the pinned
    state's marker, which the feedback readers leave out, and a post passed
    over for it would be posted twice. A thread that will not read raises,
    and proves nothing either way.
    """
    accepted = _comments._with_orch_marker(receipted(held.feedback, held))
    own = getattr(gh, "_bot_login", None)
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
    identified = _record_values.as_recorded_number(getattr(said, "id", None))
    head = _HEAD_RE.match(getattr(said, "body", None) or "")
    stands = None
    if head is not None and head["round"] == str(round_n + 1):
        stands = head.string[head.end():] == accepted
    return identified if stands else None
