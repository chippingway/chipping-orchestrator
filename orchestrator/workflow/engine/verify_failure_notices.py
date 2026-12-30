# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a refused local-verify run says to the operator who has to fix it, and the reason its park is filed under.

What is worded here is the refusal and the reason a park over it is filed
under, and nothing more: posting and filing are each road's own.
`_VERIFY_STATUS_TO_REASON` turns a run's status into the tag a park is filed
under, a `park_reason` live issues already carry; what each means is in
`docs/configuration.md#failure-modes-and-park_reason-tokens`.
"""
from __future__ import annotations

from types import MappingProxyType

from orchestrator.workflow.engine import messages as _messages

# How much of a commit or tree id a refusal names.
_SHORT_SHA_LEN = 12

_VERIFY_STATUS_TO_REASON = MappingProxyType({
    "failed": "verify_failed",
    "timeout": "verify_timeout",
    "dirty": "verify_dirty",
    "head_changed": "verify_head_changed",
    "tree_changed": "verify_tree_changed",
})


def _verify_failure_detail(verify) -> str:
    """One-line description of a refused local-verify result, naming the
    failing command and its failure mode, or what stopped the run before one.

    The `head_changed` branch surfaces the short SHAs the run could read, so the
    operator can `git show` a stray commit named there and keep it (re-spawn the
    reviewer on the new HEAD) or revert it before re-trying. A timeout names
    the cap the run recorded rather than the current setting, which may have
    changed since the command was killed.
    """
    if verify.command is None:
        return _refused_before_commands(verify)
    command = f"`{verify.command}`"
    if verify.status == "timeout":
        cap = "" if verify.timeout is None else f" after {verify.timeout}s"
        return f"{command} timed out{cap}"
    if verify.status == "dirty":
        return _dirty_detail(
            verify.dirty_files,
            f"{command} left the worktree dirty",
            f"{command} exited 0 but the worktree status could not be read",
        )
    if verify.status in {"head_changed", "tree_changed"}:
        return _identity_change_detail(verify, command)
    exit_display = "?" if verify.exit_code is None else verify.exit_code
    return f"{command} exited with code {exit_display}"


def _refused_before_commands(verify) -> str:
    """What stopped a run before its first command: the worktree or identity."""
    if verify.status == "dirty":
        return _dirty_detail(
            verify.dirty_files,
            "the worktree was dirty before any command ran",
            "the worktree status could not be read before any command ran",
        )
    return "the commit and tree to verify could not be read, so no command ran"


def _dirty_detail(dirty_files: tuple[str, ...], named: str, unread: str) -> str:
    """`named` with the first ten paths git named, or `unread` if it named none.

    A status read that failed names nothing, which a list would render as an
    empty sentence about a tree nobody proved clean.
    """
    if not dirty_files:
        return unread
    files = _messages._capped_paths(dirty_files, cap=10, joiner=", ", closing="… (+{} more)")
    return f"{named}: {files}"


def _identity_change_detail(verify, command: str) -> str:
    """Name the HEAD or tree a command left behind, before and after."""
    if verify.status == "head_changed":
        before = (verify.head_before or "")[:_SHORT_SHA_LEN] or "(no HEAD)"
        after = (verify.head_after or "")[:_SHORT_SHA_LEN] or "(no HEAD)"
        return (
            f"{command} moved HEAD ({before} -> {after}); "
            "verify commands must not commit"
        )
    before = (verify.tree_before or "")[:_SHORT_SHA_LEN] or "(unreadable)"
    after = (verify.tree_after or "")[:_SHORT_SHA_LEN] or "(unreadable)"
    return (
        f"{command} left HEAD in place but its tree no longer reads as the "
        f"tested one ({before} -> {after})"
    )


def _verify_failure_park(verify) -> tuple[str, str]:
    """The reason and the words of the park a local-verify failure earns.

    The notice carries `_verify_failure_detail` and the tail of any captured
    output, so the operator can triage without pulling the orchestrator's logs.
    The road that files the park mentions the humans it asks.
    """
    reason = _VERIFY_STATUS_TO_REASON.get(verify.status, "verify_failed")
    detail = _verify_failure_detail(verify)

    message = f"local verification failed; PR not handed off to in_review. {detail}."
    # Already redacted and cut by the runner (`git/verification/output._truncate_verify_output`).
    output = verify.output or ""
    if output.strip():
        quoted = _messages._as_blockquote(output.rstrip())
        message = f"{message}\n\n_Verify output (tail):_\n\n{quoted}"
    return reason, message
