# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one polling run is built from before its first tick.

The author allowlist it may not start without, one authenticated client per
configured repository, and the single scheduler shared across ticks.
"""
from __future__ import annotations

import logging
import sys

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.scheduler.service import IssueScheduler

log = logging.getLogger("orchestrator")

RepoClients = list[tuple[_config_models.RepoSpec, GitHubClient]]

_ISSUE_THREAD_PREFIX = "orch-issue"

_MISSING_ISSUE_AUTHORS = (
    "ALLOWED_ISSUE_AUTHORS must contain at least one GitHub login. "
    "Configure it before starting the orchestrator, for example: "
    "ALLOWED_ISSUE_AUTHORS=alice,bob"
)


def require_issue_authors() -> None:
    """Stop the launch unless `ALLOWED_ISSUE_AUTHORS` names somebody.

    An allowlist that names nobody trusts every author. What this stop comes
    before is in `docs/architecture.md#process-model` ("Startup refusal").
    The stop is `SystemExit` with the message: uncaught, the text on stderr
    and exit status 1.
    """
    if not config.ALLOWED_ISSUE_AUTHORS:
        sys.exit(_MISSING_ISSUE_AUTHORS)


def connect_clients() -> RepoClients:
    """Connect once per configured repository and ensure its labels."""
    return _connected(ensure_labels=True)


def connect_read_only_clients() -> RepoClients:
    """Connect once per configured repository without writing to any of them.

    The label bootstrap is the one write a connect makes -- it creates the
    workflow labels the tick loop is about to use where they are missing --
    and a run that will not tick has no business making it.
    """
    return _connected(ensure_labels=False)


def _connected(*, ensure_labels: bool) -> RepoClients:
    """Build one client per configured repository, bootstrapped or not."""
    clients: RepoClients = []
    for repo_spec in config.default_repo_specs():
        github_client = GitHubClient(repo_spec=repo_spec)
        log.info("connected: repo=%s", repo_spec.slug)
        if ensure_labels:
            github_client.ensure_workflow_labels()
        clients.append((repo_spec, github_client))
    return clients


def create_scheduler() -> IssueScheduler:
    """Build the process-wide scheduler shared by every polling tick."""
    return IssueScheduler(
        global_cap=config.MAX_PARALLEL_ISSUES_GLOBAL,
        per_repo_cap=config.MAX_PARALLEL_ISSUES_PER_REPO,
        thread_name_prefix=_ISSUE_THREAD_PREFIX,
    )
