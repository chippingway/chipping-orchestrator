# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The prompt one PR-feedback batch earns, for the cases that assert it whole.

A fixing case about a crossing, a race, or a withheld run is about the BATCH
the prompt carried rather than about a phrase inside it: a notice of ours, a
second copy of a reply, or a comment the scan should have left behind all read
as a substring hit, and none of them survives a comparison against the whole
thing. So the expectation is built the way the stage builds it, from the
comments the case put on the thread.

`spawned_nobody` is the other end of the same question, and it is here rather
than beside any one case because several ask it: a tick that already has
everything it is waiting for has nothing left for a developer to do, and every
extra run is a second answer to a prompt somebody has already answered.
"""

from __future__ import annotations

from orchestrator.workflow.engine import conversation_prompts as _conversation_prompts
from orchestrator.workflow.engine.prompt_inputs import IssueText
from orchestrator.workflow.stages.fixing import requirements as _requirements

# The rule `_build_fresh_respawn_preamble` closes its re-grounding block with,
# and the join the task below it is added on.
_RESPAWN_DIVIDER = "----------------------------------------"
_TASK_JOIN = "\n\n"


def pr_feedback_prompt(comments, *, issue=None, guidance=()) -> str:
    """The feedback task, with current requirements when resuming an existing session."""
    task = _conversation_prompts._build_pr_comment_followup(list(comments))
    if issue is None:
        return task
    requirements = _requirements.issue_context(IssueText.read(issue), list(guidance))
    return f"{requirements}\n\n{task}"


def replayed_task(prompt: str) -> str:
    """The task half of a fresh spawn's prompt, and proof that it IS one.

    A replay drops the session that failed, so the developer is handed a
    re-grounding preamble and, below one divider, the batch to act on. What a
    case asserts is that batch ENTIRE rather than a suffix of the prompt: a
    suffix match passes for a task carrying anything at all in front of it,
    which is exactly what a replay must never deliver.

    The divider is required, and required exactly once, because its absence
    would leave the whole prompt as "the task" and pass the comparison for a
    plain resume that never re-grounded anything.
    """
    _, divider, task = prompt.partition(_RESPAWN_DIVIDER)
    if not divider or _RESPAWN_DIVIDER in task:
        raise AssertionError("expected exactly one re-grounding divider")
    if not task.startswith(_TASK_JOIN):
        raise AssertionError("expected the task to follow the divider")
    return task[len(_TASK_JOIN):]


def only_prompt(mocks, run_agent: str = "run_agent") -> str:
    """The one prompt a tick handed an agent, refusing any other count.

    A case asserting the prompt is also asserting there was exactly one run to
    assert it about: a second invocation with the same text reads identically
    against the first, and telling those apart is the whole of what a replay
    regression is.
    """
    calls = mocks[run_agent].call_args_list
    if len(calls) != 1:
        raise AssertionError(f"expected one agent run, got {len(calls)}")
    return calls[0].args[1]


def spawned_nobody(mocks, run_agent: str = "run_agent") -> None:
    """Refuse a tick that paid a developer, where one may not be paid at all.

    The counterpart of `only_prompt`: that one asserts the single run a case is
    about, and this one asserts there was no run to assert.
    """
    mocks[run_agent].assert_not_called()
