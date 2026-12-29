# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""GitHub token lookup in the environment or a token file, and secret redaction.

Redaction lives beside the token resolver because the two answer one
question -- which strings in this process are credentials -- and the
redactor's answer is `secret_values`. The order a token is resolved in, and
where to keep its file, are in
`docs/configuration.md#github-personal-access-token`.
"""
from __future__ import annotations

import os
import sys
from collections.abc import Iterable
from pathlib import Path

_SECRET_KEY_SUFFIXES = ("_TOKEN", "_KEY", "_SECRET", "_PASSWORD", "_PAT", "_CREDENTIAL")

_SECRET_KEY_NAMES = frozenset((
    "GITHUB_TOKEN", "GH_TOKEN", "GITHUB_PAT",
    "TOKEN", "KEY", "SECRET", "PASSWORD", "PAT", "CREDENTIAL",
))

_REDACT_MIN_VALUE_LEN = 8


def token_file(repo_slug: str) -> Path:
    """The file a repository's token is read from when no process token is set."""
    default_path = Path.home() / ".config" / repo_slug / "token"
    return Path(os.environ.get("ORCHESTRATOR_TOKEN_FILE", str(default_path)))


def resolve_github_token(repo_slug: str) -> str:
    """Resolve a token from process env or the token file, or `""` with neither.

    An `OSError` reading the file, unless it is missing, resolves to `""` too,
    with a warning on stderr.
    """
    environment_token = os.environ.get("GITHUB_TOKEN", "").strip()
    if environment_token:
        return environment_token
    path = token_file(repo_slug)
    try:
        return path.read_text().strip()
    except FileNotFoundError:
        return ""
    except OSError as error:
        sys.stderr.write(
            f"orchestrator: could not read token file {path}: {error}\n",
        )
        return ""


def resolve_github_tokens(repo_slugs: Iterable[str]) -> tuple[str, ...]:
    """Every distinct token the given repositories resolve to, in their order.

    A repository with no token adds nothing: its client and its git transport
    report that themselves.
    """
    return tuple(dict.fromkeys(
        token for token in map(resolve_github_token, repo_slugs) if token
    ))


def is_secret_environment_value(key: str, env_value: str) -> bool:
    """Whether an environment entry is shaped like a usable secret."""
    if not env_value or len(env_value) < _REDACT_MIN_VALUE_LEN:
        return False
    upper_key = key.upper()
    return upper_key in _SECRET_KEY_NAMES or any(
        upper_key.endswith(suffix) for suffix in _SECRET_KEY_SUFFIXES
    )


def secret_values() -> tuple[str, ...]:
    """Every replacement pass the redactor makes, in its order: the value each one masks.

    The process environment's secret-shaped values first, one per entry, then
    each distinct configured token long enough to mask, file-backed ones
    included, as `orchestrator.config` resolved them at import.
    A token an environment entry also holds is listed again: one replacement
    can complete a value an earlier pass found nothing of, so a later pass
    for it still masks the result.
    """
    # The resolved tokens are read off `orchestrator.config` at call time, not
    # bound at import: this leaf is imported while that module is still
    # building its namespace, and the setting stays an independently
    # patchable module attribute that a settings reload rebinds.
    from orchestrator import config

    found = [
        env_value for key, env_value in os.environ.items() if is_secret_environment_value(key, env_value)
    ]
    found.extend(token for token in config.GITHUB_TOKENS if len(token) >= _REDACT_MIN_VALUE_LEN)
    return tuple(found)


def redact_secrets(text: str) -> str:
    """Replace each of `secret_values` in `text`, in its order, with `***`.

    A prompt-injected agent that echoes its own provider key would otherwise
    exfiltrate it via a park comment. The environment is read at call time, not
    at the spawn.
    """
    if not text:
        return text
    redacted = text
    for secret in secret_values():
        redacted = redacted.replace(secret, "***")
    return redacted
