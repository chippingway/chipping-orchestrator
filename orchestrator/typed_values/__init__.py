# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The generic typed-value readers, owned below every layer that reads a recorded field.
They say what an object id, a digest, a number, a flag, a vocabulary member, or
free text has to be, and read each fail-closed. No owner here imports another
or anything else from the package, so the git, GitHub, and workflow layers type
a recorded field with the same reader, and an owner that has to stay cheap to
import asks it without loading the GitHub client or the configuration; callers
import the owner they need, and this initializer binds nothing.
"""
