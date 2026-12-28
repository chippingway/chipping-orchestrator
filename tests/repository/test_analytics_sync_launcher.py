# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The analytics sync's launcher: what its check refuses, and what a scheduled run leaves behind.

The check passes a disposable sync, reporting the one container answering to
the database's alias and the image, and one whose JSONL path is empty or
turned off, reporting that a run imports nothing. It refuses, naming what is
wrong and never printing a password: a logs directory that is relative or
missing, a JSONL file outside it as written or through a link, or in a
missing directory, a password file that is missing, open to its group, or
inside the mounted logs, a URL part a URL would read as more, a database URL
or password in the settings file, a network Docker has not got, containers
on it Docker cannot all inspect, an alias written with a final dot or naming
what the sync container's /etc/hosts answers or written as an IPv4 address,
a database setting spanning lines, an alias no container or two containers
answer to, whatever case either writes it in, or whose container does not
expose 5432, an image the host has not got, an output or lock inside the
checkout, in a missing directory, on the password file, or on the JSONL file
itself, as written or through a link, a JSONL path the importer could read
as another file, and settings Compose cannot render.

A run takes the lock without waiting, checks, and starts one one-off sync,
appending a start line, the check's report, the sync's own output, and an
exit line to the output file, and exits with the sync's status; a failed
sync's exit line goes to standard error too. A refused check starts nothing
and exits 1, a run overlapping another starts nothing and exits 75, saying so
in both places, and an output the run cannot keep outside the checkout, or
that is the password file or the JSONL file it replays, by any spelling of
its path the importer reads as that file, is refused before anything is
written.
What the check asks the daemon, and the
one-off container, are a stand-in Docker CLI's, so these checks need the
Compose CLI and flock alone.
"""
from __future__ import annotations

import fcntl
import re
import shutil
import unittest
from pathlib import Path

from tests.repository import analytics_sync_test_support as support, docker_stand_in_test_support as stand_in

_CHECK = "check"
_RUN = "run"
_SET = "1"
_FAKE_ANSWERS = "FAKE_ANSWERS"
_FAKE_CONTAINERS = "FAKE_CONTAINERS"
_LOG_DIR = "LOG_DIR"
_LOG_PATH = "ANALYTICS_LOG_PATH"
_PASSFILE = "ANALYTICS_DB_PASSFILE"
_HOST = "ANALYTICS_DB_HOST"
_NETWORK = "ANALYTICS_DB_NETWORK"
_OUTPUT = "SYNC_OUTPUT"
# A launcher line's UTC stamp, which `_unstamped` replaces with `STAMP` so a
# whole output compares exactly.
_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} UTC (?=analytics-sync: )", re.MULTILINE)
_LOCK_SUFFIX = ".log.lock"
_SYNC_OUTPUT = "analytics_sync: inserted=2 duplicate=0 malformed=0 total_lines=2 duration_s=0.150"
_DRIVER_ERROR = "psycopg.OperationalError: refused"
_RECORD = '{"event": "stage_enter"}\n'
_IMPOSTOR = "/impostor|analytics-db impostor |5432/tcp "
# An impostor answering to the alias in capitals, which Docker's DNS answers
# for it too.
_SHOUTING_IMPOSTOR = "/impostor|ANALYTICS-DB impostor |5432/tcp "
_LOOSE_MODE = 0o640
_OWNER_ONLY = 0o600
_REFUSED = 1
# The report of a check that passes, with `{network}` and `{settings}` the
# sync's.
_PASSED = (
    "analytics-sync: ANALYTICS_DB_HOST analytics-db on {network}: orchestrator-analytics-db, port 5432",
    f"analytics-sync: SYNC_IMAGE {support.ABSENT_IMAGE}: image sha256:fake-image",
    "analytics-sync: {settings} passes the check.",
)
_START = "STAMP analytics-sync: start, settings {settings}"
_REFUSED_CHECK = "STAMP analytics-sync: exit 1: the check refused the settings"
# What the stand-in recorded Compose was asked to run, and what one scheduled
# run asks it.
_RUN_ARGUMENTS = re.compile(r" run (.*)$", re.MULTILINE)
_STARTED = "--rm --no-deps -T sync"
_INSIDE = "{checkout}/docker/analytics-sync.log"
_INSIDE_REFUSAL = f"SYNC_OUTPUT {_INSIDE} lies inside the checkout {{checkout}};"
_REPLAYED = "{logs}/analytics.jsonl"
_ON_THE_INPUT = f"SYNC_OUTPUT {_REPLAYED} is the JSONL file the sync replays, ANALYTICS_LOG_PATH {_REPLAYED};"
# A link to the JSONL file, which the refusals below name as an output.
_LINKED = "{root}/linked.jsonl"
_HARD_LINKED = "{root}/hard-linked.log"
_HARD_LINK_REFUSAL = (
    f"SYNC_OUTPUT {_HARD_LINKED} is the JSONL file the sync replays, ANALYTICS_LOG_PATH {_REPLAYED};"
)
# The JSONL path ending in a blank Python's strip() trims and the shell's
# does not, and the path after a line break inside its quotes, each of which
# the importer reads as the JSONL file itself.
_NONBREAKING = f'"{_REPLAYED}\u00a0"'
_NONBREAKING_REFUSAL = (
    f'ANALYTICS_LOG_PATH "{_REPLAYED}\u00a0" begins or ends with a character other than printable ASCII,'
)
_SPLIT = f'"\n{_REPLAYED}"'
_SPLIT_REFUSAL = f'ANALYTICS_LOG_PATH, rendered "\\n{_REPLAYED}", holds a line break,'
# A link to the JSONL file whose name holds dollar signs, which Compose's
# rendering doubles, set as both paths in quotes that keep them literal.
_DOLLARS = "{logs}/a$b$$c.jsonl"
_DOLLARS_REFUSAL = f"SYNC_OUTPUT {_DOLLARS} is the JSONL file the sync replays, ANALYTICS_LOG_PATH {_DOLLARS};"
# How a run's output can name the JSONL file it replays, its settings with
# `{root}` and `{logs}` the sync's, and the refusal.
_ONTO_THE_INPUT = (
    ("the file itself", {_OUTPUT: _REPLAYED}, _ON_THE_INPUT),
    ("a hard link to it", {_OUTPUT: _HARD_LINKED}, _HARD_LINK_REFUSAL),
    ("its path padded as the importer trims it", {_LOG_PATH: f'"{_REPLAYED} "', _OUTPUT: _REPLAYED}, _ON_THE_INPUT),
    ("its path ending in a nonbreaking space", {_LOG_PATH: _NONBREAKING, _OUTPUT: _REPLAYED}, _NONBREAKING_REFUSAL),
    ("its path after a line break", {_LOG_PATH: _SPLIT, _OUTPUT: _REPLAYED}, _SPLIT_REFUSAL),
    ("a name with dollar signs", {_LOG_PATH: f"'{_DOLLARS}'", _OUTPUT: f"'{_DOLLARS}'"}, _DOLLARS_REFUSAL),
)
# The database's password file as a run's output, with `{passfile}` the
# sync's, and the refusal.
_ON_THE_PASSFILE = "SYNC_OUTPUT {passfile} is the database's password file, ANALYTICS_DB_PASSFILE {passfile};"
# A link to the password file whose name spans lines, which a line of
# Compose's environment would cut short, and the refusal of it as the setting.
_SPLIT_PASSFILE = "{root}/split\n.pgpass"
_SPLIT_PASSFILE_REFUSAL = r'ANALYTICS_DB_PASSFILE, rendered "{root}/split\n.pgpass", holds a line break,'
# How a run's output can name the password file, and the refusal.
_ONTO_THE_PASSFILE = (
    ("the file itself", {_OUTPUT: "{passfile}"}, _ON_THE_PASSFILE),
    ("through a setting spanning lines", {_PASSFILE: f'"{_SPLIT_PASSFILE}"', _OUTPUT: "{passfile}"}, (
        _SPLIT_PASSFILE_REFUSAL
    )),
)
# An alias written with a final dot, which Docker's DNS answers as the name
# without it, and a container answering to it as written.
_DOTTED_HOST = "analytics-db."
_DOTTED_ANSWER = "/impostor|analytics-db. impostor |5432/tcp "
# Containers answering to names the sync container's /etc/hosts answers.
_LOOPBACK_ANSWER = "/impostor|localhost impostor |5432/tcp "
_LOCALNET_ANSWER = "/impostor|ip6-localnet impostor |5432/tcp "
_HOSTS_FILE_REFUSAL = "; the sync container's /etc/hosts answers it, whatever container"
# A container answering to an IPv4 address as an alias, which the sync
# container connects to without asking Docker's DNS.
_NUMERIC_ANSWER = "/impostor|127.0.0.1 impostor |5432/tcp "
_NUMERIC_REFUSAL = "an address the sync container connects to without asking Docker's DNS,"
_AMBIGUOUS = (
    "2 containers on {network} answer to analytics-db, so a connection could reach any of them: "
    "orchestrator-analytics-db impostor."
)
_UNINSPECTED = (
    "Docker could not inspect every container on {network}, so whether one alone answers to "
    "analytics-db is unknown."
)
_PORTLESS = (
    "orchestrator-analytics-db, the one container answering to analytics-db on {network}, "
    "does not expose port 5432."
)
# The password files the refusals below name, and the mode each is given.
_UNUSABLE_PASSFILES = (("{root}/loose.pgpass", _LOOSE_MODE), ("{logs}/inside.pgpass", _OWNER_ONLY))
# Settings and stand-in answers the check is given, with `{root}`,
# `{checkout}`, `{logs}`, `{network}`, `{settings}`, and `{passfile}` the
# sync's, and what its refusal says.
_REFUSALS = (
    ({_LOG_DIR: "logs"}, {}, ('LOG_DIR is "logs", not an absolute, normalized path.',)),
    ({_LOG_DIR: "{root}/missing"}, {}, (
        "LOG_DIR {root}/missing is not an existing directory; Compose does not create it.",
    )),
    ({_LOG_DIR: None}, {}, ("Compose cannot render the service from {settings}:", 'LOG_DIR is "",')),
    ({_LOG_PATH: "{root}/analytics.jsonl"}, {}, (
        "ANALYTICS_LOG_PATH {root}/analytics.jsonl does not lie inside LOG_DIR {logs},",
    )),
    ({_LOG_PATH: "{logs}/outside/analytics.jsonl"}, {}, ("does not lie inside LOG_DIR {logs},",)),
    ({_LOG_PATH: "{logs}/missing/analytics.jsonl"}, {}, (
        "ANALYTICS_LOG_PATH {logs}/missing/analytics.jsonl is in no existing directory.",
    )),
    ({_PASSFILE: "{root}/missing.pgpass"}, {}, (
        "ANALYTICS_DB_PASSFILE {root}/missing.pgpass is not an existing regular file this account can read.",
    )),
    ({_PASSFILE: "{root}/loose.pgpass"}, {}, (
        "ANALYTICS_DB_PASSFILE {root}/loose.pgpass has mode 640; libpq ignores a password file",
    )),
    ({_PASSFILE: "{logs}/inside.pgpass"}, {}, (
        "ANALYTICS_DB_PASSFILE {logs}/inside.pgpass lies inside LOG_DIR {logs}, which the container mounts.",
    )),
    ({_HOST: "db:5433"}, {}, ('ANALYTICS_DB_HOST is "db:5433"; the database URL takes',)),
    ({"ANALYTICS_DB_USER": "sync@reader"}, {}, ('ANALYTICS_DB_USER is "sync@reader"; the database URL takes',)),
    ({_HOST: _DOTTED_HOST}, {_FAKE_ANSWERS: _DOTTED_ANSWER}, (
        'ANALYTICS_DB_HOST is "analytics-db."; Docker\'s DNS answers it as analytics-db, not as written,',
    )),
    ({_HOST: '"analytics-db\n"'}, {}, (
        r'ANALYTICS_DB_HOST, rendered "analytics-db\n", holds a line break,',
    )),
    ({_HOST: "LocalHost"}, {_FAKE_ANSWERS: _LOOPBACK_ANSWER}, (
        'ANALYTICS_DB_HOST is "LocalHost"', _HOSTS_FILE_REFUSAL,
    )),
    ({_HOST: "IP6-LocalNet"}, {_FAKE_ANSWERS: _LOCALNET_ANSWER}, (
        'ANALYTICS_DB_HOST is "IP6-LocalNet"', _HOSTS_FILE_REFUSAL,
    )),
    ({_HOST: "127.0.0.1"}, {_FAKE_ANSWERS: _NUMERIC_ANSWER}, ('ANALYTICS_DB_HOST is "127.0.0.1",', _NUMERIC_REFUSAL)),
    ({_HOST: "0x7F.1"}, {}, ('ANALYTICS_DB_HOST is "0x7F.1",', _NUMERIC_REFUSAL)),
    ({"ANALYTICS_DB_URL": f"postgresql://sync:{support.PASSWORD}@db/analytics"}, {}, (
        "{settings} sets ANALYTICS_DB_URL; the password belongs in ANALYTICS_DB_PASSFILE alone",
    )),
    ({"PGPASSWORD": support.PASSWORD}, {}, ("{settings} sets PGPASSWORD;",)),
    ({}, {"FAKE_NETWORK_MISSING": _SET}, ("Docker has no network {network};",)),
    ({}, {_FAKE_CONTAINERS: ""}, ("No running container on {network} answers to analytics-db;",)),
    ({}, {_FAKE_ANSWERS: "/other|other |5432/tcp "}, ("No running container on {network} answers to analytics-db;",)),
    ({}, {_FAKE_CONTAINERS: "db impostor", _FAKE_ANSWERS: f"{support.DB_ANSWER};{_IMPOSTOR}"}, (_AMBIGUOUS,)),
    ({}, {_FAKE_CONTAINERS: "db impostor", _FAKE_ANSWERS: f"{support.DB_ANSWER};{_SHOUTING_IMPOSTOR}"}, (
        _AMBIGUOUS,
    )),
    ({}, {_FAKE_CONTAINERS: "db second", "FAKE_INSPECT_STATUS": _SET}, (_UNINSPECTED,)),
    ({}, {_FAKE_ANSWERS: "/orchestrator-analytics-db|analytics-db |"}, (_PORTLESS,)),
    ({}, {"FAKE_IMAGE_MISSING": _SET}, (f"This host has no image {support.ABSENT_IMAGE};",)),
    ({_OUTPUT: _INSIDE}, {}, (_INSIDE_REFUSAL,)),
    ({_OUTPUT: _REPLAYED}, {}, (_ON_THE_INPUT,)),
    ({"SYNC_LOCK": _LINKED}, {}, (f"SYNC_LOCK {_LINKED} is the JSONL file the sync replays",)),
    ({_OUTPUT: "{passfile}"}, {}, (_ON_THE_PASSFILE,)),
    ({_OUTPUT: "{root}/missing/analytics-sync.log"}, {}, (
        "SYNC_OUTPUT {root}/missing/analytics-sync.log is in no existing directory.",
    )),
)


def _unstamped(text: str) -> list[str]:
    """The lines of `text`, each launcher stamp replaced with `STAMP`."""
    return _STAMP.sub("STAMP ", text).splitlines()


class _LauncherCase(unittest.TestCase):
    """A disposable sync, with the stand-in Docker CLI first on the PATH."""

    def setUp(self) -> None:
        support.require_compose()
        if shutil.which("flock") is None:
            raise unittest.SkipTest(support.FLOCK_SKIP)
        self.sync = support.Sync.create(self)
        self.record = self.sync.root / "record"
        self.path = stand_in.fake_docker(self.enterContext, support.FAKE_DOCKER)

    def launch(self, *arguments: str, **fake: str):
        settings = {
            "PATH": self.path,
            "FAKE_RECORD": str(self.record),
            _FAKE_ANSWERS: support.DB_ANSWER,
        }
        return self.sync.script(*arguments, **(settings | fake))

    def spelled(self, text: str) -> str:
        sync = self.sync
        return text.format(
            root=sync.root,
            checkout=sync.checkout,
            logs=sync.logs,
            settings=sync.settings_file,
            network=sync.defaults[_NETWORK],
            passfile=sync.passfile,
        )

    def write_spelled(self, overrides: dict[str, str | None]) -> None:
        """Write the settings with `overrides` spelled for this sync, a None dropping one."""
        spelled = {}
        for name, setting in overrides.items():
            spelled[name] = None if setting is None else self.spelled(setting)
        self.sync.write(**spelled)

    def output_lines(self) -> list[str]:
        """The output file's lines, stamps replaced."""
        return _unstamped(self.sync.output.read_text(encoding=support.ENCODING))

    def started(self) -> list[str]:
        """What Compose was asked to run, one entry per one-off container."""
        if not self.record.exists():
            return []
        records = self.record.read_text(encoding=support.ENCODING)
        return _RUN_ARGUMENTS.findall(records)


class SyncCheckTest(_LauncherCase):
    """What the check passes and refuses."""

    def test_a_disposable_sync_passes(self) -> None:
        checked = self.launch(_CHECK)
        report = list(map(self.spelled, _PASSED))

        self.assertEqual((checked.returncode, checked.stderr), (0, ""))
        self.assertEqual(checked.stdout.splitlines(), report)
        self.assertEqual(self.started(), [])

    def test_a_replay_turned_off_passes(self) -> None:
        for spelled in ("", "OFF"):
            with self.subTest(path=spelled):
                self.sync.write(ANALYTICS_LOG_PATH=spelled)
                checked = self.launch(_CHECK)
                turned_off = f'analytics-sync: ANALYTICS_LOG_PATH "{spelled}" turns the replay off'

                self.assertEqual((checked.returncode, checked.stderr), (0, ""))
                self.assertIn(turned_off, checked.stdout)

    def test_unrunnable_settings_are_refused(self) -> None:
        self._plant_unusable_inputs()
        for overrides, fake, expected in _REFUSALS:
            with self.subTest(overrides=overrides, fake=fake):
                self.write_spelled(overrides)
                refused = self.launch(_CHECK, **fake)

                self.assertEqual(refused.returncode, _REFUSED, refused.stdout)
                for fragment in expected:
                    self.assertIn(self.spelled(fragment), refused.stderr)
                self.assertNotIn(support.PASSWORD, refused.stdout + refused.stderr)

    def _plant_unusable_inputs(self) -> None:
        """Links out of and into the logs directory, and the password files the refusals name."""
        (self.sync.logs / "outside").symlink_to(self.sync.root)
        Path(self.spelled(_LINKED)).symlink_to(self.spelled(_REPLAYED))
        for spelled, mode in _UNUSABLE_PASSFILES:
            passfile = Path(self.spelled(spelled))
            shutil.copy(self.sync.passfile, passfile)
            passfile.chmod(mode)


class SyncRunTest(_LauncherCase):
    """What one scheduled run starts, appends, and exits with."""

    def test_a_run_appends_and_exits_with_the_sync(self) -> None:
        ran = self.launch(_RUN, FAKE_SYNC_OUTPUT=_SYNC_OUTPUT)
        appended = (_START, *_PASSED, _SYNC_OUTPUT, "STAMP analytics-sync: exit 0")

        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual((ran.stdout, ran.stderr), ("", ""))
        self.assertEqual(self.output_lines(), list(map(self.spelled, appended)))
        self.assertEqual(self.started(), [_STARTED])

    def test_a_failed_sync_is_visible(self) -> None:
        failed = self.launch(_RUN, FAKE_SYNC_STATUS=_SET, FAKE_SYNC_OUTPUT=_DRIVER_ERROR)
        exited = "STAMP analytics-sync: exit 1"

        self.assertEqual((failed.returncode, failed.stdout), (1, ""))
        self.assertEqual(self.output_lines()[-2:], [_DRIVER_ERROR, exited])
        self.assertEqual(_unstamped(failed.stderr), [exited])

    def test_a_refused_check_starts_nothing(self) -> None:
        refused = self.launch(_RUN, FAKE_NETWORK_MISSING=_SET)
        lines = self.output_lines()

        self.assertEqual(refused.returncode, _REFUSED)
        self.assertIn(self.spelled("analytics-sync: Docker has no network {network};"), "\n".join(lines))
        self.assertEqual(lines[-1], _REFUSED_CHECK)
        self.assertEqual(_unstamped(refused.stderr), [_REFUSED_CHECK])
        self.assertEqual(self.started(), [])

    def test_an_overlapping_run_starts_nothing(self) -> None:
        lock = self.sync.output.with_suffix(_LOCK_SUFFIX)
        with lock.open("a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            skipped = self.launch(_RUN)
        after = self.launch(_RUN)
        line = f"STAMP analytics-sync: skipped: another run holds {lock}"

        self.assertEqual(skipped.returncode, support.BUSY)
        self.assertEqual(self.output_lines()[0], line)
        self.assertEqual(_unstamped(skipped.stderr), [line])
        self.assertEqual(after.returncode, 0, after.stderr)
        self.assertEqual(self.started(), [_STARTED])

    def test_an_output_on_the_input_leaves_it_alone(self) -> None:
        replayed = Path(self.spelled(_REPLAYED))
        replayed.write_text(_RECORD, encoding=support.ENCODING)
        Path(self.spelled(_HARD_LINKED)).hardlink_to(replayed)
        Path(self.spelled(_DOLLARS)).hardlink_to(replayed)
        for name, overrides, said in _ONTO_THE_INPUT:
            with self.subTest(name):
                self.write_spelled(overrides)
                refused = self.launch(_RUN)

                self.assertEqual((refused.returncode, refused.stdout), (_REFUSED, ""))
                self.assertIn(self.spelled(said), refused.stderr)
                self.assertEqual(replayed.read_text(encoding=support.ENCODING), _RECORD)
                self.assertEqual(self.started(), [])

    def test_an_output_on_the_passfile_is_refused(self) -> None:
        password = self.sync.passfile.read_bytes()
        Path(self.spelled(_SPLIT_PASSFILE)).hardlink_to(self.sync.passfile)
        for name, overrides, said in _ONTO_THE_PASSFILE:
            with self.subTest(name):
                self.write_spelled(overrides)
                refused = self.launch(_RUN)

                self.assertEqual((refused.returncode, refused.stdout), (_REFUSED, ""))
                self.assertIn(self.spelled(said), refused.stderr)
                self.assertEqual(self.sync.passfile.read_bytes(), password)
                self.assertEqual(self.started(), [])

    def test_an_output_in_the_checkout_is_refused(self) -> None:
        inside = Path(self.spelled(_INSIDE))
        self.sync.write(SYNC_OUTPUT=str(inside))
        refused = self.launch(_RUN)

        self.assertEqual((refused.returncode, refused.stdout), (_REFUSED, ""))
        self.assertIn(self.spelled(_INSIDE_REFUSAL), refused.stderr)
        self.assertFalse(inside.exists())
        self.assertFalse(inside.with_suffix(_LOCK_SUFFIX).exists())
        self.assertEqual(self.started(), [])
