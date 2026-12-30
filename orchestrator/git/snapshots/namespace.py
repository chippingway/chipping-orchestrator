# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which ref one generation's snapshot is, and what may not be one.

String policy that loads neither the git transports nor the configuration,
since the lineage reader consults it on every pinned read
(`tests/git/snapshots/test_imports.py`). Why a snapshot is a custom ref rather
than a branch is in `docs/workflow.md#the-size-gate-and-the-late-adjudication`
("What a cleared split actually does"), and why the name of this host's copy
carries its repository is in `docs/security.md#the-snapshot-ref-namespace`.
"""
from __future__ import annotations

import re

from orchestrator.typed_values import pinned_values as _pinned_values

# The namespace one snapshot ref is written under. `refs/orchestrator/` is a
# root outside GitHub's own layout, and `late-split/` says which of this
# orchestrator's mechanisms owns the refs beneath it.
SNAPSHOT_NAMESPACE = "refs/orchestrator/late-split"

# The one shape a snapshot ref may take, anchored whole. Three numbers, in the
# order a reader walks a lineage: which issue was split, which cycle of it, and
# which generation inside that cycle.
_SNAPSHOT_REF_RE = re.compile(
    r"\Arefs/orchestrator/late-split"
    r"/issue-(?:[1-9][0-9]*)"
    r"/cycle-(?:[1-9][0-9]*)"
    r"/gen-(?:0|[1-9][0-9]*)\Z",
)

# Where a fetched snapshot lands in the clone the worktrees share. A separate
# root from the remote namespace, because these are this host's copies rather
# than what any remote holds, and because a reclamation has to be able to say
# which of the two it is deleting.
LOCAL_SNAPSHOT_NAMESPACE = "refs/orchestrator/late-split-local"

# The one shape a local snapshot ref may take: the repository it came from,
# then the remote ref's own three numbers.
_LOCAL_SNAPSHOT_REF_RE = re.compile(
    r"\Arefs/orchestrator/late-split-local"
    r"/(?:[A-Za-z0-9][A-Za-z0-9._-]*)"
    r"/issue-(?:[1-9][0-9]*)"
    r"/cycle-(?:[1-9][0-9]*)"
    r"/gen-(?:0|[1-9][0-9]*)\Z",
)

# How long a snapshot ref may be. Well past what three real identities
# produce and far short of any path limit, so a number nobody wrote cannot
# become a ref nobody can delete.
MAX_SNAPSHOT_REF = 200

# How long the repository segment of a local ref may be. Configuration bounds
# a slug at nothing, so the caller is required to hand over a segment already
# inside this (`mirrors._repository_segment`).
MAX_REPOSITORY_SEGMENT = 64

# How long a LOCAL snapshot ref may be: the remote name it mirrors, the
# namespace prefix that differs, and a bounded repository segment. Derived
# rather than restated, so widening either input cannot leave a shape the
# builder assembles and the recognizer rejects.
MAX_LOCAL_SNAPSHOT_REF = (
    MAX_SNAPSHOT_REF + MAX_REPOSITORY_SEGMENT + len("-local") + 1
)


# What a numeric component of a ref may be, in the two shapes this namespace
# has: the floor a value sits at, and the noun a refusal names it as. An
# identity floors at 1, because `issue-0` names no issue and `cycle-0` no
# cycle; the generation counter floors at 0, because a cycle that froze a
# candidate before adjudicating it is generation zero.
_IDENTITY = (1, "an identity")
_COUNTER = (0, "a counter")


class InvalidSnapshotRef(Exception):
    """A value is not a ref this domain may create, prove, or reclaim."""


def snapshot_ref(*, issue_number: int, cycle_id: int, generation: int) -> str:
    """Return the one ref this generation's snapshot is written under.

    Deterministic, so the tick after one that died behind the push re-derives
    the same name from the same frozen record.

    Raises rather than returning a best effort. The identities arrive from a
    pinned comment, so a damaged one would otherwise be interpolated into a ref
    this domain then pushed and could not recognize again.
    """
    issue = _number(issue_number, name="issue_number", kind=_IDENTITY)
    cycle = _number(cycle_id, name="cycle_id", kind=_IDENTITY)
    gen = _number(generation, name="generation", kind=_COUNTER)
    built = f"{SNAPSHOT_NAMESPACE}/issue-{issue}/cycle-{cycle}/gen-{gen}"
    if not is_snapshot_ref(built):
        raise InvalidSnapshotRef("the assembled ref is not in the namespace")
    return built


def local_snapshot_ref(*, ref: str, repository: str) -> str:
    """Return the local ref one repository's fetched snapshot lands under.

    `repository` is a ref-safe segment within `MAX_REPOSITORY_SEGMENT`, supplied
    by the caller because sanitizing a slug into one is the branch namespace's
    own contract. Two repositories handed one segment share the ref.

    Raises rather than returning a best effort, for the reason the remote
    builder does: the value is what a fetch writes and a reclamation deletes,
    so a segment that is not one this domain may hold must not become a ref it
    then cannot recognize.
    """
    if not is_snapshot_ref(ref):
        raise InvalidSnapshotRef("not a snapshot ref")
    if len(repository) > MAX_REPOSITORY_SEGMENT:
        raise InvalidSnapshotRef("the repository segment is not bounded")
    built = ref.replace(
        SNAPSHOT_NAMESPACE, f"{LOCAL_SNAPSHOT_NAMESPACE}/{repository}", 1,
    )
    if not is_local_snapshot_ref(built):
        raise InvalidSnapshotRef("the repository segment is not usable")
    return built


def is_local_snapshot_ref(ref: object) -> bool:
    """Whether a value has the shape of a local snapshot ref, within `MAX_LOCAL_SNAPSHOT_REF`."""
    if not isinstance(ref, str) or len(ref) > MAX_LOCAL_SNAPSHOT_REF:
        return False
    return _LOCAL_SNAPSHOT_REF_RE.match(ref) is not None


def is_snapshot_ref(ref: object) -> bool:
    """Whether a value has the shape `snapshot_ref` builds.

    A ref outside the namespace is somebody else's -- a branch, a tag, a
    pull-request ref -- and none of this domain's to create, prove, or delete.
    """
    if not isinstance(ref, str) or len(ref) > MAX_SNAPSHOT_REF:
        return False
    return _SNAPSHOT_REF_RE.match(ref) is not None


def _number(given: object, *, name: str, kind: tuple[int, str]) -> int:
    """Return the number a ref component is built from, or refuse the ref.

    The numeric policy is a check rather than a conversion on purpose:
    `int(...)` accepts `True`, `2.9`, and `"41"`, and these fields are read
    back out of a pinned comment a human can edit -- so a converting builder
    would name a ref after whatever was typed.
    """
    least, noun = kind
    if not _pinned_values.whole_number(given) or given < least:
        raise InvalidSnapshotRef(f"{name} is not {noun}")
    return given
