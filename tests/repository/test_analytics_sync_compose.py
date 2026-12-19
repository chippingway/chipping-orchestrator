# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The analytics sync's Compose file as Compose renders it.

Rendered from a disposable sync's settings, the project is the one sync
service and nothing else: no database, no poller, no volume, and a network it
only references. The service runs the sync command in the runtime image as
the image's account, the image's own command dropped, never restarts, and has
a read-only root, no capability, no new privileges, and Docker's default
seccomp profile. It mounts the orchestrator's logs directory read-only at its
own path, not created when missing, and the password file as a secret, and
nothing else: no project directory, home volume, or token. Its environment is
the JSONL file's path, the database URL built from the alias, port 5432,
database, and user, and the password file's path, and the rendering holds no
password, not even one the shell exports as `ANALYTICS_DB_URL`. Every setting
reaches the field it names, an empty JSONL path staying empty rather than
taking the default, the settings example lists every setting with the file's
own default, and a sync missing its logs directory, network, or password file
renders nothing.
"""
from __future__ import annotations

import json
import re
import unittest
from types import MappingProxyType
from typing import Any

from tests.repository import analytics_sync_test_support as support

_SERVICES = "services"
_NETWORKS = "networks"
_SECRETS = "secrets"
_VOLUMES = "volumes"
_DATABASE = "database"
_SECRET = "analytics-db-pgpass"
_NAME = "name"
_SERVICE = (_SERVICES, support.SERVICE)
_SECRET_FILE = (_SECRETS, _SECRET, "file")
_ENV = "environment"
_ENVIRONMENT = (*_SERVICE, _ENV)
_URL = "ANALYTICS_DB_URL"
_LOG_PATH = "ANALYTICS_LOG_PATH"
_LOG_DIR = "LOG_DIR"
_NETWORK = "ANALYTICS_DB_NETWORK"
_PASSFILE = "ANALYTICS_DB_PASSFILE"
_TARGET = "target"
_SOURCE = "source"
_TOKEN = "synthetic-token"
_EXPORTED_URL = f"postgresql://intruder:{support.PASSWORD}-exported@db/x"
_URL_TEMPLATE = "postgresql://{user}@{host}:5432/{name}?connect_timeout=30"
_DEFAULT_URL = _URL_TEMPLATE.format(user=support.DB_USER, host=support.DB_HOST, name=support.DB_NAME)
_DEFAULT_MEMORY = "536870912"
_DEFAULT_PIDS = 64
# What the service renders whatever the sync's paths, with the defaults the
# settings leave in place.
_CONTAINED = MappingProxyType({
    "image": support.ABSENT_IMAGE,
    "user": "agent",
    "entrypoint": ["/opt/chipping-orchestrator/bin/python", "-m", "orchestrator.observability.analytics.sync.cli"],
    "command": None,
    "restart": "no",
    "read_only": True,
    "cap_drop": ["ALL"],
    "security_opt": ["no-new-privileges:true", "seccomp=builtin"],
    "ipc": "private",
    "pull_policy": "never",
    "cpus": 1,
    "mem_limit": _DEFAULT_MEMORY,
    "memswap_limit": _DEFAULT_MEMORY,
    "pids_limit": _DEFAULT_PIDS,
    "tmpfs": ["/tmp:size=16m,mode=1777"],
    _NETWORKS: {_DATABASE: None},
    _SECRETS: [{_SOURCE: _SECRET, _TARGET: _SECRET}],
})
# The settings the example lists for the launcher alone, which the service
# does not read.
_LAUNCHER_ONLY = ("COMPOSE_PROJECT_NAME", "SYNC_OUTPUT", "SYNC_LOCK")
_REFERENCE = re.compile(r"\$\{(\w+)")
_REQUIRED = (_LOG_DIR, _NETWORK, _PASSFILE)
_OTHER_HOST = "pg-primary"
_OTHER_DATABASE = "analytics_archive"
_OTHER_USER = "sync_reader"
_LOGS_ELSEWHERE = "{root}/elsewhere"
# A setting changed from its default, where it lands in the rendering, and
# what it renders as there. `{root}` is the sync's root, `{logs}` its logs
# directory.
_SETTINGS_REACH = (
    ("SYNC_IMAGE", "example/runtime:pinned", (*_SERVICE, "image"), "example/runtime:pinned"),
    ("SYNC_CPUS", "0.5", (*_SERVICE, "cpus"), 0.5),
    ("SYNC_MEMORY", "256m", (*_SERVICE, "mem_limit"), "268435456"),
    ("SYNC_MEMORY", "256m", (*_SERVICE, "memswap_limit"), "268435456"),
    ("SYNC_PIDS", "32", (*_SERVICE, "pids_limit"), 32),
    ("SYNC_TMP_SIZE", "8m", (*_SERVICE, "tmpfs", 0), "/tmp:size=8m,mode=1777"),
    (_LOG_PATH, "{logs}/rotated.jsonl", (*_ENVIRONMENT, _LOG_PATH), "{logs}/rotated.jsonl"),
    # Empty turns the replay off, as it turns the sink off, so it stays empty.
    (_LOG_PATH, "", (*_ENVIRONMENT, _LOG_PATH), ""),
    ("ANALYTICS_DB_HOST", _OTHER_HOST, (*_ENVIRONMENT, _URL), _URL_TEMPLATE.format(
        user=support.DB_USER, host=_OTHER_HOST, name=support.DB_NAME,
    )),
    ("ANALYTICS_DB_NAME", _OTHER_DATABASE, (*_ENVIRONMENT, _URL), _URL_TEMPLATE.format(
        user=support.DB_USER, host=support.DB_HOST, name=_OTHER_DATABASE,
    )),
    ("ANALYTICS_DB_USER", _OTHER_USER, (*_ENVIRONMENT, _URL), _URL_TEMPLATE.format(
        user=_OTHER_USER, host=support.DB_HOST, name=support.DB_NAME,
    )),
    (_LOG_DIR, _LOGS_ELSEWHERE, (*_SERVICE, _VOLUMES, 0, _SOURCE), _LOGS_ELSEWHERE),
    (_LOG_DIR, _LOGS_ELSEWHERE, (*_SERVICE, _VOLUMES, 0, _TARGET), _LOGS_ELSEWHERE),
    (_LOG_DIR, _LOGS_ELSEWHERE, (*_ENVIRONMENT, _LOG_PATH), f"{_LOGS_ELSEWHERE}/analytics.jsonl"),
    (_NETWORK, "pg_default", (_NETWORKS, _DATABASE, _NAME), "pg_default"),
    (_PASSFILE, "{root}/other.pgpass", _SECRET_FILE, "{root}/other.pgpass"),
    ("COMPOSE_PROJECT_NAME", "sync-swift", (_NAME,), "sync-swift"),
)


def _at(rendered: Any, path: tuple[Any, ...]) -> Any:
    for key in path:
        rendered = rendered[key]
    return rendered


def _contained_service(logs: str) -> dict[str, Any]:
    """The whole service the default settings render, with `logs` the sync's logs directory.

    Whole, so that a key handing the container more of the host has to be
    added here to pass.
    """
    mount = {"type": "bind", _SOURCE: logs, _TARGET: logs, "read_only": True}
    mount["bind"] = {"create_host_path": False}
    environment = {_LOG_PATH: f"{logs}/analytics.jsonl", _URL: _DEFAULT_URL}
    environment["PGPASSFILE"] = support.PASSFILE_TARGET
    return {**_CONTAINED, _ENV: environment, _VOLUMES: [mount]}


def _listed(example: str) -> dict[str, str]:
    """The settings the example file assigns, each with the value it gives."""
    listed = {}
    for line in example.splitlines():
        if line and not line.startswith("#"):
            name, _, setting = line.partition("=")
            listed[name] = setting
    return listed


def _read(compose_text: str) -> set[str]:
    """Every setting the example has to list: those the Compose file reads, and the launcher's own."""
    return {*_REFERENCE.findall(compose_text), *_LAUNCHER_ONLY}


class SyncServiceRenderTest(unittest.TestCase):
    """What Compose renders the sync service as from a disposable sync's settings."""

    def setUp(self) -> None:
        support.require_compose()
        self.sync = support.Sync.create(self)

    def test_the_service_is_contained(self) -> None:
        text, rendered = self._render(ANALYTICS_DB_URL=_EXPORTED_URL, GITHUB_TOKEN=_TOKEN)
        network = rendered[_NETWORKS][_DATABASE]
        reach = {
            "top level": sorted(rendered),
            _SERVICES: rendered[_SERVICES],
            "network": (network[_NAME], network["external"]),
            "secret": _at(rendered, _SECRET_FILE),
        }

        self.assertEqual(reach, {
            "top level": [_NAME, _NETWORKS, _SECRETS, _SERVICES],
            _SERVICES: {support.SERVICE: _contained_service(str(self.sync.logs))},
            "network": (self.sync.defaults[_NETWORK], True),
            "secret": str(self.sync.passfile),
        })
        self.assertNotIn(support.PASSWORD, text)
        self.assertNotIn(_TOKEN, text)

    def test_each_setting_reaches_its_field(self) -> None:
        for name, setting, path, expected in _SETTINGS_REACH:
            with self.subTest(name=name, path=path):
                self.sync.write(**{name: self._fill(setting)})
                _, rendered = self._render()

                self.assertEqual(_at(rendered, path), self._fill(expected))

    def test_a_missing_setting_renders_nothing(self) -> None:
        for name in _REQUIRED:
            with self.subTest(name=name):
                self.sync.write(**{name: None})
                refused = self.sync.compose("config")

                self.assertNotEqual(refused.returncode, 0)
                self.assertIn(name, refused.stderr)
                self.assertEqual(refused.stdout, "")

    def _render(self, **environment: str) -> tuple[str, dict[str, Any]]:
        rendered = self.sync.compose("config", "--format", "json", **environment)
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        return rendered.stdout, json.loads(rendered.stdout)

    def _fill(self, spelled: Any) -> Any:
        """`spelled` with this sync's root and logs directory in place, when it is text."""
        if isinstance(spelled, str):
            return spelled.format(root=self.sync.root, logs=self.sync.logs)
        return spelled


class SettingsExampleTest(unittest.TestCase):
    """The settings example lists every setting the sync reads, with the file's own default."""

    def test_the_example_lists_every_setting(self) -> None:
        compose_text = support.COMPOSE_FILE.read_text(encoding=support.ENCODING)
        listed = _listed(support.ENV_EXAMPLE.read_text(encoding=support.ENCODING))

        self.assertEqual(set(listed), _read(compose_text))
        for name, setting in listed.items():
            default = re.search(rf"\$\{{{name}:-([^}}$]*)\}}", compose_text)
            if default is not None and setting:
                with self.subTest(name=name):
                    self.assertEqual(setting, default.group(1))


if __name__ == "__main__":
    unittest.main()
