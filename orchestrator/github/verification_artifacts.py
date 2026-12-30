# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The workflow verification artifact a pull request carries, as one comment.

An artifact is the workflow's own evidence about a tested tree. It closes on
the orchestrator marker, stays out of the description, and is refused rather
than cut when it does not fit in one comment, as a developer report is and for
the same reasons (`developer_reports`). What a posted comment has to be to
count as one is in
`docs/security.md#what-a-trusted-pinned-record-still-cannot-license`.

It names four object ids rather than one, because evidence carried forward, the
round it answers, and the head that has moved since can be three different
commits, and an artifact that named only one of them could be read as current
when it is not.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

from orchestrator.github import (
    comments as _comments,
    verification_compact_artifacts as _compact,
    verification_evidence as _evidence,
)
from orchestrator.github.pinned_wire_format import MAX_PINNED_BODY
from orchestrator.typed_values import pinned_formats as _formats

# Closed by the delimiter after the receipt, as `developer_reports`' scope is.
_RECEIPT_SCOPE = "<!--orchestrator-verification-artifact:receipt={receipt}:"

_HEADER = _RECEIPT_SCOPE + (
    "pr={pr}:revision={revision}:source={source}:repository={repository}"
    ":tested={tested}:tree={tree}:head={head}:subject={subject}"
    ":requirements={requirements}:context={context}:content={content}-->"
)

_CLAIMED_HEADER = re.compile(
    "<!--orchestrator-verification-artifact"
    ":receipt=(?P<receipt>[A-Za-z0-9_.-]+):pr=(?P<pr>[0-9]+)"
    ":revision=(?P<revision>[0-9]+):source=(?P<source>[a-z-]+)"
    ":repository=(?P<repository>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)"
    ":tested=(?P<tested>[0-9a-f]+):tree=(?P<tree>[0-9a-f]+)"
    ":head=(?P<head>[0-9a-f]+):subject=(?P<subject>[0-9a-f]+)"
    ":requirements=(?P<requirements>[A-Za-z0-9_.-]+)"
    ":context=(?P<context>[A-Za-z0-9_.-]+):content=[0-9a-f]+-->",
)

# How each identity field has to be spelled, for `developer_reports`' reason.
_COUNT = re.compile("[1-9][0-9]*")
_OBJECT_ID = partial(_formats.is_hex_of, lengths=_formats.COMMIT_LENGTHS)
_TOKEN = re.compile("[A-Za-z0-9_.-]{1,128}")
_REPOSITORY = re.compile("[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")

# Every identity field, the type it is, and whether its text is spelled the one
# way.
_CARRIABLE = (
    ("repository", "repository", str, _REPOSITORY.fullmatch),
    ("pull request number", "pr_number", int, _COUNT.fullmatch),
    ("artifact revision", "artifact_revision", int, _COUNT.fullmatch),
    ("tested commit", "tested_sha", str, _OBJECT_ID),
    ("tested tree", "tested_tree", str, _OBJECT_ID),
    ("target head", "target_head", str, _OBJECT_ID),
    ("review subject", "review_subject", str, _OBJECT_ID),
    ("requirements revision", "requirements_revision", str, _TOKEN.fullmatch),
    ("verification context revision", "context_revision", str, _TOKEN.fullmatch),
    ("receipt", "receipt", str, _TOKEN.fullmatch),
)


@dataclass(frozen=True)
class VerificationArtifact:
    """One complete verification artifact and the identity it is published under.

    `receipt` names the publication transaction, as a developer report's does.

    `commands` is published in the order given; the header's digest is taken
    over exactly their rendering, so an artifact reads back equal to the one
    that was posted.

    Refused at construction, as `developer_reports.DeveloperReport` is.
    """

    repository: str
    pr_number: int
    source: _evidence.EvidenceSource
    tested_sha: str
    tested_tree: str
    target_head: str
    review_subject: str
    requirements_revision: str
    context_revision: str
    artifact_revision: int
    receipt: str
    commands: tuple[_evidence.VerifiedCommand, ...] = ()

    def __post_init__(self) -> None:
        refusal = _refusal(self)
        if refusal is not None:
            raise _evidence.ArtifactRefusedError(refusal)

    @property
    def receipt_scope(self) -> str:
        """The header prefix every comment published for this transaction carries."""
        return _RECEIPT_SCOPE.format(receipt=self.receipt)

    @property
    def evidence(self) -> str:
        """Every command this artifact reports with its exit status and the transcript it carries, rendered.

        The spelling its digest is taken over, and what a reviewer handed the
        evidence reads.
        """
        return _evidence.render_commands(self.commands)

    @property
    def content_revision(self) -> str:
        """The revision of this artifact's evidence: the SHA-256 of its exact bytes."""
        return _evidence.content_revision(self.commands)

    @property
    def summary(self) -> str:
        """The visible lines this artifact is published as: its outcome, revisions, witness, and provenance."""
        return _compact.summary(self)

    @property
    def header(self) -> str:
        """The hidden line ahead of the closing marker: this artifact's whole identity and its digest."""
        return _HEADER.format(
            receipt=self.receipt,
            pr=self.pr_number,
            revision=self.artifact_revision,
            source=self.source.value,
            repository=self.repository,
            tested=self.tested_sha,
            tree=self.tested_tree,
            head=self.target_head,
            subject=self.review_subject,
            requirements=self.requirements_revision,
            context=self.context_revision,
            content=self.content_revision,
        )

    @property
    def canonical_body(self) -> str:
        """The one body the compact format spells this artifact as, however long it comes out.

        Unbounded, because every comment read as an artifact is checked
        against it. The writer lays the one-comment bound over it
        (`render_verification_artifact`); here it would only make a reader
        depend on what the writer is willing to post now.
        """
        return _compact.canonical_body(self)


def render_verification_artifact(artifact: VerificationArtifact) -> str:
    """The one comment body `artifact` is published as, in the compact format.

    `ArtifactRefusedError` when that body would not fit in one comment.
    """
    body = artifact.canonical_body
    if len(body) > MAX_PINNED_BODY:
        raise _evidence.ArtifactRefusedError(
            f"the artifact renders to {len(body)} characters, past the "
            f"{MAX_PINNED_BODY} one comment holds",
        )
    return body


def verification_artifact_from_comment(
    comment: Any, *, bot_login: str | None,
) -> VerificationArtifact | None:
    """The artifact one pull-request comment is, or None when it is not one of ours.

    Ours by author (`comments.authored_by_us`), and an artifact by exact
    re-rendering in the compact format. The identity is read back out of the
    header and the commands are decoded from the hidden payload, never from
    anything the comment shows, and both are spelled again in the canonical
    body; anything but the same body -- a tampered payload, no payload at all,
    commands shown in its place, a stale digest, a witness or a status swapped in
    the summary, text appended after the marker -- is not an artifact. Nor is one
    whose header claims a number of more digits than Python converts, which no
    rendering wrote.

    Every one of those answers None. This is the question asked OF somebody
    else's comment, on a thread anybody can post to, so nothing a comment says
    about itself may leave by an exception -- including the claim that
    reconstructs past what a comment holds, which a body short enough to have
    been posted still makes once its own summary is replaced.
    """
    body = getattr(comment, "body", None)
    if not isinstance(body, str) or len(body) > MAX_PINNED_BODY:
        return None
    claimed = _CLAIMED_HEADER.search(body)
    if claimed is None or not _comments.authored_by_us(comment, bot_login=bot_login):
        return None
    artifact = _claimed_artifact(claimed, _compact.commands_in(body, claimed.start()))
    if artifact is None or artifact.canonical_body != body:
        return None
    return artifact


def _claimed_artifact(
    claimed: re.Match, commands: tuple[_evidence.VerifiedCommand, ...] | None,
) -> VerificationArtifact | None:
    """The artifact a header claims beside `commands`, before anything checks that it is one.

    None when nothing could be built at all: a witness this format does not
    name, a count too long to convert, evidence no payload carried, or an
    identity the header could carry but this format refuses.
    """
    fields = claimed.groupdict()
    try:
        return VerificationArtifact(
            repository=fields["repository"],
            pr_number=int(fields["pr"]),
            source=_evidence.EvidenceSource(fields["source"]),
            tested_sha=fields["tested"],
            tested_tree=fields["tree"],
            target_head=fields["head"],
            review_subject=fields["subject"],
            requirements_revision=fields["requirements"],
            context_revision=fields["context"],
            artifact_revision=int(fields["revision"]),
            receipt=fields["receipt"],
            commands=commands,
        )
    except ValueError:
        # A refusal, which is one, or a value no rendering could have written.
        return None


def _refusal(artifact: VerificationArtifact) -> str | None:
    """Why `artifact` is refused at construction, or None when it is not."""
    uncarriable = [
        field_name
        for field_name, attribute, expected, spelling in _CARRIABLE
        if not _spelled(getattr(artifact, attribute), expected, spelling)
    ]
    if uncarriable:
        return f"the {uncarriable[0]} cannot be carried in an artifact header"
    if not isinstance(artifact.source, _evidence.EvidenceSource):
        return "the evidence source is not a witness this format names"
    if not isinstance(artifact.commands, tuple) or not all(
        isinstance(ran, _evidence.VerifiedCommand) for ran in artifact.commands
    ):
        return "the artifact does not carry a tuple of reported commands"
    return None


def _spelled(claimed: Any, expected: type, spelling: Callable[[str], object]) -> bool:
    """Whether one identity field is its own type and spelled the one way.

    `bool` is excluded from every count, since it is an `int` Python would
    render as `True` and no header ever carried.
    """
    if isinstance(claimed, bool) or not isinstance(claimed, expected):
        return False
    return bool(spelling(str(claimed)))
