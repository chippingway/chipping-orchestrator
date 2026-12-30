# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The open PRs this orchestrator never opened, and the one ping each earns.

This pass has no per-issue home. A PR opened by somebody else carries no pinned
state for a handler to consult, so nothing dispatches it and the tick drives
the sweep itself instead -- once, ahead of the scheduler / direct split, so a
newly opened outsider PR is answered on either dispatch path.

Which pull requests are swept, and why the label is the sweep's own dedup
marker, are in `docs/state-machine.md#workflow-labels` ("Workflow labels").

Nothing here may raise. The enumeration and each per-PR step are caught
separately, so a PyGithub lazy-load failure on one PR costs that PR's ping
rather than the rest of the sweep, and the sweep cannot cost the tick its
issues.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import naming as _naming
from orchestrator.github.client import GitHubClient
from orchestrator.github.labels import COMMUNITY_CONTRIBUTION_LABEL

log = logging.getLogger("orchestrator.workflow")


@dataclass(frozen=True)
class _CommunityContribution:
    author: str


def _community_contribution_for_pr(
    gh: GitHubClient, pr, allowed_lower: set[str],
) -> _CommunityContribution | None:
    user = getattr(pr, "user", None)
    if getattr(user, "type", None) == "Bot":
        return None
    author = getattr(user, "login", None) or ""
    if author.lower() in allowed_lower or _an_issue_artifact(gh, pr, author):
        return None
    if gh.pr_has_label(pr, COMMUNITY_CONTRIBUTION_LABEL):
        return None
    return _CommunityContribution(author)


def _an_issue_artifact(gh: GitHubClient, pr, author: str) -> bool:
    """Whether the PR is an issue's own artifact rather than a contribution.

    Either half of the rule the section linked above gives is enough. A client
    that does not know its own login answers the account half for nobody.
    """
    own_login = gh.bot_login
    if own_login is not None and author == own_login:
        return True
    head = getattr(pr, "head", None)
    head_ref = getattr(head, "ref", None) or ""
    return head_ref.startswith(_naming._OWNED_NAMESPACE) and gh.is_own_repository(
        getattr(getattr(head, "repo", None), "full_name", None),
    )


def _label_community_contribution(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    pr,
    contribution: _CommunityContribution,
) -> None:
    # The label is the dedup marker, so the ping must land first. A label
    # failure may repeat a ping; a comment failure must not suppress one.
    author = contribution.author or "unknown"
    gh.pr_comment(
        pr.number,
        f"{config.HITL_MENTIONS} community contribution from "
        f"@{author} -- please review this PR.",
    )
    gh.add_pr_label(pr, COMMUNITY_CONTRIBUTION_LABEL)
    log.info(
        "repo=%s pr=#%s author=%r pinged HITL and labeled %r",
        spec.slug, pr.number, contribution.author, COMMUNITY_CONTRIBUTION_LABEL,
    )


def _sweep_pr_contribution(
    gh: GitHubClient, spec: _config_models.RepoSpec, pr, allowed_lower: set,
) -> None:
    """Label one open PR when its author is an outside community contributor."""
    contribution = _community_contribution_for_pr(gh, pr, allowed_lower)
    if contribution is not None:
        _label_community_contribution(gh, spec, pr, contribution)


def _sweep_community_contribution_prs(
    gh: GitHubClient, spec: _config_models.RepoSpec
) -> None:
    """Label open PRs from authors outside ALLOWED_ISSUE_AUTHORS and ping HITL.

    A bot's PR, an issue's own (`_an_issue_artifact`), and one already carrying
    the label are skipped. An empty list trusts every author, so the sweep
    returns before it costs a request.
    """
    allowed = config.ALLOWED_ISSUE_AUTHORS
    if not allowed:
        return
    allowed_lower = {github_handle.lower() for github_handle in allowed}
    try:
        prs = list(gh.iter_open_prs())
    except Exception:
        log.exception(
            "repo=%s community-contribution sweep: open-PR enumeration failed",
            spec.slug,
        )
        return
    for pr in prs:
        try:
            _sweep_pr_contribution(gh, spec, pr, allowed_lower)
        except Exception:
            log.exception(
                "repo=%s pr=#%s community-contribution sweep step failed; continuing",
                spec.slug, getattr(pr, "number", "?"),
            )
