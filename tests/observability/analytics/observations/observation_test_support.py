# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One developer invocation's reply, or one reviewer's verdict, recorded onto an analytics sink of the test's own."""
from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path
from types import MappingProxyType
from unittest.mock import patch

from orchestrator.agents.models import AgentInvocation
from orchestrator.observability.analytics import settings as analytics_settings
from orchestrator.observability.analytics.observations import attachments, findings, recorder, records, reviews
from orchestrator.workflow.engine import review_findings_fences

REPO = "owner/repo"

ISSUE = 42

COMMENT = 9001

ORDINAL = 3

NONCE = "0123456789abcdef"

INVOCATION = AgentInvocation(
    repo=REPO,
    issue=ISSUE,
    comment=COMMENT,
    cycle=0,
    ordinal=ORDINAL,
    nonce=NONCE,
)

# The requirements the conversation was handed, and those its report is
# stamped with: apart, so a record naming one where the other belongs shows.
HANDED = "abababababababababababababababababababababababababababababababab"
REPORTED = "cdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcd"

STAGE = "implementing"

RUN = records.ObservedRun(
    INVOCATION, STAGE, "implementation", HANDED, report_requirements=REPORTED, report_outcome="ready",
)

TASK_REF = f"{REPO}#{ISSUE}@{REPORTED}"

OUTCOME = "REPORT: READY\nAdds the foo flag.\nREPORT: END\n"

# What a reply's report outcome reads as, as the framing here answers it.
READY = "ready"
NO_MARKER = "no_marker"

# The fields a record carries, spelled once.
EVENT = "event"
SOURCE_FIELD = "source"
DESCRIPTION_FIELD = "description"
EXCERPT_FIELD = "excerpt"
CATEGORY = "category"
COUNTS = "counts"
TEXT = "text"
CHARS = "chars"
TRUNCATED = "truncated"

_SUPPLIED_LINE = re.compile(rf"^[ \t]*ANALYTICS:{attachments.HEADER_FIELDS}", re.MULTILINE)

# The invocation as every record names its source.
SOURCE = MappingProxyType({
    "repo": REPO, "issue": ISSUE, "comment": COMMENT, "cycle": 0, "ordinal": ORDINAL, "nonce": NONCE,
})


# A reviewer's verdict on the report stamped `REPORTED`: the receipt digest
# naming it, which the recorder computes (`named_review`), the head and report
# it was handed, and the verdict it returned.
REVIEW_REF = "efefefefefefefefefefefefefefefefefefefefefefefefefefefefefefefef"
REVIEWED_HEAD = "abababababababababababababababababababab"
REVIEWED_REPORT = (7, 2, "1212121212121212121212121212121212121212121212121212121212121212")
REVIEW = reviews.ObservedReview(
    records.ObservedRun(INVOCATION, "validating", "validating", HANDED, report_requirements=REPORTED),
    None,
    "changes_requested",
    REVIEWED_HEAD,
    REVIEWED_REPORT,
)

# The events a review is recorded as.
BATCH = "review_batch"
FINDING = "review_finding"


def named_review() -> str:
    """The reference `REVIEW` is named by, as the recorder asks for it."""
    return REVIEW_REF


def reply(preamble: str, outcome: str = OUTCOME) -> str:
    """A reply: `preamble`, then its outcome."""
    return f"{preamble}\n\n{outcome}"


def supplied(message: str, outcome_at: int) -> attachments.AttachmentLines:
    """Candidate spans in these fence-free recorder fixtures, with the boundary supplied by the test."""
    return attachments.AttachmentLines(message, outcome_at, tuple(_SUPPLIED_LINE.finditer(message)))


class SinkCase(unittest.TestCase):
    """A test whose analytics sink is a file of its own, and whose process holds no credential it did not set.

    The environment is emptied and no GitHub token is configured, so a value
    the shell running the suite holds can never match a fixture and mask it;
    a case needing a credential sets its own on top.
    """

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "analytics.jsonl"
        for isolated in (
            patch.object(analytics_settings, "ANALYTICS_LOG_PATH", self.path),
            patch.dict("os.environ", {}, clear=True),
            patch("orchestrator.config.GITHUB_TOKENS", ()),
        ):
            isolated.start()
            self.addCleanup(isolated.stop)

    def record(self, message: str, run: records.ObservedRun = RUN) -> list[dict]:
        """Record `message` as `run`'s reply; every record the sink holds afterwards."""
        attachment = supplied(message, len(message.partition(OUTCOME)[0]))
        recorder.record_task_snapshot(run, attachment, recorder.sink_path())
        return self.written()

    def record_review(
        self, feedback: str, review: reviews.ObservedReview = REVIEW, reference=named_review,
    ) -> list[dict]:
        """Record `review` over `feedback`, named by what `reference` answers; every record the sink holds.

        The feedback's code is read as the workflow reads it.
        """
        recorder.record_review(
            review, reference, feedback,
            lambda: findings.read_findings(feedback, review_findings_fences.markdown_code_blocks),
        )
        return self.written()

    def written(self) -> list[dict]:
        """Every record on the sink, parsed."""
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]
