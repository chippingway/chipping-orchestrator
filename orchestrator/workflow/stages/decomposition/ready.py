# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What `ready` decides before anything implements: whether the requirements still read as the baseline says.

The decision, the reroute, and what a hold or a write that did not stand leaves for the next tick
are in `docs/state-machine.md#_handle_ready-label-workflowready--workflowimplementing`
("`_handle_ready`").
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    content_hash as _content_hash,
    drift as _drift,
    report_commits as _commits,
)
from orchestrator.workflow.stages.decomposition import (
    drift as _decomposition_drift,
    ready_handoff as _handoff,
    ready_notice as _notice,
    ready_readings as _readings,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel

# Every field the reset wipes. A parent its children all finished reaches
# `ready` still carrying their register, which the next `decomposing` tick's
# half-finished recovery would otherwise read as a crashed split and flip back
# to `blocked` without running the decomposer. Each is decided on as well as
# owned: one staged as the claimed reading already spelled it is no move of the
# write's, and a record a human moved there since would otherwise ride the
# reset unread.
_WIPED = frozenset((
    "decomposer_session_id",
    _state._CHILDREN,
    "dep_graph",
    *_decomposition_drift._SPLIT_MARKERS,
    _pinned_keys.AWAITING_HUMAN,
    _pinned_keys.PARK_REASON,
))

# The reroute: the reset, the baseline it records, and the marker saying the
# relabel is owed, decided on what the decision read and on what it wipes. The
# consumer ledger the accounting extends is the tick's own move, owned with it.
_REROUTING = _commits.ReportWrite(
    owned=_WIPED | {_pinned_keys.USER_CONTENT_HASH, _state._READY_REROUTE},
    decided_on=_handoff.DECIDED_ON | _WIPED,
)


def enters(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
) -> None:
    """Reroute `issue` to `decomposing` or hand it to implementation, off its claimed, admitted reading `state`.

    A reroute whose marker still stands is finished instead (`_relabels`), with
    nothing compared or reset again and no pinned write. A hold already standing, or
    an issue or a thread the first readings could not take, stops either ahead of any
    effect; a later reading that fails stops only what is behind it.
    """
    fetched = _readings.fresh(gh, issue)
    comments = None if fetched is None else _readings.thread(gh, fetched, state)
    if comments is None:
        return
    owed = state.get(_state._READY_REROUTE)
    if owed is None:
        fingerprint, unbaselined = _compared(gh, fetched, state, comments)
        if fingerprint is None:
            fingerprint = _handoff.hands_off(gh, spec, fetched, state, comments)
        if fingerprint is None:
            return
        owed = _reset(gh, fetched, state, fingerprint, unbaselined=unbaselined)
        if owed is None:
            return
    _relabels(gh, fetched, state, owed, comments)


def _compared(
    gh: GitHubClient, issue: Issue, state: PinnedState, comments: list,
) -> tuple[str | None, bool]:
    """The fingerprint a reroute records, and whether no baseline stood; None where the requirements read unchanged.

    Taken off `comments`, the decision's reading of the thread. A child whose
    record carries no baseline is fingerprinted without being compared.
    Anything else is the drift check's answer over that reading: a first
    baseline, or one an observed reading confirmed, it stages on `state` for
    the handoff's own checkpoint.
    """
    if _state._names_an_issue(state.get(_state._PARENT_NUMBER)) and _content_hash.unbaselined(state):
        ids = _comments._orchestrator_ids(state)
        return _content_hash._compute_user_content_hash(issue, ids, comments=comments), True
    return _drift._detect_user_content_change(gh, issue, state, reading=comments), False


def _reset(
    gh: GitHubClient, issue: Issue, state: PinnedState, current: str, *, unbaselined: bool,
) -> dict | None:
    """Land the reroute's reset to `current` with its marker; the marker, or None unconfirmed.

    A hold found ahead of the write (`ready_readings.held`) writes nothing, and withholds the tick's
    state as `ready_handoff.lands` does over a write it does not confirm. One applied behind that
    reading can leave the reset recorded.
    """
    owed = _notice.minted(_decomposition_drift._account_discarded(gh, issue, state), unbaselined=unbaselined)
    state.set(_pinned_keys.USER_CONTENT_HASH, current)
    _decomposition_drift._clear_decomposition_manifest(state)
    state.set(_state._READY_REROUTE, owed)
    if _readings.held(gh, issue):
        state.withheld = True
        return None
    if not _handoff.lands(issue, _commits.ReportCommit(gh, issue, state), _REROUTING, "reroute"):
        return None
    return owed


def _relabels(gh: GitHubClient, issue: Issue, state: PinnedState, owed: object, comments: list) -> None:
    """Relabel `issue` to `decomposing` for the reroute recorded as `owed`, and say its notice where none is said.

    A hold read ahead of the relabel stops it with nothing relabelled or said;
    one the notice's own reading finds (`ready_notice.says`) stops the notice.
    """
    current = _readings.fresh(gh, issue)
    if current is None:
        return
    gh.set_workflow_label(current, WorkflowLabel.DECOMPOSING)
    _notice.says(gh, current, state, owed, comments)
