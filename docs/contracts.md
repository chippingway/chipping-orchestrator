---
description: >-
  Project contracts, invariants, and compatibility boundaries, with links to their specifications and checks.
---
# Contracts and invariants

Read this register before investigating or changing the project. Follow the specifications for the area you touch;
they own protocol details. Workspace and scope rules belong to [AGENTS.md](../AGENTS.md).

Use this checklist when reviewing a change; each ID links to its limits, specifications, and checks.

| ID | Rule |
| --- | --- |
| [C-01] | Keep durable workflow state in the issue's workflow label and pinned JSON comment. |
| [C-02] | Orchestrator relabels leave at most one current workflow label and preserve repository labels. |
| [C-03] | Change current formats and public names only deliberately; never treat unsupported input as current. |
| [C-04] | Authenticate pinned state separately from the allowlist that controls issue and comment input. |
| [C-05] | Run pollers on one host with the same explicit `WORKTREES_DIR`; hold claims from first read to last write. |
| [C-06] | Treat unconfirmed writes as unknown; read back what landed before retrying publication. |
| [C-07] | Agents never push; the orchestrator never merges PRs and checks the commit and remote head before pushing. |
| [C-08] | Update reply parsers when prompts change the reply format. |
| [C-09] | Bind approval to one PR head, requirements revision, and developer report backed by passing verification. |
| [C-10] | Honor `paused`/`backlog`, each dependency hold, and each park's recorded reason for waiting for a human. |
| [C-11] | Never load a GitHub token (`GITHUB_TOKEN` or its aliases) from `.env`. |
| [C-12] | Keep logs and analytics out of decisions; read the audit log only to avoid recording a base rebase twice. |
| [C-13] | Import shared helpers from the module that defines them; read settings through `orchestrator.config`. |
| [C-14] | Resume sessions with their pinned command's original backend and arguments. |
| [C-15] | Never refund charges against an issue's lifetime `MAX_AGENT_RUNS_PER_ISSUE` budget. |

## Terms used here

- **Tick:** one polling pass over a configured repository.
- **Pinned state:** the workflow's JSON record in a dedicated comment on the GitHub issue.
- **Writer claim:** a per-issue exclusive lock under `WORKTREES_DIR`; it only excludes pollers on the same host using
  the same `WORKTREES_DIR`.
- **Pinned command:** the agent backend and command-line arguments saved in pinned state when a role first runs.
- **Park:** a recorded wait for human action; its reason determines what action allows work to resume.
- **Requirements revision:** a content hash identifying the issue requirements and human guidance handed to an agent.
- **Host records:** local files under `WORKTREES_DIR` that coordinate pollers or retain recovery state.

## C-01: Durable workflow state and recovery

**Rule: Keep durable workflow state in the issue's workflow label and pinned JSON comment.**

**Why:** Progress stays visible to humans without another authoritative workflow database.

**Limits:** Recovery also uses per-issue worktrees,
[host records](configuration/operations.md#running-more-than-one-poller) under `WORKTREES_DIR`, and the audit-log
read-back in [C-12]. Treat `WORKTREES_DIR` as state and follow its cleanup rules. The pinned comment admits only
supported version-1 records authored by the orchestrator token account; malformed or unsupported pinned comments
are preserved unchanged and never overwritten, duplicated, or silently upgraded. A captured developer completion
(`developer_completion`) is the pinned record of one returned report alone: only its confirmed capture, or that
capture read back after an unconfirmed write, carries the report and what its road froze, never a log, analytics,
a native session, a trajectory, or a host record. A decomposer manifest correction (`decomposer_correction`) is
recovered from its pinned record alone -- the parser's error its correction is asked about included -- never a
session id, a request fingerprint, a log, analytics, or an in-memory count. Which developer returns capture a
completion, how the dispatcher's recovery reads a pending one, and which ledgers beside a correction say whether its
one launch started or a park stands over it are in [pinned state](state-machine/labels-and-state.md#pinned-state) and
[capture recovery](state-machine/delivery-stages.md#the-captured-completion-recovery-every-dispatch).

**Specs:** [state](architecture.md#design-constraints), [restarts](configuration/operations.md#what-survives-a-restart).

**Checks:** [pinned state](../tests/github/test_pinned_state.py),
[quota recovery](../tests/workflow/stages/implementing/test_quota_retirement_host.py),
[completion captures](../tests/workflow/engine/test_completion_checkpoint.py),
[capture recovery](../tests/workflow/engine/test_completion_recovery.py),
[captured attempts](../tests/workflow/stages/implementing/test_captured_attempts.py),
[captured fixes](../tests/workflow/stages/validating/test_captured_fixes.py),
[captured feedback](../tests/workflow/stages/fixing/test_captured_feedback.py),
[captured drift](../tests/workflow/stages/validating/test_captured_drift.py),
[captured refreshes](../tests/workflow/stages/validating/test_captured_refresh.py),
[captured revisions](../tests/workflow/stages/decomposition/test_late_revision.py),
[correction recovery](../tests/workflow/stages/decomposition/test_correction_recovery.py),
[recovered corrections](../tests/workflow/stages/decomposition/test_correction_recovery_ticks.py).

## C-02: Workflow labels and transitions

**Rule: Orchestrator relabels leave at most one current workflow label and preserve repository labels.**

**Why:** Routing stays predictable without erasing repository metadata.

**Limits:** A workflow label is a current `WorkflowLabel` member or its exact canonical string, and a control label a
`ControlLabel` one; seven carry no prefix and are canonical as spelled: `in_review`, `question`, `discussion`, `done`,
`rejected`, `backlog`, and `paused`. Every other name is repository metadata, an obsolete bare spelling such as `ready`
or `fixing` included: it selects no stage, authorizes no artifact ownership, and survives every relabel, alone or
beside the canonical label of the state it resembles. Human edits can leave multiple workflow labels; readers tolerate
them. So can a crash inside the label move a dependency release or a blocked parent's return to `workflow:ready`
makes: it adds the new label before it takes off the one it replaces, so that no hold applied meanwhile is written
away, and the issue's next relabel takes the extra one off. Guard exemptions are listed in the label specification.

**Specs:** [labels and guards](state-machine/labels-and-state.md#workflow-labels),
[obsolete labels](state-machine.md#obsolete-bare-labels).

**Checks:** [label writes](../tests/github/test_workflow_label_write.py),
[guards](../tests/workflow/test_state_guards.py), [resolution](../tests/workflow/test_label_namespace.py).

## C-03: Persisted and externally consumed formats

**Rule: Change current formats and public names only deliberately; never treat unsupported input as current.**

**Why:** Live issues and external consumers depend on the formats the current release writes, and unsupported input
taken as current could start work or license an irreversible effect.

**Limits:** Current formats include pinned-state keys (with explicit integer `schema_version: 1`), workflow labels,
comment markers, watermarks, event formats, branch/ref names, host record formats, agent command specs, and logger
names. Public Python names are the explicit `__all__` exports [C-13] covers: `orchestrator.agents` publishes its result
model as `AgentResult` alone, `orchestrator.github` publishes `PinnedState`, built from keywords and carrying its
payload as `state_data` alone, and the agent runner and the scheduler's `submit` take only their typed records,
`AgentRunOptions` and `SubmissionRequest`; no keyword form or attribute beside them is a current call shape.
`orchestrator.workflow.tick` takes a client, a spec, and an optional `scheduler` alone: the scheduler is the only
concurrency a tick has, and a call without one runs its issues one at a time. An internal refactor changes none of
them; a deliberate change updates the affected contracts, specifications, and tests with the behavior.

The 1.0 release preparation supports current formats only: breaking changes have already landed, and earlier state has
no promised conversion or continuity. Pinned-state admission accepts only version 1; records missing `schema_version` or
carrying non-integer, float, boolean, string, or unsupported integer versions are refused, preserved unchanged, and
cannot authorize work or dependent effects. Ordinary dispatch refuses such an issue before any guard, reconciliation,
or handler acts, and the base refresh before any route runs over its worktree; the readings each takes and holds to
admission are in [per-tick flow](state-machine/labels-and-state.md#per-tick-flow-workflowengineticktick) and
[base refresh](state-machine/labels-and-state.md#base-refresh). Genuine new pins are stamped with version 1 on first
write. Cleanup that removes a historical format, alias, or Python call signature needs no compatibility reader,
migration, or final 0.x release. A contract for current output does not oblige readers to accept earlier formats, nor
functions to accept callers' obsolete argument aliases. This decision sets no compatibility or deprecation policy for
later releases.
Historical forms the runtime still reads stay documented in their specifications until their owners remove them.

Analytics and trajectory readers interpret only what current producers write: a field a producer did not report is
unknown rather than inferred from another (a skill load is no evidence of its offer), and a row narrower than its
query's SELECT list raises rather than reading as NULL. A current optional field's absence, an ID-less CLI run, an
unpriced cost, and a malformed record's containment remain current answers. A record or stored row lacking a current
field, as every one written before the field existed does, or holding it in a shape its producer does not write, states
nothing for it: no process, request breakdown, cost basis, unpriced reason, or compaction count. It reads as unknown,
never as zero or empty, and nothing infers, re-derives, reprices, or backfills it. The `invocation` identity a run's
`agent_exit` and trajectory records name its process by, and the compaction count and coverage an `agent_exit` record
states, are in [`agent_exit` records](observability/event-streams.md#agent_exit-records). A trajectory record's
`request_usage`, what the Codex, Claude, and Antigravity collectors attribute to an invocation and what they leave a
gap, the counter, coverage, and `context_change` format they share, and the `stream_refused` record are in
[request usage observations](observability/usage.md#request-usage-observations) and
[trajectory records](observability/trajectories.md#trajectory-sink-trajectory_log_path). The price catalogue, whose
active rows alone price a model and never at another row's rates, each provider's estimate and the Codex floor, and the
`cost_evidence`, `token_evidence`, and `unpriced_reasons` a usage record states are in the
[usage parser](observability/usage.md#usage-parser). The columns the analytics sync files that evidence in are
[usage evidence columns](observability/analytics-database.md#usage-evidence-columns); the cost and token reductions,
issue cost ranking, and grouped breakdowns over them, and the compaction totals, are in the
[read model](observability/analytics-dashboard.md#read-model-orchestratorobservabilityanalyticsquery), and the wording
of each amount, never a zero where none is stated nor a verified charge, in the
[dashboard](observability/analytics-dashboard.md#dashboard-orchestratorappsanalytics_dashboardpy). An issue's pinned
usage totals, the reading of totals an earlier build counted, and the terminal receipt worded off them are in
[pinned state](state-machine/labels-and-state.md#pinned-state).

The `task_snapshot`, `observation_diagnostic`, `review_batch`, `review_finding`, and `finding_assessment` analytics
records carry `observation_version: 1`, a `finding_assessment` `rubric_version: 1` beside it, and a developer reply's
`ANALYTICS: task-snapshot v1` and `ANALYTICS: finding-assessments v1` lines are the attachments its records are read
from; nothing backfills a record for a run that recorded none. Where a line may sit, what a refused one is diagnosed
as, the identity and references a record names, and how its texts are bounded are in
[task snapshot records](observability/event-streams.md#task-snapshot-records) and the review batch and finding
assessment sections after it. A change-request feedback post an earlier build left unanchored is not found by its
receipt, and the handoff posts the feedback again ([upgrade notes](configuration/operations.md#upgrade-a-package)).

A recorded requirements fingerprint (`user_content_hash`, `observed_user_content_hash`) is compared with the current
fingerprint alone: a value no current reading reproduces is drift for the stage's deliberate drift or hold route, and
is never recognized as covering the thread, rewritten in the current spelling, or a baseline a retry is folded into,
while a first drift check's initialization and the observed reading kept in a missing baseline's place remain current
([requirements baselines](state-machine/delivery-stages.md#user-content-drift-detection)). Verification artifacts are
read only in the compact format, their commands decoded from the hidden payload alone, and an approval or permission
only as its current writers record it whole: a comment without that payload is no artifact, and a missing required
member is no grounds, never an earlier producer's default. An exempt commit with no semantic identity, the
settlement's when fingerprinting fails, stays a current record that exempts that commit alone
([evidence](security.md#what-a-trusted-pinned-record-still-cannot-license)).

A recorded decomposition outcome is read only whole, under the manifest contract its reply was held to, and a late
pull-request hold is recognized only in the two spellings this build writes, on either side of publication: an outcome
missing a member that contract requires is no outcome, and a description under a hold in any other spelling is never
rewritten, released, or restored over
([late adjudication](workflow/roles.md#what-a-late-adjudication-is-asked-and-what-it-may-answer)). A split's recorded
`children` beside no integer `expected_children_count` is no finished split. An optional rationale, an omitted
ordinary `umbrella` flag, an ordinary child with no budget, and no split marker at all for a split that never started
remain current answers. A usage receipt ledger (`issue_usage_receipts`), a captured completion
(`developer_completion`), and a decomposer manifest correction (`decomposer_correction`) are each read only whole, in
the one shape their writer records: absent is an issue that accounted, captured, or armed nothing, and any other
shape, `null` included, is damage, never an absence or an empty ledger, so nothing counts on it, acts on it, or writes
over it. Only a requirements-drift resume's capture may freeze a second delivered stretch, a pull request
conversation's beside the issue thread's, each in order: its recovery's cursor carry reads both back, and nothing
settles from either. No missing field marks human feedback consumed or names a delivered batch, and no bounded
prompt's omission counts as delivered. Each record's fields and shape, what moves the delivered stretch of the issue
thread (`delivered_after_comment_id` through `delivered_through_comment_id`) and the in_review watermarks, what a
replay or a capture's recovery settles, and what an incomplete or damaged record leaves standing are in
[pinned state](state-machine/labels-and-state.md#pinned-state),
[`_handle_decomposing`](state-machine/delivery-stages.md#_handle_decomposing-label-workflowdecomposing), and
[capture recovery](state-machine/delivery-stages.md#the-captured-completion-recovery-every-dispatch).

Unsupported input cannot serve as fresh work, current evidence, or authorization to publish or delete artifacts. Neither
a format change nor a refusal grants permission to discard that input or the artifacts it names; the owning
specification says what a reader does with it: close observation, recovery, and cleanup in
[close recovery](state-machine/delivery-stages.md#closed-owner-cleanup-sweep-no-label-of-its-own), a parent's seeds,
recovery, release, merge finalize, snapshot notices, and snapshot delete in
[dispatch admission](state-machine/labels-and-state.md#per-tick-flow-workflowengineticktick), and artifact maintenance
in [artifact admission](configuration/operations.md#what-clears-a-candidate-and-what-keeps-it). None of them reads an
unsupported record as a fresh owner or child, as one owed nothing more, or as an issue that pinned nothing, and none
writes or deletes anything for it. The flat pre-namespacing layout is unsupported input too: an
`orchestrator/issue-<n>` branch or `WORKTREES_DIR/issue-<n>` checkout is no repository's artifact, and no ownership,
terminal, late-split, or scheduled cleanup path adopts or deletes one, whether the clone holds it or only the remote
does. No live work adopts one either ([branch refusal](state-machine/labels-and-state.md#branch-refusal)).
Current-format authentication [C-04], writer claims and artifact ownership [C-05], guarded and uncertain-write recovery
[C-06], approval evidence [C-09], pinned session commands [C-14], lifetime run accounting [C-15], and the audit-log
recovery exception [C-12] remain required. Optional fields the current format defines and current transactions a crash
or lost write interrupted are current state, not historical compatibility.

**Specs:** [state](state-machine/labels-and-state.md#pinned-state),
[branches](security.md#scheduled-artifact-reclamation),
[refs](security.md#the-snapshot-ref-namespace),
[host records](configuration/operations.md#running-more-than-one-poller),
[command specs](workflow.md#in-flight-session-lock--pinned-full-spec-until-the-session-ends),
[events](observability/event-streams.md#audit-event-log-event_log_path),
[loggers](../.agents/skills/develop/SKILL.md#workflow-owners-and-stage-modules),
[evidence](security.md#what-a-trusted-pinned-record-still-cannot-license),
[dispatch admission](state-machine/labels-and-state.md#per-tick-flow-workflowengineticktick),
[refresh admission](state-machine/labels-and-state.md#base-refresh),
[artifact admission](configuration/operations.md#what-clears-a-candidate-and-what-keeps-it),
[deployment without migration](configuration/operations.md#deploying-without-migration),
[close recovery](state-machine/delivery-stages.md#closed-owner-cleanup-sweep-no-label-of-its-own),
[branch refusal](state-machine/labels-and-state.md#branch-refusal),
[analytics readers](observability/analytics-dashboard.md#read-model-orchestratorobservabilityanalyticsquery),
[dashboard costs](observability/analytics-dashboard.md#dashboard-orchestratorappsanalytics_dashboardpy),
[analytics evidence](observability/analytics-database.md#usage-evidence-columns),
[price catalogue](observability/usage.md),
[usage evidence](observability/usage.md#usage-parser),
[request usage](observability/usage.md#request-usage-observations),
[trajectory records](observability/trajectories.md#trajectory-sink-trajectory_log_path),
[task snapshot records](observability/event-streams.md#task-snapshot-records),
[review batch records](observability/event-streams.md#review-batch-records),
[finding assessment records](observability/event-streams.md#finding-assessment-records),
[run identity](observability/event-streams.md#agent_exit-records),
[requirements baselines](state-machine/delivery-stages.md#user-content-drift-detection),
[watermark initialization](state-machine/delivery-stages.md#_handle_in_review-label-in_review),
[replay batches](state-machine/labels-and-state.md#pinned-state),
[decomposition records](state-machine/labels-and-state.md#pinned-state),
[late holds](workflow/roles.md#what-a-late-adjudication-is-asked-and-what-it-may-answer).

**Checks:** [state](../tests/github/test_pinned_state.py), [events](../tests/github/test_events.py),
[agent surface](../tests/agents/test_imports.py), [submissions](../tests/scheduler/test_submission.py),
[tick surface](../tests/workflow/test_imports.py), [direct ticks](../tests/workflow/engine/test_tick_sequential.py),
[refused closes](../tests/workflow/engine/test_dispatch_refused_record_cleanup.py),
[dispatch admission](../tests/workflow/engine/test_dispatch_record_admission.py),
[later readings](../tests/workflow/engine/test_dispatch_admitted_rereads.py),
[child seeds](../tests/workflow/stages/decomposition/test_claimed_seeds.py),
[refresh admission](../tests/workflow/engine/test_base_refresh.py),
[refreshed tick](../tests/workflow/engine/test_tick_refresh.py),
[snapshot consumers](../tests/workflow/stages/decomposition/test_claimed_reclamation.py),
[artifact admission](../tests/git/worktrees/test_maintenance_admission.py),
[analytics readers](../tests/observability/analytics/query/test_skill_adoption_reads.py),
[stored evidence](../tests/observability/analytics/sync/test_usage_evidence_columns.py),
[cohort reads](../tests/observability/analytics/query/test_cost_cohorts.py),
[issue rankings](../tests/observability/analytics/query/test_issue_reads.py),
[run costs](../tests/observability/analytics/query/test_agent_exit_reads.py),
[evidence in Postgres](../tests/observability/analytics/sync/test_live_usage_evidence.py),
[rankings in Postgres](../tests/observability/analytics/sync/test_live_issue_reads.py),
[grouped reads](../tests/observability/analytics/query/test_rollup_breakdown_reads.py),
[groups in Postgres](../tests/observability/analytics/sync/test_live_grouped_reads.py),
[price catalogue](../tests/observability/usage/test_usage_price_catalogue.py),
[Claude requests](../tests/observability/usage/test_usage_claude_requests.py),
[Codex requests](../tests/observability/usage/test_usage_codex_requests.py),
[Codex request tiers and floors](../tests/observability/usage/test_usage_codex_request_tiers.py),
[Antigravity requests](../tests/observability/usage/test_usage_agy_requests.py),
[cost evidence](../tests/observability/usage/test_usage_cost_evidence.py),
[token evidence](../tests/observability/usage/test_usage_token_evidence.py),
[recorded evidence](../tests/workflow/engine/test_usage_metrics.py),
[issue totals](../tests/workflow/engine/test_usage_accumulator.py),
[trajectory evidence](../tests/observability/analytics/trajectories/test_record.py),
[run identity](../tests/observability/analytics/test_invocation_identity.py),
[identity in both streams](../tests/workflow/engine/test_invocation_identity.py),
[viewer evidence](../tests/observability/trajectory_viewer/test_usage_parsing.py),
[dashboard costs](../tests/observability/dashboard/test_spend_text.py),
[cost details](../tests/observability/dashboard/test_cost_details.py),
[run reasons](../tests/observability/dashboard/test_recent_runs.py),
[reason counts](../tests/observability/analytics/query/test_unpriced_reason_reads.py),
[reasons in Postgres](../tests/observability/analytics/sync/test_live_unpriced_reasons.py),
[compaction counts](../tests/observability/usage/test_usage_request_compactions.py),
[compaction fields](../tests/observability/analytics/recording/test_compaction_fields.py),
[compaction totals](../tests/observability/analytics/query/test_compaction_reads.py),
[compactions in Postgres](../tests/observability/analytics/sync/test_live_compaction_totals.py),
[compaction display](../tests/observability/dashboard/test_compactions.py),
[request normalization](../tests/observability/usage/test_usage_request_normalization.py),
[request coverage](../tests/observability/usage/test_usage_request_collection.py),
[request records](../tests/observability/usage/test_usage_request_records.py),
[request context changes](../tests/observability/usage/test_usage_request_context.py),
[Antigravity request samples](../tests/observability/usage/test_usage_agy_request_samples.py),
[Antigravity request coverage](../tests/observability/usage/test_usage_agy_request_coverage.py),
[Claude request captures](../tests/observability/usage/test_usage_claude_request_captures.py),
[Claude request samples](../tests/observability/usage/test_usage_claude_request_samples.py),
[Claude subagent requests](../tests/observability/usage/test_usage_claude_request_subagents.py),
[Claude request coverage](../tests/observability/usage/test_usage_claude_request_coverage.py),
[Codex native-log scope](../tests/observability/usage/test_usage_codex_native_scope.py),
[Codex native turns](../tests/observability/usage/test_usage_codex_native_turns.py),
[Codex request samples](../tests/observability/usage/test_usage_codex_request_samples.py),
[Codex request coverage](../tests/observability/usage/test_usage_codex_request_coverage.py),
[Codex request fold state](../tests/observability/usage/test_usage_codex_request_fold.py),
[Codex native lookups](../tests/observability/analytics/trajectories/test_codex_sessions.py),
[Codex launch observations](../tests/observability/analytics/trajectories/test_codex_launch.py),
[request usage records](../tests/observability/analytics/trajectories/test_request_usage.py),
[Claude request records](../tests/observability/analytics/trajectories/test_request_usage_claude.py),
[Codex request records](../tests/observability/analytics/trajectories/test_request_usage_codex.py),
[task snapshot attachments](../tests/observability/analytics/observations/test_attachments.py),
[developer reply framing](../tests/workflow/engine/test_developer_reply.py),
[public replies and their observations](../tests/workflow/stages/implementing/test_reply_attachments.py),
[task snapshot records](../tests/observability/analytics/observations/test_recording.py),
[task snapshot bounds](../tests/observability/analytics/observations/test_bounds.py),
[review batch records](../tests/observability/analytics/observations/test_review_batches.py),
[finding assessment records](../tests/observability/analytics/observations/test_assessments.py),
[verification artifacts](../tests/github/test_verification_artifacts.py),
[requirements baselines](../tests/workflow/engine/test_drift.py),
[late first baselines](../tests/workflow/stages/decomposition/test_late_first_baseline.py),
[watermark initialization](../tests/workflow/stages/in_review/test_watermark_initialization.py),
[delivered thread](../tests/workflow/engine/test_thread_delivery.py),
[timeout parks](../tests/workflow/stages/documenting/test_timeout_delivery.py),
[fix settlement](../tests/workflow/stages/fixing/test_cross_read_race.py),
[replay batches](../tests/workflow/stages/fixing/test_batch.py),
[recovered batches](../tests/workflow/stages/fixing/test_captured_feedback.py),
[approval bases](../tests/workflow/stages/implementing/test_late_approval_basis.py),
[rewrite permissions](../tests/git/base_sync/test_transfers.py),
[split manifests](../tests/workflow/stages/decomposition/test_manifest.py),
[correction records](../tests/workflow/stages/decomposition/test_correction_records.py),
[late records](../tests/workflow/stages/decomposition/test_late_session.py),
[unexplained singles](../tests/workflow/stages/decomposition/test_late_unsplit_park.py),
[hold spellings](../tests/workflow/stages/decomposition/test_late_hold.py),
[split recovery](../tests/workflow/stages/decomposition/test_recovery.py),
[usage receipts](../tests/workflow/engine/test_usage_checkpoint.py),
[completion records](../tests/workflow/engine/test_completion_records.py),
[completion roads](../tests/workflow/engine/test_completion_eligibility.py),
[superseded drift reports](../tests/workflow/stages/validating/test_report_hold.py),
[branch resolution](../tests/git/worktrees/test_resolution.py),
[checkout reuse](../tests/git/worktrees/test_creation.py),
[refused drift unwind](../tests/workflow/stages/documenting/test_drift_checkout.py),
[refused drift resume](../tests/workflow/stages/validating/test_drift_refusal.py),
[refused handoff recovery](../tests/workflow/stages/validating/test_review_resume_refusal.py).

## C-04: Authentic state and trusted input

**Rule: Authenticate pinned state separately from the allowlist that controls issue and comment input.**

**Why:** A trusted author cannot make forged state authentic, and authentic state cannot make untrusted input safe.

**Limits:** Authentic state requires both bot authorship and whole-comment marker verification before schema admission,
and with no known bot account nothing is authentic. A comment passing authentication is admitted only if its payload
is a JSON object carrying integer `schema_version == 1`. Authentication alone does not authorize publication or
cleanup; those also require
[current evidence](security.md#what-a-trusted-pinned-record-still-cannot-license).

**Specs:** [authentication](security.md#pinned-state-authentication),
[author trust](security.md#comment-trust-boundary-allowed_issue_authors).

**Checks:** [state](../tests/github/test_pinned_state.py), [startup refusal](../tests/cli/test_composition.py),
[fuzzed admission](../tests/repository/test_fuzz_targets.py).

## C-05: Writer claims and artifact maintenance

**Rule: Run pollers on one host with the same explicit `WORKTREES_DIR`; hold claims from first read to last write.**

**Why:** The claim excludes a second orchestrator writer, so code under it can rely on its own writes as checkpoints.

**Limits:** Do not add code that adopts, reconciles, or repairs a second orchestrator writer's changes during a claim.
The default `WORKTREES_DIR` follows the first configured repository, so pollers with different repository lists can
resolve different roots. Artifact maintenance needs
[exclusive access to that host's worktrees](architecture.md#process-model). Handle crashes, external changes, and
records written before acquiring the claim; [C-06] covers lost or refused writes and comment capacity. Artifact
ownership is exact repository and issue attribution of the current layout only: a branch is an issue's when it is that
repository's `orchestrator/<slug>/issue-<n>` character for character, and a checkout when it is that repository's
`WORKTREES_DIR/<slug>/issue-<n>`, a worktree of its clone, on that branch. An `orchestrator/` prefix, a flat name, or an
authentic pin alone is no ownership evidence. What every teardown and the scheduled pass prove before they remove a
checkout or a branch, and the colliding names that belong to no entry, are in
[design constraints](architecture.md#design-constraints) and
[artifact ownership](security.md#scheduled-artifact-reclamation). Close observation, recovery, and cleanup, a parent's
writes to a child and its release or delete over a group of children, the base refresh, and artifact maintenance each
admit the record they act on from a read under the claim they hold through that effect, the child's or the
candidate's own included, never from an earlier poll or scan or a close held in memory; a candidate whose claim is
refused is left untouched ([family writes](state-machine/labels-and-state.md#per-tick-flow-workflowengineticktick),
[base refresh](state-machine/labels-and-state.md#base-refresh),
[maintenance gates](configuration/operations.md#what-clears-a-candidate-and-what-keeps-it)). The scheduler barrier,
host exclusivity, and every other maintenance gate stay required beside that claim. A captured developer completion is
decided from a read under the dispatch claim and holds its checkout out of the base refresh until it is resolved; it
grants no checkout adoption, reset, or deletion
([capture recovery](state-machine/delivery-stages.md#the-captured-completion-recovery-every-dispatch)).

**Specs:** [ownership](architecture.md#design-constraints), [claims](architecture.md#process-model),
[artifact ownership](security.md#scheduled-artifact-reclamation),
[poller setup](configuration/operations.md#running-more-than-one-poller),
[root moves](configuration/operations.md#moving-a-repository-between-roots),
[family writes](state-machine/labels-and-state.md#per-tick-flow-workflowengineticktick).

**Checks:** [dispatch claims](../tests/workflow/engine/test_dispatch_writer_claims.py),
[claimed admission](../tests/workflow/engine/test_dispatch_record_admission.py),
[refresh claims](../tests/workflow/engine/test_base_refresh_contention.py),
[maintenance claims](../tests/git/worktrees/test_maintenance_guards.py),
[branch attribution](../tests/git/worktrees/test_artifact_attribution.py),
[flat-layout preservation](../tests/git/worktrees/test_maintenance_pass.py),
[terminal cleanup](../tests/git/worktrees/test_terminal.py),
[teardown ownership](../tests/git/worktrees/test_teardown_ownership.py),
[removal races](../tests/git/worktrees/test_maintenance_tips.py),
[host exclusion](../tests/runtime/test_exclusion.py),
[claimed release](../tests/workflow/stages/decomposition/test_claimed_release.py),
[claimed finalize](../tests/workflow/stages/decomposition/test_claimed_closed_children.py),
[capture freeze](../tests/git/base_sync/test_completion_freeze.py),
[root moves](../tests/repository/test_host_records_transfer.py).

## C-06: Guarded writes and recoverable effects

**Rule: Treat unconfirmed writes as unknown; read back what landed before retrying publication.**

**Why:** An unconfirmed write proves neither success nor absence of an effect.

**Limits:** Recovery rechecks prerequisites. An unreadable record or artifact does not prove the write failed, and an
incomplete one proves nothing landed: recovery finishes a current transaction from its whole record -- a debt with its
basis, a rewrite permission bound to its attempt's declared terms, a late split from a recorded verdict that reads back
whole -- and refuses one missing any of it. A refused or unconfirmed write stops the steps that depend on it; a later
tick reads state afresh. What a split transaction in flight over a result that no longer answers parks on, and what
close recovery and snapshot recovery keep over a record admission refuses, are in
[the late run](state-machine/labels-and-state.md#the-late-run),
[the cleanup sweep](state-machine/delivery-stages.md#closed-owner-cleanup-sweep-no-label-of-its-own), and
[`_handle_umbrella`](state-machine/delivery-stages.md#_handle_umbrella-label-workflowumbrella).

Guarded commits and direct writes check admission, and strict edits remain non-creating; what each refuses over an
unsupported, malformed, displaced, or moved comment, and what a guarded commit reports as unconfirmed, are in
[pinned state](state-machine/labels-and-state.md#pinned-state). A usage checkpoint reads its invocation's receipt back
before anything it sends; a refused checkpoint, an unreadable read-back, or a receipt read back beside a damaged counter
licenses nothing that depends on the accounting.

A completion's capture, transfer, and retirement each read the capture back first, so one left unconfirmed withholds the
caller's state and settles nothing until read back, and asking again records nothing twice. The transfer records the
delivered report and hands the capture off in one commit, so the report has one durable owner either way; a pending
capture is retired only by a guarded invalidation, never behind a transfer nobody confirmed, and is handed on only over
readings that admit it. A capture is taken only where it, and then that transfer, its binding, and its settlement, still
fit the comment with every terminator escaped. What rides the transfer's commit, what a handed-off capture holds until
its report settles, the room each later write is measured for, and what each road's recovery hands on, retires, or holds
-- a rewritten-head refresh's, and a late developer revision's with its parks, notices, and close, among them -- are in
[pinned state](state-machine/labels-and-state.md#pinned-state),
[the captured-completion recovery](state-machine/delivery-stages.md#the-captured-completion-recovery-every-dispatch),
and [the late revision](workflow/roles.md#what-the-humans-can-still-change-while-a-candidate-is-frozen). The handed
change request a fixing recovery retires only in the write recording the report an unpublished commit owes is in
[`_handle_fixing`](state-machine/delivery-stages.md#_handle_fixing-label-workflowfixing).

A decomposer manifest correction's arming, exhaustion, and retirement each read the attempt back over the caller's
comment first, own that field alone, and send only a record that reads back as itself: one sent and never confirmed
withholds the caller's state and grants nothing until a read-back says what landed, and so does one landing over a
comment that moved since the caller read it. What a resolved attempt covers, what grants its one launch and holds that
launch's charge and start, the order of the rejected run's disposition and the arming, every park over an attempt and
the notice it holds on the record, and what a later tick recovers, spends, retires, or drops are in
[pinned state](state-machine/labels-and-state.md#pinned-state),
[the agent-run circuit](state-machine/labels-and-state.md#the-agent-run-circuit), and
[`_handle_decomposing`](state-machine/delivery-stages.md#_handle_decomposing-label-workflowdecomposing). Writer
exclusion comes from [C-05].

**Specs:** [transactions](state-machine/labels-and-state.md#pinned-state),
[publication evidence](security.md#what-a-trusted-pinned-record-still-cannot-license),
[base-rebase recovery](architecture.md#push-path-gitbranch_transport_push_branch),
[base-rewrite finalization](state-machine/delivery-stages.md#the-base-rewrite-finalization-contract),
[ready-ping publication](state-machine/delivery-stages.md#the-ready-ping-publication-contract),
[ready decision](state-machine/delivery-stages.md#_handle_ready-label-workflowready--workflowimplementing).

**Checks:** [guarded commits](../tests/workflow/engine/test_pinned_commit.py),
[strict edits](../tests/github/test_pinned_state_edits.py),
[usage checkpoints](../tests/workflow/engine/test_usage_checkpoint.py),
[displaced records](../tests/workflow/engine/test_usage_checkpoint_thread.py),
[completion handoffs](../tests/workflow/engine/test_completion_handoff.py),
[refusals behind a read](../tests/workflow/engine/test_completion_refused_behind_read.py),
[completion capacity](../tests/workflow/engine/test_completion_capacity.py),
[captured sources](../tests/workflow/engine/test_completion_binding.py),
[capture recovery](../tests/workflow/engine/test_completion_recovery.py),
[frozen handoffs](../tests/workflow/engine/test_frozen_handoff.py),
[captured lineage refreshes](../tests/workflow/stages/validating/test_captured_refresh_lineage.py),
[recovered revisions](../tests/workflow/stages/decomposition/test_captured_revision.py),
[effect re-reads](../tests/workflow/engine/test_completion_effect.py),
[retirement tick](../tests/workflow/engine/test_completion_retirement.py),
[recovery checkpoints](../tests/git/base_sync/test_persistence.py),
[captured-run abandonment](../tests/workflow/engine/test_rewrite_landing_moved.py),
[finalization checkpoints](../tests/workflow/engine/test_rewrite_finish_writes.py),
[ready-ping recovery](../tests/workflow/stages/in_review/test_ready_ping_recovery.py),
[refused close recovery](../tests/workflow/stages/decomposition/test_late_refused_closes.py),
[admitted read-back](../tests/workflow/engine/test_dispatch_current_recovery.py),
[ready recovery](../tests/workflow/stages/decomposition/test_ready_recovery.py),
[split recovery](../tests/workflow/stages/decomposition/test_late_recovery.py),
[in-flight splits](../tests/workflow/stages/decomposition/test_late_split_recovery.py),
[correction writes](../tests/workflow/stages/decomposition/test_correction_arming.py),
[correction resolutions](../tests/workflow/stages/decomposition/test_correction_resolution.py),
[correction dispositions](../tests/workflow/stages/decomposition/test_correction_request.py),
[unconfirmed corrections](../tests/workflow/stages/decomposition/test_correction_recovery_ticks.py),
[corrections against moves](../tests/workflow/stages/decomposition/test_correction_moves.py),
[held correction notices](../tests/workflow/stages/decomposition/test_park.py),
[unreported fixes](../tests/workflow/stages/fixing/test_unreported_fix_holds.py).

## C-07: Publication authority and exact revisions

**Rule: Agents never push; the orchestrator never merges PRs and checks the commit and remote head before pushing.**

**Why:** Humans decide which PRs merge. Checking the inspected commit and expected remote branch head protects
intervening work.

**Limits:** Human maintainers may push; their changes to the remote branch are external changes the orchestrator must
handle. The publication protocol defines the commit and remote branch head checks and commit-selection fallbacks. The
orchestrator publishes only to an issue's current-layout branch the live resolver names: a recorded pull request whose
branch is missing, invalid, flat, another repository's, or otherwise not that name stops before any checkout, agent
launch, or push, and no newly derived branch is substituted for it. Each push, and each rebase, rebase abort, reset,
clean, squash, or subject amendment that rewrites or discards what a checkout stands on, is made only once that checkout
is proven the issue's own again, and so is each pull request opened, edited, or adopted. Where each road takes that
proof, how a push's lease and last proof reach the transport, which handoffs are proven again past a landed push, what a
refusal before a step or after a landed push leaves, and the protocols current work keeps are in
[branch refusal](state-machine/labels-and-state.md#branch-refusal). A captured completion publishes nothing of its own:
its recovery hands an admitted capture to its road's owner, whose publication keeps every gate above. What keeps the
base refresh off a captured source, and how the size gate holds the head to the commit a handed-off capture reported on,
are in [base refresh](state-machine/labels-and-state.md#base-refresh) and
[`_handle_implementing`](state-machine/delivery-stages.md#_handle_implementing-label-workflowimplementing). Work the
pinned comment records as unreported -- commits a run made and no report describes -- is not pushed through the shared
publication seam (`late_push._publishes`) onto a pull request the remote already carries until a report written over the
branch retires the flag. This contract promises nothing about a leased approval or a frozen pair that stands beside the
flag. Three pushes onto an open pull request do not go through the seam and are not held by the flag; they, and
everything the seam's hold comes ahead of, are in
[the size gate](state-machine/delivery-stages.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr).
Credential filtering does not enforce push authority; see [C-11].

**Specs:** [pushes](architecture.md#push-path-gitbranch_transport_push_branch),
[human merges](state-machine.md#_handle_in_review-label-in_review),
[branch refusal](state-machine/labels-and-state.md#branch-refusal),
[held work](state-machine/delivery-stages.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr).

**Checks:** [transport](../tests/git/test_push.py),
[rewrite publication](../tests/workflow/engine/test_rewrite_publication.py),
[human merge handoff](../tests/workflow/stages/in_review/test_routing.py),
[refused publication](../tests/workflow/stages/implementing/test_pr_reuse.py),
[refused seam push](../tests/workflow/stages/fixing/test_bounce.py),
[unreported timeout commit](../tests/workflow/stages/validating/test_report_hold.py),
[unreported work across a relabel](../tests/workflow/stages/validating/test_drift_reports.py),
[refused resume](../tests/workflow/stages/implementing/test_resume_checkout.py),
[refused refresh](../tests/workflow/engine/test_base_refresh_branch_refusal.py),
[refused adjudication](../tests/workflow/stages/decomposition/test_late_charged_run.py),
[switched initial publication](../tests/workflow/stages/implementing/test_initial_publication_checkout.py),
[switched seam push](../tests/workflow/stages/implementing/test_publication_checkout.py),
[switched accepted verdict](../tests/workflow/stages/decomposition/test_late_accepted_checkout.py),
[switched verdict label](../tests/workflow/stages/decomposition/test_late_settlement_replay.py),
[switched plan publication](../tests/workflow/stages/discussion/test_publication_checkout.py),
[switched plan handoff](../tests/workflow/stages/implementing/test_plan_handoff_checkout.py),
[switched squash](../tests/workflow/stages/validating/test_squash_record_race.py),
[switched squash rollback](../tests/workflow/stages/validating/test_squash_mid_rewrite.py),
[switched conflict rebase](../tests/workflow/stages/conflicts/test_rebase_checkout.py),
[switched docs amendment](../tests/workflow/stages/documenting/test_subject_checkout.py),
[switched drift unwind](../tests/workflow/stages/documenting/test_drift_checkout.py),
[switched refresh abort](../tests/workflow/engine/test_base_refresh_abort.py),
[switched refresh clean](../tests/git/base_sync/test_checkout_proof.py),
[switched conflict handoff](../tests/workflow/stages/conflicts/test_handoff_checkout.py),
[captured source](../tests/workflow/engine/test_tick_refresh.py),
[anchored capture](../tests/workflow/engine/test_anchored_capture.py),
[captured source](../tests/workflow/stages/implementing/test_captured_source.py),
[captured source beside a record](../tests/workflow/stages/implementing/test_captured_late_candidate.py).

## C-08: Agent reply protocols

**Rule: Update reply parsers when prompts change the reply format.**

**Why:** Replies must mean what the prompt requested.

**Limits:** Malformed replies follow the role's policy for retries or human guidance. An initial decomposer's
manifest the parser refuses with a concrete error, from a completed, accounted, read-only run, earns one correction
asked under the very output contract the decompose prompt closes on, beside that exact error, and the correction's
answer is read by the same parser and earns none of its own; a question, silence, or a failed, incomplete, timed-out,
interrupted, or dirty run earns none, and no dependency list is inferred from a child's prose. A developer handed
a change request scores its items on one line the same framing reads, against what its prompt delivered; a malformed
or unrequested line is a diagnostic and changes nothing else. Session identity is covered by [C-14].

**Specs:** [reply protocols](workflow.md).

**Checks:** [report prompts](../tests/workflow/engine/test_prompts_developer_report.py),
[manifest contract](../tests/workflow/stages/decomposition/test_manifest.py),
[correction eligibility](../tests/workflow/stages/decomposition/test_correction_eligibility.py),
[manifest corrections](../tests/workflow/stages/decomposition/test_correction_road.py),
[fuzzed manifests](../tests/repository/test_fuzz_targets.py),
[finding assessment requests](../tests/workflow/stages/validating/test_finding_assessments.py).

## C-09: Reports, review subjects, and verification

**Rule: Bind approval to one PR head, requirements revision, and developer report backed by passing verification.**

**Why:** Changed requirements or reports invalidate approval even on an unchanged head.

**Limits:** Evidence and approval may carry across a rewrite only when the verification protocol proves they apply to
the new revision. An approval stands only on its own records read whole -- the subject it covers and the evidence claim
it was proved over -- so one missing either is handed back for review, with no squash publication, move, docs pass, or
ready ping over it. The ready ping announces an approval only over current passing evidence proved at the ping, or, over
a final docs pass's recorded completion, only over that completion proved whole at the ping. Evidence is what an
artifact comment of ours carries in its hidden payload, the whole body re-rendering exactly in the current format; the
commands a comment shows count for nothing, and one without the payload binds no approval and settles no transaction. A
developer report, captured or not, names the requirements revision its handoff carried -- a `/orchestrator continue`
retry, which hands none, the baseline the issue records -- never an edit the run did not see.

An ordinary parked conflict can receive a reply while local commits defer a requirements edit. Its existing session
keeps the pinned revision. A fresh session receives the frozen issue and its revision. A conflict retry excludes the
comments it already consumed as commands from both its prompt and its fingerprint. An edit to one of them remains
detectable as drift. The fingerprint each developer attempt carries, the stamp a fresh retry handed an edited issue
keeps, what a fixing session's excerpt reserves, and the reviewer's task reference are in
[the prompt contracts](workflow/conversations.md).

The final docs pass records the final head and its verification status separately from the approval. The approved
review subject, the settled report and its source commit, and the approval's evidence stay unchanged. If the head
stays the same, the completion records `retained` and cites that evidence. For a new docs commit, the orchestrator
runs any configured `VERIFY_COMMANDS` on that commit. Only an `executed` completion lets that run count for the
approved review, and only when the run is bound to the settled report's publication at that head.

A new docs commit needs a recorded completion to qualify for the ready ping. A docs stamp alone is insufficient.
With `VERIFY_COMMANDS` empty (the default), the completion records `unconfigured`. No checks run and no evidence is
recorded for the new commit. This completion can qualify for the ping only while `VERIFY_COMMANDS` stays empty.
No record says the reviewer saw the docs commit or that checks ran on another commit. Documentation alone triggers
no fresh review, developer report, or review round. The verification statuses, what the completion's proof refuses
or holds, and where a finished pass goes are in
[final-documentation records](state-machine/labels-and-state.md#pinned-state).

**Specs:** [reports](workflow.md#developer-report-contract-in-developer-prompts),
[verification](workflow/conversations.md#the-reviewer-verification-contract),
[readiness](state-machine/delivery-stages.md#the-readiness-proof-at-the-ping),
[final-documentation records](state-machine/labels-and-state.md#pinned-state).

**Checks:** [subjects](../tests/workflow/engine/test_review_subjects.py),
[unrecorded approvals](../tests/workflow/stages/in_review/test_routing.py),
[unapproved squash recoveries](../tests/workflow/stages/validating/test_squash_approval_real_git.py),
[claimless approvals](../tests/workflow/stages/documenting/test_unchanged_evidence.py),
[verification](../tests/workflow/engine/test_verification_current.py),
[readiness](../tests/workflow/stages/in_review/test_readiness_proof.py),
[final documentation](../tests/workflow/engine/test_final_docs_proof.py),
[final-head runs](../tests/workflow/stages/documenting/test_final_verification.py),
[final-docs completion](../tests/workflow/stages/validating/test_changed_docs_journey.py),
[captured retry requirements](../tests/workflow/stages/implementing/test_captured_retry_edit.py),
[prompt text and revision across edits](../tests/workflow/stages/implementing/test_resume_regrounding.py),
[recorded attempt revisions](../tests/workflow/stages/implementing/test_captured_attempts.py),
[reviewer task references](../tests/workflow/engine/test_prompts_review_report.py),
[edited conflict retry commands](../tests/workflow/stages/conflicts/test_reply_delivery.py),
[replacement read failures](../tests/workflow/stages/implementing/test_stale_session.py),
[frozen replies](../tests/workflow/stages/implementing/test_frozen_reply_batch.py),
[fixing resume requirements](../tests/workflow/stages/fixing/test_captured_feedback.py),
[artifact recovery](../tests/github/test_pull_request_verification.py).

## C-10: Pauses and parks

**Rule: Honor `paused`/`backlog`, each dependency hold, and each park's recorded reason for waiting for a human.**

**Why:** Resuming work requires the action that answers the specific hold or park.

**Limits:** A hold does not undo earlier writes or commits. A dependency hold is an issue on `workflow:blocked`, and
only its parent's release, once the recorded prerequisites permit it, answers it. An edit made meanwhile is not read,
and its requirements are compared on the legitimate entry to `workflow:ready` that release makes, before anything
implements it. The hold stops no dependency progress. Neither an edit nor a finished prerequisite lifts or works past
`paused`/`backlog`. What stands unread under a dependency hold, what the parent's walk still releases and finishes, and
how a release reads the controls again and moves only the workflow label are in
[dependency holds](state-machine/delivery-stages.md#_handle_blocked-label-workflowblocked) and
[controls](state-machine/labels-and-state.md#workflow-labels).

A hold a finished agent run meets, or an accounting checkpoint of it that neither landed nor read back, permits that
run's usage accounting alone, beside a quota retirement it owes and, on a road that captures one, the capture of the
report the run finished on: the exit is counted once, as it returns, and nothing else of the run -- a publication, a
label, a park, a consumed input, a session pin, a further launch -- is written or made, nor does the count give any
stage outcome a replay; the hold the run's return first read is the one honored, whatever a later fetch sees. A captured
completion waits through `paused`/`backlog`, a dependency hold, the `ready` decision, and a spent run ledger's park,
none released, re-baselined, or cleared by it, and its recovery charges no run and grants no invocation. Which roads
capture a completion, what its recovery reads again before it retires or hands one on, how each road finishes an
applicable capture with no developer launched, and what holds one instead are in
[the captured-completion recovery](state-machine/delivery-stages.md#the-captured-completion-recovery-every-dispatch) and
[pinned state](state-machine/labels-and-state.md#pinned-state).

A trusted reply to a parked initial decomposition is that park's answer: measured against what the park had already
read, it resumes the pinned decomposer session rather than reading as an edit, while a changed title, body, or
already-read comment re-decomposes beside any reply, quoting that same read, and an untrusted reply or an unreadable
thread does neither. When a park over a split may resume, which replies a spent spawn budget's park and its continuation
leave unconsumed, and what moves the reply boundary and requirements baseline are in
[the decomposing handler](state-machine/delivery-stages.md#_handle_decomposing-label-workflowdecomposing) and
[the retry budget](state-machine/labels-and-state.md#the-retry-budget).

A decomposer manifest correction's launch is held to its pinned comment's saved session, command, and baseline, and to
the issue read afresh, and so is its answer: a `paused`/`backlog` hold, a close, a label other than
`workflow:decomposing`, requirements that read as neither the whole thread nor the stretch through the settled reply
boundary, where one stands, as the revision its rejected run was handed, a session, command, or baseline pinned in place
of the ones it was armed under, or an issue GitHub would not answer for invokes nothing and makes no child, split
marker, label, or park on the owner it moved to. A spent daily budget parks its launch on `retry_cap`, whose
continuation retires the session and with it the attempt; a spent lifetime ledger parks it on `agent_run_limit`, whose
grant alone buys that launch. A correction a hold, an unresolved accounting, an interruption, or a lost write left
unanswered is never launched again: the next tick parks for a human, the session left for their reply to resume. When
each of those checks is asked, which attempt asks no retry, and which replies stay the rejected run's session's are in
[the decomposing handler](state-machine/delivery-stages.md#_handle_decomposing-label-workflowdecomposing) and under
`decomposer_correction` in [pinned state](state-machine/labels-and-state.md#pinned-state). Lifetime agent-run charges
and the grant that permits further runs are covered by [C-15].

**Specs:** [controls](state-machine/labels-and-state.md#workflow-labels),
[waiting for human action](state-machine.md#per-tick-flow-workflowengineticktick),
[dependency holds](state-machine/delivery-stages.md#_handle_blocked-label-workflowblocked),
[deferred drift](state-machine/delivery-stages.md#user-content-drift-detection),
[retry budget](state-machine/labels-and-state.md#the-retry-budget),
[held accounting](state-machine/labels-and-state.md#pinned-state),
[held captures](state-machine/delivery-stages.md#the-captured-completion-recovery-every-dispatch),
[decomposition parks](state-machine/delivery-stages.md#_handle_decomposing-label-workflowdecomposing).

**Checks:** [live holds](../tests/workflow/engine/test_guards_paused.py),
[held accounting](../tests/workflow/engine/test_exit_accounting.py),
[held developer runs](../tests/workflow/stages/implementing/test_paused.py),
[held resumes](../tests/workflow/stages/implementing/test_captured_resumes.py),
[ready holds](../tests/workflow/stages/decomposition/test_ready_holds.py),
[decomposition replies](../tests/workflow/stages/decomposition/test_resume.py),
[decomposition edits](../tests/workflow/stages/decomposition/test_drift.py),
[decomposition continuations](../tests/workflow/stages/decomposition/test_retry_cap.py),
[dependency holds](../tests/workflow/stages/decomposition/test_blocked_deferral.py),
[held releases](../tests/workflow/stages/decomposition/test_claimed_release.py),
[review parks](../tests/workflow/stages/in_review/test_parked.py),
[provider-stop parks](../tests/workflow/stages/validating/test_review_provider_stops.py),
[provider-stop park room](../tests/workflow/stages/validating/test_review_stop_park_room.py),
[provider-stop continues](../tests/workflow/stages/validating/test_review_flagged_continues.py),
[provider-stop launch room](../tests/workflow/stages/validating/test_review_stop_launch_room.py),
[provider-stop notices owed](../tests/workflow/stages/validating/test_review_flagged_notice_debt.py),
[withdrawn provider-stop continues](../tests/workflow/stages/validating/test_review_flagged_withdrawal.py),
[provider-stop baselines](../tests/workflow/stages/validating/test_review_flagged_baseline.py),
[retry-cap parks](../tests/workflow/engine/test_retry_budget.py),
[held captures](../tests/workflow/engine/test_completion_holds.py),
[ready captures](../tests/workflow/stages/decomposition/test_ready_capture.py),
[held fixes](../tests/workflow/stages/validating/test_captured_fixes.py),
[held fix resumes](../tests/workflow/stages/fixing/test_captured_resumes.py),
[held feedback rounds](../tests/workflow/stages/fixing/test_captured_feedback.py),
[held drift resumes](../tests/workflow/stages/implementing/test_captured_drift.py),
[held drift continuations](../tests/workflow/stages/implementing/test_captured_drift_continuations.py),
[held drift replies](../tests/workflow/stages/validating/test_captured_drift.py),
[held in_review drift](../tests/workflow/stages/in_review/test_captured_drift.py),
[held conflict drift](../tests/workflow/stages/conflicts/test_captured_drift.py),
[held refreshes](../tests/workflow/stages/validating/test_captured_refresh.py),
[held revisions](../tests/workflow/stages/decomposition/test_captured_revision.py),
[closes over held revisions](../tests/workflow/stages/decomposition/test_late_revision_close.py),
[held correction launches](../tests/workflow/stages/decomposition/test_correction_launch_holds.py),
[held corrections](../tests/workflow/stages/decomposition/test_correction_live.py),
[capped corrections](../tests/workflow/stages/decomposition/test_retry_cap.py).

## C-11: Credentials and execution boundaries

**Rule: Never load a GitHub token (`GITHUB_TOKEN` or its aliases) from `.env`.**

**Why:** A checkout's `.env` sits beside agent worktrees, so keeping tokens out removes an easy leak; this is defense
in depth, not isolation.

**Limits:** There is no exception for `.env` loading. Environment filtering does not isolate agents or verification
commands: they run as the orchestrator's OS user and can read its credential files. Isolation comes from the host,
container, or VM. An agent container's deployment settings file carries no token either: its tooling refuses one there,
or a setting Compose fills in from one, and hands each repository a read-only token file or a `GITHUB_TOKEN` the
launching shell exports, never both.

**Specs:** [tokens](configuration.md#github-personal-access-token),
[push authentication](architecture.md#push-path-gitbranch_transport_push_branch),
[filtering](architecture.md#environment-filtering-agentsenvironmentfilter_agent_env),
[agent container](security.md#agent-container-boundary),
[deployment credentials](configuration/operations.md#repositories-and-credentials).

**Checks:** [`.env` loading](../tests/config/test_dotenv.py),
[resolution](../tests/config/test_credentials.py), [transport](../tests/git/test_credentials.py),
[transport refusals](../tests/git/test_transport_refusals.py),
[container containment](../tests/repository/test_deployment_containment.py),
[deployment credentials](../tests/repository/test_deployment_credentials.py),
[container start checks](../tests/repository/test_polling_start_checks.py),
[deployment lifecycle](../tests/repository/test_deployment_lifecycle.py).

## C-12: Observation and the audit recovery exception

**Rule: Keep logs and analytics out of decisions; read the audit log only to avoid recording a base rebase twice.**

**Why:** Logs and analytics must not become a second workflow database.

**Limits:** The base-rewrite finish reads the configured audit log and its rotated copies to avoid duplicate
`base_rebased` events, which record rebases onto the updated base branch. An unreadable log holds that finish. Deleting
a rotated copy or truncating the log without keeping a copy while a finish awaits retry can emit `base_rebased` twice.
The per-issue usage counters are the accounting checkpoint's alone: an exit no usable checkpoint landed is not counted,
and nothing reconstructs it from the analytics or audit sinks.

The request usage samples, markers, checkpoints, and context changes a trajectory record carries are observation alone:
no token total, accounting recovery, or workflow decision reads one, and no price reads a trajectory record. One price
reads the collection itself: a Codex run's estimate, at its exit, prices each request the samples size where they are
every request its stdout record sums ([C-03](#c-03-persisted-and-externally-consumed-formats)), and the run's cost
carries that estimate wherever it is counted. A request collector, lookup, or read that fails costs neither the
trajectory nor the run's accounting nor its `agent_exit` record. The tracked spawn observes every Codex launch for that
collection, before the process starts and behind a fail-open guard, changing nothing the CLI is launched with, so a
Codex run's cost is the same with the trajectory sink on or off; another backend's launch is observed nowhere. The span
a run's usage is priced over ends before the collection starts, so however long it takes, no run's dated rates depend on
which sinks are on. When the requests are collected and under which sinks, the coverage a failed lookup or read leaves,
what the estimate prices short of a `complete` collection, what the `agent_exit` record takes off the collection, and
the record a refused stream leaves are in [the usage parser](observability/usage.md#usage-parser), its
[request usage](observability/usage.md#request-usage-observations) section,
[request collection](observability/trajectories.md#trajectory-sink-trajectory_log_path), and
[`agent_exit` records](observability/event-streams.md#agent_exit-records).

A task snapshot, a finding assessment, and their diagnostics are observation alone: no usage total, accounting,
completion capture, report settlement, or workflow decision reads one. Only the telemetry copy is redacted, with the
credential redactor, before it is made storable, cut, or serialized. The credentials searched for are the redactor's own
selection, `config.credentials.secret_values`, which lists every replacement pass the redactor makes, in its order, a
value held twice listed twice. Where the recorders write and the one failure boundary they write behind, how every
spelling of a credential is found and masked within a work bound, what a record whose line still holds one keeps, and
the one warning a lost observation earns are in
[task snapshot records](observability/event-streams.md#task-snapshot-records).

In either collection setting, one framing of the original lines determines the attachment spans and what is withheld.
Publication, the content digest, and notices use the public text. A reply that framing withholds nothing from, from any
agent, is its own public text, its outcome read by `report_markers`, so it is published, quoted, acknowledged, and
settled exactly as before. In a reply a snapshot is withheld from, the framing's report markers decide the outcome: a
marker its Markdown reading puts in a fence, or one a possible fence may enclose, reads as code, and an `ACK:` line is
read in the text the stage receives. The workflow reserves an unfenced `ANALYTICS: task-snapshot v1` or
`finding-assessments v1` header with zero to three leading spaces and a space or tab after the version, including an
empty or malformed payload. Ordinary `ANALYTICS:` prose, other kinds and versions, and fenced or indented examples
retain their original text. How a reply only finding-assessments lines are withheld from is read and those lines placed,
the line endings a Codex reply is framed and handed on with, and which parks explain where the snapshot belongs are in
[the developer report contract](workflow/conversations.md#the-developer-report-contract-in-developer-prompts),
[task snapshot records](observability/event-streams.md#task-snapshot-records), and
[finding assessment records](observability/event-streams.md#finding-assessment-records).

How the Markdown reading that locates attachments treats a fence, a list item, a block quote, a raw HTML block, and each
kind of line break, and what it withholds with a header, is in [the developer report
contract](workflow/conversations.md#the-developer-report-contract-in-developer-prompts). An attachment after the final
marker still invalidates the outcome, and a READY block containing only v1 attachments is empty.

Recovering a captured completion uses the outcome its capture recorded and records no second snapshot, score, or
diagnostic. With the sink disabled or a recorder step failing, the report settles and the run is counted as it would be
without an attachment. A review batch and its findings are observation alone too, behind the same boundary: only a
tracked reviewer return records one, never a recovered handoff, replay, or restart, and with the sink disabled or the
recorder failing the verdict is handled as without it. The review usefulness read that links those records to their
reviews and runs may be named only by the analytics read side and the dashboard, which draws no page of it, and never by
a workflow or recording module, so no score it answers decides anything; it reads `observation_version: 1` alone and
counts any other version as unsupported.

**Specs:** [audit recovery](observability/event-streams.md#audit-event-log-event_log_path),
[request usage](observability/usage.md#request-usage-observations),
[request collection](observability/trajectories.md#trajectory-sink-trajectory_log_path),
[task snapshot records](observability/event-streams.md#task-snapshot-records),
[review batch records](observability/event-streams.md#review-batch-records),
[finding assessment records](observability/event-streams.md#finding-assessment-records),
[review usefulness read](observability/analytics-database.md#review-usefulness-read).

**Checks:** [rewrite events](../tests/workflow/engine/test_rewrite_finish_event_stream.py),
[rotation](../tests/github/test_event_log.py),
[request isolation](../tests/workflow/engine/test_usage_trajectory.py),
[Codex launch handoff](../tests/workflow/engine/test_usage_codex_launch.py),
[one Codex cost whatever the sinks](../tests/workflow/engine/test_usage_codex_request_pricing.py),
[usage span ahead of the collection](../tests/observability/analytics/recording/test_usage_span.py),
[request usage records](../tests/observability/analytics/trajectories/test_request_usage.py),
[Claude request records](../tests/observability/analytics/trajectories/test_request_usage_claude.py),
[Codex request records](../tests/observability/analytics/trajectories/test_request_usage_codex.py),
[Codex resume records](../tests/observability/analytics/trajectories/test_request_usage_codex_resume.py),
[one collection for both records](../tests/observability/analytics/recording/test_compaction_fields.py),
[trajectory parsing](../tests/observability/usage/test_usage.py),
[live task snapshot eligibility](../tests/workflow/engine/test_task_snapshots.py),
[settlement beside the recorder](../tests/workflow/stages/implementing/test_reply_attachments.py),
[captured completion recovery](../tests/workflow/stages/implementing/test_captured_resumes.py),
[observation failures](../tests/observability/analytics/observations/test_failures.py),
[observation redaction](../tests/observability/analytics/observations/test_redaction.py),
[live review observation](../tests/workflow/stages/validating/test_review_observations.py),
[one review through recovery and replay](../tests/workflow/stages/validating/test_review_feedback_recovery.py),
[read side named by no decision](../tests/repository/test_layering.py),
[review usefulness over replayed records](../tests/observability/analytics/query/test_usefulness_reads.py).

## C-13: Module ownership and public surfaces

**Rule: Import shared helpers from the module that defines them; read settings through `orchestrator.config`.**

**Why:** Importing from one module keeps test patches and runtime calls on the same implementation.

**Limits:** Declared public exports are the supported entry points, changed only as [C-03] allows; importing workflow
labels must still leave the workflow engine unloaded. Where an owner defines the typed request or context an entry is
driven by -- an agent run's options, a scheduler submission, a dev resume, a coordinated developer run, a finished
developer fix, a base-sync route -- callers build that record and the entry takes it as its one signature, so a test
patching the owner and a caller reaching it meet the same parameters.

**Specs:** [ownership](architecture.md#top-level-layout),
[development conventions](../.agents/skills/develop/SKILL.md#workflow-owners-and-stage-modules).

**Checks:** [imports](../tests/workflow/test_imports.py), [exports](../tests/repository/test_package_exports.py),
[owner patching](../tests/agents/test_owner_patching.py).

## C-14: Pinned session commands

**Rule: Resume sessions with their pinned command's original backend and arguments.**

**Why:** A configuration change must not retarget an existing conversation or discard its model and reasoning settings.

**Limits:** Reviewers start fresh with current configuration. A plain `codex` or `claude` is a current command spec,
kept as pinned with no arguments. Resumes, rotation, failure retirement, and a failed developer conversation's
replacement keep the pinned command, and a recovered captured completion pins the command its run ran under. A
decomposer manifest correction resumes the session its rejected run saved under the command pinned beside it, backend
and arguments alike, whatever `DECOMPOSE_AGENT` says now and whichever tick launches it; a pinned command that does not
parse, or a session never saved, not the one that run itself returned, or not one token no CLI reads as an option, earns
no correction and no replacement conversation, and a recorded attempt carrying such a session is never launched. Only
`dev_agent` and `dev_session_id` lock a developer session; no other key is resumed, converted, or cleared as one.

**Specs:** [session commands](workflow.md#in-flight-session-lock--pinned-full-spec-until-the-session-ends).

**Checks:** [session pins](../tests/workflow/stages/implementing/test_full_spec_dev.py),
[session reads](../tests/workflow/stages/implementing/test_full_spec_reader.py),
[every role's lock](../tests/workflow/engine/test_locked_session.py),
[retirements](../tests/workflow/stages/implementing/test_rotation.py),
[decomposer resumes](../tests/workflow/stages/decomposition/test_full_spec.py),
[correction resumes](../tests/workflow/stages/decomposition/test_correction_eligibility.py),
[fresh reviewers](../tests/workflow/stages/implementing/test_full_spec_reviewer.py).

## C-15: Lifetime agent-run budget

**Rule: Never refund charges against an issue's lifetime `MAX_AGENT_RUNS_PER_ISSUE` budget.**

**Why:** Crashes, retries, and restarts must not let an issue evade its lifetime run limit.

**Limits:** Only a trusted `/orchestrator add-agent-runs N` grants more runs to an issue parked at its lifetime limit;
other budgets have their own rules. The count is never read below the `issue_agent_runs` usage meter, whose every
counted exit was a launch charged first, so a count that is missing or unreadable refunds nothing that meter saw.
Session rotation and retirement touch neither meter. Usage accounting charges, refunds, and parks nothing, and a
settlement asked again never moves the meter past the charges it counts; the identity an exit is accounted under and the
receipts that cover it are in [pinned state](state-machine/labels-and-state.md#pinned-state). A handed change request
that loses its developer session owes a replacement, and the failed resume and the fresh start each spend one run. A
decomposer manifest correction's one launch is charged before it runs like any other launch, owed once at its source's
charge, and accounted once as it returns, and nothing about it -- its answer, a park, or the `agent_run_limit` park its
launch takes -- refunds or grants a run. The record of a replacement owed, the launch owed once and never made again,
what a correction's charge pays beside itself, and how the park refusing it is written are in
[the agent-run circuit](state-machine/labels-and-state.md#the-agent-run-circuit) and
[pinned state](state-machine/labels-and-state.md#pinned-state).

**Specs:** [run budget](state-machine/labels-and-state.md#the-agent-run-circuit),
[charging before launch](security.md#bounded-agent-spend-per-issue-max_agent_runs_per_issue),
[usage receipts](state-machine/labels-and-state.md#pinned-state).

**Checks:** [charging](../tests/workflow/engine/test_run_circuit.py),
[meter floor](../tests/workflow/engine/test_run_ledger.py),
[handed replacement starts](../tests/workflow/stages/validating/test_review_launch_hold.py),
[reserved developer charges](../tests/workflow/stages/implementing/test_launch_identity.py),
[accounting once](../tests/workflow/engine/test_invocation_identity.py),
[correction launches](../tests/workflow/stages/decomposition/test_correction_launch.py),
[correction retries](../tests/workflow/stages/decomposition/test_correction_launch_holds.py),
[corrections counted once](../tests/workflow/stages/decomposition/test_usage.py).

## Maintaining the contracts

Update affected contracts, specifications, implementation, and behavioral tests together. Keep IDs and section titles
stable: links use the full heading anchor, so renaming a title breaks them even when the ID stays the same. Never
reuse retired IDs. Keep each checklist row identical to its section's Rule. Keep each contract section in
Rule / Why / Limits / Specs / Checks order, with one central rule; Limits covers scope, exceptions, and additional
obligations. Protocol details and decision history belong in the linked specifications.

Linked tests are representative checks, not proof of every clause.
[Documentation checks](../tests/repository/test_doc_links.py) validate links, navigation, the required-reading route
from AGENTS.md, the instruction pages' links to [C-03], and the route to the deployment procedure. They also hold this
register's IDs and heading anchors, each checklist row against its section's Rule, and the section order; they do not
verify behavioral claims.

[C-01]: #c-01-durable-workflow-state-and-recovery
[C-02]: #c-02-workflow-labels-and-transitions
[C-03]: #c-03-persisted-and-externally-consumed-formats
[C-04]: #c-04-authentic-state-and-trusted-input
[C-05]: #c-05-writer-claims-and-artifact-maintenance
[C-06]: #c-06-guarded-writes-and-recoverable-effects
[C-07]: #c-07-publication-authority-and-exact-revisions
[C-08]: #c-08-agent-reply-protocols
[C-09]: #c-09-reports-review-subjects-and-verification
[C-10]: #c-10-pauses-and-parks
[C-11]: #c-11-credentials-and-execution-boundaries
[C-12]: #c-12-observation-and-the-audit-recovery-exception
[C-13]: #c-13-module-ownership-and-public-surfaces
[C-14]: #c-14-pinned-session-commands
[C-15]: #c-15-lifetime-agent-run-budget
