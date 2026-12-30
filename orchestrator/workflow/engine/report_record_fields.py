# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The groups the report records share, and the object one of them is written as.

A pending transaction and the current report it settles into both name the same
subject and can both name a place on a pull request; a delivered report and the
transaction it is bound into both say how they complete and both carry one
mode's own half. So each group is composed here, and so is the pending
transaction's whole object, rather than in each round trip: two owners
composing one group is how one record comes to carry a field the other drops.

A subject or a location is read fail-closed and all-or-nothing, for the reason
`report_record_reading` gives.
"""
from __future__ import annotations

from typing import Any

from orchestrator.github.pull_request_reports import ReportLocation
from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    report_record_keys as _keys,
    report_record_values as _record_values,
    report_records as _records,
)


def subject_from(recorded: dict) -> _records.ReportSubject | None:
    """Return the subject one record names, or None unless it names a whole one."""
    repo_slug = _record_values.as_slug(recorded.get(_keys.REPO))
    branch = _record_values.as_branch(recorded.get(_keys.BRANCH))
    pr_number = _pinned_values.as_recorded_number(recorded.get(_keys.PR))
    source_sha = _formats.as_hex(recorded.get(_keys.SHA), _formats.COMMIT_LENGTHS)
    requirements = _formats.as_hex(
        recorded.get(_keys.REQUIREMENTS), _formats.DIGEST_LENGTHS,
    )
    if not repo_slug or not branch or not pr_number:
        return None
    if not source_sha or not requirements:
        return None
    return _records.ReportSubject(
        repo_slug=repo_slug,
        pr_number=pr_number,
        branch=branch,
        source_sha=source_sha,
        requirements_revision=requirements,
    )


def subject_fields(subject: _records.ReportSubject) -> dict[str, Any]:
    """Return the pinned fields one subject is recorded as."""
    return {
        _keys.REPO: subject.repo_slug,
        _keys.PR: subject.pr_number,
        _keys.BRANCH: subject.branch,
        _keys.SHA: subject.source_sha,
        _keys.REQUIREMENTS: subject.requirements_revision,
    }


def location_from(recorded: dict) -> ReportLocation | None:
    """Return the exact place one record names, or None unless it names one.

    The `null` this writer spells is the description, which is a real location.
    A field that will not read, or is not there at all, is damage: answered
    with the description, a verification would reread the pull request's own
    body instead of the comment whose content it hashed.
    """
    pr_number = _pinned_values.as_recorded_number(recorded.get(_keys.LOCATION_PR))
    if not pr_number or _keys.LOCATION_COMMENT not in recorded:
        return None
    if recorded[_keys.LOCATION_COMMENT] is None:
        return ReportLocation(pr_number=pr_number)
    comment_id = _pinned_values.as_recorded_number(recorded[_keys.LOCATION_COMMENT])
    if not comment_id:
        return None
    return ReportLocation(pr_number=pr_number, comment_id=comment_id)


def location_fields(location: ReportLocation) -> dict[str, Any]:
    """Return the pinned fields one location is recorded as."""
    return {
        _keys.LOCATION_PR: location.pr_number,
        _keys.LOCATION_COMMENT: location.comment_id,
    }


def routing_fields(
    record: _records.DeliveredReport | _records.PendingReport,
) -> dict[str, Any]:
    """Return the pinned fields one record's routing and owed bookkeeping are.

    Both pair groups are written on EVERY record, empty included, because an
    absent group and an empty one mean opposite things to the reader
    (`report_consumed_values.recorded_pairs`).
    """
    return {
        _keys.MODE: str(record.mode),
        _keys.ROUTE: str(record.route),
        _keys.WATERMARKS: [list(pair) for pair in record.watermarks],
        _keys.SPENDS: [list(pair) for pair in record.spends],
    }


def carried_fields(
    record: _records.DeliveredReport | _records.PendingReport,
) -> dict[str, Any] | None:
    """Return the fields one record's own mode carries, or None for none.

    The mode's own half is written only under the mode that owns it, so a
    record says one thing rather than carrying a text and a location that
    could disagree about which report it is about.

    None for a verification carrying no location. The field is optional on
    both records because a publication has none, so a verification without one
    is a value a caller can construct and this owner cannot record -- answered
    as the refusal the round trips promise rather than raised out of the middle
    of one, which would leave that promise unkept.
    """
    if record.mode is _records.ReportMode.PUBLISH:
        return {_keys.REPORT: record.report}
    if record.location is None:
        return None
    return {
        _keys.CONTENT_DIGEST: record.content_revision,
        **location_fields(record.location),
    }


def pending_object(
    pending: _records.PendingReport,
) -> dict[str, Any] | None:
    """Return the pinned object one transaction is recorded as, or None.

    None for a verification carrying no location, which is the invalid record
    `stage_pending_report` refuses where the record is built.
    """
    carried = carried_fields(pending)
    if carried is None:
        return None
    return {
        _keys.RECEIPT: pending.receipt,
        **subject_fields(pending.subject),
        _keys.REVISION: pending.report_revision,
        **routing_fields(pending),
        **carried,
    }
