# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Fake agent CLIs and session services for the agent image's entry point and bootstrap script.

No check signs a real account in or reaches a provider. Each fake CLI keeps
its login where its real counterpart does -- Codex an auth file under
`~/.codex`, or under `CODEX_HOME` when that is set, Claude Code a status under
`~/.claude`, or under `CLAUDE_CONFIG_DIR`, Antigravity a secret in the Secret Service -- so a login survives
exactly as long as the home that holds it. Like the real one, fake Codex
reports any auth file that is not empty as a ChatGPT login, tokens or not, and
refuses a `CODEX_HOME` that does not exist. The
fake `chipping-orchestrator` polls nothing: it appends who ran it, from which
home and directory, with or without the session bus, and with which arguments,
to a file in that home.

Without Docker, `docker/entrypoint.sh` runs on the host against those CLIs and
fakes of the session services: a bus that is files in the session's runtime
directory, and a keyring daemon that creates the login keyring under the
password it reads and unlocks it for the session only when the password
matches. The interpreter that runs its start checks is this checkout's own,
with the package read as an installed one, so the real settings loader reads
the `.env` in the disposable home as it does in the image; each session starts
with one that loads and can poll, naming its project as the target, beside an
existing worktree root and log directory and the target's token file in the
home. Fake Claude Code
reports a token login whenever `CLAUDE_CODE_OAUTH_TOKEN` is set, as the real
one does. In an image, the CLIs replace the real ones and the real D-Bus and
GNOME Keyring serve them. Every run gets a scrubbed environment, so no setting
or token the session exports reaches a script or a container. Runbook commands
are read from the runbook itself, so a check runs what an operator would; on
the host, they find the image's start checks in this checkout.
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
import textwrap
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from tests.support.git import run_git

ROOT = Path(__file__).resolve().parents[2]
ENTRYPOINT = ROOT / "docker" / "entrypoint.sh"
BOOTSTRAP = ROOT / "docker" / "bootstrap.sh"
START_CHECKS = ROOT / "docker" / "start_checks.py"
# Where the agent image installs the start checks, which runbook commands name.
IMAGE_START_CHECKS = "/usr/local/lib/chipping-orchestrator/start_checks.py"
RUNBOOK = ROOT / "docs" / "configuration" / "operations.md"
ENCODING = "utf-8"
# The entry point's exit status for a start it refuses.
REFUSED = 78
TIMEOUT = 120
CALLS = "orchestrator-calls"
CLAUDE_STATUS = ".claude/fake-status.json"
SETTINGS = ".config/chipping-orchestrator/.env"
# The repository a configured session polls, and the worktree root and log
# directory its settings name, under the session's root.
REPOSITORY = "acme/api"
WORKTREES = "worktrees"
LOGS = "logs"
KEYRINGS = ".local/share/keyrings"
KEYRING = f"{KEYRINGS}/login.keyring"
UNLOCK = f"{KEYRINGS}/login.password"
# What the operator runs in the setup shell, against the fakes.
SIGN_IN = "codex login --device-auth && claude auth login && agy login"
# The fakes standing in for the three CLIs and the orchestrator, by name, and
# where the agent image keeps each real executable.
CLI_FAKES = (
    ("chipping-orchestrator", "/opt/chipping-orchestrator/bin/chipping-orchestrator"),
    ("codex", "/opt/codex/bin/codex"),
    ("claude", "/opt/claude-code/bin/claude"),
    ("agy", "/opt/antigravity/bin/agy"),
)

_FAKE_ORCHESTRATOR = r"""
        #!/bin/sh
        # Records the start the entry point handed over, in place of polling.
        printf '%s\t%s\t%s\t%s\t%s\n' "$(id -u):$(id -g)" "$HOME" "$PWD" "${DBUS_SESSION_BUS_ADDRESS:+bus}" "$*" \
            >> "$HOME/orchestrator-calls"
        """
_FAKE_CODEX = r"""
        #!/bin/sh
        # Signed in, as the real CLI reports it, while the auth file it keeps holds anything.
        codex_home="${CODEX_HOME:-$HOME/.codex}"
        auth="$codex_home/auth.json"
        if [ -n "${CODEX_HOME:-}" ] && [ ! -d "$CODEX_HOME" ]; then
            echo "Error loading configuration: CODEX_HOME points to \"$CODEX_HOME\", but that path does not exist" >&2
            exit 1
        fi
        case "$*" in
            "login status")
                if [ -s "$auth" ]; then echo "Logged in using ChatGPT"; else echo "Not logged in"; exit 1; fi ;;
            "login --device-auth")
                mkdir -p "$codex_home" && echo '{"tokens": {"access_token": "a", "refresh_token": "r"}}' > "$auth" ;;
            *)
                echo "fake codex cannot $*" >&2; exit 2 ;;
        esac
        """
_FAKE_CLAUDE = r"""
        #!/bin/sh
        # Prints the status a login left in its configuration directory, in the real CLI's JSON.
        config_dir="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
        status="$config_dir/fake-status.json"
        case "$*" in
            "auth status --json")
                if [ -n "${CLAUDE_CODE_OAUTH_TOKEN:-}" ]; then echo '{"loggedIn": true, "authMethod": "oauth_token"}'
                elif [ ! -f "$status" ]; then echo '{"loggedIn": false, "authMethod": "none"}'; exit 1
                else cat "$status"; fi ;;
            "auth login")
                mkdir -p "$config_dir" && echo '{"loggedIn": true, "authMethod": "claude.ai"}' > "$status" ;;
            *)
                echo "fake claude cannot $*" >&2; exit 2 ;;
        esac
        """
_FAKE_AGY = r"""
        #!/bin/sh
        # Keeps its sign-in in the Secret Service, as the real CLI does.
        case "$*" in
            "login --status")
                if ! secret-tool lookup service fake-agy account agent > /dev/null 2>&1; then
                    echo "Error: not signed in; run 'agy login' to sign in"; exit 1
                fi ;;
            login)
                printf 'fake-token' | secret-tool store --label=fake-agy service fake-agy account agent ;;
            *)
                echo "fake agy cannot $*" >&2; exit 2 ;;
        esac
        """
_FAKE_BUS = r"""
        #!/bin/sh
        # The fakes beside this one share files in the session's runtime directory instead of a bus.
        exit 0
        """
_FAKE_KEYRING_DAEMON = r"""
        #!/bin/sh
        # Creates the login keyring under the password on stdin when there is
        # none, and unlocks it for this session when the password matches.
        keyring="$HOME/.local/share/keyrings/login.keyring"
        password=$(cat)
        [ -e "$keyring" ] || printf '%s' "$password" > "$keyring"
        if [ "$(cat "$keyring")" = "$password" ]; then : > "$XDG_RUNTIME_DIR/unlocked"; fi
        """
_FAKE_BUS_QUERIES = r"""
        #!/bin/sh
        # Answers what the entry point asks: whether the keyring owns its name, and whether it is locked.
        case "$*" in
            *NameHasOwner*) echo '   boolean true' ;;
            *Locked*)
                if [ -e "$XDG_RUNTIME_DIR/unlocked" ]; then locked=false; else locked=true; fi
                echo "   variant       boolean $locked" ;;
            *) exit 1 ;;
        esac
        """
_FAKE_SECRET_TOOL = r"""
        #!/bin/sh
        # One secret beside the fake keyring, which only an unlocked session reads or writes.
        secret="$HOME/.local/share/keyrings/fake-secret"
        [ -e "$XDG_RUNTIME_DIR/unlocked" ] || exit 1
        case "$1" in
            store) cat > "$secret" ;;
            lookup) cat "$secret" ;;
            *) exit 2 ;;
        esac
        """
# Runs the script it is given on this checkout's package as an installed
# package would run it, after the interpreter line this file is given.
_INSTALLED_PYTHON = r"""
        import runpy
        import sys

        from orchestrator.service import paths

        paths.is_source_checkout = lambda package_root: False
        sys.argv = [argument for argument in sys.argv[1:] if argument != "-I"]
        runpy.run_path(sys.argv[0], run_name="__main__")
        """
_GIT_INIT = ("init", "-q", "-b", "main")
# A shell line continuation: a backslash ending the line.
_CONTINUED = re.compile(r"\\\n")
_SH_BLOCK = re.compile(r"^ *```sh\n(.*?)^ *```", re.MULTILINE | re.DOTALL)
_ORCHESTRATOR_PYTHON = "orchestrator-python"
_SCRIPTS = MappingProxyType({
    "chipping-orchestrator": _FAKE_ORCHESTRATOR,
    "codex": _FAKE_CODEX,
    "claude": _FAKE_CLAUDE,
    "agy": _FAKE_AGY,
})
_SERVICE_SCRIPTS = MappingProxyType({
    "dbus-daemon": _FAKE_BUS,
    "gnome-keyring-daemon": _FAKE_KEYRING_DAEMON,
    "dbus-send": _FAKE_BUS_QUERIES,
    "secret-tool": _FAKE_SECRET_TOOL,
})
# What the host-side runs keep from the session: where its tools are, and how
# the Docker CLI reaches its daemon.
_KEPT = ("HOME", "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG", "DOCKER_CERT_PATH")
_SYSTEM_PATH = "/usr/bin:/bin"
_EXECUTABLE = 0o755
# A finished run of a script, and the settings a run adds to its environment.
Ran = subprocess.CompletedProcess[str]
_Settings = Mapping[str, str] | None


def write_fakes(directory: Path, *, services: bool) -> None:
    """Write the fake CLIs, and with `services` the fake session services, as executables in `directory`."""
    directory.mkdir(parents=True, exist_ok=True)
    scripts = {**_SCRIPTS, **_SERVICE_SCRIPTS} if services else _SCRIPTS
    for name, script in scripts.items():
        fake = directory / name
        fake.write_text(textwrap.dedent(script).lstrip(), encoding=ENCODING)
        fake.chmod(_EXECUTABLE)


def host_settings(**settings: str) -> dict[str, str]:
    """The session's `PATH` and Docker settings, overlaid with `settings`, and nothing else."""
    kept = {name: os.environ[name] for name in _KEPT if name in os.environ}
    return {"PATH": os.environ.get("PATH", _SYSTEM_PATH), **kept, **settings}


def configure(session: HostSession, lines: str = "", *, repos: bool = True) -> None:
    """Write the orchestrator's settings in `session`'s home: `lines`, after what polling needs if `repos`.

    That is a `REPOS` naming its project, made a checkout, as the target, its
    token file, and an existing worktree root and log directory.
    """
    targets = ""
    if repos:
        project = str(session.project)
        run_git(*_GIT_INIT, project, cwd=session.root, timeout=TIMEOUT)
        for directory in (WORKTREES, LOGS):
            (session.root / directory).mkdir(exist_ok=True)
        store_token(session.home, REPOSITORY, "synthetic-token")
        targets = "\n".join((
            f"REPOS={REPOSITORY}|{project}|main",
            f"WORKTREES_DIR={session.root}/{WORKTREES}",
            f"LOG_DIR={session.root}/{LOGS}",
            "",
        ))
    settings = session.home / SETTINGS
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(f"{targets}{lines}\n", encoding=ENCODING)


def store_token(home: Path, repository: str, token: str) -> Path:
    """Write `token` where the orchestrator in `home` reads `repository`'s token; returns the file."""
    stored = home / ".config" / repository / "token"
    stored.parent.mkdir(parents=True, exist_ok=True)
    stored.write_text(f"{token}\n", encoding=ENCODING)
    return stored


def runbook_setup(marker: str, start_checks: str = IMAGE_START_CHECKS) -> tuple[str, ...]:
    """The setup arguments of the operations runbook's `sh` block holding `marker`, as an operator would run them.

    The commands find the image's start checks at `start_checks`.
    """
    text = RUNBOOK.read_text(encoding=ENCODING)
    block = next(found for found in _SH_BLOCK.findall(text) if marker in found)
    block = block.replace(IMAGE_START_CHECKS, start_checks)
    words = shlex.split(_CONTINUED.sub(" ", block))
    first = words.index("setup") + 1
    return tuple(words[first:words.index("<")])


def run_bootstrap(*arguments: str, **settings: str) -> Ran:
    """Run `docker/bootstrap.sh` with `arguments`, no input, and `settings` over the scrubbed environment."""
    return subprocess.run(
        ("bash", str(BOOTSTRAP), *arguments),
        stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False, timeout=TIMEOUT,
        env=host_settings(**settings),
    )


@dataclass(frozen=True)
class HostSession:
    """A disposable home, project, and temporary directory, with the fakes first on `PATH`."""

    root: Path

    @classmethod
    def create(cls, root: Path) -> HostSession:
        session = cls(root)
        for directory in (session.home, session.project, session.temporary):
            directory.mkdir()
        write_fakes(session.fakes, services=True)
        interpreter = session.fakes / _ORCHESTRATOR_PYTHON
        script = textwrap.dedent(_INSTALLED_PYTHON).lstrip()
        interpreter.write_text(f"#!{sys.executable} -I\n{script}", encoding=ENCODING)
        interpreter.chmod(_EXECUTABLE)
        configure(session)
        return session

    @property
    def home(self) -> Path:
        return self.root / "home"

    @property
    def project(self) -> Path:
        return self.root / "project"

    @property
    def temporary(self) -> Path:
        return self.root / "tmp"

    @property
    def fakes(self) -> Path:
        return self.root / "bin"

    def entrypoint(self, *arguments: str, settings: _Settings = None, given: str = "") -> Ran:
        """Run the entry point from the project directory, with only the fakes and the system's tools on `PATH`.

        Its standard input is `given`, then closed.
        """
        environment = {
            "HOME": str(self.home),
            "PATH": f"{self.fakes}:{_SYSTEM_PATH}",
            "TMPDIR": str(self.temporary),
            "ORCHESTRATOR_PYTHON": str(self.fakes / _ORCHESTRATOR_PYTHON),
            **(settings or {}),
        }
        return subprocess.run(
            ("bash", str(ENTRYPOINT), *arguments),
            cwd=self.project, input=given, capture_output=True, text=True, check=False,
            timeout=TIMEOUT, env=environment,
        )

    def calls(self) -> list[list[str]]:
        """Each start the fake orchestrator recorded, split into its fields."""
        recorded = self.home / CALLS
        if not recorded.exists():
            return []
        return [line.split("\t") for line in recorded.read_text(encoding=ENCODING).splitlines()]
