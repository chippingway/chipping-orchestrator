# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The first tick an unlabeled issue gets, and the anchors it leaves behind.

Two decisions live here and nothing else does. `ALLOWED_ISSUE_AUTHORS` decides
whether the orchestrator answers an unlabeled issue at all -- it is the abuse
guard that keeps a stranger on a public repo from spending agent budget, and it
fires only on this path, so a maintainer who labels an outsider's issue by hand
still drives it through every later stage. `DECOMPOSE` decides which stage
answers: `decomposing` normally, or `implementing` directly when the switch is
off.

One start (`_start`) writes the same four things in the same order for
either, and the two differ only in the greeting and the label (`_STARTS`).
The pickup comment goes first, and its id anchors `pickup_comment_id` and
`last_action_comment_id` with no delivery recorded. The `user_content_hash`
baseline is computed after that comment exists and with its id filtered out,
so the orchestrator's own greeting is not the first drift the next tick
reports. The workflow label is written before the pinned state so a crash
between the two leaves an issue the next tick still routes to the stage it was
committed to, rather than an unlabeled one that would be greeted a second time.
What the anchors mean to the stages after this one is in
`docs/state-machine.md#_handle_pickup-no-label--workflowdecomposing-or-workflowimplementing`.

The chosen handler runs in the same tick rather than waiting for the next one:
the label write already committed the issue to that stage, so returning here
would buy nothing but a poll interval. It is the handler dispatch pairs with
that label, resolved when called.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    content_hash as _content_hash,
    stage_targets as _stage_targets,
    usage as _usage,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


@dataclass(frozen=True)
class _Start:
    """What one start greets the issue with and commits it to; the label names the handler it runs."""

    greeting: str
    label: WorkflowLabel


# The two starts, keyed by `DECOMPOSE`. With it off -- the legacy path -- the
# unlabeled issue skips decomposition entirely and goes straight to
# implementing.
_STARTS: Mapping[bool, _Start] = MappingProxyType({
    True: _Start(":robot: orchestrator picking this up; decomposing.", WorkflowLabel.DECOMPOSING),
    False: _Start(
        ":robot: orchestrator picking this up. Decomposition stage is "
        "disabled; going straight to implementation.",
        WorkflowLabel.IMPLEMENTING,
    ),
})


def _pickup_author_allowed(spec: _config_models.RepoSpec, issue: Issue) -> bool:
    # Author allowlist: when configured, silently skip unlabeled issues from
    # anyone outside the list so random users can't burn agent budget on a
    # public repo. Maintainers can still drive an outsider's issue manually
    # by adding a workflow label themselves -- the guard only fires here.
    if not config.ALLOWED_ISSUE_AUTHORS:
        return True
    author = getattr(getattr(issue, "user", None), "login", None) or ""
    allowed = {
        github_handle.lower()
        for github_handle in config.ALLOWED_ISSUE_AUTHORS
    }
    if author.lower() in allowed:
        return True
    log.info(
        "repo=%s issue=#%s author=%r not in ALLOWED_ISSUE_AUTHORS; skipping pickup",
        spec.slug, issue.number, author,
    )
    return False


def _record_pickup_comment(state: PinnedState, pickup) -> None:
    """Anchor the thread records on the comment this pickup just posted.

    `pickup_comment_id` records the announcement, which the `ready` handoff
    reads so it posts no second one. The shared `last_action_comment_id` is
    the reply boundary: nothing already on the thread is a reply to anything,
    and it is the floor the park ending the first agent run walks from, which
    may not read the thread's tip. Standing it there delivers nothing, and
    records nothing as delivered: the spawn below quotes this thread bounded,
    and only what that prompt records as quoted (`thread_delivery`) may count
    as answered feedback.
    """
    pickup_id = getattr(pickup, "id", None)
    if pickup_id is not None:
        state.set("pickup_comment_id", int(pickup_id))
        state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, int(pickup_id))


def _start(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState, start: _Start,
) -> None:
    """Publish what `start` commits the issue to, in the order every reader needs, and run that stage."""
    pickup = _comments._post_issue_comment(gh, issue, state, start.greeting)
    _record_pickup_comment(state, pickup)
    state.set(
        _pinned_keys.USER_CONTENT_HASH,
        _content_hash._compute_user_content_hash(issue, _comments._orchestrator_ids(state)),
    )
    gh.set_workflow_label(issue, start.label)
    gh.write_pinned_state(issue, state)
    # The handler is resolved when called: the stage tree imports this
    # subpackage, so binding it at module scope would point that edge back at
    # itself. It is the one dispatch pairs with the label, read off the same
    # owner, so a patch there intercepts this call too.
    _stage_targets._call_handler(gh, spec, issue, _stage_targets._STAGE_HANDLER_TARGETS[start.label])


def _handle_pickup(gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue) -> None:
    if not _pickup_author_allowed(spec, issue):
        return
    state = PinnedState()
    state.set("created_at", _usage._now_iso())
    _start(gh, spec, issue, state, _STARTS[bool(config.DECOMPOSE)])
