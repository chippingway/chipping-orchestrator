# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A workflow's text, cut into the jobs GitHub runs and the steps each one takes.

Nothing in the tree runs these files -- GitHub does -- so the checks that ask
what one job does hold the text GitHub receives, read by the indent each key
sits at: a job id a plain `id:` two spaces under `jobs:`, its `steps:` four, a
step six, and each step key a plain `key:` after the step's `- ` or eight
spaces in; a workflow laying its jobs or steps out any other way is refused. A
comment line no deeper than a step's keys is YAML's own and left out, so a
comment naming a command is not read as a job running it. Deeper comment lines
and blank lines stay, since a block scalar holds them: a folded block reads a
blank line as a line break, and folds a `#` line into the command after it.
"""
from __future__ import annotations

import re
import textwrap
from functools import partial
from itertools import takewhile
from pathlib import Path
from types import MappingProxyType

_WORKFLOW_DIR = Path(__file__).resolve().parents[2] / ".github" / "workflows"
_ENCODING = "utf-8"
_JOBS_KEY = "jobs:"
_JOB = re.compile(r"^ {2}([\w-]+):(?:[ \t]+#.*)?$", re.MULTILINE)
# A line at a job id's depth that opens a job any way but that plain `id:`: a
# quoted id, an alias, or a flow mapping would otherwise drop out of every job
# or read as part of the job above it.
_UNREAD_JOB = re.compile(r"^(?! {2}[\w-]+:(?:[ \t]+#.*)?$) {1,2}\S", re.MULTILINE)
# A line inside the section above it: indented, or blank.
_NESTED = re.compile(r"^(?:\s|$)")
_UNREAD = re.compile(r"^ {0,8}#")
_STEP_START = "\n      - "
# Every `steps:` key under `jobs:`, and the one layout read here: the key four
# spaces in and its list six. Steps flush with their key, deeper, or in flow
# style would otherwise read as a job running nothing.
_STEPS = re.compile(r"^ *steps:", re.MULTILINE)
_READ_STEPS = re.compile(r"^ {4}steps:(?=\n(?:[ \t]*\n)*      - )", re.MULTILINE)
# A steps list laid out as read here, and a line in it opening a step or a
# step key any way but the plain `key:` the reader reads: a flow mapping, an
# alias, or a quoted key would otherwise read as a step running nothing.
_STEP_LIST = re.compile(r"^ {4}steps:\n((?:[ \t]*\n| {6}.*\n)*)", re.MULTILINE)
_UNREAD_STEP_KEY = re.compile(
    r"^(?: {6}-(?! [\w-]+:(?:[ \t]|$))| {8}(?![\w-]+:(?:[ \t]|$))\S)",
    re.MULTILINE,
)
# Where a step's next key starts: a line at a step key's indent or shallower,
# so whatever a `run: |` block holds stays with its key.
_STEP_KEY = re.compile(r"\n(?= {0,8}\S)")
_RUN = "run:"
# The `|` or `>` that opens a block scalar, with its chomping or indent flags.
_BLOCK_INDICATOR = re.compile(r"[|>][-+\d]*(?:\s+#.*)?")
_LITERAL = "|"
# A line break YAML folds into a space: one ending a line that starts with
# text, before another that does, rather than a blank or more-indented line.
_FOLDED_BREAK = re.compile(r"^(\S.*)\n(?=\S)", re.MULTILINE)
_FOLD = r"\1 "
# Where a comment cuts a plain scalar short: a `#` after whitespace, whatever
# quotes the shell would later read around it.
_PLAIN_COMMENT = re.compile(r"(?<!\S)#")
# A quoted flow scalar up to its closing quote, past which YAML allows only a
# comment; each quote it may open with, and how its content writes that quote.
_QUOTED_SCALAR = re.compile(
    r"'((?:[^']|'')*)'"
    r'|"((?:[^"\\]|\\.)*)"',
)
_QUOTE_ESCAPES = MappingProxyType({"'": "''", '"': r'\"'})
# A GitHub expression, which the runner replaces before any shell reads the
# script, and the separators, comment mark, and quotes that inside one
# separate, comment out, or quote nothing.
_EXPRESSION = re.compile(r"\$\{\{.*?\}\}", re.DOTALL)
_INERT = str.maketrans("|;&#\n'\"", "       ")
# A shell comment: `#` at the start of a line or after whitespace, to its end.
# A quoted string, or a character escaped anywhere but at a line break, is
# matched first, as group 1, and kept with the separators it holds as text made
# inert, so no `#`, `;`, `&`, `|`, or line break inside one comments out or ends
# a command; a backslash before a line break is left to continue the line.
_SHELL_COMMENT = re.compile(
    r"('[^']*'"
    r'|"(?:[^"\\]|\\.)*"'
    r"|\\[^\n])"
    r"|(?<!\S)#[^\n]*",
    re.DOTALL,
)
_QUOTED_INERT = str.maketrans("|;&\n", "    ")
_CONTINUATION = re.compile(r"\\\n")
# Where one shell command ends and the next starts.
_COMMAND_BREAK = re.compile(r"\n|;|&&|\|\|?")


def workflow_text(name: str) -> str:
    return (_WORKFLOW_DIR / name).read_text(encoding=_ENCODING)


def jobs(workflow: str) -> dict[str, str]:
    """Each job's own lines under `jobs:`, by its id, up to the next top-level key.

    A job opening any way but a plain `id:` two spaces in, whose steps sit
    anywhere but six spaces in, or whose step or step key opens any way but a
    plain `key:`, is refused with a `ValueError` rather than read as running
    nothing or as part of another job.
    """
    text = "\n".join(_job_lines(workflow))
    if _UNREAD_JOB.search(text):
        raise ValueError("A job opens with an id this reader does not read")
    unread = _UNREAD_STEP_KEY.search("".join(_STEP_LIST.findall(f"{text}\n")))
    if unread or _STEPS.findall(text) != _READ_STEPS.findall(text):
        raise ValueError("A job lists its steps in a layout this reader does not read")
    pieces = _JOB.split(text)
    names = pieces[1::2]
    blocks = pieces[2::2]
    return dict(zip(names, blocks, strict=True))


def run_commands(job: str) -> list[str]:
    """Each command the `run:` keys of `job`'s steps hand their shell, in order.

    Only `run:` content counts -- a step's name or inputs run nothing -- and a
    shell comment is dropped, so a command left after `#` is not read as run,
    while a `#` inside quotes or escaped is the shell's text and drops nothing.
    A command ends at a line break no backslash continues and at `;`, `&&`,
    `||`, or `|` outside quotes and escapes, so quoted words -- what `echo`
    prints -- stay part of their command rather than reading as a command of
    their own.
    Whitespace inside a command collapses to one space, so it reads the same
    on a `run:` line and in a `run: |` block. A GitHub `${{ }}` expression stays
    inside its command: no operator, `#`, or quote in it ends, comments out, or
    quotes one. Each step's script is read on its own, so a quote one leaves
    open quotes nothing in the next.
    """
    inert = partial(
        _EXPRESSION.sub,
        lambda found: found[0].translate(_INERT),
    )
    uncomment = partial(
        _SHELL_COMMENT.sub,
        lambda found: (found[1] or "").translate(_QUOTED_INERT),
    )
    scripts = (
        inert(_script(key))
        for step in job.split(_STEP_START)[1:]
        for key in _STEP_KEY.split(step)
        if key.strip().startswith(_RUN)
    )
    uncommented = "\n".join(map(uncomment, scripts))
    commands = _COMMAND_BREAK.split(_CONTINUATION.sub(" ", uncommented))
    return [" ".join(command.split()) for command in commands if command.strip()]


def step_lines(job: str, name: str) -> list[str]:
    """The lines of the step called `name` in `job`, from its `name:` up to the next step."""
    for block in job.split(_STEP_START)[1:]:
        if block.startswith(f"name: {name}\n"):
            return block.splitlines()
    raise LookupError(f"no step is called {name!r}")


def _job_lines(workflow: str) -> list[str]:
    """The lines under `jobs:` that GitHub reads, up to the next top-level key."""
    read = [line for line in workflow.splitlines() if not _UNREAD.match(line)]
    if _JOBS_KEY not in read:
        return []
    below = read[read.index(_JOBS_KEY) + 1:]
    return list(takewhile(_NESTED.match, below))


def _script(run_key: str) -> str:
    """The string a step's `run:` key hands its shell, as YAML reads the scalar.

    A `|` block keeps every line break, so each line is a command of its own; a
    `>` block folds each break between two lines at its indent into a space, so
    the lines it folds are one command.
    """
    scalar = run_key.strip().removeprefix(_RUN)
    head, _, body = scalar.strip().partition("\n")
    if not _BLOCK_INDICATOR.fullmatch(head):
        return _flow_scalar((head, *body.splitlines()))
    if head.startswith(_LITERAL):
        return textwrap.dedent(body)
    return _FOLDED_BREAK.sub(_FOLD, textwrap.dedent(body))


def _flow_scalar(lines: tuple[str, ...]) -> str:
    """A plain or quoted scalar's value: its lines folded into one, and a plain one cut at its first comment.

    A quoted one is read out of its quotes, past which only a comment may follow.
    """
    joined = "\n".join(line.strip() for line in lines)
    scalar = _FOLDED_BREAK.sub(_FOLD, joined)
    quoted = _QUOTED_SCALAR.match(scalar)
    if quoted is None:
        return _PLAIN_COMMENT.split(scalar, maxsplit=1)[0]
    quote = scalar[0]
    return quoted[quoted.lastindex].replace(_QUOTE_ESCAPES[quote], quote)
