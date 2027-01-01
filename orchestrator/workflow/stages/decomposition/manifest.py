# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The one fenced block at the end of a decomposer reply, the reason it is refused, or neither.

Both envelope rules exist because a decomposer message is prose around the
block. Taking the FIRST fence would let a manifest quoted from the prompt --
or from an earlier draft the agent talked itself out of -- override the answer
it actually settled on, so more than one fence is an error rather than a
choice; and content after the closing fence means the block was not the reply's
conclusion.

What the stage does with each answer is step 7 of
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing` ("`_handle_decomposing`").
"""
from __future__ import annotations

import json
import re

from orchestrator.workflow.stages.decomposition import validation as _validation

_MANIFEST_BLOCK = "orchestrator-manifest"

_MANIFEST_RE = re.compile(
    r"```orchestrator-manifest\s*\n(.*?)\n```",
    re.DOTALL,
)

# What every fence pattern here ends on, so no block runs past the last one.
_CLOSING_FENCE = "\n```"


def _fenced_payload(
    last_message: str,
    fence: re.Pattern,
    block_name: str,
) -> tuple[str | None, str | None]:
    """Extract the one final fenced payload of `block_name` from a reply.

    `fence` has to end on `_CLOSING_FENCE`, where the scan stops (`_closed_prefix`).

    `(None, None)` is "nothing `fence` matches", which is not the same answer as an error -- what
    each caller does with it is the caller's contract. A block matched with nothing in it is found,
    and answers its empty payload.
    """
    matches = list(fence.finditer(_closed_prefix(last_message)))
    if not matches:
        return None, None
    if len(matches) > 1:
        return None, (
            f"expected exactly one {block_name} block, "
            f"found {len(matches)}"
        )
    manifest_match = matches[0]
    if last_message[manifest_match.end():].strip():
        return None, (
            f"{block_name} must be the final block; "
            "found content after the closing fence"
        )
    return manifest_match.group(1), None


def _closed_prefix(last_message: str) -> str:
    """The reply up to and including its last closing fence, or nothing where none closes it.

    Every block ends on a closing fence, so nothing past the last one can be
    in one, and the scan stops there. Left to run to the end of the reply, a
    fence nothing closes is scanned once for every opening fence after it,
    and once for every line of a blank run behind its own opening: a reply of
    a few hundred kilobytes then holds the tick for minutes.
    """
    closing = last_message.rfind(_CLOSING_FENCE) if last_message else -1
    return last_message[:closing + len(_CLOSING_FENCE)] if closing >= 0 else ""


def _extract_manifest_payload(
    last_message: str,
) -> tuple[str | None, str | None]:
    """Extract the one final fenced manifest payload from an agent reply."""
    return _fenced_payload(last_message, _MANIFEST_RE, _MANIFEST_BLOCK)


def _decode_manifest(
    payload: str,
) -> tuple[dict | None, str | None]:
    """Decode a manifest payload and require a JSON object."""
    try:
        manifest = json.loads(payload)
    except json.JSONDecodeError as error:
        return None, f"invalid JSON: {error.msg}"
    except ValueError:
        return None, "invalid JSON: an integer literal is too long to decode"
    except RecursionError:
        return None, "invalid JSON: nested too deeply to decode"
    if not isinstance(manifest, dict):
        return None, "manifest is not a JSON object"
    return manifest, None


def _manifest_validation_error(manifest: dict) -> str | None:
    """Validate the decision and its split-only payload when applicable."""
    decision = manifest.get("decision")
    if decision not in ("single", "split"):
        return "decision must be 'single' or 'split'"
    if decision == "single":
        return None
    return _validation._split_manifest_error(manifest)


def _parse_manifest(
    last_message: str,
) -> tuple[dict | None, str | None]:
    """Parse a fenced `orchestrator-manifest` block.

    Returns `(manifest, error_reason)`:
      * `(dict, None)` -- a valid manifest. `decision` is `"single"` or
        `"split"`; for `"split"`, `children` is non-empty and each entry has
        `title`/`body` and an explicit, structurally-valid `depends_on`
        index list (`[]` for no prerequisites). On
        `"single"` only `decision` is validated -- the optional context
        fields (`rationale`, `affected_files`, `notes`) pass through
        unvalidated and are sanitized where rendered.
      * `(None, error)` -- a block was found, but the envelope or the payload
        was refused. `error` is a human-readable reason, of no bounded length.
      * `(None, None)` -- no block `_MANIFEST_RE` matches.
    """
    payload, payload_error = _extract_manifest_payload(last_message)
    if payload is None:
        return None, payload_error
    manifest, decode_error = _decode_manifest(payload)
    if manifest is None:
        return None, decode_error
    validation_error = _manifest_validation_error(manifest)
    if validation_error is not None:
        return None, validation_error
    return manifest, None
