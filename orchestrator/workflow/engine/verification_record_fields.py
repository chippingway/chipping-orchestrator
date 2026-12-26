# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pinned object a binding and a pending transaction are written as.

The pull-request half of a binding is written by the report domain's own
`report_record_fields`, under the same keys and read by the same reader: the
evidence target IS a report subject about the head the evidence is written
for, and two spellings of one group are how two readers come to disagree about
what a record binds. What the run adds sits beside it -- the review subject as
`review_subjects` records it, who witnessed the run, the commit and tree the
commands ran on, and the context they ran under. Those keys, a transaction's
commands, and its copied source are spelled by `verification_record_keys`, and
its receipt and revision by `report_record_keys`, so the writer and the reader
here, and the settled records beside them, cannot spell one differently.

Everything is read fail-closed and all-or-nothing, for the reason every pinned
record here is: a binding short of any member is no binding, since whoever
relies on it has to prove its members TOGETHER, on a tick with no run behind
it. The review subject in particular has to agree with the binding around it
-- the same pull request and the same requirements revision -- because the
artifact names one requirements revision for both, and a subject about
another pull request is evidence answering for work it never saw.

Commands are read back through the published format's own type, so a record
holding a command the artifact would refuse -- a backtick, a line ending, a
closing fence in a transcript, a receipt marker of ours -- reads as damage here
rather than as an artifact refused after a tick has already proved the world.
"""
from __future__ import annotations

from typing import Any

from orchestrator.github import verification_evidence as _evidence
from orchestrator.typed_values import (
    pinned_formats as _formats,
    pinned_text as _pinned_text,
    pinned_values as _pinned_values,
)
from orchestrator.workflow.engine import (
    report_record_fields as _report_fields,
    report_record_keys as _report_keys,
    report_record_values as _record_values,
    verification_record_keys as _keys,
    verification_records as _records,
)

# One command as it is recorded: the command line, its exit status, and the
# transcript the artifact carries for it.
_COMMAND_MEMBERS = 3

# The run half of a binding, each member and the shape it has to be: the tested
# commit and its tree as whole object ids, the context as a whole digest.
_RUN_MEMBERS = (
    (_keys.TESTED, _formats.COMMIT_LENGTHS),
    (_keys.TREE, _formats.COMMIT_LENGTHS),
    (_keys.CONTEXT, _formats.DIGEST_LENGTHS),
)


def binding_fields(binding: _records.EvidenceBinding) -> dict[str, Any]:
    """The pinned fields one binding is recorded as."""
    return {
        **_report_fields.subject_fields(binding.target.publication),
        _keys.SUBJECT: dict(binding.target.subject),
        _keys.SOURCE: str(binding.source),
        _keys.TESTED: binding.tested_sha,
        _keys.TREE: binding.tested_tree,
        _keys.CONTEXT: binding.context_revision,
    }


def binding_from(recorded: dict) -> _records.EvidenceBinding | None:
    """The binding one record names, or None unless it names a whole one.

    The run half is read as the header of an artifact has to carry it: whole
    object ids for the commit and the tree, a whole digest for the context, and
    a witness this format names.
    """
    run = tuple(
        _formats.as_hex(recorded.get(key), lengths) for key, lengths in _RUN_MEMBERS
    )
    target = _target_from(recorded)
    source = _pinned_values.as_member(_evidence.EvidenceSource, recorded.get(_keys.SOURCE))
    if target is None or source is None or not all(run):
        return None
    # The run half in the binding's own member order: tested commit, tree, context.
    return _records.EvidenceBinding(target, source, *run)


def pending_object(pending: _records.PendingEvidence) -> dict[str, Any]:
    """The pinned object one transaction is recorded as.

    `copied_from` only for a carry that copied an artifact, so every other
    transaction is written in the shape it always was.
    """
    copied = {} if pending.copied_from is None else {_keys.COPIED_FROM: pending.copied_from}
    return {
        _report_keys.RECEIPT: pending.receipt,
        _report_keys.REVISION: pending.revision,
        **binding_fields(pending.binding),
        _keys.COMMANDS: [
            [ran.command, ran.exit_status, ran.output] for ran in pending.commands
        ],
        **copied,
    }


def pending_from(recorded: dict) -> _records.PendingEvidence | None:
    """The transaction one recorded object is, or None for damage.

    A `copied_from` that is there has to be a receipt, `null` included, and a
    reviewer's account carried to another head has to carry one
    (`EvidenceBinding.carries_a_copy`): a carry whose source nobody can name
    is one nobody can hold to that source, and one read as no carry at all
    would skip the source it copied.
    """
    receipt = _record_values.as_receipt(recorded.get(_report_keys.RECEIPT))
    revision = _pinned_values.as_recorded_number(recorded.get(_report_keys.REVISION))
    binding = binding_from(recorded)
    commands = _commands_from(recorded.get(_keys.COMMANDS))
    if not receipt or not revision or binding is None or commands is None:
        return None
    copied = recorded.get(_keys.COPIED_FROM)
    if (
        (_keys.COPIED_FROM in recorded or binding.carries_a_copy)
        and _record_values.as_receipt(copied) is None
    ):
        return None
    if not _records.PendingEvidence.receipt_names(receipt, revision):
        return None
    return _records.PendingEvidence(
        receipt=receipt, revision=revision, binding=binding, commands=commands, copied_from=copied,
    )


def _target_from(recorded: dict) -> _records.EvidenceTarget | None:
    """The target a record's publication and review subject make, or None.

    The subject has to read whole through its own owner's reader, name a
    developer report -- evidence answers for the report a reviewer was
    handed, and a subject naming none binds it to no report at all -- and be
    about this pull request and these requirements.
    """
    publication = _report_fields.subject_from(recorded)
    subject = recorded.get(_keys.SUBJECT)
    if publication is None or not isinstance(subject, dict):
        return None
    target = _records.EvidenceTarget(publication=publication, subject=subject)
    identity = target.subject_identity
    if identity is None or None in identity:
        return None
    if identity[0] != publication.pr_number:
        return None
    if target.subject_requirements != publication.requirements_revision:
        return None
    return target


def _commands_from(raw: object) -> tuple[_evidence.VerifiedCommand, ...] | None:
    """The commands a record carries, each one the artifact would publish, or None."""
    if not isinstance(raw, list):
        return None
    try:
        commands = tuple(_command_from(entry) for entry in raw)
    except _evidence.ArtifactRefusedError:
        return None
    return None if None in commands else commands


def _command_from(entry: object) -> _evidence.VerifiedCommand | None:
    """One recorded command, or None where it is not one this format writes.

    Text UTF-8 cannot carry is refused beside the format's own refusals, which
    raise: the comment is JSON, and a lone surrogate reads back into a string
    that raises where the artifact is hashed.
    """
    if not isinstance(entry, list) or len(entry) != _COMMAND_MEMBERS:
        return None
    command, exit_status, output = entry
    texts = (command, output)
    if not all(isinstance(text, str) for text in texts):
        return None
    if not all(_pinned_text.carries_utf8(text) for text in texts):
        return None
    return _evidence.VerifiedCommand(
        command=command, exit_status=exit_status, output=output,
    )
