# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The generic typed-value readers, owned below every layer that reads a recorded field.

``pinned_formats`` holds what a whole git object id or digest has to look like
and the readers over it, with the refusal the late split raises and the name a
refusal puts in place of a value; ``pinned_values`` holds the fail-closed
readers for a numeric, flag, or vocabulary field and the recorded-number
ceiling; ``pinned_text`` holds the free-text rules and the free-text reader.

The package sits at the bottom layer beside ``orchestrator.config`` but loads
nothing from it, or from anywhere else in the package, and none of its owners
loads another. So ``git``, ``github``, and ``workflow`` read a typed field with
the same reader, and an owner that has to stay cheap to import -- the snapshot
namespace the lineage reader consults on every pinned read -- asks the shared
predicate without loading the GitHub client or the configuration behind it.
Callers import the owner they need, so this initializer binds nothing.
"""
