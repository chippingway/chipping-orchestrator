# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Pinned-comment authentication and schema admission.

Admission requires a whole-comment marker authored by the token account and a
JSON object with integer `schema_version == 1`, and authenticates a comment
before it reads its payload. A refused record retains its comment ID and the
reason for refusal. A body is read through the wire format
(`pinned_wire_format`) and an admitted record built as the model
(`pinned_state`); neither of those owners imports this one.
"""
from __future__ import annotations

import json
import logging
import sys
from dataclasses import dataclass
from typing import Any

from github.IssueComment import IssueComment

from orchestrator.github.pinned_state import (
    SCHEMA_VERSION_KEY,
    SUPPORTED_SCHEMA_VERSION,
    AdmissionStatus,
    PinnedState,
)
from orchestrator.github.pinned_wire_format import PINNED_STATE_BODY_RE, PINNED_STATE_MARKER

log = logging.getLogger("orchestrator.github")


@dataclass(frozen=True)
class PinnedAdmission:
    """The admission result and identity of an authenticated pinned comment."""

    status: AdmissionStatus
    comment_id: int | None = None
    state: PinnedState | None = None
    found_version: Any = None
    supported_version: int = SUPPORTED_SCHEMA_VERSION
    refusal_reason: str | None = None
    issue_number: int | None = None
    repo_slug: str | None = None

    @classmethod
    def admit(
        cls,
        issue_comment: IssueComment,
        *,
        trusted_login: str | None,
        issue_number: int | None = None,
        repo_slug: str | None = None,
    ) -> PinnedAdmission:
        """Authenticate author and marker, then admit schema version.

        Without a trusted account nothing authenticates: with `trusted_login`
        None every comment answers NO_COMMENT, so a reader that could not
        learn whose token it holds never takes anybody's record as the state.
        """
        raw_payload = cls._authenticate(issue_comment, trusted_login)
        if raw_payload is None:
            return cls(
                status=AdmissionStatus.NO_COMMENT,
                issue_number=issue_number,
                repo_slug=repo_slug,
            )
        return cls._evaluate_payload(raw_payload, issue_comment.id, issue_number, repo_slug)

    @property
    def is_supported(self) -> bool:
        return self.status is AdmissionStatus.SUPPORTED

    @property
    def is_refused(self) -> bool:
        return self.status in (AdmissionStatus.UNSUPPORTED, AdmissionStatus.MALFORMED)

    @classmethod
    def payload_refusal(cls, payload: dict) -> str | None:
        """Why the next reading would refuse `payload` as a record, or None where it admits it.

        The one statement of the payload rule, for every reader or writer
        holding a payload rather than a comment: JSON's `true` and `1.0` are
        not the integer 1 to this reader, whatever Python's `==` says, a NaN or
        an infinity is a value JSON has no spelling for, and nesting past the
        recursion limit is past this reader's own bound, so a record carrying
        either is a comment no reader here parses.
        """
        if SCHEMA_VERSION_KEY not in payload:
            return "missing schema_version"
        version = payload[SCHEMA_VERSION_KEY]
        if isinstance(version, bool) or not isinstance(version, int):
            kind = "boolean" if isinstance(version, bool) else type(version).__name__
            return f"schema_version is {kind} rather than integer"
        if version != SUPPORTED_SCHEMA_VERSION:
            return f"unsupported schema_version {version} (supported: {SUPPORTED_SCHEMA_VERSION})"
        try:
            json.dumps(cls.spellable(payload), allow_nan=False)
        except (ValueError, RecursionError) as error:
            return f"a value JSON cannot spell ({error})"
        return None

    @classmethod
    def spellable(cls, payload: Any) -> Any:
        """`payload` itself, raising ValueError or RecursionError where it carries what no reading here takes.

        The value half of the payload rule, for a caller that spells a payload
        a value at a time before it holds a whole record: run first, it is what
        keeps any encoder from meeting nesting it could overflow on.

        Python's decoder takes `NaN`, `Infinity`, and `-Infinity`, and turns a
        literal past the float range, such as `1e309`, into an infinity: none
        is a number JSON has a spelling for. And how deep the decoder nests
        before it refuses depends on the interpreter and the stack it runs on:
        some stop far past the recursion limit, and some build nesting their
        own encoder then overflows on. So the recursion limit is this reader's
        own bound, the same everywhere, and nothing past it reaches an
        encoder. Walked a level at a time, with each level's numbers handed to
        the encoder flat, so neither the walk nor the encoder recurses.
        """
        nested = [payload]
        for _ in range(sys.getrecursionlimit()):
            dicts = [container.values() for container in nested if isinstance(container, dict)]
            sequences = [container for container in nested if isinstance(container, (list, tuple))]
            members = [member for container in (*dicts, *sequences) for member in container]
            json.dumps([number for number in members if isinstance(number, float)], allow_nan=False)
            nested = [member for member in members if isinstance(member, (dict, list, tuple))]
            if not nested:
                return payload
        raise RecursionError(f"nesting past the recursion limit of {sys.getrecursionlimit()}")

    @classmethod
    def _authenticate(
        cls,
        issue_comment: IssueComment,
        trusted_login: str | None,
    ) -> str | None:
        body = issue_comment.body or ""
        if PINNED_STATE_MARKER not in body:
            return None
        author_login = getattr(getattr(issue_comment, "user", None), "login", None)
        if trusted_login is None or author_login != trusted_login:
            return None
        match = PINNED_STATE_BODY_RE.match(body)
        return None if match is None else match.group(1)

    @classmethod
    def _evaluate_payload(
        cls,
        raw_payload: str,
        comment_id: int,
        issue_number: int | None,
        repo_slug: str | None,
    ) -> PinnedAdmission:
        try:
            payload = cls.spellable(json.loads(raw_payload))
        # Past the syntax error, the decoder refuses what it will not build: an
        # integer longer than the interpreter's digit limit is a ValueError, and
        # nesting deeper than it recurses a RecursionError. What it does build
        # is refused alike where a number in it is not finite or it nests past
        # the recursion limit. Each is a record no reader can take, so it is
        # refused like any other.
        except (ValueError, RecursionError) as error:
            log.warning(
                "repo=%s issue=#%s pinned state JSON unparseable in comment #%s: %s",
                repo_slug, issue_number, comment_id, error,
            )
            return cls(
                status=AdmissionStatus.MALFORMED,
                comment_id=comment_id,
                refusal_reason=f"malformed JSON ({error})",
                issue_number=issue_number,
                repo_slug=repo_slug,
            )
        if not isinstance(payload, dict):
            log.warning(
                "repo=%s issue=#%s pinned state is %s rather than an object in comment #%s",
                repo_slug, issue_number, type(payload).__name__, comment_id,
            )
            return cls(
                status=AdmissionStatus.MALFORMED,
                comment_id=comment_id,
                refusal_reason=f"payload is {type(payload).__name__} rather than an object",
                issue_number=issue_number,
                repo_slug=repo_slug,
            )
        found_ver = payload.get(SCHEMA_VERSION_KEY)
        reason = cls.payload_refusal(payload)
        if reason is not None:
            log.warning(
                "repo=%s issue=#%s pinned state schema_version %r invalid in comment #%s: %s",
                repo_slug, issue_number, found_ver, comment_id, reason,
            )
            return cls(
                status=AdmissionStatus.UNSUPPORTED,
                comment_id=comment_id,
                found_version=found_ver,
                refusal_reason=reason,
                issue_number=issue_number,
                repo_slug=repo_slug,
            )
        state = PinnedState(
            comment_id=comment_id,
            state_data=payload,
            parsed=True,
            supported=True,
            admission_status=AdmissionStatus.SUPPORTED,
            found_version=found_ver,
            issue_number=issue_number,
            repo_slug=repo_slug,
        )
        state.synced = json.dumps(payload, sort_keys=True)
        return cls(
            status=AdmissionStatus.SUPPORTED,
            comment_id=comment_id,
            state=state,
            found_version=found_ver,
            issue_number=issue_number,
            repo_slug=repo_slug,
        )


admit_pinned_comment = PinnedAdmission.admit


def pinned_state_from_comment(
    issue_comment: IssueComment,
    *,
    trusted_login: str | None,
    issue_number: int,
    repo_slug: str | None = None,
) -> PinnedState | None:
    """Parse one authenticated, state-only pinned comment candidate."""
    admission = admit_pinned_comment(
        issue_comment,
        trusted_login=trusted_login,
        issue_number=issue_number,
        repo_slug=repo_slug,
    )
    if admission.status is AdmissionStatus.NO_COMMENT:
        return None
    if admission.status is AdmissionStatus.SUPPORTED:
        return admission.state
    if admission.status is AdmissionStatus.MALFORMED:
        return PinnedState(
            comment_id=admission.comment_id,
            state_data={},
            parsed=False,
            supported=False,
            admission_status=AdmissionStatus.MALFORMED,
            found_version=None,
            refusal_reason=admission.refusal_reason,
            issue_number=issue_number,
            repo_slug=repo_slug,
        )
    return PinnedState(
        comment_id=admission.comment_id,
        state_data={},
        parsed=True,
        supported=False,
        admission_status=AdmissionStatus.UNSUPPORTED,
        found_version=admission.found_version,
        refusal_reason=admission.refusal_reason,
        issue_number=issue_number,
        repo_slug=repo_slug,
    )
