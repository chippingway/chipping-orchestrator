# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The label an in-flight generation pins, and the two ways it is taken away.

An oversized committed candidate is adjudicated under `workflow:decomposing`,
and while that is open the label is not a state anything else may set. Both
ways it can be moved are the same move dressed differently, and both amount to
publishing the candidate without adjudicating it -- which is the one outcome
the whole size gate exists to prevent.

Why the kill switch and a hand relabel are refused while a generation is live,
and why a revision measured back under the ceiling goes to publication
instead, is in `docs/workflow.md#the-size-gate-and-the-late-adjudication`
("What the humans can still change while a candidate is frozen") and
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing`.

The pinned comment every one of those questions is asked of is the
dispatcher's own reading, taken here under the writer claim its dispatch seam
holds, and it answers None -- a refusal -- for a comment it could not read and
for one admission refuses, so no dispatch guard is asked about a record nobody
read.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import comments as _comments, record_admission as _record_admission
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# What the dispatcher does with a record admission refuses.
_DISPATCH_REFUSED = "refusing to dispatch it and leaving the issue as it stands"

_RESTORED_NOTICE = (
    "{mentions} :lock: this issue's committed implementation is still being "
    "adjudicated for its size ({additions} added lines against a ceiling of "
    "{threshold}), so it has been put back on `{label}`. Relabelling does not "
    "decide that question -- close the issue, or answer the adjudication, to "
    "settle it."
)


def _adjudication_is_live(generation: LateGeneration) -> bool:
    """Whether a generation is one nothing outside this mode may decide.

    An issue that never entered the gate and a cancelled cycle are free to be
    routed and relabelled like any other -- there is no open question about
    either. Everything else turns on two answers, and a candidate measured at
    or below its ceiling is only the first of them.

    The second is an owner read this generation still owes.
    """
    if not generation.is_present or generation.cancelled:
        return False
    return generation.is_oversized or generation.owner_check_pending


def _adjudicating(state: PinnedState) -> bool:
    """Whether this issue's own record has a live adjudication on it.

    The one thing that makes `workflow:decomposing` a state this issue is IN
    rather than a label it happens to be wearing, which is why the dispatcher
    asks it before stepping its guards aside for that label. A child of a
    split closed while it was being decomposed comes back on the same label
    with no generation of its own at all, and the label alone cannot tell the
    two apart.
    """
    return _adjudication_is_live(_late_state.read_late_generation(state))


def _refuses_disabled_route(state: PinnedState) -> bool:
    """Whether `DECOMPOSE=off` may not route this issue to implementation.
    """
    return _adjudicating(state)


def _settles_to_implementing(state: PinnedState) -> bool:
    """Whether this issue's size question is answered and small.

    Read off the measurement rather than off the label or the phase, because
    that is the only field that says the question was asked and answered: a
    restart's fresh cycle carries an identity and no candidate at all, and it
    IS waiting to be decomposed. A cancelled cycle is the dispatcher's ending
    to run and is not settled by anything here.
    """
    generation = _late_state.read_late_generation(state)
    if not generation.is_present or generation.cancelled:
        return False
    if not generation.candidate_sha or generation.additions is None:
        return False
    return not generation.is_oversized


def _restore_decomposing_label(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Put a hand-relabelled in-flight generation back, and say so once.

    Returns whether anything was done. The notice tracks its own comment id on
    the pinned state in memory, as every posted comment does, so a caller told
    True and staging nothing else of its own still owes a write.

    The label is read off the issue rather than assumed: a generation that is
    live and already on `workflow:decomposing` is the normal case, on every
    tick, and it must cost neither a comment nor a label write.

    The write goes out unguarded and BEFORE the notice.
    """
    generation = _late_state.read_late_generation(state)
    if not _adjudication_is_live(generation):
        return False
    if gh.workflow_label(issue) == WorkflowLabel.DECOMPOSING:
        return False
    log.warning(
        "issue=#%d was relabelled while its oversized candidate %s was under "
        "adjudication; restoring %s",
        issue.number, generation.candidate_sha, WorkflowLabel.DECOMPOSING,
    )
    gh.set_workflow_label(issue, WorkflowLabel.DECOMPOSING, guarded=False)
    _comments._post_issue_comment(
        gh, issue, state,
        _RESTORED_NOTICE.format(
            mentions=config.HITL_MENTIONS,
            additions=generation.additions,
            threshold=generation.threshold,
            label=WorkflowLabel.DECOMPOSING,
        ),
    )
    return True


def _dispatch_state(gh: GitHubClient, issue: Issue) -> PinnedState | None:
    """The pinned comment the dispatcher's guards read, or None if it could not or may not.

    None is a refusal, not an absence, and every caller treats it as one --
    for a comment it could not read and for a record admission refuses alike.
    """
    try:
        state = gh.read_pinned_state(issue)
    except Exception:
        log.exception(
            "issue=#%s pinned state could not be read; refusing to dispatch "
            "it rather than risk publishing an unadjudicated candidate",
            getattr(issue, "number", "?"),
        )
        return None
    if _record_admission.refuses(state, _DISPATCH_REFUSED):
        return None
    return state


def _holds_the_label(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Whether a live adjudication forbids the label this issue now wears.

    The repair rides with the refusal: the label is put back where the
    adjudication left it, and a write that fails still refuses.
    """
    if not _adjudicating(state):
        return False
    try:
        restored = _restore_decomposing_label(gh, issue, state)
    except Exception:
        log.exception(
            "issue=#%d could not be put back on %s; refusing to dispatch it "
            "while its candidate is under adjudication",
            issue.number, WorkflowLabel.DECOMPOSING,
        )
        return True
    if restored:
        gh.write_pinned_state(issue, state)
    return restored
