# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The receipt an ordinary split stamps into each child, and the adoption it lets a recovery make.

The slice a recovery looks for is the next one, the one a crash can leave
unrecorded, since the loop records each child before it creates another. A
parent whose attempt is not one `mint_attempt` could write leaves nothing to
look for.

What a receipt names, which one in a body counts, and which candidates are
adopted or refused are in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What an ordinary
re-decomposition holds its children to").
"""
from __future__ import annotations

import logging
import re
import secrets
from dataclasses import dataclass

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.issues import issue_is_closed
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.late_split.ancestry import LateAncestry
from orchestrator.workflow.stages.decomposition import (
    child_creation as _child_creation,
    replacement_lineage as _replacement_lineage,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

_RECEIPT = "<!--orchestrator-split-child:"

_BODY = "body"

# What the child cut for one slice of one split is looked up by: everything
# ahead of the lineage, which closes the index so slice 1 never reads as 10.
_LOOKUP = f"{_RECEIPT}issue={{issue}}:attempt={{attempt}}:index={{index}}:lineage="

_OWED = "{root}-{depth}-{cycle}-{generation}"

_NONE = "none"

# The shape `mint_attempt` writes, and so the only one a receipt is looked up
# by: a value of any other names no split this binary minted.
_ATTEMPT = re.compile("[0-9a-f]{16}")

_STRANDED = (
    "issue #{number} carries the receipt for slice {index} of this split and {why}, so it is neither adopted nor "
    "created again"
)

_CLOSED = "was closed before the split recorded it"

_MOVED = "was moved off the label a child is born with"

_UNATTRIBUTED = "its last whole receipt is not that one"

_AMBIGUOUS = "is one of {count} issues that do"

_RECORDED = "is already recorded as another slice's child"


# A receipt read whole, in the shape `receipt` writes: anything else -- a
# placeholder in prose quoting the format, a number edited out -- is no
# receipt, and claims no parent and no lineage.
_RECEIPT_READING = re.compile(
    rf"{re.escape(_RECEIPT)}issue=(?P<parent>\d+):attempt=[0-9a-f]{{16}}:index=\d+:lineage="
    rf"(?:{_NONE}|(?P<root>\d+)-(?P<depth>\d+)-(?P<cycle>\d+)-(?P<generation>\d+))-->",
)


@dataclass(frozen=True)
class Adoption:
    """The children a recovery holds a split to, and why it refused the next slice's candidate."""

    children: list
    stranded: str | None = None

    @classmethod
    def refused(cls, recorded: list, orphan: Issue, why: str) -> Adoption:
        """The register as it stands, beside the park sentence naming the candidate it could not take and why."""
        stranded = _STRANDED.format(number=orphan.number, index=len(recorded), why=why)
        return cls(list(recorded), stranded)


def mint_attempt() -> str:
    """A fresh random identity for one split."""
    return secrets.token_hex(8)


def receipt(issue: int, attempt: str, index: int, owed: LateAncestry | None) -> str:
    """The hidden receipt the child cut for one slice of one split is created carrying.

    `owed` is the lineage the split seeds that child with, its pointer aside,
    or None -- or the empty ancestry -- for a split that seeds none.
    """
    lineage = _NONE if owed is None or not owed.is_present else _OWED.format(
        root=owed.root_issue, depth=owed.lineage_depth, cycle=owed.cycle_id, generation=owed.generation,
    )
    return f"{_LOOKUP.format(issue=issue, attempt=attempt, index=index)}{lineage}-->"


def stamped(
    children: list, issue_number: int, attempt: str, lineage: _replacement_lineage.ReplacementLineage,
) -> list:
    """Every declared child with its receipt after its body, and any reuse instructions after that."""
    receipted = []
    for index, child in enumerate(children):
        stamp = receipt(issue_number, attempt, index, lineage.ancestry)
        sections = (child[_BODY], stamp, lineage.instructions)
        receipted.append({**child, _BODY: "\n\n".join(filter(None, sections))})
    return receipted


def final_receipt(body: object) -> str:
    """The last whole receipt in a body, as `receipt` writes one, or "" where it carries none."""
    if not isinstance(body, str):
        return ""
    readings = [reading.group(0) for reading in _RECEIPT_READING.finditer(body)]
    return readings[-1] if readings else ""


def adopt_unrecorded(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState, recorded: list,
) -> Adoption:
    """Record the child a crash left created and unrecorded, where one is found and may be adopted.

    The lookup walks the repository's issues in every state, the price of a marker
    nobody indexed. The adopted child is recorded -- and protected, where the
    lineage asked off the parent's record now points its children at a
    snapshot -- in its own parent write. A lineage that no longer points, or no
    longer proves, protects nothing here; the recovery that follows seeds or
    refuses the child on it.
    """
    attempt = state.get(_state._SPLIT_ATTEMPT)
    if not isinstance(attempt, str) or _ATTEMPT.fullmatch(attempt) is None:
        return Adoption(list(recorded))
    lookup = _LOOKUP.format(issue=issue.number, attempt=attempt, index=len(recorded))
    candidates = gh.find_issues_carrying(lookup)
    if not candidates:
        return Adoption(list(recorded))
    orphan = candidates[0]
    why = _unadoptable(gh, orphan, lookup, recorded)
    if len(candidates) > 1:
        why = _AMBIGUOUS.format(count=len(candidates))
    if why is not None:
        return Adoption.refused(recorded, orphan, why)
    log.warning(
        "issue=#%s adopting child #%s for slice %d: it was created and never recorded",
        issue.number, orphan.number, len(recorded),
    )
    state.set(_state._CHILDREN, [*recorded, orphan.number])
    _replacement_lineage.read_replacement_lineage(state, issue, spec).protect(state, orphan.number)
    gh.write_pinned_state(issue, state)
    return Adoption(state.get(_state._CHILDREN))


def _unadoptable(gh: GitHubClient, orphan: Issue, lookup: str, recorded: list) -> str | None:
    """Why an issue carrying the next slice's receipt may not be adopted as its child, or None.

    A closed or relabelled candidate is one a human acted on, and is left to
    them.
    """
    if not final_receipt(getattr(orphan, _BODY, None)).startswith(lookup):
        return _UNATTRIBUTED
    if orphan.number in recorded:
        return _RECORDED
    if issue_is_closed(orphan):
        return _CLOSED
    if gh.workflow_label(orphan) != _child_creation._child_initial_labels()[0]:
        return _MOVED
    return None
