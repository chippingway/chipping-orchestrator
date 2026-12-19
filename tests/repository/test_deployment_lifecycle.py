# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The agent service polling as a deployment: started, recreated, and rolled back with docker/deployment.sh.

A deployment polling repositories of two owners starts through
`deployment.sh up` on an image whose poller is a stand-in: it runs the start
checks as the real one does, then records what the start found, holds the
worktree root's artifact presence, runs one agent through the orchestrator's
process registry, and stops through the orchestrator's own signal handling
and drain. In token-file mode each repository resolves its own token from a
read-only file; with GITHUB_TOKEN exported to `up` instead, both resolve that
one; either way the agents' environment carries none, and no database
credential reaches the container. A start without a repository's token is
refused, naming the repository, before anything polls, and so is one whose
worktree root lies in a directory the container's account cannot search,
naming the setting and both repositories on the image's interpreter.

Stopping the service with `docker compose stop`, which deployment.sh has no
mode for, ends the agent and the process it started, by SIGTERM, within the
grace period, and the service exits with the signal's status. In a one-off
container of the service, a worktree of a clone is created under the
worktree root, committed in, and verified with the deployment's commands,
and the host then finds the same worktree, at the same path, with the
container's commit. With the clone's refs in a reftable, whose HEAD file holds
only a placeholder, an issue's worktree made by the image's git passes the
start checks, and so does a rebase of its branch stopped in it. Recreating
the service on another image, then on the previous one again, stops each
container the same way and keeps the logs, the token files, the CLI sessions
in the home volume, and the host records, among them a quota retirement the
other image left owed, which the previous one reads back.

Building the images downloads what the agent image does, so these checks run
only with `IMAGE_BUILD_TESTS=1`, as the image checks do.
"""
from __future__ import annotations

import json
import operator
import os
import subprocess
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType

from tests.repository import (
    agent_bootstrap_test_support as fakes,
    deployment_test_support as support,
    image_test_support as images,
)

_PYTHON = "/opt/chipping-orchestrator/bin/python"
_SECOND = "other/app"
_SECOND_CLONE = "app"
_SECOND_TOKEN = ".config/other/app/token"
_SECOND_FAKE_TOKEN = "synthetic-token-other"
_LAUNCH_TOKEN = "synthetic-launch-token"
_RECORDS = "lifecycle.jsonl"
_AGENT_LOG = "agent.log"
_CLAIM = "repo-101-issue-1.lock"
_CLAIM_TEXT = "synthetic claim\n"
# The quota retirement record beside the claim, settled before the newer
# image's stand-in resolves it to the retirement of this conversation.
_RETIREMENT = "repo-101-issue-1.quota-retirement"
_SETTLED = "{}"
_OWED_SESSION = "lifecycle-session"
_OWED = json.dumps({"session_id": _OWED_SESSION})
_PRIVATE = 0o700
_UNSEARCHABLE = 0o600
_STARTED = "started"
_FIRST_MARK = "A"
_SECOND_MARK = "B"
_MARKS = (_FIRST_MARK, _SECOND_MARK)
_FILE_TOKENS = MappingProxyType({support.REPOSITORY: support.FAKE_TOKEN, _SECOND: _SECOND_FAKE_TOKEN})
# What a start record says of its credentials, the tokens each repository
# resolves, the token files it can write, and whether the agents' environment
# or the container's holds a token or a database credential; what a later
# start finds kept; and how a container stopped.
_START = operator.itemgetter("tokens", "writable", "agent_token", "database")
_FOUND = operator.itemgetter("event", "mark", "history", "claims", "owed", "tokens")
_DRAINED = operator.itemgetter("event", "mark", "interrupted", "descendant_gone")
_WAIT_SECONDS = 180
_POLL_SECONDS = 0.5
# The status a poller stopped by SIGTERM exits with, and the ones its agent
# reports: killed by the signal, or exiting on it as a shell does.
_STOPPED = 143
_AGENT_STOPPED = (-15, _STOPPED)
_BRANCH = "orchestrator/acme__api/issue-1"
# The container's /tmp, its own tmpfs: a link there that resolves on the host resolves to nothing in it.
_PRIVATE_TMP = Path("/tmp")
# What a start without the script's token binds says, for each repository.
_NOT_POLLING = "not starting: the orchestrator could not poll its repositories as configured."
_NO_TOKEN = "{repository}: no GitHub token: /home/agent/.config/{repository}/token does not exist"
_REFUSAL = (
    _NOT_POLLING,
    _NO_TOKEN.format(repository=support.REPOSITORY),
    _NO_TOKEN.format(repository=_SECOND),
)
_COMMITTED = "container commit"
_VERIFY = "test -f made-in-container.txt;git log -1 --format=%s | grep -qx 'container commit'"
_VERIFY_TIMEOUT = "120"
_VERIFIED = MappingProxyType({
    "status": "ok",
    "commands": _VERIFY.split(";"),
    "timeout": int(_VERIFY_TIMEOUT),
})
# The stand-in poller, installed where the image keeps the orchestrator's
# command. Every piece of shutdown it takes part in is the orchestrator's own.
_DRIVER = r'''#!/opt/chipping-orchestrator/bin/python -I
"""Stands in for the poller: records what the start found, runs one agent, and stops as the poller does."""
import fcntl
import json
import os
import sys
import threading
import time
from pathlib import Path

from orchestrator import config
from orchestrator.agents import processes
from orchestrator.agents.environment import agent_env
from orchestrator.config import credentials
from orchestrator.runtime import loop, shutdown
from orchestrator.runtime.state import RuntimeState
from orchestrator.workflow.stages.implementing import quota_record

MARK = Path("/opt/lifecycle-mark").read_text().strip()
LOGS = Path(config.LOG_DIR)
HISTORY = Path.home() / ".claude" / "projects" / "lifecycle" / "history.jsonl"
CLAIMS = config.WORKTREES_DIR / ".issue-writer-claims"
RETIREMENT = CLAIMS / "repo-101-issue-1.quota-retirement"
AGENT = """
sleep 600 &
echo "$!" > "$LOG_DIR/descendant.pid"
trap 'echo terminated >> "$LOG_DIR/agent.log"; exit 143' TERM
echo started >> "$LOG_DIR/agent.log"
wait
"""


def record(event, **details):
    with (LOGS / "lifecycle.jsonl").open("a") as records:
        records.write(json.dumps({"event": event, "mark": MARK, **details}) + "\n")


class Workers:
    """The one worker, as the scheduler's shutdown waits for it."""

    def __init__(self, worker):
        self.worker = worker

    def shutdown(self, wait=True):
        if wait:
            self.worker.join()


def held():
    """Each host record beside the claims by name, and the conversation the orchestrator reads a retirement owed for."""
    records = {path.name: path.read_text() for path in CLAIMS.iterdir()} if CLAIMS.is_dir() else {}
    owed = quota_record._OwedRetirement._read(RETIREMENT, RETIREMENT.read_bytes()) if RETIREMENT.exists() else None
    return records, owed and owed.session_id


def gone(pid):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.1)
    return False


def main():
    state = RuntimeState()
    shutdown.install_signal_handlers(state)
    presence = (config.WORKTREES_DIR / ".artifact-maintenance.lock").open("a")
    fcntl.flock(presence, fcntl.LOCK_SH)
    slugs = [spec.slug for spec in config.default_repo_specs()]
    history = HISTORY.read_text() if HISTORY.exists() else ""
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    with HISTORY.open("a") as kept:
        kept.write(MARK + "\n")
    environment = agent_env(None)
    claims, owed = held()
    if MARK == "B":
        # The newer image owes the issue a retirement, which a rollback has to keep for the older one.
        quota_record._OwedRetirement(RETIREMENT, "lifecycle-session")._kept()
    record(
        "started",
        argv=sys.argv[1:],
        tokens={slug: credentials.resolve_github_token(slug) for slug in slugs},
        writable=[slug for slug in slugs if os.access(credentials.token_file(slug), os.W_OK)],
        agent_token="GITHUB_TOKEN" in environment,
        database="ANALYTICS_DB_URL" in os.environ,
        history=history,
        claims=claims,
        owed=owed,
    )
    outcome = {}

    def run():
        outcome["result"] = processes.run_subprocess(["sh", "-c", AGENT], Path.cwd(), environment, 3600)

    worker = threading.Thread(target=run)
    worker.start()
    state.active_scheduler = Workers(worker)
    while state.running:
        time.sleep(0.1)
    loop.drain_scheduler(state, Workers(worker))
    result = outcome["result"]
    pid = int((LOGS / "descendant.pid").read_text())
    record("drained", returncode=result.exit_code, interrupted=result.interrupted, descendant_gone=gone(pid))
    sys.exit(state.signal_exit_code())


main()
'''
_LIFECYCLE_DOCKERFILE = """ARG AGENT_IMAGE
FROM ${AGENT_IMAGE}
USER root
COPY --chmod=0755 claude /opt/claude-code/bin/claude
COPY --chmod=0755 chipping-orchestrator /opt/chipping-orchestrator/bin/chipping-orchestrator
ARG MARK
RUN echo "$MARK" > /opt/lifecycle-mark
USER agent
"""
# Run in a one-off container of the service with the clone and the worktree
# as arguments: make the worktree unless it is there, commit in it once, and
# verify it with the deployment's commands, printing the result.
_WORKTREE_PROBE = r"""
import json, subprocess, sys
from pathlib import Path
from orchestrator import config
from orchestrator.git.verification import runner

clone, worktree = map(Path, sys.argv[1:3])
def git(*arguments, cwd):
    subprocess.run(("git", *arguments), cwd=cwd, check=True, capture_output=True)
if not worktree.exists():
    git("worktree", "add", "-q", "-b", sys.argv[3], str(worktree), "main", cwd=clone)
    (worktree / "made-in-container.txt").write_text("made\n")
    git("add", "made-in-container.txt", cwd=worktree)
    identity = ("-c", "user.name=Agent", "-c", "user.email=agent@example.invalid")
    git(*identity, "commit", "-q", "-m", sys.argv[4], cwd=worktree)
result = runner._run_verify_commands(worktree, config.VERIFY_COMMANDS, config.VERIFY_TIMEOUT)
print(json.dumps({"status": result.status, "commands": list(result.configured_commands), "timeout": result.timeout}))
"""
_PROBE = ("--entrypoint", _PYTHON, support.SERVICE, "-I", "-c", _WORKTREE_PROBE)
# Run with the image's git in a one-off container of the service, with the
# clone, the issue's worktree, and its branch as arguments: drop the clone's
# reflogs, which that git cannot migrate, move its refs to a reftable, whose
# HEAD file holds only a placeholder, make the worktree as the poller does, and
# run the polling start checks on it, then again with a rebase of the issue's
# branch stopped in it.
_REFTABLE_CHECKS = """
checks() { /opt/chipping-orchestrator/bin/python -I /usr/local/lib/chipping-orchestrator/start_checks.py ''; }
rm -r "$(git -C "$1" rev-parse --absolute-git-dir)/logs"
git -C "$1" refs migrate --ref-format=reftable
git -C "$1" worktree add -q -b "$3" "$2" main
git -C "$2" rev-parse --show-ref-format
checks
git -C "$2" -c user.name=Agent -c user.email=agent@example.invalid -c 'sequence.editor=sed -i 1ibreak' \
    rebase --interactive HEAD
checks
echo checked
"""
_REFTABLE_PROBE = (
    "-e", f"GITHUB_TOKEN={_LAUNCH_TOKEN}", "--entrypoint", "sh", support.SERVICE, "-euc", _REFTABLE_CHECKS, "sh",
)


def _lifecycle_images(enter: Callable, cleanup: Callable) -> tuple[str, str]:
    """Two images of the stand-in poller over the agent image, marked A and B, removed by `cleanup`."""
    if os.environ.get(images.OPT_IN) != "1" or not images.docker_builds():
        raise unittest.SkipTest(images.BUILD_SKIP)
    agent = images.build_image(images.planted_checkout(enter, cleanup), cleanup)
    context = Path(enter(TemporaryDirectory()))
    fakes.write_fakes(context, services=False)
    (context / "chipping-orchestrator").write_text(_DRIVER, encoding=support.ENCODING)
    (context / "Dockerfile").write_text(_LIFECYCLE_DOCKERFILE, encoding=support.ENCODING)
    marked = [("--build-arg", f"AGENT_IMAGE={agent}", "--build-arg", f"MARK={mark}") for mark in _MARKS]
    first, second = (images.build_image(context, cleanup, *arguments) for arguments in marked)
    return first, second


def _git(*arguments: str, cwd: Path) -> str:
    """Run git on the host in `cwd`, with an identity of its own; returns what it printed."""
    identity = ("-c", "user.name=Operator", "-c", "user.email=operator@example.invalid")
    ran = subprocess.run(
        ("git", *identity, *arguments), cwd=cwd, capture_output=True, text=True, check=False,
        timeout=support.TIMEOUT,
    )
    if ran.returncode:
        raise AssertionError(ran.stderr)
    return ran.stdout


def _lines(path: Path) -> list[str]:
    """The lines of `path`, or none while it does not exist."""
    return path.read_text(encoding=support.ENCODING).splitlines() if path.exists() else []


def _settings(deployment: support.Deployment, clone: Path, token: Path) -> dict[str, str]:
    """Settings polling the deployment's repository and `other/app`, from `clone` and `token`, with one login."""
    first = deployment.defaults["REPOS"]
    files = deployment.defaults["GITHUB_TOKEN_FILES"]
    return {
        "REPOS": f"{first};{_SECOND}|{clone}|main",
        "GITHUB_TOKEN_FILES": f"{files} {_SECOND}={token}",
        "AGENT_LOGINS": "claude",
        "AGENT_CPUS": "1",
        "AGENT_MEMORY": "1g",
        "VERIFY_COMMANDS": _VERIFY,
        "VERIFY_TIMEOUT": _VERIFY_TIMEOUT,
    }


class _LifecycleCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        built = _lifecycle_images(cls.enterClassContext, cls.addClassCleanup)
        cls.first = built[0]
        cls.second = built[1]

    def setUp(self) -> None:
        self.deployment = support.Deployment.create(self, started=True)
        project = self.deployment.project
        for clone in (project / support.CLONE, project / _SECOND_CLONE):
            _git("init", "-q", "-b", "main", str(clone), cwd=project)
            _git("commit", "-q", "--allow-empty", "-m", "base", cwd=clone)
        token = self.deployment.home / _SECOND_TOKEN
        token.parent.mkdir(parents=True)
        token.write_text(f"{_SECOND_FAKE_TOKEN}\n", encoding=support.ENCODING)
        settings = _settings(self.deployment, project / _SECOND_CLONE, token)
        self.deployment.provision(self.first, **settings)
        signed = self.deployment.one_off(support.SERVICE, "setup", "claude", "auth", "login")
        self.assertEqual(signed.returncode, 0, signed.stderr)

    def up(self, **environment: str) -> None:
        """Start the service, or recreate it, through the script, with `environment` exported to it."""
        environment["PATH"] = os.environ["PATH"]
        environment["HOME"] = str(self.deployment.home)
        started = self.deployment.script("up", **environment)
        self.assertEqual(started.returncode, 0, (started.stdout, started.stderr))

    def read_records(self) -> list[dict]:
        """What the stand-in has recorded so far."""
        return [json.loads(line) for line in _lines(self.deployment.logs / _RECORDS)]

    def records(self, wanted: int) -> list[dict]:
        """The stand-in's records once there are `wanted`, and its agent has started once for each start."""
        deadline = time.monotonic() + _WAIT_SECONDS
        while time.monotonic() < deadline:
            records = self.read_records()
            starts = [entry["event"] for entry in records].count(_STARTED)
            agents = _lines(self.deployment.logs / _AGENT_LOG).count(_STARTED)
            if len(records) >= wanted and agents >= starts:
                return records
            time.sleep(_POLL_SECONDS)
        logs = self.deployment.compose("logs", "--no-color").stdout
        raise AssertionError(wanted, self.read_records(), logs)

    def stop(self) -> int:
        """Stop the service as Compose does, and return the status it exited with."""
        stopped = self.deployment.compose("stop")
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        listed = self.deployment.compose("ps", "--all", "--format", "json").stdout.splitlines()
        return json.loads(listed[0])["ExitCode"]

    def assert_drained(self, entry: dict, mark: str) -> None:
        """`entry` says the container `mark` names ended its agent and the agent's own process by SIGTERM."""
        self.assertEqual(_DRAINED(entry), ("drained", mark, True, True))
        self.assertIn(entry["returncode"], _AGENT_STOPPED)


class PollingTest(_LifecycleCase):
    def test_missing_token_refuses_before_polling(self) -> None:
        refused = self.deployment.one_off(support.SERVICE)
        self.assertEqual(refused.returncode, fakes.REFUSED, refused.stdout)
        unsaid = [phrase for phrase in _REFUSAL if phrase not in refused.stderr]
        self.assertEqual(unsaid, [], refused.stderr)
        self.assertEqual(self.read_records(), [])

    def test_token_files_resolve_and_agents_stop(self) -> None:
        self.up()
        started = self.records(1)[0]
        self.assertEqual(_START(started), (_FILE_TOKENS, [], False, False))
        self.assertEqual(self.stop(), _STOPPED)
        self.assert_drained(self.read_records()[1], _FIRST_MARK)
        self.assertEqual(_lines(self.deployment.logs / _AGENT_LOG), [_STARTED, "terminated"])

    def test_launch_token_answers_every_repository(self) -> None:
        self.deployment.write(GITHUB_TOKEN_FILES=None)
        self.up(GITHUB_TOKEN=_LAUNCH_TOKEN)
        tokens, _, agent_token, _ = _START(self.records(1)[0])
        self.assertEqual(tokens, dict.fromkeys(_FILE_TOKENS, _LAUNCH_TOKEN))
        self.assertFalse(agent_token)
        self.assertNotIn(_LAUNCH_TOKEN, self.deployment.settings_file.read_text(encoding=support.ENCODING))

    def test_sink_resolving_outside_logs_is_refused(self) -> None:
        logs = self.deployment.logs
        alias = _PRIVATE_TMP / self.deployment.root.with_suffix(".audit").name
        alias.symlink_to(logs / "saved.jsonl")
        self.addCleanup(alias.unlink)
        sink = logs / "events.jsonl"
        sink.symlink_to(alias)
        self.deployment.write(EVENT_LOG_PATH=str(sink))
        refused = self.deployment.one_off(support.SERVICE)
        self.assertEqual(refused.returncode, fakes.REFUSED, refused.stdout)
        self.assertIn(f"EVENT_LOG_PATH {sink} resolves to {alias} in the container, outside LOG_DIR", refused.stderr)
        self.assertEqual(self.read_records(), [])

    def test_unreachable_root_is_named(self) -> None:
        parent = self.deployment.project / "restricted"
        parent.mkdir(mode=_UNSEARCHABLE)
        self.addCleanup(parent.chmod, _PRIVATE)
        missing = parent / "missing"
        self.deployment.write(WORKTREES_DIR=str(missing))
        refused = self.deployment.one_off(support.SERVICE)
        self.assertEqual(refused.returncode, fakes.REFUSED, refused.stdout)
        said = refused.stderr
        self.assertIn(f"WORKTREES_DIR {missing} is not an existing directory in the container, or this account", said)
        self.assertIn(f"every repository polled here needs it: {support.REPOSITORY}, {_SECOND}", said)
        self.assertEqual(self.read_records(), [])

    def test_container_worktree_is_the_hosts(self) -> None:
        clone = self.deployment.project / support.CLONE
        worktree = self.deployment.project / support.WORKTREES / "acme__api" / "issue-1"
        probe = (*_PROBE, str(clone), str(worktree))
        verified = self.deployment.one_off(*probe, _BRANCH, _COMMITTED)
        self.assertEqual(verified.returncode, 0, verified.stderr)
        self.assertEqual(json.loads(verified.stdout), _VERIFIED)
        failed = self.deployment.one_off("-e", "VERIFY_COMMANDS=test -f absent.txt", *probe, _BRANCH, _COMMITTED)
        self.assertEqual(json.loads(failed.stdout)["status"], "failed", failed.stderr)
        self.assertIn(f"worktree {worktree}\n", _git("worktree", "list", "--porcelain", cwd=clone))
        self.assertEqual(_git("log", "-1", "--format=%s", cwd=worktree), f"{_COMMITTED}\n")
        self.assertEqual(_git("status", "--porcelain", cwd=worktree), "")


    def test_reftable_worktree_starts(self) -> None:
        clone = self.deployment.project / support.CLONE
        worktree = self.deployment.project / support.WORKTREES / "acme__api" / "issue-1"
        arguments = (str(clone), str(worktree), _BRANCH)
        checked = self.deployment.one_off(*_REFTABLE_PROBE, *arguments)
        self.assertEqual(checked.returncode, 0, (checked.stdout, checked.stderr))
        self.assertEqual(checked.stdout.split(), ["reftable", "checked"], checked.stderr)


class RecreationTest(_LifecycleCase):
    def test_recreation_and_rollback_keep_state(self) -> None:
        claims = self.deployment.project / support.WORKTREES / ".issue-writer-claims"
        claims.mkdir(mode=_PRIVATE)
        (claims / _CLAIM).write_text(_CLAIM_TEXT, encoding=support.ENCODING)
        retirement = claims / _RETIREMENT
        retirement.write_text(_SETTLED, encoding=support.ENCODING)
        self.up()
        self.records(1)
        # B finds the record settled and leaves it owed; A, rolled back to, reads what B left.
        rollouts = (
            (self.second, _SECOND_MARK, "A\n", None),
            (self.first, _FIRST_MARK, "A\nB\n", _OWED_SESSION),
        )
        for image, *found in rollouts:
            with self.subTest(mark=found[0]):
                self.recreate(image, *found)
        self.assertEqual((claims / _CLAIM).read_text(encoding=support.ENCODING), _CLAIM_TEXT)
        self.assertEqual(retirement.read_text(encoding=support.ENCODING), _OWED)
        self.assertEqual(self.stop(), _STOPPED)

    def recreate(self, image: str, mark: str, history: str, owed: str | None) -> None:
        """Recreate the service on `image`, whose start, `mark`, finds `history`, a retirement `owed`, the rest kept."""
        before = len(self.read_records())
        self.deployment.defaults["AGENT_IMAGE"] = image
        self.deployment.write()
        self.up()
        records = self.records(before + 2)
        self.assert_drained(records[-2], records[-3]["mark"])
        kept = {_CLAIM: _CLAIM_TEXT, _RETIREMENT: _OWED if owed else _SETTLED}
        expected = (_STARTED, mark, history, kept, owed, _FILE_TOKENS)
        self.assertEqual(_FOUND(records[-1]), expected)


if __name__ == "__main__":
    unittest.main()
