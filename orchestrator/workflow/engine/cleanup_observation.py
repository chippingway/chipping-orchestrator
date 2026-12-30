# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Decide whether a cleanup pass's observed close is kept once the pass has run.

Which endings keep it, and why, are in `docs/state-machine.md#stage-handlers`
("Closed-owner cleanup sweep").
"""
from __future__ import annotations

import contextlib

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.workflow.engine import dispatch_closure as _dispatch_closure, observations
from orchestrator.workflow.stages.decomposition import late_close_reading as _late_close_reading

_PASS_FAILED = "the pass that took it failed before marking anything"
_ENDING_UNFINISHED = "the ending it ran is owed under no label the sweep asks for"


@contextlib.contextmanager
def _cleanup_observation(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue_number: int,
):
    """Hold one cleanup's observation until the pass has actually run it.

    A pass that raises hands the observation back before the exception goes on,
    since it may have marked nothing. One that RETURNS is asked what it left,
    because returning is not finishing (`_kept_cleanup_reading`).
    """
    try:
        yield
    except Exception:
        _dispatch_closure._deferred_cleanup(gh, spec, issue_number, _PASS_FAILED)
        raise
    _kept_cleanup_reading(gh, spec, issue_number)


def _kept_cleanup_reading(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue_number: int,
) -> None:
    """Keep a returned cleanup's reading unless `late_close_reading._cleanup_settled` releases it.

    Re-latched before the question rather than after the answer, since the
    answer is a request that can fail, and `fresh`, since it decides the
    reading anew. What that leaves at worst is a latch over an owner with
    nothing left to end, which a later cleanup pass settles.
    """
    observations.observe_close(spec.slug, issue_number, fresh=True)
    settled = _late_close_reading._cleanup_settled(gh, spec, issue_number)
    if settled:
        observations.settle_close(spec.slug, issue_number)
    elif settled is not None:
        _dispatch_closure._said_deferred(spec, issue_number, _ENDING_UNFINISHED)
