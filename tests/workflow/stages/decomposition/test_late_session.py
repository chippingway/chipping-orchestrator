# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The late run's pinned record: what it locks, and when it is believed."""
from __future__ import annotations

import unittest
from dataclasses import replace
from unittest.mock import patch

from orchestrator import config
from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.pinned_wire_format import MAX_PINNED_BODY
from orchestrator.workflow.late_split.events import LateVerdictCategory
from orchestrator.workflow.late_split.models import LateVerdict
from orchestrator.workflow.stages.decomposition import (
    late_budget as _late_budget,
    late_result_models as _late_result_models,
    late_run_reading as _late_run_reading,
    late_session as _session,
)
from tests.workflow.fixtures import BACKEND_CODEX
from tests.workflow.stages.decomposition import late_test_support as _support

DAMAGED_VERDICT = "probably fine"

ASKED = "which half of this is in scope?"

# Text a reply would be refused for, since a reply's fields are read stripped:
# a record holding it says nothing either.
BLANK = " \n\t "

TITLE = "title"
BODY = "body"
DEPENDS_ON = "depends_on"
FIRST_TITLE = "A"
SECOND_TITLE = "B"
FIRST_BODY = "a"
SECOND_BODY = "b"

SPLIT_CHILDREN = (
    {TITLE: FIRST_TITLE, BODY: FIRST_BODY, DEPENDS_ON: [], _late_budget.ESTIMATE: _support.FIRST_ESTIMATE},
    {
        TITLE: SECOND_TITLE,
        BODY: SECOND_BODY,
        DEPENDS_ON: [0],
        _late_budget.ESTIMATE: _support.SECOND_ESTIMATE,
    },
)

# A budget nothing estimated: a numeric string is not a count, and a slice
# sized by one is a slice nobody sized.
UNESTIMATED = "400"

# What the comment has left over in the boundary case below: less than the
# sentence a `single` goes on to owe the thread, so a padded comment that
# takes every verdict is one that would refuse a `single` charged for it.
_ROOM_LEFT = 512


def recorded_child(
    title: str = FIRST_TITLE,
    body: str = FIRST_BODY,
    estimated: int | None = _support.FIRST_ESTIMATE,
) -> dict:
    """One child as the pinned comment records it, fields and all.

    `estimated` of None is the slice that declared no budget, which no
    current record holds and a reader refuses.
    """
    recorded = {TITLE: title, BODY: body, DEPENDS_ON: []}
    if estimated is not None:
        recorded[_late_budget.ESTIMATE] = estimated
    return recorded


def _completed_run(**overrides) -> _late_result_models._LateRun:
    return replace(
        _late_result_models._LateRun(
            role=_support.ROLE_DECOMPOSER,
            spec=_support.LATE_SPEC,
            backend=_support.LATE_BACKEND,
            extra_args=_support.LATE_ARGS,
            cycle_id=_support.CYCLE_ID,
            source_sha=_support.CANDIDATE_SHA,
            generation=_support.GENERATION_NUMBER,
            verdict=LateVerdict.SINGLE,
            split_blocker=_support.SPLIT_BLOCKER,
            rationale=_support.SINGLE_RATIONALE,
        ),
        **overrides,
    )


class LateRunRecordTest(unittest.TestCase):
    """What a fresh spawn records, and what a completed run adds to it."""

    def test_a_spawn_records_what_the_run_is(self) -> None:
        state = PinnedState()

        _session._record_late_spawn(state, _completed_run())

        self.assertEqual(state.get(_support.KEYS.role), _support.ROLE_DECOMPOSER)
        self.assertEqual(state.get(_support.KEYS.agent), _support.LATE_SPEC)
        self.assertEqual(state.get(_support.KEYS.run_cycle_id), _support.CYCLE_ID)
        self.assertEqual(state.get(_support.KEYS.source_sha), _support.CANDIDATE_SHA)
        self.assertEqual(state.get(_support.KEYS.run_generation), _support.GENERATION_NUMBER)

    def test_a_fresh_spawn_drops_the_previous_answer(self) -> None:
        # A tick that crashes mid-run must not read the last generation's
        # verdict back as this one's.
        state = PinnedState(state_data={
            _support.KEYS.session_id: "older-sess",
            _support.KEYS.verdict: str(LateVerdict.SINGLE),
            _support.KEYS.category: str(LateVerdictCategory.UNSAFE_SPLIT),
            _support.KEYS.split_blocker: _support.SPLIT_BLOCKER,
            _support.KEYS.rationale: _support.SINGLE_RATIONALE,
        })

        _session._record_late_spawn(state, _completed_run())

        for dropped in (
            _support.KEYS.session_id,
            _support.KEYS.verdict,
            _support.KEYS.category,
            _support.KEYS.split_blocker,
            _support.KEYS.rationale,
        ):
            with self.subTest(key=dropped):
                self.assertNotIn(dropped, state.state_data)

    def test_a_dropped_answer_takes_its_rationale(self) -> None:
        # A rationale argued for ONE answer, so an answer a human's reply or a
        # certificate threw away cannot leave its argument beside the next
        # one. The identity it was recorded against is not what the human
        # replied to, so that stays.
        state = PinnedState()
        _session._record_late_spawn(state, _completed_run())
        _session._record_late_result(state, _late_result_models._LateAdjudication(
            verdict=LateVerdict.SINGLE,
            rationale=_support.SINGLE_RATIONALE,
            split_blocker=_support.SPLIT_BLOCKER,
        ))

        _session._drop_late_result(state)

        self.assertNotIn(_support.KEYS.rationale, state.state_data)
        self.assertEqual(state.get(_support.KEYS.source_sha), _support.CANDIDATE_SHA)
        self.assertEqual(state.get(_support.KEYS.run_generation), _support.GENERATION_NUMBER)

    def test_a_result_records_verdict_and_category(self) -> None:
        state = PinnedState()

        _session._record_late_result(state, _late_result_models._LateAdjudication(
            verdict=LateVerdict.QUESTION,
            category=LateVerdictCategory.SCOPE_AMBIGUOUS,
            question=ASKED,
        ))

        self.assertEqual(
            state.state_data,
            {
                _support.KEYS.verdict: str(LateVerdict.QUESTION),
                _support.KEYS.category: str(LateVerdictCategory.SCOPE_AMBIGUOUS),
                _support.KEYS.question: ASKED,
            },
        )

    def test_the_record_round_trips(self) -> None:
        # The rationale and what stopped a split are two answers, so each
        # comes back under its own field and neither stands in for the other.
        cases = (
            (
                _late_result_models._LateAdjudication(
                    verdict=LateVerdict.SINGLE,
                    rationale=_support.SINGLE_RATIONALE,
                    split_blocker=_support.SPLIT_BLOCKER,
                ),
                _completed_run(),
            ),
            (
                _late_result_models._LateAdjudication(
                    verdict=LateVerdict.SPLIT,
                    rationale=_support.SPLIT_RATIONALE,
                    children=(recorded_child(),),
                ),
                _completed_run(
                    verdict=LateVerdict.SPLIT,
                    split_blocker="",
                    rationale=_support.SPLIT_RATIONALE,
                    children=(recorded_child(),),
                ),
            ),
        )
        for adjudication, expected in cases:
            with self.subTest(verdict=adjudication.verdict):
                state = PinnedState()
                _session._record_late_spawn(state, _completed_run())
                _session._record_late_result(state, adjudication)

                self.assertEqual(_late_run_reading._read_late_run(state), expected)


class LateResultRecordTest(unittest.TestCase):
    """What a completed outcome is written as, and what it refuses to be."""

    def test_a_split_records_its_manifest(self) -> None:
        # The manifest IS what a split decided, so a record without it would
        # refuse the re-run while the answer it stands for was gone.
        state = PinnedState()

        _session._record_late_result(state, _late_result_models._LateAdjudication(
            verdict=LateVerdict.SPLIT,
            rationale=_support.SPLIT_RATIONALE,
            children=SPLIT_CHILDREN,
        ))

        self.assertEqual(
            state.get(_support.KEYS.children),
            [
                recorded_child(),
                {
                    TITLE: SECOND_TITLE,
                    BODY: SECOND_BODY,
                    DEPENDS_ON: [0],
                    _late_budget.ESTIMATE: _support.SECOND_ESTIMATE,
                },
            ],
        )
        self.assertEqual(state.get(_support.KEYS.rationale), _support.SPLIT_RATIONALE)

    def test_a_manifest_carries_only_its_own_fields(self) -> None:
        # Rewritten from the fields a child issue is created out of, so
        # nothing an agent put beside them lands in the comment humans read
        # -- and the budget that issue states is one of them.
        state = PinnedState()

        _session._record_late_result(state, _late_result_models._LateAdjudication(
            verdict=LateVerdict.SPLIT,
            children=({
                TITLE: FIRST_TITLE,
                BODY: FIRST_BODY,
                _late_budget.ESTIMATE: _support.FIRST_ESTIMATE,
                "notes": "x",
            },),
        ))

        self.assertEqual(state.get(_support.KEYS.children), [recorded_child()])

    def test_a_slice_nobody_sized_records_no_budget(self) -> None:
        # A value that is not a count is one nothing estimated, and writing it
        # back would put a size in the comment as though an agent had given
        # it. What is written is no manifest children may be created from, so
        # it reads back as none.
        state = PinnedState()

        _session._record_late_result(state, _late_result_models._LateAdjudication(
            verdict=LateVerdict.SPLIT,
            children=(
                {TITLE: FIRST_TITLE, BODY: FIRST_BODY},
                {
                    TITLE: SECOND_TITLE,
                    BODY: SECOND_BODY,
                    _late_budget.ESTIMATE: UNESTIMATED,
                },
            ),
        ))

        self.assertEqual(
            state.get(_support.KEYS.children),
            [
                recorded_child(estimated=None),
                recorded_child(SECOND_TITLE, SECOND_BODY, estimated=None),
            ],
        )
        self.assertEqual(_late_run_reading._read_late_run(state).children, ())

    def test_a_single_records_what_stopped_a_split(self) -> None:
        # The one thing a human deciding about an oversized candidate cannot
        # get from anywhere else once the run is over -- and beside it, under
        # its own key, the argument the verdict was reached with.
        state = PinnedState()

        _session._record_late_result(state, _late_result_models._LateAdjudication(
            verdict=LateVerdict.SINGLE,
            rationale=_support.SINGLE_RATIONALE,
            split_blocker=_support.SPLIT_BLOCKER,
        ))

        self.assertEqual(
            state.state_data,
            {
                _support.KEYS.verdict: str(LateVerdict.SINGLE),
                _support.KEYS.split_blocker: _support.SPLIT_BLOCKER,
                _support.KEYS.rationale: _support.SINGLE_RATIONALE,
            },
        )

    def test_a_recovered_outcome_is_whole(self) -> None:
        state = PinnedState()
        _session._record_late_result(state, _late_result_models._LateAdjudication(
            verdict=LateVerdict.SPLIT,
            rationale=_support.SPLIT_RATIONALE,
            children=SPLIT_CHILDREN,
        ))

        recovered = _late_run_reading._recovered_adjudication(
            _late_run_reading._read_late_run(state),
        )

        self.assertEqual(recovered.verdict, LateVerdict.SPLIT)
        self.assertEqual(recovered.rationale, _support.SPLIT_RATIONALE)
        self.assertEqual(
            [child[TITLE] for child in recovered.children],
            [FIRST_TITLE, SECOND_TITLE],
        )
        self.assertEqual(recovered.children[1][DEPENDS_ON], [0])
        self.assertEqual(
            [child[_late_budget.ESTIMATE] for child in recovered.children],
            [_support.FIRST_ESTIMATE, _support.SECOND_ESTIMATE],
        )

    def test_a_recovered_single_carries_its_reason(self) -> None:
        # The explanation is what a `single` hands a human to decide on, so a
        # record answers with the one its reply gave -- and a record holding
        # none, or none a reader can use, is no answer at all: nothing is
        # rebuilt from it.
        cases = (
            ("recorded", {_support.KEYS.split_blocker: _support.SPLIT_BLOCKER}, True),
            ("missing", {}, False),
            ("empty", {_support.KEYS.split_blocker: ""}, False),
            ("whitespace", {_support.KEYS.split_blocker: BLANK}, False),
            ("not text", {_support.KEYS.split_blocker: 7}, False),
        )
        for name, recorded, answered in cases:
            with self.subTest(case=name):
                run = _late_run_reading._read_late_run(PinnedState(state_data={
                    _support.KEYS.run_cycle_id: _support.CYCLE_ID,
                    _support.KEYS.source_sha: _support.CANDIDATE_SHA,
                    _support.KEYS.run_generation: _support.GENERATION_NUMBER,
                    _support.KEYS.verdict: str(LateVerdict.SINGLE),
                    **recorded,
                }))

                self.assertEqual(run.answers(_support.late_generation()), answered)
                if answered:
                    self.assertEqual(
                        _late_run_reading._recovered_adjudication(run).split_blocker,
                        _support.SPLIT_BLOCKER,
                    )


class LateResultBudgetTest(unittest.TestCase):
    """What an outcome may take of the comment it is written into.

    The comment is shared and bounded, so what is measured is the whole of
    what the write would produce -- and what it leaves behind matters as much,
    since the sentence the outcome earns has to be recorded there too.
    """

    def test_an_outcome_past_the_budget_is_refused(self) -> None:
        # Shortening it would record a question nobody asked or an
        # explanation nobody wrote; the caller is told it did not fit rather
        # than handed half an outcome.
        oversized = "x" * _session.MAX_RECORDED_BODY
        cases = (
            _late_result_models._LateAdjudication(
                verdict=LateVerdict.QUESTION,
                category=LateVerdictCategory.UNKNOWN,
                question=oversized,
            ),
            _late_result_models._LateAdjudication(
                verdict=LateVerdict.SINGLE, split_blocker=oversized,
            ),
        )
        for adjudication in cases:
            with self.subTest(verdict=adjudication.verdict):
                state = PinnedState()

                kept = _session._record_late_result(state, adjudication)

                self.assertFalse(kept)
                self.assertEqual(state.state_data, {})

    def test_what_the_comment_already_holds_counts(self) -> None:
        # A result small on its own can still be the one that pushes the
        # comment past what GitHub accepts, and finding that out from the
        # failed write means the agent has already been paid for.
        held = PinnedState(state_data={
            _support.KEYS.plan_pr_body: "p" * (_session.MAX_RECORDED_BODY - 100),
        })
        modest = _late_result_models._LateAdjudication(
            verdict=LateVerdict.SPLIT, children=SPLIT_CHILDREN,
        )

        self.assertTrue(
            _session._record_late_result(PinnedState(), modest),
        )
        self.assertFalse(_session._record_late_result(held, modest))
        self.assertNotIn(_support.KEYS.verdict, held.state_data)

    def test_no_verdict_pays_for_the_sentence_it_owes(self) -> None:
        # One budget, and every verdict is held to it. The park a `single`
        # earns is one nothing supersedes, while the refusal a smaller budget
        # would produce IS superseded -- so charging it for the sentence it
        # owes would buy another decomposer run against a candidate already
        # adjudicated and leave that `single` short of the park a human's
        # decision is owed on.
        crowded = {
            _support.KEYS.plan_pr_body: "p" * (_session.MAX_RECORDED_BODY - _ROOM_LEFT),
        }
        verdicts = (
            ("single", _late_result_models._LateAdjudication(verdict=LateVerdict.SINGLE)),
            ("split", _late_result_models._LateAdjudication(
                verdict=LateVerdict.SPLIT, children=SPLIT_CHILDREN,
            )),
        )

        for named, adjudication in verdicts:
            with self.subTest(verdict=named):
                self.assertTrue(_session._record_late_result(
                    PinnedState(state_data=dict(crowded)), adjudication,
                ))

    def test_a_park_sentence_has_room_left_over(self) -> None:
        # What that costs nothing, because it is written into the headroom the
        # outcome budget leaves under GitHub's own limit rather than out of
        # the budget itself.
        self.assertLessEqual(
            _session.MAX_RECORDED_BODY + _session.MAX_NOTICE_BODY,
            MAX_PINNED_BODY,
        )


class LateSessionLockTest(unittest.TestCase):
    """Which backend a later run lands on, and what it falls back to."""

    def test_an_unlocked_issue_uses_the_config(self) -> None:
        run = _late_run_reading._read_late_run(PinnedState())

        self.assertEqual(run.spec, config.DECOMPOSE_AGENT_SPEC)
        self.assertEqual(run.backend, config.DECOMPOSE_AGENT)
        self.assertEqual(run.extra_args, config.DECOMPOSE_AGENT_ARGS)
        self.assertEqual(run.role, _support.ROLE_DECOMPOSER)

    def test_a_locked_spec_outranks_the_config(self) -> None:
        state = PinnedState(state_data={_support.KEYS.agent: _support.LATE_SPEC})

        with patch.object(config, "DECOMPOSE_AGENT_SPEC", BACKEND_CODEX):
            run = _late_run_reading._read_late_run(state)

        self.assertEqual(run.spec, _support.LATE_SPEC)
        self.assertEqual(run.backend, _support.LATE_BACKEND)
        self.assertEqual(run.extra_args, _support.LATE_ARGS)

    def test_a_legacy_bare_backend_round_trips(self) -> None:
        run = _late_run_reading._read_late_run(
            PinnedState(state_data={_support.KEYS.agent: BACKEND_CODEX}),
        )

        self.assertEqual(run.backend, BACKEND_CODEX)
        self.assertEqual(run.extra_args, ())


class LateRunAnswersTest(unittest.TestCase):
    """When a recorded result is read instead of paying for another run."""

    def test_only_this_generation_and_commit(self) -> None:
        cases = (
            ("the recorded answer", _completed_run(), True),
            # A restart mints a fresh cycle and puts the generation counter
            # back where it started, so the counter alone would read one
            # cycle's verdict as the next one's.
            ("another cycle", _completed_run(cycle_id=_support.CYCLE_ID + 1), False),
            ("another generation", _completed_run(generation=2), False),
            ("another commit", _completed_run(source_sha=_support.OTHER_SHA), False),
            ("no commit at all", _completed_run(source_sha=""), False),
            ("no result yet", _completed_run(verdict=None), False),
        )
        for name, run, answered in cases:
            with self.subTest(case=name):
                self.assertEqual(run.answers(_support.late_generation()), answered)

    def test_an_incomplete_record_reads_unanswered(self) -> None:
        # A half-written outcome is worse than none: it would suppress the
        # next spawn and then have nothing to announce or create.
        cases = (
            ("a damaged verdict", {_support.KEYS.verdict: DAMAGED_VERDICT}),
            ("a question with no question", {
                _support.KEYS.verdict: str(LateVerdict.QUESTION),
                _support.KEYS.category: str(LateVerdictCategory.UNSAFE_SPLIT),
            }),
            ("a question with no category", {
                _support.KEYS.verdict: str(LateVerdict.QUESTION),
                _support.KEYS.question: ASKED,
            }),
            ("a question that is whitespace", {
                _support.KEYS.verdict: str(LateVerdict.QUESTION),
                _support.KEYS.category: str(LateVerdictCategory.UNSAFE_SPLIT),
                _support.KEYS.question: BLANK,
            }),
            ("a split with no manifest", {
                _support.KEYS.verdict: str(LateVerdict.SPLIT),
            }),
            ("a split whose manifest is not one", {
                _support.KEYS.verdict: str(LateVerdict.SPLIT),
                _support.KEYS.children: [{TITLE: FIRST_TITLE}],
            }),
        )
        for name, recorded in cases:
            with self.subTest(case=name):
                run = _late_run_reading._read_late_run(PinnedState(state_data={
                    _support.KEYS.run_cycle_id: _support.CYCLE_ID,
                    _support.KEYS.source_sha: _support.CANDIDATE_SHA,
                    _support.KEYS.run_generation: _support.GENERATION_NUMBER,
                    **recorded,
                }))

                self.assertFalse(run.answers(_support.late_generation()))

    def test_a_refused_manifest_is_no_answer(self) -> None:
        # The record is held to the rules its reply was: a slice nobody sized
        # would be created stating no size, and one whose dependency list is
        # missing or null would be released as having no prerequisites. So
        # the manifest reads back as none, and nothing is created from it.
        unstated = {TITLE: FIRST_TITLE, BODY: FIRST_BODY, _late_budget.ESTIMATE: _support.FIRST_ESTIMATE}
        cases = (
            ("a slice with no budget", recorded_child(estimated=None)),
            ("a budget that is not a count", {**recorded_child(), _late_budget.ESTIMATE: UNESTIMATED}),
            ("a missing dependency list", unstated),
            ("a null dependency list", {**unstated, DEPENDS_ON: None}),
        )
        for name, child in cases:
            with self.subTest(case=name):
                run = _late_run_reading._read_late_run(PinnedState(state_data={
                    _support.KEYS.run_cycle_id: _support.CYCLE_ID,
                    _support.KEYS.source_sha: _support.CANDIDATE_SHA,
                    _support.KEYS.run_generation: _support.GENERATION_NUMBER,
                    _support.KEYS.verdict: str(LateVerdict.SPLIT),
                    _support.KEYS.children: [recorded_child(SECOND_TITLE, SECOND_BODY), child],
                }))

                self.assertFalse(run.answers(_support.late_generation()))
                self.assertEqual(run.children, ())

    def test_a_budgeted_split_reads_back_whole(self) -> None:
        # The manifest the transaction creates children from, so the budget
        # each child issue states has to survive the record it is read out of.
        run = _late_run_reading._read_late_run(PinnedState(state_data={
            _support.KEYS.run_cycle_id: _support.CYCLE_ID,
            _support.KEYS.source_sha: _support.CANDIDATE_SHA,
            _support.KEYS.run_generation: _support.GENERATION_NUMBER,
            _support.KEYS.verdict: str(LateVerdict.SPLIT),
            _support.KEYS.children: [recorded_child()],
        }))

        self.assertTrue(run.answers(_support.late_generation()))
        self.assertEqual(run.children, (recorded_child(),))
        self.assertEqual(run.children[0][_late_budget.ESTIMATE], _support.FIRST_ESTIMATE)


if __name__ == "__main__":
    unittest.main()
