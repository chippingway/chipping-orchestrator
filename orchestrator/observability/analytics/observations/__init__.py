# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Analytics observations an agent reply carries beside its workflow outcome:
the attachment vocabulary, the readers of task snapshots, review findings, and
finding scores, the bounds and credential redaction a telemetry copy of text
passes through, the versioned payloads those observations are written as, and
the best-effort recorders that append them to the analytics sink. Callers
import the owner they need, so this initializer binds nothing.
"""
