# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one local `VERIFY_COMMANDS` run is worth as evidence, bound to its target.

Only a run `VerifyResult.is_reusable` vouches for is evidence, which is
what lets the transcript stand for the committed tree and nothing else.

A run that failed is not bound, however genuine its failure. The runner reads
the worktree after a zero exit only, so a command that rewrote tracked files
and then exited nonzero leaves no proof the failure was the committed tree's
rather than its own edit's -- and evidence that cannot say which tree it
describes is not evidence.

A run on any commit but the head its target answers for is not bound either:
fresh evidence is about that head, and answering for another one is a
carry-forward decision, made on the trees
(`verification_carry_forward.local_run_decision`) over what binds here.

Nothing is counted or inferred: the commands published are exactly the ones
that ran, with the already-redacted, already-bounded output each one earned. A
command the published format refuses -- a transcript carrying the fence that
closes it, say -- binds nothing either, and nor does text UTF-8 cannot carry
or a transcript too long for one artifact to carry, because an artifact that
cannot be posted is not evidence anybody can be shown.

Which runs are asked, and where a run that binds is recorded, are in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import uuid

from orchestrator.git.verification import models as _verify_models
from orchestrator.github import verification_artifacts as _artifacts, verification_evidence as _evidence
from orchestrator.typed_values import pinned_values as _pinned_values
from orchestrator.workflow.engine import verification_records as _records

LocalRunEvidence = tuple[_records.EvidenceBinding, tuple[_evidence.VerifiedCommand, ...]]

# The widest identity a record carries: an issue and a revision at the widest
# either is recorded at, and a nonce of the one length it is minted at.
_WIDEST_REVISION = _pinned_values.MAX_RECORDED_NUMBER

_WIDEST_RECEIPT = _records.RECEIPT.format(
    issue=_WIDEST_REVISION, revision=_WIDEST_REVISION, nonce=uuid.UUID(int=0).hex,
)


def local_run_evidence(
    run: _verify_models.VerifyResult, target: _records.EvidenceTarget,
) -> LocalRunEvidence | None:
    """The binding and commands `run` is evidence of for `target`, or None.

    Eligibility of the run and its artifact alone; recording the transaction
    minted from it still has to find room on the pinned comment.
    """
    if not run.is_reusable or run.commit != target.target_head:
        return None
    try:
        commands = tuple(
            _evidence.VerifiedCommand(
                command=outcome.command,
                exit_status=outcome.exit_code,
                output=outcome.output,
            )
            for outcome in run.attempted_commands
        )
    except _evidence.ArtifactRefusedError:
        return None
    binding = _records.EvidenceBinding(
        target=target,
        source=_evidence.EvidenceSource.ORCHESTRATOR_EXECUTED,
        tested_sha=run.commit,
        tested_tree=run.tree_identity,
        context_revision=run.context_revision,
    )
    return (binding, commands) if _renders(binding, commands) else None


def _renders(
    binding: _records.EvidenceBinding, commands: tuple[_evidence.VerifiedCommand, ...],
) -> bool:
    """Whether the artifact of `binding` and `commands` fits one comment at the widest identity.

    Measured there so no transaction minted for them renders a longer one.
    False as well for text UTF-8 cannot carry -- a lone surrogate a decoder
    let through -- which raises where the artifact's evidence is hashed.
    """
    widest = _records.PendingEvidence(
        receipt=_WIDEST_RECEIPT, revision=_WIDEST_REVISION, binding=binding, commands=commands,
    )
    try:
        return bool(_artifacts.render_verification_artifact(widest.artifact))
    except (_evidence.ArtifactRefusedError, UnicodeEncodeError):
        return False
