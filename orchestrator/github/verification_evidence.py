# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a workflow verification artifact reports, and who witnessed it.

Evidence is a sequence of commands, rendered once, here, and its revision is
taken here over that rendering, so a revision settled under the hidden payload
(`verification_payloads`) is the revision under a reviewer's quote too.

A command whose text the rendering would show as something else is refused where
it is declared, which is the only place the two can still be told apart. A
transcript carrying the fence that closes it is one: closed early, the block
would show what follows as text outside the evidence, and let two different
sequences render alike and so share one revision. So is text carrying a receipt
marker of ours, for the reason `comments.carries_reserved_marker` gives.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from orchestrator.github import comments as _comments, developer_reports as _reports

# How one command's transcript is delimited. An info string, so GitHub renders
# the transcript as the plain text it is rather than guessing a language for it.
_FENCE = "```"
_OPENING_FENCE = f"{_FENCE}text"

_COMMAND_LINE = "`{command}` -- exit {exit_status}"
_TRANSCRIPT = f"\n\n{_OPENING_FENCE}\n{{output}}\n{_FENCE}"

_SEPARATOR = "\n\n"

# Spelled out, since a section listing nothing would read as a run that passed.
NOTHING_RAN = (
    "No verification command was configured, so none ran. This artifact "
    "records that absence and is not evidence that anything passed."
)

# The characters a command line may not carry: the delimiter it is rendered
# between, and either line ending that would make it two lines, a bare carriage
# return included, since GitHub breaks a line on one.
_UNRENDERABLE_IN_COMMAND = frozenset("`\n\r")


class ArtifactRefusedError(ValueError):
    """A workflow verification artifact this format will not publish, and why.

    One refusal type for the commands, their payload, and the artifact they go
    out in, because a caller publishing one has one thing to catch.
    """


class EvidenceSource(StrEnum):
    """Who witnessed the commands an artifact reports.

    ORCHESTRATOR_EXECUTED is this process reporting commands it spawned itself
    and watched exit. REVIEWER_REPORTED is a reviewer run's account of commands
    nobody here observed, carried exactly as the reviewer stated them and never
    presented as this orchestrator's own observation.
    """

    ORCHESTRATOR_EXECUTED = "orchestrator-executed"
    REVIEWER_REPORTED = "reviewer-reported"


@dataclass(frozen=True)
class VerifiedCommand:
    """One command an artifact reports, with the result it earned.

    `command` is the command line exactly as it was run or reported.
    `exit_status` is what it exited with, and `output` whatever transcript the
    artifact carries for it, neither redacted nor bounded here, or empty when it
    carries none.

    Its members' types, and that its text is one the rendering's format can
    carry, are checked at construction rather than at rendering, so no reading
    of a record can hand a caller a command that fails them. One that passes may
    still have no revision to publish, which is
    `verification_payloads.encode_evidence`'s to refuse; where Python cannot
    convert its status, `rendered` raises `ValueError`.
    """

    command: str
    exit_status: int
    output: str = ""

    def __post_init__(self) -> None:
        refusal = self._refusal()
        if refusal is not None:
            raise ArtifactRefusedError(refusal)

    @property
    def rendered(self) -> str:
        """This command, its exit status, and the transcript it carries."""
        line = _COMMAND_LINE.format(
            command=self.command, exit_status=self.exit_status,
        )
        if not self.output:
            return line
        return line + _TRANSCRIPT.format(output=self.output)

    def _refusal(self) -> str | None:
        """Why this command is refused at construction, or None when it is not."""
        if not self._typed():
            return "a reported command is not a command line, a status, and a transcript"
        if not self.command.strip() or _UNRENDERABLE_IN_COMMAND & set(self.command):
            return f"the command {self.command!r} cannot be rendered in an artifact"
        if any(_comments.carries_reserved_marker(text) for text in (self.command, self.output)):
            return "a reported command carries a receipt marker of this orchestrator's"
        if self._fenced():
            return "a reported transcript carries the fence that closes it"
        return None

    def _fenced(self) -> bool:
        """Whether a line of the transcript opens on the fence, which could close its block.

        At any indent, and behind every line ending Python reads, which is wider
        than the three GitHub breaks a line on -- a bare carriage return among
        them. Deliberately: refusing one transcript costs its producer a
        sanitizing pass, while missing one leaves a rendering showing content
        the evidence never reported.
        """
        return any(
            line.lstrip().startswith(_FENCE)
            for line in self.output.splitlines()
        )

    def _typed(self) -> bool:
        """Whether each member is of its own type, `bool` excluded from the status."""
        return (
            isinstance(self.command, str)
            and isinstance(self.output, str)
            and isinstance(self.exit_status, int)
            and not isinstance(self.exit_status, bool)
        )


def render_commands(commands: tuple[VerifiedCommand, ...]) -> str:
    """The evidence section an artifact's commands render as, or the absence of one."""
    if not commands:
        return NOTHING_RAN
    return _SEPARATOR.join(ran.rendered for ran in commands)


def content_revision(commands: tuple[VerifiedCommand, ...]) -> str:
    """The revision of one evidence section: the SHA-256 of its exact rendering."""
    return _reports.content_digest(render_commands(commands))
