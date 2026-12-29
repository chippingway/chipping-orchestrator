# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One repository's questions in an onboarding: its clone, its name, its branch, and its token.

What each offers as its default and what it refuses are in
`docs/configuration.md#running-under-systemd-user-service` ("Onboarding with `init`").
Nothing here writes a file.
"""
from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TextIO

from orchestrator.service.clone_defaults import default_branch, github_remote
from orchestrator.service.questions import ask_until
from orchestrator.service.repos_entry import writable_field
from orchestrator.service.token_questions import ask_token
from orchestrator.service.validation import FieldError, validate_branch, validate_clone, validate_repository

# How many questions a repository is asked, numbered among the onboarding's
# own for the first one.
_FIRST = 6
_FURTHER = 4

_CHOSEN = "{0} is already among the repositories given above; give another one"


@dataclass(frozen=True)
class RepositoryAnswers:
    """What one repository was answered with, and the token to save for it.

    ``token`` is ``None`` where the repository's token file was kept, and
    ``owner`` the login the token belongs to, where GitHub said.
    """

    clone: Path
    repository: str
    base_branch: str
    token: str | None
    owner: str | None


def ask_repository(stdin: TextIO, shell: Mapping[str, str], chosen: Sequence[str]) -> RepositoryAnswers:
    """Ask for one repository at ``stdin``, after the ``chosen`` ones.

    With none chosen it is the first repository, numbered among the
    onboarding's questions and offered the current directory where that is a clone.
    """
    total = _FURTHER if chosen else _FIRST
    clone, remote, repository = _located(stdin, total, chosen)
    base_branch = ask_until(
        stdin,
        f"[3/{total}] Branch pull requests target",
        _branch,
        _offered(partial(default_branch, clone, remote)),
    )
    return RepositoryAnswers(
        clone,
        repository,
        base_branch,
        *ask_token(f"[4/{total}] GitHub token for {repository}", repository, shell.get("GITHUB_TOKEN")),
    )


def _located(stdin: TextIO, total: int, chosen: Sequence[str]) -> tuple[Path, str, str]:
    """The clone asked for, the remote its repository is reached through, and that repository."""
    clone = ask_until(
        stdin,
        f"[1/{total}] Local clone of the repository to manage",
        _clone,
        None if chosen else _offered(partial(validate_clone, os.curdir)),
    )
    remote, repository = ask_until(
        stdin,
        f"[2/{total}] GitHub repository (owner/name)",
        partial(_repository, clone=clone, chosen=chosen),
        _offered(lambda: github_remote(clone)[1]),
    )
    return clone, remote, repository


def _clone(answer: str) -> Path:
    """The checkout ``answer`` names, refused where an entry cannot carry its path."""
    clone = validate_clone(answer)
    writable_field(str(clone))
    return clone


def _repository(answer: str, *, clone: Path, chosen: Sequence[str]) -> tuple[str, str]:
    """The remote of ``clone`` that reaches the repository ``answer`` names, and that repository."""
    repository = validate_repository(answer)
    if repository.lower() in {named.lower() for named in chosen}:
        raise FieldError(_CHOSEN.format(repository))
    remote, _ = github_remote(clone, repository=repository)
    return writable_field(remote), repository


def _branch(answer: str) -> str:
    """The branch ``answer`` names, refused where an entry cannot carry it."""
    return writable_field(validate_branch(answer))


def _offered(derive: Callable[[], object]) -> str | None:
    """What ``derive`` reads as a default, or none where it refuses to."""
    try:
        return str(derive())
    except FieldError:
        return None
