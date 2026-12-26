# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One storage migration, run step by step against disposable services.

`Migration.run` follows the documented database steps once: it initializes a
source from the copied Compose file in a temporary data directory, syncs an
analytics log into it and stores a large object, a table with a column named
`t`, and a revoked database grant beside the log's rows, takes the inventory
and the logical backup, restores into a separate container of the same image,
compares the two, replays the log into the copy and reads the dashboard
summary from both, then recreates the Compose service on the restored
directory and takes a fresh write there. The rollback after new writes
follows: the source service stops, `start-cluster` starts its directory again,
and a replay of the log reconciles it. Last, one field of that table changes
in the recreated service, which the compare has to find. What each step
answered is kept on a `Rehearsal` for the tests to read. Every container and
data directory it makes is handed to the cleanup it is given.
"""
from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from orchestrator.observability.analytics.query import requests as read_requests, rollup_reads
from orchestrator.observability.analytics.query.overview_models import Summary
from orchestrator.observability.analytics.sync import run
from orchestrator.observability.analytics.sync.models import SyncResult
from tests.repository import analytics_db_test_support as support

RECORDS = (
    MappingProxyType({
        "ts": "2026-12-01T10:00:00+00:00", "repo": "acme/api", "issue": 7, "event": "stage_enter",
        "stage": "implementing",
    }),
    MappingProxyType({
        "ts": "2026-12-01T10:05:00+00:00", "repo": "acme/api", "issue": 7, "event": "agent_exit",
        "stage": "implementing", "backend": "claude", "duration_s": 4.5, "input_tokens": 200,
        "output_tokens": 50, "cost_usd": 0.2, "exit_code": 0,
    }),
)
_FRESH_RECORD = MappingProxyType({
    "ts": "2026-12-02T09:00:00+00:00", "repo": "acme/api", "issue": 8, "event": "stage_enter",
})
# Kept beside the log's rows: a large object, a table whose column `t` shares
# the name the compare gives every table it reads, and a database grant the
# restore lists in another order than the source does.
_BESIDE_THE_LOG = (
    "SELECT lo_from_bytea(0, 'history'::bytea); "
    "CREATE TABLE metrics (t int, amount int); INSERT INTO metrics VALUES (1, 25); "
    "REVOKE CONNECT ON DATABASE orchestrator_analytics FROM PUBLIC;"
)
_SOURCE = "postgres-source"
_DESTINATION = "postgres"
_COMPARE = "compare"
_PORTS = 3


def _url(port: int) -> str:
    return f"postgresql://orchestrator:{support.PASSWORD}@127.0.0.1:{port}/orchestrator_analytics"


def _append(log: Path, *records: Mapping[str, object]) -> None:
    with log.open("a", encoding="utf-8") as sink:
        for record in records:
            sink.write(json.dumps(dict(record), sort_keys=True))
            sink.write("\n")


def _psql(container: str, statements: str) -> None:
    """Run `statements` in the analytics database of `container`."""
    _succeeded(subprocess.run(
        (support.DOCKER, "exec", container, "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "orchestrator",
         "-d", "orchestrator_analytics", "-c", statements),
        capture_output=True, text=True, check=False,
    ))


def _succeeded(step: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    """`step`, or the failure that stops the rehearsal, with everything it printed."""
    if step.returncode:
        printed = f"{step.stdout}\n{step.stderr}"
        raise AssertionError(f"{step.args} exited {step.returncode}:\n{printed}")
    return step


@dataclass(frozen=True)
class _Ports:
    """The loopback ports of the source, the restored copy, and the recreated service."""

    source: int
    restored: int
    destination: int


@dataclass
class Rehearsal:
    """What each step of one migration rehearsal answered."""

    inventory: subprocess.CompletedProcess[str] | None = None
    backup: Path | None = None
    compared: subprocess.CompletedProcess[str] | None = None
    replayed: SyncResult | None = None
    summaries: tuple[Summary, Summary] | None = None
    checked: subprocess.CompletedProcess[str] | None = None
    fresh: SyncResult | None = None
    stale: subprocess.CompletedProcess[str] | None = None
    reconciled: subprocess.CompletedProcess[str] | None = None
    altered: subprocess.CompletedProcess[str] | None = None


class Migration:
    """The documented database steps, against disposable services."""

    def __init__(self, root: Path, rehearsal: Rehearsal, cleanup: Callable[..., None]) -> None:
        self.state = root / "state"
        self.analytics_db = support.copy_analytics_db(root / "checkout")
        self.rehearsal = rehearsal
        self.cleanup = cleanup
        self.log = root / "logs" / "analytics.jsonl"
        self.ports = _Ports(*support.free_ports(_PORTS))

    def run(self) -> None:
        source = self._service(
            self.state / _SOURCE, self.ports.source, POSTGRES_INITIALIZE_NEW_DATABASE="yes",
        )
        self.log.parent.mkdir()
        _append(self.log, *RECORDS)
        self._sync(self.ports.source)
        _psql(source.name, _BESIDE_THE_LOG)
        self.rehearsal.inventory = support.run_script(self.analytics_db, "inventory", source.name)
        restored = self._restore(source.name)
        self.rehearsal.compared = support.run_script(
            self.analytics_db, _COMPARE, source.name, restored, str(self.state / "evidence"),
        )
        self.rehearsal.replayed = self._sync(self.ports.restored)
        self.rehearsal.summaries = (
            rollup_reads.get_summary(connection=read_requests.ReadConnection(db_url=_url(self.ports.source))),
            rollup_reads.get_summary(connection=read_requests.ReadConnection(db_url=_url(self.ports.restored))),
        )
        _succeeded(subprocess.run(
            (support.DOCKER, "stop", restored), capture_output=True, text=True, check=False,
        ))
        self._take_over(source)

    def _service(self, data_dir: Path, port: int, **settings: str) -> support.ComposeProject:
        """Start the copied Compose service on `data_dir`, published on `port`."""
        data_dir.mkdir(parents=True, exist_ok=True)
        project = support.ComposeProject.create(self.analytics_db, port)
        self.cleanup(support.empty_through_container, data_dir)
        self.cleanup(project.down)
        _succeeded(project.compose(
            str(data_dir), "up", "--detach", "--wait", "--pull", "never", **settings,
        ))
        return project

    def _restore(self, source: str) -> str:
        """Back the source up, and restore it into a separate container of the same image."""
        destination = self.state / _DESTINATION
        destination.mkdir()
        self.cleanup(support.empty_through_container, destination)
        self.rehearsal.backup = self.state / "backups"
        _succeeded(support.run_script(
            self.analytics_db, "backup", source, str(self.rehearsal.backup),
        ))
        inspected = _succeeded(subprocess.run(
            (support.DOCKER, "inspect", "--format", "{{.Image}}", source), capture_output=True, text=True, check=False,
        ))
        restored = f"{source}-restore"
        self.cleanup(
            subprocess.run, (support.DOCKER, "rm", "--force", restored), capture_output=True, check=False,
        )
        _succeeded(support.run_script(
            self.analytics_db, "restore", inspected.stdout.strip(),
            str(destination), str(self.rehearsal.backup), restored, str(self.ports.restored),
        ))
        return restored

    def _take_over(self, source: support.ComposeProject) -> None:
        """Recreate the Compose service on the restored directory, write to it, and reconcile the source."""
        destination = self._service(self.state / _DESTINATION, self.ports.destination)
        self.rehearsal.checked = support.run_script(
            self.analytics_db, "check-service", destination.name, str(self.state / _DESTINATION),
        )
        _append(self.log, _FRESH_RECORD)
        self.rehearsal.fresh = self._sync(self.ports.destination)
        self.rehearsal.stale = support.run_script(
            self.analytics_db, _COMPARE, source.name, destination.name, str(self.state / "evidence-after-writes"),
        )
        old = self._start_old(source)
        self._sync(self.ports.source)
        self.rehearsal.reconciled = support.run_script(
            self.analytics_db, _COMPARE, old, destination.name, str(self.state / "evidence-reconciled"),
        )
        _psql(destination.name, "UPDATE metrics SET amount = 99;")
        self.rehearsal.altered = support.run_script(
            self.analytics_db, _COMPARE, old, destination.name, str(self.state / "evidence-altered"),
        )

    def _start_old(self, source: support.ComposeProject) -> str:
        """Stop the source service, and start its directory as a rollback does, on the source's port."""
        source.down()
        old = f"{source.name}-rollback"
        self.cleanup(
            subprocess.run, (support.DOCKER, "rm", "--force", old), capture_output=True, check=False,
        )
        _succeeded(support.run_script(
            self.analytics_db, "start-cluster", support.IMAGE, str(self.state / _SOURCE),
            str(self.rehearsal.backup), old, str(self.ports.source),
        ))
        return old

    def _sync(self, port: int) -> SyncResult:
        """Replay the analytics log into the service on `port`."""
        return run.sync_jsonl_to_postgres(log_path=self.log, db_url=_url(port))
