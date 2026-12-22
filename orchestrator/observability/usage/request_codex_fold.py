# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One pass over a Codex native session log: the models its turns run on, the requests it settles, and the running sums
beside them, as samples and checkpoints.

Every line is read, the earlier invocations' as much as this one's, since what the invocation's lines mean depends on
what came before them: the model the thread's last `turn_context` set, and the running sum its last `token_count`
left. Which lines are the invocation's, what each is read as, and the turn -- and so the branch, a child turn's own or
the thread's -- each usage line settles in are the `request_codex_scope` scope's to say, which follows the turns with
`request_codex_turns`; only the invocation's own lines become samples, markers, and checkpoints. What each line leaves
on its branch -- the model, the running sum and its floor, the usage records awaiting a report -- is
`request_codex_history`'s, which the pass moves through its owners' methods; the markers, context windows, and subagent
threads the lines name are `request_codex_notes`'s.

Models. A `turn_context` sets the model the turn it names runs on: a child turn's own, where it names a child the log
named, or the thread's, where it names the thread's open root turn, which holds until the next one; one naming any other
turn sets no model, since nothing places it, and the invocation's is a `conversation-ambiguous` gap. A request that
settles before its turn's own `turn_context` -- the compaction a model switch runs first, on the model the thread had --
ran on the thread's model as the last one left it. A child turn without a `turn_context` of its own ran on no model this
log establishes, never its parent's; a thread with none falls back to the configured `-m` model. A line this pass could
not read could have been a `turn_context`, so past it no branch runs on a model this log establishes, the thread's
included, until a `turn_context` of its own names one.

Requests. `request_codex_settlement.Report.settle` decides whether a `token_count` repeats a notification or proves a
new request, and which usage record on its branch it answers. The fold applies both decisions from the same reading of
the history. Each sample takes its counters from the report's `last_token_usage`. The thread's running sums are
checkpoints of the whole conversation, including its proven baseline at the invocation boundary. A child turn's sums
are used only to establish its requests. Earlier invocations' reports also establish their branches' floors.

A repeat still carries evidence about its request and holds its branch's floor. After compaction the CLI can repeat
the sum with a context estimate, whose total measures the estimated context. A report that advances the branch
without proving a request leaves a gap, as does an unanswered usage record of this invocation.

Child turns. A child turn the invocation opened that settled no request is usage this collection saw happen and could
not observe, so it is a gap rather than a silence; so is a child turn naming no id, whose requests no branch can keep,
whether or not any settles in it.

Checkpoints are held to a request's arithmetic, so a running sum reporting a counter no usable count, or contradicting
its own parts, is a gap of the collection keeping it as well as its own evidence; a child turn's running sum, kept as no
checkpoint, is the gap alone.
"""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

from orchestrator.observability.usage import (
    request_codex_scope as native,
    request_coverage as coverage,
    request_models,
    request_scan,
)
from orchestrator.observability.usage.request_codex_counters import (
    LAST_USAGE,
    RUNNING_SUM,
    Counters,
    attribution,
    checkpoint,
    detached_gaps,
    report_metadata,
    usage_gaps,
)
from orchestrator.observability.usage.request_codex_history import Branch, History
from orchestrator.observability.usage.request_codex_notes import EVENT_MARKERS, Notes
from orchestrator.observability.usage.request_codex_settlement import Report
from orchestrator.observability.usage.request_codex_turns import TURN_ID, UNPLACED, Turn

SETTLED_BY_TOKEN_COUNT = "token-count"
CUMULATIVE_TOTAL = "cumulative-total"
INVOCATION_BASELINE = "invocation-baseline"
NATIVE_LINE = "rollout-line"
_COMPACTED = "compacted"
_USAGE = "usage"
# The one counter the context estimate the CLI follows a compaction with moves: a total beside parts all zero.
_ESTIMATED = frozenset(("total_tokens",))


@dataclass
class Requests:
    """The requests, running sums, and baseline the log's `token_count` lines settle, branch by branch.

    `history` is every branch's, which each report is settled against and moves on; `kept` counts the samples kept on
    each branch, by the key the history keeps it under.
    """

    session_id: str | None
    scan: request_scan.EventScan
    metadata: request_scan.Metadata
    fallback_model: str | None
    version: str | None = None
    samples: list[request_models.RequestObservation] = field(default_factory=list)
    checkpoints: deque[request_models.UsageCheckpoint] = field(default_factory=deque)
    baseline: request_models.UsageCheckpoint | None = None
    observed_checkpoints: int = 0
    kept: Counter[str | None] = field(default_factory=Counter)
    gaps: Counter[str] = field(default_factory=Counter)
    history: History = field(init=False)

    def __post_init__(self) -> None:
        """Every branch's history decodes against the same scan the requests are bounded by."""
        self.history = History(self.scan)

    def note_version(self, version: str | None) -> None:
        """Name the CLI version the scope reads off the log's `session_meta` for this invocation -- none for a resumed
        one, whose log an earlier process began -- which the samples attribute.
        """
        self.version = version

    def cross(self) -> None:
        """Keep the thread's running sum as the invocation's baseline, where its history proves it the last before the
        boundary.
        """
        crossed = self.history.cross()
        thread = self.history.thread
        if not crossed or thread.running is None or thread.position is None:
            return
        self.baseline = checkpoint(INVOCATION_BASELINE, thread.position, thread.running, self.session_id, self.gaps)
        self.observed_checkpoints += 1

    def report(self, line: native.Line, token_info: Any, turn: Turn | None) -> None:
        """Fold one `token_count` carrying usage into its branch: a sample where the invocation's line proves a new
        request.

        One of a child turn naming no id has no branch to be proven in, the turn it settles in a gap already, and one
        past the branch bound none to be kept in; the invocation's has its evidence judged all the same. Either, an
        earlier invocation's included, could be repeated in whatever turn is open later, with a running sum no branch
        kept, so no branch's running sum is proven past it, nor the first report of a branch opened after it.
        """
        unnamed = turn is not None and turn.unnamed_child
        key = None if turn is None else turn.branch
        branch = None if unnamed else self.history.branch(key)
        if branch is None:
            self.gaps[coverage.CORRELATION_LIMIT] += line.own and not unnamed
            if line.own:
                self.gaps.update(detached_gaps(token_info, self.metadata))
            self.history.lose_track()
            return
        branch.note_report()
        if isinstance(token_info, dict):
            self._settle(line, token_info, branch, turn)
        else:
            self.gaps[coverage.MALFORMED_USAGE] += line.own
            branch.lose_track()

    def _settle(
        self,
        line: native.Line,
        token_info: dict[str, Any],
        branch: Branch,
        turn: Turn | None,
    ) -> None:
        """Apply a readable report's settlement. Every report of this invocation also contributes its evidence,
        including a repeat or a report whose running sum is missing.
        """
        details = report_metadata(token_info, self.metadata) if line.own else (None, None)
        running = Counters.of(token_info.get(RUNNING_SUM))
        if running is None:
            if line.own:
                self.gaps.update(usage_gaps(token_info) | {coverage.MALFORMED_USAGE})
            branch.lose_track()
            return
        report = Report(line, token_info, running, *details)
        settlement = report.settle(branch, self.history)
        if settlement.repeated:
            if line.own:
                self.gaps.update(usage_gaps(token_info, running, branch.compacted))
                self.gaps[coverage.CONFLICTING_COUNTERS] += branch.contradicted_by(report.own)
            branch.hold(running, report.own, estimate=report.moving <= _ESTIMATED)
            return
        self.history.consume(branch, settlement.record)
        if line.own:
            self._observe(report, branch, turn, settlement.gained)
        branch.advance(running, report.own, line.position, self.scan.unread_lines, settlement.gained)

    def _observe(self, report: Report, branch: Branch, turn: Turn | None, gained: Counters | None) -> None:
        """Keep the proven request within the sample bound and record the evidence of every advanced sum."""
        child = turn is not None and turn.parent_turn_id is not None
        if child:
            child_evidence = report.running.evidence()
            self.gaps.update(coverage.evidence_gaps(child_evidence.values()))
        else:
            self.checkpoints.append(
                checkpoint(CUMULATIVE_TOTAL, report.line.position, report.running, self.session_id, self.gaps),
            )
            self.observed_checkpoints += 1
        if report.own is None:
            self.gaps[coverage.MALFORMED_USAGE] += 1
            return
        if gained is not None and len(self.samples) < self.scan.limits.tracked_steps:
            observation = self._sample(report, gained, branch, turn)
            self.kept[None if turn is None else turn.branch] += 1
            self.samples.append(observation)
            self.gaps.update(coverage.observation_gaps(observation, subagent=child))
            return
        self.gaps[coverage.UNRECONCILED_USAGE if gained is None else coverage.CORRELATION_LIMIT] += 1
        self.gaps.update(usage_gaps(report.token_info, report.running, floor=branch.floor))

    def _sample(
        self,
        report: Report,
        own_usage: Counters,
        branch: Branch,
        turn: Turn | None,
    ) -> request_models.RequestObservation:
        """One request as its sample, keyed by the log line that reported it."""
        position = report.line.position
        turn_id = None if turn is None else turn.turn_id
        parent = None if turn is None else turn.parent_turn_id
        return request_models.RequestObservation(
            identity=request_models.RequestIdentity(
                key=f"{NATIVE_LINE}:{position}",
                kind=request_models.NATIVE_POSITION,
                conversation_id=self.session_id,
                session_id=self.session_id,
                turn_id=turn_id,
                parent_turn_id=parent,
            ),
            position=position,
            branch_order=self.kept[None if turn is None else turn.branch],
            attribution=attribution(
                branch.model, parent is not None, self.fallback_model, report.capacity, self.version,
            ),
            usage=own_usage.normalized(),
            raw=MappingProxyType(own_usage.raw),
            status=request_models.FINAL,
            settlement=SETTLED_BY_TOKEN_COUNT,
            source_timestamp=report.line.stamp,
            source_flags=report.flags,
            branch=request_models.LEAD_THREAD if parent is None else (turn_id,),
        )


@dataclass
class NativeFold:
    """Every line of one session log folded in order, with the invocation's own lines kept as what they report.

    `scope` places each line and settles its usage in a turn, decoding into the scan its reader shares, and its
    metadata counts every value this pass refused, so the requests and notes record theirs in the same one.
    """

    scope: native.NativeScope
    requests: Requests
    notes: Notes

    def feed(self, position: int, raw_line: str) -> None:
        """Fold one line in, where it decodes to an event: the scope places it, then it is read as whatever kind of line
        it is.

        A line no reading could place -- one the scan left unread, or whose envelope nothing can be read off -- could
        have been any line: a running sum, a turn opened or closed, a model set. So no running sum is proven past it,
        and no branch runs on a model this log establishes until a `turn_context` of its own names one; which turns are
        open is the scope's to lose, and a `compacted` line could have opened a window no later line is proven new
        against. A line the scan left unread is noticed once the line after it is placed, before that one is read as
        anything: a baseline crossed there is already unproven past it.
        """
        crossing = self.scope.timeline.boundary is None
        line = self.scope.read(position, raw_line)
        if line is None:
            return
        if crossing and line.own:
            # The first of the invocation's lines keeps the baseline the earlier lines left.
            self.requests.cross()
        if line.lost:
            self.requests.history.lose_track(models=True)
            self.notes.lose_track()
        envelope = line.envelope
        if envelope is None:
            self.notes.gaps[coverage.MALFORMED_ENVELOPES] += line.own
        elif envelope.kind == native.EVENT_MSG:
            self._event(line, envelope)
        elif envelope.kind == native.USAGE_RECORD:
            self._record(line)
        else:
            self._line(line, envelope)

    def reasons(self) -> Counter[str]:
        """Every gap the read, the scope, the fold, and its requests recorded."""
        self.scope.turns.abandon()
        gaps = Counter(self.scope.scan.gaps)
        gaps.update(self.notes.gaps)
        gaps.update(self.requests.gaps)
        sampled = {sample.identity.turn_id for sample in self.requests.samples}
        unexposed = self.scope.turns.own_children - sampled
        gaps[coverage.SUBAGENT_USAGE_UNAVAILABLE] += len(self.notes.child_threads) + len(unexposed)
        gaps[coverage.SUBAGENT_UNIDENTIFIED] += self.scope.turns.unnamed
        gaps[coverage.CORRELATION_LIMIT] += self.scope.turns.refused
        # Every request the CLI settles writes one `token_usage_record` beside the `token_count` reporting it, so a
        # record beyond its branch's reports whose sums rose is usage this collection cannot observe.
        branches = self.requests.history.branches.values()
        gaps[coverage.UNSUPPORTED_USAGE_SOURCE] += sum(branch.outstanding.awaiting for branch in branches)
        gaps[coverage.NO_TERMINAL_RESULT] += self.scope.turns.unclosed
        gaps[coverage.OVERSIZE_METADATA] += self.scope.metadata.oversize
        gaps[coverage.MALFORMED_METADATA] += self.scope.metadata.malformed
        settled = +gaps
        if not settled and self.requests.history.thread.unreconciled(self.requests.samples):
            settled[coverage.UNRECONCILED_USAGE] += 1
        return settled

    def _record(self, line: native.Line) -> None:
        """Note a usage record on the branch of the turn the scope settles it in.

        No request is read off a record, but its shape is evidence: a payload that is no object is a malformed
        envelope, a usage block naming no counter malformed usage, and the invocation's counter no whole count, or its
        own parts contradict, an invalid or conflicting one. Each is still a request settled, so it is a record all the
        same, in the innermost open turn where it names none -- one left before the boundary leaves the running sum
        behind like any. A record the scope settles in no turn, one in a child turn naming no id, and one in a turn
        whose parentage is unproven have no branch, which is never guessed: the invocation's own such turn is a gap
        already, or the report after it is, while an earlier invocation's is answered by no report, since none can be
        shown to be its own, so no report of the invocation's giving counters it could repeat is proven new on any
        branch.
        """
        payload = line.event.get(native.PAYLOAD)
        usage = payload.get(_USAGE) if isinstance(payload, dict) else None
        if not isinstance(payload, dict):
            self.notes.gaps[coverage.MALFORMED_ENVELOPES] += line.own
        elif line.own:
            # A record's usage is judged as any request usage is, though no sample is ever read off it.
            self.requests.gaps.update(usage_gaps({LAST_USAGE: usage}))
        turn = line.settled
        history = self.requests.history
        if turn is UNPLACED or (turn is not None and (turn.unnamed_child or turn.unplaced)):
            branch = None
        else:
            branch = history.branch(None if turn is None else turn.branch)
        history.hold(branch, line.own, Counters.of(usage), self.requests.gaps)

    def _line(self, line: native.Line, envelope: native.Envelope) -> None:
        if envelope.kind == _COMPACTED:
            self.notes.compacted(line)
            self.requests.history.thread.compact()
        elif envelope.kind == native.TURN_CONTEXT:
            self._turn_context(line, envelope.payload)
        elif envelope.kind == native.SESSION_META and line.position == 0:
            version = self.scope.timeline.writer_version(envelope.payload, self.scope.metadata)
            self.requests.note_version(version)

    def _event(self, line: native.Line, envelope: native.Envelope) -> None:
        name = envelope.name or ""
        if name == native.TOKEN_COUNT:
            self._token_count(line, envelope.payload.get("info"))
            return
        self.notes.noted(line, name, envelope.payload)
        if name in EVENT_MARKERS:
            self.requests.history.thread.reset()

    def _token_count(self, line: native.Line, token_info: Any) -> None:
        """Hand a `token_count` to its requests, in the turn the scope settled it in.

        An `info` of null is a notification carrying no usage, such as a rate-limit update, so it is nothing. A report
        the scope settles in no turn is guessed into none: past the child turn bound the invocation's is a
        `correlation-limit` gap; otherwise nothing told which of several open turns it is, or which turns are open, and
        the invocation's is a `conversation-ambiguous` gap. Either way, an earlier invocation's included, it could have
        moved any branch on, or be repeated in whatever turn is open later, so no branch's running sum is proven past
        it, nor the first report of a branch opened after it.
        """
        if token_info is None:
            return
        turn = line.settled
        if turn is not UNPLACED:
            self.requests.report(line, token_info, turn)
            return
        if line.own:
            # A report no branch takes is evidence all the same.
            self.notes.gaps.update(detached_gaps(token_info, self.scope.metadata))
        if self.scope.turns.overflowed:
            self.notes.gaps[coverage.CORRELATION_LIMIT] += line.own
        else:
            self.notes.gaps[coverage.CONVERSATION_AMBIGUOUS] += line.own
        self.requests.history.lose_track()

    def _turn_context(self, line: native.Line, payload: dict[str, Any]) -> None:
        """Set the model the open turn a `turn_context` names runs on: a child turn's own, or the thread's root turn's.

        A context naming no open turn -- or, of the invocation's, one it did not open -- sets no model, since nothing
        places it, and the invocation's is a `conversation-ambiguous` gap. A model naming another than the one its
        branch last ran on is a `model-change` of that branch -- a child turn's carrying its turn and the turn it was
        started from.
        """
        metadata = self.scope.metadata
        turn = self.scope.turns.named(metadata.text(payload.get(TURN_ID)))
        if turn is None or turn.unplaced or (line.own and not turn.own):
            self.notes.gaps[coverage.CONVERSATION_AMBIGUOUS] += line.own
            return
        branch = self.requests.history.branch(turn.branch)
        if branch is None:
            return
        model = metadata.text(payload.get("model"))
        if model and branch.model and model != branch.model:
            child = None if turn.parent_turn_id is None else turn
            self.notes.mark(line, request_models.MODEL_CHANGE, (model, branch.model), child)
        branch.run_on(model)
