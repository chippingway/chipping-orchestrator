# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the Codex backend returns for a completed run whose last-message file holds a given reply."""
from __future__ import annotations

import tempfile
from functools import partial
from pathlib import Path
from unittest.mock import MagicMock, patch

from orchestrator.agents.backends import codex
from orchestrator.agents.models import AgentResult, AgentRunOptions

_POPEN = "orchestrator.agents.processes.subprocess.Popen"


def completed(written: str, **fields: object) -> AgentResult:
    """`run_codex` over a process that writes `written` to its last-message file and exits 0.

    Each of `fields` then replaces that attribute of the result, such as the
    session id a real stream would carry.
    """
    with patch(_POPEN, side_effect=partial(_writing_process, written)):
        returned = codex.run_codex("Report.", Path(tempfile.gettempdir()), options=AgentRunOptions())
    for name, attribute in fields.items():
        setattr(returned, name, attribute)
    return returned


def _writing_process(written: str, argv: list[str], **_options: object) -> MagicMock:
    """A finished Codex process that wrote `written` where its `-o` argument points."""
    last_message_path = Path(argv[argv.index("-o") + 1])
    last_message_path.write_bytes(written.encode())
    process = MagicMock(returncode=0)
    process.communicate.return_value = ("", "")
    return process
