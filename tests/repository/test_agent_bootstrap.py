# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The agent image's entry point and bootstrap script, run on the host against fakes.

Setup runs its command as the account, in the home and project directory it
was given, with the session bus up and the keyring unlocked, and never starts
the orchestrator; a run started after signing in there starts it once, from
the same home and directory, unlocking the keyring with the password setup
created. The runbook's Codex import replaces the saved login only with a file
Codex accepts that holds its tokens, leaving it as it was otherwise. Each CLI
that is not signed in to its account -- Claude Code signed in with an API key,
and Codex with a login file without tokens, included -- is named with the
command that signs it in, and the orchestrator never starts; only the CLIs
`AGENT_LOGINS` names are asked. A
setting that would bill an API account, a keyring without the password that
unlocks it, one that does not unlock, one that GNOME Keyring replaced, and a
home the account cannot write are each refused in both modes, keeping the
home's files as they were.

A run's start checks load the orchestrator's settings from the home's `.env`
with the real loader. Settings that do not load, for good or for a moment, are
refused, and so are settings that would hand its agents a billing setting,
while a key the agents never receive starts. Each CLI is asked as the
executable the settings name and in the environment the agents get, so a
signed-out executable the settings name, or a Claude token they set, is
refused although the default CLI is signed in; the token's refusal names it
for removal, after which the saved logins start, and a `CODEX_HOME` they set
is named with the command that signs Codex in there, which a start then
accepts, as is a `CLAUDE_CONFIG_DIR`. Either one relative is refused, though
the start's own directory resolves it to a login, since each issue's worktree
would resolve it to another. The sign-ins a refusal prints run the executables
the settings name, even from a path with a space in it. Checks that cannot run are
refused too. Anything else is handed to the orchestrator unchanged, starting
nothing. The bootstrap script refuses unusable settings before it touches
Docker.

`test_agent_home_volume.py` runs the same steps in the image, with the real
D-Bus and GNOME Keyring and a Docker volume as the home.
"""
from __future__ import annotations

import os
import re
import stat
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType

from tests.repository import agent_bootstrap_test_support as support

_SETUP = "setup"
_RUN = "run"
_RUN_ONCE = ("run", "--once")
_LOGINS = "AGENT_LOGINS"
_SHELL = ("sh", "-c")
_BUS = "bus"
_OWNER_ONLY = 0o600
_OWNER_DIRECTORY = 0o700
_UNWRITABLE = 0o500
_EXECUTABLE = 0o755
_IDS = (str(os.getuid()), str(os.getgid()))
_ACCOUNT = ":".join(_IDS)
# Who and where the setup shell is, then the sign-ins an operator runs there.
_PROBE = r'id -u; id -g; printf "%s\n" "$HOME" "$PWD" "${DBUS_SESSION_BUS_ADDRESS:+bus}"'
_SIGN_IN_PROBE = f"{_PROBE}; {support.SIGN_IN}"
# The sign-in command the refusal names for each CLI.
_CODEX_SIGN_IN = "codex login --device-auth"
_CLAUDE_SIGN_IN = "claude auth login"
_AGY_SIGN_IN = "run: agy login"
_SIGN_INS = (_CODEX_SIGN_IN, _CLAUDE_SIGN_IN, _AGY_SIGN_IN)
_SETUP_HINT = "docker/bootstrap.sh setup"
# Claude Code signed in with an API key, as its status reports a Console login.
_API_STATUS = '{"loggedIn": true, "authMethod": "api_key"}'
_API_LOGIN = f"mkdir -p ~/.claude && echo '{_API_STATUS}' > ~/{support.CLAUDE_STATUS}"
# Every setting that would point a CLI at an API account or a cloud provider's billing.
_API_BILLING = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
    "OPENAI_API_KEY",
    "CODEX_API_KEY",
    "GEMINI_API_KEY",
    "AGY_ADC_AUTH",
)
# A Codex login file without tokens, which Codex itself reports as a ChatGPT login.
_TOKENLESS_CODEX = "mkdir -p ~/.codex && echo {} > ~/.codex/auth.json"
# What signs which CLIs in, the CLIs AGENT_LOGINS names (all three when
# None), and what the refusal then names: the sign-in commands it names are
# the only ones it carries.
_MISSING_LOGINS = (
    ("true", None, _SIGN_INS),
    (f"{_CODEX_SIGN_IN} && agy login && {_API_LOGIN}", None, (_CLAUDE_SIGN_IN, "auth method: api_key")),
    ("agy login", "codex claude", (_CODEX_SIGN_IN, _CLAUDE_SIGN_IN)),
    (f"{_TOKENLESS_CODEX} && {_CLAUDE_SIGN_IN}", "codex claude", ("holds no ChatGPT tokens", _CODEX_SIGN_IN)),
)
_ADC = "AGY_ADC_AUTH=true"
_CLAUDE_TOKEN = "CLAUDE_CODE_OAUTH_TOKEN"
_TOKEN_REMOVED = f"remove {_CLAUDE_TOKEN} from the container's environment"
_CODEX_AUTH = ".codex/auth.json"
_IMPORTED = '{"tokens": {"access_token": "imported", "refresh_token": "imported"}}\n'
_REPLACED = MappingProxyType({"auth.json": _IMPORTED.encode()})
# What the runbook's Codex import refuses: nothing, and a file without tokens.
_NOT_IMPORTED = ("", "{}\n")
# The runbook's command that imports a Codex login made elsewhere, as setup's arguments.
_CODEX_IMPORT = support.runbook_setup("--codex-tokens", str(support.START_CHECKS))
_UNLOADED = "the orchestrator's settings did not load"
# Lines of the orchestrator's settings file after a `REPOS` it loads, and what
# the refusal says: billing settings the agents would receive, and a Codex the
# settings name that is signed out while the default one is signed in.
_REFUSED_SETTINGS = (
    (_ADC, "give its agents AGY_ADC_AUTH."),
    ("ANTHROPIC_API_KEY=sk-test\nCLAUDE_CODE_USE_BEDROCK=1", "agents ANTHROPIC_API_KEY CLAUDE_CODE_USE_BEDROCK."),
    (f"{_CLAUDE_TOKEN}=synthetic", _TOKEN_REMOVED),
    ("CODEX_BIN=signed-out-codex", "run: signed-out-codex login --device-auth"),
)
# Settings that launch each CLI from a path with a space in it, which the
# sign-ins a refusal prints have to keep whole.
_CLIS = ("codex", "claude", "agy")
_SPACED = "account"
_SPACED_BINS = (
    f"CODEX_BIN={{fakes}}/{_SPACED} codex\nCLAUDE_BIN={{fakes}}/{_SPACED} claude\nAGY_BIN={{fakes}}/{_SPACED} agy"
)
# A directory the settings can give a CLI's login, and what its refusal says.
_CONFIGURED_HOMES = (
    ("CODEX_HOME", "signed in to a ChatGPT account"),
    ("CLAUDE_CONFIG_DIR", "subscription login"),
)
# The same settings made relative, so each issue's worktree would resolve them
# elsewhere, with a login where the start's own directory resolves them.
_RELATIVE_HOMES = (
    ("CODEX_HOME", ".codex-here", ("auth.json", '{"tokens": {"access_token": "a", "refresh_token": "r"}}')),
    ("CLAUDE_CONFIG_DIR", ".claude-here", ("fake-status.json", '{"loggedIn": true, "authMethod": "claude.ai"}')),
)
# The command a refusal tells the operator to run in the setup shell.
_TOLD = re.compile("; run: (.*)$", re.MULTILINE)
# A Codex that answers every status as signed out.
_SIGNED_OUT = "#!/bin/sh\necho 'Not logged in'\nexit 1\n"
# Git that fails, as a checkout's inspection can for a moment.
_FAILING_GIT = "#!/bin/sh\nexit 1\n"
_BAD_LOGIN_NAMES = (("", "names no CLI"), ("codex,gemini", 'names "gemini"'))
_WRONG_PASSWORD = "wrong"
# A bootstrap command line and settings it must refuse, then its exit status
# and what the refusal says.
_Arguments = tuple[str, ...]
_Command = tuple[_Arguments, dict[str, str]]
_USAGE = (2, "usage: bootstrap.sh")
_ABSOLUTE = (1, "absolute path without a comma")
_BAD_BOOTSTRAPS = (
    (((), {}), _USAGE),
    ((("volume", "extra"), {}), _USAGE),
    ((("volume",), {"AGENT_HOME_VOLUME": "/srv/agent-home"}), (1, "must be a Docker volume name")),
    (((_SETUP,), {}), (1, "PROJECT_DIR must name")),
    (((_SETUP,), {"PROJECT_DIR": "projects"}), _ABSOLUTE),
    (((_SETUP,), {"PROJECT_DIR": "/srv/a,b"}), _ABSOLUTE),
    (((_SETUP,), {"PROJECT_DIR": "/nonexistent/project"}), (1, "is not a directory")),
)
_FAKE_DOCKER = '#!/bin/sh\necho "$*" >> "$(dirname "$0")/docker-calls"\nexit 1\n'
_DOCKER_CALLS = "docker-calls"


def _session(case: unittest.TestCase) -> support.HostSession:
    return support.HostSession.create(Path(case.enterContext(TemporaryDirectory())))


def _files(root: Path) -> dict[str, bytes]:
    """Every file under `root` by relative path, with its bytes."""
    files = filter(Path.is_file, sorted(root.rglob("*")))
    return {str(path.relative_to(root)): path.read_bytes() for path in files}


class _HostCase(unittest.TestCase):
    def setUp(self) -> None:
        self.session = _session(self)

    def assert_refused(self, ran: support.Ran, *phrases: str) -> None:
        """The start was refused naming every phrase, and the orchestrator never started."""
        self.assertEqual(ran.returncode, support.REFUSED, ran.stderr)
        for phrase in phrases:
            self.assertIn(phrase, ran.stderr)
        self.assertEqual(self.session.calls(), [], "the orchestrator never started")

    def sign_in(self, commands: str = support.SIGN_IN) -> None:
        signed = self.session.entrypoint(_SETUP, *_SHELL, commands)
        self.assertEqual(signed.returncode, 0, signed.stderr)

    def assert_started(self) -> None:
        """A run starts the orchestrator."""
        ran = self.session.entrypoint(_RUN)
        self.assertEqual(ran.returncode, 0, ran.stderr)

    def located(self) -> list[str]:
        """The home and the working directory every mode is given."""
        return [str(self.session.home), str(self.session.project)]


class SetupAndRunTest(_HostCase):
    def test_setup_polls_nothing_then_run_polls(self) -> None:
        setup = self.session.entrypoint(_SETUP, *_SHELL, _SIGN_IN_PROBE)
        self.assertEqual(setup.returncode, 0, setup.stderr)
        probed = [*_IDS, *self.located(), _BUS]
        self.assertEqual(setup.stdout.splitlines(), probed)
        self.assertEqual(self.session.calls(), [], "setup never starts the orchestrator")
        created = self._unlock()
        self.assertEqual(created[1], _OWNER_ONLY, "only the account reads the keyring's password")
        ran = self.session.entrypoint(*_RUN_ONCE)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        started = [_ACCOUNT, *self.located(), _BUS, " ".join(_RUN_ONCE)]
        self.assertEqual(self.session.calls(), [started])
        self.assertEqual(self._unlock(), created, "the keyring is unlocked with the password setup created")

    def test_setup_without_a_command_opens_a_shell(self) -> None:
        opened = self.session.entrypoint(_SETUP)
        self.assertEqual(opened.returncode, 0, opened.stderr)
        self.assertIn("The orchestrator is not running.", opened.stderr)
        self.assertEqual(self.session.calls(), [])

    def test_only_the_named_logins_are_asked(self) -> None:
        self.sign_in(f"{_CODEX_SIGN_IN} && {_CLAUDE_SIGN_IN}")
        ran = self.session.entrypoint(_RUN, settings={_LOGINS: "claude,codex"})
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual(len(self.session.calls()), 1)

    def test_other_arguments_start_nothing(self) -> None:
        version = self.session.entrypoint("--version")
        self.assertEqual(version.returncode, 0, version.stderr)
        handed = [_ACCOUNT, *self.located(), "", "--version"]
        self.assertEqual(self.session.calls(), [handed])
        self.assertEqual(list(self.session.temporary.iterdir()), [], "no session bus was started")
        self.assertFalse((self.session.home / support.KEYRINGS).exists(), "no keyring was created")

    def test_codex_import_keeps_the_saved_login(self) -> None:
        self.sign_in(_CODEX_SIGN_IN)
        auth = self.session.home / _CODEX_AUTH
        saved = auth.read_bytes()
        for given in _NOT_IMPORTED:
            with self.subTest(given=given):
                refused = self.session.entrypoint(_SETUP, *_CODEX_IMPORT, given=given)
                self.assertNotEqual(refused.returncode, 0, "a file without tokens is no login")
                self.assertEqual(auth.read_bytes(), saved, "the saved login is kept")
        imported = self.session.entrypoint(_SETUP, *_CODEX_IMPORT, given=_IMPORTED)
        self.assertEqual(imported.returncode, 0, imported.stderr)
        self.assertEqual(_files(auth.parent), dict(_REPLACED), "the import replaced it, leaving nothing staged")

    def test_printed_sign_ins_run_the_configured_clis(self) -> None:
        fakes = self.session.fakes
        for cli in _CLIS:
            (fakes / f"{_SPACED} {cli}").symlink_to(fakes / cli)
        support.configure(self.session, _SPACED_BINS.format(fakes=fakes))
        refused = self.session.entrypoint(_RUN)
        told = _TOLD.findall(refused.stderr)
        self.assertEqual(len(told), len(_CLIS), refused.stderr)
        self.sign_in(" && ".join(told))
        self.assert_started()

    def _unlock(self) -> tuple[bytes, int]:
        """The keyring's password and the file's mode."""
        unlock = self.session.home / support.UNLOCK
        return unlock.read_bytes(), stat.S_IMODE(unlock.stat().st_mode)


class RefusalTest(_HostCase):
    def test_missing_logins_are_named(self) -> None:
        for commands, logins, named in _MISSING_LOGINS:
            with self.subTest(signed_in=commands, logins=logins):
                self.session = _session(self)
                self.sign_in(commands)
                ran = self.session.entrypoint(_RUN, settings={_LOGINS: logins} if logins else None)
                self.assert_refused(ran, *named, _SETUP_HINT)
                unnamed = [sign_in for sign_in in _SIGN_INS if sign_in not in named and sign_in in ran.stderr]
                self.assertEqual(unnamed, [], "a CLI that is signed in, or not asked, is not named")

    def test_bad_login_names_refused_first(self) -> None:
        for logins, refusal in _BAD_LOGIN_NAMES:
            with self.subTest(logins=logins):
                self.assert_refused(self.session.entrypoint(_RUN, settings={_LOGINS: logins}), refusal)
                self.assertEqual(list(self.session.temporary.iterdir()), [], "no session bus was started")

    def test_api_billing_settings_are_refused(self) -> None:
        kept = _files(self.session.home)
        for name in _API_BILLING:
            for mode in (_SETUP, _RUN):
                with self.subTest(setting=name, mode=mode):
                    ran = self.session.entrypoint(mode, "true", settings={name: "set"})
                    self.assert_refused(ran, f"with {name} set")
                    self.assertEqual(_files(self.session.home), kept, "nothing was written to the home")

    def test_damaged_keyring_is_refused_and_kept(self) -> None:
        self.sign_in()
        replaced = self.session.home / support.KEYRINGS / "login_1.keyring"
        replaced.write_text(_WRONG_PASSWORD, encoding=support.ENCODING)
        self._assert_kept("keeps sign-ins in login_1.keyring instead")
        replaced.unlink()
        unlock = self.session.home / support.UNLOCK
        unlock.write_text(_WRONG_PASSWORD, encoding=support.ENCODING)
        self._assert_kept("did not unlock")
        unlock.unlink()
        self._assert_kept("the password that unlocks it, does not")

    def test_relative_cli_homes_are_refused(self) -> None:
        self.sign_in()
        for name, directory, login in _RELATIVE_HOMES:
            with self.subTest(setting=name):
                signed_in = self.session.project / directory
                signed_in.mkdir()
                (signed_in / login[0]).write_text(login[1], encoding=support.ENCODING)
                support.configure(self.session, f"{name}={directory}")
                self.assert_refused(self.session.entrypoint(_RUN), f"{name} is {directory}, a relative path")

    def test_home_the_account_cannot_write_is_refused(self) -> None:
        if not os.getuid():
            self.skipTest("root writes to any home")
        self.session.home.chmod(_UNWRITABLE)
        self.addCleanup(self.session.home.chmod, _OWNER_DIRECTORY)
        missing = {"HOME": str(self.session.root / "missing")}
        for settings in (None, missing):
            with self.subTest(settings=settings):
                self.assert_refused(self.session.entrypoint(_RUN, settings=settings), "owns and can write")

    def _assert_kept(self, refusal: str) -> None:
        """Both modes refuse naming `refusal`, and every file in the home stays as it was."""
        kept = _files(self.session.home)
        for mode in (_SETUP, _RUN):
            with self.subTest(refusal=refusal, mode=mode):
                self.assert_refused(self.session.entrypoint(mode, "true"), refusal)
                self.assertEqual(_files(self.session.home), kept)


class AgentSettingsTest(_HostCase):
    def setUp(self) -> None:
        super().setUp()
        self.sign_in()
        self._fake("signed-out-codex", _SIGNED_OUT)

    def test_settings_agents_would_get_are_refused(self) -> None:
        for lines, refusal in _REFUSED_SETTINGS:
            with self.subTest(settings=lines):
                support.configure(self.session, lines)
                self.assert_refused(self.session.entrypoint(_RUN), refusal)
        support.configure(self.session)
        container = self.session.entrypoint(_RUN, settings={_CLAUDE_TOKEN: "synthetic"})
        self.assert_refused(container, _TOKEN_REMOVED)
        self.assert_started()

    def test_key_no_agent_receives_starts(self) -> None:
        support.configure(self.session, "GEMINI_API_KEY=set")
        self.assert_started()
        self.assertEqual(len(self.session.calls()), 1)

    def test_settings_that_do_not_load_are_refused(self) -> None:
        support.configure(self.session, _ADC, repos=False)
        self.assert_refused(self.session.entrypoint(_RUN), _UNLOADED, "REPOS is unset")
        support.configure(self.session, _ADC)
        self._fake("git", _FAILING_GIT)
        self.assert_refused(self.session.entrypoint(_RUN), _UNLOADED)

    def test_checks_that_cannot_run_are_refused(self) -> None:
        unanswered = {"ORCHESTRATOR_PYTHON": str(self.session.root / "missing")}
        ran = self.session.entrypoint(_RUN, settings=unanswered)
        self.assert_refused(ran, "the start checks did not finish")

    def test_cli_homes_from_settings_are_signed_in(self) -> None:
        for name, refusal in _CONFIGURED_HOMES:
            with self.subTest(setting=name):
                (self.session.home / support.CALLS).unlink(missing_ok=True)
                directory = self.session.home / f"configured-{name}"
                support.configure(self.session, f"{name}={directory}")
                refused = self.session.entrypoint(_RUN)
                self.assert_refused(refused, f"{refusal} in {directory}")
                told = _TOLD.search(refused.stderr)
                self.assertIsNotNone(told, "the refusal names a command")
                self.sign_in(told.group(1))
                self.assert_started()

    def _fake(self, name: str, script: str) -> None:
        fake = self.session.fakes / name
        fake.write_text(script, encoding=support.ENCODING)
        fake.chmod(_EXECUTABLE)


class BootstrapSettingsTest(unittest.TestCase):
    def test_bootstrap_refuses_before_docker(self) -> None:
        fakes = Path(self.enterContext(TemporaryDirectory()))
        docker = fakes / "docker"
        docker.write_text(_FAKE_DOCKER, encoding=support.ENCODING)
        docker.chmod(_EXECUTABLE)
        for command, refused in _BAD_BOOTSTRAPS:
            with self.subTest(command=command):
                self._assert_refused(f"{fakes}:/usr/bin:/bin", command, refused)
        self.assertFalse((fakes / _DOCKER_CALLS).exists(), "no setting reached Docker")

    def _assert_refused(self, searched: str, command: _Command, refused: tuple[int, str]) -> None:
        """`command` exits with the refusal's status, saying what it says, with `searched` as `PATH`."""
        arguments, settings = command
        ran = support.run_bootstrap(*arguments, PATH=searched, **settings)
        self.assertEqual(ran.returncode, refused[0], ran.stderr)
        self.assertIn(refused[1], ran.stderr)


if __name__ == "__main__":
    unittest.main()
