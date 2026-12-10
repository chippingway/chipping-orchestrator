# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One issue's reviews, the developer's answers to them, and every run's exit, as the producers write them.

Each process is charged its own ordinal, one per step, its run exiting right
after it wrote:

1. the implementer's task snapshot, and a scores line nobody asked it for;
2. reviewer round one (`REVIEWS[0]`), two findings, beside a copy of its first
   finding at an observation version no current producer writes;
3. a developer scoring both, beside a copy of its first score whose `source` is
   a JSON string rather than the object the writer writes;
4. a second developer answering the same review, one explanation cut at its
   bound and the other item left unscored;
5. reviewer round two, whose first finding reads exactly as round one's;
6. a developer writing no line at all, its run recorded by a build that
   stamped no invocation;
7. an approval numbering no finding;
8. a review whose append was cut after its first finding, the next line torn;
9. a developer scoring that review, whose append kept one score, and whose run
   failed;
10. a review none of whose lines arrived, its run recorded all the same;
11. a developer scoring only the second item of that review, whose append kept
    that score alone, and whose run timed out;
12. a reviewer whose receipt digest failed to compute, its batch naming no review.

Last, the reviewer of round one records it again, as a recording repeated
after a restart would.
"""
from __future__ import annotations

import json

from orchestrator.observability.analytics.invocation_identity import invocation_fields
from orchestrator.observability.analytics.observations import records
from tests.observability.analytics.query.usefulness_producers import ProducedLog, invocation

IMPLEMENTER = "implementer"

REVIEWER = "reviewer"

DEVELOPER = "developer"

# A receipt digest is a SHA-256 hex digest.
_DIGEST_CHARS = 64

# The receipt digest of rounds one to four, then of the review whose lines never arrived.
REVIEWS = tuple(digit * _DIGEST_CHARS for digit in "12345")

DESCRIPTION = "Adds the foo flag."

# The finding rounds one and two both open on, and round one's feedback.
REPEATED_FINDING = "Validate the flag before it is read."

FIRST_FEEDBACK = f"1. {REPEATED_FINDING}\n2. Document the flag.\n"

# An explanation longer than a record keeps.
LONG_EXPLANATION = "Exactly the bug a user would hit first. " * 100

# The two processes charged past ten: the developer answering the review whose
# lines never arrived, and the reviewer whose receipt digest failed.
ORPHAN_DEVELOPER = 11

UNNAMED_REVIEWER = 12

_SCORES = "ANALYTICS: finding-assessments v1"

# A scores line scoring one item: the implementer's stray line, nobody having asked.
ONE_SCORE = f'{_SCORES} {{"1": {{"score": 4, "explanation": "Real."}}}}'

_BOTH = f'{_SCORES} {{"1": {{"score": 4, "explanation": "Real."}}, "2": {{"score": 2, "explanation": "Minor."}}}}'

_CUT = f'{_SCORES} {{"1": {{"score": 5, "explanation": "{LONG_EXPLANATION}"}}, "2": {{"explanation": "Unsure."}}}}'

_FAIR = '{"score": 3, "explanation": "Fair."}'

_THREE = f'{_SCORES} {{"1": {_FAIR}, "2": {_FAIR}, "3": {_FAIR}}}'

_ORPHANED = f'{_SCORES} {{"2": {{"score": 1, "explanation": "Noise."}}}}'

_STRING_SOURCE = json.dumps(invocation_fields(invocation(3)))


def produced_lines(log: ProducedLog) -> list[str]:
    """Drive every step into `log`; the lines it holds afterwards."""
    _round_one(log)
    _round_one_answers(log)
    _round_two(log)
    _partial_rounds(log)
    _unnamed_round(log)
    log.review(2, REVIEWS[0], FIRST_FEEDBACK)
    return log.lines


def _round_one(log: ProducedLog) -> None:
    log.snapshot(1, DESCRIPTION)
    log.assess(1, None, 0, ONE_SCORE)
    log.exited(1, IMPLEMENTER)
    log.review(2, REVIEWS[0], FIRST_FEEDBACK)
    log.copied(-2, observation_version=records.OBSERVATION_VERSION + 1)
    log.exited(2, REVIEWER)


def _round_one_answers(log: ProducedLog) -> None:
    log.assess(3, REVIEWS[0], 2, _BOTH)
    log.copied(-2, source=_STRING_SOURCE)
    log.exited(3, DEVELOPER)
    log.assess(4, REVIEWS[0], 2, _CUT)
    log.exited(4, DEVELOPER)


def _round_two(log: ProducedLog) -> None:
    log.review(5, REVIEWS[1], f"1. {REPEATED_FINDING}\n2. Rename the option.\n")
    log.exited(5, REVIEWER)
    log.assess(6, REVIEWS[1], 2, "")
    log.exited(6, DEVELOPER, identified=False)
    log.review(7, REVIEWS[2], "Looks good.", verdict="approved")
    log.exited(7, REVIEWER)


def _partial_rounds(log: ProducedLog) -> None:
    log.review(8, REVIEWS[3], "1. One.\n2. Two.\n3. Three.\n")
    log.keep(2, torn=True)
    log.exited(8, REVIEWER)
    log.assess(9, REVIEWS[3], 3, _THREE)
    log.keep(1)
    log.exited(9, DEVELOPER, exit_code=1)


def _unnamed_round(log: ProducedLog) -> None:
    log.review(10, REVIEWS[4], "1. Four.\n2. Five.\n")
    log.keep(0)
    log.exited(10, REVIEWER)
    log.assess(ORPHAN_DEVELOPER, REVIEWS[4], 2, _ORPHANED)
    log.keep(1)
    log.exited(ORPHAN_DEVELOPER, DEVELOPER, timed_out=True)
    log.review(UNNAMED_REVIEWER, None, "1. Six.\n")
    log.exited(UNNAMED_REVIEWER, REVIEWER)
