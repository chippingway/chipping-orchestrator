# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Analytics lines as the producers write them: the real recorders appending to a sink of the test's own.

Each step drives one producer -- the task snapshot and score recorders over a
reply the workflow's own framing reads, the review recorder over feedback the
workflow's own fences read, and the `agent_exit` builder over a finished run --
and collects the lines it appended, each step stamped one minute after the one
before, so the oldest-first scan reads them in the order the steps ran. A
crash part way through one append is modelled by keeping only the first lines
of a step, and a record no current producer writes by a changed copy.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path

from orchestrator.agents.models import AgentInvocation, AgentResult
from orchestrator.observability.analytics.observations import (
    assessment_recording,
    assessments,
    findings,
    recorder,
    records,
    reviews,
)
from orchestrator.observability.analytics.recording import agent_exit, events, models as recording_models
from orchestrator.observability.usage import (
    cost_evidence as usage_cost,
    metrics as usage_metrics,
    token_evidence as usage_tokens,
)
from orchestrator.workflow.engine import developer_reply, review_findings_fences

REPO = "owner/repo"

ISSUE = 42

# The requirements every run is handed and reports against, so a review's task
# reference and the implementer's snapshot name one task.
REVISION = "abababababababababababababababababababababababababababababababab"

TASK_REF = f"{REPO}#{ISSUE}@{REVISION}"

HEAD = "cdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcd"

PR_NUMBER = 7

COMMENT = 9001

# Each run's usage: one hundred input tokens and twenty output, none cached,
# and a CLI-reported cost of one cent per ordinal.
INPUT_TOKENS = 100

OUTPUT_TOKENS = 20

CENTS = 100

START = datetime.fromisoformat("2026-11-02T09:00:00+00:00")

STEP = timedelta(minutes=1)

_REPORT = (PR_NUMBER, 2, "1212121212121212121212121212121212121212121212121212121212121212")

_OUTCOME = "REPORT: READY\nAdds the foo flag.\nREPORT: END\n"

_TOKENS = usage_tokens.TokenEvidence.reporting(("input_tokens", "output_tokens"), usage_tokens.DISJOINT)


def invocation(ordinal: int) -> AgentInvocation:
    """The process charged `ordinal`: each step of a scenario is its own."""
    nonce = format(ordinal, "016x")
    return AgentInvocation(REPO, ISSUE, comment=COMMENT, cycle=0, ordinal=ordinal, nonce=nonce)


@dataclass
class ProducedLog:
    """The lines the producers appended to `path`, restamped in step order."""

    path: Path
    lines: list[str] = field(default_factory=list)
    _collected: int = 0
    _step_start: int = 0

    def snapshot(self, ordinal: int, description: str) -> None:
        """The implementer charged `ordinal` describes its task in its reply."""
        line = f"ANALYTICS: task-snapshot v1 {json.dumps({'description': description})}"
        attachment = developer_reply.frame(f"{line}\n\n{_OUTCOME}").attachment
        recorder.record_task_snapshot(_run(ordinal, "implementing"), attachment, recorder.sink_path())
        self._collect()

    def review(self, ordinal: int, review_ref: str | None, feedback: str, verdict: str = "changes_requested") -> None:
        """The reviewer charged `ordinal` returns `verdict` over `feedback`; a None reference fails to compute."""
        observed = reviews.ObservedReview(_run(ordinal, "validating"), None, verdict, HEAD, _REPORT)
        reference = _unnamed if review_ref is None else partial(str, review_ref)
        read = partial(findings.read_findings, feedback, review_findings_fences.markdown_code_blocks)
        recorder.record_review(observed, reference, feedback, read)
        self._collect()

    def assess(self, ordinal: int, review_ref: str | None, delivered: int, line: str) -> None:
        """The process charged `ordinal`, handed `delivered` findings of `review_ref` or none, replies with `line`."""
        handed = None if review_ref is None else assessments.DeliveredFindings(review_ref, delivered, HEAD, _REPORT)
        attachment = developer_reply.frame(f"{line}\n\n{_OUTCOME}").attachment
        assessment_recording.record_assessments(_run(ordinal, "fixing"), handed, attachment, recorder.sink_path())
        self._collect()

    def exited(self, ordinal: int, role: str, *, identified: bool = True, **outcome: object) -> None:
        """The run charged `ordinal` exits with `outcome`; one an earlier build recorded names no process."""
        finished = AgentResult(
            session_id=f"session-{ordinal}", last_message="", exit_code=0, timed_out=False, stdout="", stderr="",
            invocation=invocation(ordinal) if identified else None,
        )
        context = recording_models.AgentExitContext(
            repo=REPO, issue=ISSUE, stage="validating", agent_role=role, backend="claude", agent_spec="claude",
            resume_session_id=None, agent_result=replace(finished, **outcome), duration_s=float(ordinal),
            review_round=1, retry_count=0, fallback_model=None, prompt=None, cwd=None,
        )
        record = agent_exit.build_agent_exit_record(context, _usage(ordinal), recording_models.AgentExitSkillFields())
        events.append_record(record)
        self._collect()

    def keep(self, count: int, *, torn: bool = False) -> None:
        """Keep the first `count` lines of the last step, as a crash in its append would; `torn` keeps half the next."""
        cut = self._step_start + count
        next_line = self.lines[cut] if torn else ""
        self.lines = self.lines[:cut]
        if next_line:
            self.lines.append(next_line[:len(next_line) // 2])

    def copied(self, index: int, **changes: object) -> None:
        """Append the line at `index` again with `changes`: a record no current producer writes."""
        self.lines.append(_changed(self.lines[index], **changes))

    def _collect(self) -> None:
        written = self.path.read_text(encoding="utf-8").splitlines()
        stamp = (START + STEP * len(self.lines)).isoformat()
        self._step_start = len(self.lines)
        appended = written[self._collected:]
        self.lines.extend(_changed(line, ts=stamp) for line in appended)
        self._collected = len(written)


def _run(ordinal: int, stage: str) -> records.ObservedRun:
    return records.ObservedRun(invocation(ordinal), stage, stage, REVISION, report_requirements=REVISION)


def _changed(line: str, **changes: object) -> str:
    """`line`'s record with `changes`, dumped as the sink dumps it."""
    return json.dumps({**json.loads(line), **changes}, sort_keys=True)


def _unnamed() -> str:
    raise LookupError("no receipt digest")


def _usage(ordinal: int) -> usage_metrics.UsageMetrics:
    """What the run charged `ordinal` used: the counts every run uses, and its own CLI-reported cost."""
    metrics = usage_metrics.UsageMetrics(
        "claude", input_tokens=INPUT_TOKENS, output_tokens=OUTPUT_TOKENS, token_evidence=_TOKENS,
    )
    reported = usage_cost.CostContribution(usage_cost.CLI_REPORTED, ordinal / CENTS)
    metrics.apply_cost(usage_cost.CostEvidence(usage_cost.COMPLETE, (reported,)))
    return metrics
