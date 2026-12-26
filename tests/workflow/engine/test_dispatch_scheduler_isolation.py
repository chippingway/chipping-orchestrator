# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import contextlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from orchestrator.workflow.engine import tick as _tick
from tests.git.base_sync.sync_test_support import _patch_base_sync
from tests.support.fakes import FakeGitHubClient, make_issue
from tests.workflow.engine.dispatch_scheduler_fakes import (
    _FakeWorktreeRoot,
    _WorkerClientFactory,
)
from tests.workflow.engine.dispatch_scheduler_test_support import (
    LABEL_IMPLEMENTING,
    _patch_process_issue,
    _SchedulerWorkflowTest,
)
from tests.workflow.engine.dispatch_scheduler_workers import patch_base_refresh

REPO_SLUG = "acme/widget"
TARGET_ROOT = Path("/tmp/orchestrator-test-target-root")
FANOUT_START_TIMEOUT_MESSAGE = "implementing fanout #1 did not start"
POLL_INTERVAL_SECONDS = 0.01
EVENT_TIMEOUT_SECONDS = 2.0
WORKER_TIMEOUT_SECONDS = 5.0
DEFERRED_ISSUE_NUMBERS = (10, 11, 12)
FAMILY_ISSUE_NUMBER = 42
RELABELLED_FANOUT_ISSUE_NUMBER = 50
# Three issues the partition reads labels for, and the one whose read fails.
LABEL_READ_ISSUE_NUMBERS = (1, 2, 3)
LABEL_READ_FAILING_ISSUE = 2
_READ_LABEL = FakeGitHubClient.workflow_label


def _flaky_workflow_label(client, issue):
    """The fake's own label read, refused for one issue the way an outage would."""
    if issue.number == LABEL_READ_FAILING_ISSUE:
        raise ConnectionError("github unreachable")
    return _READ_LABEL(client, issue)


class TickExecutionIsolationTest(_SchedulerWorkflowTest):
    def test_refresh_skips_active_issue_on_next_tick(self) -> None:
        # The "active issues are skipped until completion" requirement
        # has to hold for the pre-tick base refresh too, not just the
        # scheduler.submit gate. The refresh iterates per-issue
        # worktrees and either rebases (pre-PR) or relabels /
        # state-mutates (PR-having); racing that against a still-
        # running handler corrupts the worktree under the agent or
        # clobbers pinned state mid-write.
        #
        # Drive two ticks: tick 1 dispatches the issue and the worker
        # holds inside `_process_issue`. Tick 2 calls the refresh
        # helper -- but because the scheduler reports the issue as
        # active, the refresh must skip its per-worktree sync. This
        # test inspects how `_refresh_base_and_worktrees` (the real
        # one, not a mock) treats the active-issue case by patching
        # only the inner `_sync_worktree_with_base` step, which is
        # what would actually mutate the worktree / pinned state.
        sched = self._scheduler(global_cap=4, per_repo_cap=4)
        gh = FakeGitHubClient()
        gh.add_issue(make_issue(7, label=LABEL_IMPLEMENTING))

        process = self._processor(7)

        # Stub fetch + iterdir so the real `_refresh_base_and_worktrees`
        # runs but never touches the filesystem or the network. The
        # scheduler-aware skip lives in the per-worktree loop; if it
        # regressed, `sync` would be called for the still-active
        # issue.
        refresh = SimpleNamespace(
            sync=MagicMock(),
            fetch_result=MagicMock(returncode=0, stderr=""),
            root=_FakeWorktreeRoot(),
        )

        self._assert_active_refresh_skipped(gh, sched, process, refresh)

        with self._patched_refresh(refresh, None):
            _tick.tick(gh, self._spec(), scheduler=sched)
            self.assertEqual(refresh.sync.call_args.args[3], 7)

    def test_a_failing_label_read_stops_no_others(self) -> None:
        # The partition reads every issue's label before anything is
        # submitted. A read that fails is isolated to its own issue, which
        # is routed into the family bucket, where the drain's per-issue
        # isolation answers for any failure that persists -- so the issues
        # read on either side of it are still submitted, and it still runs.
        sched = self._scheduler()
        gh = FakeGitHubClient([make_issue(number, label=LABEL_IMPLEMENTING) for number in LABEL_READ_ISSUE_NUMBERS])
        process = self._processor(*LABEL_READ_ISSUE_NUMBERS, blocking=False)

        with (
            patch.object(FakeGitHubClient, "workflow_label", _flaky_workflow_label),
            self._route_through(process),
        ):
            _tick.tick(gh, self._spec(), scheduler=sched)
            self._wait_idle(sched)

        self.assertEqual(sorted(process.processed_snapshot()), list(LABEL_READ_ISSUE_NUMBERS))

    def test_workers_use_own_clients_and_refetch(
        self,
    ) -> None:
        # Each scheduler submit mints a worker-thread client via
        # `_for_worker_thread()` and refetches the Issue against that
        # client so PyGithub's Requester chain isn't shared across
        # threads.
        sched = self._scheduler(global_cap=4, per_repo_cap=4)
        gh = FakeGitHubClient()
        gh.add_issue(make_issue(1, label=LABEL_IMPLEMENTING))

        client_factory = _WorkerClientFactory()
        process = MagicMock()

        with (
            patch.object(gh, "_for_worker_thread", client_factory),
            patch_base_refresh(),
            _patch_process_issue(process),
        ):
            _tick.tick(gh, self._spec(), scheduler=sched)
            self._wait_idle(sched, REPO_SLUG)

        self.assertEqual(len(client_factory.clients), 1)
        # The parent client is NOT what the worker saw.
        worker_client = process.call_args.args[0]
        self.assertIsNot(worker_client, gh)
        self.assertIs(worker_client, client_factory.clients[0])

    def _assert_active_refresh_skipped(
        self,
        client,
        scheduler,
        process,
        refresh,
    ) -> None:
        with self._patched_refresh(refresh, process):
            _tick.tick(client, self._spec(), scheduler=scheduler)
            self.assertTrue(
                process.starts[7].wait(timeout=EVENT_TIMEOUT_SECONDS),
                "worker never entered _process_issue",
            )
            refresh.sync.reset_mock()
            _tick.tick(client, self._spec(), scheduler=scheduler)
            refresh.sync.assert_not_called()
            process.releases[7].set()
        self._wait_idle(scheduler)

    @contextlib.contextmanager
    def _patched_refresh(self, refresh, processor):
        with (
            _patch_base_sync(
                target_fetch=MagicMock(return_value=refresh.fetch_result),
                worktrees_root=MagicMock(return_value=refresh.root),
                sync=refresh.sync,
            ),
            _patch_process_issue(side_effect=processor),
        ):
            yield
