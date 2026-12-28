# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""chipping-orchestrator: GitHub-Issue-driven AI agent workflow. The root
package owns the distribution version, `__version__`, the one name its
`__all__` publishes, and imports nothing: every import of a module beneath it
runs this one first, so `import orchestrator` loads no owner of the tree.
"""

__all__ = ("__version__",)

__version__ = "0.17.0"
