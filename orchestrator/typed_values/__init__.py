# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The generic typed-value readers and the shared pinned-state keys, owned below every layer that reads a field.
The readers say what an object id, a digest, a number, a flag, a vocabulary
member, or free text has to be, and read each fail-closed; the keys are the
ones several modules would otherwise each bind to a constant. No owner here
imports another or anything else from the package, so the git, GitHub, and
workflow layers name and type a recorded field the same way, and an owner that
has to stay cheap to import asks for either without loading the GitHub client
or the configuration; callers import the owner they need, and this initializer
binds nothing.
"""
