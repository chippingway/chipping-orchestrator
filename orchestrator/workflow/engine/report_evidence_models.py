# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one reading of the world says about finishing a report transaction.

Four answers rather than two, because what a refusal is OWED differs. PROVED is
the only one that licenses a publication, and the pull request a reading proved
travels with it, since a publication made against another reading would reopen
the window this evidence closes. HOLD is a reading nobody could take or believe,
for the next tick to ask again. DEFER refuses for something structural, which a
route behind this evidence, or a human, clears. ENDED is the pull request being over.

What each answer comes to is in `docs/state-machine.md#pinned-state` ("The
developer-report transaction").
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class ReportEvidenceVerdict(StrEnum):
    """Which of the four answers one reading gave."""

    PROVED = "proved"
    HOLD = "hold"
    DEFER = "defer"
    ENDED = "ended"


@dataclass(frozen=True)
class ReportEvidence:
    """One reading, what it refused for, and the pull request it proved.

    `refusal` is the sentence a log or a park quotes, naming the reading that
    failed.
    """

    verdict: ReportEvidenceVerdict
    refusal: str = ""
    pull_request: Any = None

    @property
    def proved(self) -> bool:
        """Whether this reading licenses the transaction to complete."""
        return self.verdict is ReportEvidenceVerdict.PROVED

    @property
    def holds(self) -> bool:
        """Whether this reading stops the tick rather than letting it carry on."""
        return self.verdict is ReportEvidenceVerdict.HOLD

    @property
    def ended(self) -> bool:
        """Whether this reading found the pull request over."""
        return self.verdict is ReportEvidenceVerdict.ENDED
