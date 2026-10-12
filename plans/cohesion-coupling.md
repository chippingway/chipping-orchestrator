# Cohesion and coupling proposals

Checked against the implementation on `origin/main` at `6a15cfe6c` on 21 October 2026. The report is the starting
evidence; the [contracts register](../docs/contracts.md) defines the project-wide guarantees and their limits, with
protocol details in the [architecture](../docs/architecture.md), [state machine](../docs/state-machine.md), and
[agent contracts](../docs/workflow.md). This is a non-authoritative working note. It abstracts the architectural
findings from the particular backend and does not revalidate the report's operational measurements or live issue/PR
status.

The main proposal is to organize shared behavior around the things whose invariants it protects: an agent attempt,
a developer session, a publication, and its evidence. A stage should own the meaning of those things for its phase
of the workflow. Currently, several shared responsibilities are housed in a stage, and stages repeatedly reconstruct
execution and recovery rules from loosely related fields.

Ownership moves must preserve the landed contracts. Stronger completion capture, earlier evidence invalidation, and
other lifecycle changes below are separate behavioral proposals, not guarantees the implementation already provides.
Each chosen behavior change needs its affected contract, specification, implementation, and checks updated together.
The rewrite-finalization limits called out in section 6 remain documented limitations; changing package boundaries
does not resolve them.

## Evidence in the current tree

An AST scan of imports under `orchestrator/`, including imports inside functions, confirms **60 runtime modules outside
`implementing` import that package**, which contains **92 Python modules, including its initializer**. These counts
describe ownership spread, not a quality score or proof of an initialization cycle. The most reused owners include
`late_gate_models` (17 external importers), `late_records` (16), `session_read` (12), and `late_publication_state` (11).
Publication ownership therefore deserves as much attention as developer execution.

- **Execution facts:** [AgentResult](../orchestrator/agents/models.py),
  [result assembly](../orchestrator/agents/runner.py), and
  [session classifiers](../orchestrator/workflow/stages/implementing/session_read.py) divide process facts, provider
  diagnostics, session interpretation, and workflow decisions among owners; consumers must reconstruct their
  relationships.
- **Developer lifecycle:** [execution](../orchestrator/workflow/stages/implementing/execution.py),
  [session](../orchestrator/workflow/stages/implementing/session.py), and
  [resume](../orchestrator/workflow/stages/implementing/resume.py) house shared launch, rotation, recovery, and session
  persistence in one workflow-label package while serving several stages.
- **Publication policy:** [late gate](../orchestrator/workflow/stages/implementing/late_gate.py), the `late_*` owners
  beside it, and [workflow/late_split](../orchestrator/workflow/late_split/) divide one cross-stage
  publication/adjudication responsibility between a shared domain and implementation-stage internals.
- **Git versus workflow:** [transfer permits](../orchestrator/git/base_sync/transfer_permits.py),
  [terminal handoff](../orchestrator/git/base_sync/terminal_handoff.py), and
  [publication rewrite](../orchestrator/git/publication/rewrite.py) reach upward for authorization and durable workflow
  effects. The landed [recovery checkpoints](../orchestrator/git/base_sync/checkpoints.py) also depend on workflow's
  guarded commits and evidence vocabulary. Deferring imports avoids initialization problems but retains semantic
  coupling; extracting these owners must retain the checkpoints and their stop conditions.
- **Durable state:** [tracked invocation](../orchestrator/workflow/engine/usage.py),
  [guarded commit](../orchestrator/workflow/engine/pinned_commit.py), and stage-level `write_pinned_state` calls provide
  a common launch-charging boundary, while completion capture and mutation discipline differ by path. Guarded quota
  retirement and docs launch records already protect specific completion obligations. Rewrite finalization and
  base-rebase recovery use checkpoints over the tick's last confirmed reading, preserving its staged changes through
  [tick-state commits](../orchestrator/workflow/engine/report_commits.py).
- **Rewrite finalization:** [the finish coordinator](../orchestrator/workflow/engine/rewrite_finish.py) already owns
  one policy for ordinary publication, replay retry, and recovery of an already-landed push. Its evidence,
  abandonment, announcement, park, and retirement writes use the same checkpoint contract. The separate
  settled-evidence policy and its move-reading hooks have been removed; they are not extraction targets.
- **Recovered work:** [implementing recovery](../orchestrator/workflow/stages/implementing/spawn.py) and
  [documenting recovery](../orchestrator/workflow/stages/documenting/run.py) represent existing commits with synthesized
  `AgentResult` values, mixing candidate provenance with execution status. Documenting's unfinished-pass guard runs
  before its recovered-commit shortcut.
- **Protocol ownership:** `agents.models` imports `ToolLifecycle` from `observability.usage.agy_events`; backend
  execution also consumes that parser. Correctness depends on an owner whose package responsibility is observing runs.

## Proposed responsibility boundaries

The names below illustrate ownership boundaries. Existing cohesive owners should be retained where they already
serve the responsibility; this is not a request to create every package before changing behavior.

- **`agents/` and `agents/protocol/`:** CLI invocation, provider decoding, process/protocol facts, and authoritative
  session identity. Return an execution result with preserved evidence and explicit uncertainty.
- **`workflow/execution/`:** Admission, lifetime charging, attempt identity, durable completion capture, and
  launch/completion reconciliation. Return an attempt result or an explicit deferred decision.
- **`workflow/developer/`:** Developer session planning, pinning, rotation, retirement, and bounded recovery. Return a
  session plan and developer-operation result.
- **`workflow/publication/`:** Authorize a named candidate, coordinate push/PR publication, and settle receipts.
  Return a published, held, or refused candidate with its exact identity.
- **Existing `workflow/late_split/`:** Size-adjudication generations, entitlements, lineage, and their recovery.
  Return a decision about the named contribution and its publication rights.
- **Workflow report, verification, and rewrite owners:** Each domain's records, proofs, publication, reconciliation, and
  settlement. Return explicit evidence and outstanding obligations.
- **Existing guarded pinned-state owner:** Fresh reads, declared field changes, merge rules, and edit outcomes. Return
  confirmed, refused, or unconfirmed writes, advancing the tick's baseline only from confirmed checkpoints.
- **Stage packages:** Stage inputs, prompts, completion requirements, and routing.
  Return decisions specific to that stage.
- **`git/`, `github/`, and observability:** Git operations and facts, remote transport, and observation projections
  respectively. Return operation results without selecting stage policy.

Dependencies should point from workflow policy to operations and facts. Dispatch is a deliberate composition
boundary: the engine selects a stage, and stages call shared workflow services.

```mermaid
flowchart TD
    Engine[Engine: admission, reconciliation, dispatch] --> Stages[Stage policy]
    Stages --> Developer[Developer session lifecycle]
    Developer --> Attempts[Shared attempt boundary]
    Engine --> Attempts
    Attempts --> Agents[Agent execution and protocol facts]
    Stages --> Publication[Publication coordinator]
    Publication --> Late[Size adjudication]
    Publication --> Git[Git operations and candidate facts]
    Attempts --> State[Domain mutations under the issue claim]
    Publication --> State
    State --> GitHub[GitHub state transport]
    Observability[Observability projections] --> Agents
```

The existing lower-layer imports of the narrow workflow vocabulary remain permitted. The target removes lower-layer
imports of stage decisions and coordination. Direct imports from defining owners remain the rule; another facade,
service locator, or registry would add indirection without improving ownership. Preserve the declared public exports,
settings reads through `orchestrator.config`, and the unloaded engine when importing workflow labels
([C-13](../docs/contracts.md#c-13-module-ownership-and-public-surfaces)).

## 1. Give execution facts one owner and keep stage decisions separate

Evolve `AgentResult` into a consistent, read-only result once decoding is complete. Keep process termination,
protocol completion, unfinished tools, failure categories, requested/returned session identities, and final reply
as distinct facts. Preserve the original process return when known and the normalized status separately. Unknown
protocol completion or identity must remain unknown rather than becoming success through missing fields.

Provider adapters should decode provider messages and session-health evidence. Move provider marker matching out of
`implementing/state.py` and `session_read.py`; keep session pin selection in the workflow. Define shared protocol
envelopes and tool lifecycle facts under `agents/`, and let usage and trajectory owners project those facts. Their
rendering and aggregation may differ, but identity, ordering, and terminal interpretation need one explicit contract.
Keep pricing and presentation in observability. Avoid parsing correctness evidence through a telemetry recorder.
Keep prompt/reply changes paired with their parsers and role-specific malformed-reply handling
([C-08](../docs/contracts.md#c-08-agent-reply-protocols)); a new execution result does not change the reply protocol.

A single failure enum should not erase simultaneous facts such as quota exhaustion, timeout, and unfinished tools.
Shared policy should answer operation-specific questions: whether an attempt completed, whether a conversation may
be resumed, and whether bounded automatic recovery is eligible. A stage separately decides whether preserved commits
can be published and whether its task is complete. A new commit proves neither completion nor verification.

**Benefit:** provider changes stay within execution decoding and shared lifecycle rules; stage code consumes stable
facts rather than adding another branch to every classifier chain.

**Check:** run the same composite outcome through recovery and stage policies. An unusable session is never resumed;
implementation salvage remains distinguishable from documentation completion and review approval.

## 2. Extract the shared developer lifecycle from `implementing`

Move shared responsibilities from `execution.py`, `session.py`, `session_read.py`, `session_retirement.py`,
`quota_retirement.py`, `quota_record.py`, and the shared parts of `resume.py`, `resume_request.py`, `models.py`, and
`state.py` to a neutral developer owner. Classify
helpers by responsibility before moving them: stage prompts, initial implementation setup, and implementation routing
stay with `implementing`; provider classifiers belong with agents; common comment formatting belongs with messages.

Preserve the existing quota-retirement boundary: every developer attempt retires an Antigravity quota-stopped
conversation before its pause check, and unresolved retirement holds later launches. The host record is armed before
an Antigravity launch; an unconfirmed retirement withholds the tick's state from whole-snapshot writes. These are
implemented lifecycle guarantees to retain through extraction, including their refusal to re-pin a retired conversation.

Replace the coordinator's `dict[str, object]` options and positional resume payload with typed requests containing the
locked command spec, role/stage attribution, worktree, delivered input, and recovery authorization. Keep the existing
launch fingerprint and budget contract. A request should state the policy it needs rather than pass enough mutable
context for the coordinator to infer the caller's intention.

The lifecycle should reconcile session state, plan an attempt, invoke the common tracked boundary, apply that attempt's
session effects, and only then decide whether another attempt is permitted. Initial, fresh-session retry, and bounded
command continuation are separate attempts. Returning only the last result must not discard earlier identity,
diagnostics, retirement obligations, or usage.

Use a result that names why work stopped instead of a tuple containing a boolean `paused`. Distinguish an actual pause,
backlog hold, shutdown, budget refusal, and unresolved persistence. Also distinguish `AttemptFinished` from
`RecoveredCandidate`: recovering existing commits should carry the candidate and its recorded provenance, without
manufacturing a successful agent run. Recognizing recovered commits spends no new run; completing publication still
has report/evidence obligations and charges any actual agent invocation.

Session extraction must retain the pinned backend and full arguments on both resume and replacement of a failed
developer conversation ([C-14](../docs/contracts.md#c-14-pinned-session-commands)). Keep environment filtering and
credential resolution at the execution boundary: tokens and their aliases never come from `.env`, and filtering
does not isolate a process from the host user's credential files
([C-11](../docs/contracts.md#c-11-credentials-and-execution-boundaries)).

**Benefit:** fixing, documenting, conflicts, validation follow-ups, and other developer consumers share one lifecycle
without importing another stage's internals. New recovery rules have one execution owner.

**Check:** fresh and resumed developer paths preserve the exact command spec and worktree, charge every actual attempt,
respect the continuation bound, and retain session retirement across all callers. Reviewer rounds remain fresh;
question, discussion, and decomposer sessions retain their own role-specific policies.

## 3. Pair durable completion with the existing durable launch boundary

Extend the responsibility around `_run_agent_tracked`, rather than adding independent completion checkpoints to each
stage. It already provides a common place to refuse a launch and persist the lifetime charge before invoking the CLI.
That is also the place to establish an unresolved attempt obligation and capture a returned attempt before ordinary
stage effects can discard it. Reuse existing ledger identity and compatible records where their semantics suffice.
Completion capture is additional behavior; it must not refund or replace the lifetime charge. A persisted charge
survives failed launches, crashes, retries, and restarts. Every actual retry spends a run, and only the trusted
`/orchestrator add-agent-runs N` grant widens the ceiling of an issue parked at its lifetime limit
([C-15](../docs/contracts.md#c-15-lifetime-agent-run-budget)).

Capture bounded result facts, authoritative session identity, available per-invocation usage, and the reference to any
report/evidence obligation. Associate them with a stable attempt identifier and the launch's frozen inputs. Do not put
raw streams into the pinned comment: respect its size limit, and leave optional diagnostic retention in observation
sinks. Stage interpretation of a report belongs after capture, under the appropriate domain contract.

Separate completion/safety writes from ordinary effects. Both `paused` and `backlog` hold work after a run returns;
preserve their existing accounting and session-safety exceptions, and each park's specific resume condition
([C-10](../docs/contracts.md#c-10-pauses-and-parks)). The proposed capture boundary should preserve required completion
facts without publishing, settling delivered-input watermarks, or routing through a live hold. A hold does not undo
earlier writes or commits. Every automatic second attempt must wait for the first attempt's required effects to
settle. Reconcile before planning, and revalidate session identity and authorization immediately before launching.

Use GitHub for general attempt intent and completion, while preserving the documented host-local quota record as an
existing recovery obligation ([C-01](../docs/contracts.md#c-01-durable-workflow-state-and-recovery)). Persist unresolved
intent before external work, refuse launch if that write cannot be confirmed, and hold later launches until the
obligation is reconciled. A crash can still lose a returned reply; an unresolved intent preserves uncertainty rather
than claiming that reply is recoverable. Missing evidence may require a human decision.

The current [quota record](../orchestrator/workflow/stages/implementing/quota_record.py) is flushed before a launch
depends on it, survives restarts on the same host, and is invisible to another host or a fresh `WORKTREES_DIR`.
An unresolved arming holds developer launches until its outcome is resolved; it is not reconstructible from GitHub
alone. Fold this obligation and the docs launch record into the common attempt contract without dropping either.
Replacing the host record would need an explicit migration preserving its pending retirements and backup/restore
contract. Logs and process dictionaries cannot substitute for durable attempt intent.

**Benefit:** pause, restart, and failed persistence become attempt-lifecycle concerns instead of repeated stage repairs.

**Check:** pause after either attempt, restart after return, and lose the completion-write response. The next tick
reconciles or holds, preserves each charge and available usage once, and cannot silently relaunch a retired session.

## 4. Put publication policy above git and outside a single stage

Give cross-stage publication coordination a neutral owner. Move the shared policy in `implementing/late_gate*`,
`late_push`, `late_publication*`, `late_transfer*`, `late_rewrite`, and related recovery owners according to what they
protect. Size-adjudication records and entitlements belong with the existing `late_split` domain; the coordinator that
authorizes and settles an exact publication belongs with publication. Avoid moving every `late_*` file as one bundle:
some implement stage-specific routing, while others define contribution identity or transport effects.

Continue the direction established by `engine/base_refresh.py` and the workflow rewrite coordinators. Git should
prepare and observe candidates, measure contributions, perform rebases/squashes, push named commits under the existing
lease protections, and report operation results. Workflow should read adjudication permissions, decide holds and parks,
record report/evidence debt, publish notices, and select labels. Move these decisions out of git's persistence,
transfer, and publication-rewrite paths instead of relocating their upward imports to another shared package.

Pass candidate identity and expected remote identity across the boundary. A workflow permit must remain bound to the
exact contribution and commit it authorized, and workflow must revalidate it at the actual publication boundary.
Lower-level git operations retain their checkout, commit, and lease checks. A successful git operation reports what
landed; it cannot independently declare workflow settlement complete. Agents never push, and the orchestrator never
merges pull requests ([C-07](../docs/contracts.md#c-07-publication-authority-and-exact-revisions)). Authentic pinned
state is separate from trusted issue/comment input, and neither alone authorizes publication or cleanup without the
current evidence ([C-04](../docs/contracts.md#c-04-authentic-state-and-trusted-input)).

Preserve recovery's ownership check before a reset or an unguarded gate, push, or terminal-handoff effect. A record
that differs from the last confirmed attempt/evidence reading stops that operation. Terminal handoff clears the
attempt and its debt, and settles or drops its transfer, in one confirmed checkpoint before reporting that new
transfer. A refused or unconfirmed checkpoint reports no new transfer; if the unconfirmed write landed, a later tick
reads its durable proof and reports it. These are existing constraints on moving policy out of git.

**Benefit:** a new publication rule has one owner across implementation, fixes, docs, conflict resolution, and automatic
rewrites. Git can be understood and tested without loading stage authorization records.

**Check:** change the candidate or remote head between approval and push, interrupt a rewrite, and lose a push response.
Publish only the authorized object or defer; use remote evidence and receipts to reconcile what landed without a
second adjudication, destructive reset, or duplicate publication.

## 5. Keep domain mutations within the issue writer claim

Make field ownership and write outcomes explicit for session state, completion accounting, and shared parks. Retain
the landed guarded pinned commits and their prerequisites and failure handling. Existing whole-snapshot writers
remain valid where their domain contract permits them; checkpoint paths retain their guards. Each domain declares
the fields it owns, prerequisites it decided on, and how additive values merge. Unrelated and unknown fields must
survive writes.

Dispatch and base refresh take the issue's claim before reading it and hold it through their last write. Within that
operation, earlier writes are sequential checkpoints: another orchestrator writer cannot change the issue's pinned
comment or labels meanwhile. Do not add machinery to adopt or repair such a writer's intervening records. A successor
written between separately claimed operations remains real and is read after the next operation acquires the claim.
This exclusion requires pollers on one host with the same explicit `WORKTREES_DIR`; artifact maintenance also needs
exclusive access to that host's worktrees ([C-05](../docs/contracts.md#c-05-writer-claims-and-artifact-maintenance)).

The checkpoint baseline is `PinnedState.synced`, the reading the tick last confirmed, rather than its currently
staged `data`. A confirmed commit takes in the landed state and advances that baseline. Preserve the tick's staged
session, usage, watermark, and gate changes across a checkpoint, including a captured-run abandonment, using each
field's merge rule. Accounting should consume each staged delta once; the finalization exception in section 6 needs
a separate behavioral fix.

Retain the checkpoint guards' refusals for changed prerequisites and conflicting owned fields, and stop dependent
work after a refused or unconfirmed write. Leave the comment as it stands, withhold the tick's state from
whole-snapshot writes, and make no effect that depended on that checkpoint; the next tick reads afresh. Retain the
recovery checkpoint's stop on comment overflow too, even when the general report-commit owner would allow other work
to make room. Preserve the checks before effects such as a checkout reset that precede their record. These are the
landed checkpoint semantics ([C-06](../docs/contracts.md#c-06-guarded-writes-and-recoverable-effects)); the settlement
limitation in section 6 remains separate.

Put wire-field definitions and typed readers beside the domain that governs them. Session keys should not be imported
from `implementing` merely because that stage first wrote them. Validate internal records while preserving the existing
JSON keys, missing-versus-null distinctions, comment markers, watermarks, and event payloads. A move is not a schema
migration. The same compatibility boundary covers branch/ref names, host record formats, command specs, and logger
names ([C-03](../docs/contracts.md#c-03-persisted-and-externally-consumed-formats)). Retain supported legacy reads until
an explicitly authorized compatibility cutover.

Shared fields need an explicit rule rather than competing ownership claims. For example, usage totals are merged by
the accounting owner, input watermarks by the delivery contract, and `awaiting_human`/`park_reason` updates must depend
on the park being answered. A session repair must not clear an unrelated publication hold. Return confirmed, refused,
and unconfirmed write outcomes; a refusal wrote nothing, while an unconfirmed write proves neither success nor
absence. An unreadable record or artifact is no proof of absence either. Read back what landed before retrying a
publication, and preserve each domain's receipt and prerequisite checks.

Preserve handling for crashes between writes, refused or unconfirmed edits, comment capacity, and changes outside the
orchestrator: humans, labels, issue text, PRs, remote branches, configuration, and checkouts. Comment PATCH replaces a
whole body, and guarded rereads are not server-side compare-and-swap. Keep the supported host-local claim scope;
better mutation ownership does not create an atomic transaction across labels, comments, pushes, or multiple hosts.

**Benefit:** stages use explicit domain changes and recovery outcomes within the existing single-writer contract.

**Check:** apply session, usage, evidence, and watermark updates as sequential checkpoints; interrupt between writes,
refuse an edit, lose its response, or change a prerequisite from outside the orchestrator. Assert the stop, the
unchanged external record, and the withheld tick state; then acquire a new claim and read what the prior operation
left. Preserve unrelated fields and hold downstream effects until the domain can prove settlement.

## 6. Give report, verification, and rewrite families cohesive homes

The `engine/report_*`, `verification_*`, and `rewrite_*` families already represent distinct domain lifecycles. Group
their records, proofs, publication, and reconciliation under focused workflow owners, leaving tick admission,
scheduling, and dispatch in `engine`. This improves cohesion only when callers use a domain operation instead of
reaching through several implementation helpers. Moving filenames alone does not achieve that.

Keep the single [finish coordinator](../orchestrator/workflow/engine/rewrite_finish.py) for ordinary publication,
replay retry, and recovery of a push already landed. It consumes git's named landing and the state read under the
issue claim; its outcomes distinguish routed, continued, parked, held, refused, unconfirmed, and unfinishable work.
Its own writes and [recovery's checkpoints](../orchestrator/git/base_sync/checkpoints.py) retain their declared
prerequisites over the last confirmed reading. Each write names the attempt, evidence, report, publication, or park
records its decision uses. A captured-run abandonment must survive a later park or continuation, carrying the tick's
staging with it; a reset retires only the records its actual outcome abandons.

Keep developer reports and verification evidence distinct: a report describes work; verification establishes command
results under a particular context. Relate them through existing attempt, contribution, head/tree, requirements, and
review identities. Approval names the PR head, requirements revision, and developer report, backed by settled passing
verification; a changed report or requirements invalidates approval even when the head is unchanged
([C-09](../docs/contracts.md#c-09-reports-review-subjects-and-verification)). A rewrite coordinator must state which
evidence carries, which becomes invalid, and which remains owed under the existing protocol. Reuse its exact-evidence
and receipt contracts rather than inventing a second definition of a valid head. Evidence an earlier finish settled
and left current is routed as it stands; the fresh reviewer proves it current before relying on it.

Rewrite finalization reconciles its notice against the PR and its `base_rebased` event against the audit log and its
rotated copies. This is the only audit read-back exception; logs and analytics otherwise stay out of workflow
decisions ([C-12](../docs/contracts.md#c-12-observation-and-the-audit-recovery-exception)). An unreadable audit log
holds the finish. With no audit log, the attempt's event record counts as filed unless the current process's shared
[owed-event ledger](../orchestrator/workflow/engine/owed_events.py) still owes it. That ledger keys the event kind,
issue, and complete event identity and is shared with the repository client's workers. It supplies no durable
attempt capture, and permits at-most-once event delivery across a restart without a log. Do not extend audit-based
reconciliation to parks or stage-entry events.

The [state-machine overview](../docs/state-machine.md#per-tick-flow-workflowengineticktick) links the base-rewrite
finalization contract, whose **Open** section names five remaining behaviors:

- Settled evidence whose context changed between claims stays current through recovery's announcement, relabel, and
  retirement; the reviewer's proof refuses it later. Earlier invalidation would be new behavior.
- A relabel is recovered from the announcement mark and the label alone. A lost stage-entry event is not repaired,
  including the interruption where the issue already wore `workflow:validating`; delivery there is at most once.
- The base, landing, and evidence binding are not re-read after announcement or relabel requests. Movement during
  those requests can be routed over and the attempt retired; additional checks would strengthen that boundary.
- The verification settlement's ledger write can take in the whole comment after its own commit is refused. An
  external edit settling the captured transaction can therefore be treated as this finish's answer. This is a
  documented limitation of the stop rule, not permission to adopt a second orchestrator writer inside a claim.
- The `base_rebased` event record commits a copy carrying the tick's staged changes but takes back only its event
  member. The following checkpoint can apply staged usage totals again. This duplicates usage accounting, without
  launching or reserving another agent run; fixing it must preserve the lifetime ledger's no-refund rule.

Keep these limits visible when extracting owners. Each selected correction needs a separate behavior change and
checks of its supported interruption or external-change case; none requires restoring the removed settled-evidence
policy or treating a second writer inside the claim as normal.

Recovery belongs with the obligation being recovered. The engine asks those domains to reconcile in an explicit,
documented order; each returns settled, held, or deferred with a reason. Preserve existing cancellation, pause,
adjudication, report, and verification precedence. Extract shared verification operations or notice rendering from
stage owners when engine code needs them, while keeping the stage's approval decision local.

**Benefit:** adding a producer of reports or verification does not require it to understand every record reader,
publication helper, and recovery branch in the engine.

**Check:** publish code, interrupt report delivery, rewrite the head, and resume. A reviewer or merge-ready route sees
evidence for the current context; pending obligations settle through receipts without duplicate posts or stale
approval. Keep notice, `base_rebased`, and stage-entry recovery expectations distinct, including their at-most-once
limits, and test any chosen correction to the documented open behaviors on its own.

## 7. Keep stage policies small, explicit, and different where required

A stage handler should coordinate its inputs, choose its prompt and role policy, consume an attempt or recovered
candidate, decide its own completion condition, and request guarded effects from shared owners. Factor a pure decision
function where branch ordering is difficult to review. Do not introduce a common stage superclass or a universal
success handler: the stages have different obligations.

- **Implementing:** Keep initial implementation inputs, salvage disposition, and initial PR handoff local. Consume the
  developer lifecycle, report recording, and candidate publication.
- **Fixing:** Keep feedback batches, debounce, fix-round spending, ACK versus committed fix, and the return route local.
  Consume the developer lifecycle, delivered-input settlement, and publication.
- **Documenting:** Keep the full docs prompt, checked-head identity, explicit no-change/completed-update verdict, and
  final-docs route local. Consume the developer lifecycle, candidate provenance, publication, and evidence.
- **Validating:** Keep review rounds, verdict interpretation, approval conditions, and change-request handoff local.
  Consume fresh reviewer attempts, developer follow-ups, and verification and rewrite services.
- **Conflicts:** Keep the conflict-resolution task and completion checks for the intended branch/base local. Consume the
  developer lifecycle, git conflict facts, and guarded publication.
- **Decomposing, blocked, umbrella:** Keep scope decisions, manifest/dependency semantics, and family coordination
  local. Consume common attempts, domain persistence, and existing adjudication contracts.
- **In review:** Keep human feedback scanning, watermarks, merge/close handling, and readiness conditions local. Consume
  current publication/report/verification facts.
- **Question and discussion:** Keep their conversation contract, role session policy, and allowed effects local. Consume
  common attempt capture and delivered-input facts.

Move incidental shared readers out of sibling stages when several stages need them. Keep intentional stage dispatch
in the engine and represent handoffs with explicit prerequisites and receipts. Pass minimal typed values at service
boundaries instead of requiring each helper to know the entire stage context and mutable pinned record.
Route through the existing label readers and write guards: orchestrator relabels leave at most one current workflow
label while preserving repository labels, and readers still tolerate human-added multiple labels and legacy spellings
([C-02](../docs/contracts.md#c-02-workflow-labels-and-transitions)).

For example, documenting can accept `CompletedUpdate(candidate)` or `CompletedNoChange(checked_head)` only after its
execution and documentation contracts hold. A failed attempt that left a commit remains a failure with preserved work;
its commit alone cannot mint a docs verdict. Implementing can separately permit salvage through its existing safety,
report, and publication checks. Recovery must establish the earlier candidate's provenance before either decision.

The existing [failed-pass owner](../orchestrator/workflow/stages/documenting/failed_pass.py) already enforces that
distinction for Antigravity: a failed pass parks even with a commit or a no-change reply. Its guarded
`docs_launched_sha` record blocks recovered-commit publication and base refresh until the pass is accounted for.
A trusted continuation reruns the full docs prompt under the pinned command, using a fresh conversation where the
quota retired the earlier one; successful completion may then publish the preserved commit. Preserve this behavior
when introducing explicit results.

**Benefit:** shared safety rules change centrally while documentation, implementation, review, and conversation
semantics remain visible in the stages that own them.

**Check:** a compact policy table per stage covers complete, failed, deferred, and recovered inputs, including committed
work beside a failed result. Assert the resulting labels, verdicts, reports, and next-tick behavior.

## 8. Measure improvement through boundaries and failure journeys

Extend the existing import checks to hold the intended ownership direction, including imports inside functions.
As responsibilities move, remove the corresponding exceptions in `tests/repository/test_layering.py`. Shared workflow
services should not import stage internals, and git should not import publication/adjudication coordination. Keep the
intentional engine dispatch and narrow workflow-vocabulary exceptions. The declared recovery-checkpoint exception
stays until its coordination is moved with its guarantees; removing its guarded writes is not a layering fix.
Preserve clean-process import checks and one defining owner per seam; move tests and patch targets with that owner.

Add focused behavioral checks at the boundaries that the report exposed:

- Adapter contracts with sanitized, version-identified streams: terminal completion, tool finality, session identity,
  and per-invocation usage on resumes. Preserve unknown or conflicting evidence explicitly.
- Attempt-chain checks: every actual launch is charged and captured, every required session effect settles before
  recovery, and a refused launch or recovered candidate cannot impersonate a completed run.
- Multi-tick journeys: a failed attempt with commits, pause after completion, restart before settlement, human
  continuation into a fresh session, and a moved candidate before publication.
- Persistence fault injection through existing doubles: refused edits, accepted edits with lost responses, comment
  capacity, malformed records, external changes, and state left by earlier claimed operations. Competing-poller
  checks should prove claim exclusion and handoff between operations, not interleave two writers inside one claim.
  An unexpected attempt/evidence change inside the claim should prove a stop with the record kept, never adoption
  or repair of that record. Include staged changes carried through abandonment and terminal transfer reporting only
  after its checkpoint is confirmed.
- Direct assertions for forbidden extra launches, duplicate pushes/posts, repeated charges or usage, and incorrect
  delivered-input consumption. Separate the finalization usage-accounting fix from ownership-only moves, and retain
  the documented at-most-once event cases. Observe durable state and what the next tick does, not same-package helper
  calls.

Keep report/verification contracts and wire-format checks alongside these journeys. Isolate adapter probes and manual
smoke runs from operational observation sinks. Tests should establish invariants across owners, not mirror the helper
sequence. Reduced change propagation is the practical success measure: a provider failure rule should not edit every
stage, and a publication rule should not edit git's workflow callbacks. File count and module size are supporting data.

## Adoption order and constraints

Use the contracts register and the finalization contract's guarantees and open limits as the acceptance baseline.
Choose any gap to close explicitly, with its own behavioral change and checks, before claiming a stronger contract.

1. Define execution facts and explicit stage policies in the current owners. Preserve the implemented quota-retirement,
   failed-docs, and rewrite-checkpoint safeguards. Keep selected completion/recovery corrections separate from package
   moves.
2. Extract developer lifecycle around the existing tracked boundary. Add explicit deferred/recovered results and
   durable completion handling in separate behavioral changes, preserving lifetime charging and role-specific session
   behavior.
3. Extract shared publication/adjudication coordination and remove upward git policy calls. Preserve exact candidates,
   leases, authorization receipts, and recovery ordering throughout.
4. Clarify domain mutations within the issue writer claim and organize report/verification/rewrite ownership as
   callers are migrated. Tighten architecture checks as each responsibility acquires its final owner.

Separate moves that preserve behavior from changes to lifecycle semantics so regressions have an identifiable cause.
Use existing runners, GitHub doubles, locks, and commit machinery; no external dependency or new service is needed.
Update authoritative module inventories and owner patch targets with any future move, and update the relevant
contract, specification, and behavioral checks together when a guarantee changes. Preserve workflow labels,
pinned-state fields, markers, watermark namespaces, event shapes, branch/ref and logger names, host record formats,
pinned command specs, lifetime charges and grant rules, and pause/backlog/close protections. These proposals authorize
no compatibility migration or expansion of the concurrency model.
