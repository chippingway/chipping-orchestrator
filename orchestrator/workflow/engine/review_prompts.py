# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The prompt a fresh reviewer is handed, the developer report inside it included.

The developer report the subject carries is quoted whole, between the issue
and the commands that inspect the branch; why a reviewer is handed it is
`stages/validating/review_report`'s. Every verdict and verification marker it
teaches is one `completion_verdicts` or `review_verification` parses; it teaches none of the
developer's report outcomes. What else a reviewer is handed is in
`docs/workflow.md#reviewer-verification-contract-in-reviewer-prompts`.
"""
from __future__ import annotations

from dataclasses import dataclass

from orchestrator.config import models as _config_models
from orchestrator.observability.analytics.observations.records import task_reference
from orchestrator.workflow.engine import (
    messages as _messages,
    prompt_context as _prompt_context,
    prompt_notes as _prompt_notes,
    review_evidence_prompts as _evidence_prompts,
    review_subjects as _review_subjects,
)
from orchestrator.workflow.engine.prompt_inputs import IssueText


@dataclass(frozen=True)
class ReviewHandover:
    """What a reviewer is told about the work beyond the issue itself.

    `dev_backend` names the session that implemented it; `subject` is what the
    caller resolved for this round, the report included. None is a reviewer
    handed no subject, which is told no report is recorded. `evidence` is the
    workflow verification evidence the caller proved current for that very
    subject, or None where none is.
    """

    dev_backend: str = "agent"
    subject: _review_subjects.ReviewSubject | None = None
    evidence: _evidence_prompts.HandedEvidence | None = None


_NOTHING_HANDED = ReviewHandover()


def _build_review_prompt(
    spec: _config_models.RepoSpec,
    issue: IssueText,
    comments_text: str,
    specs: list[_config_models.RepoSpec],
    handover: ReviewHandover = _NOTHING_HANDED,
) -> str:
    """The fresh reviewer's prompt, over what its caller resolved for it.

    No subject, or one without a report, says no report is recorded.
    """
    base_ref = f"{spec.remote_name}/{spec.base_branch}"
    context = _prompt_context._issue_context(spec, issue, comments_text, specs)
    return (
        f"You are an automated code reviewer for GitHub issue #{issue.number}: {issue.title!r}. "
        f"A separate {handover.dev_backend} session has implemented this issue and committed to the current "
        f"branch. The base branch is `{base_ref}`.\n\n"
        f"{context}"
        f"{_review_report_block(handover.subject, spec.slug, issue.number)}\n\n"
        "Inspect the change with:\n"
        f"  git log --oneline {base_ref}..HEAD\n"
        f"  git diff {base_ref}...HEAD\n\n"
        f"{_evidence_prompts._verification_block(handover.evidence, handover.subject)}\n\n"
        "Review the change against the issue requirements, and the developer report "
        "against the change: a report that misstates the work, or leaves out what the "
        "requirements or earlier review asked it to explain, is a change to request like "
        "any other. Request changes only for what blocks this issue: a requirement the "
        "change does not meet, a constraint of the issue it breaks, behavior that works on "
        "the base branch and this change breaks, a missing test for behavior the issue asks "
        "for, change the issue did not ask for, or anything this repository's review "
        "instructions tell you to reject. Where a comment, a document, or the report claims "
        "more than the code does and the code meets the issue, ask for the claim to be "
        "narrowed, not for code that makes it true. Where an item cannot be closed without "
        "behavior the issue did not ask for, open it with "
        f"`{_prompt_notes._HUMAN_DECISION_OPENER}` and prescribe no code. Record anything "
        f"else worth a later issue under a `{_prompt_notes._FOLLOW_UPS_HEADING}` heading "
        "below the numbered items: follow-ups do not change the verdict, and a review with "
        "nothing but follow-ups is APPROVED. "
        "Do NOT edit or commit anything -- you are a reviewer only.\n\n"
        "Your final message MUST end with exactly one of these markers, alone on its own line:\n"
        "  VERDICT: APPROVED\n"
        "  VERDICT: CHANGES_REQUESTED\n\n"
        "If CHANGES_REQUESTED, list the specific items above the verdict line as a numbered "
        "list so the implementer can address them one by one, every failure an item rests on "
        "entered under it in the layout described above. Number the items from 1, each "
        "number at the very start of its line. If the change is acceptable as "
        "is, write VERDICT: APPROVED with a one-line justification above it. Either way, the "
        "verification declaration described above goes above the verdict line."
    )


def _review_report_block(subject: _review_subjects.ReviewSubject | None, repo: str, issue: int) -> str:
    """The developer report a reviewer is handed, or the note that there is none.

    Quoted whole and never cut. Where the subject names other requirements than
    the report was written against, the reviewer is told the issue has
    moved on rather than left to infer it from two hashes.
    """
    if subject is None or subject.report is None:
        return (
            "Developer report:\nNo developer report is recorded for this pull "
            "request; review the change against the issue alone."
        )
    report = subject.report
    notes = [_review_report_heading(report)]
    reference = task_reference(repo, issue, report.requirements_revision)
    if reference:
        notes.append(f"Task reference: `{reference}`. It identifies the issue and requirements covered by this report.")
    if (
        subject.requirements_revision
        and subject.requirements_revision != report.requirements_revision
    ):
        notes.append(
            "The issue has changed since this report was written; the issue "
            "body and conversation above are the current requirements.",
        )
    notes.append(_messages._as_blockquote(report.text))
    return "\n\n".join(notes)


def _review_report_heading(report: _review_subjects.ReviewReport) -> str:
    """What the quoted report is, where it was read, and what it is about."""
    location = report.location
    where = (
        "its description" if location.comment_id is None
        else f"comment {location.comment_id}"
    )
    revision = report.report_revision
    return (
        f"Developer report (revision {revision}, re-read in full by the "
        f"orchestrator from PR #{location.pr_number}, {where}; it reports on "
        f"commit `{report.source_sha}` against requirements revision "
        f"`{report.requirements_revision}`). It is the complete, current report "
        "for this pull request and supersedes every earlier report or agent "
        "message there, so review it as given here rather than fetching the "
        "pull request for another."
    )
