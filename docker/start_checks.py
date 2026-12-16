# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The agent image's start checks, which its entry point runs on the orchestrator's own interpreter.

The orchestrator reads settings from the `.env` in the home as well as from
the environment, so these checks load them the way the daemon will and then
look at what its agents would receive. Settings that do not load are refused,
since what the agents would receive is then unknown, and so is any setting the
first argument names that the agents would receive, each of which would bill
an API or cloud account. Each CLI the other arguments name is then asked, as
the executable the orchestrator is configured to launch and in the environment
its agents get, whether it is signed in to its account. A refusal prints its
lines and exits with REFUSED; passing prints nothing.

Codex counts a login file without tokens, even `{}`, as a ChatGPT login, so
its check also looks for the tokens in that file. Run as `start_checks.py
--codex-tokens FILE`, the script makes only that check, on FILE, without the
settings, as the runbook's Codex import does before it replaces a saved login;
it exits with 1 and says why when FILE holds no tokens.
"""
import json
import shlex
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from types import MappingProxyType, ModuleType
from typing import NoReturn

REFUSED = 78
CODEX_TOKENS = "--codex-tokens"
# What a ChatGPT login in Codex's auth.json holds to sign in and to stay signed in with.
_CODEX_TOKEN_NAMES = ("access_token", "refresh_token")
_STATUS_SECONDS = 60
_SIGN_IN = "Run each command named above in the setup shell (docker/bootstrap.sh setup), then start again."
# A Claude login that overrides the one kept in the home, so signing in again changes nothing.
_CLAUDE_TOKEN = "CLAUDE_CODE_OAUTH_TOKEN"
# Where a CLI keeps its login when the agents' environment names no directory of its own.
_CODEX_HOME = "CODEX_HOME"
_CLAUDE_CONFIG_DIR = "CLAUDE_CONFIG_DIR"
# Agents run in each issue's worktree, so a relative directory there is a different one for every issue.
_RELATIVE = (
    "{name} is {directory}, a relative path each issue's worktree would resolve to a different directory; "
    "remove {name} from the container's environment and from the orchestrator's settings, or set it to an "
    "absolute directory in {home}"
)
# What a status command answered: its exit status, its standard output, and
# the first line it printed, for a refusal to quote.
_Answer = tuple[int, str, str]
_Check = Callable[[ModuleType, Mapping[str, str]], str]


def _refuse(*lines: str) -> NoReturn:
    sys.stdout.write("".join(f"{line}\n" for line in lines))
    sys.exit(REFUSED)


def _asked(command: tuple[str, ...], environment: Mapping[str, str]) -> _Answer:
    """What a CLI's status command answered, or why it gave no answer."""
    try:
        ran = subprocess.run(
            command, env=dict(environment), stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=_STATUS_SECONDS, check=False,
        )
    except OSError as error:
        return 127, "", str(error)
    except subprocess.TimeoutExpired:
        return 124, "", f"no answer in {_STATUS_SECONDS} seconds"
    said = (ran.stdout.strip() or ran.stderr.strip()).splitlines()
    first = said[0] if said else f"exit status {ran.returncode}"
    return ran.returncode, ran.stdout, first


def _codex_tokens(auth: Path) -> str:
    """Why the Codex login file `auth` holds no ChatGPT tokens, or nothing when it holds them."""
    try:
        saved = json.loads(auth.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = None
    tokens = saved.get("tokens") if isinstance(saved, dict) else None
    held = tokens if isinstance(tokens, dict) else {}
    kept = [held.get(name) for name in _CODEX_TOKEN_NAMES]
    if all(isinstance(token, str) and token for token in kept):
        return ""
    return f"{auth} holds no ChatGPT tokens"


def _codex(config: ModuleType, environment: Mapping[str, str]) -> str:
    codex_home = Path(environment.get(_CODEX_HOME) or Path.home() / ".codex")
    if not codex_home.is_absolute():
        return _RELATIVE.format(name=_CODEX_HOME, directory=codex_home, home=Path.home())
    answer = _asked((config.CODEX_BIN, "login", "status"), environment)
    reported = answer[2] if answer[0] else _codex_tokens(codex_home / "auth.json")
    if not reported:
        return ""
    sign_in = f"{shlex.quote(config.CODEX_BIN)} login --device-auth"
    if environment.get(_CODEX_HOME):
        # The setup shell never loads the settings, so the command carries the home they give the agents,
        # which Codex refuses until it exists.
        quoted = shlex.quote(str(codex_home))
        sign_in = f"mkdir -p {quoted} && {_CODEX_HOME}={quoted} {sign_in}"
    return f"Codex is not signed in to a ChatGPT account in {codex_home} ({reported}); run: {sign_in}"


def _claude(config: ModuleType, environment: Mapping[str, str]) -> str:
    config_dir = Path(environment.get(_CLAUDE_CONFIG_DIR) or Path.home() / ".claude")
    if not config_dir.is_absolute():
        return _RELATIVE.format(name=_CLAUDE_CONFIG_DIR, directory=config_dir, home=Path.home())
    answer = _asked((config.CLAUDE_BIN, "auth", "status", "--json"), environment)
    try:
        status = dict(json.loads(answer[1]))
    except (TypeError, ValueError):
        status = {}
    method = status.get("authMethod", "none")
    if status.get("loggedIn") is not True:
        method = "none"
    if method == "claude.ai":
        return ""
    if method == "oauth_token" and environment.get(_CLAUDE_TOKEN):
        from orchestrator.service import paths

        return (
            f"Claude Code would use {_CLAUDE_TOKEN}, set in the agents' environment, instead of the subscription "
            f"login in the home, and signing in again does not change that; remove {_CLAUDE_TOKEN} from the "
            f"container's environment and from {paths.settings_file()}"
        )
    sign_in = f"{shlex.quote(config.CLAUDE_BIN)} auth login"
    if environment.get(_CLAUDE_CONFIG_DIR):
        # The setup shell never loads the settings, so the command carries the directory they give the agents.
        sign_in = f"{_CLAUDE_CONFIG_DIR}={shlex.quote(str(config_dir))} {sign_in}"
    return (
        f"Claude Code is not using a Claude subscription login in {config_dir} (auth method: {method}); "
        f"run: {sign_in}"
    )


def _agy(config: ModuleType, environment: Mapping[str, str]) -> str:
    answer = _asked((config.AGY_BIN, "login", "--status"), environment)
    if not answer[0]:
        return ""
    sign_in = f"{shlex.quote(config.AGY_BIN)} login"
    return f"Antigravity is not signed in ({answer[2]}); run: {sign_in}"


_CHECKS: Mapping[str, _Check] = MappingProxyType({"codex": _codex, "claude": _claude, "agy": _agy})


def main(billing: str, *logins: str) -> None:
    """Refuse the start unless the settings load, bill nothing, and every CLI `logins` names is signed in."""
    try:
        from orchestrator import config
    except (Exception, SystemExit) as error:  # noqa: BLE001 - any failure leaves what the agents receive unknown
        _refuse("the orchestrator's settings did not load, so what its agents would receive is unknown:", str(error))
    from orchestrator.agents.environment import agent_env
    from orchestrator.service import paths

    environment = agent_env(None)
    received = [name for name in billing.split() if environment.get(name)]
    billed = " ".join(received)
    if billed:
        _refuse(
            f"refusing to start: the orchestrator's settings give its agents {billed}.",
            "Each would bill an API or cloud account instead of the one signed in to in the home;",
            f"remove them from {paths.settings_file()}.",
        )
    answers = [_CHECKS[cli](config, environment) for cli in logins]
    missing = [answer for answer in answers if answer]
    if missing:
        _refuse("not starting: a CLI the orchestrator runs would not use its account's sign-in.", *missing, _SIGN_IN)


if __name__ == "__main__":
    if sys.argv[1:2] == [CODEX_TOKENS]:
        sys.exit(_codex_tokens(Path(sys.argv[2])) or None)
    main(*sys.argv[1:])
