# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Trust-filtered thread text, input delivery, and repository context.

Only trusted authors and explicitly retained orchestrator comment ids may enter
a rebuilt conversation. Marker text alone cannot admit a comment. Repository
context contains configured source paths and branches, with a bounded listing.
The implement, fresh-respawn, documentation, review, question, discussion,
decompose, and late adjudication prompts open on the issue-context preamble
built here (`_issue_context`): the issue body, the rendered conversation, and
that repository context, with `prompt_notes`' placeholders for an empty body or
thread and one slot a builder fills between the body and the conversation.
Process-local delivery snapshots record exact delivered inputs and conservative
settlement watermarks; a snapshot over a read taken by the pinned comment's id
names that comment the same way. A prompt built from one of those reads and
settled from it is one fact rather than two readings that have to agree.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from functools import cached_property

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.comments import filter_trusted
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    content_hash as _content_hash,
    delivery_records as _delivery_records,
    prompt_delivery as _prompt_delivery,
    prompt_inputs,
    prompt_notes as _prompt_notes,
)

# The blank line between quoted comments is the paragraph break the prompt
# builders assemble their own sections with, so it keeps one definition.
_SECTION_SEP = "\n\n"

# One template for every prompt's issue context, so the section headings an
# agent is taught to look under read the same in each.
_ISSUE_CONTEXT = "Issue body:\n{body}\n\n{after_body}Conversation so far:\n{conversation}\n\n"

_TRACKED_REPOS_CAP = 20

# What a prompt quotes of a thread at most. Named because the road that
# settles what it delivered is bounded by exactly this number: the omissions a
# delivery record holds a watermark below are the ones this cut.
_EXCERPT_CHARS = 4000

# The default for every reader that has no recorded orchestrator ids to offer,
# which is every one but the conversation rebuild in the discussion stage.
_NO_RETAINED_IDS: frozenset = frozenset()

# The default for every read a caller has answered no comment of as a control.
_NOTHING_LEFT_OUT: frozenset = frozenset()


def _issue_context(
    spec: _config_models.RepoSpec,
    issue: Issue | prompt_inputs.IssueText,
    comments_text: str,
    specs: list[_config_models.RepoSpec],
    after_body: str = "",
) -> str:
    """The issue-context preamble a conversation-carrying prompt opens on, below its own first line.

    The issue body, the already-rendered conversation, and the 'other tracked
    repos' awareness block, each ending on a paragraph break, with the shared
    placeholders standing in for an empty body or thread. `after_body` is
    inserted verbatim between the body and the conversation and carries its
    own closing break -- the slot a split parent's recorded rationale is
    quoted in (`decomposition_prompts._split_rationale_block`).

    The awareness block is left out when `EXPOSE_TRACKED_REPOS` is off or there
    is at most one tracked repo -- so the default single-repo deployment sees
    zero added tokens and zero behavior change. For a multi-repo deployment it
    lists each *other* repo (`spec`, the current one, is excluded from the
    list) on one line with its slug, durable `target_root` checkout, and base
    branch, capped at `_TRACKED_REPOS_CAP` with an `… and N more` overflow
    line.

    The framing is deliberately stage-neutral: it says only that the sibling
    checkouts are read-only references and says nothing about whether the agent
    may write in its own working directory -- that grant (or withholding) is
    owned by the surrounding stage prompt, not by this list. No secrets are
    disclosed: only operator-configured slugs, base branches, and paths the
    agent could already read; never tokens or remote URLs.
    """
    preamble = _ISSUE_CONTEXT.format(
        body=issue.body or _prompt_notes._NO_BODY,
        after_body=after_body,
        conversation=comments_text or _prompt_notes._NO_PRIOR_COMMENTS,
    )
    others = [repo_spec for repo_spec in specs if repo_spec.slug != spec.slug]
    if not config.EXPOSE_TRACKED_REPOS or len(specs) <= 1 or not others:
        return preamble
    lines = [
        f"- {repo_spec.slug} — source at {repo_spec.target_root} "
        f"(base `{repo_spec.base_branch}`)"
        for repo_spec in others[:_TRACKED_REPOS_CAP]
    ]
    overflow = len(others) - _TRACKED_REPOS_CAP
    if overflow > 0:
        lines.append(f"- … and {overflow} more")
    listing = "\n".join(lines)
    return (
        f"{preamble}This orchestrator also tracks the repositories below. Their source is "
        "checked out locally for cross-repo reference only -- treat every path "
        "listed here as read-only and do NOT modify, commit, or push in any of "
        "them. (Whether you may write in your own working directory is governed "
        "by the rest of this prompt, not by this list.) Your task is on "
        f"`{spec.slug}`.\n\n{listing}\n\n"
    )


def _quote_comment_line(comment: object, label: str = "") -> str:
    """Quote one already-selected comment as `@author[label]: body`.

    Shared by the resume/followup prompt builders and the stage handlers that
    fold fresh issue or PR comments into an agent prompt; `label` inserts a
    surface tag (e.g. ` (PR comment)`) after the author.
    """
    author = comment.user.login if comment.user else "user"
    body = comment.body or ""
    return f"@{author}{label}: {body}"


def _thread_text(
    issue_comments,
    max_chars: int = _EXCERPT_CHARS,
    *,
    retained_ids: frozenset = _NO_RETAINED_IDS,
) -> str:
    """Render an already-read list of comments as agent-prompt conversation.

    Taking the comments rather than the issue is what lets a caller build the
    text and whatever else it derives from the same thread out of ONE read: a
    stage that reads twice shows an agent a comment that landed between the
    two and then records a watermark below it, which on a stage that reads no
    comment twice means the agent is sent it again next tick.
    """
    chunks: list[str] = []
    for issue_comment in issue_comments:
        chunk = prompt_inputs._prompt_comment_chunk(issue_comment, retained_ids)
        if chunk is not None:
            chunks.append(chunk)
    text = _SECTION_SEP.join(chunks)
    return text[-max_chars:] if len(text) > max_chars else text


def _recent_comments_text(issue: Issue, max_chars: int = _EXCERPT_CHARS) -> str:
    """Conversation text fed to the agent prompt that settles nothing by it
    (decomposition when it has no frozen thread).

    The validating reviewer is a prompt of the other kind: a round a park's
    reply bought records that reply, so it builds from `_delivered_thread`
    and settles off that same read. So does every requirements-drift resume,
    on an open pull request as much as before one: what the developer is
    quoted there is what the issue goes on to mark answered.

    An untrusted author's comment is dropped whole -- its body and any URLs
    it contains never reach the prompt -- so an outsider to
    `ALLOWED_ISSUE_AUTHORS` on a public repo cannot smuggle workflow-driving
    instructions into a coding agent through the issue thread.

    Nothing is retained past that filter here: this convenience reads the
    thread itself, so a caller holding recorded orchestrator ids passes them
    to `_thread_text` with the snapshot it already has. A prompt whose
    delivery is going to be RECORDED takes `_delivered_thread` instead, since
    a settlement wants the read its own text was rendered from.
    """
    return _thread_text(issue.get_comments(), max_chars)


def _thread_delivery(
    issue_comments,
    max_chars: int | None = _EXCERPT_CHARS,
    *,
    retained_ids: frozenset = _NO_RETAINED_IDS,
    **naming,
) -> _delivery_records.PromptDeliverySnapshot:
    """Build a delivery snapshot for an already-read list of comments.

    `naming` carries what the snapshot is told beyond the recorded ids:
    `requirements_revision`, the `state_comment_id` of a read taken by the
    pinned comment's identity, and the `state` whose watermarks the read was
    bounded by -- which is what keeps an omission already below a cursor from
    holding that cursor back.
    """
    return _prompt_delivery.create_prompt_delivery_snapshot(
        issue_comments=issue_comments,
        max_chars=max_chars,
        retained_ids=retained_ids,
        **naming,
    )


def _delivered_thread(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    max_chars: int = _EXCERPT_CHARS,
    *,
    answering: frozenset | None = None,
) -> _delivery_records.IssuePromptDelivery:
    """One read of an issue thread: the text a prompt quotes, and its record.

    Taking the read here is what keeps those from being two questions.
    `rendered_text` is exactly what `_thread_text` would render over the same
    comments, and the entries beside it name the ones that text is made of, so
    a caller builds its prompt from one and settles the other. Read twice, a
    stage quotes a comment that landed between the reads and then records a
    watermark below it, or records one above a comment it never showed.

    The pinned state comment is left out by its IDENTITY, so a human reply
    quoting its marker is a reply like any other. Our own posts stay in by
    recorded id -- an agent reading the answers without the questions is
    re-grounded on half a thread -- while a body carrying our marker that the
    ledger cannot vouch for is refused, since the marker is text anybody may
    paste.

    The requirements revision is the fingerprint of THIS read -- the baseline
    a later edit is compared against -- so an edit arriving after it is still
    an edit on the next tick. What the excerpt bound dropped is inside that
    fingerprint and outside the watermark, which stops below the first
    omission: a baseline stopping short of the drop would re-open the same
    prompt, bounded the same way, every poll, while the watermark left below
    it keeps the dropped context deliverable by the road that owns it.

    `answering` is set where the read answers a parked reply batch, to the
    comments that batch spent as controls rather than as words -- the bare
    `/orchestrator continue` a retry consumed. Exclude those ids before
    rendering and hashing. If a command was edited into guidance after the
    batch was classified, the next drift check can still see that edit.
    Every other comment past the issue watermark is kept WHOLE,
    whatever the bound, since what such a read delivers is what the batch is
    consumed by: cut, a reply would hold the watermark below it, and the next
    tick would resume the developer over that same reply on a prompt bounded
    the same way. Only the context ahead of the batch is bounded.
    """
    thread = gh.comments_after(issue, None, state_comment_id=state.comment_id)
    if answering:
        thread = [seen for seen in thread if seen.id not in answering]
    read = IssueRequirements.read(issue, state, comments=thread)
    if answering is not None:
        cursor = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
        replies = read.comments
        if isinstance(cursor, int):
            replies = [seen for seen in read.comments if seen.id > cursor]
        max_chars = max(max_chars, len(_thread_delivery(
            replies, None, retained_ids=read.retained_ids, state_comment_id=state.comment_id,
        ).rendered_text))
    return read.delivery(issue_comments=read.comments, max_chars=max_chars, state=state)


@dataclass(frozen=True)
class IssueRequirements:
    """Values from one issue read, before any excerpt or watermark cuts the thread."""

    issue: prompt_inputs.IssueText
    comments: tuple[prompt_inputs.Comment, ...]
    retained_ids: frozenset[int]
    state_comment_id: int | None

    @classmethod
    def read(cls, issue: Issue, state: PinnedState, *, comments=None) -> IssueRequirements:
        issue_text = prompt_inputs.IssueText.read(issue)
        read = issue.get_comments() if comments is None else comments
        retained_ids = frozenset(_comments._orchestrator_ids(state))
        return cls(issue_text, prompt_inputs.Comment.read_all(read), retained_ids, state.comment_id)

    @cached_property
    def requirements_revision(self) -> str:
        return self.revision()

    def revision(self, through: int | None = None) -> str:
        read = self.comments
        if through is not None:
            read = tuple(seen for seen in read if seen.id <= through)
        return _content_hash._hash_requirements(self.issue.title, self.issue.body, read, self.retained_ids)

    def delivery(self, **options) -> _delivery_records.IssuePromptDelivery:
        """Fingerprint the whole issue read, including context the prompt's excerpt may omit."""
        return _prompt_delivery.create_issue_prompt_delivery(
            self.issue, self.requirements_revision,
            retained_ids=self.retained_ids, state_comment_id=self.state_comment_id, **options,
        )

    def conversation(self, *, excluding: frozenset = _NOTHING_LEFT_OUT) -> _delivery_records.IssuePromptDelivery:
        """A re-grounding excerpt that settles no watermarks."""
        quoted = (seen for seen in self.comments if seen.id not in excluding)
        history = self.delivery(issue_comments=quoted, max_chars=_EXCERPT_CHARS)
        return replace(history, entries=())

    def trusted_after(self, gh: GitHubClient, issue: Issue, cursor: int | None) -> list:
        replies = gh.comments_after(issue, cursor, comments=self.comments)
        return [seen for seen in filter_trusted(replies) if seen.id not in self.retained_ids]
