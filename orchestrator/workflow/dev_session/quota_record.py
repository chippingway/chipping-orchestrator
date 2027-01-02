# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The record this host keeps of the quota retirement one issue owes, beside its writer claim.

`quota_retirement` decides when a conversation an exhausted account quota
stopped is retired, and lands it on the pinned comment. Here an Antigravity
launch is armed first (`_OwedRetirement.armed`) under a token of its own. Its
return settles the record where no quota stopped it
(`_OwedRetirement.cleared`), and a quota stop resolves it to the conversation
that must be retired (`_OwedRetirement.owed`), which stands until a commit
lands it and the record is settled (`_OwedRetirement.settle`). A resolution the
host would not take is held in this process (`_unwritten`) and written again at
each check, until the host takes it or has moved past it (`_superseded`).

What the record spells, which launches it holds, and what an operator does with
one nothing resolved are in
`docs/configuration.md#workspace-and-agent-identity` ("Running more than one
poller", under an owed quota retirement).
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.scheduler import writer_claims as _writer_claims

log = logging.getLogger("orchestrator.workflow")

# What the record is named by beside the claim file, the keys an armed and a
# resolved one hold, what a settled one spells, and how much randomness tells
# one arming from another.
_RECORD_SUFFIX = ".quota-retirement"
_SESSION_ID = "session_id"
_ARMED = "armed"
_LAUNCH = "launch"
_SETTLED = "{}"
_LAUNCH_BYTES = 8

# The resolved retirements this host would not take a record of, by the path
# that record belongs at, each with the arming it resolves. And the token of the
# record this process armed and has tried neither to resolve nor to settle. Each
# issue's entry is touched only under that issue's writer claim.
_unwritten: dict[Path, _OwedRetirement] = {}
_armed: dict[Path, str] = {}


@dataclass(frozen=True)
class _OwedRetirement:
    """What this host records one issue as owing: a retirement not yet settled, or a launch armed for one.

    `session_id` is the conversation it retires, None where neither the
    failure nor the launch named one. `launch` is the token of the arming it
    resolves, or is, and empty where it has none. One naming no retirement at
    all is not `legible`: a record that will not read, or an arming nothing here
    resolved.
    """

    path: Path
    session_id: str | None
    legible: bool = True
    launch: str = ""

    @classmethod
    def recorded(cls, gh: GitHubClient, issue: Issue) -> _OwedRetirement | None:
        """The retirement this host holds owed for `issue`, or None where its record is settled or absent.

        This process's memory of a resolution wins only where the host has
        not moved past it (`_superseded`), and is written again when it does.
        """
        path = _located(gh, issue)
        try:
            encoded = path.read_bytes()
        except FileNotFoundError:
            encoded = None
        except OSError:
            log.warning("issue=#%d could not read the retirement it is owed at %s", issue.number, path, exc_info=True)
            encoded = b""
        found = None if encoded is None else cls._read(path, encoded)
        held = _unwritten.get(path)
        if held is not None and not _superseded(held, encoded, found):
            return held._kept()
        _unwritten.pop(path, None)
        return found

    @classmethod
    def armed(cls, gh: GitHubClient, issue: Issue, launched: str | None) -> bool:
        """Arm the record for a launch of `launched`, None for a fresh spawn, before it runs; whether it took.

        Written over whatever the record held, so only for an issue owing
        nothing. An arming the disk would not confirm may still be what the
        record reads, and it would hold every later launch on an operator for
        one that was never made, so writing it back as settled is tried.
        """
        path = _located(gh, issue)
        launch = secrets.token_hex(_LAUNCH_BYTES)
        if _written(path, json.dumps({_ARMED: launched, _LAUNCH: launch})):
            _armed[path] = launch
            return True
        _written(path, _SETTLED)
        return False

    @classmethod
    def owed(cls, gh: GitHubClient, issue: Issue, session_id: str | None) -> _OwedRetirement:
        """Resolve the record to the retirement of `session_id` a quota stop leaves owed, written or held."""
        path = _located(gh, issue)
        return cls(path, session_id, launch=_armed.get(path, ""))._kept()

    @classmethod
    def cleared(cls, gh: GitHubClient, issue: Issue) -> None:
        """Settle the record this process armed for `issue`'s launch, now back with no quota stop.

        Only a record armed here is settled: a result handed in from
        elsewhere was launched past no arming, and the record may still owe
        another attempt's retirement.
        """
        path = _located(gh, issue)
        if path in _armed:
            cls(path, None).settle()

    def settle(self) -> bool:
        """Write the record over in place as owing nothing; whether the host now owes nothing.

        Never removed: a settled record is what tells every other poller,
        and the memory of any resolution of it, that it is over. False is a
        write the disk did not confirm.
        """
        _unwritten.pop(self.path, None)
        _armed.pop(self.path, None)
        return _written(self.path, _SETTLED)

    def _kept(self) -> _OwedRetirement:
        """This retirement, written over the record in place -- or held in this process where it is not."""
        _armed.pop(self.path, None)
        if _written(self.path, json.dumps({_SESSION_ID: self.session_id})):
            _unwritten.pop(self.path, None)
        else:
            _unwritten[self.path] = self
        return self

    @classmethod
    def _read(cls, path: Path, encoded: bytes) -> _OwedRetirement | None:
        """The record `encoded` spells at `path`: None where settled, illegible where it names no retirement.

        Bytes that do not decode as JSON name none, so an armed or resolved
        record cut short reads as illegible rather than settled.
        """
        try:
            recorded = json.loads(encoded)
        except ValueError:
            recorded = None
        if not isinstance(recorded, dict):
            return cls(path, None, legible=False)
        if not recorded:
            return None
        if _ARMED in recorded:
            launch = recorded.get(_LAUNCH) or ""
            return cls(path, None, legible=False, launch=str(launch))
        session_id = recorded.get(_SESSION_ID, "")
        if session_id is None or (isinstance(session_id, str) and session_id):
            return cls(path, session_id)
        return cls(path, None, legible=False)


def _located(gh: GitHubClient, issue: Issue) -> Path:
    """Where this host keeps the retirement `issue` is owed: beside its writer claim."""
    return _writer_claims.claim_path(gh.repo_id, issue.number).with_suffix(_RECORD_SUFFIX)


def _superseded(held: _OwedRetirement, encoded: bytes | None, found: _OwedRetirement | None) -> bool:
    """Whether the host has moved past the resolution this process `held`: settled, resolved, or armed anew.

    `encoded` is what the record read as, None where it is gone. The memory
    stands over a record that is gone or will not read -- the very write it
    could not make may have torn it -- and over the arming it resolves. Past
    that, landing it could retire a conversation pinned since.
    """
    if encoded is None:
        return False
    return found is None or found.legible or found.launch not in {"", held.launch}


def _written(path: Path, spelled: str) -> bool:
    """Whether the disk confirmed `spelled` over the record at `path`, the namespace made where it is missing."""
    try:
        _persisted(path, spelled.encode())
    except OSError:
        log.warning("could not persist %s over the quota retirement record at %s", spelled, path, exc_info=True)
        return False
    return True


def _persisted(path: Path, encoded: bytes) -> None:
    """Write `encoded` over the record in place and flush it to disk, with the directory entries that reach it.

    The record's bytes are flushed first, then its directory -- which holds
    the entry of a record this write made -- and that directory's parent,
    which holds the namespace's own entry where this write made it too. Raises
    where any of it fails: what the disk will not confirm, a crash can undo.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as record:
        record.write(encoded)
        record.flush()
        os.fsync(record.fileno())
    _synced(path.parent)
    _synced(path.parent.parent)


def _synced(directory: Path) -> None:
    """Flush `directory`'s entries to disk."""
    with contextlib.ExitStack() as opened:
        descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        opened.callback(os.close, descriptor)
        os.fsync(descriptor)
