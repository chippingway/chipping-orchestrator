# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Declare label-to-handler targets and resolve stage owners only when called.

A stage's defining module is named here as a string, because the stage tree
imports the engine: bound at module scope, an owner would point that edge back
at itself. That holds for every stage target and owner below, so none of them
repeats it. Which stage owners the engine imports at module scope instead, and
the tests that hold the boundary, are in `docs/architecture.md#stage-handlers`
("Enforced boundaries").

An owner no label routes to is named for the engine module that asks it; what
that owner checks is in its own docstring. The ones a report measurement
REPLAYS are called rather than respelled, so a field added there moves every
reservation taken against it.
"""
from __future__ import annotations

import importlib
from collections.abc import Mapping
from types import MappingProxyType

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.workflow.state import WorkflowLabel

_CONFLICTS_PACKAGE = "orchestrator.workflow.stages.conflicts"

# Each `_CAPTURE_OWNER` here finishes a capture the recovery admitted, told by
# its road (`completion_recovery.ROUTE_OWNERS`) or, for a requirements-drift
# resume, by the label it was taken on (`completion_recovery.DRIFT_OWNERS`).
_CONFLICT_DRIFT_CAPTURE_OWNER = f"{_CONFLICTS_PACKAGE}.captured_drift"
_DECOMPOSITION_PACKAGE = "orchestrator.workflow.stages.decomposition"
_LATE_RELABEL_OWNER = f"{_DECOMPOSITION_PACKAGE}.late_relabel"
_LATE_REVISION_CAPTURE_OWNER = f"{_DECOMPOSITION_PACKAGE}.captured_revision"

# The owner given a close the recovery read on a late revision's issue
# (`completion_closes.CLOSE_OWNERS`).
_LATE_REVISION_CLOSE_OWNER = f"{_DECOMPOSITION_PACKAGE}.captured_revision_closes"

_DISCUSSION_PACKAGE = "orchestrator.workflow.stages.discussion"
_DOCUMENTING_PACKAGE = "orchestrator.workflow.stages.documenting"
_FIXING_PACKAGE = "orchestrator.workflow.stages.fixing"

# The owner that stamps the transaction a fixing hand-back closed a round on,
# replayed where a settlement's room is measured (`report_record_state`).
_FIXING_ROUND_MARKS_OWNER = f"{_FIXING_PACKAGE}.round_marks"
_FIXING_CAPTURE_OWNER = f"{_FIXING_PACKAGE}.captured_fixes"
_IMPLEMENTING_PACKAGE = "orchestrator.workflow.stages.implementing"

# The owner that says whether a late record, and each late field a handoff
# froze, still reads (`completion_prerequisites`).
_LATE_CLAIMS_OWNER = f"{_IMPLEMENTING_PACKAGE}.late_claims"

# The owner that tells the `discussion` stage's plan from a delivery, read
# through rather than re-derived so what counts as a plan is decided once.
_IMPLEMENTING_HANDLER_OWNER = f"{_IMPLEMENTING_PACKAGE}.handler"
_IMPLEMENTING_CAPTURE_OWNER = f"{_IMPLEMENTING_PACKAGE}.captured_completion"

# Also holds the staging every stage's drift owner shares.
_IMPLEMENTING_DRIFT_CAPTURE_OWNER = f"{_IMPLEMENTING_PACKAGE}.captured_drift"
_IN_REVIEW_PACKAGE = "orchestrator.workflow.stages.in_review"
_IN_REVIEW_DRIFT_CAPTURE_OWNER = f"{_IN_REVIEW_PACKAGE}.captured_drift"

# The owner that stages the fields a stale-approval hand-back writes, replayed
# where a report's room is measured (`report_record_room`).
_IN_REVIEW_HANDOFF_OWNER = f"{_IN_REVIEW_PACKAGE}.state"
_QUESTION_PACKAGE = "orchestrator.workflow.stages.question"
_VALIDATING_PACKAGE = "orchestrator.workflow.stages.validating"
_VALIDATING_DRIFT_CAPTURE_OWNER = f"{_VALIDATING_PACKAGE}.captured_drift"
_VALIDATING_REFRESH_CAPTURE_OWNER = f"{_VALIDATING_PACKAGE}.captured_refresh"

# The owner of the evidence an approval rests on, asked by the
# final-documentation proof (`final_docs_proof`, `final_docs_claims`).
_VALIDATING_APPROVED_EVIDENCE_OWNER = f"{_VALIDATING_PACKAGE}.approved_evidence"

# The owner that reads an approval's evidence claim (`final_docs_claims`) and
# a reviewer's returned verdict (`completion_prerequisites`).
_VALIDATING_REVIEW_VERDICTS_OWNER = f"{_VALIDATING_PACKAGE}.review_verdicts"

# The owner that holds an approval to the subject standing when it is acted
# on, asked by the final-documentation proof (`final_docs_proof`).
_VALIDATING_REVIEW_COVERAGE_OWNER = f"{_VALIDATING_PACKAGE}.review_coverage"

# The owner of what a reviewer round writes onto the pinned comment, replayed
# where a settlement's room is measured (`report_record_state`).
_VALIDATING_REVIEW_RECORDS_OWNER = f"{_VALIDATING_PACKAGE}.review_records"

# The owner that resolves the settled developer report a reviewer is handed,
# asked by the verification-evidence proof (`verification_proof`,
# `verification_subject`).
_VALIDATING_REVIEW_REPORT_OWNER = f"{_VALIDATING_PACKAGE}.review_report"

# The one handler a label does not choose. It is reached by being closed on a
# cleanup-swept label, or by an owed close on any, and it is deliberately not
# in the table below: an entry there would make it the handler for those
# labels open or closed.
_CLEANUP_SWEEP_TARGET = (
    f"{_DECOMPOSITION_PACKAGE}.late_sweep", "_handle_closed_owner_cleanup",
)

# Keyed by the member rather than the label string, so a state whose wire
# string changes keeps its handler, where a string key would miss and leave the
# issue to nobody.
_STAGE_HANDLER_TARGETS: Mapping[str | None, tuple[str, str]] = MappingProxyType({
    None: ("orchestrator.workflow.engine.pickup", "_handle_pickup"),
    WorkflowLabel.DECOMPOSING: (f"{_DECOMPOSITION_PACKAGE}.run", "_handle_decomposing"),
    WorkflowLabel.READY: (f"{_DECOMPOSITION_PACKAGE}.blocked", "_handle_ready"),
    WorkflowLabel.BLOCKED: (f"{_DECOMPOSITION_PACKAGE}.blocked", "_handle_blocked"),
    WorkflowLabel.UMBRELLA: (f"{_DECOMPOSITION_PACKAGE}.umbrella", "_handle_umbrella"),
    WorkflowLabel.IMPLEMENTING: (f"{_IMPLEMENTING_PACKAGE}.handler", "_handle_implementing"),
    WorkflowLabel.DOCUMENTING: (f"{_DOCUMENTING_PACKAGE}.handler", "_handle_documenting"),
    WorkflowLabel.VALIDATING: (f"{_VALIDATING_PACKAGE}.handler", "_handle_validating"),
    WorkflowLabel.IN_REVIEW: (f"{_IN_REVIEW_PACKAGE}.handler", "_handle_in_review"),
    WorkflowLabel.FIXING: (f"{_FIXING_PACKAGE}.handler", "_handle_fixing"),
    WorkflowLabel.RESOLVING_CONFLICT: (
        f"{_CONFLICTS_PACKAGE}.handler", "_handle_resolving_conflict",
    ),
    WorkflowLabel.QUESTION: (f"{_QUESTION_PACKAGE}.handler", "_handle_question"),
    WorkflowLabel.DISCUSSION: (f"{_DISCUSSION_PACKAGE}.handler", "_handle_discussion"),
})


def _call_handler(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    target: tuple[str, str],
) -> None:
    """Import the module a target names and run the handler off it."""
    module_name, handler_name = target
    issue_handler = getattr(importlib.import_module(module_name), handler_name)
    issue_handler(gh, spec, issue)
