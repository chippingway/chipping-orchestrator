# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The record a squash hands back, in the three shapes it can end in.

What a held squash leaves on the branch, and how the four places a failed one leaves it in
are told apart, are in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
"""
from __future__ import annotations

from dataclasses import dataclass

# The four places a failed squash can leave the branch, named because the
# notice behind one is what an operator acts on. INTACT is also the default, for
# a failure with no collapse recorded: it aborted before anything destructive or
# restored what it rewound.
BRANCH_INTACT = "intact"

BRANCH_COLLAPSED = "collapsed"

BRANCH_BURIED = "buried"

BRANCH_UNKNOWN = "unknown"


@dataclass(frozen=True)
class _SquashOutcome:
    """What one squash-and-publish did.

    `success` is a branch that went out, or one with no rewrite to make. `count`
    is how many commits the one commit `sha` replaced: 0 where nothing was
    rewritten, and 1 where the branch was rewritten for its SUBJECT alone.

    A failure carries the `error` its caller parks with, and `standing` says
    which of the four places it leaves the branch in.

    `held` is neither: the gate took the issue out of this caller's hands, so
    the caller must neither park over the gate's own answer nor carry on with a
    handoff.
    """

    success: bool = False
    sha: str | None = None
    count: int = 0
    error: str | None = None
    held: bool = False
    standing: str = BRANCH_INTACT
