# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Activity, writer-claim, and continuation gates around artifact maintenance.

Every unreadable guard refuses action. What each gate on a candidate protects
against is in `docs/configuration.md#cadence-and-budgets` ("What clears a
candidate, and what keeps it")."""
from __future__ import annotations

import contextlib
import logging
import time
from collections.abc import Callable, Iterator

from orchestrator.git.worktrees import (
    activity_evidence as _activity_evidence,
    candidates as _candidates,
    maintenance_results as _maintenance_results,
    models as _models,
)
from orchestrator.github.client import GitHubClient
from orchestrator.scheduler import writer_claims as _writer_claims

log = logging.getLogger("orchestrator.worktree_lifecycle")


# Whether anything is currently running for one repository's issue, asked as
# the scheduler's own question is spelled: the repository slug and the issue
# number. Injected rather than imported because the answer belongs to the
# process this pass runs beside.
ActivityGuard = Callable[[str, int], bool]

# Whether this pass may still act at all, asked with nothing in hand: it is
# about the process rather than about a candidate. Injected because what ends a
# pass early is a signal this layer never sees and a hold it did not take. Why
# it is asked again before a teardown is in `docs/architecture.md#process-model`
# ("Artifact maintenance cadence").
ContinuationGuard = Callable[[], bool]

# How old the newest timestamp `activity_evidence._quiet_checkout` reads of a
# checkout has to be before the checkout counts as quiet. An
# hour outlasts a whole agent run at the default `AGENT_TIMEOUT`. It is a
# constant rather than a setting because it is a safety margin around a
# deletion, not a knob an operator tunes.
_QUIET_PERIOD_SECONDS = 3600


def _claim_reason(
    artifacts: _candidates.IssueArtifacts, claimed: ActivityGuard,
) -> _maintenance_results.MaintenanceReason | None:
    """Whether something is running for this issue, or could not be asked.

    The boundary is total (`maintenance._maintained_candidates`). The guard
    belongs to the caller, so what it does
    when it fails is not something this module can know.
    """
    try:
        active = claimed(artifacts.spec.slug, artifacts.issue_number)
    except Exception:
        log.warning(
            "issue=#%d could not be asked whether anything is running for it; "
            "leaving its artifacts alone",
            artifacts.issue_number, exc_info=True,
        )
        return _maintenance_results.MaintenanceReason.CLAIM_UNREADABLE
    return _maintenance_results.MaintenanceReason.ACTIVE_CLAIM if active else None


@contextlib.contextmanager
def _issue_claim(
    gh: GitHubClient, artifacts: _candidates.IssueArtifacts,
) -> Iterator[bool]:
    """Hold this candidate's issue writer claim for the body, or say it was not held.

    Imported rather than injected, unlike the guards above: the claim is a host
    record under `WORKTREES_DIR` rather than a reading of the process this pass
    runs beside.

    Taken without waiting, and `False` is answered the same way whatever
    refused it -- a holder elsewhere, a writer of this process's own, a
    namespace nothing can be locked in, or a repository whose id would not
    read to key the claim on: the candidate is left exactly as it stands,
    with nothing about the issue read. The refusal is said on the claim
    owner's own line, and a key that could not be read is said here.
    """
    try:
        repo_id = gh.repo_id
    except Exception:
        log.warning(
            "issue=#%d repo=%s writer claim could not be keyed: the repository "
            "id would not read; leaving its artifacts alone",
            artifacts.issue_number, artifacts.spec.slug, exc_info=True,
        )
        repo_id = None
    if repo_id is None:
        yield False
        return
    with _writer_claims.issue_writer(
        repo_id, artifacts.issue_number, repo_name=artifacts.spec.slug,
    ) as held:
        yield held


def _activity_reason(
    artifacts: _candidates.IssueArtifacts,
) -> tuple[_maintenance_results.MaintenanceReason | None, str]:
    """Whether this candidate's checkouts have been left alone long enough.

    Asked of the checkout the candidate holds, since it is a tree somebody may
    still be standing in. A branch has no tree to be disturbed, so a candidate
    with no checkout has nothing to ask.

    Asked after the classification, because a modification time is only worth
    reading about a tree already established as this issue's own.
    """
    since = time.time() - _QUIET_PERIOD_SECONDS
    for worktree in artifacts.worktrees:
        quiet = _activity_evidence._quiet_checkout(worktree, since)
        if quiet is _models.ProbeAnswer.REFUTED:
            return _maintenance_results.MaintenanceReason.RECENT_ACTIVITY, str(worktree)
        if quiet is _models.ProbeAnswer.UNREADABLE:
            return _maintenance_results.MaintenanceReason.ACTIVITY_UNREADABLE, str(worktree)
    return None, ""


def _stopped(going: ContinuationGuard) -> bool:
    """Whether the pass may no longer act, which an unread answer says too."""
    try:
        return not going()
    except Exception:
        log.warning(
            "could not be asked whether the maintenance pass may go on; "
            "stopping it here", exc_info=True,
        )
        return True
