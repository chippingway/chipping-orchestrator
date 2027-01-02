# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a candidate adds once the files it moved are counted by their edits.

The policy is `docs/configuration.md#cadence-and-budgets`, at `MAX_ADDED_LINES`,
and the two reports it is read from are the ones `additions` asks git for. Every
path counted on its own is the total, and the same listing says which new paths
hold exactly what a deleted one did. The paired report only ever replaces the
full count of an edited move with its edit's, and only where no other file is as
near either end of it.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from posixpath import basename
from typing import NamedTuple

from orchestrator.git.measurement import resemblance
from orchestrator.git.measurement.diff_report import (
    UnreadableReport,
    _CountedPath,
    _read_report,
    _Side,
)


def _added_lines(
    worktree: Path, candidate_sha: str, alone_report: bytes, paired_report: bytes,
) -> int:
    """The lines a candidate adds, or `UnreadableReport` where that cannot be read.

    The first report lists every path on its own, and the second each new path
    paired with the base file git finds it most resembles.
    """
    alone = _read_report(alone_report)
    added = {record.path: record.added or 0 for record in alone if not record.source}
    if len(added) < len(alone):
        raise UnreadableReport("a path asked for on its own is paired or repeated")
    edits = _move_edits(worktree, candidate_sha, alone, _read_report(paired_report))
    return sum({**added, **edits}.values())


def _move_edits(
    worktree: Path, candidate_sha: str, alone: list[_CountedPath], paired: list[_CountedPath],
) -> dict[bytes, int]:
    """Each new path that counts as a move, and the lines its edit adds."""
    texts = _moved_texts(alone)
    unedited = {path for text in texts.values() for path in text.unedited()}
    edited = _edited_moves(paired, texts)
    if not {moved.path for moved in edited} <= {record.path for record in alone}:
        raise UnreadableReport("a file moved to a path that is not in the diff")
    contested = resemblance._contested_paths(worktree, candidate_sha, alone, edited, unedited)
    return {
        **{moved.path: moved.added for moved in edited if moved.path not in contested},
        **dict.fromkeys(unedited, 0),
    }


class _Text(NamedTuple):
    """The deleted and the new paths that hold one and the same text."""

    deleted: list[bytes]
    created: list[bytes]

    def unedited(self) -> list[bytes]:
        """The new paths it was moved to.

        Where there are more of them than deleted ones, only the file names say
        which: a name on no more new paths than deleted ones. Any of the rest
        may be the copy.
        """
        if len(self.created) <= len(self.deleted):
            return self.created
        gone = Counter(map(basename, self.deleted))
        disputed = Counter(map(basename, self.created)) - gone
        return [path for path in self.created if basename(path) not in disputed]

    @property
    def spare(self) -> int:
        """How many of the deleted paths are left for an edited file to have come from."""
        return max(0, len(self.deleted) - len(self.created))

    @property
    def names_left(self) -> Counter[bytes]:
        """How many deleted paths of each file name no unedited file of that name was moved from."""
        gone = Counter(map(basename, self.deleted))
        return gone - Counter(map(basename, self.created))


def _moved_texts(alone: list[_CountedPath]) -> defaultdict[_Side, _Text]:
    """What each deleted or new path holds, one entry for all that hold the same."""
    texts = defaultdict(lambda: _Text([], []))
    for record in alone:
        if record.after.is_absent:
            texts[record.before].deleted.append(record.path)
        if record.before.is_absent:
            texts[record.after].created.append(record.path)
    return texts


def _edited_moves(
    paired: list[_CountedPath], texts: Mapping[_Side, _Text],
) -> list[_CountedPath]:
    """The nearest edits of each deleted text that has paths to spare for them."""
    claimants = defaultdict(list)
    for edit in paired:
        text = texts[edit.before]
        if edit.is_edit and edit.source in text.deleted and text.spare:
            claimants[edit.before].append(edit)
    return [
        nearest
        for side, edits in claimants.items()
        for nearest in _nearest(_by_name(edits, texts[side]), texts[side])
    ]


def _by_name(edits: list[_CountedPath], text: _Text) -> list[_CountedPath]:
    """The edits of a text, each against the deleted path whose file name it kept.

    git picks among the paths that held the text by an order of its own. An
    edit that kept no name there is left to claim goes against the first of them.
    """
    paths = {basename(path): path for path in text.deleted}
    left = {name: paths[name] for name in text.names_left}
    unnamed = min(left.values())
    return [replace(edit, source=left.get(edit.name, unnamed)) for edit in edits]


def _nearest(edits: list[_CountedPath], text: _Text) -> list[_CountedPath]:
    """The edits none is nearer than, or none where they claim more paths than the text can spare.

    Those that kept one file name claim no more paths than had it, however many
    they are. Which of them was moved is for the contents to say.
    """
    distance = min(edit.distance for edit in edits)
    nearest = [edit for edit in edits if edit.distance == distance]
    claimed = Counter(edit.name for edit in nearest) & text.names_left
    return nearest if claimed.total() <= text.spare else []
