# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a recovered change request posted and handed on, read back for `disposed_verdict_test_support`'s issue.

A case reads back
what was posted (`posted`), what the developer was resumed on (`handed`), and
what a `/orchestrator continue` replaying that post quoted (`quotes`).
"""
from __future__ import annotations

from orchestrator.workflow.engine import (
    messages as _messages,
    prompts as _prompts,
    review_verification_models as _verification_models,
)
from tests.workflow.stages.validating import disposed_verdict_test_support as _disposed


def posted(case) -> tuple:
    """The findings each feedback post on `case`'s pull request quotes, oldest first."""
    return _disposed.handed_on(case, "")[0]


def handed(case, prompted: str, findings: str) -> tuple:
    """The findings `case`'s feedback posts quote, oldest first, and whether `prompted` hands on `findings`.

    `prompted` is the prompt a developer was resumed on, which hands `findings`
    on only where it is the fix prompt quoting exactly them.
    """
    return posted(case), _prompts._build_fix_prompt(findings) in prompted


def quotes(prompted: str, findings: str) -> tuple:
    """Whether the replay `prompted` quotes `findings` whole, and whether it carries a verification marker.

    A replay quotes each comment it carries as one blockquote, so `findings`
    stand in it as their own lines quoted. Every declaration opens on a
    marker, so a prompt carrying none quotes no declaration.
    """
    declares = _verification_models._VERIFICATION_MARKER_PREFIX in prompted
    return _messages._as_blockquote(findings).removeprefix("> ") in prompted, declares
