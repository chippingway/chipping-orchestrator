# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The agent service's GitHub credentials, as docker/deployment.sh renders, checks, and starts them.

A deployment polling repositories of two owners gets its credentials one of
two ways. In token-file mode the settings list each repository's token file,
and the service binds each one alone, read-only, at the path the orchestrator
reads that repository's token from, with no GITHUB_TOKEN in its environment.
In launch-environment mode the settings list none, and the service takes the
GITHUB_TOKEN the shell that starts it exports, by name, never from the
settings file. The check refuses, naming the repository, one left without a
token, and refuses a token given both ways, given by the settings file in any
spelling Compose reads or under an alias, or kept in a directory the container
mounts, the home volume's files included, or in the settings file itself, and
a database URL the settings file gives, off or not, read whole, printing no
value, and a setting Compose fills in from the launch token or an exported
database address, behind a condition or not, printing neither, Compose's own
diagnostics included, or a value spanning lines a further line of which reads
as a setting; `render` refuses the same, and a token given both ways, the
token files listed over several lines included. The
database's password is refused as its URL is. It reads REPOS whole, an
entry a line as well as `;`-separated, and a missing path every repository
needs names them all.
Before starting in token-file mode, `up` makes each bound file's directory in
the home volume as the image's account, then layers the binds over the
service. `probe` checks the settings as it launches them, its placeholder for
an empty REPOS in them, and refuses a token given both ways, as `render`
does. Two deployments on one host keep their own
repositories and verification commands.

What the script asks the daemon, and the containers it would start, are
answered and recorded by a stand-in Docker CLI, so these checks need the
Compose CLI alone; tests/repository/test_deployment_lifecycle.py starts them.
"""
from __future__ import annotations

import functools
import json
import operator
import subprocess
import unittest

from tests.repository import (
    analytics_db_test_support as analytics,
    deployment_test_support as support,
    docker_stand_in_test_support as stand_in,
)

_SECOND = "other/app"
_SECOND_CLONE = "app"
_SECOND_TOKEN = ".config/other/app/token"
_FILES = "GITHUB_TOKEN_FILES"
_GITHUB_TOKEN = "GITHUB_TOKEN"
_LAUNCH_TOKEN = "synthetic-launch-token"
_REFUSED = 1
_CHECK = "check"
_RENDER = "render"
_UP = "up"
_PROBE = "probe"
_ENVIRONMENT = "environment"
_SERVICE = ("services", support.SERVICE)
_FIRST_FILE = f"{support.REPOSITORY}={{home}}/{support.TOKEN_FILE}"
_BOTH_FILES = f"{_FIRST_FILE} {_SECOND}={{home}}/{_SECOND_TOKEN}"
_NO_FILE = "has no GitHub token: GITHUB_TOKEN_FILES lists no token file, and this shell exports no GITHUB_TOKEN."
_FIRST_UNSET = f"{support.REPOSITORY} {_NO_FILE}"
_SECOND_UNSET = f"{_SECOND} {_NO_FILE}"
_DOUBLED = "this shell exports GITHUB_TOKEN and GITHUB_TOKEN_FILES lists token files"
_ASSIGNS = "assigns GITHUB_TOKEN; export it in the shell that runs up instead"
_GLOBAL = "synthetic-global"
_DATABASE_URL = "ANALYTICS_DB_URL"
_DATABASE_ADDRESS = f"postgresql://analytics:{_GLOBAL}@db/analytics"
_DATABASE_ASSIGNED = f"assigns {_DATABASE_URL}, the analytics"
# A database URL a verification command reads before a later line turns it off.
_TURNED_OFF = f"{_DATABASE_ADDRESS}\nVERIFY_COMMANDS=echo ${_DATABASE_URL}\n{_DATABASE_URL}=off"
# The names the database's password goes by, the server's and libpq's, and a
# password a verification command reads.
_POSTGRES_PASSWORD = "POSTGRES_PASSWORD"
_PGPASSWORD = "PGPASSWORD"
_PASSWORD_ASSIGNED = "the analytics database's password, which no deployment setting gives"
_PASSWORD_READ = f'{_GLOBAL}\nVERIFY_COMMANDS=test -z "${_POSTGRES_PASSWORD}"'
# Credentials beside GITHUB_TOKEN a settings file may not give, and what the
# refusal says: a GitHub token under another of its names, the analytics
# database's URL, which carries its password, read whole where it spans lines,
# and refused off too, since a line may read it before a later one turns it
# off, and its password under either name.
_SETTINGS_CREDENTIALS = (
    ("GH_TOKEN", _GLOBAL, "assigns GH_TOKEN, a GitHub token no settings file may hold"),
    ("GIT_TOKEN", _GLOBAL, "assigns GIT_TOKEN, a GitHub token no settings file may hold"),
    (_DATABASE_URL, _DATABASE_ADDRESS, _DATABASE_ASSIGNED),
    (_DATABASE_URL, f"'\n{_DATABASE_ADDRESS}'", _DATABASE_ASSIGNED),
    (_DATABASE_URL, "off", _DATABASE_ASSIGNED),
    (_DATABASE_URL, _TURNED_OFF, _DATABASE_ASSIGNED),
    (_POSTGRES_PASSWORD, _PASSWORD_READ, f"assigns {_POSTGRES_PASSWORD}, {_PASSWORD_ASSIGNED}"),
    (_PGPASSWORD, _GLOBAL, f"assigns {_PGPASSWORD}, {_PASSWORD_ASSIGNED}"),
)
# Where a rootless daemon keeps a named volume's files, under the operator's home.
_VOLUME_DATA = ".local/share/docker/volumes/agent-home/_data"
# A GITHUB_TOKEN line the settings file ends with, the settings it is written
# over, and what the shell exports.
_SETTINGS_TOKENS = (
    (f"GITHUB_TOKEN: {_GLOBAL}", {}, {}),
    (f"export GITHUB_TOKEN={_GLOBAL}", {}, {}),
    (f"GITHUB_TOKEN: {_GLOBAL}", {_FILES: None}, {_GITHUB_TOKEN: _LAUNCH_TOKEN}),
)
# Credential settings, what the shell exports, and what the refusal says,
# with `{home}`, `{project}`, and `{logs}` the deployment's.
_REFUSALS = (
    ({_FILES: None}, {}, (_FIRST_UNSET, _SECOND_UNSET)),
    ({_FILES: None}, {_GITHUB_TOKEN: " "}, (_FIRST_UNSET, _SECOND_UNSET)),
    ({_FILES: _FIRST_FILE}, {}, ("other/app has no GitHub token: GITHUB_TOKEN_FILES lists no token file for it.",)),
    ({}, {_GITHUB_TOKEN: _LAUNCH_TOKEN}, (_DOUBLED,)),
    ({}, {_GITHUB_TOKEN: ""}, (_DOUBLED,)),
    ({_GITHUB_TOKEN: _LAUNCH_TOKEN}, {}, (_ASSIGNS,)),
    ({_FILES: f"{_FIRST_FILE} other/app={{home}}/absent"}, {}, ("other/app's token file {home}/absent is not an",)),
    ({_FILES: f"{_FIRST_FILE} other/app={{project}}/token"}, {}, ("{project}/token is in PROJECT_DIR {project}",)),
    ({_FILES: f"{_FIRST_FILE} other/app={{logs}}/token"}, {}, ("{logs}/token is in LOG_DIR {logs}",)),
    ({_FILES: f"{_FIRST_FILE} other/app={{settings}}"}, {}, ("token file {settings} is the settings file",)),
    ({_FILES: f"{_BOTH_FILES} third/repo={{home}}/{_SECOND_TOKEN}"}, {}, ("a token file for third/repo, which REPOS",)),
    ({_FILES: f"{_BOTH_FILES} {_FIRST_FILE}"}, {}, ("GITHUB_TOKEN_FILES lists acme/api twice.",)),
    ({_FILES: f"{_BOTH_FILES} acme/api:/x"}, {}, ('GITHUB_TOKEN_FILES entry "acme/api:/x" is not owner/name=',)),
    ({_FILES: "acme/api=token"}, {}, ('acme/api\'s token file "token" is not an absolute, normalized path',)),
)
_SWIFT_VERIFY = "swift build;swift test"
# A verification command reading the launch token, which Compose fills in
# from the shell unless the value is in single quotes, and what the refusal
# says after the setting's name; and a value spanning lines a further line of
# which reads as a setting.
_VERIFY = "VERIFY_COMMANDS"
_READS_TOKEN = 'test -z "$GITHUB_TOKEN"'
_REFERENCES = "takes a GitHub token or the analytics database's URL or password from the shell or an earlier line."
_READS_AS_SETTING = f"'pwd\n{_FILES}='"
_PROJECT_NAME = "COMPOSE_PROJECT_NAME"
# Settings Compose fills a credential into, the one credential the shell
# exports, and the setting the refusal names: the launch token read directly,
# behind a condition on another token name the shell does not export, as a
# token file's path, and as a project name Compose would refuse quoting it,
# and the database URL and password the shell exports.
_REFERENCED = (
    ({_FILES: None, _VERIFY: _READS_TOKEN}, {_GITHUB_TOKEN: _LAUNCH_TOKEN}, _VERIFY),
    (
        {_FILES: None, "ALT": "${GH_TOKEN:+ok}", _VERIFY: 'test -z "${ALT:-$GITHUB_TOKEN}"'},
        {_GITHUB_TOKEN: _LAUNCH_TOKEN},
        _VERIFY,
    ),
    ({_FILES: f"{support.REPOSITORY}=$GITHUB_TOKEN"}, {_GITHUB_TOKEN: _LAUNCH_TOKEN}, _FILES),
    ({_FILES: None, _PROJECT_NAME: '"$GITHUB_TOKEN"'}, {_GITHUB_TOKEN: "SYNTHETIC-Launch-Token"}, _PROJECT_NAME),
    ({_VERIFY: 'test -z "$ANALYTICS_DB_URL"'}, {_DATABASE_URL: _DATABASE_ADDRESS}, _VERIFY),
    ({_VERIFY: f'test -z "${_PGPASSWORD}"'}, {_PGPASSWORD: _GLOBAL}, _VERIFY),
)
# A REPOS entry whose clone is relative, and how a missing worktree root's refusal names both repositories.
_RELATIVE = f"{_SECOND}|{_SECOND_CLONE}|main"
_WORKTREES = "WORKTREES_DIR"
_BOTH_NEED = f"Every repository polled here needs it: {support.REPOSITORY} {_SECOND}."
# A directory every repository needs, set to a missing directory, left out, or
# set empty, and the refusal that names both repositories beside it.
_SHARED_PATHS = (
    (_WORKTREES, "{project}/missing", f"missing is not an existing directory. {_BOTH_NEED}"),
    (_WORKTREES, None, f"{_WORKTREES} is not set. {_BOTH_NEED}"),
    (_WORKTREES, "", f"{_WORKTREES} is not set. {_BOTH_NEED}"),
    ("PROJECT_DIR", None, f"PROJECT_DIR is not set. {_BOTH_NEED}"),
    ("LOG_DIR", "", f"LOG_DIR is not set. {_BOTH_NEED}"),
)
# What `up` asks Docker for in token-file mode, in order: a one-off container
# of the image, as its account, over the home volume, making the directories
# the files are bound in, with `{volume}` and `{image}` the deployment's; then
# the start, the binds read from its input.
_MAKE_DIRECTORIES = (
    "run --rm --pull never --network none --read-only --user agent --entrypoint sh"
    " --mount type=volume,source={volume},target=/home/agent {image} -c "
)
_THEN_START = (
    "done token-directories /home/agent/.config/acme/api /home/agent/.config/other/app\ncompose --env-file "
)


def _service(rendered: dict) -> dict:
    """The agent service of a rendering."""
    return functools.reduce(operator.getitem, _SERVICE, rendered)


def _token_binds(rendered: dict) -> dict[str, tuple[str, bool]]:
    """Each bind the service mounts in the container's home: its target, and its source and whether read-only."""
    binds = {}
    for mount in _service(rendered)["volumes"]:
        target = mount["target"]
        if target.startswith(support.HOME_TARGET) and mount["type"] == "bind":
            binds[target] = (mount["source"], mount.get("read_only", False))
    return binds


def _environment(deployment: support.Deployment) -> dict[str, str | None]:
    """The service's environment as `deployment` renders it."""
    rendering = deployment.compose("config", "--format", "json")
    if rendering.returncode:
        raise AssertionError(rendering.stderr)
    return _service(json.loads(rendering.stdout))[_ENVIRONMENT]


@unittest.skipUnless(analytics.DOCKER, support.COMPOSE_SKIP)
class _CredentialCase(unittest.TestCase):
    def setUp(self) -> None:
        if not analytics.docker_answers("compose", "version"):
            self.skipTest(support.COMPOSE_SKIP)
        self.deployment = support.Deployment.create(self)
        (self.deployment.project / _SECOND_CLONE).mkdir()
        second = self.deployment.home / _SECOND_TOKEN
        second.parent.mkdir(parents=True)
        second.write_text("synthetic-token-other\n", encoding=support.ENCODING)
        clone = self.deployment.project / _SECOND_CLONE
        first = self.deployment.defaults["REPOS"]
        repositories = f"{first};{_SECOND}|{clone}|main"
        self.deployment.defaults.update(REPOS=repositories, GITHUB_TOKEN_FILES=self.fill(_BOTH_FILES))
        self.deployment.write()
        self.record = self.deployment.root / "docker-record"
        self.exported = {
            "PATH": stand_in.fake_docker(self.enterContext, support.FAKE_DOCKER),
            "HOME": str(self.deployment.home),
            "FAKE_RECORD": str(self.record),
        }

    def fill(self, template: str | None) -> str | None:
        """`template` with the deployment's paths in it, None kept."""
        deployment = self.deployment
        return template and template.format(
            home=deployment.home, project=deployment.project, logs=deployment.logs, settings=deployment.settings_file,
            volume=deployment.defaults["AGENT_HOME_VOLUME"], image=deployment.defaults["AGENT_IMAGE"],
        )

    def run_script(self, *arguments: str, **environment: str) -> subprocess.CompletedProcess[str]:
        """Run the script as the operator whose home the deployment's stand-in is, with `environment` exported."""
        return self.deployment.script(*arguments, **self.exported, **environment)

    def rendered(self, **environment: str) -> dict:
        """The service as `up` would create it, with `environment` exported."""
        rendering = self.run_script(_RENDER, "--format", "json", **environment)
        self.assertEqual(rendering.returncode, 0, rendering.stderr)
        return json.loads(rendering.stdout)

    def recorded(self) -> str:
        """What the stand-in Docker CLI was asked to start."""
        return self.record.read_text(encoding=support.ENCODING) if self.record.exists() else ""

    def write_filled(self, settings: dict[str, str | None]) -> None:
        """Write the settings, `settings` over the defaults, with the deployment's paths in them."""
        filled = {name: self.fill(setting) for name, setting in settings.items()}
        self.deployment.write(**filled)

    def assert_refused(self, ran: subprocess.CompletedProcess[str], phrases: tuple[str, ...]) -> None:
        """`ran` was refused, saying each of `phrases` with the deployment's paths in it."""
        self.assertEqual(ran.returncode, _REFUSED, ran.stdout)
        unsaid = [phrase for phrase in map(self.fill, phrases) if phrase not in ran.stderr]
        self.assertEqual(unsaid, [], ran.stderr)


class CredentialModeTest(_CredentialCase):
    def test_token_files_bind_read_only_alone(self) -> None:
        rendered = self.rendered()
        expected = {}
        for token in (support.TOKEN_FILE, _SECOND_TOKEN):
            source = str(self.deployment.home / token)
            expected[f"{support.HOME_TARGET}/{token}"] = (source, True)
        self.assertEqual(_token_binds(rendered), expected)
        self.assertIsNone(_service(rendered)[_ENVIRONMENT][_GITHUB_TOKEN])
        checked = self.run_script(_CHECK)
        self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_launch_token_reaches_the_service_by_name(self) -> None:
        self.deployment.write(GITHUB_TOKEN_FILES=None)
        rendered = self.rendered(GITHUB_TOKEN=_LAUNCH_TOKEN)
        self.assertEqual(_token_binds(rendered), {})
        self.assertEqual(_service(rendered)[_ENVIRONMENT][_GITHUB_TOKEN], _LAUNCH_TOKEN)
        self.assertNotIn(_LAUNCH_TOKEN, self.deployment.settings_file.read_text(encoding=support.ENCODING))
        checked = self.run_script(_CHECK, GITHUB_TOKEN=_LAUNCH_TOKEN)
        self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_missing_or_doubled_tokens_are_refused(self) -> None:
        for directory in (self.deployment.project, self.deployment.logs):
            (directory / "token").write_text("synthetic-token-misplaced\n", encoding=support.ENCODING)
        for settings, exported, phrases in _REFUSALS:
            with self.subTest(settings=settings, exported=exported):
                self.write_filled(settings)
                self.assert_refused(self.run_script(_CHECK, **exported), phrases)

    def test_token_in_the_home_volume_is_refused(self) -> None:
        volume = self.deployment.home / _VOLUME_DATA
        volume.mkdir(parents=True)
        (volume / "token").write_text("synthetic-token-misplaced\n", encoding=support.ENCODING)
        self.write_filled({_FILES: f"{_FIRST_FILE} {_SECOND}={volume}/token"})
        checked = self.run_script(_CHECK, FAKE_VOLUME_MOUNTPOINT=str(volume))
        self.assert_refused(checked, (f"{_SECOND}'s token file {volume}/token is in the home volume {volume},",))

    def test_settings_file_token_is_refused(self) -> None:
        for line, settings, exported in _SETTINGS_TOKENS:
            with self.subTest(line=line, exported=exported):
                self.deployment.write(**settings)
                with self.deployment.settings_file.open("a", encoding=support.ENCODING) as written:
                    written.write(f"{line}\n")
                self.assert_refused(self.run_script(_CHECK, **exported), (_ASSIGNS,))

    def test_settings_token_reaches_no_command(self) -> None:
        self.deployment.write(GITHUB_TOKEN=_GLOBAL)
        plan = self.deployment.root / "plan"
        plan.write_text("", encoding=support.ENCODING)
        for arguments in ((_RENDER, "--format", "json"), (_PROBE, str(plan))):
            with self.subTest(command=arguments[0]):
                ran = self.run_script(*arguments)
                self.assert_refused(ran, (_ASSIGNS,))
                self.assertNotIn(_GLOBAL, f"{ran.stdout}{ran.stderr}")
        self.assertEqual(self.recorded(), "")

    def test_render_refuses_doubled_or_bad_tokens(self) -> None:
        listed = self.deployment.defaults[_FILES]
        spanning = f"'\n  {listed}\n'"
        self.deployment.write(GITHUB_TOKEN_FILES=spanning)
        self.assertEqual(len(_token_binds(self.rendered())), 2, "every line's token file is bound")
        for files in (listed, spanning):
            self.deployment.write(GITHUB_TOKEN_FILES=files)
            doubled = self.run_script(_RENDER, GITHUB_TOKEN=_LAUNCH_TOKEN)
            self.assert_refused(doubled, (_DOUBLED,))
            self.assertNotIn(_LAUNCH_TOKEN, f"{doubled.stdout}{doubled.stderr}")
        self.deployment.write(GITHUB_TOKEN_FILES="acme/api=relative/token")
        self.assert_refused(self.run_script(_RENDER), ("lists token files the service cannot bind",))


class SettingsTest(_CredentialCase):
    def test_repositories_are_read_whole(self) -> None:
        listed = self.deployment.defaults["REPOS"].replace(";", "\n")
        self.deployment.write(REPOS=f"'{listed}'")
        checked = self.run_script(_CHECK)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        first = listed.splitlines()[0]
        self.deployment.write(REPOS=f"'{first}\n{_RELATIVE}'", GITHUB_TOKEN_FILES=None)
        refused = self.run_script(_CHECK, GITHUB_TOKEN=_LAUNCH_TOKEN)
        self.assert_refused(refused, (f'the clone of {_SECOND} in REPOS, is "{_SECOND_CLONE}", not an absolute',))

    def test_missing_shared_path_names_all(self) -> None:
        for name, setting, refusal in _SHARED_PATHS:
            with self.subTest(setting=name, value=setting):
                self.deployment.write(**{name: self.fill(setting)})
                self.assert_refused(self.run_script(_UP), (refusal,))
                self.assertEqual(self.recorded(), "")

    def test_deployments_keep_their_own_verification(self) -> None:
        swift = support.Deployment.create(self)
        swift.defaults.update(VERIFY_COMMANDS=_SWIFT_VERIFY, VERIFY_TIMEOUT="1800")
        swift.write()
        environments = [_environment(deployment) for deployment in (self.deployment, swift)]
        verification = [(environment["VERIFY_COMMANDS"], environment["VERIFY_TIMEOUT"]) for environment in environments]
        self.assertEqual(verification, [("", "600"), (_SWIFT_VERIFY, "1800")])
        for name in ("REPOS", "WORKTREES_DIR", "LOG_DIR"):
            with self.subTest(setting=name):
                self.assertNotEqual(environments[0][name], environments[1][name])

    def test_settings_credentials_are_refused(self) -> None:
        for name, setting, refusal in _SETTINGS_CREDENTIALS:
            self.deployment.write(**{name: setting})
            for command in (_CHECK, _RENDER):
                with self.subTest(setting=name, value=setting, command=command):
                    ran = self.run_script(command)
                    self.assert_refused(ran, (refusal,))
                    self.assertNotIn(_GLOBAL, f"{ran.stdout}{ran.stderr}")

    def test_credential_in_a_setting_is_refused(self) -> None:
        for settings, exported, name in _REFERENCED:
            self.deployment.write(**settings)
            for command in (_CHECK, _RENDER):
                with self.subTest(setting=name, exported=list(exported), command=command):
                    ran = self.run_script(command, **exported)
                    self.assert_refused(ran, (f"{name} {_REFERENCES}",))
                    self.assertNotIn(*exported.values(), f"{ran.stdout}{ran.stderr}")

    def test_single_quoted_token_passes(self) -> None:
        self.deployment.write(GITHUB_TOKEN_FILES=None, VERIFY_COMMANDS=f"'{_READS_TOKEN}'")
        checked = self.run_script(_CHECK, GITHUB_TOKEN=_LAUNCH_TOKEN)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        verification = _service(self.rendered(GITHUB_TOKEN=_LAUNCH_TOKEN))[_ENVIRONMENT][_VERIFY]
        self.assertNotIn(_LAUNCH_TOKEN, verification)

    def test_value_reading_as_a_setting_is_refused(self) -> None:
        self.deployment.write(VERIFY_COMMANDS=_READS_AS_SETTING)
        ran = self.run_script(_CHECK, GITHUB_TOKEN=_LAUNCH_TOKEN)
        self.assert_refused(ran, (f"a further line of which reads as a setting, {_FILES}=",))
        self.deployment.write(VERIFY_COMMANDS="'pwd\nmake test'")
        self.assert_refused(self.run_script(_CHECK, GITHUB_TOKEN=_LAUNCH_TOKEN), (_DOUBLED,))


class StartTest(_CredentialCase):
    def test_up_makes_token_directories_then_binds(self) -> None:
        started = self.run_script(_UP, "--force-recreate")
        self.assertEqual(started.returncode, 0, started.stderr)
        recorded = self.recorded()
        self.assertTrue(recorded.startswith(self.fill(_MAKE_DIRECTORIES)), recorded)
        self.assertIn(_THEN_START, recorded)
        for target in (support.TOKEN_FILE, _SECOND_TOKEN):
            self.assertIn(f"target: {support.HOME_TARGET}/{target}\n        read_only: true\n", recorded)

    def test_up_with_a_launch_token_binds_no_file(self) -> None:
        self.deployment.write(GITHUB_TOKEN_FILES=None)
        started = self.run_script(_UP, GITHUB_TOKEN=_LAUNCH_TOKEN)
        self.assertEqual(started.returncode, 0, started.stderr)
        self.assertTrue(self.recorded().startswith("compose --env-file"), self.recorded())
        self.assertNotIn(" -f - ", self.recorded())
        self.assertNotIn(_LAUNCH_TOKEN, self.recorded())

    def test_probe_checks_what_it_launches(self) -> None:
        plan = self.deployment.root / "plan"
        plan.write_text("", encoding=support.ENCODING)
        self.deployment.write(REPOS="", GITHUB_TOKEN_FILES=None, VERIFY_COMMANDS="${REPOS:+echo $GH_TOKEN}")
        ran = self.run_script(_PROBE, str(plan), GH_TOKEN=_GLOBAL)
        self.assert_refused(ran, (f"{_VERIFY} {_REFERENCES}",))
        self.assertNotIn(_GLOBAL, f"{ran.stdout}{ran.stderr}")
        self.assertEqual(self.recorded(), "")
        self.deployment.write(REPOS="", GITHUB_TOKEN_FILES=None)
        launched = self.run_script(_PROBE, str(plan), GH_TOKEN=_GLOBAL)
        self.assertEqual(launched.returncode, 0, launched.stderr)
        self.assertIn(" run --rm --no-deps -T --entrypoint python3 agent", self.recorded())

    def test_probe_refuses_doubled_tokens(self) -> None:
        plan = self.deployment.root / "plan"
        plan.write_text("", encoding=support.ENCODING)
        self.deployment.write(REPOS="")
        ran = self.run_script(_PROBE, str(plan), GITHUB_TOKEN=_LAUNCH_TOKEN)
        self.assert_refused(ran, (_DOUBLED,))
        self.assertEqual(self.recorded(), "", "no container was asked for")

    def test_refused_check_starts_nothing(self) -> None:
        self.deployment.write(GITHUB_TOKEN_FILES=self.fill(_FIRST_FILE))
        self.assert_refused(self.run_script(_UP), ("other/app has no GitHub token",))
        self.assertEqual(self.recorded(), "")
