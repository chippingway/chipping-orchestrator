# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether any other file is as near a moved one as its own counterpart is.

git names one counterpart for a file and says nothing of the next nearest, so
this is asked of the contents: every file of the base against the new end of a
move, and every new file against its old end.

Two files are as far apart as the lines only one of them has, in whatever order
they come. A diff of the two never shows fewer, so each file a diff would put
as near as the counterpart is found here. One that shares no line with the end
it is held against is not near it, however short the two are.
"""
from __future__ import annotations

import io
import posixpath
import re
import tempfile
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator
from pathlib import Path
from typing import BinaryIO, NamedTuple

from orchestrator.git import commands, streaming
from orchestrator.git.measurement.diff_report import UnreadableReport, _CountedPath, _Side

_TREE_ENTRY = re.compile(
    rb"(?P<kind>\d{3})\d{3} \w+ (?P<blob>[\da-f]+)\t(?P<path>.+)", re.DOTALL,
)

# How often a file holds each of its lines, the newline that ends one included.
_Lines = Counter[bytes]


def _contested_paths(
    worktree: Path,
    candidate_sha: str,
    alone: list[_CountedPath],
    edited: list[_CountedPath],
    unedited: Collection[bytes],
) -> set[bytes]:
    """The destinations of the edited moves that another file is as near to either end of.

    The destination of an unedited move is no such file: it is accounted for to
    the last line, so nothing else was moved there.
    """
    if not edited:
        return set()
    sides = {moved.before for moved in edited} | {moved.after for moved in edited}
    texts = dict(_read_texts(worktree, sides))
    new_ends = [_End(moved, moved.path, texts[moved.after]) for moved in edited]
    old_ends = [_End(moved, moved.source, texts[moved.before]) for moved in edited]
    created = [
        (record.after, record.path)
        for record in alone
        if record.before.is_absent and record.after.is_file and record.path not in unedited
    ]
    return {
        *_contested_by(worktree, _base_files(worktree, candidate_sha, alone), _Neighbourhood(new_ends)),
        *_contested_by(worktree, created, _Neighbourhood(old_ends)),
    }


def _contested_by(
    worktree: Path, files: Iterable[tuple[_Side, bytes]], ends: _Neighbourhood,
) -> Iterator[bytes]:
    """The destinations of the moves one of whose ends here a file is as near to."""
    paths = defaultdict(list)
    for side, path in files:
        paths[side].append(path)
    for held, lines in _read_texts(worktree, paths):
        yield from ends.contested_by(paths[held], lines)


def _base_files(
    worktree: Path, candidate_sha: str, alone: list[_CountedPath],
) -> Iterator[tuple[_Side, bytes]]:
    """What every regular file of the base holds, and its path.

    A path the diff does not list is the same on both sides, so those are read
    from the candidate's own tree.
    """
    listed = commands._git_hardened_bytes(
        "ls-tree", "-r", "-z", "--full-tree", candidate_sha, cwd=worktree,
    )
    entries = listed.stdout.split(b"\0")
    if listed.returncode != 0 or entries.pop():
        raise UnreadableReport("the tree of the candidate could not be listed whole")
    yield from ((record.before, record.path) for record in alone if record.before.is_file)
    changed = {record.path for record in alone}
    for entry in map(_TREE_ENTRY.fullmatch, entries):
        if entry is None:
            raise UnreadableReport("the tree of the candidate holds an entry of another form")
        side = _Side(entry["kind"], entry["blob"])
        if side.is_file and entry["path"] not in changed:
            yield side, entry["path"]


def _read_texts(
    worktree: Path, sides: Collection[_Side],
) -> Iterator[tuple[_Side, _Lines]]:
    """Each side and its lines, one at a time and in the order given."""
    with tempfile.TemporaryFile() as answer:
        streamed = streaming._git_hardened_streamed(
            "cat-file", "--batch",
            cwd=worktree,
            stdin_bytes=b"".join(b"%s\n" % side.blob for side in sides),
            consume=answer.write,
        )
        if streamed.returncode != 0:
            raise UnreadableReport("the files the diff compares could not be read")
        answer.seek(0)
        for side in sides:
            yield side, Counter(io.BytesIO(_next_text(answer, side.blob)))


def _next_text(answer: BinaryIO, blob: bytes) -> bytes:
    """Take the next object off a `--batch` answer, which has to be this blob and whole.

    An answer that stops short of the size it states has no newline left to end it.
    """
    header = re.fullmatch(rb"%s blob (\d+)\n" % blob, answer.readline())
    if header is None:
        raise UnreadableReport("a file the diff compares could not be read")
    text = answer.read(int(header[1]))
    if answer.read(1) != b"\n":
        raise UnreadableReport("a file the diff compares was read in part")
    return text


class _End(NamedTuple):
    """The file at one end of a move, and its lines."""

    moved: _CountedPath
    path: bytes
    lines: _Lines

    def is_contested_by(self, paths: list[bytes], lines: _Lines) -> bool:
        """Whether a file at one of these paths, holding these lines, is as near as the other end."""
        unshared = (self.lines - lines) + (lines - self.lines)
        apart = unshared.total()
        name = posixpath.basename(self.path)
        return any(
            (apart, posixpath.basename(path) != name) <= self.moved.distance
            for path in paths
            if path not in {self.moved.source, self.moved.path}
        )


class _Neighbourhood:
    """The ends of some moves, filed so that a file meets every one it may be as near."""

    def __init__(self, ends: list[_End]) -> None:
        """File each end under enough of its lines that a file as near has one.

        A file `n` changed lines away lacks at most `n` of them, so `n + 1` are
        enough. The ones fewest ends share come first, so that a file meets few
        ends it turns out to be far from. Each end goes by the destination of
        its move, since several can claim one source.
        """
        self._ends = defaultdict(list)
        shared = Counter(line for end in ends for line in end.lines)
        for end in ends:
            spared, _renamed = end.moved.distance
            for line in sorted(end.lines, key=shared.__getitem__):
                self._ends[line].append((end.moved.path, end))
                spared -= end.lines[line]
                if spared < 0:
                    break

    def contested_by(self, paths: list[bytes], lines: _Lines) -> Iterator[bytes]:
        """The destinations of the moves that files at these paths, holding these lines, contest."""
        met = {}
        for line in lines.keys() & self._ends.keys():
            met.update(self._ends[line])
        for destination, end in met.items():
            if end.is_contested_by(paths, lines):
                yield destination
