# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Where the parsed knobs are bound, under the names the tree reads them by."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from orchestrator.observability.analytics import settings as analytics_settings
from tests.observability.analytics.analytics_reload_helpers import reload_analytics as _reload
from tests.support.checkouts import make_checkout
from tests.support.installed_package import installed_copy, launch_installed

_ANALYTICS_LOG_PATH = "ANALYTICS_LOG_PATH"

_ANALYTICS_RETENTION_DAYS = "ANALYTICS_RETENTION_DAYS"

_ANALYTICS_DB_URL = "ANALYTICS_DB_URL"

_TRACK_SKILL_TRIGGERS = "TRACK_SKILL_TRIGGERS"

_TRAJECTORY_LOG_PATH = "TRAJECTORY_LOG_PATH"

_TRAJECTORY_RETENTION_DAYS = "TRAJECTORY_RETENTION_DAYS"

# The six knobs, which are the whole surface this owner answers for.
_KNOBS = (
    _ANALYTICS_LOG_PATH,
    _ANALYTICS_RETENTION_DAYS,
    _ANALYTICS_DB_URL,
    _TRACK_SKILL_TRIGGERS,
    _TRAJECTORY_LOG_PATH,
    _TRAJECTORY_RETENTION_DAYS,
)

_EXPLICIT_LOG_PATH = "/var/log/orch/a.jsonl"

_EXPLICIT_TRAJECTORY_PATH = "/var/log/orch/t.jsonl"

_DB_URL = "postgresql://u:p@db.example.com:5432/orchestrator_analytics"

_DEFAULT_RETENTION_DAYS = 90

_KEEP_FOREVER = "0"

_ENCODING = "utf-8"

_FILE_DB_URL = "postgresql://orchestrator@db.internal:5432/from_the_env_file"

_FILE_LOG_PATH = "/var/log/orch/from-the-env-file.jsonl"

_REPOS = "REPOS"

# The poller's configuration resolves a token for every repository it lists.
_GITHUB_TOKEN = "GITHUB_TOKEN"

_UNSET = "None"

_IMPORTED = "True"

_REPOS_REQUIRED = "orchestrator: REPOS is unset, and an installed package has no default target"

_Settings = dict[str, str]

# A launch's exit status, the lines it printed, and its diagnostics.
_Launched = tuple[int, tuple[str, ...], str]

# What the holder bound, and whether binding it imported the orchestrator's
# configuration, as a fresh interpreter reports them.
_BINDINGS = """
import sys
from orchestrator.observability.analytics import settings
print(settings.ANALYTICS_LOG_PATH)
print(settings.ANALYTICS_DB_URL)
print(settings.TRAJECTORY_LOG_PATH)
print("orchestrator.config" in sys.modules)
"""

# What a case exports, what its home's `.env` holds, and the `_BINDINGS`
# lines it prints, with `{repos}` a clone of the case's own and `{log_dir}`
# its logs directory.
_BINDING_CASES = (
    (
        "both sync knobs exported",
        {_ANALYTICS_LOG_PATH: _EXPLICIT_LOG_PATH, _ANALYTICS_DB_URL: _DB_URL},
        {_TRAJECTORY_LOG_PATH: _EXPLICIT_TRAJECTORY_PATH},
        (_EXPLICIT_LOG_PATH, _DB_URL, _UNSET, "False"),
    ),
    (
        "the path exported, the URL in the .env",
        {_ANALYTICS_LOG_PATH: _EXPLICIT_LOG_PATH},
        {_REPOS: "{repos}", _ANALYTICS_DB_URL: _FILE_DB_URL, _TRAJECTORY_LOG_PATH: _EXPLICIT_TRAJECTORY_PATH},
        (_EXPLICIT_LOG_PATH, _FILE_DB_URL, _EXPLICIT_TRAJECTORY_PATH, _IMPORTED),
    ),
    (
        "the URL exported, the path in the .env",
        {_ANALYTICS_DB_URL: _DB_URL},
        {_REPOS: "{repos}", _ANALYTICS_LOG_PATH: _FILE_LOG_PATH},
        (_FILE_LOG_PATH, _DB_URL, _UNSET, _IMPORTED),
    ),
    (
        "nothing exported",
        {},
        {_REPOS: "{repos}", "LOG_DIR": "{log_dir}", _ANALYTICS_DB_URL: _FILE_DB_URL},
        ("{log_dir}/analytics.jsonl", _FILE_DB_URL, _UNSET, _IMPORTED),
    ),
)


class BoundKnobTest(unittest.TestCase):
    """The holder binds every knob the environment implies, under the name the
    whole tree reads it back by.
    """

    def test_the_environment_lands_on_every_knob(self) -> None:
        _reload({
            _ANALYTICS_LOG_PATH: _EXPLICIT_LOG_PATH,
            _ANALYTICS_DB_URL: _DB_URL,
            _TRACK_SKILL_TRIGGERS: "1",
            _TRAJECTORY_LOG_PATH: _EXPLICIT_TRAJECTORY_PATH,
            _TRAJECTORY_RETENTION_DAYS: _KEEP_FOREVER,
        })
        bound = {
            name: getattr(analytics_settings, name) for name in _KNOBS
        }
        self.assertEqual(
            bound,
            {
                _ANALYTICS_LOG_PATH: Path(_EXPLICIT_LOG_PATH),
                _ANALYTICS_RETENTION_DAYS: _DEFAULT_RETENTION_DAYS,
                _ANALYTICS_DB_URL: _DB_URL,
                _TRACK_SKILL_TRIGGERS: True,
                _TRAJECTORY_LOG_PATH: Path(_EXPLICIT_TRAJECTORY_PATH),
                _TRAJECTORY_RETENTION_DAYS: 0,
            },
        )


class HostConfigurationTest(unittest.TestCase):
    """Which environment an installed package binds the knobs off.

    A fresh interpreter imports a copy of the package laid out the way a
    wheel installs it, from a home of the case's own, with nothing exported
    but what the case names. Given both `ANALYTICS_LOG_PATH` and
    `ANALYTICS_DB_URL`, the holder binds the knobs without importing the
    orchestrator's configuration, so the home's `.env` is not read and no
    `REPOS` is needed. Given less, it imports the configuration first: the
    `.env` answers what the environment left unset, the path defaults under
    the configured `LOG_DIR`, and a package with no `REPOS` exits as a poller
    does.
    """

    def setUp(self) -> None:
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self._site_packages = installed_copy(scratch / "site-packages")
        self._home = scratch / "home"
        self._dotenv = self._home / ".config" / "chipping-orchestrator" / ".env"
        self._dotenv.parent.mkdir(parents=True)
        self._repos = f"acme/api|{make_checkout(scratch / 'clone')}|main"
        self._log_dir = scratch / "logs"

    def test_the_bindings_follow_the_launch(self) -> None:
        for name, exported, dotenv, expected in _BINDING_CASES:
            with self.subTest(name):
                printed = tuple(map(self._fill, expected))

                self.assertEqual(self._bind(exported, dotenv), (0, printed, ""))

    def test_a_package_without_repos_is_refused(self) -> None:
        status, printed, diagnostic = self._bind(
            {_ANALYTICS_LOG_PATH: _EXPLICIT_LOG_PATH}, {_ANALYTICS_DB_URL: _FILE_DB_URL},
        )

        self.assertEqual((status, printed), (1, ()))
        self.assertTrue(diagnostic.startswith(_REPOS_REQUIRED), diagnostic)

    def _bind(self, exported: _Settings, dotenv: _Settings) -> _Launched:
        """Import the holder with `exported` in the environment and `dotenv` in the home's `.env`."""
        settings = "\n".join(map("=".join, dotenv.items()))
        self._dotenv.write_text(self._fill(settings), encoding=_ENCODING)
        environment = {_GITHUB_TOKEN: "synthetic-token"} | exported
        bound = launch_installed(self._site_packages, self._home, ("-c", _BINDINGS), environment)
        return bound.returncode, tuple(bound.stdout.splitlines()), bound.stderr

    def _fill(self, setting: str) -> str:
        """`setting` with this case's clone and logs directory in place."""
        return setting.format(repos=self._repos, log_dir=self._log_dir)


if __name__ == "__main__":
    unittest.main()
