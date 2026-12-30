# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Trust-filtered thread text, input delivery, and repository context.

Only trusted authors and explicitly retained orchestrator comment ids may enter
a rebuilt conversation. Marker text alone cannot admit a comment. Repository
context contains configured source paths and branches, with a bounded listing.
Which prompts open on the issue-context preamble built here (`_issue_context`), and what
a prompt's excerpt records, is in
`docs/workflow.md#tracked-repos-awareness-in-working-agent-prompts` ("Tracked-repository
awareness in working-agent prompts", "What a prompt's conversation excerpt records").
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

# The blank line between quoted comments: the paragraph break the prompt
# builders assemble their own sections with.
_SECTION_SEP = "\n\n"

# The preamble `_issue_context` builds, so its section headings read the same
# in every prompt that opens on it.
_ISSUE_CONTEXT = "Issue body:\n{body}\n\n{after_body}Conversation so far:\n{conversation}\n\n"

_TRACKED_REPOS_CAP = 20

# What a whole-thread excerpt holds at most, save where a parked batch's replies
# are kept whole past it (`_delivered_thread`). Named because the omissions a
# delivery record holds a watermark below are the ones this cut.
_EXCERPT_CHARS = 4000

# The default for a reader that has no recorded orchestrator ids to offer.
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
    own closing break.

    The awareness block is left out when `EXPOSE_TRACKED_REPOS` is off or at
    most one repo is tracked.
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
    """Quote one already-selected comment as `@author[label]: body`; `label` is a
    surface tag (e.g. ` (PR comment)`).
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
    text and whatever else it derives from the same thread out of ONE read.
    """
    chunks: list[str] = []
    for issue_comment in issue_comments:
        chunk = prompt_inputs._prompt_comment_chunk(issue_comment, retained_ids)
        if chunk is not None:
            chunks.append(chunk)
    text = _SECTION_SEP.join(chunks)
    return text[-max_chars:] if len(text) > max_chars else text


def _recent_comments_text(issue: Issue, max_chars: int = _EXCERPT_CHARS) -> str:
    """The issue thread, read here, as conversation text for a prompt that settles nothing by it.

    An untrusted author's comment is dropped whole, and an orchestrator comment is kept only
    where its login is trusted: a caller holding recorded orchestrator ids passes them
    to `_thread_text` with the snapshot it already has. A prompt whose
    delivery is going to be RECORDED takes `_delivered_thread` instead, or
    `_thread_delivery` over a read its caller holds, since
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

    A caller builds its prompt from one, and what it settles from is the other. Read twice, a
    stage quotes a comment that landed between the reads and then records a
    watermark below it, or records one above a comment it never showed.

    Who enters it is `prompt_delivery`'s classification, the pinned state comment
    named by its id. Our own posts stay in by recorded id
    (`docs/security.md#comment-trust-boundary-allowed_issue_authors`).

    The requirements revision is the fingerprint of THIS read, what the excerpt
    bound dropped included.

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
