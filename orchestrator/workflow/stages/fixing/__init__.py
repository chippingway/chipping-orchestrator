# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The developer fix loop behind `workflow:fixing`, which `in_review` hands a
pull request to when a human answers it and `workflow:validating` when its
reviewer requests changes, two routes `pending_fix_at` tells apart. It owns the
rescan of unread feedback, the batch `/orchestrator continue` replays, what a
parked tick may do, the developer resume and the settlement of what it
delivered, the report that resume finishes on, the recovery of a report a crash
or a hold left unfinished, and the hand-back to review. Callers import the
owner they need, so this initializer binds nothing.
"""
