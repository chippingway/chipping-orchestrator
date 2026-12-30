# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a candidate contributes over its base, reduced to one comparable id.

A digest is taken over git's raw listing of the three-dot range between two commits, and then
over the content of every object that listing names, save a gitlink's. Why each cheaper
answer is wrong, which settings are pinned on this reading's own calls, and why the content
is read and checked in one pass are in
`docs/architecture.md#fingerprinting-a-prospective-contribution-gitmeasurementfingerprintpy`.

The two ends are named as object ids, never as refs, so nothing that moves a
branch moves the answer. A reading that could not be taken is a typed failure
with no digest beside it.
"""
from __future__ import annotations

import hashlib
import logging
import os
from collections import deque
from pathlib import Path
from types import MappingProxyType

from orchestrator.git import commands, streaming
from orchestrator.git.measurement.models import (
    FINGERPRINT_FORMAT,
    ContributionFingerprint,
    FingerprintFailure,
)
from orchestrator.git.verification import probes as verification_probes

log = logging.getLogger("orchestrator.git_plumbing")

_RAW = "--raw"

# Without it the digest would move with `core.quotePath` in the agent-writable
# config, which decides how git's default output spells some paths.
_NUL_DELIMITED = "-z"

_NO_ABBREV = "--no-abbrev"

_NO_RENAMES = "--no-renames"

_IGNORE_SUBMODULES_NONE = "--ignore-submodules=none"

# What this keeps a repository's config from narrowing is said where `additions`
# spells it.
_NO_RELATIVE = "--no-relative"

# An order file with no patterns in it reorders nothing, and `/dev/null` is one
# no repository can plant content into.
_NO_ORDER_FILE = f"-O{os.devnull}"

_LOCAL_AND_WHOLE = MappingProxyType({
    "GIT_SHALLOW_FILE": os.devnull,
    "GIT_NO_LAZY_FETCH": "1",
})

_SCHEME = (
    f"chipping-orchestrator/prospective-diff/{FINGERPRINT_FORMAT}\0".encode()
)

# How the failing call's own line is read: prose for an operator, not the bytes
# the digest is taken over.
_DETAIL_ENCODING = "utf-8"

# The shape of one `--raw -z` record, which is read to find out which objects
# the digest would be committing to. The metadata is
# `:<srcmode> <dstmode> <srcsha> <dstsha> <status>`, and the path that follows
# it is a separate NUL-terminated field -- which is why the whole listing
# alternates metadata and path and a stream that does not is one this build
# cannot account for.
_RECORD_PREFIX = b":"

_FIELD_SEPARATOR = b" "

_NUL_SEPARATOR = b"\0"

_METADATA_FIELDS = 5

# The two sides of one record: a pre-image and a post-image, each a mode and
# an object id, laid out as the modes and then the ids.
_SIDES = 2

_RECORD_FIELDS = 2

_GITLINK_MODE = b"160000"

# The id git writes for the side of a record that does not exist: all zeros on
# an addition's pre-image and a deletion's post-image. It names no object, so
# nothing is asked about it.
_NULL_DIGIT = b"0"

# `--batch` answers each id on stdin with `<oid> <type> <size>` and that many
# bytes, or with the bare `<oid> missing` for an object it cannot find or
# whose header it cannot unpack -- and a `missing` still exits 0.
_BATCH = "--batch"

# What every answer has to be. No gitlink or null id is asked about, and
# `git diff --raw` reports no tree entries, so an answer of any other type is
# not the content the listing named.
_BLOB = b"blob"

# The fields of one answered header, and the longest one worth waiting for.
# A header is an id, a type, and a count; the bound is what keeps a stream
# that never sends a newline from being accumulated forever.
_HEADER_FIELDS = 3

_HEADER_LIMIT = 256

_LINE_SEPARATOR = b"\n"


def _fingerprint_contribution(
    worktree: Path, base_sha: str, candidate_sha: str,
) -> ContributionFingerprint:
    """Fingerprint what `candidate_sha` contributes over `base_sha`.

    An end this host does not hold, a listing that failed or does not parse,
    and content this store will not hand back are each a typed failure, logged,
    with no digest beside it. Only a failed listing carries git's own line.
    """
    absent = _absent_end(worktree, base_sha, candidate_sha)
    if absent is not None:
        return _refused(worktree, base_sha, candidate_sha, absent)
    listed = commands._git_hardened_bytes(
        "diff", _RAW, _NUL_DELIMITED, _NO_ABBREV, _NO_RENAMES,
        _IGNORE_SUBMODULES_NONE, _NO_RELATIVE, _NO_ORDER_FILE,
        f"{base_sha}...{candidate_sha}",
        cwd=worktree,
        env_extra=_LOCAL_AND_WHOLE,
    )
    if listed.returncode != 0:
        return _refused(
            worktree, base_sha, candidate_sha,
            FingerprintFailure.DIFF_FAILED,
            commands._first_reported_line(
                (listed.stderr or b"").decode(
                    _DETAIL_ENCODING, commands._UNDECODABLE_BYTES,
                ),
            ),
        )
    required = _required_objects(listed.stdout or b"")
    if required is None:
        return _refused(
            worktree, base_sha, candidate_sha,
            FingerprintFailure.DIFF_UNREADABLE,
        )
    digest = _digest_over(worktree, listed.stdout or b"", required)
    if not digest:
        return _refused(
            worktree, base_sha, candidate_sha,
            FingerprintFailure.CONTENT_ABSENT,
        )
    return ContributionFingerprint(
        base_sha=base_sha, candidate_sha=candidate_sha, digest=digest,
    )


def _refused(
    worktree: Path,
    base_sha: str,
    candidate_sha: str,
    failure: FingerprintFailure,
    detail: str = "",
) -> ContributionFingerprint:
    """Report a pair that has no fingerprint, and build the record saying so.

    Every typed failure goes through here, so the line an operator finds names
    the same pair and the same worktree whichever step it was.
    """
    log.warning(
        "%s...%s cannot be fingerprinted in %s: %s",
        base_sha, candidate_sha, worktree,
        f"{failure} ({detail})" if detail else failure,
    )
    return ContributionFingerprint(
        base_sha=base_sha,
        candidate_sha=candidate_sha,
        failure=failure,
        detail=detail,
    )


def _required_objects(listing: bytes) -> tuple[bytes, ...] | None:
    """The object ids `_record_objects` takes from the listing, or None if the listing is unread.

    Unread is a stream git exited 0 on that can still be partial -- a non-empty
    one not ending in the NUL its fields are terminated by, or one with an odd
    number of fields -- and one carrying metadata that is not a record's.

    Sorted and deduplicated: the same blob is routinely on both sides of one
    contribution, and the order the content is read in -- which is the order
    it is hashed in, and the order each answer is checked against -- has to
    come from the ids rather than from the order git happened to list them.
    """
    if not listing:
        return ()
    if not listing.endswith(_NUL_SEPARATOR):
        return None
    fields = listing.split(_NUL_SEPARATOR)
    fields.pop()
    if len(fields) % _RECORD_FIELDS:
        return None
    required: set[bytes] = set()
    for metadata in fields[::_RECORD_FIELDS]:
        named = _record_objects(metadata)
        if named is None:
            return None
        required.update(named)
    return tuple(sorted(required))


def _record_objects(metadata: bytes) -> tuple[bytes, ...] | None:
    """The object ids one record names, or None if it is not a record.

    Both sides are taken, save a gitlink's id and the null id of a side that
    does not exist.
    """
    if not metadata.startswith(_RECORD_PREFIX):
        return None
    fields = metadata[len(_RECORD_PREFIX):].split(_FIELD_SEPARATOR)
    if len(fields) != _METADATA_FIELDS:
        return None
    modes = fields[:_SIDES]
    shas = fields[_SIDES:_SIDES + _SIDES]
    return tuple(
        sha
        for mode, sha in zip(modes, shas, strict=True)
        if mode != _GITLINK_MODE and sha and sha.strip(_NULL_DIGIT)
    )


class _BatchReading:
    """One `--batch` answer, hashed and checked against the ask as it arrives.

    What is checked is the protocol itself: every id asked for is answered, in
    the order it was asked, as a blob, with the byte count the header claims;
    anything else leaves the reading not whole and there is no digest. The
    answer is fed to the digest as it passes, its headers included, so nothing
    of it is held but the header being assembled.
    """

    def __init__(self, asked: tuple[bytes, ...], digest) -> None:
        """Expect these ids, in this order, hashing into this digest."""
        self._awaited = deque(asked)
        self._digest = digest
        self._header = b""
        self._remaining = 0
        self._broken = False

    @property
    def is_whole(self) -> bool:
        """Whether every id asked for was answered, in full and as a blob."""
        return not (
            self._broken or self._awaited or self._remaining or self._header
        )

    def consume(self, chunk: bytes) -> None:
        """Take one piece of the answer: hash it, and read what it says."""
        self._digest.update(chunk)
        while chunk and not self._broken:
            chunk = self._advance(chunk)

    def _advance(self, chunk: bytes) -> bytes:
        """Account for as much of this piece as the current record wants."""
        if self._remaining:
            taken = min(self._remaining, len(chunk))
            self._remaining -= taken
            return chunk[taken:]
        line, found, rest = (self._header + chunk).partition(_LINE_SEPARATOR)
        if not found:
            self._header = line
            self._broken = len(line) > _HEADER_LIMIT
            return b""
        self._header = b""
        self._open(line)
        return rest

    def _open(self, header: bytes) -> None:
        """Begin the record this header announces, or refuse the reading.

        The count is taken as the header states it and one byte is added for
        the newline git ends a record with: an object's content is bytes, so
        where it stops is not something to look for, and a count that did not
        match would leave the next header unreadable anyway.
        """
        fields = header.split(_FIELD_SEPARATOR)
        if len(fields) != _HEADER_FIELDS or not self._awaited:
            self._broken = True
            return
        named, kind, size = fields
        if named != self._awaited.popleft() or kind != _BLOB:
            self._broken = True
            return
        if not size.isdigit():
            self._broken = True
            return
        self._remaining = int(size) + 1


def _absent_end(
    worktree: Path, base_sha: str, candidate_sha: str,
) -> FingerprintFailure | None:
    """Which end this host cannot read, or None when it holds both.

    Asked before the listing rather than inferred from it, because a `git
    diff` naming an object that is not here fails the same way a `git diff`
    fails for any other reason, and the two send an operator to different
    places: only a missing end names a commit to fetch. Base first, so a
    reading with both ends missing reports the base.
    """
    if not verification_probes._commit_present(
        worktree, base_sha, env_extra=_LOCAL_AND_WHOLE,
    ):
        return FingerprintFailure.BASE_ABSENT
    if not verification_probes._commit_present(
        worktree, candidate_sha, env_extra=_LOCAL_AND_WHOLE,
    ):
        return FingerprintFailure.CANDIDATE_ABSENT
    return None


def _digest_over(
    worktree: Path, listing: bytes, asked: tuple[bytes, ...],
) -> str:
    """The digest of one contribution: its listing, then the content it names.

    Neither half needs framing of its own. Every field of the listing ends in
    a NUL and a path may hold any byte but that one, so it parses exactly one
    way; and git's own batch framing puts each object behind the id and byte
    count it is answering for, in the order the ids were asked in, so the
    content of one object cannot be read as the beginning of another.

    Streamed rather than collected, since the content of a contribution is as
    large as an agent committed it. Empty whenever the content cannot be
    accounted for -- an object this store will not answer for as a blob, or a
    stream that stopped partway.
    """
    digest = hashlib.sha256(_SCHEME + listing)
    if not asked:
        return digest.hexdigest()
    reading = _BatchReading(asked, digest)
    streamed = streaming._git_hardened_streamed(
        "cat-file", _BATCH,
        cwd=worktree,
        stdin_bytes=_LINE_SEPARATOR.join(asked) + _LINE_SEPARATOR,
        consume=reading.consume,
        env_extra=_LOCAL_AND_WHOLE,
    )
    if streamed.returncode != 0 or not reading.is_whole:
        return ""
    return digest.hexdigest()
