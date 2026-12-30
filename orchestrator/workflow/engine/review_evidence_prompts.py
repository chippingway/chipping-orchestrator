# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The verification a fresh reviewer is handed, the declaration it closes with, and how it reports a failure.

This owner renders the evidence it is handed: which is current, and the proof
that it covers the subject, belong to the validating stage
(`stages/validating/review_evidence.py`). The declaration is spelled from
`review_verification_models`, the same source the parser reads. What each block
tells a reviewer, and why, is in
`docs/workflow.md#reviewer-verification-contract-in-reviewer-prompts`.
"""
from __future__ import annotations

from dataclasses import dataclass

from orchestrator import config
from orchestrator.github.verification_artifacts import VerificationArtifact
from orchestrator.workflow.engine import (
    review_subjects as _review_subjects,
    review_verification_models as _verification_models,
    verification_records as _records,
)

_EVIDENCE_POLICY = (
    "An approval is acted on only when the evidence it declares -- commands "
    "you ran, or current evidence you reuse -- lists at least one command, "
    "every listed command exited 0, and every configured command is among "
    "them exactly as written; further commands beside those are allowed. An "
    "approval without such evidence is parked rather than approved. The orchestrator publishes "
    "the evidence you declare on the pull request itself, so while valid "
    "evidence covers the commit under review do NOT request changes merely to "
    "have a developer or a human copy a commit SHA, a test count, or a command "
    "into the pull request description or the report. A check that failed, "
    "verification the change still needs, a report claiming something that "
    "did not happen, and evidence about another commit or subject remain "
    "changes to request."
)

# Every label opens on a word no declaration line does, so `review_findings`
# shows an entry rather than hiding it as protocol and `review_verification`
# never reads one as a step of the declaration.
_FAILURE_DIAGNOSTICS = (
    "Report every failure your findings rest on -- a test that failed, a check "
    "that failed with no test to name, or a probe of your own that showed a "
    "defect -- as an entry of its own under the numbered item it supports, so "
    "the developer can tell what failed and make it fail again without asking "
    "you. Each entry opens on the line naming the failure, every label on a "
    "line of its own:\n\n"
    "  Failure: <the failure's name>\n"
    "  Error: <the relevant error or assertion, as the output showed it>\n"
    "  Expected: <what should have happened>\n"
    "  Observed: <what happened instead>\n"
    "  Reproduce: <what makes it fail again>\n"
    "  Unavailable: <each diagnostic above you could not obtain, and why>\n\n"
    "A failing test is named by its exact test ID as the runner reported it, "
    "parameters included -- such as `tests/pkg/test_mod.py::TestCase::test_name[case]` "
    "-- and reproduced by a command that runs that test alone. A probe of your "
    "own is named by a descriptive scenario name saying what it exercises, and "
    "reproduced by a self-contained snippet in a code block below its "
    "Reproduce line -- every import and every step of setup it needs -- with "
    "the command that runs it: a command reading unnamed code from stdin, such "
    "as `.venv/bin/python -`, reproduces nothing by itself. A failure no test "
    "ID names -- a collection or import error before any test ran, a linter's "
    "finding, a command that crashed -- is named by the check that failed, "
    "reported with its actual error, and reproduced by the command as you ran "
    "it; never invent a test ID the runner did not report. Quote an error "
    "spanning several lines as a code block below its Error line. Write the "
    "Expected and Observed lines where the error alone does not explain the "
    "failure. Distinct scenarios are distinct entries, each with its own name, "
    "error, and reproduction, even where one command ran them all. Write the "
    "Unavailable line only where a diagnostic is missing -- output cut short, "
    "the test a crash interrupted, setup you could not capture as a snippet "
    "-- and still report the failure, saying what is missing rather than "
    "leaving the failure out or guessing what you could not obtain.\n\n"
    "These entries belong to the findings and never to the declaration: the "
    "declaration still lists each command exactly as you ran it, with its own "
    "exit status and output, and carries no scenario name or snippet. No "
    "line of an entry or a snippet opens on "
    f"`{_verification_models._VERIFICATION_MARKER_PREFIX}`, "
    f"`{_verification_models._COMMAND_PREFIX}`, or `{_verification_models._EXIT_PREFIX}`."
)

# What separates an artifact's summary from the commands quoted under it.
_SUMMARY_BREAK = "\n\n"


@dataclass(frozen=True)
class HandedEvidence:
    """The current workflow evidence one reviewer is handed, as re-read.

    `current` is the record its settlement left; `artifact` is that evidence
    re-read at the comment the record names. The caller proved both current
    for the subject the reviewer is handed before building this.
    """

    current: _records.CurrentEvidence
    artifact: VerificationArtifact

    @property
    def revision(self) -> str:
        """The digest a reviewer names to reuse this evidence."""
        return self.current.content_revision


def _verification_block(
    handed: HandedEvidence | None, subject: _review_subjects.ReviewSubject | None,
) -> str:
    """Everything a reviewer of `subject` is told about verification, in the order it is read.

    The subject's head is the commit a RUN block has to name; a reviewer
    handed no head is told to name the one it checked out.
    """
    return "\n\n".join((
        _evidence_block(handed),
        _configured_block(),
        _declaration_contract(handed, "" if subject is None else subject.commit),
        _EVIDENCE_POLICY,
        _FAILURE_DIAGNOSTICS,
    ))


def _evidence_block(handed: HandedEvidence | None) -> str:
    """The current evidence quoted whole, or the note that none covers this subject."""
    if handed is None:
        return (
            "Workflow verification evidence:\nNo current workflow verification "
            "evidence covers this subject, so run the verification yourself."
        )
    current, artifact = handed.current, handed.artifact
    quoted = _quoted(f"{artifact.summary}{_SUMMARY_BREAK}{artifact.evidence}")
    return (
        f"Workflow verification evidence (revision `{_verification_models._REVISION_PREFIX}"
        f"{handed.revision}`, re-read in full by the orchestrator from PR "
        f"#{artifact.pr_number}, comment {current.comment_id}). It is the "
        "current evidence for exactly the head, requirements, and report above, "
        f"and {_commands_status(artifact)}:\n\n{quoted}"
    )


def _quoted(text: str) -> str:
    """`text` as a blockquote with every line quoted, whatever ends it.

    Split on every line ending rather than on the newline alone, as the
    artifact format's own fence check reads a transcript: a transcript may
    carry a bare carriage return, and the words after one start a line of
    their own wherever the prompt is shown -- left unquoted, they would read
    as the prompt's own text rather than the evidence's. Each line keeps the
    ending it had, so the quote less its prefixes is `text` exactly.
    """
    return "".join(f"> {line}" for line in text.splitlines(keepends=True))


def _commands_status(artifact: VerificationArtifact) -> str:
    """What the commands the artifact lists say, by their own exit statuses.

    Only about those commands: whether they are the ones this repository
    configures is the configuration's question, told apart below.
    """
    if not artifact.commands:
        return "it lists no command, so it is not evidence that anything passed"
    failed = ", ".join(
        f"`{ran.command}` (exit {ran.exit_status})"
        for ran in artifact.commands if ran.exit_status != 0
    )
    if not failed:
        return "every command it lists exited 0"
    return f"these commands it lists did NOT exit 0: {failed}"


def _configured_block() -> str:
    """What this repository configures as its verification."""
    commands = tuple(config.VERIFY_COMMANDS)
    if not commands:
        return (
            "This repository configures no verification commands "
            "(`VERIFY_COMMANDS` is empty), so no particular command is required "
            "and nothing the orchestrator runs is evidence that any check passed: "
            "run the checks this repository's own documentation requires of a change."
        )
    listed = ", ".join(f"`{command}`" for command in commands)
    return (
        "This repository's configured verification commands "
        f"(`VERIFY_COMMANDS`) are, in order: {listed}. An approval's "
        "declaration has to list each of them exactly as written here, with "
        "the exit status it returned, or reuse evidence that does; further "
        "commands may be listed beside them."
    )


def _declaration_contract(handed: HandedEvidence | None, commit: str) -> str:
    """The declaration a reviewer's final message has to carry above its verdict.

    The REUSED form is taught only beside evidence handed over, since a reuse
    of anything else -- a reviewer handed none included -- is read as stale.
    """
    models = _verification_models
    head = f"`{commit}`" if commit else "the commit `git rev-parse HEAD` names"
    named = commit or "<full commit id>"
    contract = (
        "Declare the verification this review relies on in your final message, "
        "ABOVE the VERDICT line, with every marker line alone on its own line "
        "and outside any code block. For commands you ran yourself in this "
        f"worktree on {head}:\n\n"
        f"  {models._VERIFICATION_RUN_MARKER} {named}\n"
        f"  {models._COMMAND_PREFIX} <the command itself, without the logging or status-capture plumbing "
        "you wrapped around it>\n"
        f"  {models._EXIT_PREFIX} <the command's own exit status, not that of logging or output processing "
        "you added>\n"
        "  <any output you quote, as plain lines with no code fences>\n"
        f"  {models._VERIFICATION_END_MARKER}\n\n"
        f"Repeat the {models._COMMAND_PREFIX} and {models._EXIT_PREFIX} lines, "
        "with any output below them, for every command in the order you ran "
        "them. List only commands you actually ran, each with the status it "
        "really returned; never estimate a result or copy one from the report. "
        "A configured command stays exactly as written, including any "
        "redirection it carries. "
        "If you save a command's output to a log, capture the command's own exit "
        "status before displaying the log: an added `tail` or `head` can hide a "
        "failure, and piping through `head` can stop the command early."
    )
    if handed is None:
        return contract
    return (
        f"{contract}\n\nOr, where the current evidence above covers what this "
        "change requires, reuse it instead of running it again, naming exactly "
        f"its revision:\n\n  {models._VERIFICATION_REUSED_MARKER} "
        f"{models._REVISION_PREFIX}{handed.revision}"
    )
