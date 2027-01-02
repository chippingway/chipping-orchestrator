# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a `--raw --numstat -z` diff report says, one typed record per path.

git lists every path twice, in one order: the raw records, which say what
became of it, and then the numstat ones, which count its lines. A report that
stops partway, holds a record of another form, or counts other paths than it
lists is refused with `UnreadableReport`: a total over the records that did
parse looks exactly like a whole one. Nothing else the two say of a path is
held against the other.

Paths stay the bytes git wrote. Decoded as text, two that differ only in a
carriage return and a newline are one.
"""
from __future__ import annotations

import posixpath
import re
from collections import deque
from dataclasses import dataclass, replace
from typing import NamedTuple

_NUL_SEPARATOR = b"\0"

_RAW_PREFIX = b":"

# The modes and object ids of a path's two sides, and what became of it. A
# rename or a copy carries a score, and names two paths rather than one.
_RAW_RECORD = re.compile(
    rb":(?P<old_kind>\d{3})\d{3} (?P<new_kind>\d{3})\d{3} (?P<old_blob>[\da-f]+) (?P<new_blob>[\da-f]+) "
    rb"(?:[ADMT]|(?P<paired>[CR])\d+)",
)

# The lines added and deleted, both `-` where git has nothing textual to
# report, and the path, which may hold a tab of its own. A pair leaves the path
# empty and names its source and its destination in the two fields that follow.
_NUMSTAT_RECORD = re.compile(
    rb"(?:(?P<added>\d+)\t(?P<deleted>\d+)|-\t-)\t(?P<path>.*)", re.DOTALL,
)

_PATH = re.compile(rb".+", re.DOTALL)


class UnreadableReport(ValueError):
    """What git said of the two commits is not something a count can be taken from."""


class _Side(NamedTuple):
    """What one commit holds at a path: the kind its mode starts with, and the object."""

    kind: bytes
    blob: bytes

    @property
    def is_absent(self) -> bool:
        """Whether that commit has nothing there."""
        return self.kind == b"000"

    @property
    def is_file(self) -> bool:
        """Whether it is a regular file, executable or not."""
        return self.kind == b"100"


@dataclass(frozen=True)
class _CountedPath:
    """The lines one path adds and deletes, both None where git calls it binary.

    `source` is the file git counted it against, and empty where git paired the
    path with none.
    """

    path: bytes
    source: bytes
    before: _Side
    after: _Side
    added: int | None = None
    deleted: int | None = None

    @property
    def is_edit(self) -> bool:
        """Whether the two sides are texts that differ, and git says by how many lines.

        It says nothing for a pair it calls binary, one text and one not among
        them, and that read as no lines added would leave a whole file uncounted.
        """
        return self.before != self.after and self.added is not None

    @property
    def name(self) -> bytes:
        """The file name of the path."""
        return posixpath.basename(self.path)

    @property
    def distance(self) -> tuple[int, bool]:
        """How far a textual pair is apart: the lines changed, then whether the file name was."""
        renamed = self.name != posixpath.basename(self.source)
        return self.added + self.deleted, renamed


def _read_report(report: bytes) -> list[_CountedPath]:
    """Read every record of `report`, or raise `UnreadableReport` where one is not accounted for."""
    fields = deque(report.split(_NUL_SEPARATOR))
    if fields.pop():
        raise UnreadableReport("the report stops inside a record")
    listed = []
    while fields and fields[0].startswith(_RAW_PREFIX):
        listed.append(_listed_path(fields))
    counted = [_counted_path(entry, fields) for entry in listed]
    if fields:
        raise UnreadableReport("the report counts a path it does not list")
    return counted


def _listed_path(fields: deque[bytes]) -> _CountedPath:
    """Take one raw record off `fields`, its paths included and its lines not yet counted."""
    header = _next_field(_RAW_RECORD, fields)
    source = _next_field(_PATH, fields)[0] if header["paired"] else b""
    return _CountedPath(
        path=_next_field(_PATH, fields)[0],
        source=source,
        before=_Side(header["old_kind"], header["old_blob"]),
        after=_Side(header["new_kind"], header["new_blob"]),
    )


def _counted_path(listed: _CountedPath, fields: deque[bytes]) -> _CountedPath:
    """Take the numstat record of a listed path off `fields`.

    A pair of one and the same blob changes no line, whatever git calls either
    side: an attribute can make the path a text was moved off binary and the
    path it landed on not.
    """
    counts = _next_field(_NUMSTAT_RECORD, fields)
    expected = [b"", listed.source, listed.path] if listed.source else [listed.path]
    named = [counts["path"]]
    while len(named) < len(expected):
        named.append(_next_field(_PATH, fields)[0])
    if named != expected:
        raise UnreadableReport("the report counts a path other than the one it lists")
    if listed.source and listed.before == listed.after:
        return replace(listed, added=0, deleted=0)
    if counts["added"] is None:
        return listed
    added, deleted = map(int, counts.group("added", "deleted"))
    return replace(listed, added=added, deleted=deleted)


def _next_field(form: re.Pattern[bytes], fields: deque[bytes]) -> re.Match[bytes]:
    """Take the next field, which has to be there and be wholly of this form."""
    matched = form.fullmatch(fields.popleft()) if fields else None
    if matched is None:
        raise UnreadableReport("the report holds a field of another form")
    return matched
