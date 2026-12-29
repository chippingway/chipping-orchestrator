# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The setup commands on the command line: their options and how they answer.

A ``set-token`` command line may carry the token anywhere, and argparse quotes
what it refuses. ``parser_class`` is what keeps such a line from being printed
back, as `docs/configuration.md#storing-a-token-with-set-token` describes.
"""
from __future__ import annotations

import argparse
import dataclasses
import os
import sys
from collections.abc import Sequence
from typing import NamedTuple, NoReturn

from orchestrator.service.checks import check
from orchestrator.service.configure import (
    COMMAND as CONFIGURE,
    DEFAULT_DECOMPOSE_AGENT,
    DEFAULT_DEV_AGENT,
    DEFAULT_REVIEW_AGENT,
    ConfigureAnswers,
    ConfigureRefusal,
    configure,
)
from orchestrator.service.settings_report import COMMAND as CHECK
from orchestrator.service.tokens import set_token
from orchestrator.service.validation import FieldError

_SET_TOKEN = "set-token"
_UNQUOTED_REFUSAL = (
    f"error: this {_SET_TOKEN} command line is not printed back, in case it holds "
    f"the token: {_SET_TOKEN} takes OWNER/NAME alone, and reads the token from "
    "standard input, piped in, redirected from a file, or typed at the prompt\n"
)
_USAGE_ERROR = 2

_LOGINS = "LOGINS"
_AGENT = "AGENT"
_AGENT_CHOICE = "claude, codex, or agy (default: %(default)s)"


class _Option(NamedTuple):
    """One option of a setup command, and how it is listed in the help."""

    flag: str
    metavar: str
    summary: str
    default: str | None = None
    required: bool = False


_CONFIGURE_OPTIONS = (
    _Option("--clone", "PATH", "top of a local clone of the repository to manage", required=True),
    _Option(
        "--authors",
        _LOGINS,
        "comma-separated GitHub logins whose issues and comments the orchestrator acts on",
        required=True,
    ),
    _Option("--repo", "OWNER/NAME", "GitHub repository (default: the one the clone's GitHub remote names)"),
    _Option(
        "--base-branch",
        "BRANCH",
        "branch pull requests target (default: that remote's default branch, else the clone's current one)",
    ),
    _Option(
        "--notify",
        _LOGINS,
        "comma-separated GitHub logins to mention when a human is needed (default: the authors)",
    ),
    _Option("--dev-agent", _AGENT, f"agent that implements: {_AGENT_CHOICE}", DEFAULT_DEV_AGENT),
    _Option("--review-agent", _AGENT, f"agent that reviews: {_AGENT_CHOICE}", DEFAULT_REVIEW_AGENT),
    _Option("--decompose-agent", _AGENT, f"agent that decomposes: {_AGENT_CHOICE}", DEFAULT_DECOMPOSE_AGENT),
)


class _UnquotingParser(argparse.ArgumentParser):
    """A parser whose every refusal leaves out what the command line said.

    Each parser beneath it is built from the same class, so a refusal raised
    while a command reads its own arguments is held to it as well. Help and
    the version still print: neither quotes the command line.
    """

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(_USAGE_ERROR, f"{self.prog}: {_UNQUOTED_REFUSAL}")


def parser_class(command_line: Sequence[str]) -> type[argparse.ArgumentParser]:
    """The class ``command_line`` is parsed with: one quoting none of it for ``set-token``."""
    return _UnquotingParser if _SET_TOKEN in command_line else argparse.ArgumentParser


def add_commands(commands: argparse._SubParsersAction) -> None:
    """Put each setup command, with its options, beneath ``commands``."""
    parser = commands.add_parser(
        CONFIGURE,
        help="Write the installed package's .env for one repository, without prompts.",
        description=(
            "Write ~/.config/chipping-orchestrator/.env from the basic template "
            "for the repository a local clone names. It refuses to overwrite an "
            "existing .env and never writes a token into it."
        ),
    )
    for option in _CONFIGURE_OPTIONS:
        parser.add_argument(
            option.flag,
            metavar=option.metavar,
            help=option.summary,
            default=option.default,
            required=option.required,
        )
    parser.set_defaults(dispatch=_configure)
    token_parser = commands.add_parser(
        _SET_TOKEN,
        help="Verify a repository's GitHub token from standard input and save it.",
        description=(
            "Read the GitHub token for OWNER/NAME from standard input, at a "
            "hidden prompt on a terminal, prove it reads the repository with "
            "one read-only GitHub call, and write it to "
            "~/.config/OWNER/NAME/token, replacing any token there. The file "
            "is owner-only in an owner-only directory, and .env is not touched."
        ),
    )
    token_parser.add_argument(
        "repository", metavar="OWNER/NAME", help="the GitHub repository the token is for",
    )
    token_parser.set_defaults(dispatch=_set_token)
    check_parser = commands.add_parser(
        CHECK,
        help="Check the setup in the environment the systemd service runs with.",
        description=(
            "Check that the service would run, in the environment it runs "
            "with: HOME, USER, and the absolute entries of PATH, and nothing "
            "else from this shell. The settings, the target checkouts, the "
            "author allowlist, a token for each repository, and every agent "
            "binary the roles run are checked, then one read-only GitHub call "
            "per repository proves its token reads it. Exits 1 with one line "
            "per problem."
        ),
    )
    check_parser.add_argument(
        "--local", action="store_true", help="make no GitHub call; check only what this host holds",
    )
    check_parser.set_defaults(dispatch=_check)


def _configure(arguments: argparse.Namespace) -> int:
    """Run ``configure`` with the options given, and answer with its status."""
    answers = ConfigureAnswers(**{
        field.name: getattr(arguments, field.name)
        for field in dataclasses.fields(ConfigureAnswers)
    })
    try:
        written = configure(answers, search_path=os.environ.get("PATH", os.defpath))
    except (ConfigureRefusal, FieldError) as refused:
        sys.stderr.write(f"{refused}\n")
        return 1
    sys.stdout.write(f"Wrote {written}\n")
    return 0


def _set_token(arguments: argparse.Namespace) -> int:
    """Run ``set-token`` for the repository given, and answer with its status."""
    return set_token(arguments.repository, sys.stdin)


def _check(arguments: argparse.Namespace) -> int:
    """Run ``check`` for the service set up from this environment, and answer with its status."""
    return check(os.environ, reach_github=not arguments.local)
