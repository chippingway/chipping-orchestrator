# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One bounded pass over a Claude process's stream: the requests and process reports in the frames the scan kept.

The trajectory's turn numbering and settlement are read off its own builder (`TurnFeed`) rather than re-derived. What
names a request, joins two names, or leaves a frame settling nothing, and the bounds correlation is held to, are in the
"Request usage observations" section behind
`docs/observability.md#usage-parser-orchestratorobservabilityusage`.
"""

from __future__ import annotations

from collections import Counter, deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from orchestrator.observability.usage import (
    claude_requests,
    claude_rows,
    protocol,
    request_coverage as coverage,
    request_models,
    request_scan,
    trajectory_claude_stream,
    trajectory_claude_turns,
)
from orchestrator.observability.usage.model_names import CLAUDE_MODEL_PATHS, nonempty_string
from orchestrator.observability.usage.request_claude_counters import malformed_usage, usage_readings
from orchestrator.observability.usage.request_claude_messages import Names, RequestFold, handback_names, place_call
from orchestrator.observability.usage.request_claude_reports import SESSION_PATHS, Process

TURN = "turn"
HANDBACK = "handback"
LINE = "line"
_EVENT = "event"
_AGENT_ID = "agentId"
_FRAME_AGENT_ID = "agent_id"
_AGENT_PATHS = ((_FRAME_AGENT_ID,),)
_API_MESSAGE_ID = "api_message_id"
_REQUEST_ID = "request_id"
_TIMESTAMP = "timestamp"
_STREAM_EVENT = "stream_event"
_MESSAGE_START = "message_start"
_MESSAGE_DELTA = "message_delta"
# The stream events that carry a message's usage; any other is read for none, but names its message as any frame does.
_USAGE_EVENTS = (_MESSAGE_START, _MESSAGE_DELTA)
_ENVELOPES = frozenset(("system", protocol.ASSISTANT, "user", _STREAM_EVENT, protocol.RESULT_KEY))
# What a frame naming its message by two different ids names it by: no one message.
_TWO_MESSAGES = object()

RequestKey = tuple[str, str | int]
SettledRows = dict[str, claude_requests.ClaudeUsageRow]
# What reads one frame of an envelope: the line it was printed on, and the frame.
FrameReader = Callable[[int, dict[str, Any]], None]


def _envelope(event: dict[str, Any], gaps: Counter[str]) -> str | None:
    """The Claude envelope an event is, None for one that is no Claude frame.

    An event naming no discriminator, or one that is no string, could have been any envelope, so it is a gap; one
    naming another envelope is simply no Claude frame.
    """
    kind = event.get(protocol.TYPE)
    if isinstance(kind, str):
        return kind if kind in _ENVELOPES else None
    gaps[coverage.MALFORMED_ENVELOPES] += 1
    return None


def _named_message(
    event: dict[str, Any],
    message: dict[str, Any],
) -> Any:
    """The id one message frame names its message by, as it gave it; `_TWO_MESSAGES` where it names two.

    An `assistant` frame's message and a `message_start`'s carry the message's own id, and a stream event's wrapper
    names it as `api_message_id`; any other stream event is its own message, which carries no id. Where both name one,
    they have to agree.
    """
    wrapper = event.get(_API_MESSAGE_ID)
    nested = message.get(protocol.ID)
    if message is event.get(_EVENT) or not nested:
        return wrapper
    if not wrapper or wrapper == nested:
        return nested
    return _TWO_MESSAGES


def _message_key(
    event: dict[str, Any],
    message: dict[str, Any],
    position: int,
    kind: Any,
    gaps: Counter[str],
) -> RequestKey | None:
    """The request a stream event folds into, None for one it folds into none.

    A stream event naming its message by two different ids folds into neither, an `identity-conflicting` gap, and one
    past a message's start naming neither a message nor an API request settles nothing, an `unindexed-frames` gap
    where it carries usage.
    """
    named = _named_message(event, message)
    if named is _TWO_MESSAGES:
        gaps[coverage.IDENTITY_CONFLICTING] += 1
        return None
    # Keyed as an `assistant` frame is where it names no message: by the API request that produced it.
    named = nonempty_string(named) or nonempty_string(event.get(_REQUEST_ID))
    if named is not None:
        return TURN, named
    if kind == _MESSAGE_START:
        return LINE, position
    gaps[coverage.UNINDEXED_FRAMES] += message.get(protocol.USAGE) is not None
    return None


def _message_names(
    metadata: request_scan.Metadata,
    event: dict[str, Any],
    message: dict[str, Any],
) -> Names:
    """What one message frame names: a stream event names its message on its wrapper, as `api_message_id`.

    Its model is read where the run parsers read a Claude frame's (`CLAUDE_MODEL_PATHS`), and a model, agent, or session
    this collection refused reads as `Metadata.first_text` says.
    """
    return Names(
        message_id=metadata.text(_named_message(event, message)),
        request_id=metadata.text(event.get(_REQUEST_ID)),
        session_id=metadata.first_text(event, SESSION_PATHS),
        agent_id=metadata.first_text(event, _AGENT_PATHS),
        model=metadata.first_text(event, CLAUDE_MODEL_PATHS),
        timestamp=metadata.text(event.get(_TIMESTAMP)),
    )


@dataclass
class RequestIndex:
    """The requests held off a stream, each under the key it was first named by, and the other keys naming it.

    `paired` holds each request already found by a key besides the one it is held under.
    `ambiguous` holds each request id a contradiction found already naming a request held (`_conflicted`), which
    names none from then on. Only ids within `id_chars`, the metadata bound, join two. Which keys are kept, and how
    many, is in the section the module docstring names.
    """

    limit: int
    id_chars: int
    held: dict[RequestKey, RequestFold] = field(default_factory=dict)
    aliases: dict[RequestKey, RequestKey] = field(default_factory=dict)
    ambiguous: set[RequestKey] = field(default_factory=set)
    paired: set[RequestKey] = field(default_factory=set)
    gaps: Counter[str] = field(default_factory=Counter)

    def get(self, key: RequestKey, default: RequestFold | None = None) -> RequestFold | None:
        return self.held.get(self.aliases.get(key, key), default)

    def summable(self) -> list[RequestKey]:
        """Each request under the key a settlement is asked for it by, an empty one where it has none."""
        return [
            (HANDBACK if request.handback else TURN, request.key or "")
            for request in self.held.values()
        ]

    @property
    def room(self) -> bool:
        """Whether one more request may be held within the bound on tracked requests."""
        return len(self.held) < self.limit

    def join(self, key: RequestKey, frame: dict[str, Any]) -> RequestKey | None:
        """The key the request `key` names is held under, joined with the API request `frame` names where one.

        None where `key` is an `ambiguous` request id, which names no one request.
        """
        if key in self.ambiguous:
            return None
        request_id = nonempty_string(frame.get(_REQUEST_ID))
        if key[0] != TURN or request_id in {None, key[1]}:
            return self.aliases.get(key, key)
        # Only ids within the metadata bound join two keys: one past it is no identity this collection keeps.
        lengths = (len(request_id), len(str(key[1])))
        if max(lengths) > self.id_chars:
            return self.aliases.get(key, key)
        return self._bridged(key, (TURN, request_id))

    def _bridged(self, message_key: RequestKey, request_key: RequestKey) -> RequestKey:
        """The key one request is held under by both keys, unless the stream already named them apart."""
        by_message = self.aliases.get(message_key, message_key)
        by_request = self.aliases.get(request_key, request_key)
        settled = request_key in self.ambiguous or by_message == by_request
        if settled or self._conflicted(message_key, request_key, by_message, by_request):
            return by_message
        if by_request not in self.held:
            if self.room or by_message in self.held:
                self.aliases[request_key] = by_message
                self.paired.add(by_message)
            return by_message
        if by_message not in self.held:
            self.aliases[message_key] = by_request
            self.paired.add(by_request)
            self.held[by_request].key = str(message_key[1])
            return by_request
        return self._merged(message_key, by_message, by_request)

    def _conflicted(
        self,
        message_key: RequestKey,
        request_key: RequestKey,
        by_message: RequestKey,
        by_request: RequestKey,
    ) -> bool:
        """Whether the stream already named the two apart: the request id another message, or the message another id.

        Either request already found by its one other key was named apart from this one, whether or not its frames kept
        the id that key is. The contradiction is an `identity-conflicting` gap, and a request id already naming a
        request held names none from then on, so a frame naming it alone settles nothing rather than whichever message
        it named first.
        """
        request_fold = self.held.get(by_request)
        message_fold = self.held.get(by_message)
        apart = not self.paired.isdisjoint((by_message, by_request))
        named = request_fold.names.message_id if request_fold else None
        apart = apart or named not in {None, message_key[1]}
        named = message_fold.names.request_id if message_fold else None
        if not apart and named in {None, request_key[1]}:
            return False
        self.gaps[coverage.IDENTITY_CONFLICTING] += 1
        if request_fold is not None:
            self.ambiguous.add(request_key)
            self.aliases.pop(request_key, None)
        return True

    def _merged(self, message_key: RequestKey, by_message: RequestKey, by_request: RequestKey) -> RequestKey:
        """Fold the later-printed of two held requests into the earlier, now held under every key either was."""
        kept, gone = by_message, by_request
        if self.held[gone].position < self.held[kept].position:
            kept, gone = gone, kept
        later = self.held.pop(gone)
        if not self.held[kept].joined(later, str(message_key[1])):
            self.gaps[coverage.SUBAGENT_ATTRIBUTION_CONFLICTING] += 1
        # Neither was found by another key yet, or the two were named apart, so `gone` is the one key naming it.
        self.aliases[gone] = kept
        self.paired.add(kept)
        return kept


@dataclass
class TurnFeed:
    """The trajectory's own turn builder, fed the events the scan kept while its correlation stays within the bound.

    `whole` says whether it has stayed within it.
    """

    limit: int
    builder: trajectory_claude_turns.ClaudeTurnUsageBuilder = field(
        default_factory=trajectory_claude_turns.ClaudeTurnUsageBuilder,
    )
    whole: bool = True

    @property
    def correlated(self) -> int:
        """The most identities any of the builder's correlation maps holds."""
        settlement = self.builder.settlement
        held = (self.builder.turn_index, settlement.final_outputs, settlement.subagent_messages, settlement.handbacks)
        return max(map(len, held))

    def sums_all(self, requests: Iterable[RequestKey], settled: SettledRows) -> bool:
        """Whether the settlement sums every one of `requests`: each message among its rows, each hand-back its own."""
        summed = {(TURN, key) for key in settled}
        summed.update((HANDBACK, key) for key in self.builder.settlement.handbacks)
        return summed.issuperset(requests)

    def summed(self, model: str, settled: SettledRows) -> list[tuple[RequestKey, bool]]:
        """The requests a `modelUsage` settlement of `model` sums, each with whether it sums the request's output.

        It sums the prompt of each of the model's messages and hand-backs, and the output of each one it does not
        settle -- a message a closing report settled, and every hand-back; the open message's own output cancels out.
        """
        messages = [
            ((TURN, key), settled_row.settlement == claude_requests.SETTLED_BY_DELTA)
            for key, settled_row in settled.items()
            if settled_row.model == model
        ]
        handbacks = [
            ((HANDBACK, key), True)
            for key, handback_row in self.builder.settlement.handbacks.items()
            if handback_row.model == model
        ]
        return [*messages, *handbacks]

    def add_event(self, ordinal: int, event: dict[str, Any]) -> bool:
        """Feed one event; False for the one that takes the builder past the bound, which drops it."""
        if not self.whole:
            return True
        self.builder.add_event(ordinal, event)
        if self.correlated <= self.limit:
            return True
        self.builder = trajectory_claude_turns.ClaudeTurnUsageBuilder()
        self.whole = False
        return False


@dataclass
class StreamFold:
    """One bounded pass over a process's stream: its requests, its process reports, and the trajectory's own turns.

    `placed` is whether the frame `request` last placed named no other call than an earlier frame of its request; the
    names that frame gives are folded next, so a frame naming another call, another agent, or both is one gap.
    """

    scan: request_scan.EventScan
    process: Process
    turns: TurnFeed
    requests: RequestIndex
    envelopes: int = 0
    gaps: Counter[str] = field(default_factory=Counter)
    placed: bool = True

    @classmethod
    def read(cls, stdout: str) -> StreamFold:
        """Scan `stdout` and fold every event the scan kept, in stream order."""
        limits = request_scan.current_limits()
        metadata = request_scan.Metadata(limits.metadata_chars)
        fold = cls(
            request_scan.scan_events(stdout, limits),
            Process(limits, metadata, checkpoints=deque(maxlen=limits.checkpoints)),
            TurnFeed(limits.tracked_steps),
            RequestIndex(limits.tracked_steps, limits.metadata_chars),
        )
        for ordinal, positioned in enumerate(fold.scan.events):
            fold.feed(ordinal, *positioned)
        return fold

    def feed(self, ordinal: int, position: int, event: dict[str, Any]) -> None:
        self.gaps[coverage.CORRELATION_LIMIT] += not self.turns.add_event(ordinal, event)
        kind = _envelope(event, self.gaps)
        if kind is None:
            return
        self.envelopes += 1
        readers: dict[str, FrameReader] = {
            "system": self.process.read_system,
            protocol.RESULT_KEY: self.process.read_result,
            "user": partial(self._handback, ordinal),
            protocol.ASSISTANT: partial(self._assistant, ordinal),
            _STREAM_EVENT: self._stream_event,
        }
        readers[kind](position, event)

    def request(
        self,
        key: RequestKey,
        position: int,
        frame: dict[str, Any],
        *,
        call: Any = None,
    ) -> RequestFold | None:
        """The fold of the request `key` names, opened on its first frame within the bound on tracked requests.

        Each frame folded into a request places it, whatever its kind: a message frame by the call it names as its
        parent and by the subagent's agent it names, which makes the request the subagent's even naming no call, and a
        hand-back -- always a subagent's -- by the `call` it answers.
        """
        held = self.requests.join(key, frame)
        if held is None:
            # A frame naming a request only by an `ambiguous` id settles none.
            self.gaps[coverage.UNINDEXED_FRAMES] += 1
            return None
        request = self.requests.held.get(held)
        if request is None:
            if not self.requests.room:
                self.gaps[coverage.CORRELATION_LIMIT] += 1
                return None
            request = RequestFold(
                position,
                None if held[0] == LINE else str(held[1]),
                handback=key[0] == HANDBACK,
            )
            self.requests.held[held] = request
        raw_branch = call if request.handback else frame.get(request_models.PARENT_TOOL_USE_ID)
        # An agent named by any value is the subagent's, one this collection refused -- no string at all -- included.
        agent = frame.get(_FRAME_AGENT_ID)
        subagent = request.handback or raw_branch is not None or agent not in (None, "")
        self.placed = place_call(request, self.process.metadata, raw_branch, subagent=subagent)
        if subagent:
            self.process.launch(raw_branch)
        return request

    def absorb(
        self,
        request: RequestFold,
        event: dict[str, Any],
        message: dict[str, Any],
        *,
        closing: bool,
    ) -> None:
        """Fold one message frame's names and usage into its request, one naming another call or agent being a gap."""
        names = _message_names(self.process.metadata, event, message)
        usage = message.get(protocol.USAGE)
        self.gaps[coverage.MALFORMED_USAGE] += malformed_usage(usage)
        readings = usage_readings(usage) if isinstance(usage, dict) else {}
        absorbed = request.absorb(names, readings, closing=closing)
        self.gaps[coverage.SUBAGENT_ATTRIBUTION_CONFLICTING] += not (absorbed and self.placed)

    def _assistant(self, ordinal: int, position: int, event: dict[str, Any]) -> None:
        message = event.get(protocol.MESSAGE)
        if not isinstance(message, dict):
            self.gaps[coverage.MALFORMED_ENVELOPES] += 1
            return
        named = _named_message(event, message)
        if named is _TWO_MESSAGES:
            # A frame naming its message by two different ids folds into neither of them.
            self.gaps[coverage.IDENTITY_CONFLICTING] += 1
            return
        turn_key = trajectory_claude_stream.turn_key(ordinal, event)
        # The frame folds into the message it names, on itself or on its wrapper, as its stream events do; the
        # trajectory numbers a frame naming it on the wrapper alone by its request id or its line instead.
        key = nonempty_string(named) or turn_key
        request = self.request((TURN, key), position, event)
        if request is None:
            return
        # A request is linked to the turn its canonical key -- its message id, once one is known -- was numbered under,
        # the turn settled under it; until one of its frames is keyed so, each relinks it under its own key.
        if self.turns.whole and request.turn_key != request.key:
            request.turn_key = turn_key
            request.turn = self.turns.builder.turn_index.get(turn_key)
        self.absorb(request, event, message, closing=False)

    def _stream_event(self, position: int, event: dict[str, Any]) -> None:
        """Fold a stream event into the message its wrapper names: its usage, or only what it names."""
        inner = event.get(_EVENT)
        if not isinstance(inner, dict):
            self.gaps[coverage.MALFORMED_ENVELOPES] += 1
            return
        kind = inner.get(protocol.TYPE)
        message = inner.get(protocol.MESSAGE) if kind == _MESSAGE_START else inner
        if not isinstance(message, dict):
            self.gaps[coverage.MALFORMED_ENVELOPES] += 1
            return
        key = _message_key(event, message, position, kind, self.gaps)
        if key is None:
            return
        request = self.request(key, position, event)
        if request is None:
            return
        if kind in _USAGE_EVENTS:
            self.absorb(request, event, message, closing=kind == _MESSAGE_DELTA)
        else:
            # A content event is read for no usage, but names its message's session and timestamp as any frame does.
            self.gaps[coverage.SUBAGENT_ATTRIBUTION_CONFLICTING] += not (
                request.absorb(_message_names(self.process.metadata, event, message), {}, closing=False)
                and self.placed
            )

    def _handback(self, ordinal: int, position: int, event: dict[str, Any]) -> None:
        """Fold a subagent hand-back under the call it answers, keyed as the accounting's settlement keys it.

        One naming no `agentId` is a subagent's only where the call it answers is one the stream named a subagent for.
        """
        # A subagent's own `user` frame names the call that launched it, so a hand-back answering that call is its.
        self.process.launch(event.get(request_models.PARENT_TOOL_USE_ID))
        handback = event.get("tool_use_result")
        if not isinstance(handback, dict):
            return
        call = claude_rows.claude_tool_result_id(event)
        if not handback.get(_AGENT_ID) and call not in self.process.launched:
            return
        usage = handback.get(protocol.USAGE)
        self.gaps[coverage.MALFORMED_USAGE] += malformed_usage(usage)
        if not isinstance(usage, dict):
            return
        key = (HANDBACK, call or str(ordinal))
        request = self.request(key, position, event, call=call)
        if request is None:
            return
        self.gaps[coverage.SUBAGENT_ATTRIBUTION_CONFLICTING] += not (
            request.absorb(
                handback_names(self.process.metadata, event, handback),
                usage_readings(usage),
                closing=True,
            )
            and self.placed
        )
