# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The package API the PyGithub client is reached through: the owners of each
GitHub surface -- labels, issues and the poll over them, pull requests,
reviews, comments, audit events, pinned durable state, and the report and
verification-artifact formats -- and the concrete ``GitHubClient`` composed
from their mixins. ``__all__`` publishes exactly that client and
``PinnedState``, bound from their defining owners; code that needs one domain
surface imports its owner directly, so nothing private is published here.
Binding the client loads its mixin chain, whose leaves import their sibling
owners as submodules rather than as names bound here -- a submodule binds on
the package even while this initializer runs -- so importing any owner first
never needs a name this module has not bound yet.
"""
from __future__ import annotations

from orchestrator.github import client as _client, pinned_state as _pinned_state

__all__ = (
    "GitHubClient",
    "PinnedState",
)

GitHubClient = _client.GitHubClient
PinnedState = _pinned_state.PinnedState
