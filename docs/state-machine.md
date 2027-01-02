---
description: >-
  The label-based state machine that drives each GitHub issue from pickup to a terminal label, with its
  pinned-state keys and what each stage handler does.
---
# Workflow state machine

Read [Contracts and invariants](contracts.md) for the project-wide state, compatibility, and recovery rules.

This area documents the label-based state machine that drives every GitHub issue from pickup to terminal. It is split
out of [`architecture.md`](architecture.md), which keeps the high-level overview, the top-level module map, and the
process / agent / push model. Workflow labels and pinned-state JSON keys are current formats under
[C-03](contracts.md#c-03-persisted-and-externally-consumed-formats) — live issues already carry them — so this area is
where label spelling, the transitions between them, and each handler's behavior are authoritative.

## The pages in this area

- [`state-machine/labels-and-state.md`](state-machine/labels-and-state.md) — the label set and the control labels, the
  typed states and the transition guard, the obsolete bare labels no reader takes for a state, what one tick reads and
  writes per issue, and every pinned-state key a handler depends on.
- [`state-machine/delivery-stages.md`](state-machine/delivery-stages.md) — pickup, the user-content drift hook,
  decomposition and the family walks, and the dev / reviewer / docs loop through `in_review`, `workflow:fixing`, and
  `workflow:resolving_conflict`.
- [`state-machine/conversation-stages.md`](state-machine/conversation-stages.md) — the two operator-applied
  conversation stages, `question` and `discussion`, including the plan PR a confirmed design earns.
- [`state-machine/lifecycle.md`](state-machine/lifecycle.md) — the compact label-lifecycle reference diagram.

Every section below keeps its heading here as a summary of what moved, so a link written against this page still lands
on the answer.

For the multi-repo dispatch, module map, and push model, see [`architecture.md`](architecture.md). For agent roles,
prompt contracts, and command specs, see [`workflow.md`](workflow.md). For env vars and the operator runbooks beside
them, see [`configuration.md`](configuration.md). For the audit event log and analytics sink, see
[`observability/event-streams.md`](observability/event-streams.md); for the usage parser over them,
[`observability/usage.md`](observability/usage.md); and for the map over every observability surface,
[`observability.md`](observability.md). For the security checklist, see [`security.md`](security.md).

## Workflow labels

The rules for relabels and human edits are in [C-02](contracts.md#c-02-workflow-labels-and-transitions).
`workflow:<tag>` is the **wire label**: the literal string on the GitHub issue that a label write puts there, the
transition guard checks, and the per-tick dispatcher partitions on. A bare `<tag>` is the **stage**: the handler, the
subpackage under `orchestrator/workflow/stages/` holding it, and the identifier analytics rows, audit event payloads,
and agent-session attribution carry. `in_review`, `question`, `discussion`, `done`, and `rejected` were never
namespaced, so those read the same either way. On GitHub only the wire label names a state, so a bare
`implementing` on an issue is a repository label ([below](#obsolete-bare-labels)); an emitter handed a stage instead,
such as the late-split telemetry, checks it against the known stage tags and canonical labels at its own boundary.

The states, in lifecycle order: no label, `workflow:decomposing`, `workflow:ready`, `workflow:blocked`,
`workflow:umbrella`, `workflow:implementing`, `workflow:documenting`, `workflow:validating`, `in_review`,
`workflow:fixing`, `workflow:resolving_conflict`, the operator-applied `question` and `discussion`, and the `done` /
`rejected` terminals. Three non-workflow **control labels** modify behavior without occupying the workflow slot:
`backlog` (a "not yet" hard skip on a fresh issue), `paused` (the same hard skip on an in-flight one), and
`workflow:community_contribution` (applied by the per-tick open-PR sweep, never by an operator). Both hard-skip labels
are checked again right after every agent run returns. What each state means, what a mid-run hold withholds, and why
the prefix is a collision guard rather than the membership test are in
[`state-machine/labels-and-state.md#workflow-labels`](state-machine/labels-and-state.md#workflow-labels).

### Typed states and the transition guard

`WorkflowLabel` and `ControlLabel` in [`orchestrator/workflow/state.py`](../orchestrator/workflow/state.py) define
both vocabularies once; because `StrEnum` members *are* their wire strings, a member is the GitHub label verbatim.
Two guards run at `GitHubClient.set_workflow_label`, the label-write chokepoint, and at `move_workflow_label` beside it,
which the dependency release and a blocked parent's return to `workflow:ready` relabel through so a hold applied after
their last read is never written away: an always-strict **typo guard** that raises on a name outside `WorkflowLabel`,
and the **transition guard**
(`WORKFLOW_TRANSITION_GUARD` = `off` / `warn` / `enforce`, default `warn`) checking `current → new` against
`ALLOWED_TRANSITIONS`. Operator relabels through the GitHub UI bypass both. Three late-generation recovery writes also
skip the transition guard: restoring a live adjudication, restoring a closed cancelled owner to the cleanup sweep,
and finalizing its cancellation as `rejected`. The edge set, those exemptions, the
`orchestrator.state_machine` logger a rejection is filtered by, and how `create_child_issue` shares the typo guard for
its direct write are in [`state-machine/labels-and-state.md`][typed-states].

<a id="legacy-labels-and-the-migration-off-them"></a>

### Obsolete bare labels

**Only a current `WorkflowLabel` member or its exact canonical string is a workflow label.** A bare name an earlier
build wrote for a state that is namespaced now — `ready`, `fixing`, `implementing`, and the rest — is repository
metadata like `bug`. Routing reads past it, so an issue carrying nothing else reads as unlabeled; a relabel replaces
only the current workflow labels, so it stays on the issue alone or beside the canonical label of the state it
resembles; and the typo guard, the transition guard, the base refresh's stage holds, the label history, and artifact
ownership never take it for a state. Neither sweep reads one: the community sweep's dedup marker is
`workflow:community_contribution` alone, and the closed-issue sweep queries canonical names only. Nothing migrates such
a label or the issues carrying it: the startup label bootstrap **creates only the canonical labels a repository lacks**
and never looks up, renames, or deletes any other definition. The seven labels that were never namespaced — `in_review`,
`question`, `discussion`, `done`, `rejected`, and the `backlog` / `paused` controls — are canonical under their bare
spelling, not obsolete ones. Where each reader draws that line, and what an old issue with no pinned state and only an
obsolete label looks like, are in [`state-machine/labels-and-state.md`][obsolete-labels].

<a id="per-tick-flow-workflowtick"></a>

## Per-tick flow (`workflow.engine.tick.tick`)

One repo's pass runs the base refresh, the community-contribution PR sweep, and the repo skill-catalog emission, then
dispatches each pollable issue by workflow label. **Family-aware labels** (`workflow:decomposing`, `workflow:blocked`,
`workflow:umbrella`, unlabeled pickup) read and write cross-issue parent ↔ child state, so they fold into one bucket
per repo that drains sequentially; every other label fans out concurrently up to `MAX_PARALLEL_ISSUES_GLOBAL` /
`MAX_PARALLEL_ISSUES_PER_REPO`. An open `workflow:blocked` / `workflow:umbrella` issue joins only on the ticks
`DEPENDENCY_POLL_EVERY_N_TICKS` makes due — the first poll and every Nth after it, default `5` — and `1` dispatches it
every tick.

Only issue numbers cross the thread boundary: each worker mints its own `GitHubClient` and re-fetches the issue under
the issue's host-local writer claim, and skips, for that tick, an issue another poller on the host holds. A family
handler writes a child only under that child's claim, and the base refresh syncs a worktree only under its issue's.
Under that claim, ahead of every dispatch guard and handler, the issue's pinned comment is read and admitted: a record
admission refuses — an unsupported or missing version, or one that will not parse — stops the pass on every dispatch
path with nothing written, launched, charged, or relabelled, and an issue with no authenticated pinned comment is
fresh and starts. An admitted record naming no branch live work may use abandons a handler the same way before any
checkout, launch, or push ([branch refusal](state-machine/labels-and-state.md#branch-refusal)). The cap exemptions,
the `duplicate_active` gate, the writer claim, and what each step reads and writes are in
[`state-machine/labels-and-state.md`][per-tick]; the multi-repo dispatch and scheduler lifecycle around them are in
[`architecture.md#per-tick-flow-workflowengineticktick`](architecture.md#per-tick-flow-workflowengineticktick).

Two parks are answered by the dispatcher rather than by a stage. An issue standing on `agent_run_limit` has spent
every agent run it is allowed, so it is held ahead of the handler table, stepping aside for work that has ended — a
closed issue, or a recorded pull request that has merged or been closed — so a terminal arc can finish. The one
reading of a thread that lifts it is a trusted `/orchestrator add-agent-runs N`, bounded per command, which writes an
allowance of exactly `used + N`, the park the refused launch was on put back beside it, and lets that tick go on past
the hold ([the agent-run-limit
hold](state-machine/delivery-stages.md#the-agent-run-limit-hold-every-dispatch-ahead-of-every-handler)). The second is
`report_record_damaged`, taken by the developer-report reconciliation. It is announced once and then held silently,
and the same guard retires it once the record is repaired and settled or the field is cleared to abandon the report.
Where another route's park already stands, this one is not taken and the tick is not held: it takes its own park on
the tick after that one clears ([the developer-report
transaction](state-machine/delivery-stages.md#the-developer-report-transaction-every-dispatch)).

### Base refresh

Before any issue is dispatched the tick fetches `<remote>/<base>` once and rebases each existing per-issue worktree
onto it, so a long-lived worktree does not stay anchored to whatever base looked like when it was added. The refresh
is the workflow's (`workflow/engine/base_refresh.py`), and so are the order a PR-having worktree's route is taken in,
the ordinary publication of a clean rebase, and the order an interrupted attempt's recovery is asked in. That route
delegates the selection, the gates, the anchor, the attempt's records, the conflict handoff, the evidence, permit, and
accounting of a transfer, the publication's refusals, the recovery's readings of the attempt's record with its clears,
refusals, and parks, and the end of an attempt whose pull request is over to `workflow/auto_rebase/`, and the rebase
command, the proof a checkout is still the issue's own, the branch fetch and the heads read behind it, and the candidate
and its exact-candidate push or observation to the git `base_sync` owners. Each worktree is synced under its issue's
writer claim — the one every dispatch path takes, on the same key — so an issue another poller on the host is
dispatching or refreshing is left untouched for the tick and synced on a later one. Under that claim the issue's
pinned comment is admitted before any route reads a branch, a pull request, or a recovery anchor off it: over a record
admission refuses no route runs at all, and an admitted record naming no branch live work may use, or a checkout not
proven the issue's own, is left the same way ([branch refusal](state-machine/labels-and-state.md#branch-refusal)).

A pre-PR worktree rebases locally; a PR-having one in `workflow:validating` / `workflow:documenting` / `in_review` /
`workflow:fixing` pushes the clean rebase with a pinned `--force-with-lease`. Where the finish of that landing routes
the head, it has reset `review_round` and recorded the report
the landed head is owed (`developer_report_rewrite_debt`; a standing claim the rewrite cannot be carried onto is left as
it is) ahead of the write that clears its attempt, and relabelled to `workflow:validating`; a finish that stops or
leaves the head to another rebase is in the contract linked below. The issue reaches
`workflow:resolving_conflict` only when the rebase actually leaves conflicted files. That push goes through the size
gate before it is made, and the push itself publishes exactly the candidate the rebase left, leased to the head it
replaced. The `question` and `discussion` labels — and the parks and in-flight discussion records that outlive them —
skip both paths. A branch is also left where it is while a record somebody wrote ahead of the thing it describes stands
— a developer report recorded or bound and not yet settled, an Antigravity docs launch whose outcome nothing recorded
(`docs_launched_sha`), and a captured developer completion nothing has resolved among them.

A process lost anywhere in that rebase comes back to the record the attempt pinned. Every landed head — one the
refresh published itself, one its recovery's retry pushed again, and one its recovery found already standing — is
finished by the one workflow-owned finish (`workflow/engine/rewrite_finish.py`) over guarded commits, with one
post-push evidence decision made durable before the notice, the `base_rebased` event, the round reset, and the
relabel. What the finish owns, takes in, completes on, and holds or parks over is [its
contract](state-machine/delivery-stages.md#the-base-rewrite-finalization-contract). A replay the size gate hands to an
adjudication instead is handed to the late generation adjudicating it (`workflow/engine/rewrite_takeover.py`). The
records that freeze a branch, the failure modes, their durable `park_reason` tokens, and the refresh-owned retry are
in [`state-machine/labels-and-state.md#base-refresh`](state-machine/labels-and-state.md#base-refresh).

### Pollable issues and finalization

`gh.list_pollable_issues()` yields every open non-PR issue plus the closed ones still carrying one of the twelve
swept labels — the eight a terminal arc may still be owed on, and `workflow:decomposing`, `workflow:umbrella`,
`workflow:ready`, and `workflow:blocked`, whose closed issues are yielded for snapshot cleanup only and never reach
the stage handler their label names — so an external merge or an operator close finalizes cleanly instead of
stranding the issue. Each is queried under its canonical name only, so a closed issue carrying only an obsolete bare
label is not yielded. `CLOSED_ISSUE_SWEEP_EVERY_N_TICKS` batches that sweep to once every N ticks,
which is the knob for the GitHub primary-rate-limit cost it carries on a multi-repo host. Which labels are swept, why
the pre-PR labels are not, and how a closed `discussion` is held for its plan PR are in
[`state-machine/labels-and-state.md`][pollable].

### Pinned state

Per-issue durable state is a single **pinned comment** on the issue (`<!--orchestrator-state {...json...}-->`),
trusted as state only when the orchestrator's own account authored it and its whole body is the marker, and admitted
only when it is a JSON object carrying an actual integer `schema_version` equal to `1`. Genuinely new pins are stamped
with version 1 on first write; unsupported or malformed comments are preserved unchanged on GitHub and never
overwritten, replaced beside, or silently stamped as current, ordinary dispatch refuses their issue whole, the base
refresh runs no route over that issue's worktree, and the terminal-artifact maintenance pass keeps every checkout and
branch of that issue, however it ended.

Its keys group into agent identity, decomposition, PR / branch, the drift baseline, the HITL park, the in-review
watermarks, the final-docs handoff, fix routing, the crash-recovery anchors, counters and timestamps, the per-issue
usage meter, the lifetime agent-run ledger beside it — what the issue is allowed, what it has spent, and the launch
holding a charge — the `agent_run_limit` park a spent one leaves, and the additive `late_*` group a late generation is
adjudicated under, with the one commit an accepted candidate publishes under and the `decomposing` stage's own record
of the run that adjudicates one. Additive records sit beside them:

- `developer_report_*` — one report publication: the report a completed run delivered before its code went out, the
  transaction that report is bound into once a pull request carries the code, the report settled last, and
  the receipt one finished transaction leaves. Its owners read and write those records fail-closed, and the dispatcher
  reconciles an outstanding transaction ahead of every handler ([the developer-report
  transaction](state-machine/delivery-stages.md#the-developer-report-transaction-every-dispatch)).
- `developer_completion` — the bounded capture of one finished developer return, handed into the report delivery by
  one guarded commit. A pending one is decided by the dispatcher ahead of every handler — handed to its road's owner,
  retired as invalidated, or held where nothing can decide it — and it keeps its checkout out of the base refresh
  until then ([the captured-completion
  recovery](state-machine/delivery-stages.md#the-captured-completion-recovery-every-dispatch)).
- `verification_evidence_*` — the pending evidence transaction, the evidence settled last unless invalidated
  since, a bounded history of retired evidence, the receipt of the last one settled, and the highest revision spent.
  The dispatcher reconciles it directly behind the report, and its live producers are four: the returned-verdict
  disposition, the approval's squash, a landed automatic base rewrite, and a final docs pass ([evidence
  transaction](state-machine/delivery-stages.md#the-verification-evidence-transaction-every-dispatch)).
- `developer_report_rewrite_debt` — the report a rewrite of the pull request's head leaves owed, recorded by
  `workflow:resolving_conflict` for the heads its own push rewrites, by the base refresh as its finish announces a
  landed clean auto rebase, and by the authorized settlement of a replay a late generation took over. None is recorded
  where the comment has no room for it, which holds the head back from its reviewer, or over a standing claim
  the rewrite cannot be carried onto, which is left as it is; a final-docs pass records none. While any claim stands,
  readable or not, the dispatcher holds `workflow:documenting` and `in_review`,
  and the validating report hold resumes the developer for a fresh report of that head, with no human reply
  ([rewritten-head report debt](state-machine/delivery-stages.md#the-rewritten-head-report-debt-every-dispatch)).
- `decomposer_correction` — the one manifest correction an initial decomposition may be allowed once a completed run's
  answer fails validation, recorded as `pending`, `exhausted`, or `retired`.
- `dev_session_retirement` — the developer conversations retired as failed and whether the fresh conversation
  replacing the last is still owed. Nothing that clears the session pin or zeroes `silent_park_count` and
  `dev_resume_count` erases it, so a retired id is never resumed.

Most owners write the record whole from the state they read. A guarded commit lays only the fields its caller owns
over a fresh reading instead, refusing with nothing written where the comment, a record the decision rests on, or a
field the caller is changing moved, or where the whole candidate would not fit one comment. Every key, what writes it,
what spends it, and the guarded commit are in
[`state-machine/labels-and-state.md#pinned-state`](state-machine/labels-and-state.md#pinned-state).

## Stage handlers

Each workflow label dispatches to one `_handle_<label>` function under `orchestrator/workflow/stages/`, with two
exceptions that belong to no label of their own: one read of the issue's own pinned comment runs ahead of every
handler and can stop the tick outright, and a CLOSED issue on `workflow:decomposing`, `workflow:umbrella`,
`workflow:ready`, or `workflow:blocked` goes to the cleanup sweep instead of the stage its label names. The sweep acts
on no pinned record admission refuses ([closed-owner cleanup
sweep](state-machine/delivery-stages.md#closed-owner-cleanup-sweep-no-label-of-its-own)). The delivery stages — pickup
through the PR loop — are in [`state-machine/delivery-stages.md`](state-machine/delivery-stages.md); the two
operator-applied conversation stages are in
[`state-machine/conversation-stages.md`](state-machine/conversation-stages.md). Which module owns each handler is in
[`architecture/workflow-modules.md`](architecture/workflow-modules.md), and the dispatch that reaches one in
[`architecture.md#stage-handlers`](architecture.md#stage-handlers); what the agent each one spawns is allowed to do is
in [`workflow.md`](workflow.md).

### `_handle_pickup` (no label → `workflow:decomposing` or `workflow:implementing`)

An open issue with no workflow label: an issue from outside `ALLOWED_ISSUE_AUTHORS` is silently skipped; otherwise
the handler posts the pickup comment, anchors `pickup_comment_id` and `last_action_comment_id` on
it where the post came back with an id (the reply boundary, and the floor the park ending the first agent run walks
from) with no delivery recorded, so nothing on the thread counts as delivered feedback until the first prompt records
the stretch its bounded excerpt
quoted, snapshots `user_content_hash`, and routes to
`workflow:decomposing` (`DECOMPOSE=on`) or `workflow:implementing` (off), running that stage's handler in the same
tick. Full flow: [`state-machine/delivery-stages.md`][pickup].

No unlabeled issue that already carries a pinned comment reaches it. Greeting one a second time writes a second
pinned comment that every later read shadows, so an issue whose workflow label a human removed is left where they
left it and driven back in by applying a label by hand. The one exception is the restart: taking `rejected` off an
issue whose pinned comment records a late cancellation with nothing left owed authorizes a fresh late-split cycle,
which reaches the same two labels by projecting the comment the issue already has —
[`state-machine/labels-and-state.md`](state-machine/labels-and-state.md#late-generation-state).

### User-content drift detection

The drift-sensitive handlers hash the issue title, body, and every human-authored issue-thread comment the filters
below keep, and react to a change: `workflow:decomposing` re-spawns inline, `workflow:ready` /
`workflow:umbrella` route back to
`workflow:decomposing`, the dev stages resume the locked dev session, and `workflow:documenting` unwinds to
`workflow:validating`. `workflow:blocked` is a dependency hold and reacts to none: its baseline, decomposition
records, dependency graph, and tracked children stand until its release enters `workflow:ready`, which compares it
before anything implements. `_handle_fixing`, `_handle_question`, and `_handle_discussion` deliberately skip the
check, and a late adjudication on `workflow:decomposing` runs no check of its own.

A reply to a parked `workflow:implementing`, `workflow:validating`, or initial `workflow:decomposing` issue is not
such a change while what the park had already read still matches the recorded baseline: the frozen reply batch
delivers the reply. On `workflow:validating`, `in_review`, and `workflow:resolving_conflict` a drift resume is held to
the developer report contract: its report is stamped with the requirements revision that session was actually handed,
and no reviewer runs until the pull request carries it. A child a split created arrives baselined at what its create
answered, unless its split's recovery — or a late split's resumed walk — had to seed it without one; `ready` never
takes that missing baseline as one, so a split's child whose record carries neither a baseline nor an observed reading
(`observed_user_content_hash`) is rerouted to `workflow:decomposing` like a changed one. A recorded baseline is held
to the one current fingerprint: a value no current reading of the thread reproduces, whoever wrote it, is drift for
the stage's route to answer, never recognized or rewritten as an earlier spelling. The eight non-human filters
(including the untrusted-author filter and the whole-comment operator-command exclusions — `/orchestrator continue`,
`/orchestrator add-agent-runs N`, and `/orchestrator authorize-oversized <commit>`) and the per-stage result routing
are in [`state-machine/delivery-stages.md#user-content-drift-detection`][drift].

### `_handle_decomposing` (label `workflow:decomposing`)

Two questions wear this label, and the tick asks which one it is first. An issue whose record carries a live late
generation is not waiting to be decomposed — its implementation is committed and measured past the ceiling — so the
whole tick belongs to the late coordinator and nothing below runs for it. Everything else is the initial
decomposition: the decomposer runs read-only in a scratch worktree and its fenced `orchestrator-manifest` block is
parsed, where `single` posts the collected-context comment and flips to `workflow:ready`, and `split` creates children
labeled `workflow:blocked`, posts a summary listing them beside the decomposer's rationale as the parent recorded it,
and leaves the parent on `workflow:blocked` or `workflow:umbrella`. Every child of a fresh `split` states its
`depends_on` list, `[]` for none; one missing or `null` refuses the reply as an invalid manifest naming the child and
the field, before any child or split marker is written. A completed, accounted, read-only run's refused manifest earns
one correction: its saved session resumed under the pinned command with the exact error and the whole output contract.

Half-finished splits recover rather than re-spawn, a `DECOMPOSE` kill switch falls through to `workflow:implementing`,
and commits or a dirty tree park with the worktree kept. On a parked tick a reply past the park's boundary resumes the
pinned decomposer command and session, while a changed title, body, or already-read comment still re-spawns it fresh.
An issue standing on a `retry_cap` park is held ahead of all of that, so it keeps everything it carries until a
trusted `/orchestrator continue` buys it one more attempt; the late coordinator holds the same park one step earlier
on its own road. Full flow: [`state-machine/delivery-stages.md`][decomposing].

### `_handle_ready` (label `workflow:ready` → `workflow:implementing`)

A decision, then a handoff. Off the reading taken under the writer claim and admitted, and the issue fetched afresh,
the trusted requirements are compared against the preserved baseline before anything is announced, consumed, or
launched: changed ones — and a split's child carrying no baseline at all — go back to `workflow:decomposing` through
the decomposition reset, landed as one guarded write with a `ready_reroute` marker before the relabel and its notice.
Unchanged ones get the pickup comment where none is anchored, the ratchet of `last_action_comment_id` past everything
posted while the issue sat in `workflow:decomposing` / `workflow:blocked`, and any baseline the check staged, in one
guarded write, and only behind a confirmed one the flip to `workflow:implementing` and that handler on the same tick.
The issue is fetched again ahead of each effect, and a `paused` or `backlog` that fetch shows — or a relabel back to
`workflow:blocked`, a dependency hold `ready` neither hands on nor reroutes — stops the tick there, and a refused or
unconfirmed write stops everything behind it, the next tick reading what landed. Full flow:
[`state-machine/delivery-stages.md`][ready].

### `_handle_blocked` (label `workflow:blocked`)

The parent reads each child's current label: every child `done` flips the parent to `workflow:ready`, a `rejected` or
manually-closed child parks it once the merge finalize finds no merge to explain the close, and the dep-graph walk
relabels any `workflow:blocked` child whose recorded dependencies are all `done` to `workflow:ready`, once every child
it would release passes its split's lineage check, where an ordinary split made it, and its record, read under its
claim, is one admission takes. A
child carrying `paused` or `backlog` is not released until that hold is lifted, however its dependencies stand, and
the relabel moves only the workflow label (`move_workflow_label`), so a hold landing mid-walk is kept; a `paused` or
`backlog` on a parent whose children are all done keeps it `blocked` the same way. A child with no children of its own
and a recorded `parent_number` is a no-op that writes nothing. No content check runs on `workflow:blocked`, for a
parent or a child: the requirements are compared once the issue enters `workflow:ready`. Full flow:
[`state-machine/delivery-stages.md`][blocked].

### `_handle_umbrella` (label `workflow:umbrella`)

Mirrors `_handle_blocked` for the rejected / manually-closed checks and the dep-graph walk. Unlike that hold, it still
reroutes an edit of its own to `workflow:decomposing` ahead of the walk (see drift above). The other difference is the
terminal — every child `done` reconciles whatever the issue still owes a remote, then posts a checkmark comment,
stamps `umbrella_resolved_at`, sets `done`, and closes the issue, since an umbrella has no implementation of its own.
An umbrella a late split made owes the superseded branch and the snapshot ref its children were cut from, and this is
the last tick that could settle either — so the park a `rejected` or hand-closed child earns settles the same ledger
on its way out, since nothing revisits an open umbrella either. The ref is proved against the consumers the split
recorded rather than the children the umbrella tracks, and its delete is taken under every one of those consumers'
writer claims. Something still owed keeps the label, which is the retry. Full flow:
[`state-machine/delivery-stages.md`][umbrella].

### `_handle_implementing` (label `workflow:implementing`)

Spawns (or resumes) the locked dev session in the per-issue worktree at `<WORKTREES_DIR>/<owner>__<name>/issue-<n>` on
branch `orchestrator/<owner>__<name>/issue-<n>`. Only a fresh spawn is gated by the 24h retry budget
(`MAX_RETRIES_PER_DAY`, shared with decomposing); an exhausted budget parks the issue as `retry_cap`, and the only
thing that lifts it is a trusted `/orchestrator continue` buying one more attempt, exactly as on
`workflow:decomposing`. New commits on a clean tree are measured by the late size gate and then push the branch, open
or reuse a PR, and set `workflow:validating`; a candidate strictly past `MAX_ADDED_LINES` is held unpublished and
routed to `workflow:decomposing` instead — unless an exemption nothing authorized names it, which parks
`late_unauthorized_exemption` for the operator — and one that could not be measured parks rather than publishing, a
base the transport could not reach only on the fourth consecutive miss. A dirty tree, a tree `git status` could not
report on, or a no-commit reply parks, and a `timed_out` run disposes on whether the run left a commit. `interrupted`,
a mid-run `paused`, or an accounting left unresolved returns without writing pinned state of its own. A return that
finished on its report is captured as it comes back unless that is refused, and an ordinary one is handed to the
report delivery where the
disposition records it; a held one is finished by the dispatcher's recovery once the hold is gone, no developer
running again. The external-merge short-circuit, the `/orchestrator continue` retry, and the plan-PR question the
merge terminal is reached past are in [`state-machine/delivery-stages.md`][implementing].

A no-commit run an account quota stopped is a session limit rather than a question, on whichever channel the stop
arrived: a Claude limit notice as the final message, or an Antigravity failure record whose quota verdict its terminal
error or CLI diagnostics settled. Every stage that parks through the shared question park takes it the same way:
retryable under the pinned `agent_silent`, reported as `agent_session_limit`, and keeping the failed run's
`pre_implement_sha` floor only on the terms `parks._mark_retryable_park` sets; over that floor a continue retry can
still publish what the run committed. The notice tells the operator to reply `/orchestrator continue` once the quota
resets.

An Antigravity quota stop also retires the developer conversation it stopped, on every stage and whether or not the
run committed, at the one boundary every developer launch returns through: `implementing/developer_run.py`'s
coordinator, deciding through `implementing/quota_retirement.py`. The conversation its failure names, or the one it
was launched to resume where it names none, is recorded in `dev_session_retirement` and unpinned through that record's
guarded commit before the result is handed back, so the next permitted developer run on any stage is a fresh
conversation over the same worktree and issue context under the pinned `dev_agent` command, re-grounded on a
conversation the bare `/orchestrator continue` that bought it is not quoted in. The quota refuses the one immediate
continuation an unfinished AGY command earns too, while an unrelated unfinished command keeps its continuation and a
Claude stale or overflowing session its fresh retry; a Claude quota notice retires nothing, and neither does a
shutdown-sweep kill. The retirement zeroes `silent_park_count` and `dev_resume_count` as every rotation does -- the
quota park then counts its stop on the fresh streak -- and nothing else: it launches nothing, schedules no retry, and
spends neither the retry budget nor the lifetime run ledger. A retirement that commit will not land holds the tick as
a live pause does, and every developer launch on the issue after it is refused, uncharged, until a later reading lands
the retirement; the record's lifecycle is in
[`state-machine/labels-and-state.md#pinned-state`](state-machine/labels-and-state.md#pinned-state).

The owed retirement is kept on the host (`implementing/quota_record.py`), in a record beside the issue's writer claim,
from before the launch that could owe it: every Antigravity launch arms it first, refused where the host will not take
that write, and the attempt's return settles it where no quota stopped it, while a quota stop resolves it to the
conversation that must be retired. Each change is flushed to the host's disk, with the directory entries that reach
it, before anything a later launch rests on goes on. So the obligation is on the host before the stop is known; no
write that fails after it can lose it, and every other poller on that host, a restarted one or one after a host crash
included, keeps it. An arming nothing resolved -- its poller killed mid-run, the resolution refused by the record
before a restart, or a return no quota stopped whose settle the record refused -- says a launch went out and not which
conversation a quota stopped, a fresh spawn's id being unknown until it returns, so it is never landed: like a record
that will not read, it holds every later developer launch on the issue, refused uncharged, until the poller holding
its resolution writes it, or an operator writes the retirement it owes or settles it. It never holds the attempt that
left it. A retirement that lands is settled by writing the record over in place as owing nothing, never by removing
it, and every launch waits while it cannot be, so a landed record is never landed again over a conversation pinned
after it. Another host sees none of it ([operations](configuration/operations.md#running-more-than-one-poller)). The
quota park the held tick owed is not recorded either: like any discarded tick, the next one re-derives what to do from
the comment, which can be another fresh attempt, charged to both budgets, before a human's continue.

### `_handle_documenting` (label `workflow:documenting`)

The single docs pass on the existing PR worktree, reached only via the final-docs handoff in `_handle_validating`'s
approval branch, and the last automated delivery stage. It reuses the locked dev session — there is no
`documenting_agent` and no separate retry budget — and advances straight to `in_review` from a run that succeeded,
whether the pass pushed a docs commit or replied `DOCS: NO_CHANGE` over evidence proved current behind it.
Neither launches a
reviewer or a report refresh or spends a review round: the head the pass completed on is recorded apart, with its
verification status, as the final-documentation completion (`docs_final_provenance`) — the approval's evidence
`retained` for an unchanged head, a run of exactly the docs commit `executed` under a configured `VERIFY_COMMANDS`, and
`unconfigured` under an empty one (the default), where no check runs and nothing is claimed to have passed. A docs
commit the configured commands do not pass on parks, with nothing offered for merge. A run that fell short parks through
the shared question park, whatever it committed, with no `docs_verdict` stamped and its commit left on the branch
unpublished, and the `/orchestrator continue` that answers it reruns the full docs prompt. Every Antigravity docs launch
first lands `docs_launched_sha`, which stands until the outcome is recorded or proved not to need it, so a pass that
left it standing is parked on the next tick rather than published or rerun unasked. Under `PR_REF_IN_SUBJECT` the docs
commit goes out with its subject ending in exactly one ` (#N)`, naming the pull request.

Drift during the hop unwinds the worktree and relabels back to `workflow:validating` without spawning. Past the
terminal checks and ahead of drift and the docs pass, the tick also hands the issue back to `workflow:validating`,
writing nothing, where the comment still carries a squash handoff record or a waiting reviewer verdict, or where the
approval no longer covers the current developer report or its evidence no longer stands. Full flow:
[`state-machine/delivery-stages.md`][documenting].

### `_handle_validating` (label `workflow:validating`)

Spawns a **fresh** reviewer every round (so a `REVIEW_AGENT` flip takes effect on the next tick) with a read-only
prompt that must end in `VERDICT: APPROVED` or `VERDICT: CHANGES_REQUESTED`. An approval runs the local verify gate,
then `SQUASH_ON_APPROVAL`, then hands off to `workflow:documenting`; `CHANGES_REQUESTED` flips to `workflow:fixing`
**before** the dev spawn, and flips back before the round's report is bound. `MAX_REVIEW_ROUNDS` parks with the
`/orchestrator add-review-rounds N` escape hatch. A reviewer that times out or crashes parks for the next quiet tick
to retry; a Codex reviewer whose last turn failed on the account's usage limit, or was stopped by the provider's
cybersecurity filter, parks `reviewer_usage_limit` or `reviewer_cyber_policy` with the round, pull request, and
worktree kept, and only a trusted `/orchestrator continue` buys the fresh reviewer that answers it.

No reviewer spawns while a developer report this issue recorded is still owed to the pull request. Each reviewer is
handed the developer report the pull request carries, re-read where it settled and quoted whole in its prompt; a
report that is missing, moved, edited, cut short, untrusted, out of step with its settlement, or stale against the
head or the requirements parks `report_undeliverable` for the developer instead, and one nobody could read holds the
tick. What the reviewer was handed — pull request, head, requirements, and report — is committed to `review_subject`
before the spawn, and an approval is acted on only while its subject still stands, so a new report on an unchanged
head always reaches a fresh reviewer. A squash this issue began and did not finish is answered ahead of all of that,
behind only the terminals. Full flow: [`state-machine/delivery-stages.md`][validating].

### The size gate on a published pull request (every push onto an open PR)

The pushes the shared publication seam (`implementing/late_push._publishes`) makes onto a pull request the remote
already carries — the shared dev-fix publication, the fixing handler's no-feedback bounce, the two validating
recoveries, the three conflict publications (agent-resolved, clean rebase, and recovered commits), the base sync's own
auto-rebase and crash recovery, the final docs pass, and the squash on approval among them — all pass the same late
size gate, through that one call that measures, pushes, and spends the debt the push pays. The three pushes onto an
open pull request that do not go through it are named in the [full flow][published-gate], which
[C-07](contracts.md#c-07-publication-authority-and-exact-revisions) defers to. The gate measures what the pull request
would **come to** — three-dot from the base the remote names to the candidate, so the whole pull request rather than
the diff this one push adds — and a candidate strictly past `MAX_ADDED_LINES` is held off the branch and routed to
`workflow:decomposing` from whichever of `workflow:validating` / `workflow:documenting` / `in_review` /
`workflow:fixing` / `workflow:resolving_conflict` that push was reached under. The commit an adjudication accepted
skips the reading only where an operator's `late_override_*` authorization names it too and the contribution between
the pair that record names still fingerprints to what it says.

The stage, the pull request, and the head it stands on are frozen into the record before any effect; the push it
allows is named against the measured commit and leased against that frozen head; a tree that is not provably clean, an
unreadable or closed pull request, and a head that moved off the frozen one each park rather than push. A pair frozen
and never counted is measured ahead of the handler on the next tick, by the dispatcher, on the stage the record names.
Work that ends after the gate has read it — a close a poll latched, or a pull request somebody merged or closed in the
window behind the entry freeze — is refused immediately before the push itself. Full flow:
[`state-machine/delivery-stages.md`][published-gate].

Three of those pushes are REWRITES of the commit an adjudication accepted, and each may carry that exemption onto the
commit it produced instead of being measured: the squash on approval, the base refresh's clean rebase, and the clean
replay `workflow:resolving_conflict` runs — each only by the owner that ran it, over two canonical fingerprints that
agree. `late_exempt_sha` stays the exact commit a publication is matched against, the semantic identity beside it is
what a rewrite is proved against, and the rotation between them is a permission written before the push and settled by
the receipt of the landed push in one write, reported by one `late_transfer` record and no second verdict. A
descendant, a fix, the docs pass, a conflict resolution, and a heuristic match earn nothing and are measured afresh:
[`state-machine/labels-and-state.md#exemption-identity-and-rotation`](state-machine/labels-and-state.md#exemption-identity-and-rotation).

### `_handle_in_review` (label `in_review`)

A PR is open and humans drive the merge — the orchestrator never merges from here, so any `merged` state it observes
was produced externally. Behind the terminals, an issue whose approval no longer covers its work goes straight back to
`workflow:validating`, since only that stage binds the report and re-reviews. The handler scans four feedback surfaces
over three id namespaces and routes unread feedback to `workflow:fixing` without advancing the watermarks, falls back
to the drift check, and otherwise posts the one-shot `:bell:` HITL ping when the head is mergeable, docs-complete or
GitHub-approved, and carries no standing human CHANGES_REQUESTED — and only over the issue's current verification
evidence proved whole again at the ping itself ([the readiness proof][readiness]). The head a final docs pass's
recorded completion names qualifies on its own, a docs commit the reviewer never saw included. A refused proof
withholds the ping and an unread one holds it, posting nothing and writing nothing of its own either way. The ping is
armed with a receipt in a guarded write before it is posted and recorded behind the post, so one whose answer or
record was lost is found on the thread rather than posted twice: [the ready-ping publication contract][ready-ping].
Full flow: [`state-machine/delivery-stages.md`][in-review].

### `_handle_fixing` (label `workflow:fixing`)

The dev fix loop, entered from `in_review` on unread feedback or from `workflow:validating` on a `CHANGES_REQUESTED`
verdict — `pending_fix_at` is the route discriminator that decides whether a pushed fix resets `review_round` or bumps
it. It owns the `IN_REVIEW_DEBOUNCE_SECONDS` quiet window, the `/orchestrator continue` batch replay, the stranded-fix
publish, the in_review-route ACK fast path, the recovery that finishes a round whose report is recorded and whose
process died before it was handed on, and the worktree-drift dead-lock breaker that hands a park its self-recovery could
not clear to `workflow:resolving_conflict`. It also settles what each round delivered, per surface and against the
reader that owns it, which is why this stage writes `last_action_comment_id` for its issue-thread half as well as the
in_review watermarks for the pull request's three. Its resume answers the same developer report contract the
`CHANGES_REQUESTED` round ahead of it answers: a commit publishes under the report of it, a report needing no commit
reaches the pull request on the head the checkout and the pull request read again both stand on, and either
handover spends the route's one fix round and hands the issue back to `workflow:validating`, where the reviewer waits
for the report. Full flow: [`state-machine/delivery-stages.md`][fixing].

### `_handle_resolving_conflict` (label `workflow:resolving_conflict`)

Rebases the PR branch onto `<remote>/<base>` under a hardened git envelope and force-with-lease pushes the result,
flipping back to `workflow:validating` with `review_round=0` and `conflict_round` bumped — reached from an operator
relabel, from the base refresh when a rebase actually conflicts, or from `_handle_fixing`'s dead-lock breaker. A
conflicted rebase resumes the dev; a diverged branch parks unless taken for an unpushed rebase over the PR head
recorded as `docs_checked_sha`, or one this stage's replay or resume record accounts for. A clean rebase, a resolution,
or a recovered push that the code-publication receipt proves rewrote the head owes a report of it, written down as
`developer_report_rewrite_debt` before the relabel except where a standing debt or the comment's room refuses it (the
full flow says what happens then). While it stands, `workflow:validating` obtains that report before any reviewer runs.
A no-op rebase records none. A body edit mid-rebase resumes the dev on the edited issue and
is held to the developer report contract: the report that session returns is recorded before its push and settled before
review. `MAX_CONFLICT_ROUNDS` caps further rebase attempts, not that resume. Full flow:
[`state-machine/delivery-stages.md`][resolving-conflict].

### `_handle_question` (label `question`)

The operator-applied read-only Q&A label: the decomposer's backend answers in the per-issue worktree under its own
`question_agent` / `question_session_id` pin, posts the answer pinging `HITL_HANDLE`, and parks. No PR is opened and
no branch is pushed. Commits, a dirty tree, or a timeout park with the worktree **kept** for inspection; closing the
issue flips it to `done`. Per-`park_reason` semantics and the relabel guard are in
[`state-machine/conversation-stages.md`][question].

### `_handle_discussion` (label `discussion`)

The operator-applied architecture discussion: the decomposer explores the design as a tree and closes each round with
a numbered frontier, parking until a trusted human reply resumes the same session. Once a human confirms the shared
understanding the agent may commit `plans/issue-<number>.md` alone, and the stage publishes that one file as a plan
PR whose verdict ends the issue — merged is `done`, closed unmerged is `rejected`. The `issue-N` checkout is
preserved on every round exit. The publication checks, the crash-recovery records, every `discussion_*` park, and the
read-only guard screening a relabel to `workflow:implementing` are in
[`state-machine/conversation-stages.md`][discussion].

## State transition (label lifecycle)

The compact reference diagram for every arc above — the forward spine, the decompose branch, the validating fix loop,
the `in_review` and `workflow:fixing` terminals, the conflict rounds, the family walks, both conversation stages, and
the shared awaiting-human park — is in [`state-machine/lifecycle.md`](state-machine/lifecycle.md).

[typed-states]: state-machine/labels-and-state.md#typed-states-and-the-transition-guard
[obsolete-labels]: state-machine/labels-and-state.md#obsolete-bare-labels
[per-tick]: state-machine/labels-and-state.md#per-tick-flow-workflowengineticktick
[pollable]: state-machine/labels-and-state.md#pollable-issues-and-finalization
[pickup]: state-machine/delivery-stages.md#_handle_pickup-no-label--workflowdecomposing-or-workflowimplementing
[drift]: state-machine/delivery-stages.md#user-content-drift-detection
[decomposing]: state-machine/delivery-stages.md#_handle_decomposing-label-workflowdecomposing
[published-gate]: state-machine/delivery-stages.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr
[ready]: state-machine/delivery-stages.md#_handle_ready-label-workflowready--workflowimplementing
[blocked]: state-machine/delivery-stages.md#_handle_blocked-label-workflowblocked
[umbrella]: state-machine/delivery-stages.md#_handle_umbrella-label-workflowumbrella
[implementing]: state-machine/delivery-stages.md#_handle_implementing-label-workflowimplementing
[documenting]: state-machine/delivery-stages.md#_handle_documenting-label-workflowdocumenting
[validating]: state-machine/delivery-stages.md#_handle_validating-label-workflowvalidating
[in-review]: state-machine/delivery-stages.md#_handle_in_review-label-in_review
[ready-ping]: state-machine/delivery-stages.md#the-ready-ping-publication-contract
[readiness]: state-machine/delivery-stages.md#the-readiness-proof-at-the-ping
[fixing]: state-machine/delivery-stages.md#_handle_fixing-label-workflowfixing
[resolving-conflict]: state-machine/delivery-stages.md#_handle_resolving_conflict-label-workflowresolving_conflict
[question]: state-machine/conversation-stages.md#_handle_question-label-question
[discussion]: state-machine/conversation-stages.md#_handle_discussion-label-discussion
