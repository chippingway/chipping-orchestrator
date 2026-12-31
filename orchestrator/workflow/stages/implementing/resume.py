# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The two ways a dev session is handed new text.

`_resume_dev_with_text` takes any stage's typed request (`resume_request._DevResumeRequest`).
`_resume_developer_on_human_reply` is the narrower one: it resumes from ONE frozen batch (`resume_batch`) and
settles it after the run, only for an outcome that counts it as delivered. What settles a prompt is in
`docs/state-machine.md#user-content-drift-detection`.
"""
from __future__ import annotations

from pathlib import Path

from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.workflow.stages.implementing import (
    completion_roads as _completion_roads,
    execution as _execution,
    resume_batch as _resume_batch,
    resume_request as _resume_request,
)


def _resume_dev_with_text(
    request: _resume_request._DevResumeRequest,
) -> tuple[Path, AgentResult, bool]:
    """Resume the dev's locked-backend session with the request's prompt text; `(worktree, result, paused)`.

    Never clears `awaiting_human` on `request.state` where `paused` is True.

    `paused` says the run holds the tick, as an operator's live pause does. What
    holds one is `developer_run`'s to decide for an attempt and `execution`'s
    around a fresh retry; False does not say that a run was made. The caller
    must honor the flag by stopping too -- the decision is propagated, not
    re-fetched, so there is no window where the caller reads the label
    differently than the helper did.
    """
    return _execution._DevResumeContext.build(request).execute()


def _resume_developer_on_human_reply(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue,
    batch: _resume_batch._ReplyBatch,
    *,
    completion: _completion_roads.CompletionRoad | None = None,
) -> tuple[Path, AgentResult, bool] | None:
    """Resume the developer's agent session with new issue-level comments.

    Returns what `_resume_dev_with_text` does, or None, nothing consumed, when
    there is nothing this road may resume on: no fresh reply, or a batch a
    command road owns, since the park its run takes would otherwise stamp the
    thread read past that command. `completion` is the road the caller froze
    for this resume; None captures nothing.

    The batch is settled once the run is back, and only for an outcome that counts it as delivered
    (`resume_batch._counts_as_delivered`): unsettled, a successful resume would leave the watermark at the prior
    park id and the validating -> in_review handoff would replay the consumed reply as fresh PR feedback.
    """
    if batch.reserved or not batch.comments:
        return None
    resumed = _resume_dev_with_text(_resume_request._DevResumeRequest(
        gh,
        spec,
        issue,
        batch.state,
        batch.followup,
        delivery=batch.delivery,
        regrounding=batch.regrounding,
        completion=completion,
    ))
    if _resume_batch._counts_as_delivered(resumed[1], resumed[2]):
        batch.settle()
    return resumed
