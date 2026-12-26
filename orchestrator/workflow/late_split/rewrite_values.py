# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Rewrite vocabulary, frozen authorization values, and valid entry stages.

Kinds, phases, and proof values are persisted wire strings. A recognized
kind also needs a stage that produces it; the pair is the authorization
boundary, including the state graph's own base-refresh stage set. The rotation
these values describe is in `docs/state-machine.md#pinned-state` ("Exemption
identity and rotation").
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from orchestrator.workflow.state import WorkflowLabel
from orchestrator.workflow.transitions import rebased_by_the_base_refresh


class LateRewriteKind(StrEnum):
    """Which rewrite of its own the workflow may carry an exemption over."""

    SQUASH = "squash"
    AUTO_CLEAN_REBASE = "auto_clean_rebase"
    CONFLICT_REBASE = "conflict_rebase"


# Which stages each kind is entered from.
#
# Every member also publishes onto a pull request the remote already carries,
# which is the predicate the entry a rewrite is made under was frozen against
# -- so this is the narrower of the two questions and never admits a record
# that one would refuse.
_ENTERED_FROM: Mapping[LateRewriteKind, frozenset] = MappingProxyType({
    LateRewriteKind.SQUASH: frozenset((WorkflowLabel.VALIDATING,)),
    LateRewriteKind.CONFLICT_REBASE: frozenset(
        (WorkflowLabel.RESOLVING_CONFLICT,),
    ),
})


def entered_from(
    kind: LateRewriteKind | None, stage: WorkflowLabel | None,
) -> bool:
    """Whether this stage is one that makes this kind of rewrite.

    The cross-field question, asked in one place so the reader and the writer
    cannot answer it differently.

    The refresh's own rebase is asked of the stages that refresh DRIVES rather
    than of a set spelled here, since what its evidence names is whichever of
    them the issue was on when the base moved.

    False for a kind this build does not authorize, which is the same answer
    the kind's own check gives: there is no stage that makes a rewrite nothing
    here knows how to make.
    """
    if kind == LateRewriteKind.AUTO_CLEAN_REBASE:
        return rebased_by_the_base_refresh(stage)
    return stage in _ENTERED_FROM.get(kind, frozenset())


class LateRewriteProof(StrEnum):
    """Which reading proved the push a transfer was settled on had landed."""

    PUSHED = "pushed"
    ALREADY_PUBLISHED = "already_published"


class LateRewritePhase(StrEnum):
    """How far the transfer this record authorizes got."""

    AUTHORIZED = "authorized"
    PUBLISHED = "published"


@dataclass(frozen=True)
class LateRewrite:
    """One rewrite a caller made of work a pull request already carries.

    The evidence a transfer is granted on, handed in by the owner that made
    the rewrite.

    The same record is what goes down on the pinned comment once a permit is
    granted, so what a later reader is held to is exactly what the grant was
    taken over rather than a second spelling of it.
    """

    kind: LateRewriteKind | None = None
    from_sha: str = ""
    from_base_sha: str = ""
    to_sha: str = ""
    to_base_sha: str = ""
    pr_number: int = 0
    source_stage: WorkflowLabel | None = None
    lease: str = ""


@dataclass(frozen=True)
class LateRewriteAuthorization:
    """One granted transfer, once every field of it proved out.

    Handed out whole or not at all, so nothing downstream has to decide what
    half of one means.

    The `fingerprint` is what the permission was granted OVER, and it is
    handed out to be compared: a caller re-deriving the contribution holds
    this digest to its own reading rather than carrying it forward, since a
    digest nobody checks is one a grant would quietly rewrite. And
    `fingerprint_format` travels with it because two digests taken under
    different rules are not comparable.
    """

    rewrite: LateRewrite
    phase: LateRewritePhase
    fingerprint: str
    fingerprint_format: int
