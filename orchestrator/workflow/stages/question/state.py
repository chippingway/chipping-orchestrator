# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The park reasons, pinned-state keys, notice wording, and run identity the question owners share.

The reasons and keys are a current format
(`docs/contracts.md#c-03-persisted-and-externally-consumed-formats`). The `question_` prefix is
matched from outside this package as well, by the guard `workflow/stages/implementing/` puts on
a relabel from this stage to its own. `_UNSAFE_QUESTION_PARKS` are the parks whose worktree is
kept to inspect.
"""
from __future__ import annotations

_QUESTION_STAGE = "question"

_ROUTE_QUESTION_ROUND = "question_round"

_ROUTE_QUESTION_RESUME = "question_resume"

_QUESTION_AGENT_KEY = "question_agent"

_QUESTION_SESSION_KEY = "question_session_id"

# What every park notice of this stage opens on, after the HITL mentions, and
# the fixed wording each of the five carries around its free parts: the two
# that carry a count are spelled on both sides of it. The reply reader matches
# a whole notice by the same wording (`session._NOTICE`).
_NOTICE_OPENING = "question agent "

_NOTICE_LEFT = f"{_NOTICE_OPENING}left "

_NOTICE_LEFT_TAIL = (
    " uncommitted change(s) but this stage is read-only; refusing to push. "
    "Reset the worktree before resuming."
)

_NOTICE_SILENT = (
    f"{_NOTICE_OPENING}produced no output (likely a session-resume failure); "
    "manual intervention needed."
)

_NOTICE_RESPONDED = f"{_NOTICE_OPENING}responded:\n\n"

_NOTICE_TIMED_OUT = f"{_NOTICE_OPENING}timed out after "

_NOTICE_TIMED_OUT_TAIL = (
    "s; manual intervention needed. The per-issue worktree is left intact for inspection."
)

_NOTICE_COMMITTED = (
    f"{_NOTICE_OPENING}committed in the worktree but this stage is read-only; "
    "refusing to push. Reset the worktree before resuming."
)

# The label the silent notice's stderr block goes out under, which
# `session._NOTICE` matches the block's label and exit-code lines by.
_DIAGNOSTICS_LABEL = "Question agent"

_QUESTION_ANSWER = "question_answer"

_QUESTION_COMMITS = "question_commits"

_QUESTION_DIRTY = "question_dirty"

_QUESTION_SILENT = "question_silent"

_QUESTION_TIMEOUT = "question_timeout"

_UNSAFE_QUESTION_PARKS = frozenset((
    _QUESTION_TIMEOUT, _QUESTION_COMMITS, _QUESTION_DIRTY,
))
