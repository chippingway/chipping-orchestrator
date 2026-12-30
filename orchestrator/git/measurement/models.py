# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a reading of a prospective diff is, and the typed reasons there is not one.

Each member of a failure vocabulary says this reading did not happen. A candidate
whose size is unknown is not a small one -- "small" is what publishes an
implementation without adjudicating it -- so a failed reading carries no count
at all rather than the zero a failed `git` invocation would otherwise be read
as, and no digest rather than the hash of the nothing such an invocation
writes.

The members are separate because the operator's next move differs by which
step could not be completed, and because a retry has to know how far the
previous attempt got: a base the remote would not name is a token or transport
problem or a branch it does not carry, a base this clone does not hold is a
fetch that did not bring it, a candidate that will not resolve is a checkout to
look at, a candidate whose object is missing is work made on a host this one is
not or an object a prune took, a diff that failed or cannot be counted is a log
line to read, and a diff nothing here can pin is refused over what
`additions._unpinnable_diff_inputs` names.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class MeasurementFailure(StrEnum):
    """The step a measurement stopped at, named rather than swallowed.

    They are `StrEnum` members so a member IS its wire string: what a log line,
    an event, and a recorded typed failure carry is the same value a
    comparison against a plain string reads.
    """

    BASE_UNREADABLE = "base_unreadable"
    BASE_ABSENT = "base_absent"
    CANDIDATE_UNREADABLE = "candidate_unreadable"
    CANDIDATE_ABSENT = "candidate_absent"
    DIFF_UNPINNABLE = "diff_unpinnable"
    DIFF_FAILED = "diff_failed"
    DIFF_UNREADABLE = "diff_unreadable"


@dataclass(frozen=True)
class FrozenCommit:
    """One end of a prospective diff, or the typed reason there is not one.

    `is_frozen` is what a caller asks rather than truth-testing the SHA, since
    an id can arrive BESIDE a failure: an end LEARNED and not proved is still
    the only record of which commit the attempt was about.

    `detail` is one line of free text for a human on a base that was not frozen:
    what the transport said, or a standing line where git wrote none. Empty for a
    candidate, and never the credential: the transport scrubs its own stderr
    before handing it up.
    """

    sha: str = ""
    failure: MeasurementFailure | None = None
    detail: str = ""

    @property
    def is_frozen(self) -> bool:
        """Whether this end of the diff was established."""
        return self.failure is None and bool(self.sha)


@dataclass(frozen=True)
class AdditionMeasurement:
    """How many lines a candidate adds over its base, or why nobody knows.

    `additions` is `None` rather than 0 on every failure, and the two commits
    are carried as far as they were established, so a park comment and a
    recorded failure can say which end of the diff was already frozen when the
    reading stopped. `is_measured` is the only thing that licenses reading the
    count.

    `detail` is the failing end's own line, as `FrozenCommit` carries it. A
    diff that was refused, failed, or could not be read leaves it empty.
    """

    base_sha: str = ""
    candidate_sha: str = ""
    additions: int | None = None
    failure: MeasurementFailure | None = None
    detail: str = ""

    @property
    def is_measured(self) -> bool:
        """Whether a count was actually taken, and may therefore be read."""
        return self.failure is None and self.additions is not None


# Which scheme a contribution digest was taken under, for a caller to record
# beside any digest it persists. The `fingerprint` owner spells the label it
# hashes behind from this number.
FINGERPRINT_FORMAT = 1


class FingerprintFailure(StrEnum):
    """The step a fingerprint stopped at, named rather than swallowed.

    A separate vocabulary from `MeasurementFailure`, since both are logged for
    the same operator and a bare `base_absent` would not say whether the count
    or the identity of a contribution is the thing nobody has.

    The members say where the reading stopped, not why. An end whose object
    this host does not hold is a fetch, and which end it is decides where
    from. A listing that failed carries git's own line, where git wrote one
    (`ContributionFingerprint.detail`); two commits with no merge base are one
    way to it. Content is absent where an object the listing names was not
    read back whole, with both ends found here: one damaged, gone, or left out
    of a partial clone reads the same. And a listing this build cannot parse is
    a reading that arrived in a shape nothing here can account for, and nothing
    inside it was ever read.
    """

    BASE_ABSENT = "fingerprint_base_absent"
    CANDIDATE_ABSENT = "fingerprint_candidate_absent"
    DIFF_FAILED = "fingerprint_diff_failed"
    DIFF_UNREADABLE = "fingerprint_diff_unreadable"
    CONTENT_ABSENT = "fingerprint_content_absent"


@dataclass(frozen=True)
class ContributionFingerprint:
    """What a candidate contributes over its base, as one comparable id.

    `digest` is empty on every failure, and `is_fingerprinted` is the only thing
    that licenses reading it. The two ends are carried because a digest that
    does not say what it was taken over cannot be re-taken.

    `detail` is the line `commands._first_reported_line` takes from what a
    failed listing wrote, free text for a human and "" where it wrote none; no
    other step sets it.
    """

    base_sha: str = ""
    candidate_sha: str = ""
    digest: str = ""
    failure: FingerprintFailure | None = None
    detail: str = ""

    @property
    def is_fingerprinted(self) -> bool:
        """Whether a digest was really taken, and may therefore be read."""
        return self.failure is None and bool(self.digest)


@dataclass(frozen=True)
class _BaseObject:
    """Whether the frozen base is readable here, and what a fetch for it said.

    `detail` is the line `commands._first_reported_line` takes from what the
    fetch that failed to supply the object
    wrote, or a standing line where it wrote none. Set exactly when the object is
    absent, and scrubbed of the token by the transport before it reaches here.
    """

    present: bool = False
    detail: str = ""
