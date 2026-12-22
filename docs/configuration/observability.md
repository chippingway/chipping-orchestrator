# Observability configuration

The settings that turn each observability sink on and point it somewhere: the audit event log, the analytics JSONL
sink and the Postgres database it feeds, the trajectory sink, skill-trigger tracking, and the dashboard read mode.
Every other setting is in [`../configuration.md`](../configuration.md); what the sinks record is in
[`../observability/event-streams.md`](../observability/event-streams.md) and
[`../observability/trajectories.md`](../observability/trajectories.md), and how the database, dashboards, and usage
parser read them back is in [`../observability/analytics-database.md`](../observability/analytics-database.md),
[`../observability/analytics-dashboard.md`](../observability/analytics-dashboard.md), and
[`../observability/usage.md`](../observability/usage.md), which [`../observability.md`](../observability.md) maps.
Every path below, and the analytics database's data directory, belongs outside every checkout and project mount;
[`external-storage.md`](external-storage.md) lays them out and moves an existing deployment's logs and database there.

## Settings

- `EVENT_LOG_PATH` — default _(unset)_. optional JSONL audit sink, one event per line, no built-in rotation. Once set,
  the orchestrator also reads the whole file back, with every rotated copy logrotate leaves beside it, before each
  `base_rebased` a base-rewrite finish files, and holds that route while the file or a copy exists but cannot be
  read, or a rotation keeps moving them under every read. Deleting a copy, truncating the file with no copy kept, or
  pointing `EVENT_LOG_PATH` at another file, while a crashed finish is still to retry, can let that retry file its
  `base_rebased` twice. Left unset, a restarted process takes the attempt's record of a finish's `base_rebased` as the
  event filed, so it is filed at most once: a process lost between that record and the event leaves it unfiled. See
  [`event-streams.md#audit-event-log`](../observability/event-streams.md#audit-event-log-event_log_path).
- `ANALYTICS_LOG_PATH` — default `LOG_DIR/analytics.jsonl`. project-local analytics JSONL sink. Set to empty / `off` /
  `disabled` / `none` to disable. Which kinds land here — the per-tick and per-run records, the one bounded record
  each candidate of the daily terminal-artifact maintenance pass earns, and the three families
  written to this sink and the audit log alike (human-wait transitions, agent-run budget, and late-split events) — is
  inventoried on
  [`event-streams.md#analytics-sink`](../observability/event-streams.md#analytics-sink-analytics_log_path) rather than
  repeated here, so the list has one home as it grows. Two of them answer different questions and are not to be read
  as one: a `stage_evaluation` with `result="ok"` says the stage handler completed without raising, not that the
  issue moved — a handler that parked the issue for a human evaluates `ok` — while a `park_awaiting_human` record
  says the workflow is now waiting on a human and why. A park is a workflow-progress record, not an execution error.
  **Bounded text by default:** with the sink on — its default — the sink also collects text an agent wrote: the
  short task description a developer appends to its reply, at most 1,000 characters of it, the explanation beside
  each score it gives a finding it was handed, at most 1,000 characters, each numbered finding of a live automated
  review, at most 6,000 characters, and up to
  500 characters of an attachment line the reader refused, each masked by the credential redactor first and marked
  where it was cut. The redactor masks secret-shaped environment values and the configured GitHub tokens, not issue or
  repository content, so the file and a database the sync fills from it hold those words in cleartext; scope their
  permissions accordingly. The same disable values turn that collection off with the rest of the sink, and
  `ANALYTICS_RETENTION_DAYS` prunes it with every other record. There is no separate switch. See
  [`event-streams.md#task-snapshot-records`](../observability/event-streams.md#task-snapshot-records),
  [`#review-batch-records`](../observability/event-streams.md#review-batch-records), and
  [`#finding-assessment-records`](../observability/event-streams.md#finding-assessment-records).
- `ANALYTICS_RETENTION_DAYS` — default `90`. retention window for `ANALYTICS_LOG_PATH`, the task snapshot text
  included. The polling loop calls `retention.prune_with_retention_logging()` once per tick. Set to `0` (or any
  non-positive value) to keep raw data indefinitely.
- `ANALYTICS_DB_URL` — default _(unset)_. libpq connection string for the analytics Postgres service in
  [`../../analytics-db/compose.yml`](../../analytics-db/compose.yml). NOT read by the polling loop — orchestrator
  correctness does not depend on database availability. Empty / `off` / `disabled` / `none` disables both the sync CLI
  and dashboard reads. See
  [`analytics-database.md`](../observability/analytics-database.md). The container deployment's scheduled sync builds
  its value from settings that hold no password and reads the password from a libpq password file
  ([scheduled sync in a container](../observability/analytics-database.md#scheduled-sync-in-a-container)).
- `TRAJECTORY_LOG_PATH` — default _(unset, off)_. opt-in path switch for the trajectory sink — an independent JSONL
  file for per-run agent reasoning trajectories, separate from `ANALYTICS_LOG_PATH`. Defaults off: unset / empty / `off`
  / `disabled` / `none` (case-insensitive) all disable it; any other value is the explicit opt-in path. When enabled,
  `record_agent_exit` writes one redacted, head/tail-truncated `agent_trajectory` record per tracked run (the
  orchestrator prompt lands as `user_input`, and the record also carries the run's per-request usage counters -- a
  Codex run's read from its native session log under the `CODEX_HOME` its launch environment names, a resume's log
  counted just before the launch), and the baseline `agent_exit` record gains the run's context-compaction count and
  its coverage, read off that same collection; when off, no trajectory work runs and the `agent_exit` record states no
  compaction count. Either way a Codex run's launch is observed and its native session log looked up and read where
  the run's session id and launch observation place it, since its cost estimate prices each request that log sizes;
  with the sink off nothing of that collection is written but the run's cost. Trajectory records never reach
  `ANALYTICS_LOG_PATH`, the analytics Postgres sync, or the analytics dashboard; that count and coverage are all the
  analytics record takes from this setting. Local filesystem only and observation-only — the polling loop never reads it
  back, so the file is safe to delete without affecting workflow state. A dedicated developer Streamlit viewer reads
  this JSONL file directly — no Postgres or sync — when you browse recorded trajectories. **Privacy:** redaction masks
  only secret-shaped env values (and the GitHub token), **not** issue/repo content, so an enabled trajectory file can
  carry issue titles/bodies, quoted source, and the agent's text turns in cleartext; scope its permissions
  accordingly.
  See [`trajectories.md#trajectory-sink`](../observability/trajectories.md#trajectory-sink-trajectory_log_path)
  and the [developer launch instructions](../development.md#trajectory-viewer).
- `TRAJECTORY_RETENTION_DAYS` — default `90`. retention window for `TRAJECTORY_LOG_PATH`, same semantics as
  `ANALYTICS_RETENTION_DAYS`: `prune_trajectory_records()` removes older records and `0` (or any non-positive value)
  keeps trajectories indefinitely. Parsed from `.env`, but not yet called from the polling loop, so it affects the file
  only when an operator-driven prune process runs; do not overlap an external prune with live trajectory appends. See
  the trajectory cron examples in
  [`trajectories.md`](../observability/trajectories.md#trajectory-operator-workflow).
- `TRACK_SKILL_TRIGGERS` — default _(unset, off)_. opt-in switch for skill-trigger tracking. `1` / `true` / `on` /
  `yes` (case-insensitive) makes `record_agent_exit` parse the agent's triggered skills and fold `skills_triggered` /
  `skills_triggered_count` / `skills_available`, the per-load evidence tier `skills_evidence` (`confirmed` for a claude
  `Skill` call, `inferred` for a codex direct `SKILL.md` read), and the incidental pair `skills_incidental` /
  `skills_incidental_count` (path-only codex references — `git diff` / `git status` / `rg`, a redirect target, any
  non-reader command — recorded independently of loads and kept out of the trigger fields/events) into each
  `agent_exit` record. It also makes `_run_agent_tracked` emit one `skill_triggered` audit event per distinct triggered
  skill to `EVENT_LOG_PATH` (when that sink is set); incidental references never emit one. Default off so a default
  install's records and audit log stay shape-compatible with today's, and needs no Postgres DDL — the `extras JSONB`
  column absorbs the new fields. Both backends' triggered-skill shapes are now pinned against captured streams (claude
  `Skill` tool-use blocks; codex `skills/<name>/SKILL.md` reads, a heuristic file-open signal — see
  [`usage.md`](../observability/usage.md)). The offered-skills set (`skills_available`) is read from claude's
  `system`/`init` frame `skills` array (confirmed against a real stream
  capture); codex's stream carries no such frame, so it is backfilled out-of-band from the filesystem via
  `skills.discovery.discover_local_skill_sources(cwd)` (a scan of the run's worktree `.agents/skills` /
  `.claude/skills` roots plus the global `$CODEX_HOME/skills`), whose per-name `project` / `user` / `harness` source
  level is recorded beside the names as `skill_levels` — dropped for a claude run, whose stream names no source
  directory to classify. Both per-skill read models file a cell under that level as well as the name, and both first
  fill a name no recorded map covers from the repository's own `repo_skill_catalog`, so a claude run's load — and,
  for adoption, the incidental reference and the earlier offer beside it — of a name the repository offers at
  exactly one level lands in that level's cell instead of an `unknown` one beside it. Only an uncatalogued or
  two-level name keeps `unknown`, and a level the record itself carried is never overwritten. Both skill tables render
  that level as a sortable `Level` column of their own.
  Once on, the dashboard's "Skill adoption" panel opens on a collapsed invocation-level diagnostic carrying the
  per-role/backend trigger rate (`skill_reads.get_skill_trigger_rates`) and the per-skill trigger matrix
  (`skill_reads.get_skill_trigger_matrix`) pairing each repo's offered-skill catalog with the skills its runs
  triggered, and reports per-session adoption (`skill_reads.get_skill_adoption`, under
  `observability/analytics/query/`) beneath it — how many logical sessions had each skill available and how many
  loaded it, with incidental references kept as a separate column that never raises the rate — split into a collapsed
  section per source level (project, user, harness, plus one for the cells no record classified), all over the
  accumulated fields. The `skills_evidence` tier carries only the emitted `confirmed` /
  `inferred` load values; the *incidental* bucket, and the unknown availability of a session that reported no
  `skills_available` (it joins no adoption denominator, however many skills it loaded), are described alongside the
  per-session adoption semantics in
  [`event-streams.md#session-aware-skill-adoption`](../observability/event-streams.md#session-aware-skill-adoption).
  See also [`event-streams.md#agent_exit-records`](../observability/event-streams.md#agent_exit-records) and the
  [audit event log](../observability/event-streams.md#audit-event-log-event_log_path).
- `DASHBOARD_PARALLEL_READS` — default _(unset, off)_. opt-in switch for the Streamlit dashboard's parallel read
  fan-out. `1` / `true` / `on` / `yes` (case-insensitive) flips the dashboard's widget reads from sequential to a
  `ThreadPoolExecutor` (eight workers). Parsed once per Streamlit process, when the page's read-mode owner is first
  imported; the polling loop never reads it.

`ANALYTICS_LOG_PATH`, `ANALYTICS_RETENTION_DAYS`, `ANALYTICS_DB_URL`, `TRACK_SKILL_TRIGGERS`, `TRAJECTORY_LOG_PATH`, and
`TRAJECTORY_RETENTION_DAYS` are parsed by `orchestrator/observability/analytics/environment.py` and bound on
`orchestrator/observability/analytics/settings.py`, the one holder every analytics owner reads them off (the analytics
surfaces own their own configuration rather than the `orchestrator/config` resolver). The holder imports that
configuration first, for the `.env` its import loads and the `LOG_DIR` the default sink lives under, whatever the launch
environment exports. The sync command given both its JSONL path and its database URL, as `--log-path` and `--db-url` or
as `ANALYTICS_LOG_PATH` and `ANALYTICS_DB_URL` exported or set in the `.env`, needs no `REPOS` or clone: where that
configuration refuses, it reads the two without the holder, with the `.env` the configuration loaded before refusing
still applied, so a libpq setting there such as `PGPASSFILE` still reaches the driver. `EVENT_LOG_PATH` is resolved by
the `orchestrator/config` resolver and bound on the config package because the audit event log is a general-purpose
audit surface rather than analytics-specific.

## Analytics dashboard quickstart

The pipeline is opt-in and layered: the orchestrator writes JSONL (`ANALYTICS_LOG_PATH`), a local Postgres aggregates it
(`ANALYTICS_DB_URL`), and Streamlit reads from Postgres. Each layer is independent; the polling loop never touches
Postgres or Streamlit. The sync runs directly from the installed pipx environment; its launch commands and cron
example are in the [operator workflow](../observability/analytics-database.md#operator-workflow). The dashboard needs a
source checkout and the optional `dashboard` dependencies; setup and launch commands are in the
[developer guide](../development.md#analytics-sync-and-dashboard).

For a pipx installation, the JSONL sink defaults to `LOG_DIR/analytics.jsonl`, typically
`~/.local/state/chipping-orchestrator/logs/analytics.jsonl` after package setup. Configure `ANALYTICS_DB_URL` in
`~/.config/chipping-orchestrator/.env` for the installed sync. Give the dashboard checkout the same database URL, and an
absolute `ANALYTICS_LOG_PATH` if testing the sync from source: in its `.env` when no deployment mounts that checkout,
otherwise in the launch environment from a file outside the mounted tree, as the
[developer guide](../development.md#analytics-sync-and-dashboard) shows. The operator provisions the database
following [service layout](../observability/analytics-database.md#service-layout), with its data directory and Compose
settings outside the checkout ([external storage](external-storage.md)).
Replay is idempotent, and relaunching the dashboard never affects workflow progress.

A deployment whose orchestrator runs as the
[agent container service](operations.md#running-the-agent-container-as-a-service) schedules the sync as a container
of its own instead.
[Scheduled sync in a container](../observability/analytics-database.md#scheduled-sync-in-a-container) covers its Compose
service, which mounts the external logs directory read-only and reaches the existing database on its network, the cron
launcher that refuses an overlapping run and records each exit status in a file outside the checkout, save a refusal
that comes before it opens that file, which goes to standard error alone, and the readiness checks the operator runs
before relying on it. The dashboard keeps reading the same database through the port it publishes, and the trajectory
viewer reads `TRAJECTORY_LOG_PATH` in that logs directory directly; neither passes through the sync.

See [analytics database](../observability/analytics-database.md) for the schema and sync internals, and
[analytics dashboard](../observability/analytics-dashboard.md) for the layout and empty/error banners.
