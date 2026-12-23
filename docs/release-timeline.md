# chipping-orchestrator release timeline

Source material for a public timeline of `chipping-orchestrator`: all **19 published releases**, from `v0.17.0` back to
`v0.1.0`, with links to the [GitHub release history][releases] and tagged changes. Releases run newest first. The table
gives each milestone a date, version, and suggested title; the lists below supply its functionality, upgrade guidance,
and supporting sources.

Dates are GitHub release publication dates in **UTC**, rather than commit or tag dates. Each entry describes what
shipped at its tag. Historical names and controls are retained where they explain a release; use the
[documentation index](README.md) for current operation and configuration.

## Timeline milestones

| Published date | Release | Suggested timeline title |
|---|---|---|
| 2026-12-23 | [v0.17.0](#v0170) | Container deployments, context tracking, and per-request Codex pricing |
| 2026-12-11 | [v0.16.0](#v0160) | Issue-scoped reviews, review usefulness records, and per-request usage |
| 2026-11-10 | [v0.15.0](#v0150) | Recoverable agent completions and explicit usage evidence |
| 2026-10-22 | [v0.14.0](#v0140) | Guided service setup and recoverable verification |
| 2026-10-06 | [v0.13.0](#v0130) | Developer reports, verification evidence, and Poetry packaging |
| 2026-09-15 | [v0.12.0](#v0120) | Human size approval, lifetime budgets, and artifact cleanup |
| 2026-08-31 | [v0.11.1](#v0111) | Cumulative PR limits and the chipping-orchestrator name |
| 2026-08-26 | [v0.11.0](#v0110) | Size-gated publication and reusable implementation splits |
| 2026-08-20 | [v0.10.1](#v0101) | Visible automatic recovery and stranded-fix publication |
| 2026-08-19 | [v0.10.0](#v0100) | Architecture discussions and skill provenance |
| 2026-08-10 | [v0.9.0](#v090) | Installable CLI and canonical package entrypoints |
| 2026-07-23 | [v0.8.0](#v080) | Session adoption analytics and a modular runtime |
| 2026-07-09 | [v0.7.0](#v070) | Trusted conversations, pause controls, and issue usage |
| 2026-06-30 | [v0.6.0](#v060) | Agent trajectories and skill telemetry |
| 2026-06-23 | [v0.5.0](#v050) | Repository context and resilient agent sessions |
| 2026-06-09 | [v0.4.0](#v040) | Faster analytics and guarded workflow transitions |
| 2026-06-03 | [v0.3.0](#v030) | Analytics dashboard and scheduled issue processing |
| 2026-05-26 | [v0.2.0](#v020) | Documentation, Q&A, verification, and parallel work |
| 2026-05-19 | [v0.1.0](#v010) | GitHub issues become reviewed pull requests |

## v0.17.0

Published **2026-12-23**. See the [release notes][v0.17.0] and [tagged changes][changes-0.17.0].

**Added functionality**

- Two [Linux container images](configuration.md#container-images) built from a checkout. The `runtime` target
  installs the package and its locked runtime dependencies. The default `agent` target adds Git, ripgrep, Codex
  0.177.4, Claude Code 2.1.348, and Antigravity 1.5.31. Both run as a non-root user with the host owner's IDs.
  A setup shell lets operators sign in once. A named home volume keeps those sign-ins and conversation histories
  across container replacements.
- A Compose service for polling. Each deployment specifies its repositories, worktree root, logs, trusted authors,
  and verification commands. `docker/deployment.sh up` checks the settings, paths, and credentials before polling.
  The service runs with a read-only root, resource limits, and its own network bridge. The deployment includes
  an example outbound firewall policy and probes for checking which destinations the container can reach.
- A [runbook for moving repositories](configuration/operations.md#moving-a-repository-between-roots) between
  worktree roots on the host or in containers. `docker/deployment.sh transfer-records` backs up both roots' records
  for the selected repository and journals the transfer of writer claims and quota retirements. The runbook
  covers preserving worktrees, uncommitted changes, and conversations separately.
- A [scheduled analytics sync](observability/analytics-database.md#scheduled-sync-in-a-container) that runs once
  per cron invocation in a separate `runtime` container. `docker/analytics-sync.sh` prevents overlapping runs.
  The container reads the external logs and a database password file and joins the existing database's network.
  It needs no project checkout, agent sign-in, or GitHub token.
- Context tracking in opt-in trajectories. Each request's `context_change` compares its input with the preceding
  request on the same thread or subagent branch. The first request sets the baseline. A change of model leaves
  the difference unknown. The lead thread's `context` summary survives even when the record omits individual
  samples for space.
- A **Context compactions** section in the analytics dashboard. With trajectory logging enabled, `agent_exit`
  records observed Codex and Claude compactions and their coverage. The dashboard totals the entire filtered
  selection, marks partial counts as lower bounds, and distinguishes a measured zero from missing data.
  Antigravity reports no compaction markers.

**Improvements and changes**

- A Codex review stopped by the provider's cybersecurity filter parks under `reviewer_cyber_policy`. This stops
  automatic retries on every poll and keeps the review round, pull request, and worktree intact. A trusted
  `/orchestrator continue` posted after the notice authorizes one fresh reviewer. That reviewer receives any
  accompanying guidance. A second stop needs a new command.
- Codex estimates apply the long-context rate to each request over 272,000 input tokens on tiered models.
  For example, two requests of 200,000 and 201,000 tokens both use the base rate when the native session log
  accounts for the full 401,000 tokens and all other usage counters agree. If the requests cannot be reconciled
  with the CLI total, a run over the threshold still has an unknown tier.
- When only the cache-write count or lifetime is missing and cache reads are known, the Codex estimate supplies
  a lower bound. The dashboard, trajectory viewer, and issue totals show that amount as a subtotal. The run keeps
  its unpriced reason, `incomplete` status, and null `cost_usd`.
- The [price catalogue](observability/usage.md#usage-parser) adds GPT-6.2 Astra and Sol, GPT-6.3 Astra, Claude
  Fable 5.2, Opus 5.6, Sonnet 5.6, Gemini 4 Carbon, Neon, Hydrogen, and Gemini Helium. It corrects GPT-5.6 Sol's
  rates and ends Gemini 4 Argon's rates on 2026-12-14. Existing records and issue totals keep their original values.
- The sync CLI works without `REPOS` or local clones when given both `--log-path` and `--db-url`, or the equivalent
  `ANALYTICS_LOG_PATH` and `ANALYTICS_DB_URL` settings.

**Upgrade notes from v0.16.0**

- **Existing pollers.** Pinned state stays at `schema_version: 1`. v0.17.0 accepts v0.16.0 records, and host
  polling remains supported with the same command and defaults. Stop the pollers, follow the
  [package upgrade procedure](configuration.md#package-installation-upgrades-and-rollback), run `check`, and
  restart deliberately. Running v0.16.0 against state written by v0.17.0 remains unsupported. Earlier installations
  should also check the [v0.16.0 upgrade notes](#v0160).
- **Analytics database.** The new Compose file requires an absolute `POSTGRES_DATA_DIR` in the database settings.
  A running container keeps its existing mounts. Only the operator moves the database and logs. To move from
  `analytics-db/data/`, follow the [storage runbook](configuration/external-storage.md#migrating-an-existing-deployment)
  to stop writers, back up, restore to a separate directory, and verify the copy before recreating the service.
  Reserve `POSTGRES_INITIALIZE_NEW_DATABASE=yes` for the first start of a new database. The schema and rollup
  stay unchanged.
  The sync stores `compaction_count` and `compaction_coverage` in `analytics_events.extras`. Older rows have no
  count and are never backfilled.
- **Logs.** Set `LOG_DIR` outside the checkout and project mounts. Update explicit sink paths, rotation rules,
  and scheduled jobs separately. Keep every rotated audit log beside the active log for rebase recovery.
  Trajectories remain off by default. If enabled, allow for larger files. The per-record limit rose from 200,000
  to 1,000,000 characters to retain more of long reviews.
- **Codex session logs.** Even with trajectories disabled, the poller observes Codex launches and reads the
  matching native session log under the launch's `CODEX_HOME` for pricing. A missing or unreadable log leaves the
  estimator with the CLI totals. The poller writes no trajectory or compaction count while the sink is off.
- **Optional container deployment.** Before mounting this checkout, confirm that the database, backups, logs,
  and retired copies are outside the mounted tree. Install and test the host firewall policy. Follow the
  [cutover runbook](configuration/operations.md#cutting-a-repository-over) to keep one poller per repository
  and the same GitHub account for pinned comments. Stop every poller using either root before transferring
  records. Supply GitHub tokens through read-only files or the launching shell.
  To upgrade an image, rebuild it and recreate the container, retaining the previous image for rollback.
- **Source installations.** Run `env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync` with the optional groups you use.
  The lock updates Streamlit to `1.68.0` and wemake-python-styleguide to `1.9.0`. Runtime dependencies are unchanged.

## v0.16.0

Published **2026-12-11**. Sources: [release notes][v0.16.0] and [tagged changes][changes-0.16.0].

**Added functionality**

- Review verdicts tied to the issue's stated scope. A reviewer requests changes only for what blocks the issue: an
  unmet requirement, a broken constraint, behavior the change breaks, a missing test for requested behavior, change
  the issue did not ask for, or anything the repository's review instructions reject. Everything else goes under a
  `Follow-ups:` heading that never changes the verdict, so a review with nothing but follow-ups approves. An item that
  cannot be closed without behavior the issue did not ask for opens with `Needs a human decision:` and prescribes no
  code.
- A stated way for a developer to decline a review item. A fix round reads each numbered item against the issue, makes
  the smallest change that closes it, narrows a comment, document, or report that claims more than the code does, and
  changes nothing for follow-ups. An item that needs a human decision, asks for unrequested behavior, or cannot be
  closed within the issue's constraints is left unfixed and ends the run on a question that parks the issue.
- Task snapshots. Implementing prompts ask the developer for one or two sentences describing the task on an
  `ANALYTICS: task-snapshot v1` line above the report outcome. The workflow keeps that line out of the published
  report, its digest, and operator notices, records it in the analytics log beside the requirements revision the
  conversation was handed, and shows reviewers the report's task reference, `<repo>#<issue>@<revision>`.
- Review findings and developer usefulness scores in the analytics log. Each live reviewer verdict records one
  `review_batch` and a `review_finding` per numbered item, named by the digest in the feedback post's receipt; an
  approval records an explicitly empty batch. A developer handed a change request scores each item from 1 to 5 under
  rubric version 1 on an `ANALYTICS: finding-assessments v1` line, stored as `finding_assessment` records. A missing,
  malformed, duplicate, or misplaced line becomes a diagnostic and changes nothing about how the report is handled.
- A review usefulness read, `get_review_usefulness`, over the synced analytics events: each review with its findings,
  responses, and task snapshots, score distributions by rubric version with delivered, scored, and unscored counts,
  collection gaps, and every named agent run counted once. It uses the existing schema, no dashboard page draws it,
  and no workflow decision reads it.
- Per-request usage on trajectory records. With `TRAJECTORY_LOG_PATH` enabled, each record carries a `request_usage`
  breakdown of samples, boundary markers, aggregate checkpoints, and coverage: Antigravity's from completed
  usage-bearing steps, Claude's from settled API messages and subagent hand-backs, and Codex's from the invocation's
  own lines of its native session log under `CODEX_HOME`. A counter no sample observed stays unknown, partial coverage
  never reads as the whole run, and a stream the usage parser refuses keeps the requests collected past the refusal.
- The exact agent process on `agent_exit` and trajectory records as `invocation`: repository, issue, pinned comment,
  cycle, charge ordinal, and nonce. The recent-runs read and the trajectory viewer take it back, and the review,
  finding, and score records name the same identity as their source.
- Recorded reasons for unpriced runs. The estimator states every reason that applies from a closed vocabulary, such as
  a missing model price, an indeterminate request tier, or a missing cache-write count or lifetime, each beside its
  model, on `agent_exit` and trajectory `run_usage`. The analytics dashboard names them on each listed run and counts
  a selection's unpriced runs by model and reason.

**Improvements and changes**

- Work the pinned comment records as unreported is never pushed through the shared publication seam onto an open pull
  request. The seam holds every caller before anything is measured, pushed, or charged, so neither a quiet retry nor a
  relabel publishes those commits or spends a review round until a report written over the branch retires the flag.
- A reviewer-requested fix that left a commit and no report parks for that report. When the recovery's branch reading
  finds a commit the pull request has not got, the handed change request is retired only in the write that records
  the report the commit owes and parks the issue under `report_undeliverable`, with nothing pushed and no developer
  launched.
- Each developer prompt and its requirements fingerprint come from one frozen reading of the issue title, body, and
  comments. An edit made during a run cannot change the revision recorded for that attempt, a continuation keeps its
  conversation's revision, and a replacement session records the revision of the prompt it actually received.
- A handed change request that loses its developer session records the fresh start it is owed. A later
  `workflow:fixing` tick launches the replacement once the review subject reads again and the branch proves nothing
  unpublished. The failed resume and the fresh start each spend one lifetime agent run.
- The notice that holds committed work with no report ends with the developer's last message, so a question the
  developer asked can be answered by replying on the issue.
- A change request's feedback is formatted once, when the live verdict returns. The persisted verdict, the post on the
  pull request, the developer's prompt, and an `/orchestrator continue` replay carry those words unchanged, and the
  post's receipt digests the verdict and its feedback beside the round, subject, and evidence claim.
- The analytics dashboard explains costs once, in a collapsed **Cost details** section under the filters: estimates,
  CLI-reported amounts, mixed sources, each basis's part of the selection, and its runs by completeness. Every other
  amount is its figure and a short status such as a subtotal, unpriced, or no usage, never a zero. The trajectories
  dashboard lists **Inspect run** issues highest number first.
- The `discussion` label's default description says how to request a plan pull request or build directly, and the
  README says that confirming a design in a comment opens the plan pull request.
- The ClusterFuzzLite image installs Poetry, PyInstaller, and coverage.py with `pip install --require-hashes` from
  committed requirements that pin each tool's whole dependency set, regenerated with a `filelock` upgrade that
  resolves thirty security alerts. None of these tools is a dependency of the published package.
- The runtime floor for psycopg moves to `3.3.9`. The lock also carries Ruff `0.17.6`, pytest `9.2.0`, packaging
  `26.4`, Streamlit `1.67.0`, and Plotly `7.2.0`. The maintainer release guide gains a saved-settings check across a
  package upgrade and rollback before a PyPI upload.

**Upgrade notes from v0.15.0**

- Pinned workflow state stays at `schema_version: 1`, and the fields this release adds are optional, so records v0.15.0
  wrote are admitted and need no deployment that excludes them. Stop every poller, follow the
  [package upgrade procedure](configuration.md#package-installation-upgrades-and-rollback), run `check`, and start
  deliberately. Nothing converts state, and returning v0.15.0 to state v0.16.0 wrote remains unsupported. Upgrades
  from v0.14.0 or earlier still cross the [v0.15.0 boundary](#v0150): their pinned records cannot resume.
- One handoff can repeat a comment across the upgrade. A change-request feedback post v0.15.0 made and never anchored
  in pinned state carries the earlier receipt, which v0.16.0 does not recognize, so the handoff posts that feedback
  once more. Posts already anchored replay by their comment id as before.
- The analytics log, on by default at `LOG_DIR/analytics.jsonl`, now holds bounded text agents wrote: task
  descriptions and score explanations up to 1,000 characters, review findings up to 6,000 characters and 20 per
  review, and 500-character excerpts of refused attachment lines. Credentials are masked; issue and repository
  content is not, so scope the permissions of the file and of any database synced from it. Disabling
  `ANALYTICS_LOG_PATH` turns the collection off with the rest of the sink, and `ANALYTICS_RETENTION_DAYS` prunes it.
  There is no separate switch; see the [sink settings](configuration/observability.md#settings).
- Agent prompts change for every configured repository. Developers are asked for the task snapshot and, after a change
  request, the score line, with analytics on or off, and an unfenced `ANALYTICS: task-snapshot v1` or
  `finding-assessments v1` line is withheld from every published reply; put a literal example in a code fence.
  Reviewers approve with follow-ups they did not block on, and those follow-ups stay in the reviewer's own output.
  A review item outside the issue ends the fix round on a developer question that parks the issue for a human.
- An analytics database needs no schema update: the new records and fields ride in `analytics_events.extras`, and no
  view or rollup changes. Records v0.15.0 wrote carry no `invocation`, `unpriced_reasons`, or `request_usage`; they
  read as no named process, `Reason unavailable`, and requests not collected, and nothing backfills them.
- With trajectories enabled, the poller observes each Codex launch and reads that session's native log under the
  launch's `CODEX_HOME`. The collection is observation only and fails open: a log it cannot find or read is stated in
  the record's coverage and costs neither the trajectory nor the run's accounting.
- A label a repository already has keeps its description. To show the new `discussion` wording, edit the label in the
  repository's settings: `Discuss design. Confirm in a comment to open a plan PR. Use workflow:implementing to build.`
- The polling command, packaged template settings, and runtime configuration defaults are unchanged from v0.15.0; only
  the advanced template's `ANALYTICS_LOG_PATH` comment changed. Constrained installs take psycopg `3.3.9` from this
  release's constraints. Source deployments run `poetry sync` for the updated lock.

## v0.15.0

Published **2026-11-10**. Sources: [release notes][v0.15.0] and [tagged changes][changes-0.15.0].

**Added functionality**

- Durable captures of completed developer reports across initial implementation, resumes, review fixes, human PR
  feedback, requirements updates, rewritten-head report refreshes, and late developer revisions. A report captured
  before a live hold or interrupted handoff can finish through recovery without launching the developer again, while
  changed requirements or commits invalidate it and unreadable evidence holds it. Base refresh preserves its checkout
  until recovery decides what may proceed.
- Usage accounting at the tracked agent-process boundary, with a guarded checkpoint and bounded invocation receipts.
  Each exit is counted once, including held and interrupted runs; an unresolved checkpoint withholds the run's
  disposition and retries. Lifetime launch charges remain separate and are never refunded.
- One automatic manifest correction for an initial decomposer's completed, accounted, read-only run whose answer fails
  parsing. It resumes the saved session under its pinned command with the exact error and output contract, pays the
  daily retry and lifetime run budgets, and earns no further correction. Interrupted or uncertain corrections recover
  to a human park without launching the same correction again.
- Explicit cost basis, completeness, rate-verification dates, and token-counter semantics in usage records,
  trajectories, issue totals, and analytics. Dashboards and terminal receipts distinguish CLI-reported amounts, each
  provider's API estimate, blended amounts, incomplete subtotals, and unknown historical costs. Token totals avoid
  double-counting cached input and retain the number of runs whose total is unknown.
- Optional Atheris fuzz targets for pinned-state admission and decomposer manifests, packaged for ClusterFuzzLite.
  Secretless pull-request, daily batch, and daily prune workflows retain crash inputs and logs and restore corpora only
  from trusted default-branch runs. Source developers install the `fuzz` dependency group to run the targets.

**Improvements and changes**

- Pinned state requires an explicit integer `schema_version: 1`. Unsupported or malformed records are preserved and
  refuse dispatch, writes, child effects, base refresh, and artifact cleanup. Every dependent effect uses a record
  admitted under the issue's writer claim; a refused record never becomes fresh work.
- A successful final documentation pass completes straight into `in_review`, with no extra developer report, reviewer,
  or review round. The approval and its report stay intact; a changed head is verified on exactly that commit and its
  completion recorded separately. An empty `VERIFY_COMMANDS` records that no final-head checks ran, never a passing
  result. Failed configured checks offer nothing for merge.
- Ready notifications require current passing verification or the final docs pass's proved completion. Receipts and
  guarded checkpoints recover an uncertain post without sending the notification twice.
- Split children retain the requirements baseline returned by their creation. `workflow:ready` compares requirements
  before implementation and sends changed or unbaselined children back to decomposition. `workflow:blocked` defers
  requirements changes until release, and dependency walks preserve `paused` and `backlog` even during a relabel.
- Parked initial decompositions resume on new trusted replies from one frozen thread reading; edits to requirements
  already read trigger fresh decomposition. Sizing considers the complete scope, coupling, and verification effort
  and favors the coarsest manageable split over file-count or commit-count rules.
- Only canonical workflow labels and repository-namespaced branches and worktrees are recognized. Live work and
  publication re-prove checkout ownership before pushes, rewrites, PR writes, and handoffs; cleanup leaves flat-layout
  and foreign artifacts untouched. The community sweep also excludes the orchestrator account's own pull requests.
- Verification reads only compact artifacts with hidden payloads; approvals, rewrite permissions, and recorded
  decomposition outcomes require their complete current records. Requirements use only the current fingerprint, and
  feedback delivery follows recorded thread ranges and per-surface comment IDs, never a comment's age or a guessed
  replay batch.
- API price lookup uses exact model IDs, documented aliases, and published snapshots from a dated catalogue. Claude
  estimates price each message separately and use the reported cache-write lifetime. Codex estimates refuse unknown
  cache-write lifetimes and cumulative usage that cannot establish a request-tier price. Supported Antigravity Gemini
  slugs receive token-only Gemini API estimates over deduplicated completed steps and a known usage span; uncertain
  models, subagent usage, or rate boundaries stay unpriced.
- Claude five-hour limit notices park as retryable quota stops, answered with `/orchestrator continue` after reset.
  Analytics reads retain unknown skill offers, review rounds, costs, and token totals; missing evidence stays unknown.
- Python callers use `AgentResult`, keyword-built `PinnedState(state_data=...)`, `AgentRunOptions`, and
  `SubmissionRequest`; historical result aliases, payload aliases, and call adapters are removed. Developer sessions
  are pinned only by `dev_agent` and `dev_session_id`.

**Upgrade notes from v0.14.0**

- **Existing v0.14.0 pinned workflow state cannot resume under v0.15.0.** That release did not write `schema_version`;
  this one refuses records without integer version `1`. Stop and hold every poller and follow
  [deploying without migration](configuration.md#deploying-without-migration): inventory existing work, preserve and
  exclude what the new build cannot read, and start deliberately. Do not stamp old comments as version 1, replace
  them with fresh pins, or return an older binary to state a newer one wrote. Source deployments must judge their
  exact commits, since these changes reached `main` before the release.
- Keep the same absolute `WORKTREES_DIR`, configuration, token files, host recovery records, and audit-log copies.
  Review obsolete bare labels and flat-layout artifacts before restart: an open trusted issue with only an obsolete
  label and no pinned comment looks like fresh work. Hold or exclude it using the deployment procedure; the upgrade
  neither migrates labels and branches nor deletes unsupported artifacts.
- For an analytics database, stop sync and dashboard processes and use the v0.15.0 schema files. Reapply the schema,
  drop the derived `analytics_daily_rollup`, and reapply to rebuild it before the first new sync or dashboard read;
  see the [analytics database guide](observability.md#analytics-database-analytics-db). Reapplying alone does not
  rebuild an existing rollup. Keep the stored events; this schema update does not convert historical usage evidence.
- Historical costs, token counters, analytics rows, and posted receipts are not repriced or backfilled. Records with
  no evidence retain an unknown basis and completeness, and old issue totals remain unknown alongside later runs.
  Expect more explicit subtotals and unpriced results, including Codex models whose CLI does not expose cache-write
  lifetimes. An API estimate is a comparison value, not a subscription charge or verified bill; see the
  [usage guide](observability.md#usage-parser-orchestratorobservabilityusage).
- The final docs pass no longer needs the extra report and review that v0.14.0 performed after a docs commit. Keep
  `VERIFY_COMMANDS` configured for checks on that final commit; an empty setting records no final-head verification.
  Source deployments carrying incomplete approval, split, feedback, or session records must follow the same
  [current-format contract](contracts.md#c-03-persisted-and-externally-consumed-formats), without inferred defaults.
- The polling command, packaged templates, and runtime configuration defaults are unchanged from v0.14.0. Compare
  saved templates and follow the
  [package upgrade procedure](configuration.md#package-installation-upgrades-and-rollback)
  before `check`, `init`, and a deliberate `start`. Upgrades from v0.13.0 or earlier also need the command and service
  changes in the [v0.14.0 notes](#v0140). Update custom Python integrations to the current typed calls and names above.

## v0.14.0

Published **2026-10-22**. Sources: [release notes][v0.14.0] and [tagged changes][changes-0.14.0].

**Added functionality**

- A command-based CLI: `run` starts polling, while a bare launch, `--help`, and `--version` answer without loading
  repository configuration. Polling flags follow `run`, including `chipping-orchestrator run --once`.
- Installed-package setup commands: `configure` writes settings from an existing clone and trusted authors;
  `set-token` checks a token with a read-only GitHub request and stores it owner-only; `add-repo` appends another clone
  to `REPOS`. Tokens stay outside `.env` and command-line arguments.
- Interactive onboarding through `init` when no `.env` exists, collecting repositories, credentials, trusted users,
  and agent choices before a final confirmation. `check` validates setup in a fresh interpreter using the service's
  environment and token files; `--local` omits GitHub calls.
- A managed systemd user service. `init` installs and enables the unit, requesting linger where permitted, without
  starting it; `start`, `stop`, `restart`, `status`, and `remove` manage it. Starts require a local setup check, and
  removing the unit keeps configuration, credentials, clones, and worktrees.
- Basic and advanced `.env` templates shipped as package data, so every installation can supply its own version's
  templates without loading configuration. The installation guide uses pipx and covers migration from a dedicated venv.
- Workflow-owned automatic base-rebase publication and crash recovery, with a durable verification decision before
  announcing or routing a landed rewrite. Recovery settles captured checks without rerunning them, abandons evidence
  whose inputs moved, and reconciles notices and audit events before repeating a write.

**Improvements and changes**

- Guarded checkpoints cover change-request handoffs, approval and squash completion, base-rewrite recovery, and final
  documentation handoffs. Refused or unconfirmed writes stop dependent actions until a later tick reads the state again.
  Approval-squash lineage can prove a rebased report eligible for automatic refresh; conflict-stage requirements
  updates publish their developer reports before review.
- A final documentation pass that publishes a commit returns to `workflow:validating` for a report on that head and
  a fresh review. A pass that changes nothing reaches `in_review` only while its approval's verification still proves
  current; stale or missing evidence invalidates the approval and sends the issue back to validation.
- Claude weekly limits, Codex reviewer usage limits, and Antigravity quotas produce explicit retryable parks with the
  provider's reset information when available. A reviewer usage-limit park requires a trusted `/orchestrator continue`.
  An Antigravity quota retires the failed developer conversation durably; its replacement keeps the pinned command
  and worktree. Failed Antigravity documentation runs keep commits local until a continued pass succeeds.
- Reviewer findings identify each failed test, collection, or scenario, its error, and a reproducible check. Published
  and replayed feedback leads with those failures before showing commands and exit statuses.
- Fresh initial and late split replies require every child's explicit `depends_on` list, with `[]` for none. Initial
  split rationales survive recovery and reach the parent's later implementation prompt. The late-split lineage bound
  rises to depth `5`; generations at depths `0` through `4` may split, while a proposed split at depth `5` parks.
- Claude output-token accounting uses each message's final count, including supported subagent usage, for run and
  trajectory totals. Existing records and accumulated issue totals are not backfilled.
- Label bootstrap creates missing canonical labels without renaming or deleting repository labels. The community
  contribution sweep recognizes only `workflow:community_contribution`, and the closed-issue sweep queries canonical
  workflow names only; a closed issue carrying only a legacy bare workflow spelling is not revisited.
- Source self-restart detection runs only in the orchestrator's own checkout. Locked dependencies include security
  updates for certifi, Streamlit, and Pillow; the dashboard remains optional.

**Upgrade notes from v0.13.0**

- Stop every poller before upgrading and review
  [deploying without migration](configuration.md#deploying-without-migration) if the selected build cannot read existing
  work. Earlier state has no promised conversion or continuity: preserve
  unsupported issues, artifacts, and recovery records while excluding them from the new poller. Returning an older
  binary to workflow state a newer one wrote is unsupported.
- Append `run` to foreground commands, scripts, timers, and hand-written service launch lines, placing polling flags
  after it. The bare command prints help and exits successfully. Follow the
  [package upgrade procedure](configuration.md#package-installation-upgrades-and-rollback), including its dedicated-venv
  and service migration steps, before restarting.
- A host with the old `orchestrator.service` must stop, disable, and remove that unit before `init` installs
  `chipping-orchestrator.service`; `init` refuses the old unit. Review the
  [user service guide](configuration.md#running-under-systemd-user-service), then run `check`, `init`, and `start`
  deliberately. `check` and `init` read token files, not an exported `GITHUB_TOKEN`; store credentials with `set-token`.
- Save and compare both versions' templates. v0.13.0 has no packaged templates, so retain its release-tag copies;
  v0.14.0 supplies them from `orchestrator.service`. Keep `REPOS`, the author allowlist, and the shared absolute
  `WORKTREES_DIR`; preserve quota-retirement records alongside writer claims and the audit logs pending recovery needs.
- Expect another developer report and review after documentation commits. Allow review and lifetime run budgets for
  those passes. Answer provider-limit parks with `/orchestrator continue` after the quota resets; an Antigravity
  developer resumes the work in a fresh conversation under its original command.
- Review legacy workflow labels before restarting: bootstrap leaves them in place and the closed-issue sweep does not
  query their bare spellings. See [legacy-label behavior](state-machine.md#obsolete-bare-labels).
- Claude usage after the correction can be higher than earlier records for the same output. Historical output-token
  counts and estimated costs remain unchanged, and an issue spanning the upgrade mixes both accounting methods;
  see the [usage parser](observability.md#usage-parser-orchestratorobservabilityusage).

## v0.13.0

Published **2026-10-06**. Sources: [release notes][v0.13.0] and [tagged changes][changes-0.13.0].

**Added functionality**

- Revisioned developer reports published as dedicated pull-request comments before implementation or fix work reaches
  review. Reports describe the final change, its rationale, and unresolved risks; a report-only update needs no commit.
  Durable publication receipts recover interrupted deliveries without duplicate comments or lost review bookkeeping.
- Automated reviews and approvals bound to the exact pull request, head, requirements revision, and developer report.
  Changed reports or requirements invalidate an earlier approval even when the head is unchanged. Orchestrator-owned
  rebases and conflict rewrites trigger a report refresh before another review.
- Append-only workflow verification artifacts for local checks and reviewer declarations. A concise visible summary
  identifies the outcome and tested commit; exact commands, exit statuses, and output remain in a hidden payload.
  Readers also accept the earlier visible-evidence format.
- Persisted reviewer verdicts and evidence, reconciled before approval or a change-request handoff. Approval requires
  current passing evidence covering every configured `VERIFY_COMMANDS` command; with none configured, it still needs
  at least one passing check. Equivalent-tree approval squashes preserve proved evidence.
- Antigravity CLI (`agy`) support for every agent role, including resumed sessions, usage, skill telemetry, and
  trajectories. Tracked asynchronous commands must finish before success; premature developer exits receive bounded
  command recovery, and exhausted recovery parks as a retryable execution failure.
- Host-local issue writer claims coordinate dispatch, base refresh, child writes, and close recovery across pollers
  sharing one `WORKTREES_DIR`. Guarded report, evidence, and reviewer-state commits preserve unrelated pinned fields and
  refuse decisions whose recorded subject moved.
- Ordinary re-decomposition inside a late-split lineage preserves ancestry and depth limits, records new snapshot
  consumers before seeding them, and holds children until their seeds and snapshot protection are proved. Replacements
  inherit no size authorization.
- Optional `TERMINAL_ARTIFACT_CLEANUP_WINDOW` and `TERMINAL_ARTIFACT_CLEANUP_TIMEZONE` schedule automatic cleanup in a
  local window, taking precedence over the interval. On-demand cleanup retains its host-quiet requirements.
- `park_awaiting_human` analytics and correlations back to the agent run or evaluation that caused the wait. Repeated
  polls of an existing park emit no new transition; the records use existing analytics storage.
- Poetry packaging and a lockfile for source deployments, with package installation, upgrade, rollback, and manual
  release instructions. Installed runs load user configuration, target explicit clones, and answer `--help` without
  repository configuration. Runtime dependencies remain PyGithub and psycopg.

**Improvements and changes**

- `ALLOWED_ISSUE_AUTHORS` must name at least one GitHub login. Installed packages require `REPOS`, and every target
  must be the root of an existing git checkout; invalid setup fails before connecting to GitHub or launching an agent.
- `DEPENDENCY_POLL_EVERY_N_TICKS`, default `5`, reduces blocked/umbrella dependency reads. Lazy worker repositories and
  pull-request filtering avoid unnecessary GitHub detail requests.
- `PR_REF_IN_SUBJECT`, default `on`, normalizes approval and documentation commit subjects to the pull request's
  reference, removing the tracked issue's reference. Approval can rewrite a one-commit branch for its subject alone;
  generated PR titles omit the tracked issue's numeric suffix.
- Trusted feedback settles only the exact issue and pull-request comment batches delivered to the developer.
  Separate surface watermarks preserve later comments, and recovered fix rounds avoid spending review rounds twice.
- Published MkDocs documentation, grouped navigation, contributor guidance, issue forms, and strict source/build link
  checks. Poetry replaces uv in CI and launch tooling; locked runtime major versions and dependency cooldowns bound
  updates without adding runtime dependencies.

**Upgrade notes from v0.12.0**

- Set `ALLOWED_ISSUE_AUTHORS` before restarting. An empty allowlist prevents every launch mode, including `--once` and
  on-demand cleanup. Workflow labels are unchanged and pinned-state additions require no bulk issue-state migration.
- For source deployments, install Poetry `2.5.1`, stop the service, and recreate `.venv/` from `poetry.lock` with
  `env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync`. Select `--with docs` and/or `--with dashboard` when needed. Replace
  `uv run` in service units, crontabs, and applicable `VERIFY_COMMANDS`; see the
  [operator migration procedure](development.md#poetry-migration-for-source-checkouts).
- Installed packages read `~/.config/chipping-orchestrator/.env` and require `REPOS` entries naming existing local
  clones; `REPO` and `TARGET_REPO_ROOT` remain source-checkout developer settings. Source checkouts keep reading their
  own `.env`. Confirm each target's token at `~/.config/<owner>/<name>/token`, or use an env-only `GITHUB_TOKEN`.
- Preserve the current absolute `WORKTREES_DIR` when upgrading an active deployment: its default follows the first
  configured target clone. Every poller on one host must use that same root and this version's claim protocol, with a
  separate checkout and environment per daemon. Stop all older pollers before starting coordinated ones.
- Review the [developer report](workflow.md#developer-report-contract-in-developer-prompts) and
  [reviewer verification](workflow.md#reviewer-verification-contract-in-reviewer-prompts) contracts. Reports and
  verification are published separately; absent, stale, failed, or incomplete approval evidence parks the issue.
  Existing work without a recorded report may pause at `report_undeliverable`; follow its reply instructions.
  The local verification gate still runs after a valid reviewer approval. Verification payloads remain readable in
  comment source: keep secrets out of commands and recorded output.
- Set `DEPENDENCY_POLL_EVERY_N_TICKS=1` to retain every-tick dependency dispatch. Set `PR_REF_IN_SUBJECT=off` where
  GitHub's default squash-merge message would add a second PR reference. A configured cleanup window requires a valid
  IANA timezone; an unset window preserves the daily interval default.
- Before returning to v0.12.0, stop every v0.13.0 poller and finish outstanding report, verification, reviewer, and
  replacement-split recovery. The earlier binary does not reconcile these new records. Follow the
  [Poetry rollback procedure](development.md#poetry-migration-for-source-checkouts) when restoring a source
  deployment, and the [late-state drain](configuration/operations.md#rolling-back-to-an-older-orchestrator) when
  returning to a version that predates late-split state.

## v0.12.0

Published **2026-09-15**. Sources: [release notes][v0.12.0] and [tagged changes][changes-0.12.0].

**Added functionality**

- Oversized `single` verdicts require human approval and an explanation of why no safe split exists. The exact candidate
  is authorized with `/orchestrator authorize-oversized <commit>`, preserving the decision through publication retries.
- Authorized exemptions can follow orchestrator-owned squashes and clean rebases only when contribution fingerprints
  prove the full contribution unchanged. Added fixes, documentation, descendants, and split children are measured
  normally.
- Durable recovery of interrupted squashes/rebases and already-landed pushes, verified against recorded commits, PR,
  remote base, and lease. Uncertain evidence remains parked for a human decision.
- Late-split children must each own implementation, tests, and documentation and declare an all-path added-line estimate
  strictly below the frozen ceiling. Estimates survive recovery and are shown on child issues.
- `MAX_AGENT_RUNS_PER_ISSUE` introduces a durable lifetime allowance, defaulting to `50`, charged before each launch
  across roles, fresh runs, resumes, replacements, timeouts, and interruptions. Resets and restarted cycles retain
  spent runs.
- `/orchestrator add-agent-runs N` grants 1 to 50 more runs after a lifetime-budget park; `0` in the global setting
  disables enforcement while accounting continues.
- Exhausted daily retry budgets require a trusted `/orchestrator continue` for one fresh attempt, including across new
  days, requirement edits, and configuration changes. It does not override the lifetime allowance.
- Finished-issue artifact cleanup runs daily or on demand with `--cleanup-terminal-artifacts`, reclaiming eligible local
  worktrees and local/remote branches only on a quiet host with closed terminal issues and preserved, inactive,
  clean work.
- New `agent_run_budget` and `late_transfer` observability records, plus analytics results for terminal artifact
  cleanup.

**Improvements and changes**

- Base read/fetch failures retry silently for three consecutive misses; the fourth asks for human intervention.
  Measurement failures identify the step and scrubbed diagnostic, suppressing repeated notices for the same cause.
- Publication receipts are bound to their PR, and pushes to merged or closed PRs are refused. Completed splits release
  their children without stale measurement parks.
- CI adds Python 3.14; analytics Compose requires existing bind-source directories; lint coverage and locked tooling
  are refreshed without adding runtime dependencies.

## v0.11.1

Published **2026-08-31**. Sources: [release notes][v0.11.1] and [tagged changes][changes-0.11.1].

**Added functionality**

- Cumulative size measurement of the complete prospective PR before every orchestrator-owned update, including fixes,
  recovery pushes, rebases, conflict resolutions, approval squashes, and final documentation.
- Oversized updates stay local while the existing implementation PR receives a durable do-not-merge hold. Frozen stage,
  PR, and prior-head records preserve feedback, review counters, documentation completion, and conflict state.
- A `single` decision publishes to the same PR and resumes the originating stage. A split snapshots the work, closes the
  superseded PR, creates children, and converts the parent to an umbrella, with recovery across each handoff.
- Late-split telemetry distinguishes `pre_publication` and `post_publication`, with originating stage/PR/head context.

**Improvements and changes**

- The distribution and installed command are renamed from `agent-orchestrator` to `chipping-orchestrator`; repository
  references and default agent identity are updated. The module launcher and `run.sh` remain valid.
- Transient provider overload/refusal is retryable: developer runs use the continue control, while reviewers recover
  automatically. Unclassified skills resolve against the repository catalog when exactly one source level matches.
- CI covers Python 3.12 and 3.13, cancels superseded PR runs, applies job timeouts, and smoke-tests the built wheel
  in isolation.

## v0.11.0

Published **2026-08-26**. Sources: [release notes][v0.11.0] and [tagged changes][changes-0.11.0].

**Added functionality**

- A pre-publication size gate through `MAX_ADDED_LINES`, defaulting to `4000` when decomposition is enabled. It measures
  additions over a frozen remote base across all paths; exactly the limit is allowed, and binary content adds no lines.
- Clean committed publication and recovery paths freeze the candidate/base before measurement; failed measurements hold
  the work without rerunning the developer unnecessarily.
- Oversized work returns to the decomposer for `single`, `question`, or `split` adjudication. At this release, `single`
  permits only the exact accepted commit; questions invite revisions, and recursive splits have a lineage-depth bound.
- Immutable late-split snapshot refs preserve committed implementation before child creation. Children receive the exact
  snapshot and lineage so they can reuse the work; refs remain until their recorded direct consumers end.
- Durable plan-PR holds and recovery across child creation, umbrella conversion, superseded branches/worktrees, notices,
  and snapshot reclamation.
- Closed-owner cancellation and cleanup, followed by an explicitly authorized fresh cycle when the issue is reopened and
  `rejected` is removed.
- Correlated audit/analytics events for late measurement, verdicts, failures, snapshots, cleanup, cancellation,
  and restart.

**Improvements and changes**

- Exact approved commit and tree checks before and after pushing protect the final publication handoff.
- SHA-pinned CI actions, CodeQL, OpenSSF Scorecard, scheduled lockfile vulnerability scans, test coverage reporting, and
  a private vulnerability-reporting policy expand repository security checks.

## v0.10.1

Published **2026-08-20**. Sources: [release notes][v0.10.1] and [tagged changes][changes-0.10.1].

**Added functionality**

- An automatic-recovery follow-up on issues after transient push, developer-timeout, or reviewer failures heal under
  validating/fixing. It is crash-safe, at most once per park episode, and sends no additional human mention.

**Improvements and changes**

- The fixing stage publishes clean commits stranded by interrupted or live-paused runs before returning to validation
  without new feedback. Review accounting changes only when publication succeeds.
- Hardened Git status/index/reset operations use absolute worktree paths, supporting relative `WORKTREES_DIR` settings.
- No label, configuration, or dependency migration is required for this patch.

## v0.10.0

Published **2026-08-19**. Sources: [release notes][v0.10.0] and [tagged changes][changes-0.10.0].

**Added functionality**

- The operator-applied `discussion` stage supports multi-round architecture conversations through `DECOMPOSE_AGENT`,
  including when ordinary decomposition is disabled.
- A confirmed discussion can produce one validated Markdown plan and a plan PR, with publication and crash recovery
  handled by the orchestrator. Merging the plan ends the issue as `done`; closing it unmerged yields `rejected`.
- Explicit handoff from discussion into implementation reuses the reviewed plan branch and PR.
- Codex trajectories cover MCP calls, web search, patches/file changes, todo-list lifecycles, assistant messages, and
  terminal outcomes. Bounded item accounting and metadata placeholders expose unsupported or excluded items.
- Skill analytics preserve source provenance (`project`, `user`, `harness`, or `unknown`), separating same-named skills
  by level in event records, read models, and dashboard sections.
- A dashboard `30D` date preset and sortable skill-level columns.

**Improvements and changes**

- Machine-driven labels gain the `workflow:` namespace. Startup migrates legacy labels, compatibility reads remain,
  and human-facing controls retain their bare names. Analytics stage identifiers remain unchanged.
- Trusted-reply and relabel guards protect question/discussion work from accidental implementation publication.
- The README becomes an operator guide, and `docs/README.md` indexes focused reference pages. Documentation-link checks
  join the repository suite.

## v0.9.0

Published **2026-08-10**. Sources: [release notes][v0.9.0] and [tagged changes][changes-0.9.0].

**Added functionality**

- A Hatchling package build and an installed `agent-orchestrator` console command, the project's name at this release.
- `python -m orchestrator` as the canonical module launcher, sharing CLI composition with the installed command.
- Canonical analytics-dashboard and trajectory-viewer app entrypoints under `orchestrator/apps/`.

**Improvements and changes**

- Responsibility-owned packages replace the legacy flat modules and compatibility facades retained in `v0.8.0`.
  Workflow, configuration, pinned-state, and event contracts are preserved through the source-layout migration.
- Operator commands and downstream imports must use canonical owners; `run.sh` adopts the new module launcher.
- The trajectory viewer explicitly shows an empty skills result. Pytest discovery is restricted to `tests/`, avoiding
  the operator-owned analytics database volume.
- Tests and documentation follow the package layout, with repository checks for import boundaries and public APIs.

## v0.8.0

Published **2026-07-23**. Sources: [release notes][v0.8.0] and [tagged changes][changes-0.8.0].

**Added functionality**

- Skill observations distinguish confirmed Claude loads, inferred Codex `SKILL.md` reads, and incidental references.
- Skill adoption is aggregated by logical agent session, preventing repeated resumes from inflating adoption counts.
- Session adoption becomes the dashboard's primary skill metric, with sortable availability, adoption, invocation-load,
  and incidental-reference columns. Invocation trigger rates and the matrix remain available as diagnostics.

**Improvements and changes**

- Corrected adoption counts, availability metadata, legacy fallback, reporting windows, and developer-fix attribution.
- Dirty-worktree checks and squash/reset/rollback operations were hardened against agent-planted `core.fsmonitor`
  helpers.
- Runtime, workflow, GitHub, Git, agents, and observability were split into focused modules behind compatibility
  facades, preserving imports, patch points, state fields, labels, and the existing module launcher.
- Wemake Python Styleguide became a required development and CI check, alongside expanded module-boundary tests.

## v0.7.0

Published **2026-07-09**. Sources: [release notes][v0.7.0] and [tagged changes][changes-0.7.0].

**Added functionality**

- The `paused` label freezes an in-flight issue, with checks after agent runs across delivery and conversation stages.
- `/orchestrator continue` retries recoverable session failures across stages; session-limit messages become
  retryable parks.
- Per-issue accumulated agent usage in pinned state and usage verdict comments when an issue ends.
- Run-level trajectory token/cost summaries and Claude per-turn usage detail in recorded trajectories and the viewer.
- Local Codex skill-catalog discovery, trigger-rate columns, and sortable per-skill matrix views.
- Decomposer explanations are surfaced when an issue is judged to be a single task.

**Improvements and changes**

- Issue-author allowlisting becomes a comment trust boundary for prompts, requirement drift, resume signals,
  PR feedback, and retry controls. Only orchestrator-authored pinned comments supply durable state.
- Authenticated Git operations reject local proxy/TLS overrides, and the launcher keeps running when self-update fails.
- `hold_base_sync` was removed. Workflow and observability internals were refactored, and CI gained line-length checks.

## v0.6.0

Published **2026-06-30**. Sources: [release notes][v0.6.0] and [tagged changes][changes-0.6.0].

**Added functionality**

- Opt-in agent trajectory recording through `TRAJECTORY_LOG_PATH`, with redaction and truncation, separate from
  analytics.
- A Streamlit trajectory viewer for tool calls/results, text turns, outputs, run selection, and fixture-marked runs.
- Opt-in `TRACK_SKILL_TRIGGERS` parsing for Claude and Codex, skill fields on agent-exit records, and `skill_triggered`
  audit events.
- Repository skill-catalog records, dashboard skill-trigger rates, and a per-skill trigger matrix with run totals.
- Bounded shutdown through `SHUTDOWN_GRACE_SECONDS`, including process-group cleanup of agents and verification
  commands. Shutdown-killed runs are classified as interrupted, and resume stages ignore their partial results.

**Improvements and changes**

- Clean implementation commits stranded after an agent timeout can be recovered and published.
- Cached label objects and `CLOSED_ISSUE_SWEEP_EVERY_N_TICKS` reduce GitHub reads in multi-repository operation.
- Dashboard analytics default to seven days; truncated PR output is identified, and Claude message fallback is safer.

## v0.5.0

Published **2026-06-23**. Sources: [release notes][v0.5.0] and [tagged changes][changes-0.5.0].

**Added functionality**

- Prompts can expose tracked sibling repositories, local roots, and base branches for read-only cross-repository
  reference. `EXPOSE_TRACKED_REPOS` disables this context globally; single-repository deployments do not receive it.
- `DEV_SESSION_MAX_RESUMES` proactively rotates long-lived developer sessions. Claude context-overflow failures get one
  immediate replacement session, grounded in the issue, comments, branch state, and available repository context.
- Commit-producing prompts, PR titles, and squash commits follow the target repository's recent commit style, including
  repository-specific prefixes and a documentation pass without a mandatory `docs:` prefix.

**Improvements and changes**

- Clean committed fixes stranded locally are published even when a resumed developer makes no additional commit; this
  recovery takes priority over a fixing acknowledgment.
- Commit-producing agents receive foreground-execution guidance for builds, tests, and servers.
- Bot-authored PRs are excluded from community-contribution routing; locked dependencies and operator references were
  refreshed.

## v0.4.0

Published **2026-06-09**. Sources: [release notes][v0.4.0] and [tagged changes][changes-0.4.0].

**Added functionality**

- Dashboard timezone selection, agent-role cost splits, and cached versus uncached cost breakdowns by review round and
  workflow stage.
- Daily analytics rollups, batched sync inserts, existing-record hash checks, and sync progress/timing output.
- Typed workflow labels, typo detection, and a transition-table guard against invalid workflow-state changes.
- Community-contribution PR labeling and routing to human reviewers.

**Improvements and changes**

- Dashboard layout and styling were redesigned. Reused database connections, parallel reads, consolidated queries,
  static metadata caching, and rollup-backed widgets reduced dashboard work.
- Reviewer-requested developer changes use `fixing`, with recovery for stuck, unacknowledged, and nothing-to-fix rounds.
- PR branches gained repository namespaces; backlog, umbrella, and no-agent family buckets received corrected capacity
  accounting. Closed sweep-labeled issues can finish as `done`.

## v0.3.0

Published **2026-06-03**. Sources: [release notes][v0.3.0] and [tagged changes][changes-0.3.0].

**Added functionality**

- A Streamlit analytics dashboard with Plotly charts, shared styling, and views focused on analyzing workflow behavior.
- JSONL-to-Postgres synchronization and a bundled Docker Compose Postgres service for local analytics storage.
- A Postgres dashboard read model with aggregate queries, an agent-run view, hot-path indexes, and GPT-5.5 pricing.
- A process-local issue scheduler with family-aware dispatch and completion reaping once per polling pass.

**Improvements and changes**

- Reviewer approval hands work to a final documentation pass before the human merge handoff. Linked PRs already merged
  are reconciled to `done`.
- Automatic merging was removed: `in_review` became permanently dependent on a human merge decision.
- Agent and verification subprocesses receive environments stripped of production secrets.
- Lockfile-based installation, Dependabot, dependency review, and read-only CI permissions strengthened dependency
  handling.
- Git and analytics responsibilities were split into focused modules; basic and advanced environment templates were
  separated. Launcher pull-failure handling and documentation-stage base synchronization were corrected.

## v0.2.0

Published **2026-05-26**. Sources: [release notes][v0.2.0] and [tagged changes][changes-0.2.0].

**Added functionality**

- A dedicated `documenting` stage for documentation passes after implementation and later code-changing fixes.
- A `fixing` stage that waits for a quiet feedback window, tracks unread PR feedback, and resumes the developer session.
- Read-only issue Q&A through the `question` label, including follow-up conversations without opening a pull request.
- Local verification through `VERIFY_COMMANDS` and `VERIFY_TIMEOUT` before approved work reaches `in_review`.
- Concurrent work within and across repositories, bounded by per-repository and global issue limits.
- `backlog` to postpone pickup, plus the historical `hold_base_sync` control to suspend base synchronization. The latter
  was removed in `v0.7.0`.
- Automatic base refresh into issue worktrees and routing or session resumption when humans edit issue requirements.
- `/orchestrator add-review-rounds N` to extend an exhausted review allowance, and one human notification when a PR is
  ready for merging.
- Shell-like agent command specifications with model/effort arguments, persisted across session resumes, and
  configurable Git remote names globally or per repository.
- Audit events and an analytics JSONL sink with retention, stage evaluation timing, agent-run records, parsed token
  usage, and estimated costs.

**Improvements and changes**

- Stage-specific workflow modules and tests, expanded operator documentation, stale Claude-session replacement,
  rejected-branch cleanup, authenticated target fetches, and correct launcher shutdown on Ctrl+C or SIGTERM.

## v0.1.0

Published **2026-05-19**. Sources: [release notes][v0.1.0] and [tagged history][history-0.1.0].

**Added functionality**

- GitHub issue processing through workflow labels and a pinned JSON state comment, allowing progress to survive
  orchestrator restarts without a workflow database.
- Configurable local `codex` and `claude` backends for implementation, review, and decomposition, with reusable agent
  sessions and human notifications.
- Isolated per-issue git worktrees, branch publication, idempotent PR creation, and branch cleanup after merge.
- Manifest-based decomposition into child issues, dependency ordering, umbrella parents, and a final documentation
  child for split work.
- A bounded reviewer/developer loop, approval squashing, conflict-resolution handling, and `done` / `rejected` outcomes.
- Optional automatic merging after approval and green CI, disabled by default. This option was removed in `v0.3.0`.
- Multi-repository operation through `REPOS`, separate target clones, repository-specific credentials, and worktrees
  namespaced by repository.
- Configurable daily implementation retries and review/conflict round limits, issue-author allowlisting, and multiple
  human handles for requests requiring intervention.
- Token storage outside `.env`, credential stripping from agent environments, authenticated pushes hardened against
  repository-controlled Git configuration, and lease-protected push retries.
- A polling launcher with self-update/restart behavior, file logs, and GitHub Actions lint and test checks.

[releases]: https://github.com/chippingway/chipping-orchestrator/releases
[v0.17.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.17.0
[v0.16.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.16.0
[v0.15.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.15.0
[v0.14.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.14.0
[v0.13.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.13.0
[v0.12.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.12.0
[v0.11.1]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.11.1
[v0.11.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.11.0
[v0.10.1]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.10.1
[v0.10.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.10.0
[v0.9.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.9.0
[v0.8.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.8.0
[v0.7.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.7.0
[v0.6.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.6.0
[v0.5.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.5.0
[v0.4.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.4.0
[v0.3.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.3.0
[v0.2.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.2.0
[v0.1.0]: https://github.com/chippingway/chipping-orchestrator/releases/tag/v0.1.0
[changes-0.17.0]: https://github.com/chippingway/chipping-orchestrator/compare/v0.16.0...v0.17.0
[changes-0.16.0]: https://github.com/chippingway/chipping-orchestrator/compare/v0.15.0...v0.16.0
[changes-0.15.0]: https://github.com/chippingway/chipping-orchestrator/compare/v0.14.0...v0.15.0
[changes-0.14.0]: https://github.com/chippingway/chipping-orchestrator/compare/v0.13.0...v0.14.0
[changes-0.13.0]: https://github.com/chippingway/chipping-orchestrator/compare/v0.12.0...v0.13.0
[changes-0.12.0]: https://github.com/chippingway/chipping-orchestrator/compare/v0.11.1...v0.12.0
[changes-0.11.1]: https://github.com/chippingway/chipping-orchestrator/compare/v0.11.0...v0.11.1
[changes-0.11.0]: https://github.com/chippingway/chipping-orchestrator/compare/v0.10.1...v0.11.0
[changes-0.10.1]: https://github.com/chippingway/chipping-orchestrator/compare/v0.10.0...v0.10.1
[changes-0.10.0]: https://github.com/chippingway/chipping-orchestrator/compare/v0.9.0...v0.10.0
[changes-0.9.0]: https://github.com/chippingway/chipping-orchestrator/compare/v0.8.0...v0.9.0
[changes-0.8.0]: https://github.com/chippingway/chipping-orchestrator/compare/v0.7.0...v0.8.0
[changes-0.7.0]: https://github.com/chippingway/chipping-orchestrator/compare/v0.6.0...v0.7.0
[changes-0.6.0]: https://github.com/chippingway/chipping-orchestrator/compare/v0.5.0...v0.6.0
[changes-0.5.0]: https://github.com/chippingway/chipping-orchestrator/compare/v0.4.0...v0.5.0
[changes-0.4.0]: https://github.com/chippingway/chipping-orchestrator/compare/v0.3.0...v0.4.0
[changes-0.3.0]: https://github.com/chippingway/chipping-orchestrator/compare/v0.2.0...v0.3.0
[changes-0.2.0]: https://github.com/chippingway/chipping-orchestrator/compare/v0.1.0...v0.2.0
[history-0.1.0]: https://github.com/chippingway/chipping-orchestrator/commits/v0.1.0/
