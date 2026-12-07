# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Analytics observations an agent reply carries beside its workflow outcome.

Home of the shared kind, version and payload fields in an attachment header
and the decoder for task snapshots (``attachments``), the bounds the
telemetry copy of any text is held to (``bounds``), the redaction that masks
every credential in that copy before it is cut (``redaction``), the versioned
JSONL payloads observations and their diagnostics are written as
(``records``), and the best-effort recorder whose single failure boundary
covers decoding the supplied spans through append (``recorder``). The task
snapshot is the family recorded today: a developer's short description of its
task, bound to the requirements revision its prompt was handed and the
invocation that returned it.

The workflow's developer reply reader uses those header fields to locate candidates.
It owns the indentation, fences and exact header reserved from publication. It hands
the recorder the source invocation and original candidate spans. The recorder writes
observations to the analytics sink independently of the workflow's disposition.

Callers import the owner they need, so this initializer binds nothing.
"""
