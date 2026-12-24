# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A resumed Codex run's trajectory record beside the fresh run's, each summarizing its own lead thread."""

import tempfile
from dataclasses import replace
from pathlib import Path

from orchestrator.agents.models import AgentInvocation
from orchestrator.settings import agent_backends
from tests.observability.analytics.trajectories import (
    codex_session_support as sessions,
    trajectories_test_support as support,
)
from tests.observability.usage import usage_codex_native_capture as capture

_REQUEST_USAGE = "request_usage"
_CONTEXT = "context"
_INPUT = "context_input_tokens"
_MODEL = "model"
_FRESH_INPUT = 37000
# The fresh run's last request and the resume's opening one, each as its own record summarizes it.
_LAST_AND_OPENING = (13000, 14000)
_RESUME_IDENTITY = replace(support.IDENTITY, ordinal=support.IDENTITY_ORDINAL + 1, nonce="0123456789abcdef")


class CodexResumeContextTest(support.RecordAgentExitTrajectorySupport):
    """A fresh Codex run and its resume, written against a `CODEX_HOME` of the test's own, each launch observed."""

    def setUp(self) -> None:
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_a_resume_opens_beside_the_run_it_resumes(self) -> None:
        # Each record summarizes its own lead thread from its own first request. Both name the session and each its own
        # process, so a reader compares the resume's opening input with the fresh run's last on the model both name:
        # 1,000 tokens more, which the fresh run's answer, the new prompt, or both may account for, and never the fresh
        # run's summed usage, which counts every request's input again.
        fresh = self._record(capture.FRESH, support.IDENTITY)
        resumed = self._record(capture.RESUMED, _RESUME_IDENTITY)
        last = fresh[_REQUEST_USAGE][_CONTEXT]["last"]
        opening = resumed[_REQUEST_USAGE][_CONTEXT]["first"]
        self.assertEqual((last[_INPUT], opening[_INPUT]), _LAST_AND_OPENING)
        self.assertEqual(opening[_MODEL], last[_MODEL])
        self.assertEqual(fresh["session_id"], resumed["session_id"])
        self.assertNotEqual(fresh["invocation"], resumed["invocation"])
        self.assertEqual(fresh["run_usage"]["input_tokens"], _FRESH_INPUT)

    def _record(self, invocation: capture.Invocation, identity: AgentInvocation) -> dict:
        """The trajectory record `invocation` writes as `identity`, its native log as far as it ends."""
        sessions.write_log(self.home, capture.log_text(invocation.end))
        record, _ = self._written_records(
            stdout=invocation.stdout,
            backend=agent_backends.CODEX,
            session_id=capture.SESSION_ID,
            resume_session_id=capture.SESSION_ID if invocation.resumed else None,
            launch_observation=sessions.launch(self.home, invocation),
            identity=identity,
        )
        return record
