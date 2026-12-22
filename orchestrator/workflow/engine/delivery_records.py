# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The record of exactly which inputs entered a developer prompt, and the character bound that cut it.

A `PromptDeliverySnapshot` names every issue-thread, PR-conversation,
inline-review, and review-summary input a prompt was built from, each under
its own surface so namespaces and provenance stay distinct, with the status
the prompt left it in: delivered whole, cut part-way or dropped by the excerpt
bound, or filtered. `IssuePromptDelivery` adds the frozen issue text that
read rendered and fingerprinted. `apply_bounds` is the excerpt bound itself:
it keeps the tail of the inputs' rendered text, so what a prompt left out is
always the head of what it read.

The records carry no rule about who may enter a prompt and no rule about what
a delivery moves. Classification (`prompt_delivery`) and settlement
(`delivery_settlement`) each import these records; this module imports
neither `orchestrator.github.comments` nor `PinnedState`, and the issue text
it carries is named for type checking alone.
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
        """Whether this input was rejected by trust or marker checks."""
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
    """Process-local record of exact inputs delivered to a developer prompt.

    `known_through` is the newest IssueComment id the reads it was built from
    prove complete beneath, for a record taken in two reads of that id space;
    None bounds nothing.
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

    def per_surface_projections(self) -> dict[str, tuple[DeliveredInput, ...]]:
        """Project evaluated inputs grouped by their originating surface."""
        surfaces = {entry.surface for entry in self.entries}
        return {
            surface: self.surface_provenance(surface)
            for surface in surfaces
        }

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
        """Return inputs omitted or partially omitted by excerpt limits."""
        return tuple(
            entry for entry in self.entries
            if (entry.is_omitted or entry.is_partially_omitted)
            and (surface is None or entry.surface == surface)
        )

    def filtering_decisions(
        self, surface: str | None = None,
    ) -> tuple[DeliveredInput, ...]:
        """Return inputs excluded by trust, marker, or ownership filtering."""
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
    """Cut the authorized inputs to the newest `max_chars` of their rendered text.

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
