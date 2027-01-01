# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a captured late revision's recovery asks before each write behind its reads, and how it lands them.

Each write of the late coordinator's owner read (`late_owner._guarded_owner`)
is a whole-state write of the tick's state, and written whole it would put
the recovery's last reading back over everything another road or a human
recorded since -- a split child the issue now owes among them -- while
asking no question of its own, so a control applied as it walks to the
comment would not stop it either.

So the recovery hands the late coordinator a client whose whole-state writes
of this issue's comment land through the guarded commit instead
(`committing`), and a question to ask of the issue it fetches (`holds`). What a
refusal of either leaves owed is in `docs/state-machine.md#pinned-state` ("The
captured-completion recovery").
"""
from __future__ import annotations

from orchestrator.github import labels as _labels
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import completion_recovery_models as _recovery_models, report_commits as _commits


class _CommitsItsWrites:
    """`gh` for one recovery of one issue: every call passed through, each whole-state write of its comment guarded."""

    def __init__(self, gh: GitHubClient, issue_number: int, write: _commits.ReportWrite) -> None:
        self._gh = gh
        self._issue_number = issue_number
        self._write = write

    def __getattr__(self, name: str):
        return getattr(self._gh, name)

    def write_pinned_state(self, issue, state: PinnedState) -> PinnedState:
        """Ask a guarded commit to land `state`, which is handed back whatever that commit answers.

        A withheld state, or another issue's comment, goes to the client's own writer.
        """
        if issue.number != self._issue_number or state.withheld:
            return self._gh.write_pinned_state(issue, state)
        commit = _commits.ReportCommit(self._gh, issue, state)
        commit.lands(commit.staging(), self._write)
        return state


def committing(admitted: _recovery_models.AdmittedCompletion) -> _CommitsItsWrites:
    """`admitted`'s client, each whole-state write of its issue's comment decided on the capture's frozen records."""
    frozen = frozenset(dict(admitted.capture.handoff.frozen))
    return _CommitsItsWrites(
        admitted.gh, admitted.issue.number, _commits.ReportWrite(frozenset(), decided_on=frozen),
    )


def holds(admitted: _recovery_models.AdmittedCompletion, owner) -> bool:
    """Whether the issue an owner read fetched as `owner` carries a control, or another label than was admitted."""
    if _labels.hard_skip_control_label(owner) is not None:
        return True
    return admitted.gh.workflow_label(owner) != admitted.label
