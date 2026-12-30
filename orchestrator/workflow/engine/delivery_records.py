# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The record of the inputs a developer prompt's settlement is decided on, and the character bound that cut them.

A `PromptDeliverySnapshot` names the issue-thread, PR-conversation,
inline-review, and review-summary inputs tracked for that settlement, each under
its own surface so namespaces and provenance stay distinct, with the status
the prompt left it in (`delivery_fields`). Its text can also quote context that
settles nothing and has no entry, as a re-grounding conversation does
(`prompt_context.IssueRequirements.conversation`). `IssuePromptDelivery` adds the
frozen issue text that read rendered and fingerprinted. `apply_bounds` is the
excerpt bound itself: it keeps the tail of the inputs' rendered text, so what
it leaves out is the head of what it was given.

The records carry no rule about who may enter a prompt, which is
`prompt_delivery`'s, or about what a delivery moves, which is in
`docs/state-machine.md#pinned-state` ("Pinned state", under its in-review
watermarks).
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

from orchestrator.workflow.engine import delivery_fields as _fields

if TYPE_CHECKING:
    from orchestrator.workflow.engine.prompt_inputs import IssueText

_SECTION_SEP = "\n\n"
_ATTR_BODY = "body"


@dataclass(frozen=True)
class DeliveredInput:
    """A single input evaluated for inclusion in a developer prompt."""

    surface: str
    id: int
    author: str
    body: str = ""
    created_at: datetime | None = None
    status: str = _fields.STATUS_DELIVERED
    filter_reason: str | None = None
    rendered_line: str = ""

    @property
    def is_delivered(self) -> bool:
        """Whether this input was fully delivered into the prompt."""
        return self.status == _fields.STATUS_DELIVERED

    @property
    def is_omitted(self) -> bool:
        """Whether this input was omitted by excerpt bounds or selection."""
        return self.status == _fields.STATUS_OMITTED

    @property
    def is_partially_omitted(self) -> bool:
        """Whether this input was partially truncated by character bounds."""
        return self.status == _fields.STATUS_PARTIALLY_OMITTED

    @property
    def is_filtered(self) -> bool:
        """Whether this input was rejected: by trust, by marker, or as the pinned state comment."""
        return self.status == _fields.STATUS_FILTERED

    def with_status(self, new_status: str) -> DeliveredInput:
        """Return a copy of this input with an updated status."""
        return DeliveredInput(
            surface=self.surface,
            id=self.id,
            author=self.author,
            body=self.body,
            created_at=self.created_at,
            status=new_status,
            filter_reason=self.filter_reason,
            rendered_line=self.rendered_line,
        )

    def bound_status(self, start_off: int, end_off: int, cutoff: int) -> str:
        """Determine delivery status from character span relative to cutoff."""
        if start_off >= cutoff:
            return _fields.STATUS_DELIVERED
        if end_off <= cutoff:
            return _fields.STATUS_OMITTED
        return _fields.STATUS_PARTIALLY_OMITTED

    @classmethod
    def render_line(cls, surface: str, raw_entry: object, author: str) -> str:
        """Render one comment or review summary into its prompt line."""
        body_text = getattr(raw_entry, _ATTR_BODY, "") or ""
        if surface == _fields.SURFACE_PR_CONVERSATION:
            return f"@{author} (PR comment): {body_text}"
        if surface == _fields.SURFACE_INLINE_REVIEW:
            return f"@{author} (review comment): {body_text}"
        if surface == _fields.SURFACE_REVIEW_SUMMARY:
            state_tag = getattr(raw_entry, "state", "")
            suffix = f" (review {state_tag})" if state_tag else " (review)"
            return f"@{author}{suffix}: {body_text}"
        return f"@{author}: {body_text}"


@dataclass(frozen=True)
class PromptDeliverySnapshot:
    """Process-local record of the inputs a prompt's settlement is decided on, beside the text it quotes.

    `known_through` is the bound the reads it was built from give a watermark
    over the shared IssueComment id space (`thread_delivery.known_through_both`), for
    a record taken in two reads of it; None bounds nothing.
    """

    entries: tuple[DeliveredInput, ...]
    requirements_revision: str | None = None
    rendered_text: str = ""
    tracked_repos_text: str = ""
    issue_watermark_field: str | None = None
    initial_cursors: dict[str, int] = field(default_factory=dict)
    known_through: int | None = None

    def surface_provenance(self, surface: str) -> tuple[DeliveredInput, ...]:
        """Return all evaluated inputs that originated on `surface`."""
        return tuple(
            entry for entry in self.entries if entry.surface == surface
        )

    def delivered_inputs(
        self, surface: str | None = None,
    ) -> tuple[DeliveredInput, ...]:
        """Return inputs that were fully delivered, optionally by surface."""
        return tuple(
            entry for entry in self.entries
            if entry.is_delivered and (
                surface is None or entry.surface == surface
            )
        )

    def bounded_excerpt_omissions(
        self, surface: str | None = None,
    ) -> tuple[DeliveredInput, ...]:
        """Return inputs the prompt left out whole or in part, by the excerpt bound or as unseen."""
        return tuple(
            entry for entry in self.entries
            if (entry.is_omitted or entry.is_partially_omitted)
            and (surface is None or entry.surface == surface)
        )

    def filtering_decisions(
        self, surface: str | None = None,
    ) -> tuple[DeliveredInput, ...]:
        """Return inputs excluded by trust, by marker, or as the pinned state comment."""
        return tuple(
            entry for entry in self.entries
            if entry.is_filtered and (
                surface is None or entry.surface == surface
            )
        )


@dataclass(frozen=True, kw_only=True)
class IssuePromptDelivery(PromptDeliverySnapshot):
    """A delivery with the issue text used to render and fingerprint its prompt."""

    issue_text: IssueText
    requirements_revision: str = field()


def apply_bounds(
    authorized: list[DeliveredInput],
    max_chars: int | None,
) -> tuple[list[DeliveredInput], str]:
    """Cut the authorized inputs to the last `max_chars` of their rendered text, in the order given.

    Answers each input with the status the cut left it in, and the text the
    prompt quotes. None bounds nothing; 0 omits every input.
    """
    if max_chars is not None and max_chars < 0:
        raise ValueError("max_chars must be non-negative")
    if not authorized:
        return [], ""
    if max_chars == 0:
        return [
            entry.with_status(_fields.STATUS_OMITTED) for entry in authorized
        ], ""
    full_text = _SECTION_SEP.join(
        entry.rendered_line for entry in authorized
    )
    if max_chars is None or len(full_text) <= max_chars:
        return authorized, full_text
    cutoff = len(full_text) - max_chars
    sliced = _slice_authorized(authorized, cutoff)
    return sliced, full_text[-max_chars:]


def _slice_authorized(
    authorized: Iterable[DeliveredInput],
    cutoff: int,
) -> list[DeliveredInput]:
    sliced: list[DeliveredInput] = []
    curr = 0
    for entry in authorized:
        line_len = len(entry.rendered_line)
        status = entry.bound_status(curr, curr + line_len, cutoff)
        sliced.append(entry.with_status(status))
        curr += line_len + len(_SECTION_SEP)
    return sliced
