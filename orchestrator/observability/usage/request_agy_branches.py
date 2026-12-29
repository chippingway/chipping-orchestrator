# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which Antigravity conversation one step belongs to, and the model it is established to have run on.

How a stream places a frame naming no conversation, which model a conversation runs on, and what leaves either unknown
are in the "Request usage observations" section behind
`docs/observability.md#usage-parser-orchestratorobservabilityusage`.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import astuple, dataclass, field
from typing import Any

from orchestrator.observability.usage import (
    agy_events,
    protocol,
    request_coverage as coverage,
    request_models,
)
from orchestrator.observability.usage.request_agy_steps import UNKEPT_MODEL, StepFold
from orchestrator.observability.usage.request_scan import CollectionLimits, EventScan, Metadata

CONVERSATION_ID = request_models.CONVERSATION_ID
_SUBAGENTS = "subagents"
# The events naming their conversation inside their envelope rather than beside it.
_NAMED_INSIDE = frozenset((agy_events.STEP_UPDATE, agy_events.RESULT_EVENT))
# The step a subagent was spawned from: its conversation, and its index where the frame named one.
ParentKey = tuple[str | None, int | None]


def _named(raw: Any) -> bool:
    """Whether a field names anything at all -- kept or refused -- rather than nothing."""
    return raw is not None and raw != ""


def _model(metadata: Metadata, init: dict[str, Any] | None) -> str | None:
    """The model one `init` names: as kept, `UNKEPT_MODEL` where this collection refused it, and None where none.

    `init` is the event's envelope, None where that is no object: any model it named went unread, which is a model
    refused like any other.
    """
    if init is None:
        return UNKEPT_MODEL
    raw = init.get(protocol.MODEL)
    kept = metadata.text(raw)
    if kept is None and _named(raw):
        return UNKEPT_MODEL
    return kept


def _differ(earlier: Any, now: Any) -> bool:
    """Whether two reports of one field both name a value, and different ones."""
    return None not in {earlier, now} and earlier != now


@dataclass(frozen=True)
class Child:
    """A subagent conversation one step spawned, and the step it was spawned from."""

    parent_conversation_id: str | None
    parent_step_index: int | None
    subagent_type: str | None

    def merged(self, later: Child) -> Child:
        """This child with what a later frame adds: any parent identity or subagent type no earlier frame named."""
        pairs = zip(astuple(self), astuple(later), strict=True)
        kept = [now if earlier is None else earlier for earlier, now in pairs]
        return Child(*kept)

    def contradicts(self, later: Child) -> bool:
        """Whether a later frame names this child's parent conversation, parent step, or type differently."""
        pairs = zip(astuple(self), astuple(later), strict=True)
        return any(_differ(earlier, now) for earlier, now in pairs)


@dataclass
class Census:
    """Which conversations a stream names, read before any of its steps is folded.

    It keeps each name, and each subagent conversation any `subagent_info` names, within a bound, and whether a name
    outside one was refused -- too long to keep, no string at all, past the bound, on a line the scan left unread, or
    inside an envelope
    that is no object -- or a subagent spawn followed, so it costs no more than the bound however many conversations a
    stream names, and a stream with a name so refused is never taken to name only the ones it kept.
    """

    limit: int
    bound: int
    names: set[str] = field(default_factory=set)
    children: set[str] = field(default_factory=set)
    refused: bool = False
    spawned: bool = False

    @classmethod
    def taken(cls, scan: EventScan) -> Census:
        """The census of every event `scan` kept; any line it recorded a gap for could have named any conversation."""
        census = cls(scan.limits.metadata_chars, scan.limits.branches + 1)
        census.refused = bool(scan.gaps)
        for _, event in scan.events:
            census.read(event)
        return census

    @property
    def unplaced(self) -> bool:
        """Whether a frame naming no conversation could belong to more than one."""
        return self.refused or self.spawned or len(self.names) > 1

    @property
    def settled(self) -> str | None:
        """The one conversation the stream names besides the subagents' it kept, where there is exactly one and no name
        was refused."""
        candidates = self.names - self.children
        if self.refused or len(candidates) != 1:
            return None
        return next(iter(candidates))

    def placed(self, named: str | None) -> tuple[str | None, bool]:
        """The conversation a frame or `init` belongs to, and whether that is established.

        `named` is the conversation it names as this collection keeps it. One naming none, or one whose name was
        refused, belongs to none established where `unplaced`; else to the stream's one conversation, or its unnamed
        process conversation where the stream names none.
        """
        if named is not None:
            return named, True
        if self.unplaced:
            return None, False
        return next(iter(self.names), None), True

    def read(self, event: dict[str, Any]) -> None:
        """Note the conversations one event names, wherever the fold reads them from.

        An `init` names its own beside its envelope, whatever the envelope holds. An event whose discriminator is no
        string, or a frame or `result` whose envelope is no object, could have named any, so it counts as a refusal.
        """
        name = event.get(agy_events.EVENT)
        if name == agy_events.INIT:
            self._name(event.get(CONVERSATION_ID))
            return
        if not isinstance(name, str):
            self.refused = self.refused or name is not None
            return
        if name not in _NAMED_INSIDE:
            return
        envelope = agy_events.payload(event, name)
        if envelope is None:
            self.refused = True
            return
        self._name(envelope.get(CONVERSATION_ID))
        if name == agy_events.STEP_UPDATE:
            self._spawn(envelope.get(agy_events.SUBAGENT_INFO))

    def _name(self, raw: Any) -> None:
        if not _named(raw):
            return
        # A name too long to keep, no string at all, or one past the bound cannot be compared with the rest.
        if not isinstance(raw, str) or len(raw) > self.limit:
            self.refused = True
            return
        if raw in self.names or len(self.names) < self.bound:
            self.names.add(raw)
        else:
            self.refused = True

    def _spawn(self, subagent_info: Any) -> None:
        """Note a spawn, and each subagent conversation it names within the bound."""
        if subagent_info is None:
            return
        self.spawned = True
        subagents = subagent_info.get(_SUBAGENTS) if isinstance(subagent_info, dict) else None
        for subagent in subagents if isinstance(subagents, list) else ():
            named = subagent.get(CONVERSATION_ID) if isinstance(subagent, dict) else None
            kept = isinstance(named, str) and len(named) <= self.limit
            if kept and len(self.children) < self.bound:
                self.children.add(named)


def _note(parents: set[ParentKey], parent: ParentKey, limits: CollectionLimits, gaps: Counter[str]) -> None:
    """Note the spawning step `parent` once in `parents`, or count it a correlation-limit gap where there is no room.

    A spawning step repeats its `subagent_info` on every frame, and the table is what counts it once however often the
    stream repeats it, so it holds no more steps than a collection tracks. A step it has no room for cannot be told
    from one already refused, so every call naming it is a gap of its own.
    """
    if parent in parents or len(parents) < limits.tracked_steps:
        parents.add(parent)
    else:
        gaps[coverage.CORRELATION_LIMIT] += 1


@dataclass
class Branches:
    """The process's own conversation, each conversation's model, the subagents its steps spawned, and the markers.

    The subagents a step could not name or correlate are kept as the steps that spawned them (`_note`). The models are
    kept by the conversation whose `init` named them, a refused one as `UNKEPT_MODEL`.
    """

    limits: CollectionLimits
    metadata: Metadata
    census: Census
    process_conversation: str | None = None
    process_seen: bool = False
    process_refused: bool = False
    models: dict[str | None, str] = field(default_factory=dict)
    markers: list[request_models.RequestMarker] = field(default_factory=list)
    children: dict[str, Child] = field(default_factory=dict)
    unidentified: set[ParentKey] = field(default_factory=set)
    unbranched: set[ParentKey] = field(default_factory=set)
    gaps: Counter[str] = field(default_factory=Counter)

    def read_init(
        self,
        position: int,
        event: dict[str, Any],
        init: dict[str, Any] | None,
    ) -> None:
        """Read one `init`: the conversation it names, and the model that conversation runs on from here on."""
        conversation, placed = self._init_conversation(event.get(CONVERSATION_ID))
        if not placed:
            self.gaps[coverage.CONVERSATION_AMBIGUOUS] += 1
            return
        model = _model(self.metadata, init)
        if model is None:
            return
        previous = self.models.get(conversation)
        # The process's own conversation always has room: its steps alone fall back to the configured model where no
        # model is kept for them, so one the stream did name for it is never dropped for want of space.
        room = (
            conversation == self.process_conversation
            or len(self.models) <= self.limits.branches
        )
        if previous is None and not room:
            self.gaps[coverage.CORRELATION_LIMIT] += 1
            return
        self.models[conversation] = model
        # A change is one between two models this collection kept: none is known to or from a refused one.
        if UNKEPT_MODEL in {previous, model} or previous in {None, model}:
            return
        if len(self.markers) >= self.limits.markers:
            self.gaps[coverage.CORRELATION_LIMIT] += 1
            return
        self.markers.append(
            request_models.RequestMarker(request_models.MODEL_CHANGE, position, conversation, model, previous),
        )

    @property
    def unsettled(self) -> bool:
        """Whether a process no `init` named a conversation for goes unestablished in a stream naming ones it could be.

        Every conversation the stream names counts -- in an `init`, a step, or a `result` -- so a stream naming two or
        more besides its subagents, or one with a name the census refused, leaves it unnamed.
        """
        if self.process_conversation is not None or self.process_refused:
            return False
        return self.census.refused or bool(self.census.names - self.census.children)

    def read_subagents(self, parent: ParentKey, subagent_info: Any) -> None:
        """Record each subagent conversation a step's `subagent_info` names; an unnamed one is a gap.

        `parent` is the spawning step's conversation and index -- no index where the frame named none, since the
        children it announces are no less the stream's for it.
        """
        subagents = subagent_info.get(_SUBAGENTS) if isinstance(subagent_info, dict) else None
        if not isinstance(subagents, list) or not subagents:
            _note(self.unidentified, parent, self.limits, self.gaps)
            return
        for subagent in subagents:
            self._read_child(parent, subagent)

    def attribution(self, step: StepFold, fallback_model: str | None) -> request_models.RequestAttribution:
        foreign = self.foreign(step.key[0])
        model = step.own_model if foreign or step.own_model is not None else step.process_model
        if model == UNKEPT_MODEL or (model is None and foreign):
            return request_models.RequestAttribution(None, request_models.UNESTABLISHED)
        if model is not None:
            return request_models.RequestAttribution(model, request_models.STREAM_MODEL)
        fallback = self.metadata.text(fallback_model)
        if fallback is not None:
            return request_models.RequestAttribution(fallback, request_models.CONFIGURED_FALLBACK)
        return request_models.RequestAttribution(None, request_models.UNAVAILABLE)

    def foreign(self, conversation: str | None) -> bool:
        """Whether a step may belong to a conversation other than the process's own."""
        if conversation is None:
            return self.census.unplaced
        return conversation in self.children or conversation != self.process_conversation

    def _init_conversation(self, raw: Any) -> tuple[str | None, bool]:
        """The conversation one `init` belongs to, and whether that is established.

        The first `init` is the process's own, whichever conversation it names or fails to: one naming none keeps the
        conversation the census settled, and one whose name was refused leaves the process's conversation unknown.
        """
        named = self.metadata.text(raw)
        if self.process_seen:
            return self.census.placed(named)
        self.process_seen = True
        self.process_refused = named is None and _named(raw)
        if named is not None or self.process_refused:
            self.process_conversation = named
        return self.process_conversation, True

    def _read_child(self, parent: ParentKey, subagent: Any) -> None:
        named = subagent if isinstance(subagent, dict) else {}
        conversation = self.metadata.text(named.get(CONVERSATION_ID))
        if conversation is None:
            _note(self.unidentified, parent, self.limits, self.gaps)
        elif conversation not in self.children and len(self.children) >= self.limits.branches:
            _note(self.unbranched, parent, self.limits, self.gaps)
        else:
            subagent_type = self.metadata.text(named.get("type_name"))
            spawned = Child(*parent, subagent_type)
            known = self.children.setdefault(conversation, spawned)
            self.children[conversation] = known.merged(spawned)
            self.gaps[coverage.SUBAGENT_ATTRIBUTION_CONFLICTING] += known.contradicts(spawned)
