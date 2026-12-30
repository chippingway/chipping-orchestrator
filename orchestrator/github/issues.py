# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Issue-state vocabulary, label writes and history, comments, and children.

The issue-state vocabulary -- the attribute PyGithub carries it on and the
values it takes -- is the GitHub wire spelling, not a workflow one. The swept
label sets sit beside it: which closed issues are still owed a pass, and what
each label is swept for, is in
`docs/state-machine.md#pollable-issues-and-finalization` ("Pollable issues and
finalization").
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from github.Issue import Issue
from github.IssueComment import IssueComment
from github.Label import Label

from orchestrator import config
from orchestrator.github import events, labels
from orchestrator.github.comments import carries_own_marker
from orchestrator.observability.analytics.recording import events as _recording_events, models as _recording_models
from orchestrator.workflow import (
    label_reading as _label_reading,
    state as _workflow_state,
    transition_guard as _transition_guard,
)

log = logging.getLogger("orchestrator.github")

_PARK_AWAITING_HUMAN = "park_awaiting_human"

_STATE_ATTR = "state"
_ISSUE_STATE_OPEN = "open"
_ISSUE_STATE_CLOSED = "closed"
_ISSUE_STATE_ALL = "all"
_RECORDED_EVENTS_CAP = 500

# The stages whose closed issues still have a terminal arc left to drain. The
# decomposition family has none, and is swept for cleanup only
# (`CLEANUP_ROUTE_LABELS`).
CLOSED_SWEEP_LABELS: tuple[_workflow_state.WorkflowLabel, ...] = (
    _workflow_state.WorkflowLabel.IMPLEMENTING,
    _workflow_state.WorkflowLabel.DOCUMENTING,
    _workflow_state.WorkflowLabel.VALIDATING,
    _workflow_state.WorkflowLabel.IN_REVIEW,
    _workflow_state.WorkflowLabel.FIXING,
    _workflow_state.WorkflowLabel.RESOLVING_CONFLICT,
    _workflow_state.WorkflowLabel.QUESTION,
    _workflow_state.WorkflowLabel.DISCUSSION,
)

# `decomposing` is where a candidate is adjudicated and where the split
# transaction runs, and `umbrella` is what the parent is handed on to once it
# lands: the two on which a generation ledger STARTS holding something the
# remote owes.
CLEANUP_SWEEP_LABELS: tuple[_workflow_state.WorkflowLabel, ...] = (
    _workflow_state.WorkflowLabel.DECOMPOSING,
    _workflow_state.WorkflowLabel.UMBRELLA,
)

# The two an interrupted ending can be LEFT on, which is a different question
# from where one runs.
CLEANUP_RECOVERY_LABELS: tuple[_workflow_state.WorkflowLabel, ...] = (
    _workflow_state.WorkflowLabel.READY,
    _workflow_state.WorkflowLabel.BLOCKED,
)

# The labels that send a CLOSED issue to the cleanup pass. A close observed
# earlier and still held sends an issue there whatever its label.
CLEANUP_ROUTE_LABELS: tuple[_workflow_state.WorkflowLabel, ...] = (
    CLEANUP_SWEEP_LABELS + CLEANUP_RECOVERY_LABELS
)


def issue_is_closed(issue: Any) -> bool:
    """Whether GitHub reports this issue as closed.

    Two shapes are read. A PyGithub issue spells it as `state` and has nothing
    called `closed`; the in-memory double carries a `closed` flag as well.

    A flag that is set answers closed, and one that is unset or missing falls
    through to `state` rather than reading as open. Anything
    that is not an issue at all -- the `None` a scan holds for a consumer it
    never fetched -- is not closed, leaving a caller that must fail closed on
    an absence to say so itself, where it knows what the absence means.
    """
    if bool(getattr(issue, "closed", False)):
        return True
    state = getattr(issue, _STATE_ATTR, _ISSUE_STATE_OPEN)
    return state == _ISSUE_STATE_CLOSED


def issue_query_options(
    *,
    issue_state: str,
    since: datetime | None,
    label: Label | None = None,
) -> dict[str, Any]:
    """Build common open/closed issue query options."""
    query_options: dict[str, Any] = {
        "state": issue_state,
        "sort": "updated",
        "direction": "desc",
    }
    if label is not None:
        query_options["labels"] = [label]
    if since is not None:
        query_options["since"] = since
    return query_options


def _cache_written_labels(issue: Issue, label_names: list[str]) -> None:
    """Leave the issue object a write went through reading what it wrote.

    PyGithub keeps nothing of GitHub's answer to a label write
    (`docs/state-machine.md#typed-states-and-the-transition-guard`), so
    `label_names` is stored here, on this object alone, in the shape a label
    listing carries.
    """
    issue._useAttributes({"labels": [{"name": str(name)} for name in label_names]})


def set_workflow_label(
    client: Any,
    issue: Issue,
    new_label: str | None,
    *,
    guarded: bool = True,
) -> None:
    """Replace the workflow label in the set `issue` was read with, and emit its stage-enter event.

    `None` clears the workflow label and emits nothing, and only `None` does:
    any other value that is not a canonical label raises before the issue's
    labels are read, and an edge the graph refuses under `enforce` raises
    behind that read and before the label write.

    A write that returns leaves `issue` reading the labels it wrote. A write
    GitHub refuses raises before either the cached labels or the stage-enter
    event move. A relabel onto the label the issue already wore records the
    event again, as one more entry into that state.

    `guarded=False` skips the transition check alone, for the three recovery
    writes `docs/state-machine.md#typed-states-and-the-transition-guard` names.
    """
    new_workflow_label = (
        None if new_label is None
        else _label_reading.coerce_workflow_label(new_label)
    )
    if new_workflow_label is not None and guarded:
        _transition_guard.guard_transition(
            client.workflow_label(issue),
            new_workflow_label,
            config.WORKFLOW_TRANSITION_GUARD,
        )
    label_names = [issue_label.name for issue_label in issue.labels]
    replaced = _label_reading.replaced_label_names(label_names)
    kept_labels = [name for name in label_names if name not in replaced]
    if new_workflow_label is not None:
        kept_labels.append(new_workflow_label)
    issue.set_labels(*kept_labels)
    _cache_written_labels(issue, kept_labels)
    if new_workflow_label is not None:
        client._emit_stage_enter(issue, _workflow_state.stage_name(new_workflow_label))


# The event kind GitHub records when a label is put ON an issue. A removal is
# its own kind and is deliberately not counted: what the reading below is
# about is the last state this workflow PUT the issue in, and an operator
# taking a label off does not put it in another one.
_LABELED_EVENT = "labeled"


def _last_workflow_labeling(issue: Issue, bot_login: str) -> str | None:
    """The newest workflow label THIS orchestrator applied to the issue.

    The walk is oldest-first, which is the order the events endpoint serves,
    so the last match wins.
    """
    latest = None
    for issue_event in issue.get_events():
        applied = _workflow_label_applied(issue_event, bot_login)
        if applied is not None:
            latest = applied
    return latest


def _workflow_label_applied(issue_event: Any, bot_login: str) -> str | None:
    """The workflow label one event says this orchestrator applied, or None."""
    if getattr(issue_event, "event", None) != _LABELED_EVENT:
        return None
    actor = getattr(getattr(issue_event, "actor", None), "login", None)
    if actor != bot_login:
        return None
    named = getattr(getattr(issue_event, "label", None), "name", None)
    return _label_reading.label_for_name(named) if named else None


class GitHubIssueMixin:
    """Issue-facing methods shared by the concrete GitHub client."""

    workflow_label = labels.WORKFLOW_LABEL_METHOD
    set_workflow_label = set_workflow_label

    def last_workflow_label_applied(self, issue: Issue) -> str | None:
        """The current workflow label this client's own account most recently APPLIED to this issue, or None.

        Why the issue's own history is asked, and why for the newest application
        by this account alone, is in `docs/state-machine.md#pinned-state` ("Late
        generation state").

        `None` is the absence of evidence and covers every way of having
        none -- nothing this orchestrator applied, nothing this vocabulary
        recognizes, no account to attribute by, and a walk that failed.

        With an account to attribute by, it costs one paginated walk of the issue's
        own timeline, so it is for callers that have already narrowed themselves to
        a state the local record cannot decide. Without one it asks nothing.
        """
        bot_login = self.bot_login
        if bot_login is None:
            return None
        try:
            return _last_workflow_labeling(issue, bot_login)
        except Exception:
            log.exception(
                "issue=#%s label history could not be read; nothing is "
                "concluded from a request that failed",
                getattr(issue, "number", "?"),
            )
            return None

    def emit_event(
        self,
        event: str,
        *,
        issue_number: int,
        stage: str | None = None,
        **extras: Any,
    ) -> None:
        """Record an event in the capped in-memory tail and in the optional audit sink.

        A `park_awaiting_human` event goes to the analytics recorder as well, and
        an error there is logged and swallowed. Any other kind analytics keeps is
        recorded by its own producer.
        """
        event_record = events.build_event_record(
            repo=self._repo_slug,
            issue_number=issue_number,
            event=event,
            stage=stage,
            **extras,
        )
        self.recorded_events.append(event_record)
        if len(self.recorded_events) > _RECORDED_EVENTS_CAP:
            self.recorded_events = self.recorded_events[-_RECORDED_EVENTS_CAP:]
        events.write_event_record(event_record)
        if event == _PARK_AWAITING_HUMAN:
            try:
                _recording_events.record_park_awaiting_human(
                    _recording_models.ParkAwaitingHumanFields(
                        repo=self._repo_slug,
                        issue=issue_number,
                        stage=stage,
                        **extras,
                    ),
                )
            except Exception as error:  # noqa: BLE001 - analytics recording failure must never break event emission
                log.warning(
                    "issue=#%s park_awaiting_human analytics record failed: %s",
                    issue_number,
                    error,
                )

    def comment(self, issue: Issue, body: str) -> IssueComment:
        """Post one issue comment."""
        return issue.create_comment(body)

    def get_issue(self, number: int) -> Issue:
        """Return one issue by repository number."""
        return self.repo.get_issue(number)

    def create_child_issue(
        self,
        *,
        title: str,
        body: str,
        parent_number: int,
        labels: list[str],
    ) -> Issue:
        """Create a child with validated workflow labels and a parent link."""
        validated_labels = [
            _label_reading.coerce_workflow_label(label_name)
            for label_name in labels
        ]
        parent_body = (body or "").rstrip()
        full_body = f"{parent_body}\n\nParent: #{parent_number}"
        return self.repo.create_issue(
            title=title,
            body=full_body,
            labels=validated_labels,
        )

    def find_issue_carrying(self, marker: str) -> Issue | None:
        """Return the first issue this orchestrator created carrying `marker`, or None.

        Searched in EVERY state and under no label, for the reason
        `docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a
        cleared split actually does") gives.

        Pull requests are dropped because the issue endpoint returns them too
        and a pull request is not a child.

        The body is what carries the marker, and the author is checked with
        it: an issue somebody else wrote the marker into is not one to adopt,
        reseed, and activate as a child.

        The first match ends the walk; `find_issues_carrying` is the same walk
        for a caller that has to know a match is the only one.
        """
        for candidate in self.repo.get_issues(
            **issue_query_options(issue_state=_ISSUE_STATE_ALL, since=None),
        ):
            if candidate.pull_request is not None:
                continue
            if carries_own_marker(
                [candidate], marker, bot_login=self.bot_login,
            ):
                return candidate
        return None

    def find_issues_carrying(self, marker: str) -> list[Issue]:
        """Every issue this orchestrator created carrying `marker`, in listing order.

        The walk `find_issue_carrying` stops at its first match, taken to the
        end: a marker matched as a substring can sit in more than one body, and
        attributing a slice to the first of them is a guess. A page that will
        not read raises, exactly as the single lookup does, rather than
        answering with the matches read so far.
        """
        own = self.bot_login
        return [
            candidate
            for candidate in self.repo.get_issues(
                **issue_query_options(issue_state=_ISSUE_STATE_ALL, since=None),
            )
            if candidate.pull_request is None and carries_own_marker([candidate], marker, bot_login=own)
        ]
