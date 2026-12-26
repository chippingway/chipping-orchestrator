# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The one oversized candidate an operator authorized to publish as it stands.

It owns the `late_override_*` group, bound to the exact candidate SHA a human
read: the frozen base it was read over, the digest of the contribution between
them and the scheme it was taken under, the measurement that made the
candidate oversized, and the comment the authorization was made in. The group
is read whole or not at all and written whole in one statement.

What the record does not do is publish anything. It is durable evidence, and
what a candidate publishes under is decided where publications are. Why every
term is recorded, what a damaged member costs, and why the group outlives a
cleared generation are in `docs/state-machine.md#pinned-state` ("Late
generation state").
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from types import MappingProxyType

from orchestrator.git.measurement.models import FINGERPRINT_FORMAT
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values

# The commit an operator authorized and the base it was authorized over.
LATE_OVERRIDE_CANDIDATE_SHA = "late_override_candidate_sha"

LATE_OVERRIDE_BASE_SHA = "late_override_base_sha"

# What that pair contributes, and the scheme the digest was taken under.
LATE_OVERRIDE_FINGERPRINT = "late_override_fingerprint"

LATE_OVERRIDE_FINGERPRINT_FORMAT = "late_override_fingerprint_format"

# The reading that made the candidate oversized: what it adds, and the ceiling
# it was counted against.
LATE_OVERRIDE_ADDITIONS = "late_override_additions"

LATE_OVERRIDE_THRESHOLD = "late_override_threshold"

# The comment the authorization was made in, which is what makes it
# attributable.
LATE_OVERRIDE_COMMENT_ID = "late_override_comment_id"

# What each recorded hex field has to be, at its exact length: both ends of the
# authorized diff are whole git object ids, and the fingerprint is a whole
# digest.
_HEX_SHAPES = MappingProxyType({
    LATE_OVERRIDE_CANDIDATE_SHA: _formats.COMMIT_LENGTHS,
    LATE_OVERRIDE_BASE_SHA: _formats.COMMIT_LENGTHS,
    LATE_OVERRIDE_FINGERPRINT: _formats.DIGEST_LENGTHS,
})

# Everything one authorization leaves on the pinned comment, taken as one
# group because it is written, read, and dropped as one: a record short of any
# member describes a bypass this issue cannot show the terms of.
_OVERRIDE_KEYS = (
    *_HEX_SHAPES,
    LATE_OVERRIDE_FINGERPRINT_FORMAT,
    LATE_OVERRIDE_ADDITIONS,
    LATE_OVERRIDE_THRESHOLD,
    LATE_OVERRIDE_COMMENT_ID,
)


@dataclass(frozen=True)
class LateOversizedPublication:
    """The terms one operator authorized an oversized candidate on.

    Handed in by the caller that proved them, because every field is something
    no reading taken later could recover on its own: the base is the pair's
    frozen end rather than whatever the checkout stands over now, the digest
    is taken between that pair, and the count is the reading the gate stopped
    on rather than one re-taken over a branch that has been writable since.

    `comment_id` is the trusted comment the authorization was made in. The
    caller proves the author before it offers one.

    Every field defaults to a value this domain refuses, so a caller that
    omitted one is told it has no authorization to record rather than
    recording a record about nothing.
    """

    candidate_sha: str = ""
    base_sha: str = ""
    fingerprint: str = ""
    additions: int = 0
    threshold: int = 0
    comment_id: int = 0

    @property
    def unusable_terms(self) -> str:
        """Why these are not terms an authorization may be written on, or "".

        Asked of the terms themselves rather than beside the writer, since
        what makes a group unusable is a fact about the group: the same answer
        is owed whether it is about to be recorded or was handed in by a
        caller that has not decided yet.

        A refusal names the term and the type it arrived as, never the value.
        An exception message is read by a log, and a log is one step over from
        the surfaces a refusal about an unvouched-for value was protecting.
        """
        named = (
            (self.candidate_sha, _formats.COMMIT_LENGTHS),
            (self.base_sha, _formats.COMMIT_LENGTHS),
            (self.fingerprint, _formats.DIGEST_LENGTHS),
        )
        for given, lengths in named:
            if not _formats.is_hex_of(given, lengths):
                return f"an authorized publication is not one ({type(given).__name__})"
        return self._unusable_measurement

    @property
    def _unusable_measurement(self) -> str:
        """Why the reading behind these terms is not one, or "".

        The half of the answer above that is about numbers rather than about
        object ids, spelled apart because it is where the domain rule lives.
        """
        for counted in (self.additions, self.threshold):
            if not _pinned_values.whole_number(counted) or counted < 0:
                return f"an authorized measurement is not one ({type(counted).__name__})"
        if self.additions <= self.threshold:
            return "an authorized publication is not one the gate would stop"
        if not _pinned_values.whole_number(self.comment_id) or self.comment_id <= 0:
            return (
                "an authorizing comment is not an identity "
                f"({type(self.comment_id).__name__})"
            )
        return ""


@dataclass(frozen=True)
class LatePublicationOverride:
    """One authorized oversized publication, once every field proved out.

    Handed out whole or not at all, so nothing downstream has to decide what
    half of a bypass means. `fingerprint_format` sits beside the publication
    rather than inside it because it is this build's own answer rather than
    the caller's: what it says is which scheme the digest was taken under, and
    only the owner that takes one can say that.
    """

    publication: LateOversizedPublication
    fingerprint_format: int


def read_publication_override(
    state: PinnedState,
) -> LatePublicationOverride | None:
    """Return the oversized publication this issue authorizes, or None.

    None wherever the record cannot vouch for itself, which is every way it
    can fail to: a field that is missing, a group where only some of them are
    there, a value that is not the shape its field takes, a digest taken under
    a scheme this build does not compute, a comment id that names no comment,
    a count that is not a measurement, and a record whose additions are not
    strictly past the threshold recorded with them.
    """
    recorded = {
        key: _formats.as_hex(state.get(key), lengths)
        for key, lengths in _HEX_SHAPES.items()
    }
    counted = {
        key: _pinned_values.as_count(state.get(key))
        for key in (LATE_OVERRIDE_ADDITIONS, LATE_OVERRIDE_THRESHOLD)
    }
    # Both are read as identities because both start at 1: a comment id names
    # no comment below that, and a digest scheme this build could compute is
    # never numbered there either.
    numbered = {
        key: _pinned_values.as_identity(state.get(key))
        for key in (LATE_OVERRIDE_COMMENT_ID, LATE_OVERRIDE_FINGERPRINT_FORMAT)
    }
    if not all(recorded.values()) or None in counted.values():
        return None
    if numbered[LATE_OVERRIDE_FINGERPRINT_FORMAT] != FINGERPRINT_FORMAT:
        return None
    if numbered[LATE_OVERRIDE_COMMENT_ID] is None:
        return None
    if counted[LATE_OVERRIDE_ADDITIONS] <= counted[LATE_OVERRIDE_THRESHOLD]:
        return None
    return LatePublicationOverride(
        publication=LateOversizedPublication(
            candidate_sha=recorded[LATE_OVERRIDE_CANDIDATE_SHA],
            base_sha=recorded[LATE_OVERRIDE_BASE_SHA],
            fingerprint=recorded[LATE_OVERRIDE_FINGERPRINT],
            additions=counted[LATE_OVERRIDE_ADDITIONS],
            threshold=counted[LATE_OVERRIDE_THRESHOLD],
            comment_id=numbered[LATE_OVERRIDE_COMMENT_ID],
        ),
        fingerprint_format=numbered[LATE_OVERRIDE_FINGERPRINT_FORMAT],
    )


def record_publication_override(
    state: PinnedState, publication: LateOversizedPublication,
) -> None:
    """Record what an operator authorized this oversized candidate on.

    Refuses every term it could not vouch for rather than recording it: an end
    that is not a whole git object id, a digest that is not a whole one, a
    count nothing measured, a comment that is not one, and a measurement at or
    under its own ceiling, which is not an oversized publication to authorize.

    The whole group goes down in one statement and replaces whatever stood
    there, so a record is never half about one candidate and half about
    another. The digest scheme is this build's own rather than the caller's.

    Staged rather than persisted, like every other writer in this domain.
    """
    refusal = publication.unusable_terms
    if refusal:
        raise _formats.InvalidLateValue(refusal)
    recorded = {
        LATE_OVERRIDE_CANDIDATE_SHA: publication.candidate_sha,
        LATE_OVERRIDE_BASE_SHA: publication.base_sha,
        LATE_OVERRIDE_FINGERPRINT: publication.fingerprint,
        LATE_OVERRIDE_FINGERPRINT_FORMAT: FINGERPRINT_FORMAT,
        LATE_OVERRIDE_ADDITIONS: publication.additions,
        LATE_OVERRIDE_THRESHOLD: publication.threshold,
        LATE_OVERRIDE_COMMENT_ID: publication.comment_id,
    }
    for key, given in recorded.items():
        state.set(key, given)


def carry_publication_override(
    state: PinnedState, from_sha: str, to_sha: str, base_sha: str,
) -> None:
    """Move an authorization onto the commit a rewrite replaced its own with.

    What moves is the pair the digest was taken between and nothing else.

    Silent where there is nothing to move -- a comment carrying no
    authorization this build can read whole, and one whose authorization is
    about some other commit.
    """
    override = read_publication_override(state)
    if override is None or override.publication.candidate_sha != from_sha:
        return
    record_publication_override(state, replace(
        override.publication, candidate_sha=to_sha, base_sha=base_sha,
    ))


def clear_publication_override(state: PinnedState) -> None:
    """Drop the whole authorization, leaving every other field alone."""
    for key in _OVERRIDE_KEYS:
        state.state_data.pop(key, None)


def is_authorized(state: PinnedState, candidate_sha: str) -> bool:
    """Whether THIS commit is the one an operator authorized to publish.

    The whole record has to read back and the recorded candidate has to BE the
    commit in hand.

    Both sides are held to being a whole object id, so a candidate the caller
    could not name answers False rather than matching a field by accident.
    """
    override = read_publication_override(state)
    if override is None:
        return False
    return override.publication.candidate_sha == _formats.as_hex(
        candidate_sha, _formats.COMMIT_LENGTHS,
    )
