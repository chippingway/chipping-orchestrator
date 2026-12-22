# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Who may enter a developer prompt, and the record built from that answer.

This owner classifies the raw issue-thread, PR-conversation, inline-review,
and review-summary inputs a caller hands it against the trust, forged-marker,
and ownership rules, and builds the delivery record of that read
(`create_prompt_delivery_snapshot`, `create_issue_prompt_delivery`): each
input as the `DeliveredInput` the record keeps (`delivery_records`), the
admitted ones cut to the excerpt bound, and the starting watermarks the read
was bounded by, so a settlement (`delivery_settlement`) can tell an omission
already below a cursor from one that still holds it. A caller joining entries
that earlier snapshots already classified and bounded hands them in as
`entries` with their rendered text instead, and they are recorded as given,
neither classified nor bounded again. `human_replies` asks the same
classification as a list question for the roads that decide who OWNS a batch
before anything builds a prompt from it.

The two IssueComment surfaces and the two review surfaces are classified by
different rules, because the orchestrator posts on the first pair and on
neither of the second. A body carrying our hidden marker that the id ledger
cannot vouch for is forged on a surface we post on and is refused there; on a
surface we never post on it is a reviewer quoting the marker, and refusing it
would hide their words from the prompt AND stall the watermark that would have
recorded them, since a refused entry is neither delivered nor blocking.

Untrusted comments and forged orchestrator markers are refused, so nothing a
settlement derives can be authorized by them. The pinned state comment is
excluded by its id where a caller names it, so a human reply quoting its
marker is still a reply. Unseen PR comments are classified too: an admitted
one is recorded as omitted rather than dropped, so it bounds the PR
conversation cursor without entering the prompt, while a refused one is
recorded as filtered and, like every filtered entry, bounds nothing.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

from orchestrator.github import comments as _trust
from orchestrator.github.comments import is_trusted_author
from orchestrator.workflow.engine import delivery_fields as _fields, delivery_records as _records
from orchestrator.workflow.engine.prompt_inputs import Comment

if TYPE_CHECKING:
    from orchestrator.workflow.engine.prompt_inputs import IssueText

_BATCH_KEYS = (
    (_fields.SURFACE_ISSUE_THREAD, "issue_comments"),
    (_fields.SURFACE_PR_CONVERSATION, "pr_conversation_comments"),
    (_fields.SURFACE_INLINE_REVIEW, "inline_review_comments"),
    (_fields.SURFACE_REVIEW_SUMMARY, "review_summaries"),
)

_EMPTY_IDS: frozenset[int] = frozenset()
_DEFAULT_AUTHOR = "user"
_DEFAULT_MAX_CHARS = 4000
_ATTR_BODY = "body"
_ATTR_ID = "id"
_ATTR_USER = "user"

# What `classify_comment` answers for a comment somebody outside this process
# wrote and nothing here refuses: admitted, with no filtering reason recorded
# against it. Our own posts come back admitted too, under the reason that
# names them, which is why the reason is half of the test.
_A_HUMAN_WROTE_IT = (True, None)

SurfaceBatch = tuple[str, Iterable]
Batches = dict[str, Iterable] | Iterable[SurfaceBatch]


class _CandidateClassifier:
    """Classifies input entries against trust, marker, and ownership rules."""

    @classmethod
    def classify_comment(
        cls,
        comment: object,
        retained_ids: frozenset,
        state_comment_id: int | None = None,
    ) -> tuple[bool, str | None]:
        """Whether one comment may enter a prompt, and why not where it may not.

        The pinned state comment is answered by IDENTITY where the caller can
        name it, and by its marker only where it cannot -- the same split the
        thread reader makes. The marker is text a human can quote, and read as
        the pinned comment it hides that human's reply from every prompt.

        The login is no evidence either way. A comment under the token's own
        account that the ledger does not name is a human sharing that token,
        admitted like any other author; one carrying our marker without a
        ledger entry is refused as forged whoever posted it.
        """
        body_text = getattr(comment, _ATTR_BODY, None) or ""
        if state_comment_id is None:
            pinned = "<!--orchestrator-state" in body_text
        else:
            pinned = getattr(comment, _ATTR_ID, None) == state_comment_id
        if pinned:
            return False, _fields.REASON_STATE_COMMENT

        posted_here = getattr(comment, _ATTR_ID, None) in retained_ids
        if _trust.ORCHESTRATOR_COMMENT_MARKER in body_text and not posted_here:
            return False, _fields.REASON_FORGED_MARKER

        if posted_here:
            return True, _fields.REASON_ORCHESTRATOR_COMMENT

        user_obj = getattr(comment, _ATTR_USER, None)
        trusted = is_trusted_author(user_obj)
        return trusted, None if trusted else _fields.REASON_UNTRUSTED_AUTHOR

    @classmethod
    def human_replies(
        cls,
        read: Iterable,
        retained_ids: frozenset = _EMPTY_IDS,
        state_comment_id: int | None = None,
    ) -> list:
        """The replies one read of a thread leaves for a prompt to be built of.

        The same classification `evaluate` records per entry, asked as a list
        question, for a road that has to decide who OWNS a batch before
        anything builds a prompt from it. One answer rather than two: a
        command classifier reading the raw thread and a delivery record
        reading the filtered one disagree the moment a comment is in exactly
        one of them -- a park notice of ours above a bare command makes the
        batch look mixed to the classifier, which passes it through to a
        resume that then delivers the command as prose.

        Four kinds come out: an untrusted author, the pinned state comment,
        our own posts by recorded id, and a body carrying our marker that the
        ledger cannot vouch for. `state_comment_id` names the pinned comment
        for a read that was taken by it, so a reply quoting the state marker
        is a reply like any other.
        """
        return [
            reply for reply in read
            if cls.classify_comment(
                reply, retained_ids, state_comment_id=state_comment_id,
            ) == _A_HUMAN_WROTE_IT
        ]

    @classmethod
    def classify_review(
        cls,
        review: object,
        retained_ids: frozenset = _EMPTY_IDS,
    ) -> tuple[bool, str | None]:
        """Whether one inline comment or review summary may enter a prompt.

        The IssueComment classifier's forged-marker rule is deliberately NOT
        here, and its absence is what keeps these two surfaces readable. That
        rule exists because the orchestrator POSTS on the issue thread and the
        pull request's conversation, and the bounded id ledger forgets old
        posts -- so a body carrying our marker that the ledger cannot vouch
        for has to be refused, or an evicted post of ours is re-fed as
        feedback. This orchestrator posts no review and no inline comment at
        all, so there is no identity of ours for a marker to forge on either:
        a review body quoting it is a reviewer quoting it, and nothing else.

        Refused here, that reviewer's words are both hidden from the prompt
        and left unrecorded -- a refused entry is neither delivered nor
        blocking, so its watermark never moves and the surface hands the
        identical comment to a developer again on the next tick, forever.

        The id ledger is still honoured where a caller hands one over, so a
        surface this orchestrator ever does post on stays describable.
        """
        if getattr(review, _ATTR_ID, None) in retained_ids:
            return True, _fields.REASON_ORCHESTRATOR_COMMENT
        user_obj = getattr(review, _ATTR_USER, None)
        trusted = is_trusted_author(user_obj)
        return trusted, None if trusted else _fields.REASON_UNTRUSTED_AUTHOR

    @classmethod
    def evaluate(
        cls,
        surface: str,
        raw_entry: object,
        retained_ids: frozenset,
        state_comment_id: int | None = None,
    ) -> tuple[_records.DeliveredInput, bool]:
        comment = Comment.read(raw_entry)
        if surface in (_fields.SURFACE_REVIEW_SUMMARY, _fields.SURFACE_INLINE_REVIEW):
            is_ok, reason = cls.classify_review(comment, retained_ids)
        else:
            is_ok, reason = cls.classify_comment(
                comment, retained_ids, state_comment_id,
            )

        author = getattr(comment.user, "login", None) or _DEFAULT_AUTHOR
        return (
            _records.DeliveredInput(
                surface=surface,
                id=comment.id,
                author=author,
                body=comment.body,
                created_at=comment.created_at,
                status=_fields.STATUS_DELIVERED if is_ok else _fields.STATUS_FILTERED,
                filter_reason=reason,
                rendered_line=_records.DeliveredInput.render_line(
                    surface, comment, author,
                ),
            ),
            is_ok,
        )

    @classmethod
    def surface_retained(cls, options: dict, surface: str) -> frozenset[int]:
        retained = options.get("retained_ids", _EMPTY_IDS)
        if isinstance(retained, dict):
            return frozenset(retained.get(surface, _EMPTY_IDS))
        if surface in (_fields.SURFACE_ISSUE_THREAD, _fields.SURFACE_PR_CONVERSATION):
            return frozenset(retained)
        key = (
            "retained_review_ids" if surface == _fields.SURFACE_INLINE_REVIEW
            else "retained_summary_ids"
        )
        return frozenset(options.get(key, _EMPTY_IDS))

    @classmethod
    def scan_batches(
        cls,
        batches: list[tuple[str, Iterable]],
        options: dict,
    ) -> list[_records.DeliveredInput]:
        evaluated: list[_records.DeliveredInput] = []
        for sname, batch in batches:
            retained = cls.surface_retained(options, sname)
            # The pinned comment lives on the issue thread, so the identity
            # that names it answers for that surface and no other.
            pinned = (
                options.get("state_comment_id")
                if sname == _fields.SURFACE_ISSUE_THREAD else None
            )
            evaluated.extend(
                cls.evaluate(sname, raw_input, retained, pinned)[0]
                for raw_input in batch
            )
        return evaluated

    @classmethod
    def append_unseen(
        cls,
        evaluated: list[_records.DeliveredInput],
        options: dict,
    ) -> None:
        retained = cls.surface_retained(options, _fields.SURFACE_PR_CONVERSATION)
        for raw_comment in options.get("unseen_comments", ()):
            surface = getattr(raw_comment, "surface", _fields.SURFACE_PR_CONVERSATION)
            entry, is_ok = cls.evaluate(surface, raw_comment, retained)
            evaluated.append(
                entry.with_status(_fields.STATUS_OMITTED) if is_ok else entry,
            )


class _SnapshotAssembler:
    """Normalizes batches, classifies and bounds their inputs, and gathers a snapshot's fields."""

    @classmethod
    def build(
        cls,
        surface_batches: Batches | None,
        options: dict,
    ) -> dict:
        cursors = cls.freeze_cursors(options)
        entries = options.get("entries")
        text = options.get("rendered_text", "")
        if entries is None:
            entries, text = cls._collect_and_bound(cls.normalize_batches(surface_batches, options), options)
            _CandidateClassifier.append_unseen(entries, options)
        return {
            "entries": tuple(entries),
            "rendered_text": text,
            "tracked_repos_text": options.get("tracked_repos_text", ""),
            "issue_watermark_field": options.get("issue_watermark_field"),
            "initial_cursors": cursors,
            "known_through": options.get("known_through"),
        }

    @classmethod
    def freeze_cursors(cls, options: dict) -> dict[str, int]:
        cursors: dict[str, int] = {}
        state_arg = options.get("state") or options.get("initial_state")
        if state_arg is not None:
            for field_name in _fields.WATERMARK_FIELDS:
                cursor_val = state_arg.get(field_name)
                if isinstance(cursor_val, int):
                    cursors[field_name] = cursor_val
        passed = options.get("initial_cursors")
        if passed:
            cursors.update(passed)
        return cursors

    @classmethod
    def normalize_batches(
        cls,
        surface_batches: Batches | None,
        options: dict,
    ) -> list[tuple[str, Iterable]]:
        if surface_batches is not None:
            if isinstance(surface_batches, dict):
                return list(surface_batches.items())
            return list(surface_batches)

        ordered: list[tuple[str, Iterable]] = []
        for surface, key in _BATCH_KEYS:
            batch = options.get(key, ())
            if batch:
                ordered.append((surface, batch))
        return ordered

    @classmethod
    def _collect_and_bound(
        cls,
        batches: list[tuple[str, Iterable]],
        options: dict,
    ) -> tuple[list[_records.DeliveredInput], str]:
        evaluated = _CandidateClassifier.scan_batches(batches, options)
        authorized = [entry for entry in evaluated if not entry.is_filtered]
        bounded, text = _records.apply_bounds(
            authorized, options.get("max_chars", _DEFAULT_MAX_CHARS),
        )
        bounded_iter = iter(bounded)
        return [
            entry if entry.is_filtered else next(bounded_iter)
            for entry in evaluated
        ], text


def create_prompt_delivery_snapshot(
    surface_batches: Batches | None = None,
    **options,
) -> _records.PromptDeliverySnapshot:
    """Build process-local record of exact inputs delivered to a prompt."""
    return _records.PromptDeliverySnapshot(
        requirements_revision=options.get("requirements_revision"),
        **_SnapshotAssembler.build(surface_batches, options),
    )


def create_issue_prompt_delivery(
    issue: IssueText, revision: str, **options,
) -> _records.IssuePromptDelivery:
    """Build the record of a prompt over one issue read, with that read's text and requirements revision."""
    return _records.IssuePromptDelivery(
        issue_text=issue, requirements_revision=revision, **_SnapshotAssembler.build(None, options),
    )


classify_review_trust = _CandidateClassifier.classify_review
human_replies = _CandidateClassifier.human_replies
