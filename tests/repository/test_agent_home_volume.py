# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The agent home volume and the agent image's entry point, in Docker, over disposable volumes.

The bootstrap script creates a labeled named volume that the image's account
owns, owner-only, keeps one it finds, and refuses, changing nothing, one that
holds files another account owns, even when Docker fails to inspect it; the
repair its refusal suggests then hands the volume to the account, of an image
whose GID the base image already names `users` too. Setup through it runs as
the image's account with the volume as its home and the project directory
mounted at its own path as its working directory, with the session bus up, and
starts no orchestrator; the fake CLIs sign in there, Antigravity's into the
image's GNOME Keyring, and the orchestrator's settings name the project, a
worktree root and logs directory in it, and a token file in the home. A new
container over the same volume then runs the daemon's mode: the keyring setup
created unlocks with the password beside it, every login is still there, and
the orchestrator starts once, as the same account, in the same home and
directory. A login keyring GNOME Keyring cannot read stops both modes, kept as
it was, until it is moved aside and Antigravity signs in again.

With the real CLIs and the installed orchestrator's settings loaded, a home
nobody signed in to stops the daemon's mode naming each CLI's sign-in, and an
API key in the environment stops it too, as do a cloud login setting and a
Claude token in the orchestrator's settings file, a Codex login file without
tokens, a Claude Code directory the settings name, which the refusal's
sign-in carries, and a relative Codex home. Each pinned CLI keeps the image's
policies: Codex counts an API key as no login, keeping the file, and never
looks for an update; Claude Code refuses to update or to run on an API key;
Antigravity reports its updater disabled. The runbook's Codex import, run there as written, keeps the saved
login when given a file without tokens and replaces it with one that has them.

Building downloads the base image, the locked packages, the three CLI
releases, and the Secret Service client the fakes use, so these checks run only
when `IMAGE_BUILD_TESTS=1` asks for them, and skip with that reason otherwise.
None of them signs a real account in or reaches a provider.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import unittest
import uuid
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.repository import agent_bootstrap_test_support as support, image_test_support as images

_HOME = "/home/agent"
_LABEL = "io.github.chippingway.chipping-orchestrator.agent-home"
_VOLUME = "volume"
_SCRIPT = "-c"
_NO_NETWORK = ("--rm", "--init", "--pull", "never", "--network", "none")
_AS_ROOT = ("--user", "0:0")
_UID, _GID = images.AGENT_IDS
_ACCOUNT = f"{_UID}:{_GID}"
_OWNED = (f"700 {_ACCOUNT}",)
_BY_ROOT = ("700 0:0",)
# A GID the base image already gives the group `users`, which the account then shares.
_SHARED_GID = 100
_SHARED_ACCOUNT = f"{_UID}:{_SHARED_GID}"
_SHARED_OWNED = (f"700 {_SHARED_ACCOUNT}",)
_OWNER_PROBE = f'stat -c "%a %u:%g" {_HOME}'
_KEYRING_PROBE = f'cd {_HOME} && stat -c "%a %u:%g" {support.KEYRING} {support.UNLOCK}'
# Both keyring files, readable by the account alone.
_PRIVATE = f"600 {_ACCOUNT}"
_KEYRING_FILES = (_PRIVATE, _PRIVATE)
_PROBE = r'id -u; id -g; id -un; printf "%s\n" "$HOME" "$PWD" "${DBUS_SESSION_BUS_ADDRESS:+bus}"'
# Settings the orchestrator loads and can poll with, naming the working
# directory, made a checkout, as its target, a worktree root and a logs
# directory in it, and the target's token file in the home.
_POLLED = f"{support.WORKTREES} {support.LOGS} ~/.config/{support.REPOSITORY}"
_LOADABLE = (
    f"git init -q -b main && mkdir -p ~/.config/chipping-orchestrator {_POLLED}"
    f" && echo synthetic-token > ~/.config/{support.REPOSITORY}/token"
    f" && printf 'REPOS={support.REPOSITORY}|%s|main\\n"
    f"WORKTREES_DIR=%s/{support.WORKTREES}\\nLOG_DIR=%s/{support.LOGS}\\n'"
    f' "$PWD" "$PWD" "$PWD" > ~/{support.SETTINGS}'
)
_HOME_PROJECT = f"mkdir -p ~/project && cd ~/project && {_LOADABLE}"
_SETUP_COMMAND = f"{_PROBE}; {support.SIGN_IN}; touch from-setup; {_LOADABLE}"
_SETUP_IDENTITY = (str(_UID), str(_GID), "agent", _HOME)
_RUN = "run"
_SETUP = "setup"
_AGY_LOGIN = (_SETUP, "agy", "login")
_DAEMON_START = (_RUN, "--once")
_SIGN_INS = ("codex login --device-auth", "claude auth login", "run: agy login")
_API_KEY = "ANTHROPIC_API_KEY"
_WITH_KEY = ("--env", f"{_API_KEY}=set")
_KEY_REFUSED = (f"with {_API_KEY} set",)
_CLAUDE_TOKEN = "CLAUDE_CODE_OAUTH_TOKEN"
_CLAUDE_DIR = "CLAUDE_CONFIG_DIR"
_CLAUDE_DIR_SIGN_IN = f"run: {_CLAUDE_DIR}={_HOME}/other claude auth login"
# What a start is given, what the home's settings become first, and what its
# refusal says: a setting that bills a cloud account, a Claude token that
# Claude Code, asked in the agents' environment, reports as its login, named
# for removal, a Codex login file without tokens, which Codex reports as signed
# in, a Claude Code directory of the settings' own, named in its sign-in, and a
# relative Codex home.
_UNSIGNED = (
    ((), _HOME_PROJECT, _SIGN_INS),
    (_WITH_KEY, "true", _KEY_REFUSED),
    ((), f"echo AGY_ADC_AUTH=true >> ~/{support.SETTINGS}", ("give its agents AGY_ADC_AUTH.",)),
    ((), f"{_HOME_PROJECT} && echo {_CLAUDE_TOKEN}=synthetic >> ~/{support.SETTINGS}", (f"remove {_CLAUDE_TOKEN}",)),
    ((), f"{_HOME_PROJECT} && mkdir -p ~/.codex && echo {{}} > ~/.codex/auth.json", ("holds no ChatGPT tokens",)),
    ((), f"{_HOME_PROJECT} && echo {_CLAUDE_DIR}={_HOME}/other >> ~/{support.SETTINGS}", (_CLAUDE_DIR_SIGN_IN,)),
    ((), f"{_HOME_PROJECT} && echo CODEX_HOME=.codex >> ~/{support.SETTINGS}", ("CODEX_HOME is .codex, a relative",)),
)
_UNREADABLE = "could not read"
_DAMAGED = "damaged"
# A Docker CLI that fails every volume inspection, then the real one's path.
_EXECUTABLE = 0o755
_BLIND_DOCKER = '#!/bin/sh\nif [ "$1 $2" = "volume inspect" ]; then exit 1; fi\nexec '
_FOREIGN_OWNER = f"belongs to 0:0, not to the account agent, {_SHARED_ACCOUNT}"
# An image that is the agent image with the fakes in place of the CLIs and
# the orchestrator, and the Secret Service client the fake Antigravity uses.
_FAKE_IMAGE = "\n".join((
    "ARG AGENT_IMAGE",
    "FROM ${AGENT_IMAGE}",
    "USER root",
    "RUN apt-get update && apt-get install -y --no-install-recommends libsecret-tools && rm -rf /var/lib/apt/lists/*",
    *(f"COPY --chmod=0755 {name} {target}" for name, target in support.CLI_FAKES),
    "USER agent",
    "",
))
# Run with the real CLIs on an empty home and no network: what each reports
# about its updates and about an API key, and what the runbook's Codex import,
# the first argument, does with a file without tokens and with the second
# argument, a login of the shape Codex reads, holding synthetic tokens.
_POLICY_PROBE = r"""
echo "doctor: $(codex doctor --json 2>/dev/null | grep -o '"check for update on startup": *"[a-z]*"')"
mkdir -p ~/.codex && printf '{"auth_mode": "apikey", "OPENAI_API_KEY": "sk-test"}' > ~/.codex/auth.json
echo "codex: $(codex login status 2>&1) $(test -f ~/.codex/auth.json && echo kept)"
echo '{}' | sh -c "$1" > /dev/null 2>&1; echo "import without tokens: $? $(cat ~/.codex/auth.json)"
printf '%s' "$2" | sh -c "$1" > /dev/null 2>&1; echo "import with tokens: $? $(codex login status 2>&1)"
echo "claude update: $(claude update 2>&1 | tail -n 1)"
echo "claude key: $(ANTHROPIC_API_KEY=sk-ant-test timeout 60 claude -p hello 2>&1 | head -n 1)"
timeout 10 agy --print-timeout 3s --print hello > /dev/null 2>&1
echo "agy: $(grep -rh auto_updater ~/.gemini/antigravity-cli/log)"
"""
_POLICIES = tuple(re.compile(policy, re.MULTILINE) for policy in (
    r'^doctor: "check for update on startup": *"false"$',
    r"^codex: Not logged in kept$",
    r'^import without tokens: [1-9][0-9]* \{"auth_mode": "apikey"',
    r"^import with tokens: 0 Logged in using ChatGPT$",
    r"^claude update: Updates are disabled by your administrator\.",
    r"^claude key: .*\(forceLoginMethod\)",
    r"^agy: .*Auto-update disabled via environment variable AGY_CLI_DISABLE_AUTO_UPDATE$",
))
_SYNTHETIC_LOGIN = json.dumps({"tokens": {
    "id_token": "eyJhbGciOiJub25lIn0.e30.c2ln", "access_token": "synthetic", "refresh_token": "synthetic",
}})
_EMPTY_HOME = ("--tmpfs", f"{_HOME}:uid={_UID},gid={_GID},mode=0700")
_Strings = tuple[str, ...]


def _project(case: unittest.TestCase) -> Path:
    """An empty project directory the account can write."""
    project = Path(case.enterContext(TemporaryDirectory()))
    if not os.getuid():
        os.chown(project, _UID, _GID)
    return project


def _owner(path: Path) -> tuple[int, int]:
    found = path.stat()
    return found.st_uid, found.st_gid


def _seen(project: Path) -> list[str]:
    """What the setup probe prints: the account, the home, `project`, and the session bus."""
    return [*_SETUP_IDENTITY, str(project), "bus"]


def _started(project: Path) -> str:
    """The fake orchestrator's record of the daemon's start in `project`."""
    fields = (_ACCOUNT, _HOME, str(project), "bus", " ".join(_DAEMON_START))
    return "\t".join(fields)


def _blind_docker(case: unittest.TestCase) -> str:
    """A `PATH` whose `docker` fails every volume inspection and runs the real one otherwise."""
    directory = Path(case.enterContext(TemporaryDirectory()))
    blind = directory / "docker"
    real = shutil.which("docker")
    blind.write_text(f'{_BLIND_DOCKER}{real} "$@"\n', encoding=support.ENCODING)
    blind.chmod(_EXECUTABLE)
    return f"{directory}:{os.environ['PATH']}"


@dataclass(frozen=True)
class _Home:
    """A named volume nothing used before, as the home of the containers a test starts."""

    image: str
    volume: str

    @classmethod
    def create(cls, case: unittest.TestCase, image: str) -> _Home:
        """A new volume name for `image`'s containers, removed with `case`."""
        token = uuid.uuid4().hex
        home = cls(image, f"chipping-orchestrator-test-home-{token}")
        case.addCleanup(images.docker, _VOLUME, "rm", "--force", home.volume)
        return home

    def bootstrap(self, *arguments: str, project: Path | None = None, path: str = "") -> support.Ran:
        settings = {"AGENT_IMAGE": self.image, "AGENT_HOME_VOLUME": self.volume}
        if project:
            settings["PROJECT_DIR"] = str(project)
        if path:
            settings["PATH"] = path
        return support.run_bootstrap(*arguments, **settings)

    def container(self, *command: str, options: _Strings = ()) -> support.Ran:
        """Run `command` in a new container with this volume as its home, and no network."""
        mounted = ("--mount", f"type=volume,source={self.volume},target={_HOME}")
        arguments = (*_NO_NETWORK, *mounted, *options, self.image, *command)
        return images.docker(_RUN, *arguments)

    def shell(self, script: str, options: _Strings = ()) -> support.Ran:
        return self.container(_SCRIPT, script, options=(*options, "--entrypoint", "sh"))

    def read(self, relative: str) -> str:
        """A file in the home, or nothing when it does not exist."""
        return self.shell(f'cat "$HOME/{relative}" 2> /dev/null').stdout

    def lines(self, script: str, options: _Strings = ()) -> _Strings:
        return tuple(self.shell(script, options=options).stdout.splitlines())

    def daemon(self, project: Path) -> support.Ran:
        """Start the daemon's mode with `project` mounted at its own path as the working directory, as setup does."""
        bound = ("--mount", f"type=bind,source={project},target={project}", "--workdir", str(project))
        return self.container(*_DAEMON_START, options=bound)


class AgentHomeVolumeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if os.environ.get(images.OPT_IN) != "1" or not images.docker_builds():
            raise unittest.SkipTest(images.BUILD_SKIP)
        checkout = images.planted_checkout(cls.enterClassContext, cls.addClassCleanup)
        cls.agent = images.build_image(checkout, cls.addClassCleanup)
        context = Path(cls.enterClassContext(TemporaryDirectory()))
        support.write_fakes(context, services=False)
        (context / "Dockerfile").write_text(_FAKE_IMAGE, encoding=support.ENCODING)
        cls.fake = images.build_image(context, cls.addClassCleanup, "--build-arg", f"AGENT_IMAGE={cls.agent}")
        shared = ("--target", "runtime", "--build-arg", f"AGENT_GID={_SHARED_GID}")
        cls.shared = images.build_image(checkout, cls.addClassCleanup, *shared)

    def test_volume_created_for_the_account_and_kept(self) -> None:
        home = _Home.create(self, self.fake)
        self.assertEqual(home.bootstrap(_VOLUME).returncode, 0)
        labels = images.docker(_VOLUME, "inspect", "--format", "{{json .Labels}}", home.volume).stdout
        self.assertIn(_LABEL, json.loads(labels))
        self.assertEqual(home.lines(_OWNER_PROBE, _AS_ROOT), _OWNED)
        home.shell("echo kept > ~/kept")
        self.assertEqual(home.bootstrap(_VOLUME).returncode, 0)
        self.assertEqual(home.read("kept"), "kept\n", "an existing home keeps its files")

    def test_volume_another_account_owns_is_refused(self) -> None:
        home = _Home.create(self, self.shared)
        images.docker(_VOLUME, "create", home.volume)
        home.shell(f"chown 0:0 {_HOME}", options=_AS_ROOT)
        for searched in ("", _blind_docker(self)):
            with self.subTest(inspection_fails=bool(searched)):
                refused = home.bootstrap(_VOLUME, path=searched)
                self.assertEqual(refused.returncode, 1, refused.stderr)
                self.assertIn(_FOREIGN_OWNER, refused.stderr)
                self.assertEqual(home.lines(_OWNER_PROBE, _AS_ROOT), _BY_ROOT, "nothing in the volume was changed")
        repair = shlex.split(refused.stderr.splitlines()[-1])
        repaired = images.docker(*repair[1:])
        self.assertEqual(repaired.returncode, 0, repaired.stderr)
        self.assertEqual(home.bootstrap(_VOLUME).returncode, 0)
        self.assertEqual(home.lines(_OWNER_PROBE, _AS_ROOT), _SHARED_OWNED)

    def test_setup_and_daemon_share_one_home(self) -> None:
        home, project = _Home.create(self, self.fake), _project(self)
        setup = home.bootstrap(_SETUP, "sh", _SCRIPT, _SETUP_COMMAND, project=project)
        self.assertEqual(setup.returncode, 0, setup.stderr)
        self.assertEqual(setup.stdout.splitlines(), _seen(project))
        self.assertEqual(home.read(support.CALLS), "", "setup starts no orchestrator")
        self.assertEqual(_owner(project / "from-setup"), images.AGENT_IDS)
        daemon = home.daemon(project)
        self.assertEqual(daemon.returncode, 0, daemon.stderr)
        calls = home.read(support.CALLS).splitlines()
        self.assertEqual(calls, [_started(project)], "the daemon starts it once")
        self.assertEqual(home.lines(_KEYRING_PROBE), _KEYRING_FILES)

    def test_unreadable_keyring_is_refused_and_kept(self) -> None:
        home = _Home.create(self, self.fake)
        ran = home.container(_SETUP, "sh", _SCRIPT, f"{support.SIGN_IN} && {_HOME_PROJECT}")
        self.assertEqual(ran.returncode, 0, ran.stderr)
        home.shell(f"printf {_DAMAGED} > ~/{support.KEYRING}")
        for mode in ((_RUN,), _AGY_LOGIN, (_RUN,)):
            with self.subTest(mode=mode):
                ran = home.container(*mode)
                self.assertEqual(ran.returncode, support.REFUSED, ran.stderr)
                self.assertIn(_UNREADABLE, ran.stderr)
        self.assertEqual(home.read(support.KEYRING), _DAMAGED, "the keyring is kept as it was")
        home.shell(f"mv ~/{support.KEYRINGS} ~/old-keyrings")
        self.assertEqual(home.container(*_AGY_LOGIN).returncode, 0)
        ran = home.container(_RUN)
        self.assertEqual(ran.returncode, 0, ran.stderr)

    def test_real_clis_stop_the_daemon_unsigned(self) -> None:
        home = _Home.create(self, self.agent)
        for options, settings, phrases in _UNSIGNED:
            with self.subTest(options=options, settings=settings):
                home.shell(settings)
                stopped = home.container(options=options)
                self.assertEqual(stopped.returncode, support.REFUSED, stopped.stderr)
                self.assertEqual([phrase for phrase in phrases if phrase not in stopped.stderr], [])

    def test_pinned_clis_keep_the_image_policies(self) -> None:
        options = (*_NO_NETWORK, *_EMPTY_HOME, "--entrypoint", "bash")
        probe = (_SCRIPT, _POLICY_PROBE, "bash", support.runbook_setup("--codex-tokens")[-1], _SYNTHETIC_LOGIN)
        probed = images.docker(_RUN, *options, self.agent, *probe)
        self.assertEqual(probed.returncode, 0, probed.stderr)
        missing = [policy.pattern for policy in _POLICIES if not policy.search(probed.stdout)]
        self.assertEqual(missing, [], probed.stdout)


if __name__ == "__main__":
    unittest.main()
