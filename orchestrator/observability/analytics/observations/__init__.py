# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Analytics observations an agent reply carries beside its workflow outcome.

Home of the shared kind, version and payload fields in an attachment header
and the decoder for task snapshots (``attachments``), the bounds the
telemetry copy of any text is held to (``bounds``), the redaction that masks
every credential in that copy before it is cut (``redaction``), the versioned
JSONL payloads observations and their diagnostics are written as
(``records``), the numbered-item reader of a reviewer's feedback
(``findings``) and the review batch payloads (``reviews``), and the
best-effort recorder whose single failure boundary covers decoding the
supplied spans through append (``recorder``). The task snapshot is a
developer's short description of its task, bound to the requirements revision
its prompt was handed and the invocation that returned it; the review batch
is one live reviewer's verdict and the numbered findings of its feedback. The
scores a developer gives the findings its prompt delivered are read
(``assessments``) and recorded (``assessment_recording``) the same way.

The workflow's developer reply reader uses those header fields to locate candidates.
It owns the indentation, fences and exact header reserved from publication. It hands
the recorder the source invocation and original candidate spans; its verdict
disposition hands it a returned review. The recorder writes
observations to the analytics sink independently of the workflow's disposition.

Callers import the owner they need, so this initializer binds nothing.
"""
