# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Analytics domain owners: the project-local JSONL sink and everything
downstream of it -- its append side, the opt-in trajectory sink beside it, the
observations an agent reply carries, and the replay into the operator's
Postgres target with the reads over it -- together with the owners they share:
the parse of the six knobs and the holder they are bound in, the record
envelope and locked line both sinks reach disk through, the one encoding of
the agent process a record names, and the by-age prune that bounds both JSONL
files. Callers import the owner they need, so this initializer binds nothing.
"""
