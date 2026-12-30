# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The compact verification artifact format: a concise summary over hidden evidence.

What the summary says and what stays hidden is in
`docs/workflow.md#reviewer-verification-contract-in-reviewer-prompts` ("The
reviewer verification contract"). The commands travel in the payload
`verification_payloads` encodes, so a pull request's conversation does not
scroll past every transcript.

Evidence of no check at all is said to be no evidence, for the reason
`verification_evidence.NOTHING_RAN` gives, and a head the checks did not run on is
named a carry, so it does not read as the commit they ran on.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import TYPE_CHECKING

from orchestrator.github import (
    comments as _comments,
    verification_evidence as _evidence,
    verification_payloads as _payloads,
)

if TYPE_CHECKING:
    from orchestrator.github.verification_artifacts import VerificationArtifact

_HIDDEN_OPENER = "<!--orchestrator-verification-evidence "

_HIDDEN_EVIDENCE = f"{_HIDDEN_OPENER}{{payload}}-->"

# The payload is taken up to the first angle bracket, which the codec never
# writes, so the comment's own terminator is the one that closes it.
_HIDDEN_PAYLOAD = re.compile(f"{re.escape(_HIDDEN_OPENER)}(?P<payload>[^<>]*)-->")

_SUMMARY = (
    "### :microscope: Workflow verification artifact, revision {revision}\n\n"
    "{status}\n\n"
    "- **Source:** {source}\n"
    "- **Evidence revision:** `sha256:{content}`\n"
    "- **Tested commit:** `{tested}` (tree `{tree}`)\n"
    "- **Target head:** {head}\n\n"
    "Every recorded command, its exit status, and its complete output are kept "
    "in this comment's hidden evidence payload. This artifact supersedes every "
    "lower-numbered verification artifact on this pull request."
)

_PASSED = ":heavy_check_mark: **Passed:** {total} of {total} recorded checks exited 0."

_FAILED = ":x: **Failed:** {failed} of {total} recorded checks did not exit 0."

_ABSENT = (
    ":warning: **Not verified:** no check ran, so this artifact records that "
    "absence and is not evidence that anything passed."
)

_SOURCE: Mapping[_evidence.EvidenceSource, str] = MappingProxyType({
    _evidence.EvidenceSource.ORCHESTRATOR_EXECUTED: (
        ":robot: orchestrator-executed. This orchestrator ran the checks itself "
        "and observed the status each exited with."
    ),
    _evidence.EvidenceSource.REVIEWER_REPORTED: (
        ":eyes: reviewer-reported. A reviewer run reported the checks; this "
        "orchestrator did not observe them run."
    ),
})

_TESTED_HEAD = "`{head}`, the tested commit itself."

_CARRIED_HEAD = (
    "`{head}`, an equivalent-tree carry: a different commit proved to carry "
    "the same tree. The checks ran on the tested commit, not on this head."
)

_SEPARATOR = "\n\n"


def summary(artifact: VerificationArtifact) -> str:
    """The visible lines `artifact` is published as: its outcome, revisions, witness, and provenance."""
    head = _TESTED_HEAD if artifact.tested_sha == artifact.target_head else _CARRIED_HEAD
    return _SUMMARY.format(
        revision=artifact.artifact_revision,
        status=_status(artifact.commands),
        source=_SOURCE[artifact.source],
        content=artifact.content_revision,
        tested=artifact.tested_sha,
        tree=artifact.tested_tree,
        head=head.format(head=artifact.target_head),
    )


def canonical_body(artifact: VerificationArtifact) -> str:
    """The one body this format spells `artifact` as, however long it comes out.

    The payload is encoded first, so evidence with no revision to name is
    `ArtifactRefusedError` -- the codec's refusal -- before the summary would
    name one.
    """
    hidden = _HIDDEN_EVIDENCE.format(payload=_payloads.encode_evidence(artifact.commands))
    return _SEPARATOR.join((
        summary(artifact), hidden, artifact.header, _comments.ORCHESTRATOR_COMMENT_MARKER,
    ))


def commands_in(body: str, header_at: int) -> tuple[_evidence.VerifiedCommand, ...] | None:
    """The commands the payload ahead of the header at `header_at` decodes to, or None for anything else.

    Only a candidate, as every reading of a body is: the caller spells the
    whole artifact again and keeps it only when that comes back byte for byte.
    """
    hidden = _HIDDEN_PAYLOAD.search(body, 0, header_at)
    if hidden is None:
        return None
    return _payloads.decode_evidence(hidden["payload"])


def _status(commands: tuple[_evidence.VerifiedCommand, ...]) -> str:
    """Whether the recorded checks passed, failed, or never ran, by their own exit statuses."""
    if not commands:
        return _ABSENT
    failed = sum(1 for ran in commands if ran.exit_status != 0)
    if failed:
        return _FAILED.format(failed=failed, total=len(commands))
    return _PASSED.format(total=len(commands))
