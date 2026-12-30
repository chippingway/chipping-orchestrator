# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The redact-then-truncate pass every captured verify output goes through."""
from __future__ import annotations

from orchestrator.config import credentials as _credentials
from orchestrator.git.verification import models as _models

# What the budget is counted in. `_VERIFY_OUTPUT_BUDGET` is a byte count, and
# a character count would let multi-byte output run to four times it.
_OUTPUT_ENCODING = "utf-8"


def _truncate_verify_output(text: str) -> str:
    """Redact secrets, then keep the tail within `_VERIFY_OUTPUT_BUDGET` bytes.

    Redaction MUST happen before the truncation. `redact_secrets` replaces
    whole values, so the half of a secret the cut left would match nothing and
    leak.

    The tail typically carries the actual failure (stack trace, assertion
    diff, linter summary); the head is build noise.

    The budget is UTF-8 bytes, so the cut is taken on the encoded text: 4096
    emoji are 16384 bytes, and a tail of them keeps 1024. A character the cut
    lands inside loses its leading bytes, and the continuation bytes left over
    decode to nothing, so the tail opens on the first whole character rather
    than on a replacement mark. `surrogatepass` keeps a lone surrogate from
    raising while the text is measured; the cut drops it with the partial bytes.
    """
    if not text:
        return ""
    redacted = _credentials.redact_secrets(text)
    encoded = redacted.encode(_OUTPUT_ENCODING, errors="surrogatepass")
    if len(encoded) <= _models._VERIFY_OUTPUT_BUDGET:
        return redacted
    tail = encoded[-_models._VERIFY_OUTPUT_BUDGET:]
    return tail.decode(_OUTPUT_ENCODING, errors="ignore")
