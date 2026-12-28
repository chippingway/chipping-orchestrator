# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pull request an implementation is published under, and whose work it says
it carries.

The title is chosen from the branch's own first commit subject, falling back to
a prefix inferred from recent base history, so the PR reads like the repository
it lands in rather than like the orchestrator. The body pairs the `Resolves #N`
that closes the issue on merge with the dev session that wrote the branch, and
with the agent's closing message where the run produced one -- capped, and cut
on a boundary that leaves the Markdown around it intact.

That closing message is written only where this issue neither owes a developer
report nor has one settled: the report comment says it supersedes any agent
message in the description, so a capped excerpt here would be a second,
unmarked copy. Nothing already on a description is removed on that account --
a legacy `_Last agent message:_` tail stays where it is, historical.

The body is written once, when this owner opens the pull request, and never
again: a pull request it reuses keeps its description exactly as it stands.
GitHub offers no conditional write for a description, so an edit built from any
reading of it can overwrite one a human saved in between. What a reused
description has to say is judged by `pr_description`, which reads this owner's
attribution back off a pull request of unknown provenance -- `find_open_pr`
promises only that something is open on the branch, so what it hands over may
be this stage's own crashed attempt, an operator's, or the `discussion` stage's
plan PR sitting on the very ref the dev commits went to. The attribution beside
this issue's closing reference is the one thing that separates the first from
the others, which is why the same sentence is generated for both readings
rather than written twice.

Reuse rather than a second open is also what makes the publication re-runnable:
a tick that died between `open_pr` and the relabel comes back to a pull request
already carrying the commit and adopts it, instead of 422-ing on a duplicate.
The lookup is a request, so the checkout is proven the issue's own again behind
it, before anything is reused or opened: a tree switched onto the flat branch
while it ran has no pull request opened over the work it no longer stands on.
"""
from __future__ import annotations

import logging
from pathlib import Path

from github.Issue import Issue

from orchestrator.agents.models import AgentResult
from orchestrator.config import models as _config_models
from orchestrator.git.publication import titles as _titles
from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    report_delivery as _report_delivery,
    report_settlement_state as _report_settlement,
)
from orchestrator.workflow.stages.implementing import (
    late_overflow as _overflow,
    models as _models,
    session_read as _session_read,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")


def _format_pr_agent_message(
    message: str, *, cap: int = _state._PR_BODY_AGENT_MESSAGE_CAP
) -> str:
    """Return the agent's final message ready to embed in a PR body.

    A message within `cap` is returned verbatim. A longer one is trimmed on the
    nearest paragraph -> line -> word boundary before `cap` and an explicit
    `_…(message truncated)_` marker is appended, so the PR body reads as
    intentionally clipped rather than severed mid-sentence. A dangling code
    fence in the trimmed region is closed first so the marker (and any following
    body) renders outside the half-open block instead of being swallowed by it.
    """
    if len(message) <= cap:
        return message
    head = message[:cap]
    # Prefer a paragraph break, then a line break, then a word boundary, so the
    # cut lands somewhere readable instead of mid-token.
    for sep in ("\n\n", "\n", " "):
        idx = head.rfind(sep)
        if idx > 0:
            head = head[:idx]
            break
    head = head.rstrip()
    # An odd count of ``` fences means the cut landed inside a fenced block;
    # close it so GitHub doesn't swallow the marker into the open code block.
    if head.count("```") % 2:
        head = f"{head}\n```"
    return f"{head}\n\n{_state._PR_BODY_TRUNCATION_MARKER}"


def _derive_pr_title(spec: _config_models.RepoSpec, issue: Issue, wt: Path) -> str:
    """PR title for a freshly opened dev PR.

    Prefers the first commit's conventional subject; when that carries no
    recognizable `<type>:` prefix, one is inferred from recent base-branch
    history (`_infer_subject_prefix`) and applied to the issue title.
    """
    first_subject = _titles._first_commit_subject(spec, wt)
    fallback_prefix = _titles._infer_subject_prefix(spec, wt, issue)
    return _titles._pr_title_from_commit_or_issue(
        issue, first_subject, fallback_prefix,
    )


def _dev_pr_attribution(state: _pinned_state.PinnedState) -> str:
    """Which dev session the branch on this PR was written by.

    Its own line because two owners need it: the body that states it, and
    `pr_description`, which reads a PR of unknown provenance for it before the
    handoff adopts that PR as this implementation's.
    """
    session = _session_read._read_dev_session(state)
    session_id = session.session_id or "?"
    return f"Generated by orchestrator ({session.backend} session `{session_id}`)."


def _build_pr_body(
    state: _pinned_state.PinnedState, issue: Issue, agent_result: AgentResult,
) -> str:
    """PR body: the `Resolves #N` line, the generating session's identity, and
    the (capped) final agent message when the run produced one and no report of
    this issue's is owed or settled.
    """
    body_parts = [
        f"Resolves #{issue.number}",
        "",
        _dev_pr_attribution(state),
    ]
    if agent_result.last_message.strip() and not (
        _report_delivery.owes_a_report(state)
        or _report_settlement.carries_settled_record(state)
    ):
        body_parts += [
            "", "---", "_Last agent message:_", "",
            _format_pr_agent_message(agent_result.last_message),
        ]
    return "\n".join(body_parts)


def _reuse_or_open_pr(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
    work: _models._PRWork,
):
    """Return the PR for `branch`, reused or opened, and whether this opened it.

    Recovers gracefully if a previous tick crashed between `open_pr` and the
    relabel: an existing open PR is reused instead of 422-ing on a duplicate.
    Opening one announces nothing yet: the announcement is a request of its
    own, and a response lost there must find the caller's receipt naming this
    pull request already written -- so the caller writes that first, then asks
    `_announce_opened_pr`. Reuse only logs.

    `work.delivered_pr` is the other road, and on it nothing may be opened at
    all: the gate let this candidate past BECAUSE that pull request is already
    standing on it, so the push moved nothing and all that is left is the
    bookkeeping behind a publication that has happened. Looked up by branch
    like any other, a pull request somebody closed between the gate's proof
    and here answers None and a second one is opened over the same work.
    Pinned, the same window answers None to the CALLER, which holds the tick
    and leaves the record exactly as it stands.

    A reused pull request is handed back with its description untouched; the
    caller asks `pr_description` what it says, before the report is bound and
    again before the handoff.

    Behind the lookup the checkout is proven the issue's own again
    (`creation._proven_checkout`): the lookup is a request, and a tree
    switched onto the flat branch while it ran would have a pull request
    reused or opened over the work it no longer stands on. Where one is to be
    opened, the title is read off the branch's history first and the proof
    taken immediately before the open, since that read is a window of its
    own. It raises `naming.BranchRefused` with nothing opened, the caller's
    intent standing for the retry.
    """
    if work.delivered_pr:
        return _delivered_pull_request(gh, issue, work), False
    pr = gh.find_open_pr(branch=work.branch, base=spec.base_branch)
    if pr is not None:
        _worktree_creation._proven_checkout(spec, issue.number, work.worktree, rebasing=True)
        log.info(
            "issue=#%s reusing existing PR #%d for %s",
            issue.number, pr.number, work.branch,
        )
        return pr, False
    title = _derive_pr_title(spec, issue, work.worktree)
    body = _build_pr_body(state, issue, work.agent_result)
    _worktree_creation._proven_checkout(spec, issue.number, work.worktree, rebasing=True)
    opened = gh.open_pr(
        branch=work.branch, base=spec.base_branch, title=title, body=body,
    )
    return opened, True


def _announce_opened_pr(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    pr,
    branch: str,
) -> None:
    """Post the ":sparkles: PR opened" comment and emit the `pr_opened` event.

    Asked only for a pull request this tick opened, and only once the receipt
    naming it is on the pinned comment.
    """
    _comments._post_issue_comment(gh, issue, state, f":sparkles: PR opened: #{pr.number}")
    gh.emit_event(
        "pr_opened",
        issue_number=issue.number,
        stage=_state._IMPLEMENTING_STAGE,
        pr_number=pr.number,
        branch=branch,
        sha=getattr(pr.head, "sha", None) or None,
        retry_count=state.get(_pinned_keys.RETRY_COUNT),
    )


def _delivered_pull_request(
    gh: _client.GitHubClient,
    issue: Issue,
    work: _models._PRWork,
):
    """The pull request this publication is finishing up, or None if it moved.

    Read by NUMBER, which is the one thing a lookup by branch cannot promise:
    the proof that admitted the candidate was about a particular pull request
    standing on a particular commit, and a branch lookup a moment later is a
    different question with a different answer.

    Re-read rather than trusted, and re-read WHOLE: the proof and this
    bookkeeping are two moments, and between them lie the barrier, the push
    and whatever else the tick spent. What is written past this line is a
    receipt naming this commit and a relabel handing a reviewer this pull
    request, so every term the proof established has to still hold together --
    open, in this repository, on the branch the push named, and standing on
    the commit it sent. A pull request somebody closed has nothing left for a
    relabel to hand on; one somebody MOVED leaves the receipt naming work the
    branch no longer carries and sends a reviewer to a head this issue never
    published.

    A pull request this host could not read answers None on the same footing,
    since what the caller does with None is hold -- the commit stays where it
    is, the record stays as it stands, and the next poll asks again. Asked
    through the size gate's own publication reader, which is where the
    fail-closed shape of that read lives: a fetched pull request is LAZY, so
    the lookup itself asks GitHub nothing and the request that can fail is the
    attribute access that reader already wraps.

    ONE reading, and the object it came back with is the object handed on. A
    check followed by a fetch of the same number is two moments: a pull
    request proved open by the first can be closed by the time the second
    answers, and what the relabel would then hand a reviewer is a publication
    nothing here checked.

    Opening one is never the answer here, whatever the disagreement: the gate
    let this candidate past BECAUSE that pull request already carries it, so a
    second one would be opened over work the first may still have.
    """
    delivered = _overflow._PublicationReading.standing_exactly_on(
        gh, work.delivered_pr, work.branch, work.delivered_sha,
    )
    if delivered is None:
        log.warning(
            "issue=#%s cannot read pull request #%d as open on %s and "
            "standing on %s for the bookkeeping its own push already "
            "delivered; holding rather than recording a publication nothing "
            "re-read",
            issue.number, work.delivered_pr, work.branch, work.delivered_sha,
        )
        return None
    log.info(
        "issue=#%s finishing the bookkeeping for PR #%d, which already "
        "carries %s",
        issue.number, work.delivered_pr, work.branch,
    )
    return delivered
