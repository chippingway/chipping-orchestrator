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
- **Admission:** reading an authentic pinned comment as current state, which only a supported format earns.
- **Writer claim:** a per-issue exclusive lock under `WORKTREES_DIR`; it only excludes pollers on the same host using
  the same `WORKTREES_DIR`.
- **Host records:** local files under `WORKTREES_DIR` that coordinate pollers or retain recovery state.
- **Current layout:** an issue's branch `orchestrator/<slug>/issue-<n>` and checkout `WORKTREES_DIR/<slug>/issue-<n>`;
  the flat pre-namespacing layout is the same names without `<slug>`.
- **Artifacts:** the branches, checkouts, pull requests, and comments the orchestrator keeps for an issue; artifact
  maintenance is the scheduled pass that reclaims a finished issue's branches and checkouts and keeps its workflow
  records.
- **Base refresh:** the step of each tick that fetches the base branch and brings existing issue checkouts up to date.
- **Pinned command:** the agent command spec -- backend and command-line arguments -- saved in pinned state when a
  role first runs.
- **Rotation and retirement:** ending an agent conversation so that the next run opens a fresh one under the same
  pinned command: rotation when its resume budget runs out, retirement when a run shows it failed.
- **Watermark:** a progress marker in pinned state recording how far a stage has consumed feedback; a stage may read
  newer feedback without moving it.
- **Park:** a recorded wait for human action; its reason determines what action allows work to resume.
- **Hold:** the `paused` or `backlog` control label, or a dependency hold, which stops work without a park.
- **Dependency hold:** an issue on `workflow:blocked`, waiting on its child issues or dependency edges until its release
  to `workflow:ready`.
- **Requirements revision:** a content hash identifying the issue requirements and human guidance handed to an agent.
- **Accounting checkpoint:** the pinned write that records one finished agent run's usage under that run's identity.
- **Settle:** record in pinned state that a report was published, that verification evidence became current, that a
  run's usage was accounted, or that the input a prompt delivered was consumed; a later scan does not read settled input
  as new, though an explicit `/orchestrator continue` retry can still replay its saved batch.
- **Captured completion:** a finished developer run's report, kept in pinned state so that a later tick can settle it
  without asking an agent to write it again.
- **Manifest correction:** the one retry a completed, accounted, read-only initial decomposition run earns when the
  parser refuses its manifest, the decomposition decision its reply ends on, with a concrete error.
- **Evidence:** the verification result an orchestrator comment on the pull request records.
- **Ready ping:** the comment telling a human that a pull request is ready for review and merge.
- **Final docs pass:** the documentation run between approval and `in_review`, which may add a commit to the approved
  pull request.
- **Trajectory:** the optional per-run record of an agent's turns and request usage, kept apart from the analytics
  records.
- **Observation:** a record kept for analytics alone: a trajectory's request usage, a developer's description of its
  task (task snapshot), its scores for a change request's items (finding assessment), a reviewer's verdict and
  findings (review batch), and the diagnostics about them.

## C-01: Durable workflow state and recovery

**Rule: Keep durable workflow state in the issue's workflow label and pinned JSON comment.**

**Why:** Progress stays visible to humans without another authoritative workflow database.

**Limits:** Recovery also uses per-issue worktrees,
[host records](configuration/operations.md#running-more-than-one-poller) under `WORKTREES_DIR`, and the audit-log
read-back in [C-12]. Treat `WORKTREES_DIR` as state and follow its cleanup rules. Which pinned comments are admitted,
and what becomes of one that is not, is in [C-03] and [C-04]. A captured completion and a manifest correction are each
recovered from their own pinned record alone, never from a log or analytics
([pinned state](state-machine/labels-and-state.md#pinned-state)).

**Specs:** [state](architecture.md#design-constraints), [restarts](configuration/operations.md#what-survives-a-restart).

**Checks:** [pinned state](../tests/github/test_pinned_state.py),
[quota recovery](../tests/workflow/stages/implementing/test_quota_retirement_host.py),
[completion captures](../tests/workflow/engine/test_completion_checkpoint.py),
[capture recovery](../tests/workflow/engine/test_completion_recovery.py),
[captured attempts](../tests/workflow/stages/implementing/test_captured_attempts.py),
[captured fixes](../tests/workflow/stages/validating/test_captured_fixes.py),
[correction recovery](../tests/workflow/stages/decomposition/test_correction_recovery.py),
[recovered corrections](../tests/workflow/stages/decomposition/test_correction_recovery_ticks.py).

## C-02: Workflow labels and transitions

**Rule: Orchestrator relabels leave at most one current workflow label and preserve repository labels.**

**Why:** Routing stays predictable without erasing repository metadata.

**Limits:** A workflow label is a current `WorkflowLabel` member's exact canonical string, and a control label a
`ControlLabel` one ([labels](state-machine/labels-and-state.md#obsolete-bare-labels)). Every other name is repository
metadata, an obsolete bare spelling such as `ready` or `fixing` included: it selects no stage, authorizes no artifact
ownership, and survives every relabel. Human edits can leave multiple workflow labels; readers tolerate them. So can a
crash inside the move to `workflow:ready` that releasing a dependency hold or a blocked parent's return makes; the
issue's next relabel removes the extra one. Moves exempt from the check on allowed transitions are listed in the label
specification.

**Specs:** [labels](state-machine/labels-and-state.md#workflow-labels),
[transition checks](state-machine/labels-and-state.md#typed-states-and-the-transition-guard),
[obsolete labels](state-machine/labels-and-state.md#obsolete-bare-labels).

**Checks:** [label writes](../tests/github/test_workflow_label_write.py),
[transition checks](../tests/workflow/test_state_guards.py), [resolution](../tests/workflow/test_label_namespace.py).

## C-03: Persisted and externally consumed formats

**Rule: Change current formats and public names only deliberately; never treat unsupported input as current.**

**Why:** Live issues and external consumers depend on the formats the current release writes, and unsupported input
taken as current could start work or license an irreversible effect.

**Limits:** Current formats include pinned-state keys with explicit integer `schema_version: 1`, workflow labels,
comment markers, watermarks, event and analytics records, branch and ref names, host records, agent command specs,
logger names, and the public names [C-13] covers. An internal refactor changes none of them; a deliberate change updates
its contracts, specifications, and tests.

The 1.0 release preparation supports current formats only, promising earlier state no conversion or continuity. Cleanup
that removes a historical format, alias, or call signature needs no compatibility reader, migration, or final 0.x
release, and obliges no reader to accept an earlier format nor a function an obsolete alias; this sets no policy for
later releases. Historical forms the runtime still reads stay documented until their owners remove them.

Unsupported input -- a pinned comment not at version 1, a record no current writer would write, the flat pre-namespacing
layout -- is never fresh work, current evidence ([C-09]), an absence, or authorization to publish or delete, and
refusing it grants no permission to discard it
([admission](state-machine/labels-and-state.md#per-tick-flow-workflowengineticktick)). An analytics or trajectory field
its producer did not write is unknown, never zero. Optional fields the current format defines, and current transactions
a crash or lost write interrupted, stay current.

**Specs:** [pinned state](state-machine/labels-and-state.md#pinned-state),
[tick admission](state-machine/labels-and-state.md#per-tick-flow-workflowengineticktick),
[refresh admission](state-machine/labels-and-state.md#base-refresh),
[branch refusal](state-machine/labels-and-state.md#branch-refusal),
[host records](configuration/operations.md#running-more-than-one-poller),
[command specs](workflow/command-specs.md#spec-format),
[unknown fields](observability.md#read-model-orchestratorobservabilityanalyticsquery),
[deployment without migration](configuration/operations.md#deploying-without-migration).

**Checks:** [pinned state](../tests/github/test_pinned_state.py), [events](../tests/github/test_events.py),
[tick admission](../tests/workflow/engine/test_dispatch_record_admission.py),
[refresh admission](../tests/workflow/engine/test_base_refresh.py),
[artifact admission](../tests/git/worktrees/test_maintenance_admission.py),
[branch resolution](../tests/git/worktrees/test_resolution.py),
[completion records](../tests/workflow/engine/test_completion_records.py),
[run costs](../tests/observability/analytics/query/test_agent_exit_reads.py).

## C-04: Authentic state and trusted input

**Rule: Authenticate pinned state separately from the allowlist that controls issue and comment input.**

**Why:** A trusted author cannot make forged state authentic, and authentic state cannot make untrusted input safe.

**Limits:** Authentic state requires both bot authorship and whole-comment marker verification before the admission
[C-03] describes, and with no known bot account nothing is authentic. Authentication alone does not authorize
publication or cleanup; those also require
[current evidence](security.md#what-a-trusted-pinned-record-still-cannot-license).

**Specs:** [authentication](security.md#pinned-state-authentication),
[author trust](security.md#comment-trust-boundary-allowed_issue_authors).

**Checks:** [state](../tests/github/test_pinned_state.py), [startup refusal](../tests/cli/test_composition.py),
[fuzzed admission](../tests/repository/test_fuzz_targets.py) (its Atheris run by hand).

## C-05: Writer claims and artifact maintenance

**Rule: Run pollers on one host with the same explicit `WORKTREES_DIR`; hold claims from first read to last write.**

**Why:** The claim excludes a second orchestrator writer, so code under it can rely on its own writes as checkpoints.

**Limits:** Do not add code that adopts, reconciles, or repairs a second orchestrator writer's changes during a claim.
The default `WORKTREES_DIR` follows the first configured repository, so pollers with different repository lists can
resolve different roots. Artifact maintenance needs [exclusive access to that host's
worktrees](architecture.md#process-model), and its other checks stay required beside the claim. Handle crashes, external
changes, and records written before acquiring the claim; [C-06] covers lost or refused writes, and a comment with no
room left is handled as the [design constraints](architecture.md#design-constraints) require. Artifact ownership is
exact repository and issue attribution under the current layout, and an `orchestrator/` prefix, a flat name, or an
authentic pin alone is no ownership evidence ([artifact ownership](security.md#scheduled-artifact-reclamation)). Close
handling, a parent's writes to its children, the base refresh, and artifact maintenance each admit the record they act
on from a read under the claim they hold through that effect, never from an earlier poll or scan, and an issue whose
claim is refused is left untouched. A captured completion holds its checkout out of the base refresh and grants no
checkout adoption, reset, or deletion.

**Specs:** [ownership](architecture.md#design-constraints), [claims](architecture.md#process-model),
[artifact ownership](security.md#scheduled-artifact-reclamation),
[poller setup](configuration/operations.md#running-more-than-one-poller),
[root moves](configuration/operations.md#moving-the-host-records),
[parent and child writes](state-machine/labels-and-state.md#per-tick-flow-workflowengineticktick).

**Checks:** [tick claims](../tests/workflow/engine/test_dispatch_writer_claims.py),
[claimed admission](../tests/workflow/engine/test_dispatch_record_admission.py),
[refresh claims](../tests/workflow/engine/test_base_refresh_contention.py),
[maintenance claims](../tests/git/worktrees/test_maintenance_guards.py),
[branch attribution](../tests/git/worktrees/test_artifact_attribution.py),
[flat-layout preservation](../tests/git/worktrees/test_maintenance_pass.py),
[host exclusion](../tests/runtime/test_exclusion.py),
[claimed release](../tests/workflow/stages/decomposition/test_claimed_release.py).

## C-06: Guarded writes and recoverable effects

**Rule: Treat unconfirmed writes as unknown; read back what landed before retrying publication.**

**Why:** An unconfirmed write proves neither success nor absence of an effect.

**Limits:** Recovery rechecks prerequisites. An unreadable record or artifact does not prove the write failed, and an
incomplete one proves nothing landed: recovery finishes a current transaction from its whole record and refuses one
missing any of it. A refused or unconfirmed write stops the steps that depend on it; a later tick reads state afresh.
Every pinned-state write checks admission, and an edit never creates a comment in place of the one it meant to edit
([pinned state](state-machine/labels-and-state.md#pinned-state)). An accounting checkpoint, a captured completion's
writes, and a manifest correction's writes each read their record back first, so one left unconfirmed licenses nothing
that depends on it until a read-back says what landed. Writer exclusion comes from [C-05].

**Specs:** [pinned writes](state-machine/labels-and-state.md#pinned-state),
[publication evidence](security.md#what-a-trusted-pinned-record-still-cannot-license),
[base-rebase recovery](architecture.md#push-path-gitbranch_transport_push_branch),
[rebase finish](state-machine/delivery-stages.md#the-base-rewrite-finalization-contract),
[ready-ping publication](state-machine/delivery-stages.md#the-ready-ping-publication-contract),
[ready stage](state-machine/delivery-stages.md#_handle_ready-label-workflowready--workflowimplementing),
[capture recovery](state-machine/delivery-stages.md#the-captured-completion-recovery-every-dispatch),
[oversized-change splits](state-machine/labels-and-state.md#the-late-run).

**Checks:** [checked pinned writes](../tests/workflow/engine/test_pinned_commit.py),
[pinned edits](../tests/github/test_pinned_state_edits.py),
[accounting checkpoints](../tests/workflow/engine/test_usage_checkpoint.py),
[captured report transfers](../tests/workflow/engine/test_completion_handoff.py),
[rebase recovery writes](../tests/workflow/auto_rebase/test_persistence.py),
[rebase finish writes](../tests/workflow/engine/test_rewrite_finish_writes.py),
[ready-ping recovery](../tests/workflow/stages/in_review/test_ready_ping_recovery.py),
[unconfirmed corrections](../tests/workflow/stages/decomposition/test_correction_recovery_ticks.py).

## C-07: Publication authority and exact revisions

**Rule: Agents never push; the orchestrator never merges PRs and checks the commit and remote head before pushing.**

**Why:** Humans decide which PRs merge. Checking the inspected commit and expected remote branch head protects
intervening work.

**Limits:** Human maintainers may push; their changes to the remote branch are external changes the orchestrator must
handle. The publication protocol defines the commit and remote branch head checks and commit-selection fallbacks. The
orchestrator publishes only to the issue's current-layout branch, resolved afresh, and substitutes no newly derived
branch for a recorded one. Each push, each rewrite or discard of what a checkout stands on, and each pull request
opened, edited, or adopted waits until that checkout is proven the issue's own again ([branch
refusal](state-machine/labels-and-state.md#branch-refusal)). A captured completion publishes nothing of its own. Work
pinned state records as unreported -- commits a run made that no report describes -- is not pushed onto an open pull
request until a report written over the branch describes it, except by the three pushes [the push
specification](state-machine/delivery-stages.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr)
lists as exempt. Credential filtering does not enforce push authority; see [C-11].

**Specs:** [pushes](architecture.md#push-path-gitbranch_transport_push_branch),
[human merges](state-machine/delivery-stages.md#_handle_in_review-label-in_review),
[branch refusal](state-machine/labels-and-state.md#branch-refusal),
[held work](state-machine/delivery-stages.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr).

**Checks:** [push checks](../tests/git/test_push.py),
[rewrite publication](../tests/workflow/engine/test_rewrite_publication.py),
[human merges](../tests/workflow/stages/in_review/test_routing.py),
[refused publication](../tests/workflow/stages/implementing/test_pr_reuse.py),
[refused refresh](../tests/workflow/engine/test_base_refresh_branch_refusal.py),
[switched checkout push](../tests/workflow/stages/implementing/test_publication_checkout.py),
[unreported timeout commit](../tests/workflow/stages/validating/test_report_hold.py),
[captured source](../tests/workflow/stages/implementing/test_captured_source.py).

## C-08: Agent reply protocols

**Rule: Update reply parsers when prompts change the reply format.**

**Why:** Replies must mean what the prompt requested.

**Limits:** Malformed replies follow the role's policy for retries or human guidance. An initial decomposer's manifest
the parser refuses with a concrete error, from a completed, accounted, read-only run, earns one manifest correction,
whose answer the same parser reads and which earns none of its own; no dependency list is inferred from a child's prose
([manifest corrections](workflow/roles.md#session-lifecycles)). The reserved `ANALYTICS:` lines of a developer reply are
withheld from its public text, a reply nothing is withheld from is read, published, quoted, acknowledged, and settled
exactly as before, and a malformed line, or a finding-assessments line no prompt requested, is a diagnostic that changes
nothing else ([developer report
contract](workflow/conversations.md#the-developer-report-contract-in-developer-prompts)). Session identity is covered by
[C-14].

**Specs:** [reviewer replies](state-machine/delivery-stages.md#_handle_validating-label-workflowvalidating),
[developer report contract](workflow/conversations.md#the-developer-report-contract-in-developer-prompts),
[manifest corrections](workflow/roles.md#session-lifecycles),
[child dependencies](state-machine/delivery-stages.md#_handle_decomposing-label-workflowdecomposing).

**Checks:** [report prompts](../tests/workflow/engine/test_prompts_developer_report.py),
[withheld reply lines](../tests/workflow/engine/test_developer_reply.py),
[public replies and their observations](../tests/workflow/stages/implementing/test_reply_attachments.py),
[manifest contract](../tests/workflow/stages/decomposition/test_manifest.py),
[correction eligibility](../tests/workflow/stages/decomposition/test_correction_eligibility.py),
[manifest corrections](../tests/workflow/stages/decomposition/test_correction_road.py),
[fuzzed manifests](../tests/repository/test_fuzz_targets.py) (its Atheris run by hand),
[finding assessment requests](../tests/workflow/stages/validating/test_finding_assessments.py).

## C-09: Reports, review subjects, and verification

**Rule: Bind approval to one PR head, requirements revision, and developer report backed by passing verification.**

**Why:** Changed requirements or reports invalidate approval even on an unchanged head.

**Limits:** Evidence and approval may carry across a rewrite only when the verification protocol proves they apply to
the new revision. An approval stands only on its own records read whole, and the ready ping announces one only over
current passing evidence, or a final docs pass's recorded completion, proved whole at the ping
([readiness](state-machine/delivery-stages.md#the-readiness-proof-at-the-ping)). Evidence is what an artifact comment of
ours carries in its hidden payload, the whole body re-rendering exactly in the current format; the commands a comment
shows count for nothing, and one without the payload binds no approval and settles no transaction. A developer report,
captured or not, names the requirements revision its launch handed over, or, for an `/orchestrator continue` retry,
which hands none, the one pinned state records, even where a fresh retry was handed an edited issue; it never names an
edit the run did not see. The final docs pass records the final head and its verification status apart from the
approval, which it leaves unchanged, and documentation alone triggers no fresh review, developer report, or review
round.

**Specs:** [reports](workflow/conversations.md#the-developer-report-lifecycle),
[verification](workflow/conversations.md#the-reviewer-verification-contract),
[evidence](security.md#what-a-trusted-pinned-record-still-cannot-license),
[carried evidence](state-machine/delivery-stages.md#the-verification-evidence-transaction-every-dispatch),
[readiness](state-machine/delivery-stages.md#the-readiness-proof-at-the-ping),
[final docs pass](state-machine/delivery-stages.md#_handle_documenting-label-workflowdocumenting),
[final-documentation records](state-machine/labels-and-state.md#pinned-state).

**Checks:** [subjects](../tests/workflow/engine/test_review_subjects.py),
[unrecorded approvals](../tests/workflow/stages/in_review/test_routing.py),
[verification](../tests/workflow/engine/test_verification_current.py),
[verification artifacts](../tests/github/test_verification_artifacts.py),
[readiness](../tests/workflow/stages/in_review/test_readiness_proof.py),
[final documentation](../tests/workflow/engine/test_final_docs_proof.py),
[final-head runs](../tests/workflow/stages/documenting/test_final_verification.py),
[recorded attempt revisions](../tests/workflow/stages/implementing/test_captured_attempts.py).

## C-10: Pauses and parks

**Rule: Honor `paused`/`backlog`, each dependency hold, and each park's recorded reason for waiting for a human.**

**Why:** Resuming work requires the action that answers the specific hold or park.

**Limits:** A hold does not undo earlier writes or commits. A dependency hold is an issue on `workflow:blocked`, and
only its parent's release, once the recorded prerequisites permit it, answers it; an edit made meanwhile is compared
when that release enters `workflow:ready`, before anything implements it, and the hold stops no dependency progress
([dependency holds](state-machine/delivery-stages.md#_handle_blocked-label-workflowblocked)). Neither an edit nor a
finished prerequisite lifts or works past `paused`/`backlog`. A hold a finished agent run meets permits that run's usage
accounting alone, beside the retirement a spent account quota owes and the capture of its report where its stage
captures one; nothing else of the run is written or made. A captured completion waits through each of those holds,
releasing or clearing none and moving no requirements revision ([held
captures](state-machine/delivery-stages.md#the-captured-completion-recovery-every-dispatch)). A trusted reply to an
initial decomposition parked for an ordinary reply is that park's answer and resumes the pinned decomposer session,
while a changed title, body, or already-read comment re-decomposes. A manifest correction's launch and its answer are
held to the session, command, and requirements revision pinned when it was granted, and to the issue read afresh, and
one left unanswered is never launched again. Lifetime agent-run charges are covered by [C-15].

**Specs:** [controls](state-machine/labels-and-state.md#workflow-labels),
[waiting for human action](state-machine.md#per-tick-flow-workflowengineticktick),
[dependency holds](state-machine/delivery-stages.md#_handle_blocked-label-workflowblocked),
[deferred edits](state-machine/delivery-stages.md#user-content-drift-detection),
[retry budget](state-machine/labels-and-state.md#the-retry-budget),
[held accounting](state-machine/labels-and-state.md#pinned-state),
[held captures](state-machine/delivery-stages.md#the-captured-completion-recovery-every-dispatch),
[decomposition parks](state-machine/delivery-stages.md#_handle_decomposing-label-workflowdecomposing).

**Checks:** [live holds](../tests/workflow/engine/test_guards_paused.py),
[held accounting](../tests/workflow/engine/test_exit_accounting.py),
[held developer runs](../tests/workflow/stages/implementing/test_paused.py),
[dependency holds](../tests/workflow/stages/decomposition/test_blocked_deferral.py),
[decomposition replies](../tests/workflow/stages/decomposition/test_resume.py),
[review parks](../tests/workflow/stages/in_review/test_parked.py),
[held captures](../tests/workflow/engine/test_completion_holds.py),
[held correction launches](../tests/workflow/stages/decomposition/test_correction_launch_holds.py).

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
[resolution](../tests/config/test_credentials.py), [push credentials](../tests/git/test_credentials.py),
[push credential refusals](../tests/git/test_transport_refusals.py),
[container containment](../tests/repository/test_deployment_containment.py) (run by hand),
[deployment credentials](../tests/repository/test_deployment_credentials.py),
[container start checks](../tests/repository/test_polling_start_checks.py),
[deployment lifecycle](../tests/repository/test_deployment_lifecycle.py) (run by hand).

## C-12: Observation and the audit recovery exception

**Rule: Keep logs and analytics out of decisions; read the audit log only to avoid recording a base rebase twice.**

**Why:** Logs and analytics must not become a second workflow database.

**Limits:** Finishing a rebase onto the updated base branch reads the configured audit log and its rotated copies to
avoid a duplicate `base_rebased` event. The per-issue usage counters are the accounting checkpoint's alone: an exit no
usable checkpoint landed is not counted, and nothing reconstructs it from analytics or the audit log.

An observation decides nothing: no usage total, accounting, captured completion, settlement, or workflow decision reads
one, and recording one that fails, or is switched off, costs the run, its report, and its verdict nothing. The one
exception is a Codex run's cost estimate, which prices each request its collected request usage measures where those are
every request the run's own usage record sums; that usage is collected whether trajectories are recorded or not, so the
run's cost is the same either way ([request usage](observability/usage.md#request-usage-observations)).

**Specs:** [audit recovery](observability/event-streams.md#audit-event-log-event_log_path),
[usage counters](observability/usage.md#usage-parser),
[request usage](observability/usage.md#request-usage-observations),
[request collection](observability/trajectories.md#trajectory-sink-trajectory_log_path),
[task snapshot records](observability/event-streams.md#task-snapshot-records),
[review batch records](observability/event-streams.md#review-batch-records),
[finding assessment records](observability/event-streams.md#finding-assessment-records),
[review scores](observability/analytics-database.md#review-usefulness-read).

**Checks:** [rebase events](../tests/workflow/engine/test_rewrite_finish_event_stream.py),
[rotation](../tests/github/test_event_log.py),
[request isolation](../tests/workflow/engine/test_usage_trajectory.py),
[one Codex cost either way](../tests/workflow/engine/test_usage_codex_request_pricing.py),
[observation failures](../tests/observability/analytics/observations/test_failures.py),
[settlement beside an observation](../tests/workflow/stages/implementing/test_reply_attachments.py),
[live review observation](../tests/workflow/stages/validating/test_review_observations.py),
[review scores kept out of decisions](../tests/repository/test_layering.py).

## C-13: Module ownership and public surfaces

**Rule: Import shared helpers from the module that defines them; read settings through `orchestrator.config`.**

**Why:** Importing from one module keeps test patches and runtime calls on the same implementation.

**Limits:** Declared public exports are the supported entry points, changed only as [C-03] allows; importing workflow
labels must still leave the workflow engine unloaded. Where an owner defines the typed request or context an entry is
driven by -- an agent run's options, a scheduler submission, a developer resume, a coordinated developer run, a finished
developer fix, a route of the base refresh -- callers build that record and the entry takes it as its one signature,
with no keyword form or attribute beside it, so a test patching the owner and a caller reaching it meet the same
parameters.

**Specs:** [ownership](architecture.md#top-level-layout),
[development conventions](../.agents/skills/develop/SKILL.md#workflow-owners-and-stage-modules).

**Checks:** [imports](../tests/workflow/test_imports.py), [exports](../tests/repository/test_package_exports.py),
[owner patching](../tests/agents/test_owner_patching.py), [agent surface](../tests/agents/test_imports.py),
[submissions](../tests/scheduler/test_submission.py).

## C-14: Pinned session commands

**Rule: Resume sessions with their pinned command's original backend and arguments.**

**Why:** A configuration change must not retarget an existing conversation or discard its model and reasoning settings.

**Limits:** Reviewers start fresh with current configuration. A plain `codex` or `claude` is a current command spec,
kept as pinned with no arguments. Resumes, rotation, failure retirement, and a failed developer conversation's
replacement keep the pinned command, and a recovered captured completion pins the command its run ran under. A manifest
correction resumes the session its rejected run saved under the command pinned beside it, whatever `DECOMPOSE_AGENT`
says now; one whose pinned command or saved session cannot be resumed earns no correction ([correction
resumes](state-machine/labels-and-state.md#pinned-state)). Only the developer's pinned command and session lock a
developer session; no other pinned field is resumed, converted, or cleared as one.

**Specs:** [session commands](workflow/command-specs.md#in-flight-session-lock),
[plain backends](workflow/command-specs.md#plain-backend-specs),
[correction resumes](state-machine/labels-and-state.md#pinned-state).

**Checks:** [session pins](../tests/workflow/stages/implementing/test_full_spec_dev.py),
[session reads](../tests/workflow/stages/implementing/test_full_spec_reader.py),
[every role's pinned command](../tests/workflow/engine/test_locked_session.py),
[retirements](../tests/workflow/stages/implementing/test_rotation.py),
[decomposer resumes](../tests/workflow/stages/decomposition/test_full_spec.py),
[correction resumes](../tests/workflow/stages/decomposition/test_correction_eligibility.py),
[fresh reviewers](../tests/workflow/stages/implementing/test_full_spec_reviewer.py).

## C-15: Lifetime agent-run budget

**Rule: Never refund charges against an issue's lifetime `MAX_AGENT_RUNS_PER_ISSUE` budget.**

**Why:** Crashes, retries, and restarts must not let an issue evade its lifetime run limit.

**Limits:** Only a grant from a trusted author adds runs to an issue parked at its lifetime limit; other budgets have
their own rules. The run count is never read below the usage counter of accounted runs, whose every counted exit was a
launch charged first, so a count that is missing or unreadable refunds nothing that counter saw. Session rotation and
retirement touch neither. Usage accounting charges, refunds, and parks nothing, and a settlement asked again never moves
the usage counter past the charges it counts. A change request whose developer session is lost owes a replacement
session, and the failed resume and the fresh start each spend one run. A manifest correction's one launch is charged
before it runs like any other launch, and nothing about it refunds or grants a run ([lifetime run
accounting](state-machine/labels-and-state.md#the-agent-run-circuit)).

**Specs:** [run budget](state-machine/labels-and-state.md#the-agent-run-circuit),
[charging before launch](security.md#bounded-agent-spend-per-issue-max_agent_runs_per_issue),
[usage accounting](state-machine/labels-and-state.md#pinned-state).

**Checks:** [charging](../tests/workflow/engine/test_run_circuit.py),
[usage counter floor](../tests/workflow/engine/test_run_ledger.py),
[replacement starts](../tests/workflow/stages/validating/test_review_launch_hold.py),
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

A Limits says what its rule covers, what it excepts, and what else must hold beside it: not the steps of a protocol,
the fields of a record, the stages a feature passes through, the spelling of a line, or a private name. A feature the
contract constrains gets at most one sentence and one link there, and a fact shared by several contracts is stated in
one and linked from the others. Each Limits stays within 200 words, counting link text and not link targets; each
Specs and each Checks lists at most 8 links, no two in one list share a label, and no test file appears twice in one
Checks. A contract at a cap moves detail to its specification instead of raising the cap.

Checks lists the tests that fail when the rule itself is broken; they are representative, not proof of every clause.
One noted *run by hand* is run by no workflow, so a green CI run says nothing about it;
[checks run by hand](development.md#checks-run-by-hand) says how to run it. The note is plain text beside the link,
since a link of its own would count toward the cap.

[Documentation checks](../tests/repository/test_doc_links.py) validate links, navigation, the required-reading route
from AGENTS.md, the instruction pages' links to [C-03], and the route to the deployment procedure. They also hold this
register's IDs and heading anchors, each checklist row against its section's Rule, the section order, and these caps, a
Checks file counting as repeated only when both links write the same target; they do not verify behavioral claims.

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
