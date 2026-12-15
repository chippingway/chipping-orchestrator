# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Where the polling process writes, and what it does when the file will not."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from orchestrator import config
from orchestrator.runtime import logs

_LOG_DIR_ATTR = "LOG_DIR"
_HANDLER_ATTR = "rotating_file_handler"
_LOG_FILE_NAME = "orchestrator.log"
_UNWRITABLE = "read-only file system"
_LOG_CHANNEL = "orchestrator"
_LEVEL = "INFO"
_REPO_ROOT = Path(__file__).resolve().parents[2]
_PROBE_TIMEOUT = 60
_DEFAULT_RETENTION_DAYS = 90
_LOGS = "logs"
# One case: the settings beside `LOG_DIR`, and where the runtime log, audit,
# analytics, and trajectory sinks land under them.
_Sinks = list[str | None]
_Relocation = tuple[dict[str, str], _Sinks]
# Where a fresh process puts each log and sink, and the two retention windows,
# as the polling process resolves them at startup.
_PROBE = """
import json

from orchestrator import config
from orchestrator.observability.analytics import settings
from orchestrator.runtime import logs

handler = logs.rotating_file_handler()
handler.close()
paths = (handler.baseFilename, config.EVENT_LOG_PATH, settings.ANALYTICS_LOG_PATH, settings.TRAJECTORY_LOG_PATH)
print(json.dumps([
    *(None if path is None else str(path) for path in paths),
    settings.ANALYTICS_RETENTION_DAYS,
    settings.TRAJECTORY_RETENTION_DAYS,
]))
"""


def _resolved(state: Path, **settings: str) -> list[object]:
    """What a fresh process with `LOG_DIR` under `state` and `settings` resolves."""
    probed = subprocess.run(
        (sys.executable, "-c", _PROBE),
        cwd=_REPO_ROOT, capture_output=True, text=True, check=True, timeout=_PROBE_TIMEOUT,
        env={
            "PATH": os.environ.get("PATH", os.defpath),
            "HOME": str(state),
            "ORCHESTRATOR_SKIP_DOTENV": "1",
            "ORCHESTRATOR_TOKEN_FILE": str(state / "missing-token"),
            "LOG_DIR": str(state / _LOGS),
            **settings,
        },
    )
    return json.loads(probed.stdout)


def _relocations(state: Path) -> tuple[_Relocation, ...]:
    """The inherited, explicit, and disabled cases under `state`."""
    logs_dir, elsewhere = state / _LOGS, state / "elsewhere"
    runtime_log = str(logs_dir / _LOG_FILE_NAME)
    explicit = {
        "EVENT_LOG_PATH": str(elsewhere / "events.jsonl"),
        "ANALYTICS_LOG_PATH": str(elsewhere / "analytics.jsonl"),
        "TRAJECTORY_LOG_PATH": str(elsewhere / "trajectories.jsonl"),
    }
    return (
        ({}, [runtime_log, None, str(logs_dir / "analytics.jsonl"), None]),
        (explicit, [runtime_log, *explicit.values()]),
        ({"ANALYTICS_LOG_PATH": "off"}, [runtime_log, None, None, None]),
    )


class RotatingFileHandlerTest(unittest.TestCase):
    """The log directory is created on the way to the handler, so a fresh
    deployment logs to a file without an operator making one first.
    """

    def test_handler_writes_under_the_log_directory(self) -> None:
        with tempfile.TemporaryDirectory() as log_root:
            log_dir = Path(log_root) / "logs"
            with patch.object(config, _LOG_DIR_ATTR, log_dir):
                file_handler = logs.rotating_file_handler()

            self.addCleanup(file_handler.close)
            self.assertEqual(
                Path(file_handler.baseFilename),
                log_dir / _LOG_FILE_NAME,
            )


class RelocatedLogDirectoryTest(unittest.TestCase):
    """Moving `LOG_DIR` out of the checkout moves `orchestrator.log` and the
    default analytics sink with it; an explicit sink path stays where it
    names, a disabled sink stays off, the opt-in trajectory and audit sinks
    stay unset, and neither retention window changes.
    """

    def test_sinks_follow_or_override_log_dir(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            state = Path(scratch)
            for settings, expected in _relocations(state):
                with self.subTest(settings=sorted(settings)):
                    self.assertEqual(
                        _resolved(state, **settings),
                        [*expected, _DEFAULT_RETENTION_DAYS, _DEFAULT_RETENTION_DAYS],
                    )
            self.assertTrue((state / _LOGS / _LOG_FILE_NAME).is_file())


class LoggingFallbackTest(unittest.TestCase):
    """An unwritable log directory costs the file half and nothing else: the
    process still polls, and the warning says which directory failed.
    """

    def test_unwritable_directory_keeps_stderr(self) -> None:
        with (
            patch.object(
                logs,
                _HANDLER_ATTR,
                side_effect=OSError(_UNWRITABLE),
            ),
            patch.object(logging, "basicConfig") as configured,
            self.assertLogs(_LOG_CHANNEL, level=logging.WARNING) as captured,
        ):
            logs.configure_logging(_LEVEL)
            installed = configured.call_args.kwargs["handlers"]
            warned = captured.output

        self.assertEqual(
            [type(destination) for destination in installed],
            [logging.StreamHandler],
        )
        self.assertIn(_UNWRITABLE, warned[0])


if __name__ == "__main__":
    unittest.main()
