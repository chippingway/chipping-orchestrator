# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Claude request usage: one observation per API message or subagent hand-back the bounded collection holds usage for.

Each request the stream fold (`request_claude_stream`) holds becomes an observation here where it is `reported`, with
its branch, identity, and model, settled through `modelUsage` only where this collection's own counts reproduce that
settlement (`_holds`). What each rests on, and what leaves it unknown, is in the "Request usage observations" section
behind `docs/observability.md#usage-parser-orchestratorobservabilityusage`.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from operator import attrgetter
from types import MappingProxyType

from orchestrator.observability.usage import (
    claude_requests,
    protocol,
    request_coverage as coverage,
    request_models,
)
from orchestrator.observability.usage.request_claude_counters import raw_counts
from orchestrator.observability.usage.request_claude_messages import RequestFold
from orchestrator.observability.usage.request_claude_reports import MODEL_KIND, Process, branch_key
from orchestrator.observability.usage.request_claude_stream import SettledRows, StreamFold, TurnFeed
from orchestrator.observability.usage.request_scan import REFUSED

# What the stream never reports: it prints no reset of the context.
LIMITATIONS = ("no-reset-markers",)
# The bounds whose gap means the scan may have missed a line the trajectory parse read.
_RENUMBERING_GAPS = frozenset((coverage.SCAN_LIMIT, coverage.OVERSIZE_LINES))
_POSITION = attrgetter("position")
# The `modelUsage` totals a settlement through it reads.
_SETTLEMENT_TOTALS = ("inputTokens", "cacheReadInputTokens", "cacheCreationInputTokens", "outputTokens")
# A request the collection never tracked: no count of it is whole.
_UNSEEN = RequestFold(-1)

# Whether a branch is a subagent's, the call that launched it, and -- where no call is named -- the agent it ran as.
Branch = tuple[bool, str | None, str | None]
# What a request's frames can name two of that leaves it naming no model of its branch's.
_UNMARKED = frozenset((request_models.BRANCH, request_models.SESSION, request_models.MODEL))


@dataclass
class Observations:
    """The observations a fold's requests become, in the order the stream first printed them, each branch's apart.

    `session` is the process's session: the one its stream named -- `REFUSED` where it named only refused ones -- else
    the one it was launched to resume. `linked` says whether the trajectory's numbering is read at all;
    where its builder stayed within its bound too (`TurnFeed.whole`), `reconciled` is the output `modelUsage` settled
    each message key to, and `handback_turns` the turn each hand-back key is numbered.
    """

    fold: StreamFold
    fallback_model: str | None
    session: str | None = None
    linked: bool = False
    reconciled: dict[str, int] = field(default_factory=dict)
    handback_turns: dict[str, int] = field(default_factory=dict)
    kept: list[request_models.RequestObservation] = field(default_factory=list)
    orders: Counter[Branch] = field(default_factory=Counter)
    models: dict[Branch, RequestFold] = field(default_factory=dict)
    markers: list[request_models.RequestMarker] = field(default_factory=list)
    gaps: Counter[str] = field(default_factory=Counter)

    @classmethod
    def built(cls, fold: StreamFold, fallback_model: str | None, session: str | None) -> Observations:
        observations = cls(fold, fallback_model, session, linked=_RENUMBERING_GAPS.isdisjoint(fold.scan.gaps))
        if observations.linked and fold.turns.whole:
            observations.settle(fold.turns)
        # A request is opened on its first frame, so the fold holds them in the order the stream first printed them.
        for request in fold.requests.held.values():
            observations.add(request)
        return observations

    def settle(self, turns: TurnFeed) -> None:
        """Read what the trajectory's own settlement established: `modelUsage` outputs, and the hand-back turns."""
        settlement = turns.builder.settlement
        self.reconciled = _reconciled(self.fold, settlement.settled_by_key(turns.builder.by_key))
        if settlement.final_outputs:
            numbered = enumerate(settlement.handbacks, len(turns.builder.turn_index))
            self.handback_turns = {key: turn for turn, key in numbered}

    def add(self, request: RequestFold) -> None:
        if not request.reported:
            self.gaps[coverage.UNREPORTED_USAGE] += 1
            return
        reconciled = None if request.handback else self.reconciled.get(request.key or "")
        settled = request.usage(reconciled)
        # An agent this collection refused keys no branch, since `REFUSED` would make every refused agent one.
        agent = request.names.agent_id or None
        branch = (request.subagent, request.branch, None if request.branch else agent)
        observation = request_models.RequestObservation(
            identity=self._identity(request),
            position=request.position,
            branch_order=self.orders[branch],
            attribution=self._attribution(request),
            usage=settled.normalized(),
            raw=MappingProxyType(raw_counts(settled.raw)),
            status=settled.status,
            settlement=settled.settlement,
            scope=request_models.OUTPUT_SCOPE if request.handback else request_models.REQUEST_SCOPE,
            source_timestamp=request.names.timestamp,
            branch=branch_key(*branch),
            disputed=frozenset(request.disputed | request.names.borrowed(
                self.session,
                self.fold.process.model,
            )),
            agent=request.names.agent_id,
            session_refused=request.names.session(self.session) == REFUSED,
            own_session=request_models.one_name(request.names.session_id, self.session),
        )
        self.orders[branch] += 1
        self.kept.append(observation)
        self.gaps.update(coverage.observation_gaps(observation, subagent=request.subagent))
        self._changed(branch, request, observation.branch)

    def _identity(self, request: RequestFold) -> request_models.RequestIdentity:
        names = request.names
        process = self.fold.process
        if request.handback:
            turn = self.handback_turns.get(request.key or "")
        elif self.linked and request.turn_key == request.key:
            turn = request.turn
        else:
            # A scan that missed frames links none, and a turn numbered under another key holds no output it settled.
            turn = None
        identity, kind = request.labelled()
        return request_models.RequestIdentity(
            key=identity,
            kind=kind,
            # A message naming a session this collection refused names one apart from any the run resumed.
            session_id=names.session_id or process.session_id or names.session(self.session) or None,
            message_id=names.message_id,
            request_id=names.request_id,
            agent_id=names.agent_id or None,
            parent_tool_use_id=request.branch,
            subagent_type=process.launched.get(request.branch or ""),
            trajectory_turn=turn,
        )

    def _attribution(self, request: RequestFold) -> request_models.RequestAttribution:
        process = self.fold.process
        model, source = self._model(request)
        return request_models.RequestAttribution(model, source, process.capacity(model), process.version)

    def _model(self, request: RequestFold) -> tuple[str | None, str]:
        """The model a request's own frames name; on the lead thread alone, the process's or the configured one.

        Where the only models its frames named were refused it is unknown, never the process's or the configured one.
        """
        named = request.names.model
        if named:
            return named, request_models.STREAM_MODEL
        if request.subagent or named == REFUSED:
            return None, request_models.UNESTABLISHED
        if self.fold.process.model:
            return self.fold.process.model, request_models.STREAM_MODEL
        fallback = self.fold.process.metadata.text(self.fallback_model)
        if fallback is not None:
            return fallback, request_models.CONFIGURED_FALLBACK
        return None, request_models.UNAVAILABLE

    def _changed(self, branch: Branch, request: RequestFold, key: request_models.BranchKey | None) -> None:
        """Mark a request naming another model than the one its branch keeps, within the marker bound.

        The marker counts on `key`, the branch the request's own observation is on. A request with any of `_UNMARKED`
        disputed is neither marked nor kept. Of the others naming a model, the branch keeps only the last, so where
        that one cannot share this one's context (`Names.one_context`) no
        marker is counted between them.
        """
        model = request.names.model
        if not model or request.disputed.intersection(_UNMARKED):
            return
        previous = self.models.get(branch, request)
        self.models[branch] = request
        if previous.names.model == model:
            return
        session = self.session
        if not request.names.one_context(previous.names, session):
            return
        kept = len(self.fold.process.markers) + len(self.markers)
        if kept >= self.fold.process.limits.markers:
            self.gaps[coverage.CORRELATION_LIMIT] += 1
            return
        self.markers.append(request_models.RequestMarker(
            request_models.MODEL_CHANGE,
            request.position,
            model=model,
            previous_model=previous.names.model,
            parent_tool_use_id=request.branch,
            branch=key,
            read=(
                request.names.read(request.position, session),
                previous.names.read(previous.position, session),
            ),
        ))


def _model_totals(process: Process, model: str) -> tuple[int, ...] | None:
    """The context input, cache reads, cache writes, and output `Process.model_usage` reports for `model`, as read here.

    None where any total a settlement reads is no whole count here.
    """
    totals = process.model_usage.get(model)
    readings = MODEL_KIND.readings(totals) if isinstance(totals, dict) else {}
    reported = [readings.get(name) for name in _SETTLEMENT_TOTALS]
    if not all(reading is not None and reading.known for reading in reported):
        return None
    counted = tuple(reading.count or 0 for reading in reported if reading is not None)
    return (sum(counted[:-1]), *counted[1:])


def _holds(fold: StreamFold, model: str, settled: SettledRows, output: int) -> bool:
    """Whether the counts this collection reads settle `model`'s open message to `output`, as the accounting did.

    The settlement is recomputed from them: the model's totals must equal what the summed requests' prompts add up to
    class by class, and what its output total leaves beyond the other requests' outputs must be `output`. A
    settlement this collection's own counts do not reproduce is evidence it refuses.
    """
    totals = _model_totals(fold.process, model)
    counted = [
        fold.requests.get(key, _UNSEEN).counts(output=sums_output)
        for key, sums_output in fold.turns.summed(model, settled)
    ]
    if totals is None or None in counted:
        return False
    sums = [sum(column) for column in zip(*counted, strict=True)]
    if sums[:-1] != list(totals[:-1]):
        return False
    return totals[-1] - sums[-1] == output


def _reconciled(fold: StreamFold, settled: SettledRows) -> dict[str, int]:
    """The output `modelUsage` settled each message key to, where this collection's own counts reproduce it.

    Nothing is settled unless that settlement sums every request the fold holds (`TurnFeed.sums_all`).
    """
    if not fold.turns.sums_all(fold.requests.summable(), settled):
        return {}
    reconciled = {
        key: settled_row
        for key, settled_row in settled.items()
        if settled_row.settlement == claude_requests.SETTLED_BY_MODEL_USAGE
    }
    return {
        key: settled_row.counts.get(protocol.OUTPUT, 0)
        for key, settled_row in reconciled.items()
        if _holds(fold, settled_row.model, settled, settled_row.counts.get(protocol.OUTPUT, 0))
    }


def _reasons(fold: StreamFold, observations: Observations) -> MappingProxyType[str, int]:
    """Every gap the scan, the fold, the process reports, and the observations recorded, each with how often."""
    process = fold.process
    gaps = Counter(fold.scan.gaps)
    for recorded in (fold.gaps, fold.requests.gaps, process.gaps, observations.gaps):
        gaps.update(recorded)
    handbacks = [request for request in fold.requests.held.values() if request.handback]
    unanswered = set(process.launched).difference(request.branch for request in handbacks)
    gaps[coverage.SUBAGENT_USAGE_UNAVAILABLE] += len(unanswered)
    # A subagent's request naming no call it was launched by is known by its agent at most.
    gaps[coverage.SUBAGENT_UNIDENTIFIED] += sum(
        request.subagent and request.branch is None for request in fold.requests.held.values()
    )
    gaps[coverage.OVERSIZE_METADATA] += process.metadata.oversize
    gaps[coverage.MALFORMED_METADATA] += process.metadata.malformed
    gaps[coverage.NO_STREAM_EVENTS] += not fold.envelopes
    gaps[coverage.NO_TERMINAL_RESULT] += bool(fold.envelopes) and not process.terminals
    gaps[coverage.AGGREGATE_ONLY_USAGE] += process.aggregate_usage and not observations.kept
    return MappingProxyType(dict(+gaps))


def _limitations(fold: StreamFold, samples: list[request_models.RequestObservation]) -> tuple[str, ...]:
    """What the source never reports, and the identities and metadata this collection lacks, each by its own test."""
    identities = [sample.identity for sample in samples]
    # A session the stream left out is left out though the session the run resumed stands in for it.
    sessions = [request.names.session_id for request in fold.requests.held.values() if request.reported]
    absent = {
        "no-session-id": not (fold.process.session_id or any(sessions)),
        "no-message-id": any(named.message_id is None for named in identities),
        "no-agent-id": any(named.agent_id is None for named in identities if named.parent_tool_use_id is not None),
        "no-source-version": fold.process.version is None,
        "no-source-timestamps": not any(sample.source_timestamp for sample in samples),
        "no-context-capacity": not any(sample.attribution.context_capacity for sample in samples),
    }
    return (*LIMITATIONS, *(code for code, missing in absent.items() if missing))


def collect(stdout: str, fallback_model: str | None = None, resumed: str | None = None) -> coverage.RequestUsage:
    """Collect the request usage one Claude process's stdout reports, within the collection bounds.

    `resumed` is the session the process was launched to resume, which is its own where its stream names none -- read
    as the stream's would be, so one too long to keep is refused -- and the one a message naming none is in.
    """
    fold = StreamFold.read(stdout)
    session = fold.process.session_id
    if session is None:
        kept = fold.process.metadata.text(resumed)
        session = REFUSED if kept is None and resumed else kept
    observations = Observations.built(fold, fallback_model, session)
    markers = [*fold.process.markers, *observations.markers]
    markers.sort(key=_POSITION)
    return coverage.RequestUsage(
        coverage.CollectionCoverage(
            reasons=_reasons(fold, observations),
            limitations=_limitations(fold, observations.kept),
            scanned_lines=fold.scan.scanned_lines,
            skipped_lines=fold.scan.skipped_lines,
            observed_checkpoints=fold.process.observed_checkpoints,
        ),
        observations=tuple(observations.kept),
        markers=tuple(markers),
        checkpoints=tuple(fold.process.checkpoints),
    )
