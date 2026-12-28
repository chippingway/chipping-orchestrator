# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read-only Q&A on an operator-applied `question` label.
The package owns the tick that answers one: the closed-issue finalize, the
first round or the resume of a parked conversation on a human reply, the
session lock that keeps a multi-turn Q&A on one backend, the answer posted as
a comment with no branch pushed and no PR opened, the parks that catch a run
that wrote despite its read-only prompt, and the teardown of its scratch
checkout. This initializer binds nothing; callers import the owner they need.
"""
