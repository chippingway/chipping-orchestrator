# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Implementation, documentation, fixing, conflict-resolution, and report-refresh prompts.

Trust-filtered thread and repository context comes from prompt_context. Shared
placeholders and execution notes come from prompt_notes; every response marker
matches the parser that decides the corresponding workflow outcome. Conversation
and decomposition builders live beside these delivery-stage builders, and the
reviewer's in `review_prompts`, since it is the one that quotes a pull request's
own content. The two builders that brief a developer from scratch -- the first
implementation spawn and the fresh-session preamble -- quote a split parent's
recorded rationale in a section of their own, which `decomposition_prompts`
renders; a caller handing none leaves both prompts as they read without it."""
from __future__ import annotations

from orchestrator.config import models as _config_models
from orchestrator.workflow.engine import (
    decomposition_prompts as _decomposition_prompts,
    messages as _messages,
    prompt_context as _prompt_context,
    prompt_notes as _prompt_notes,
    report_outcome_models as _report_models,
)
from orchestrator.workflow.engine.prompt_inputs import IssueText

_MAX_FILES_SHOWN = 20


def _build_implement_prompt(
    spec: _config_models.RepoSpec,
    issue: IssueText,
    comments_text: str,
    specs: list[_config_models.RepoSpec],
    split_rationale: str | None = None,
) -> str:
    """The first implementation spawn's prompt.

    `split_rationale` is the issue's own recorded split rationale
    (`decomposition_prompts._handed_split_rationale`), quoted between the
    issue body and the conversation rather than left to the bounded thread
    excerpt; None quotes no such section.
    """
    body = issue.body or _prompt_notes._NO_BODY
    convo = comments_text or _prompt_notes._NO_PRIOR_COMMENTS
    tracked = _prompt_context._build_tracked_repos_context(spec, specs)
    tracked_block = f"{tracked}\n\n" if tracked else ""
    return (
        f"You are the implementer for GitHub issue #{issue.number}: {issue.title!r}.\n\n"
        f"Issue body:\n{body}\n\n"
        f"{_decomposition_prompts._split_rationale_block(split_rationale)}"
        f"Conversation so far:\n{convo}\n\n"
        f"{tracked_block}"
        "Implement the change in the current working directory (a fresh git worktree on a "
        "new branch). When done, COMMIT your changes with a clear message. Do NOT push - "
        "the orchestrator pushes and opens the PR.\n\n"
        f"{_prompt_notes._COMMIT_STYLE_NOTE}\n\n"
        f"{_prompt_notes._DEVELOPER_REPORT_NOTE}\n\n"
        f"{_prompt_notes._FOREGROUND_ONLY_NOTE}\n\n"
        "If you cannot proceed because of missing information, leave the working tree "
        "uncommitted (no commits) and end your response with a clear question for the human."
    )


def _build_fresh_respawn_preamble(
    spec: _config_models.RepoSpec,
    issue: IssueText,
    comments_text: str,
    specs: list[_config_models.RepoSpec],
    split_rationale: str | None = None,
) -> str:
    """Re-grounding header prepended to a FRESH dev spawn that REPLACES a
    retired or poisoned session mid-issue (proactive rotation, silent-park
    fallback, or stale/overflow recovery).

    The previous session's in-memory reasoning is gone, but its committed work
    survives on the current branch, so the fresh agent is pointed at the branch
    as the source of truth and re-grounded in the issue requirements +
    conversation. Without this the rotation regresses into a context-starved
    spawn that could re-implement from scratch or ignore the original spec.
    The caller appends the stage-specific instruction (fix feedback, drift,
    conflict, ...) after this block.

    `split_rationale` re-grounds the replacement in the residual scope a split
    left this issue, exactly as the first spawn quoted it: the session that
    was handed it is gone, and the thread excerpt is no more likely to hold
    the split summary now than it was then.
    """
    body = issue.body or _prompt_notes._NO_BODY
    convo = comments_text or _prompt_notes._NO_PRIOR_COMMENTS
    tracked = _prompt_context._build_tracked_repos_context(spec, specs)
    tracked_block = f"{tracked}\n\n" if tracked else ""
    return (
        f"You are resuming work on GitHub issue #{issue.number}: {issue.title!r}. "
        "A previous agent session worked on this issue and its commits are "
        "already on the current branch (your working directory); that session's "
        "history is NOT available to you. Before doing anything, re-ground "
        "yourself: inspect what has already been done with `git log --oneline` "
        "and `git diff` against the base branch, and continue from there -- do "
        "NOT restart the implementation from scratch.\n\n"
        f"Issue body:\n{body}\n\n"
        f"{_decomposition_prompts._split_rationale_block(split_rationale)}"
        f"Conversation so far:\n{convo}\n\n"
        f"{tracked_block}"
        f"{_prompt_notes._RESPAWN_REPORT_NOTE}\n\n"
        "Your immediate task follows.\n"
        "----------------------------------------"
    )


def _build_documentation_prompt(
    spec: _config_models.RepoSpec,
    issue: IssueText,
    comments_text: str,
    specs: list[_config_models.RepoSpec],
) -> str:
    """Prompt for the documentation pass that runs as the final-docs
    handoff between reviewer approval and `in_review`.

    Reuses the dev agent role -- the documentation pass commits to the same
    branch as the implementer, so it is operating as a developer and not a
    reviewer. No separate backend env var is introduced for this stage;
    the stage handler invokes the existing dev backend on the PR worktree.
    """
    body = issue.body or _prompt_notes._NO_BODY
    convo = comments_text or _prompt_notes._NO_PRIOR_COMMENTS
    base_ref = f"{spec.remote_name}/{spec.base_branch}"
    tracked = _prompt_context._build_tracked_repos_context(spec, specs)
    tracked_block = f"{tracked}\n\n" if tracked else ""
    return (
        f"You are the documentation pass for GitHub issue #{issue.number}: "
        f"{issue.title!r}. A separate session has implemented this issue and "
        f"committed to the current branch. The base branch is `{base_ref}`.\n\n"
        f"Issue body:\n{body}\n\n"
        f"Conversation so far:\n{convo}\n\n"
        f"{tracked_block}"
        "Inspect the change with:\n"
        f"  git log --oneline {base_ref}..HEAD\n"
        f"  git diff {base_ref}...HEAD\n\n"
        "Compare the branch diff against `README.md` and the `docs/` tree. "
        "If any user-facing description or architectural note needs to be "
        "updated to match the code that landed in this branch, UPDATE the "
        "relevant files and COMMIT the change in the current worktree. Do "
        "NOT push -- the orchestrator pushes once this stage finishes. Do "
        "NOT inspect or modify the `plans/` tree: those are working notes "
        "owned by humans and are out of scope for the final-docs pass.\n\n"
        f"{_prompt_notes._COMMIT_STYLE_NOTE}\n\n"
        "If the branch genuinely requires no documentation change, do NOT "
        "commit and end your final message with EXACTLY this marker, alone "
        "on its own line:\n\n"
        "  DOCS: NO_CHANGE\n\n"
        "Place a one-sentence justification on the line above the marker. "
        "The orchestrator will NOT accept ambiguous phrasing like "
        "'no changes needed' as success without the explicit marker; an "
        "agent message that neither commits nor emits the marker is parked "
        "for human review.\n\n"
        "If you genuinely cannot decide because of missing information, "
        "leave the worktree uncommitted, omit the marker, and end your "
        "final message with a question for the human; the orchestrator "
        "will park the issue for human review.\n\n"
        f"{_prompt_notes._FOREGROUND_ONLY_NOTE}"
    )


def _build_fix_prompt(review_feedback: str) -> str:
    feedback = review_feedback.strip() or "(reviewer left no detail)"
    quoted = _messages._as_blockquote(feedback)
    return (
        "An automated reviewer requested changes on your implementation. Before changing "
        "anything, read each numbered item below against the issue's requirements and "
        "constraints. Fix an item that restores one of them or repairs something your change "
        "broke, with the smallest change that closes the case the reviewer raised, and COMMIT "
        "every repository change in your current worktree. Where an item says a comment, a "
        "document, or your report claims more than the code does, narrow the claim instead of "
        "adding code. Answer an item that asks only for report content -- a missing "
        "explanation, rationale, or risk -- in your updated report, with no commit for it. "
        f"Anything under a `{_prompt_notes._FOLLOW_UPS_HEADING}` heading is a note for a later "
        "issue: change nothing for it. Do NOT push -- the orchestrator pushes, publishes your "
        "report, and re-runs the review.\n\n"
        f"Review feedback:\n\n{quoted}\n\n"
        f"{_prompt_notes._COMMIT_STYLE_NOTE}\n\n"
        f"{_prompt_notes._DEVELOPER_REPORT_NOTE}\n\n"
        f"{_prompt_notes._FOREGROUND_ONLY_NOTE}\n\n"
        "Leave un-fixed an item that opens with "
        f"`{_prompt_notes._HUMAN_DECISION_OPENER}`, asks for behavior the issue did not ask "
        "for, cannot be closed within the issue's constraints, or that you disagree with, and "
        "end your final message with a question for the human that quotes it; the "
        "orchestrator will park the issue for human review. Otherwise, address every numbered "
        "item (a single commit is fine where one is needed)."
    )


def _build_conflict_resolution_prompt(
    base_ref: str, files: list[str]
) -> str:
    shown = files[:_MAX_FILES_SHOWN]
    files_md = "\n".join(f"- `{file_path}`" for file_path in shown)
    if len(files) > len(shown):
        elided = len(files) - len(shown)
        files_md = f"{files_md}\n- ... ({elided} more)"
    return (
        f"`git rebase {base_ref}` left {len(files)} conflicted "
        "file(s) in your worktree. Resolve each conflict and complete the "
        "rebase in your current worktree. Do NOT push -- the orchestrator "
        "pushes and re-runs the reviewer.\n\n"
        f"Conflicted paths:\n\n{files_md}\n\n"
        "Workflow: edit each file to a coherent resolution, `git add` it, "
        "then run `git rebase --continue`. Repeat until the rebase completes. "
        "If Git reports an empty commit because the change is already present, "
        "use `git rebase --skip`; use `git commit --allow-empty` only when "
        "an empty commit is intentional. Use `git rebase --abort` only as "
        "the escape hatch when you cannot make progress. "
        "Use `git status` to inspect the in-progress rebase.\n\n"
        "If you genuinely cannot resolve a conflict, end your final "
        "message with a question for the human and leave the worktree "
        "mid-rebase; the orchestrator will park the issue for human review.\n\n"
        f"{_prompt_notes._FOREGROUND_ONLY_NOTE}"
    )


def _build_report_refresh_prompt(
    issue: IssueText, previous_head: str, rewritten_head: str, approved: str = "", *, documented: bool = False,
) -> str:
    """Ask the developer for a fresh report of a head this orchestrator rewrote, and nothing else.

    The report the pull request carries is about `previous_head`, which a
    rewrite replaced with `rewritten_head` -- a rebase, a conflict resolution,
    or commits an earlier run left unpushed -- so the only outcome that pays
    for the rewrite is one written afresh about it. Where `approved` is given
    the report is about that commit instead, which this orchestrator's
    approval squash collapsed into `previous_head` -- or, where `documented`,
    which its final docs pass documented into `previous_head`, the docs commit
    that rewrite replaced -- and the prompt says so rather than naming a
    commit the report never mentions. The whole report contract
    rides along, as on every developer prompt, and the verified outcome it
    teaches is then refused by name: pointing at the report already there
    would carry the account of another commit forward unchanged.
    """
    body = issue.body or _prompt_notes._NO_BODY
    described = f"`{previous_head}`, the head that rewrite replaced"
    if approved:
        carried = "documented, in a final docs pass," if documented else "squashed"
        described = (
            f"`{approved}`, the approved commit this orchestrator {carried} into "
            f"`{previous_head}` before that rewrite replaced it"
        )
    return (
        "This orchestrator rewrote the head of the pull request of GitHub issue "
        f"#{issue.number} ({issue.title!r}) -- rebasing it onto its updated base "
        "branch, resolving the conflicts that rebase met, or publishing commits an "
        "earlier run left unpushed. The pull request now stands on commit "
        f"`{rewritten_head}`, and your worktree is checked out at it. The developer "
        f"report the pull request carries describes {described}, so it is not a "
        "report of this commit.\n\n"
        f"Issue body:\n{body}\n\n"
        "This run delivers a report alone. Read the branch as it now stands -- "
        "what the rewrite changed included -- and write a fresh, "
        "complete developer report of that commit against the issue as it reads "
        "now. Do NOT commit, push, or leave any change in the worktree: the "
        "orchestrator publishes the report onto the head the pull request "
        "already carries.\n\n"
        f"{_prompt_notes._DEVELOPER_REPORT_NOTE}\n\n"
        "End this run on the first outcome, the complete report between "
        f"`{_report_models._REPORT_READY_MARKER}` and "
        f"`{_report_models._REPORT_END_MARKER}`. "
        f"`{_report_models._REPORT_VERIFIED_MARKER}` is not accepted here: the "
        "report already on the pull request is about the head before the "
        "rewrite, and verifying it again is no report of this one.\n\n"
        f"{_prompt_notes._FOREGROUND_ONLY_NOTE}"
    )
