# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The identities a late generation is keyed by, and the content it re-reads.

Two kinds of identity sit together because both answer "is this the same thing
the last tick was working on". The monotonic pair -- a cycle and a generation
-- never repeats a number, so an audit record, a child's lineage, and a
restarted issue's predecessor link all name one attempt and only ever move
forward; the local fingerprints answer the same question about human content,
so a title/body edit and a trusted answer arriving after the late baseline are
told apart from each other rather than collapsed into one "something changed".

Which content goes in is the caller's; both digests are taken here as SHA-256
over the parts joined by a NUL, which no comment body can contain, so two
pieces of content cannot be concatenated into a third that hashes the same.
It also owns a child's depth under `MAX_LINEAGE_DEPTH` and the bounded,
name-free print of a ledger entry that telemetry carries.

What the late gate keys and re-reads with these is in
`docs/state-machine.md#pinned-state` ("Late generation state").
"""
from __future__ import annotations

import hashlib
from collections.abc import Iterable

from orchestrator.typed_values import pinned_values as _pinned_values
from orchestrator.workflow.late_split.models import MAX_LINEAGE_DEPTH
from orchestrator.workflow.late_split.obligations import LateResource

# How much of the digest a telemetry record carries. Long enough that two
# resources of one generation cannot collide in practice, short enough to stay
# a bounded label rather than a second identifier of its own.
RESOURCE_FINGERPRINT_LENGTH = 12


class LineageDepthExceeded(Exception):
    """A child was asked for at or past `MAX_LINEAGE_DEPTH`."""


def next_identity(current: int | None) -> int:
    """Return the next value of a monotonic identity.

    One helper for both the cycle and the generation, because they are the
    same contract: an absent, non-positive, or unreadable predecessor starts
    at 1, and every other predecessor is followed by exactly one more.

    A predecessor that is not a whole number is not one this ever counted, so
    it starts the sequence rather than being converted into a number nothing
    wrote -- `True` is not cycle 1, and 2.9 is not cycle 2.
    """
    previous = current if _pinned_values.whole_number(current) else 0
    return max(previous, 0) + 1


def child_lineage_depth(depth: int | None) -> int:
    """Return the depth a child of a generation at `depth` is born at.

    Raises `LineageDepthExceeded` at the bound rather than returning a depth
    past it, and so does a depth that is unknown or not a whole number.
    """
    if not _pinned_values.whole_number(depth) or not 0 <= depth < MAX_LINEAGE_DEPTH:
        raise LineageDepthExceeded(
            f"lineage depth {depth} may not split; "
            f"the bound is {MAX_LINEAGE_DEPTH}",
        )
    return depth + 1


def title_body_fingerprint(title: str, body: str) -> str:
    """Return the fingerprint of an issue's declared scope as humans wrote it.

    Title and body only: this is the half of human content that redefines what
    the frozen candidate was supposed to be.
    """
    return _digest((title, body))


def comment_fingerprint(bodies: Iterable[str]) -> str:
    """Return the fingerprint of the trusted conversation a baseline covers."""
    return _digest(tuple(bodies))


def resource_fingerprint(resource: LateResource) -> str:
    """Return a bounded, name-free identifier for one ledger entry.

    Taken over the kind as well as the target so two entries that happen to
    share a target string -- a branch and a ref spelled the same -- are still
    two resources, and truncated because a telemetry record needs to tell them
    apart rather than to reconstruct either.
    """
    digest = _digest((str(resource.kind), resource.target))
    return digest[:RESOURCE_FINGERPRINT_LENGTH]


def _digest(parts: tuple[str, ...]) -> str:
    """SHA-256 over the parts joined by a separator none of them can hold."""
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()
