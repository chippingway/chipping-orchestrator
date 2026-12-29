# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The records one request-usage collection is made of: observations, markers, and aggregate checkpoints.

What each serialized field holds is in the "What an observation carries" paragraphs behind
`docs/observability.md#usage-parser-orchestratorobservabilityusage`.

Everything here is a counter or a short piece of correlation metadata an adapter has already bounded: no prompt,
response or tool text, reasoning text, or unrestricted source dictionary enters a record.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from orchestrator.observability.usage import protocol
from orchestrator.observability.usage.request_normalization import NormalizedUsage

# Identity kinds: what kind of name a request's key is.
CONVERSATION_STEP = "conversation-step"
PROCESS_STEP = "process-step"
API_MESSAGE = "api-message"
API_REQUEST = "api-request"
HANDBACK_CALL = "handback-call"
SOURCE_POSITION = "source-position"
NATIVE_POSITION = "native-position"

# Scopes: how much one observation or checkpoint covers.
REQUEST_SCOPE = "request"
OUTPUT_SCOPE = "request-output"
CONVERSATION_SCOPE = "conversation"
LEAD_THREAD_SCOPE = "lead-thread"
MODEL_SCOPE = "model"

FINAL = "final"
PROVISIONAL = "provisional"

# Where a model attribution came from.
STREAM_MODEL = "stream"
CONFIGURED_FALLBACK = "configured-fallback"
UNESTABLISHED = "unestablished"
UNAVAILABLE = "unavailable"

# Marker kinds: the boundaries an adapter records where its stream prints one -- a model change, and a context
# compaction or reset -- and never infers where it does not.
MODEL_CHANGE = "model-change"
COMPACTION = "compaction"
RESET = "reset"
CONVERSATION_ID = "conversation_id"
POSITION = "position"
RAW = "raw"
MODEL = "model"
KIND = "kind"
SCOPE = "scope"
PARENT_TOOL_USE_ID = "parent_tool_use_id"
# What two frames of one request can name apart, `KIND` and `MODEL` beside them: the branch it is on, and the session.
BRANCH = "branch"
SESSION = "session"

# The branch a request or marker is on, as its collector keys it: empty for the lead thread, and otherwise whatever
# tells that collection's other branches apart -- a subagent call or agent, a conversation, or a child turn. A record
# whose branch nothing the stream named establishes holds None in its place.
BranchKey = tuple[str | None, ...]
LEAD_THREAD: BranchKey = ()
# What a marker was read from: the line of a frame or request, the agent it named, and the session it is in -- each an
# empty string where its collector refused the one named, as `one_name` reads it.
MarkerRead = tuple[int, str | None, str | None]


def one_name(earlier: str | None, later: str | None) -> bool:
    """Whether two names -- two agents, or two sessions -- can be one: either names none, or both one a collector kept.

    An empty name stands for one a collector refused, which is never one it kept, and two refused cannot be told apart,
    so are never taken for one.
    """
    if earlier is None or later is None:
        return True
    return bool(earlier) and earlier == later


def compact(fields: Mapping[str, Any]) -> dict[str, Any]:
    """The fields that hold something: a field the stream did not give is absent rather than null."""
    return {name: field_value for name, field_value in fields.items() if field_value is not None}


@dataclass(frozen=True)
class RequestIdentity:
    """Who one request is: a stable key, what kind of key it is, and the identities its collector kept for it."""

    key: str
    kind: str
    conversation_id: str | None = None
    session_id: str | None = None
    turn_id: str | None = None
    message_id: str | None = None
    step_index: int | None = None
    parent_conversation_id: str | None = None
    parent_step_index: int | None = None
    subagent_type: str | None = None
    request_id: str | None = None
    agent_id: str | None = None
    parent_tool_use_id: str | None = None
    parent_turn_id: str | None = None
    trajectory_turn: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return compact({
            "id": self.key,
            "id_kind": self.kind,
            CONVERSATION_ID: self.conversation_id,
            "session_id": self.session_id,
            "turn_id": self.turn_id,
            "message_id": self.message_id,
            "request_id": self.request_id,
            "step_index": self.step_index,
            "parent_conversation_id": self.parent_conversation_id,
            "parent_step_index": self.parent_step_index,
            PARENT_TOOL_USE_ID: self.parent_tool_use_id,
            "parent_turn_id": self.parent_turn_id,
            "agent_id": self.agent_id,
            "subagent_type": self.subagent_type,
            "trajectory_turn": self.trajectory_turn,
        })


@dataclass(frozen=True)
class RequestAttribution:
    """The model one request ran on, how that was established, and what the stream said about its context and CLI."""

    model: str | None
    model_source: str
    context_capacity: int | None = None
    source_version: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return compact({
            MODEL: self.model,
            "model_source": self.model_source,
            "context_capacity": self.context_capacity,
            "source_version": self.source_version,
        })


@dataclass(frozen=True)
class RequestObservation:
    """One request the stream settled usage for.

    `branch` keys the branch `branch_order` counts on -- `LEAD_THREAD` for the lead thread, None where no branch is
    established -- `kinded` says the source names each request's kind, so a `source_kind` of None is unknown rather
    than its only kind, and `disputed` names what two of its frames named apart -- `BRANCH`, `SESSION`, `KIND`, or
    `MODEL` -- so that it is established as neither, though it keeps the first one it kept; a request of two sessions is
    on no established branch, and `MODEL` also names a model attributed to a request from a process whose session it
    is not in, or whose own model was refused. `agent` is the subagent's agent its
    frames named, an empty string where they named only ones its collector refused, so two requests naming two agents,
    or two refused ones, never share a branch; `session_refused` says it is in a session its collector refused -- its
    frames named only such sessions, or named none where the process's session is one it refused -- so its `session` is
    none it kept, whatever
    session its identity falls back to; and `own_session` says it can be in its process's own session, one whose frames
    named a session the process's cannot be (`one_name`) being no request of that process's lead thread. None of the six
    is serialized, and the `*_established` properties read each of the first three together with the field it
    qualifies.
    """

    identity: RequestIdentity
    position: int
    branch_order: int
    attribution: RequestAttribution
    usage: NormalizedUsage
    raw: Mapping[str, int]
    status: str
    settlement: str
    scope: str = REQUEST_SCOPE
    source_kind: str | None = None
    source_timestamp: str | None = None
    source_duration_s: float | None = None
    source_flags: Mapping[str, bool] | None = None
    branch: BranchKey | None = LEAD_THREAD
    kinded: bool = False
    disputed: frozenset[str] = frozenset()
    agent: str | None = None
    session_refused: bool = False
    own_session: bool = True

    @property
    def session(self) -> str | None:
        """The session it is in, as `one_name` reads it: an empty string where its collector refused it."""
        return "" if self.session_refused else self.identity.session_id

    @property
    def branch_established(self) -> bool:
        """Whether its branch is established: one its stream named, and no two of its frames named two, or two
        sessions."""
        return self.branch is not None and self.disputed.isdisjoint((BRANCH, SESSION))

    def shares_branch(self, other: RequestObservation) -> bool:
        """Whether the two are established on one branch: both placed on it, in no two sessions, their agents able to be
        one.
        """
        placed = self.branch_established and other.branch_established
        sessions = one_name(self.session, other.session)
        together = placed and sessions and self.branch == other.branch
        return together and one_name(self.agent, other.agent)

    @property
    def kind_established(self) -> bool:
        """Whether its kind is established: named where its source names kinds, and no two of its frames named two."""
        named = self.source_kind is not None or not self.kinded
        return named and KIND not in self.disputed

    @property
    def model_established(self) -> bool:
        """Whether its model is established: one attributed other than the `unknown` placeholder, and `MODEL` not
        `disputed`."""
        attributed = self.attribution.model not in {None, protocol.UNKNOWN}
        return attributed and MODEL not in self.disputed

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.identity.to_dict(),
            POSITION: self.position,
            "branch_order": self.branch_order,
            **compact({
                "source_kind": self.source_kind,
                "source_timestamp": self.source_timestamp,
                "source_duration_s": self.source_duration_s,
                "source_flags": dict(self.source_flags) if self.source_flags else None,
            }),
            **self.attribution.to_dict(),
            SCOPE: self.scope,
            "status": self.status,
            "settlement": self.settlement,
            RAW: dict(self.raw),
            **self.usage.to_dict(),
        }


@dataclass(frozen=True)
class RequestMarker:
    """An explicit boundary the stream printed, at the line it printed it; never a request.

    `conversation_id` names the conversation it bounds, and `parent_tool_use_id` the subagent call, or `turn_id` and
    `parent_turn_id` the child turn, whose branch it bounds where that is not the lead thread. `branch` keys that
    branch as its collector keys the requests on it -- None where no branch is established -- and `read`, which the
    Claude collector alone fills, names what it was read from, each by its line, the agent it named, and its session: a
    compaction's own frame, or a model change's own request and the one whose model it changes from.
    Neither is serialized.
    """

    kind: str
    position: int
    conversation_id: str | None = None
    model: str | None = None
    previous_model: str | None = None
    parent_tool_use_id: str | None = None
    turn_id: str | None = None
    parent_turn_id: str | None = None
    branch: BranchKey | None = LEAD_THREAD
    read: tuple[MarkerRead, ...] = ()

    def bounds(self, observation: RequestObservation) -> bool:
        """Whether the marker can bound `observation`: each frame or request it was read from is that one, or names an
        agent and a session that one's can be (`one_name`), so a request never sets itself apart from itself, even by an
        agent it refused."""
        session_id = observation.session
        for position, agent, session in self.read:
            apart = not (one_name(agent, observation.agent) and one_name(session, session_id))
            if apart and position != observation.position:
                return False
        return True

    def to_dict(self) -> dict[str, Any]:
        return compact({
            KIND: self.kind,
            POSITION: self.position,
            CONVERSATION_ID: self.conversation_id,
            PARENT_TOOL_USE_ID: self.parent_tool_use_id,
            "turn_id": self.turn_id,
            "parent_turn_id": self.parent_turn_id,
            MODEL: self.model,
            "previous_model": self.previous_model,
        })


@dataclass(frozen=True)
class UsageCheckpoint:
    """Aggregate usage the stream reported over a wider scope than one request; never a request itself.

    `evidence` names each allowlisted counter the stream reported as no usable count, or the total's own arithmetic
    contradicts, beside the state it is in, so a counter reported as no count is never read as one it left out. `model`
    names the model a per-model total covers.
    """

    kind: str
    scope: str
    position: int
    raw: Mapping[str, int]
    conversation_id: str | None = None
    source_status: str | None = None
    turns: int | None = None
    evidence: Mapping[str, str] | None = None
    model: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return compact({
            KIND: self.kind,
            SCOPE: self.scope,
            POSITION: self.position,
            CONVERSATION_ID: self.conversation_id,
            MODEL: self.model,
            "source_status": self.source_status,
            "turns": self.turns,
            RAW: dict(self.raw),
            "evidence": dict(self.evidence) if self.evidence else None,
        })
