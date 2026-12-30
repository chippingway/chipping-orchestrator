# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The references a published commit subject is left ending in.

Only the trailing RUN of references is read. A number inside the subject's
text is prose the author wrote, and a reference to anything other than the
tracked issue or the current pull request is somebody else's link -- both are
kept, ahead of the single reference `_subject_with_pr_reference` ends the line
in. Why the line keeps exactly that one is in
`docs/configuration.md#cadence-and-budgets` (`PR_REF_IN_SUBJECT`). This owner
reads no git, no GitHub, and no configuration.
"""
from __future__ import annotations

import re

# The whole trailing run of references, taken as one: a subject ends in as
# many as its writers appended, and only the run at the very end is the
# orchestrator's to rewrite. The separating whitespace is required, so a
# `subject(#12)` written without it is text rather than a reference.
_TRAILING_REFERENCES_RE = re.compile(r"(?:\s+\(#\d+\))+$")

# The number inside one reference of that run.
_REFERENCE_NUMBER_RE = re.compile(r"\(#(\d+)\)")


def _split_trailing_references(subject: str) -> tuple[str, tuple[int, ...]]:
    """`subject` split into the text before its trailing references and them.

    The whitespace around the references is in neither half.
    """
    stem = (subject or "").rstrip()
    run = _TRAILING_REFERENCES_RE.search(stem)
    if run is None:
        return stem, ()
    numbers = _REFERENCE_NUMBER_RE.findall(run.group())
    references = tuple(int(number) for number in numbers)
    return stem[:run.start()], references


def _subject_ending_in_references(stem: str, references: list[int]) -> str:
    """`stem` ended in `references`, one space before each."""
    return "".join((stem, *(f" (#{number})" for number in references)))


def _subject_without_issue_reference(
    subject: str, issue_number: int | None,
) -> str:
    """`subject` with the tracked issue dropped from its trailing references.

    Nothing is appended in its place. Any other reference is kept, one space
    ahead of it, and whitespace at the end is dropped. No tracked issue at all
    removes no reference.
    """
    stem, references = _split_trailing_references(subject)
    return _subject_ending_in_references(
        stem, [number for number in references if number != issue_number],
    )


def _subject_with_pr_reference(
    subject: str, pr_number: int, issue_number: int | None = None,
) -> str:
    """`subject` normalized to end in exactly one ` (#<pr_number>)`.

    The tracked issue's reference is dropped wherever it sits in the trailing
    run. Every other reference stays in the order it was written, ahead of this
    pull request's, and references to this pull request itself collapse to the
    single one the line ends in. Reapplying this to its own result changes
    nothing.
    """
    stem, references = _split_trailing_references(subject)
    unrelated = [
        number for number in references
        if number not in {issue_number, pr_number}
    ]
    return _subject_ending_in_references(stem, [*unrelated, pr_number])


def _subject_owes_the_reference(
    subject: str, pr_number: int | None, issue_number: int | None = None,
) -> bool:
    """Whether normalizing `subject` would change it at all.

    Answered by the normalization above rather than by a pattern of its own, so
    what counts as already published cannot drift from what a rewrite would
    write. Trailing whitespace alone owes nothing, and neither does any subject
    where there is no pull request.
    """
    if pr_number is None:
        return False
    written = (subject or "").rstrip()
    normalized = _subject_with_pr_reference(written, pr_number, issue_number)
    return normalized != written
