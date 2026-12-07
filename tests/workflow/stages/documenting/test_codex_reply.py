# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A Codex docs pass is read with universal newlines, its original spelling framed for attachments alone."""

from __future__ import annotations

import unittest

from tests.support import codex_returns
from tests.workflow.stages.documenting.documenting_test_support import (
    DEV_SESSION,
    SHA_BEFORE,
    _FreshDocumentingFixture,
    evidence_proved,
)


class CodexDocsReplyTest(unittest.TestCase, _FreshDocumentingFixture):
    """The stage gets the public text with universal newlines, as Codex reads it."""

    def test_marker_after_a_carriage_return(self) -> None:
        # The marker follows a lone carriage return the framing reads as a
        # line break, and the stage's verdict reader sees as an LF.
        self.enterContext(evidence_proved())
        github, issue = self._seeded()
        self._run_documenting(
            github,
            issue,
            run_agent=codex_returns.completed(
                "The existing guide covers this.\rDOCS: NO_CHANGE", session_id=DEV_SESSION,
            ),
            push_branch=True,
            head_shas=(SHA_BEFORE, SHA_BEFORE),
            branch_ahead_behind=(0, 0),
        )
        state = github.pinned_data(issue.number)
        self.assertEqual(str(github.workflow_label(issue)), "in_review")
        self.assertEqual(state.get("docs_verdict"), "no_change")
        self.assertFalse(state.get("awaiting_human", False))


if __name__ == "__main__":
    unittest.main()
