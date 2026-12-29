# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One ``REPOS`` entry, written the way the configuration reads it back.

The fields and how the configuration splits them are in
`docs/configuration.md#repos-syntax`, and which optional ones are written in
`docs/configuration.md#setup-checks-and-clone-defaults`.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from orchestrator.service.validation import FieldError, validate_repository

DEFAULT_REMOTE = "origin"

_BELOW_ONE = "parallel limit {0} is below 1, which would block all work for the repository"


def writable_field(field: str) -> str:
    """``field`` as an entry writes it, refused if it would be read back changed."""
    # Split the way a `REPOS` value is read: what comes back has to be the
    # field alone, and stripping it must leave it as it was.
    pieces = field.replace("|", "\n").replace(";", "\n").splitlines()
    if pieces != [field] or field.strip() != field:
        raise FieldError(
            f"{field!r} cannot be written into a REPOS entry, which splits on "
            "'|', ';', and line breaks and strips the blanks around each field",
        )
    return field


def validate_remote(raw: str) -> str:
    """The remote ``raw`` names, without surrounding blanks."""
    remote = raw.strip()
    if not remote:
        raise FieldError(
            "no remote was given; name the clone's remote that points at the "
            "repository, such as origin",
        )
    return remote


def validate_parallel_limit(raw: str) -> int:
    """The parallel limit ``raw`` names, a whole number of at least 1."""
    try:
        limit = int(raw)
    except ValueError as error:
        raise FieldError(
            f"parallel limit {raw!r} is not a whole number; give how many of "
            "the repository's issues may run at once, such as 2",
        ) from error
    if limit < 1:
        raise FieldError(_BELOW_ONE.format(limit))
    return limit


@dataclass(frozen=True)
class RepositoryEntry:
    """The repository a ``REPOS`` entry names and where its clone sits."""

    repository: str
    clone: Path
    base_branch: str
    remote: str = DEFAULT_REMOTE
    parallel_limit: int | None = None

    def render(self) -> str:
        """The entry as a ``REPOS`` value spells it.

        The repository is written without surrounding blanks. Refuses a field
        that would then be read back changed, and a parallel limit
        below 1. Holding the repository to ``owner/name`` is also what keeps an
        entry from reading as a ``#`` comment.
        """
        fields = [
            validate_repository(self.repository),
            str(self.clone),
            self.base_branch,
        ]
        if self.parallel_limit is not None or self.remote != DEFAULT_REMOTE:
            fields.append(self.remote)
        if self.parallel_limit is not None:
            if self.parallel_limit < 1:
                raise FieldError(_BELOW_ONE.format(self.parallel_limit))
            fields.append(str(self.parallel_limit))
        for field in fields:
            writable_field(field)
        return "|".join(fields)
