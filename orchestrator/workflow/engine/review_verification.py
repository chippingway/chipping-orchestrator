# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read a reviewer's verification declaration, and only out of a run that completed.

`_verification_outcome_of_run` refuses a run that did not complete before it
reads the message for a declaration, so a partial transcript or a provider's
error text is never read as verification anybody finished.

What a declaration spells, and where its lines stand, is "The reviewer
verification contract" at
`docs/workflow.md#reviewer-verification-contract-in-reviewer-prompts`. Its marker
lines are read as strictly as `report_markers` reads the report's. Unlike
the report, the declaration need not end the message, since the reviewer's
verdict line closes it. The two share no text, though -- a verdict the verdict
reader would accept inside the declaration is MALFORMED, so accepted evidence
never holds the verdict.

A command is kept without the spaces and tabs around it, and the output without
the blank lines framing it. What follows a bare carriage return is dropped too
on a command line, an exit line, an output line right above the next step, and
each line at the top of the output with nothing before one.
"""
from __future__ import annotations

import re
from types import MappingProxyType

from orchestrator.agents import provider_failures as _provider_failures
from orchestrator.agents.models import AgentResult
from orchestrator.typed_values import pinned_formats as _formats
from orchestrator.workflow.engine import (
    completion_verdicts as _completion_verdicts,
    report_fences as _fences,
    review_verification_models as _models,
)

# The contract's own lines and each near miss, as `report_markers` finds them.
_MARKER_LINE_RE = re.compile(
    rf"^[ \t]*{re.escape(_models._VERIFICATION_MARKER_PREFIX)}[^\r\n]*",
    re.MULTILINE,
)

_LINE_RE = re.compile(r"^[^\r\n]*", re.MULTILINE)

# The indentation `report_markers` takes a marker line at.
_MARKER_INDENT = " {0,3}"

# Git names an object with a full SHA-1 or SHA-256 hex digest; an abbreviated
# one names no commit for certain. The line is matched for its hex run, and the
# run is held to the shared whole object-id shape the pinned commit readers
# hold a commit to, so a RUN line names exactly the commits they accept.
_RUN_LINE_RE = re.compile(
    rf"{_MARKER_INDENT}{re.escape(_models._VERIFICATION_RUN_MARKER)}[ \t]+"
    r"(?P<commit>[0-9a-f]+)[ \t]*",
)

_END_LINE_RE = re.compile(
    rf"{_MARKER_INDENT}{re.escape(_models._VERIFICATION_END_MARKER)}[ \t]*",
)

_REUSED_LINE_RE = re.compile(
    rf"{_MARKER_INDENT}{re.escape(_models._VERIFICATION_REUSED_MARKER)}[ \t]+"
    rf"{re.escape(_models._REVISION_PREFIX)}(?P<revision>[0-9a-f]{{64}})[ \t]*",
)

# A line of a block opening on a step keyword, whatever follows it.
_STEP_LINE_RE = re.compile(
    rf"[ \t]*(?P<keyword>{re.escape(_models._COMMAND_PREFIX)}|{re.escape(_models._EXIT_PREFIX)})",
)

_COMMAND_LINE_RE = re.compile(
    rf"{_MARKER_INDENT}{re.escape(_models._COMMAND_PREFIX)}[ \t]+"
    r"(?P<command>[^ \t](?:.*[^ \t])?)[ \t]*",
)

# A POSIX exit status: 0 through 255, spelled without leading zeros.
_EXIT_LINE_RE = re.compile(
    rf"{_MARKER_INDENT}{re.escape(_models._EXIT_PREFIX)}[ \t]+"
    r"(?P<status>25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])[ \t]*",
)

# What a line may hold and still be blank; a no-break space is text.
_BLANKS = " \t"

# Each line of a RUN block reads as one letter, so the block's grammar is a
# pattern over them: blank lines, then one or more steps -- a command line, the
# exit line right below it, and whatever blank or output lines follow. A step
# line `report_fences` finds a code fence may enclose reads as a letter no step admits.
_BLANK_KIND = "b"
_OUTPUT_KIND = "o"
_FENCED_KIND = "f"
_COMMAND_KIND = "c"
_EXIT_KIND = "e"
_STEP_KINDS = MappingProxyType({
    _models._COMMAND_PREFIX: _COMMAND_KIND,
    _models._EXIT_PREFIX: _EXIT_KIND,
})
_STEP_SHAPE_RE = re.compile(f"{_COMMAND_KIND}{_EXIT_KIND}[{_BLANK_KIND}{_OUTPUT_KIND}]*")
_BLOCK_SHAPE_RE = re.compile(f"{_BLANK_KIND}*(?:{_STEP_SHAPE_RE.pattern})+")

# A step's output within its lines, as `report_markers._REPORT_SPAN_RE` takes a report.
_OUTPUT_SPAN_RE = re.compile(
    r"^[ \t]*[^ \t\r\n](?:[\s\S]*[^ \t\r\n])?[^\r\n]*", re.MULTILINE,
)


def _verification_outcome_of_run(
    agent_result: AgentResult, subject: _models._VerificationSubject,
) -> _models._VerificationOutcome:
    """The verification `agent_result` declares about `subject`, or why none.

    The run is judged before its message, in the developer report reader's
    order: a launch that never started has no output to judge, and an
    interrupted or timed-out run is refused as that whatever its exit code.
    """
    shortfalls = (
        (not agent_result.invoked, _models._VerificationRefusal.NOT_INVOKED),
        (agent_result.interrupted, _models._VerificationRefusal.INTERRUPTED),
        (agent_result.timed_out, _models._VerificationRefusal.TIMED_OUT),
        (
            _provider_failures.is_transient_provider_failure(agent_result),
            _models._VerificationRefusal.PROVIDER_FAILURE,
        ),
        (agent_result.exit_code != 0, _models._VerificationRefusal.NONZERO_EXIT),
    )
    refusal = next(
        (shortfall for fell_short, shortfall in shortfalls if fell_short), None,
    )
    if refusal is not None:
        return refusal
    return _parse_verification_outcome(
        agent_result.last_message, subject, agent_result.session_id,
    )


def _parse_verification_outcome(
    last_message: str,
    subject: _models._VerificationSubject,
    session_id: str | None = None,
) -> _models._VerificationOutcome:
    """The declaration a completed reviewer run's `last_message` makes.

    `MISSING` when no line opens on the prefix; `MALFORMED` when one does but
    the message holds no single well-formed declaration outside what `report_fences` reads as fenced;
    `STALE` when it holds one about something other than `subject`. An accepted
    declaration is sourced to `session_id`, the reviewer run that wrote it.
    """
    text = last_message or ""
    markers = tuple(_MARKER_LINE_RE.finditer(text))
    if not markers:
        return _models._VerificationRefusal.MISSING
    fenced = _fences._fenced_line_starts(text)
    if any(marker.start() in fenced for marker in markers):
        return _models._VerificationRefusal.MALFORMED
    source = _models._ReviewerSource(session_id, subject.commit)
    if len(markers) == 1:
        return _reused_verification(markers[0].group(), subject, source)
    if len(markers) == 2:
        return _fresh_verification(text, markers, fenced, source)
    return _models._VerificationRefusal.MALFORMED


def _reused_verification(
    line: str,
    subject: _models._VerificationSubject,
    source: _models._ReviewerSource,
) -> _models._ReusedVerification | _models._VerificationRefusal:
    reused = _REUSED_LINE_RE.fullmatch(line)
    if reused is None:
        return _models._VerificationRefusal.MALFORMED
    revision = reused.group("revision")
    if revision != subject.evidence_revision:
        return _models._VerificationRefusal.STALE
    return _models._ReusedVerification(source, revision)


def _fresh_verification(
    text: str,
    markers: tuple[re.Match[str], ...],
    fenced: frozenset[int],
    source: _models._ReviewerSource,
) -> _models._FreshVerification | _models._VerificationRefusal:
    """The commands a RUN block between the two `markers` lists.

    The block is the lines strictly between the marker lines. One listing no
    command is no verification, as an empty report block is no report
    (`report_markers._ready_report`). One naming no whole object id is none
    either.
    """
    opening, closing = markers
    run = _RUN_LINE_RE.fullmatch(opening.group())
    if run is None or _END_LINE_RE.fullmatch(closing.group()) is None:
        return _models._VerificationRefusal.MALFORMED
    if _completion_verdicts._VERDICT_RE.search(text, opening.start(), closing.end()):
        return _models._VerificationRefusal.MALFORMED
    lines = tuple(_LINE_RE.finditer(text, opening.end(), closing.start()))
    commands = _reported_commands(text, lines, fenced)
    if not commands or not _formats.is_hex_of(run.group("commit"), _formats.COMMIT_LENGTHS):
        return _models._VerificationRefusal.MALFORMED
    if run.group("commit") != source.commit:
        return _models._VerificationRefusal.STALE
    return _models._FreshVerification(source, commands)


def _reported_commands(
    text: str,
    lines: tuple[re.Match[str], ...],
    fenced: frozenset[int],
) -> tuple[_models._ReportedCommand, ...]:
    """Each step of the block's `lines`, or none when any is out of shape."""
    shape = "".join(_line_kind(line, fenced) for line in lines)
    if _BLOCK_SHAPE_RE.fullmatch(shape) is None:
        return ()
    reported = tuple(
        _reported_command(text, lines[slice(*step.span())])
        for step in _STEP_SHAPE_RE.finditer(shape)
    )
    return () if None in reported else reported


def _line_kind(line: re.Match[str], fenced: frozenset[int]) -> str:
    """The letter a RUN block's `line` reads as in the block's shape."""
    step = _STEP_LINE_RE.match(line.group())
    if step is None:
        return _OUTPUT_KIND if line.group().strip(_BLANKS) else _BLANK_KIND
    if line.start() in fenced:
        return _FENCED_KIND
    return _STEP_KINDS[step.group("keyword")]


def _reported_command(
    text: str, step: tuple[re.Match[str], ...],
) -> _models._ReportedCommand | None:
    """One step read from its command line, its exit line, and the output
    lines below them, or None when either keyed line is out of shape."""
    exit_line, last_line = step[1], step[-1]
    command = _COMMAND_LINE_RE.fullmatch(step[0].group())
    status = _EXIT_LINE_RE.fullmatch(exit_line.group())
    if command is None or status is None:
        return None
    output = _OUTPUT_SPAN_RE.search(text, exit_line.end(), last_line.end())
    return _models._ReportedCommand(
        command.group("command"),
        int(status.group("status")),
        "" if output is None else output.group(),
    )
