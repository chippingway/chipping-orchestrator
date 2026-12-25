# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The review loop between a pushed implementation and the final-docs hop.

The owners here divide by what a `validating` tick is answering, because the
reviewer is only one of the things this stage runs. `handler` holds the order
those questions are asked in -- the terminals a landed or rejected PR ends the
tick on, a body edit, a park a human replied to, and only then a reviewer
round -- and it is the order that carries the safety: each check ahead of the
spawn is one the reviewer's own output would make unanswerable.

One verdict fans out three ways. `approval` owns the approved arc, and the
local verify gate at the head of it is the last thing standing between a
branch that does not build and `in_review`; the optional squash, the notice
its count is worded from, the end of the collapse record, and the relabel to
`documenting` follow it, in that order, each held to the subject and the
pinned records still standing behind the requests ahead of it. `squash` plans the
rewrite and records its terms. `squash_publication` publishes a fresh or
recovered commit through the size gate and decides when to restore the original
head. `verify` holds
the gate's run; ``ok`` and the ``not_run`` an empty `VERIFY_COMMANDS` returns
both advance, and how any other result reads, with the words of the park it
earns, is the engine's (`workflow/engine/verify_failure_notices`). `squash_evidence` carries the evidence
the approval rests on onto the head the squash published, only by tree
equivalence, and the relabel waits for that carry to settle. `handoff` owns
what that arc leaves on the pull request for its own sake -- the approval
comment, the squash notice, and the watermark seed `approval` runs behind that
notice so neither the docs hop nor in_review replays the orchestrator's own
comments as human feedback -- and the records each write of its tail is held
to. `squash_writes` lands each of those writes as a guarded commit
over the comment read afresh, and hands the squash a client that holds its
own writes of the pinned comment to those records too, lands them the same
way, and follows them, since the tail's next reading is measured from the
last.
`watermarks` holds the seed walk `handoff` hands the PR to, which stops at the
first comment the dev has not consumed rather than at the first one the
orchestrator did not write. `requested_changes` owns the remaining two
verdicts: the feedback posted on the PR and the dev fix run under the `fixing`
label, plus the park a reviewer that emitted no VERDICT line earns.
`fix_reports` declares the road that holds that run to what it owes its pull
request in words: the report recorded ahead of the size gate, the one a round
delivers with no code in it, and the commit held where nothing describes it.
`fix_report_evidence` beside it holds that last road to what it stakes -- the
head proved, affirmatively, on the branch and on the publication receipt alike
-- and owns the park where it cannot be, with the input the round's prompt
delivered riding that park's own write. The resume behind a parked round is the `fixing` stage's own road
(`stages/fixing/reporting.py`), which holds it to the same contract and, while
the report is owed, holds the readers and the round with it. `fix_road` is
what that run's launch freezes, so a report it finishes on is captured as it
returns whatever a live hold makes of the tick, and `captured_fix` finishes a
capture of it the dispatcher's recovery admitted, with no developer run.

Between rounds the stage is a dev-fix driver. `fix_disposition` reads every
finished dev run in one order, against the frozen road its entry declares, and
three entries feed it. Its own plain road takes a park a human replied to
(`awaiting` and `awaiting_resume`) and the `fixing` stage's resume of a round
whose report is already recorded. `drift_outcomes`' takes a body edit
mid-review (`drift`) -- whose resume, and the reply `awaiting_resume` reads as
its continuation, a held return of which `captured_drift` finishes from its
capture. `fix_reports`' takes the reviewer-requested round `requested_changes`
runs. `dev_fix` owns what that run leaves behind: the no-commit reading and
the push through the size gate. The `review_round` a landed fix spends, so the
reviewer re-reads the new head, is counted by `rounds`, not here. On this
stage's own routes -- `awaiting_resume`, `drift`, and `requested_changes` --
the caller freezes the pair it owes and hands it to the gate, which writes it
beside its receipt, and the caller applies the same pair again once the gate
returns. The `fixing` stage's resume hands the gate nothing while a report is
outstanding: that round rides the report to its settlement instead.
`recovery` is not one of those entries: the parks that can clear without a
human at all publish what they owe straight through the size gate
(`late_push._publishes`), with no developer run to dispose of.
`stranded` holds the probe under that no-commit reading -- the one that keeps
a committed-but-unpublished fix from ping-ponging between parks -- because the
`fixing` handler asks it off no dev run at all, on the ACK fast path it has to
stand down on and on the no-feedback bounce that is the last tick left to
publish such a commit.

A body-edit resume, the reply that answers its park or a park over a report
the issue owes, and a reviewer-requested round each owe the pull request their
developer report; the plain road behind any other reply records none.
`fix_disposition` records a body-edit resume's before the size gate,
under the requirements revision that resume was handed, and a
reviewer-requested round's, `report_settlement` binds either to the publication
the code reached -- or, for a report needing no commit, to the publication the
pull request already carries -- and settles it, and `report_hold` holds the
reviewer, on every tick, until the pull request carries it, which is why
`handler` asks that hold last, ahead of the spawn. The same hold asks
`report_refresh` about a head this orchestrator rewrote: the reviewer is kept
off it while the developer is resumed, with no human reply, for a fresh report
of that head -- over a settled report of the approved commit an approval
squash collapsed, too, once that squash's lineage is proved -- and
`report_refresh_outcomes` records and settles that report or
parks what the run left instead, over the record `report_refresh_models`
freezes before the run, beside the road `refresh_road` launches it on, which
captures only a return that completed the refresh. A held one is finished by
`captured_refresh` with no developer run, as the dispatcher's recovery hands
it there, its lineage asked again first where the refresh stood on one. The
report that settles pays the debt the rewrite recorded. Once nothing is owed,
`review_report` hands the reviewer the report the pull request carries -- the
one last settled, re-read and quoted whole -- or refuses the round over one
the thread has moved out of reach, and `review_comment` binds that subject to
the pinned comment carrying the report records it was resolved from.
`review_evidence` is the reader of the verification evidence current for that
very subject, which the round hands over beside the report. What a returned reviewer's verification
declaration earns is decided in `review_claims` -- a transaction minted from
the commands it ran, a claim on the evidence it was handed, or nothing -- and
`review_verdicts` owns the record a verdict is to be persisted in beside that
claim before anything acts on it. `review_disposition` prepares a returned
verdict in that order -- persisted with its claim, its evidence published, and
ready only over settled evidence and the subject still standing, or held, or
dropped -- and disposes of a ready one, in the tick its reviewer returned or,
through a run rebuilt of its round, subject, and pull request, in a later one.
`review_parks` files the two parks a verdict takes instead of being acted on,
`reviewer_unverified` and `reviewer_unrecorded`, each behind a notice and only
over the subject still standing behind it; `review_handoffs` hands a ready
change request to the one developer it owes, behind its feedback posted and
anchored, and `review_launch_hold` holds that launch again where the run
circuit charges and starts it; and `unverified_approvals` proves a persisted
approval -- the run's own, over the claim its record names -- before it may
reach `approval`, through `approved_evidence`, which the arc asks again behind
its requests and records beside the approved subject for every later move to
be held to: settled, passing, current evidence covering the configured
verification, a refusal in the words its park carries, or a hold where the
proof could not be read. `reviewer` hands every returned verdict to that
disposition, and `review_resume` finishes one an earlier tick left waiting,
ahead of the round cap and the spawn and, on `fixing`, ahead of the
feedback scan, asking `review_handoffs` whether a handed request's developer
is still owed and `review_launch_park` whether a launch that may have run
moved on, parking it there where it shows nothing. Every write those owners
declare through `review_writes` is a guarded commit of the pinned state --
the handoff's prepared before its feedback is posted. The
parks a failed verify gate or squash takes on the approval road are filed in
`review_parks` too, behind notices of their own.
`review_records` writes what the round puts down -- the spec and subject ahead
of the spawn, the session on its return -- and reserves the whole round, at
its widest, in the measurement a developer report is accepted under.
`review_coverage` holds every approval to the subject standing when it is
acted on: resolved again whole before `approval` may take the verdict that
comes back, and the approved report and the requirements read again before
the squash tail, the settled squash handoff, or `in_review` relies on it.

`models` and `state` carry the records and the wire keys the rest share.
Callers import the owner they need, so this initializer binds nothing: the
dispatcher resolves one handler per issue, and an eager binding here would
charge every importer of one stage for the reviewer spawn, the verify runner,
and the watermark walk it never reaches.
"""
