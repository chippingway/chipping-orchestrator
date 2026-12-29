# Analytics database

The local Postgres service (`analytics-db/`) the
[analytics sink](event-streams.md#analytics-sink-analytics_log_path) is replayed into: the compose service and schema
an operator deploys, the endpoint the replay dials, the sync CLI that drives it, and the feedback and cron shape
around it. The JSONL→Postgres replay and the CLI over it are both owned by
`orchestrator/observability/analytics/sync/` and are NOT wired into the polling tick — orchestrator correctness must
not depend on database availability.

The read model over these tables and the Streamlit dashboard above it are on
[`analytics-dashboard.md`](analytics-dashboard.md). Where the sync path sits in the package tree, and what the
package holding it is responsible for, is in
[`architecture/observability-modules.md`](../architecture/observability-modules.md); the knobs themselves are in
[`configuration/observability.md`](../configuration/observability.md).

## Service layout

If you installed with pipx, check the installed version with
`pipx runpip chipping-orchestrator show chipping-orchestrator`. Use the matching `vX.Y.Z` tag (including any prerelease
suffix) when cloning the repository or downloading `analytics-db/compose.yml`, `analytics-db/init/01-schema.sql`, and
`analytics-db/.env.example`, with `analytics-db/storage-migration.sh` when moving a database, preserving that
directory layout, before running the commands below. The installed sync and database schema must agree on columns, so
use files from that release.

[`../../analytics-db/compose.yml`](../../analytics-db/compose.yml) brings up a single `postgres:16` container with
the data directory on a host bind and the init directory mounted read-only. The port binding is pinned to `127.0.0.1`
so the database is unreachable off-host regardless of firewall configuration; re-binding to `0.0.0.0` is
intentionally a code change rather than an env-var change. Credentials default to `orchestrator` / `orchestrator` and
are overridable through the Compose settings (`POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` /
`POSTGRES_PORT`). Copy [`.env.example`](../../analytics-db/.env.example) and edit it before starting the service:
`docker compose` reads `analytics-db/.env` from the compose-file directory, not the orchestrator root, or the file
`--env-file` names in its place. Keeping that file outside the checkout, as
[external storage](../configuration/external-storage.md#database) recommends, keeps the password out of any tree a
deployment mounts.

The data directory is `POSTGRES_DATA_DIR`, a required absolute path outside the checkout and every project mount,
such as `/home/<user>/.local/state/chipping-orchestrator/postgres`. Write it literally
([external storage layout](../configuration/external-storage.md#layout)). Both binds
set `create_host_path: false`, so a missing source fails startup instead of silently creating an empty directory, and
a guard ahead of the image's entrypoint stops the container with status 78, having written or chowned nothing, when
`POSTGRES_DATA_DIR` is relative, the directory holds no database cluster, or its cluster lacks the control file or
holds a file the image's PostgreSQL user does not own. Only the first start of a brand-new
database sets `POSTGRES_INITIALIZE_NEW_DATABASE=yes`, the one value under which the image initializes a directory
holding no cluster, and then only an empty one outside the checkout, symlinks resolved, while the schema directory
holds a non-empty `01-schema.sql` file the image's PostgreSQL user can read; it does not change how a
directory already holding a cluster starts. Remove the setting afterwards. An existing deployment keeps its
data directory: never create a replacement to get past a missing-source or no-cluster error, and move a database
between directories only with the
[migration procedure](../configuration/external-storage.md#migrating-an-existing-deployment). The healthcheck
resolves the name `public.analytics_events` in the configured `POSTGRES_DB` over TCP, so `up --wait` waits out a first
initialization, whose temporary server listens on its socket alone, and a server lacking that database or table never
reports healthy. It checks that name and nothing more: any cluster holding them passes, and the migration's `compare`
and `check-service` are what tie a service to its data.

```sh
cd analytics-db
COMPOSE_ENV=$HOME/.config/chipping-orchestrator/analytics-db.env    # or .env, for analytics-db/.env
mkdir -p "$HOME/.local/state/chipping-orchestrator/postgres"           # operator setup for a new database only
POSTGRES_INITIALIZE_NEW_DATABASE=yes docker compose --env-file "$COMPOSE_ENV" up -d --wait  # first start only
docker compose --env-file "$COMPOSE_ENV" up -d --wait   # start the service on the existing cluster
docker compose --env-file "$COMPOSE_ENV" down           # stop the container; the data directory is preserved
# `down -v` does not remove the host bind directory.
```

Wiping history is the operator's to do: stop the service, empty the data directory, and start it again with
`POSTGRES_INITIALIZE_NEW_DATABASE=yes`.

To apply or re-apply the schema against an already-running compose service:

```sh
cd analytics-db
docker compose --env-file "$COMPOSE_ENV" exec -T analytics-db sh -lc 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /docker-entrypoint-initdb.d/01-schema.sql'
```

### Moving or renaming the checkout

Docker stores absolute bind-source paths in each container. Moving the checkout does not update them, and
`restart: unless-stopped` keeps using the saved paths. Changing the Compose file or its settings takes effect only
after the container is recreated. The data directory lies outside the checkout, so moving the checkout leaves it where
it is; only the init bind follows the checkout.

Stop the service before moving an existing deployment, and keep its Compose settings, which name the data directory.
From the destination checkout, recreate the container to resolve the init bind there:

```sh
cd analytics-db
docker compose --env-file "$COMPOSE_ENV" up -d --force-recreate --wait analytics-db
docker inspect orchestrator-analytics-db --format '{{json .Mounts}}'
```

Check that the data source is still `POSTGRES_DATA_DIR` and the init source names the destination checkout.
`docker compose restart` does not update the mount paths. A deployment whose data directory is still
`analytics-db/data/` inside the checkout moves it out with the
[migration procedure](../configuration/external-storage.md#migrating-an-existing-deployment) rather than with the
checkout.

## Endpoint shape

The sync reads a single libpq URL — `ANALYTICS_DB_URL` (default unset, example
`postgresql://orchestrator:orchestrator@127.0.0.1:5432/orchestrator_analytics`) — rather than separate host / port /
user / password variables. Moving the database off-host later (managed Postgres, a different VM, a unix socket) is a
one-line repoint. Empty value and the sentinels `off` / `disabled` / `none` (case-insensitive) disable the sync,
matching `ANALYTICS_LOG_PATH`.

## Schema

[`../../analytics-db/init/01-schema.sql`](../../analytics-db/init/01-schema.sql) defines:

- **`analytics_events` table.** Columns mirror the JSONL record shape produced by `analytics.build_record`. `ts`,
  `repo`, `issue`, `event` are `NOT NULL`; everything else is nullable so a record of any kind the sink writes is a
  valid row. An `extras JSONB` column captures any field added to `build_record` before the DDL knows about it — the
  opt-in skill fields (`skills_triggered` / `skills_triggered_count` / `skills_available`, the per-load
  `skills_evidence` tier map, the name-to-source-level `skill_levels` map, and the `skills_incidental` /
  `skills_incidental_count` path-only references) are exactly such additions, so they need **zero DDL**: an
  operator-deployed database ingests them the moment
  `TRACK_SKILL_TRIGGERS` is enabled, with no migration and no schema reapply. The `agent_run_budget` family's payload
  is another: `stage` and `agent_role` are already promoted columns, and `phase`, `configured`, `allowance`, `used`,
  `remaining`, `reservation_id`, and `reason` all land in `extras` unchanged
  ([`event-streams.md`](event-streams.md#agent-run-budget-records-both-sinks)). The late size gate's eight families
  are a third, and the one with a test standing over it: `stage` is promoted, and every field of the bounded late
  payload lands in `extras` — the correlating identities, the frozen commits, the measurement, and the per-family
  details, including the `measurement_failure` step and the `detail` line a refused size reading names
  ([`event-streams.md`](event-streams.md#late-split-records-both-sinks)).
  `tests/observability/analytics/sync/test_live_postgres.py` replays one of those records against a real Postgres and
  reads both of those fields back out of the blob, so widening that payload stays an emitter change rather than a
  migration an operator has to apply. The daily terminal-artifact maintenance pass's per-candidate result is a
  fourth, and the smallest: `outcome`, `reason`, `layout`, and the `branch` it carries only where the reason names one
  are all outside the promoted set, so the whole payload rides in `extras`
  ([`event-streams.md`](event-streams.md#terminal_artifact_cleanup-records)). Like the repo-level skill catalog it
  passes no `stage`, so that promoted column is NULL on every one of its rows — which the schema already allows, and
  which the dashboard's stage filter is deliberately asymmetric about
  ([`analytics-dashboard.md`](analytics-dashboard.md#dashboard-orchestratorappsanalytics_dashboardpy)).
  Human-wait transitions (`park_awaiting_human`) are a fifth: the run columns a park shares with `agent_exit` are
  promoted, while its `reason`, `route`, pull request, commit, and the rest of its correlation ride in `extras`, and
  `get_issue_events` reads both back
  ([`event-streams.md`](event-streams.md#analytics-sink-analytics_log_path)).
  The `agent_exit` usage evidence is a sixth: `cost_evidence` and `token_evidence` ride in `extras` verbatim, as the
  objects the sink wrote ([`usage.md`](usage.md#usage-parser)), beside the promoted `cost_usd`, `cost_source`, and
  token columns they qualify — and, unlike the others, the sync also files what they mean in
  [columns of their own](#usage-evidence-columns), since SQL can neither validate nor fold the raw objects. Why an
  unpriced run has no complete amount is a seventh: its `unpriced_reasons` ride in `extras` as the record wrote them,
  with no column of their own and no view or rollup carrying them, and the read model reads them there, entry by entry,
  for the recent-run listing and the count of a window's unpriced runs by model and reason
  ([`analytics-dashboard.md`](analytics-dashboard.md#read-model-orchestratorobservabilityanalyticsquery)). The
  process a run was is an eighth: its `invocation` identity rides in `extras` as the JSONB value Postgres stores for
  the object the record wrote, the same object an observation of its reply carries as `source`, and the recent-run
  listing reads it there; a row an earlier build stored has none
  ([`event-streams.md`](event-streams.md#agent_exit-records)). The context compactions a run observed are a ninth:
  its `compaction_count` and `compaction_coverage` ride in `extras` as the record wrote them, with no column, view,
  or rollup carrying them, and the read model sums them there over a window's runs; a row stored without them, every
  one an earlier build or a run with the trajectory sink off wrote, states no count
  ([`analytics-dashboard.md`](analytics-dashboard.md#read-model-orchestratorobservabilityanalyticsquery)).
  `source_path` / `source_line` are
  forensic context; the authoritative dedup key is `content_hash` — SHA-256 over the canonical (`sort_keys=True`)
  JSON form of the record.
- **Indexes.** A plain (non-partial) unique index on `content_hash` plus `INSERT ... ON CONFLICT (content_hash) DO
  NOTHING` makes repeated sync runs idempotent. Additional indexes cover the expected query dimensions: `ts`; `(event,
  ts)`; `(repo, issue)`; a partial index on non-null `stage`; per-event-kind partial indexes on `(repo, ts DESC)` for
  `event='agent_exit'` and `event='stage_enter'`; and a composite `(event, repo, stage, ts)` index.
- **`analytics_daily_rollup` materialized view.** Keyed on `(day, repo, issue, event, stage, backend, cost_source)` and
  carrying the aggregates the dashboard's window-bounded widgets need without re-scanning `analytics_events`: token
  totals (`total_input_tokens`, `total_output_tokens`, `total_cached_tokens`, `total_cache_read_tokens`,
  `total_cache_write_tokens`), `total_cost_usd`, `duration_s_sum` + `duration_s_count` (so consumers recover
  `AVG(duration_s)` as `sum / count`), `failed_count` (rows with non-NULL non-zero `exit_code`), `timed_out_count`
  (scoped to `event='agent_exit'` with `timed_out=TRUE`), and `event_count`. `day` is `(ts AT TIME ZONE 'UTC')::date`. A
  unique index on the full key (`NULLS NOT DISTINCT`, Postgres 15+) backs the rollup; a `(day, repo)` supporting index
  keeps `WHERE day BETWEEN x AND y` predicates on a range scan. `cost_source` cannot say what a group cost, so the
  [usage evidence](#usage-evidence-columns) rides beside it, every column folding across rollup rows as it folds
  across the runs beneath: one amount per basis (`cost_cli_reported_usd`, `cost_anthropic_estimate_usd`,
  `cost_openai_estimate_usd`, `cost_gemini_estimate_usd`, `cost_unknown_basis_usd`), the `agent_exit` rows counted by
  the completeness each states (`cost_complete_runs`, `cost_incomplete_runs`, `cost_no_usage_runs`,
  `cost_unknown_runs`), every distinct rate-verification date per estimate basis (`anthropic_rates_verified_on`,
  `openai_rates_verified_on`, `gemini_rates_verified_on`, sorted arrays the schema's `analytics_rate_dates` aggregate
  unions, NULL where nothing in the group was priced at a dated row), the summed known non-overlapping `total_tokens`,
  the `cache_tokens_in_total` and `output_tokens_in_total` those known totals hold — so a reader splits them into
  uncached input, output, and cache without stacking cache-inclusive input with the same cache tokens again — and
  `total_tokens_unknown_runs`, the `agent_exit` rows whose total is unknown. A row with no derived evidence counts as an
  `unknown` run with its `cost_usd` summed under the `unknown` basis, as the agent-run view reads it.
- **`analytics_agent_runs` view.** `CREATE OR REPLACE VIEW` over `event = 'agent_exit'` rows that promotes derivations:
  `model` from `COALESCE(models->>0, 'unknown')`, `total_tokens` = the stored non-overlapping total (NULL where it is
  unknown), `total_cache_tokens` = `cached + cache_read + cache_write`, a categorical `review_round_bucket` (`0`, `1`,
  `2`, `3-5`, `6+`), `failed = exit_code <> 0` (NULL preserved), and `has_cost = cost_usd IS NOT NULL` (true for a
  complete cost, `cost_source` in {`reported`, `estimated`}). Raw nullable columns pass through alongside derived ones;
  `cost_source` passes through verbatim. The [usage evidence](#usage-evidence-columns) follows it, appended because
  `CREATE OR REPLACE VIEW` only appends: `cost_completeness`, the five per-basis amounts, the three estimate bases'
  `*_rates_verified_on` arrays, and `token_cache_overlap`, a row with no derived evidence reading as `unknown` with its
  `cost_usd` under the `unknown` basis.

The init script runs once when the data volume is empty. `IF NOT EXISTS` guards plus trailing `ALTER TABLE ... ADD
COLUMN IF NOT EXISTS` / `CREATE UNIQUE INDEX IF NOT EXISTS` for `content_hash` and the usage evidence columns keep it
idempotent for the operator-driven case (`psql -f` against an existing instance) and add those columns to an existing
data volume without dropping or converting data. MV column changes require `DROP MATERIALIZED VIEW
analytics_daily_rollup` followed by a reapply; the sync's refresh hook does NOT recover from a column mismatch.

### Usage evidence columns

`cost_usd` holds a run's complete amount alone and `cost_source` a coarse tag, and neither can say what a sum of them
means: a CLI-reported amount and each provider's API estimate are different things, an unpriced run states no
complete amount while its neighbours do, and a record an earlier build wrote names no basis at all. So for each
`agent_exit` record the sync (`sync/evidence.py`) reads the raw evidence through the readers every usage surface shares
— `usage.cost_evidence.recorded_cost` and `usage.token_evidence.recorded_tokens` ([`usage.md`](usage.md#usage-parser))
— and fills these `analytics_events` columns, NULL on every other event:

- `cost_completeness` — `complete`, `incomplete`, `no-usage`, or `unknown`.
- `cost_cli_reported_usd`, `cost_anthropic_estimate_usd`, `cost_openai_estimate_usd`, `cost_gemini_estimate_usd`,
  `cost_unknown_basis_usd` — each contribution under its own basis, NULL where the cost states none, so a complete
  zero (`0`) stays apart from no amount and an incomplete subtotal keeps the amounts it states while `cost_usd` stays
  NULL.
- `anthropic_rates_verified_on`, `openai_rates_verified_on`, `gemini_rates_verified_on` — an estimate's price-row
  verification dates, sorted and distinct.
- `token_cache_overlap` and `total_tokens` — how the cache counters relate to input, and the non-overlapping total:
  every observed counter once, a cache counter already inside input (Codex's `cached_tokens`) not added again, NULL
  where the evidence leaves it unknown (the cache reads of an Antigravity run an earlier build recorded, whose overlap
  that build left unestablished).

A record without evidence is read as those readers read it: `unknown` completeness with its `cost_usd` under the
`unknown` basis, never a provider's basis inferred from its `cost_source`, backend, or models, and a token total only
where no cache counter is nonzero. Nothing reprices a stored amount or backfills a breakdown. The raw evidence stays in
`extras`, and the record's `content_hash`, and so the replay's dedup, is unchanged by the derived cells. A row an
earlier sync stored before these columns existed carries none of them, and the replay skips its line as already
stored, so nothing re-derives it: the view and rollup read such a row as an `unknown` cost holding its `cost_usd` under
the `unknown` basis, with an unknown token total. The read model's
[cohort and token reductions](analytics-dashboard.md#read-model-orchestratorobservabilityanalyticsquery) are built over
these columns.

### Upgrading an existing database

[v0.15.0](../release-timeline.md#v0150) adds usage evidence columns to `analytics_events`, appends columns to
`analytics_agent_runs`, defines the `analytics_rate_dates` aggregate, and changes the `analytics_daily_rollup`
column list. Stop sync and dashboard processes and use the v0.15.0 schema files before applying the update.
`$COMPOSE_ENV` names the Compose settings, as under [service layout](#service-layout).
Before the first v0.15.0 sync — whose INSERT names the new columns and fails, committing nothing, on a table without
them — reapply the schema, drop the rollup, and reapply again so it is rebuilt with the new columns:

```sh
cd analytics-db
docker compose --env-file "$COMPOSE_ENV" exec -T analytics-db sh -lc 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/01-schema.sql'
docker compose --env-file "$COMPOSE_ENV" exec -T analytics-db sh -lc 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "DROP MATERIALIZED VIEW IF EXISTS analytics_daily_rollup"'
docker compose --env-file "$COMPOSE_ENV" exec -T analytics-db sh -lc 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/01-schema.sql'
```

The first reapply adds the table columns and replaces the agent-run view in place; dropping the rollup loses nothing,
since the second reapply rebuilds it from `analytics_events`. A reapply alone never rebuilds a rollup that already
exists, so the drop is needed whenever the rollup's column list changed — including on a database updated from a
source checkout before the v0.15.0 tag. Until the rollup is rebuilt, the dashboard's overview reads — the
window summary, the window a delta is measured against, and the day series, all in the first wave — name columns it
lacks, so the page stops on its read-error banner before any panel is drawn. Rows already stored keep NULL evidence
columns and read as described above.

[v0.16.0](../release-timeline.md#v0160) changes no table, view, aggregate, or rollup. Its task snapshot, review, and
finding assessment records and the `invocation` and `unpriced_reasons` fields of `agent_exit` ride in `extras`, so a
database already updated for v0.15.0 needs nothing reapplied before the v0.16.0 sync or dashboard reads it.

[v0.17.0](../release-timeline.md#v0170) also keeps the schema and rollup. The `compaction_count` and
`compaction_coverage` fields of `agent_exit` go into `extras`. Rows from v0.16.0 and earlier have no count,
and nothing backfills one. The v0.17.0 Compose file requires an absolute `POSTGRES_DATA_DIR` even for an
existing database. Follow the
[storage migration procedure](../configuration/external-storage.md#migrating-an-existing-deployment) to move a
cluster out of the checkout and verify it before switching services.

## Sync CLI (`orchestrator/observability/analytics/sync/cli.py`)

The packaged sync CLI owns the argument parser, UTC-pinned log formatter, stdout summary, and exit code over the replay
`orchestrator/observability/analytics/sync/run.py` owns. It runs in the pipx environment with the runtime
`psycopg[binary]` dependency; Poetry and the optional dashboard group are not needed. Launch commands and one-off
replay examples are under [operator workflow](#operator-workflow).

**Batched inserts.** Reads `ANALYTICS_LOG_PATH` line by line, accumulates row tuples into a buffer sized by
`sync/ingest.py`'s `BATCH_SIZE` (default 500), and flushes each full batch via `cur.executemany("INSERT ... ON CONFLICT
(content_hash) DO NOTHING", batch)`. A multi-thousand-record replay pays one Postgres round-trip per batch instead of
one per row. A final partial batch is flushed at EOF so the tail still lands. The size is read off the owner as a pass
starts, so a caller that pins a smaller buffer drives the loop that actually runs.

**Pre-check dedup.** Before opening the input file the sync issues a single `SELECT content_hash FROM analytics_events`
and pulls the result into a Python set — every row the sync inserts carries its line's hash — so already-present rows
are filtered out before they enter the batch. Newly queued hashes are added to the same set as the loop iterates, so two
identical records inside one JSONL file are deduped against each other before reaching `executemany`. The pre-check
reads from the unique `analytics_events_content_hash_idx`. The server-side `ON CONFLICT (content_hash) DO NOTHING`
arbiter stays the authoritative dedup backstop for racing concurrent writers.

**Counters.** Per-batch `cur.rowcount` drives the cumulative `inserted` / `skipped_duplicate` totals. Duplicates =
`len(batch) - rowcount` for wire-side skips, plus the pre-skip counter for in-Python skips.

**Malformed-line tolerance.** Blank lines are silently skipped; lines with a JSON syntax error, JSON that decodes to no
object, records missing one of the required (`ts` / `repo` / `issue` / `event`) keys, or carrying an unparseable `ts`
are counted as skipped and logged but never enter the batch buffer. A line that nests past the JSON decoder's depth, or
holds an integer past Python's digit limit, is not skipped: it raises, which rolls the transaction back and fails the
run. The JSONL file is treated as read-only — the sync
never rewrites or truncates it, even when it sees malformed lines. Naive timestamps are interpreted as UTC.

**Transaction shape.** A `psycopg` driver-level error inside a batch flush rolls the transaction back and propagates so
the CLI exits non-zero rather than reporting "success" on a half-inserted run. After the insert transaction commits, the
sync issues `REFRESH MATERIALIZED VIEW analytics_daily_rollup` (non-concurrent) and commits again so the rollup-backed
dashboard widgets catch up. The refresh fires unconditionally on every successful commit — including all-duplicates
and all-malformed runs — so rerunning the sync is the documented recovery path for a stale rollup. A refresh exception
(MV not migrated yet, transient Postgres error, lock-wait timeout) is logged via `log.exception` and swallowed; the
committed inserts are durable, and the next sync's refresh recovers the rollup.

**No-op modes.** Once its path and URL are resolved, `sync_jsonl_to_postgres` is a no-op (no connection attempt, no row
insertion, no error) when it is given no URL and `ANALYTICS_DB_URL` is unset or disabled, when
it is given no path and `ANALYTICS_LOG_PATH` is
explicitly disabled (note that the env var defaults to `LOG_DIR/analytics.jsonl`, so only the empty value or
`off` / `disabled` / `none` turns it off), or when the JSONL file is absent. Where the
orchestrator's configuration refuses, as an installed package's does without a valid `REPOS`, a sync not given both its
path and its URL ([Operator workflow](#operator-workflow)) exits with that refusal before any of these. Where it loads,
the CLI is safe to schedule before the operator deploys Postgres. The driver is `psycopg[binary]`;
the import is lazy inside the connect helper so the module load path remains driver-free for callers that only need
`SyncResult`.

**Module ownership.** Everything above is owned by `observability/analytics/sync/`, split by boundary. `columns.py`
owns the promoted / JSONB / required column inventory and the usage evidence columns derived beside them;
`records.py` owns canonical JSON, `content_hash`, the coercion each required field is narrowed by, and the routing of
everything else into `extras`; `evidence.py` owns what an `agent_exit` record's usage evidence fills on its row;
`rows.py` checks one line's required fields, builds the INSERT, and lays out the positional tuple that fills it.
Those four are
driver-free, so a caller can hash a record or build a row with no psycopg installed. `models.py` owns `SyncResult` and
the mutable tallies behind it, `ingest.py` the pre-check, the in-file skip set, the batched flush, and the progress
and malformed records, `database.py` the lazily imported driver plus the quiet rollback / close and the rollup
refresh, `redaction.py` the credential stripping, `run.py` the resolved request, the no-op gate, the transaction shape,
and `sync_jsonl_to_postgres` itself, and `cli.py` the arguments, the UTC-pinned logging, the stdout summary, and the
exit code. Nothing above them answers for a replay: `cli.py` is the module `python -m` names, and a caller that drives
a run itself names `run.py`.

## Operator feedback

The sync surfaces feedback through one logger and the stdout summary. Every owner under
`observability/analytics/sync/` writes to `orchestrator.analytics.sync`, spelled out literally rather than derived
from the module path, so an operator's log filter keeps selecting the whole replay regardless of which module a line
comes from:

- Every log line is timestamped (UTC, with an explicit `UTC` suffix) via `configure_cli_logging`'s `%(asctime)s`
  formatter and `formatter.converter = time.gmtime`.
- A `connecting to <redacted-url>` / `connection established` pair brackets the connect call so a remote-Postgres
  reachability problem surfaces immediately.
- A `progress lines=N inserted=… duplicate=… malformed=… elapsed=…s` record drops after each batched
  `executemany` flush, so the progress cadence is the 500-row `BATCH_SIZE` itself.
- A final `completed in %.3fs (…)` line carries the wall-clock total.
- The CLI prints a UTC-stamped stdout summary at the end carrying `inserted=` / `duplicate=` / `malformed=` /
  `total_lines=` / `duration_s=`.
- `ANALYTICS_DB_URL` credentials are stripped before logging — both the `user:password@` netloc form and the libpq
  query-string form (`?user=`, `?password=`, `?sslpassword=`, `?passfile=`, compared without case) collapse to `***`.
  Only what the URL parses into those places is covered. A URL whose user or password holds an unescaped `#`, `?`, or
  `/` can log its password, even where a query credential beside it is redacted: percent-encode those characters. A
  keyword/value string can log its password too, and percent-encoding does not help there: write it as a URL.

## Operator workflow

Run analytics sync from the installed poller's pipx environment on whatever cadence you prefer. It reads
`~/.config/chipping-orchestrator/.env` and the process environment; set `ANALYTICS_DB_URL` to the provisioned database's
libpq URL. Given both its JSONL path and its database URL, the sync needs no `REPOS`
([settings](../configuration/observability.md#settings)).
`ANALYTICS_LOG_PATH` defaults to the installed poller's `LOG_DIR/analytics.jsonl`. Use the same service user and any
process/service overrides as the poller. Launch from outside an orchestrator source checkout so Python imports the
installed package:

```sh
cd "$HOME"
"$(pipx environment --value PIPX_HOME)/venvs/chipping-orchestrator/bin/python" \
  -m orchestrator.observability.analytics.sync.cli
```

`--log-path /path/to/rotated.jsonl` and `--db-url postgresql://other/db` override the settings for one-off replays of
archived JSONL files. For local-only Postgres, storing the database password in `.env` as part of `ANALYTICS_DB_URL`
is acceptable: that credential is scoped to the analytics database and never grants write access to GitHub.
The default cadence is operator-chosen because the JSONL sink is already the authoritative analytics surface on disk
— the database is for aggregation and reporting, not durability.

For hourly unattended replay, run `pipx environment --value PIPX_HOME` as the service user and replace
`/absolute/pipx-home` below with that result. Replace `<user>` and adjust the output path if your external log
directory differs from the package setup example. Create the output directory before installing the cron entry:

```sh
mkdir -p "$HOME/.local/state/chipping-orchestrator/logs"
```

Cron does not inherit the poller's systemd `Environment=` or `EnvironmentFile=` settings. Copy any service-only
settings, including `REPOS`, `LOG_DIR`, `ANALYTICS_LOG_PATH`, and `ANALYTICS_DB_URL`, into the installed `.env`, or
uncomment and edit the matching assignments below. The command loads the full orchestrator configuration at startup,
`.env` included. Unless the crontab, the command line, or that `.env` gives both the JSONL path and the database URL,
that configuration's refusal stops it, so `REPOS` must name valid local clones even for analytics sync. Crontab
assignments override `.env`; use literal values and absolute paths because they do not expand `$HOME` or other
variables.

```cron
# Optional overrides: uncomment and match the poller's service environment.
# REPOS=acme/api|/srv/clones/acme-api|main
# LOG_DIR=/home/<user>/.local/state/chipping-orchestrator/logs
# ANALYTICS_LOG_PATH=/absolute/path/analytics.jsonl
# ANALYTICS_DB_URL=postgresql://orchestrator:orchestrator@127.0.0.1:5432/orchestrator_analytics
00 * * * * cd / && /usr/bin/flock -n /tmp/chipping-orchestrator-analytics-sync.lock /absolute/pipx-home/venvs/chipping-orchestrator/bin/python -m orchestrator.observability.analytics.sync.cli >> /home/<user>/.local/state/chipping-orchestrator/logs/analytics-sync.cron.log 2>&1
```

The installed `.env` supplies settings not overridden in the cron environment; the cron command needs no tool checkout.
Rotate the cron log, and stop maintenance jobs as well as the poller before upgrading or replacing their shared pipx
environment.
Source-checkout commands for development are in the [developer guide](../development.md#analytics-sync-and-dashboard).

## Scheduled sync in a container

A deployment whose orchestrator runs as the
[agent container service](../configuration/operations.md#running-the-agent-container-as-a-service) replays its
analytics with [`../../docker/analytics-sync.yml`](../../docker/analytics-sync.yml): an on-demand Compose service,
`sync`, that runs the sync command once in a one-off container of the `runtime` image and is removed when it exits.
[`../../docker/analytics-sync.sh`](../../docker/analytics-sync.sh) checks its settings against the host and Docker and
launches it on a schedule. It is a Compose project of its own: it starts no poller and provisions no database, the
agent service is handed no database setting, and the database stays in the Compose project
[service layout](#service-layout) starts, so a sync that fails stops nothing but itself. Run its commands, like the
agent service's, from a checkout outside every directory a container mounts that only the operator can write.

**What the container gets.** The orchestrator's logs directory, mounted read-only at its own path, the password file,
which Compose binds as a secret, and nothing else of the host: no project directory, clone, home volume, agent sign-in,
provider credential, or GitHub token. Its environment is three settings: `ANALYTICS_LOG_PATH`, the JSONL file inside
that directory; `ANALYTICS_DB_URL`, which the service builds as `postgresql://USER@HOST:5432/NAME?connect_timeout=30`
from the settings below; and `PGPASSFILE`, the libpq password file Compose binds as a secret. The password is in that
file alone, never in a setting, the container's environment, or the service's rendering. With both analytics settings
given, the sync replays even though the orchestrator's configuration refuses a package with no `REPOS`, so the image
needs no `.env`, `REPOS`, or clone. The container joins one network, the database's, which only its own project creates,
and reaches the database there by its alias on the database's own port 5432, not by the port the host publishes. Its
root filesystem is read-only, `/tmp` is a 16 MiB tmpfs, and it holds no capability.

**Settings.** Copy [`../../docker/analytics-sync.env.example`](../../docker/analytics-sync.env.example) to
`~/.config/chipping-orchestrator/analytics-sync.env`, outside every mounted directory, and pass it with `SYNC_ENV`:

- `LOG_DIR` (required) is the `LOG_DIR` the orchestrator's deployment writes, in the
  [external logs leaf](../configuration/external-storage.md); `ANALYTICS_LOG_PATH` is the file inside it, by default
  `LOG_DIR/analytics.jsonl`. Left empty, or set to `off`, `disabled`, or `none`, it turns the replay off, as it turns
  the sink off, and a run imports nothing.
- `ANALYTICS_DB_NETWORK` (required) is the database project's default network, `<project>_default`. Started from
  `analytics-db/` under that directory's name, it is `analytics-db_default`; `docker network ls` lists it.
- `ANALYTICS_DB_HOST` is the alias the sync dials, by default `analytics-db`, the database's Compose service name,
  which stays the same when the container is recreated. `ANALYTICS_DB_NAME` and `ANALYTICS_DB_USER` default to
  `orchestrator_analytics` and `orchestrator`, the database's own defaults.
- `ANALYTICS_DB_PASSFILE` (required) is a libpq password file, mode 0600, owned by the operator, outside `LOG_DIR` and
  every mounted directory, holding the line `analytics-db:5432:orchestrator_analytics:orchestrator:<password>` with
  the database's `POSTGRES_PASSWORD`. Create it empty with `install -m 0600 /dev/null <path>` and write the line with
  an editor, so the password reaches no shell history.
- `SYNC_IMAGE` is the `runtime` image the [image build](../configuration/operations.md#build-an-image) tags, built
  with the operator's IDs so its account reads the password file.
- `SYNC_OUTPUT` is the file each run appends to, by default
  `~/.local/state/chipping-orchestrator/logs/analytics-sync.log`, and `SYNC_LOCK` the lock a run holds, by default
  the output's path with `.lock` appended. Both are absolute paths outside the checkout.
- `COMPOSE_PROJECT_NAME`, `SYNC_CPUS`, `SYNC_MEMORY`, `SYNC_PIDS`, and `SYNC_TMP_SIZE` name the project and bound the
  container.

```sh
settings=$HOME/.config/chipping-orchestrator/analytics-sync.env
SYNC_ENV=$settings docker/analytics-sync.sh check    # refuse what the sync cannot run on
SYNC_ENV=$settings docker/analytics-sync.sh render   # the service as run starts it; it holds no password
SYNC_ENV=$settings docker/analytics-sync.sh run      # one replay, as the schedule runs it
```

`check` refuses a setting it reads a value of that holds a character Compose's JSON rendering escapes: a line break,
another control character below U+0020, a quote, a backslash, or a byte that is not UTF-8. It refuses a logs directory
that is not an existing absolute path, a JSONL file outside it, a password file that is missing, open to its group or
others, which libpq ignores, or inside the logs directory, a database URL or password the settings file sets, a network
Docker has not got, containers on it that Docker cannot all inspect, an alias ending in a dot, which Docker's DNS
answers as the name without it, an alias that is one of the fixed names Docker's `/etc/hosts` gives every container
(`localhost`, `ip6-localhost`, `ip6-loopback`, `ip6-localnet`, `ip6-mcastprefix`, `ip6-allnodes`, or `ip6-allrouters`,
in any case), which the sync container resolves from that file, an alias written as an IPv4 address in any form the
resolver reads as one, which the sync container connects to without asking Docker's DNS, an alias no running container
on that network answers to, more than one answers to, or whose container does not expose port 5432, an image the host
has not got, an output or lock inside the checkout, on the password file, or on the JSONL file the replay reads, whether
by its path, trimmed of the spaces around it, a link, or a hard link, and a JSONL path the importer could read as
another file: one holding such a character, or one beginning or ending with a character other than printable ASCII. A
character the rendering leaves as itself, such as DEL, passes this escape check; the checks a setting meets besides
still apply, so the database user, name, and alias take only the characters the URL reads as themselves, and the JSONL
path has to begin and end with printable ASCII. It compares the alias with each container's names without regard to
case, as Docker's DNS answers them. It reports the one container answering to the alias, and a JSONL path that turns the
replay off. A second container joining the network under the same alias, in any case, which Docker would answer with
either, refuses the next run. The check finds a database URL or password in the settings file only while the launching
shell does not export the same name: Compose reads an exported value in the file's place, which hides the file's from
the check, so keep both out of the file and out of the shell that runs the launcher.

**Scheduling.** Run `run` hourly, at a minute of your choosing, from the operator's crontab:

```cron
SYNC_ENV=/home/<user>/.config/chipping-orchestrator/analytics-sync.env
17 * * * * /opt/chipping-orchestrator/docker/analytics-sync.sh run
```

Cron's default `PATH` has to find `docker` and `flock`; add a `PATH=` line where it does not. Each run takes `SYNC_LOCK`
without waiting, checks, replays, and appends a start line, the check's report, the sync's own log and summary, and an
exit line to `SYNC_OUTPUT`, then exits with the sync's status. A run that finds another holding the lock runs nothing,
appends a `skipped` line, and exits 75. `connect_timeout=30` bounds only establishing the connection: a database the
network neither refuses nor answers fails the run after 30 seconds. Nothing bounds a run once it is connected, so a
server that stops answering keeps that run, and the lock, for as long as the driver waits, and every run scheduled
meanwhile skips. A refused check exits 1 without starting a container. Every exit line other than `exit 0` also goes to
standard error, which cron mails where `MAILTO` is set. A run stopped before it opens `SYNC_LOCK` and `SYNC_OUTPUT`, for
want of `flock`, a readable settings file, or settings Compose can read, or for a setting holding an escaped character,
a JSONL path the importer could read as another file, or an output or lock the check refuses, writes neither: it exits 1
and says why on standard error alone. Every other refusal, such as a JSONL path outside the logs directory or an alias
no container answers to, comes after the run takes the lock and writes its start line: the refusals go to `SYNC_OUTPUT`,
and standard error gets only the exit line. Each run opens `SYNC_OUTPUT` anew, so rotating it by renaming between runs
loses nothing. Stop the schedule before replacing the image or the checkout it runs from.

**When the database is down.** A stopped database leaves its network, so the next run's check refuses the alias and
exits 1; a database that refuses the connection or the password fails the sync itself, which exits 1 with the
driver's error. Either way the failure is in that run's exit status, its output, and standard error, and nowhere
else: the agent service polls on, appending to the JSONL file. The first run after the database returns replays every
record the file still holds, which is idempotent, so it catches up on what it missed as far as the file reaches: the
polling loop keeps pruning records older than `ANALYTICS_RETENTION_DAYS` while the database is down, and a record
pruned before the database returns is never imported.

**Dashboard continuity.** The dashboard keeps reading the same database through its own `ANALYTICS_DB_URL`, the
loopback port the database publishes, as the [developer guide](../development.md#analytics-sync-and-dashboard)
launches it; the sync's alias resolves only on the database's network, so neither URL replaces the other. New records
appear once the next scheduled run commits and refreshes the rollup. Trajectories never pass through the sync: the
trajectory viewer reads `TRAJECTORY_LOG_PATH` directly, so a container deployment that enables that sink points the
viewer at the same absolute path inside its external logs directory, which the agent service mounts at its own path
([trajectory viewer](../development.md#trajectory-viewer)).

**Readiness and the operator's checks.** The repository's tests run the service, the launcher, and the replay
against disposable databases, networks, and logs:
[`test_analytics_sync_compose.py`](../../tests/repository/test_analytics_sync_compose.py) renders the service and
reads the settings example with the Compose CLI alone;
[`test_analytics_sync_launcher.py`](../../tests/repository/test_analytics_sync_launcher.py) runs `check` and `run`
against a stand-in for the daemon, with Compose and `flock`; and
[`test_analytics_sync_live.py`](../../tests/repository/test_analytics_sync_live.py) checks the alias against real
containers and, with `IMAGE_BUILD_TESTS=1`, replays into a disposable database from the built `runtime` image. Each
skips without what it needs. Nobody has run them against a production host; these steps are the operator's. The
container deployment is ready when the
[external storage migration](../configuration/external-storage.md) is verified, every agent CLI signs in and resumes
after the container is recreated
([what the operator confirms](../configuration/operations.md#what-the-operator-confirms)), the outbound policy's
[probes](../configuration/operations.md#verify-it-then-start-the-service) pass on the host, every repository is listed
in exactly one poller ([cutover](../configuration/operations.md#cutting-a-repository-over)), and analytics reaches the
existing database through this service. To schedule it in production:

1. Point `LOG_DIR` at the relocated logs directory the external storage layout established, the agent service's own
   `LOG_DIR`, never a directory inside a checkout, and confirm `check` passes, naming the database's container.
2. Read `render`'s output, the service as Compose renders it: one read-only bind of that directory, the password
   file's secret, and an environment of `ANALYTICS_LOG_PATH`, `ANALYTICS_DB_URL`, and `PGPASSFILE`, with no password
   in it. Give `render` no option that prints Compose's interpolation environment instead, such as `--environment`,
   which prints every variable the shell exports, a credential included. Then confirm what a one-off container is
   actually given, printing its mounts and its variables' names but no value, from the checkout and with the same
   settings file:

   ```sh
   settings=$HOME/.config/chipping-orchestrator/analytics-sync.env
   docker compose --env-file "$settings" -f docker/analytics-sync.yml \
     run --detach --rm --no-deps --name analytics-sync-inspect --entrypoint sleep sync 120
   docker container inspect --format \
     '{{range .Mounts}}{{.Type}} {{.Source}} -> {{.Destination}} rw={{.RW}}{{"\n"}}{{end}}' analytics-sync-inspect
   docker container inspect --format \
     '{{range .Config.Env}}{{index (split . "=") 0}}{{"\n"}}{{end}}' analytics-sync-inspect
   docker rm --force analytics-sync-inspect
   ```

   It lists two binds, both `rw=false`: the logs directory at its own path and the password file at
   `/run/secrets/analytics-db-pgpass`. The names are `ANALYTICS_LOG_PATH`, `ANALYTICS_DB_URL`, and `PGPASSFILE` beside
   the image's own, such as `PATH` and `PYTHON_VERSION`, with no token or password among them. The container runs
   `sleep` in place of the sync, so it reads nothing and connects nowhere.
3. Install the cron entry, and after its first run read the exit line and summary in `SYNC_OUTPUT`; a second run
   over unchanged input inserts nothing and reports each valid record the first imported as a duplicate, while blank
   lines are skipped and malformed ones counted as malformed in both.
4. Record the runtime image's ID, which `check` reports, beside the agent image's and CLI versions.

## Review usefulness read

`get_review_usefulness`, defined on `orchestrator/observability/analytics/query/usefulness_reads.py`, links the
[task snapshot](event-streams.md#task-snapshot-records), [review batch](event-streams.md#review-batch-records), and
[finding assessment](event-streams.md#finding-assessment-records) records the sync replayed, their diagnostics, and the
`agent_exit` row of every process they name. Like every read but the two whole-database ones, it takes a
`WindowFilters` and, as a keyword, the `ReadConnection` it runs on, which defaults to the configured database. It
narrows by the filters' `start`, `end`, `repo`, and `issue`, refuses an event or stage selection with `ValueError`,
since it pins the events it scans, and, once the configuration resolves, answers the empty model without dialing when
it has neither a `conn` nor a URL:

```python
from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.analytics.query.usefulness_reads import get_review_usefulness

read = get_review_usefulness(WindowFilters(repo="acme/api", issue=42))
for rubric in read.rubrics:
    print(rubric.rubric_version, dict(rubric.scores), rubric.delivered, rubric.scored, rubric.unscored)
```

Nothing in the polling process imports it, so no score, cost, or count it answers decides anything
([C-12](../contracts.md#c-12-observation-and-the-audit-recovery-exception)). It uses the existing schema: two scans of
`analytics_events`, linked in Python.

- **The scans.** The first reads the five observation events in the selected window, repository, and issue, oldest
  first, each with the `repo` and `issue` it was stored under. The second reads the `agent_exit` rows whose
  `extras->'invocation'` equals the `extras->'source'` of one of those records, compared as stored JSONB values. A run
  is joined wherever the records in the window name it, so the run scan is not bounded by the window. A row an earlier
  build stored with no `invocation`, or with one only as a JSON string, joins nothing. Where two rows name one
  process, the first is kept.
- **Reviews.** `reviews` holds one `ReviewOccurrence` per `review_ref` within the `repo` and `issue` columns its rows
  were stored under, in the order its batches and findings were first recorded, then each review only a response names,
  in response order, however early that response was recorded. The receipt digest names no repository, so the same
  receipt in a fork or another issue is another review, with its own batches, findings, and responses. Its verdict,
  head, pull request, declared `count`, and `omitted` come from its first batch recorded with no failed step, else its
  first batch stating a count, so a retry supplies the count a batch whose reading failed could not, else its first
  batch. `batches` counts every batch, and `diagnostics` lists every batch's. Its findings are kept once per
  `finding_ref`, ordered by position, so the same words in another round stay another finding. It also holds the
  reviewers that recorded it, the responses naming it, and the task snapshots whose `task_ref` matches its own. A review
  no batch arrived for is listed with `batches` of zero and keeps whatever its surviving records name: the findings that
  arrived, the task snapshots their `task_ref` matches, and the head and `pr_number` read off the first score naming it,
  which records the subject of the request it answered. Its verdict, `count`, and `omitted` stay unknown.
- **Responses.** `responses` holds one `ReviewResponse` per process a synced `finding_assessment` record or an included
  `finding-assessments` diagnostic names: those records, apart from an `unrequested` diagnostic, which answers no
  request. A valid reply that records nothing, such as `{}` answering a request that numbered no finding, stays outside
  `responses`, and its run enters `runs` and `run_totals` only where another selected observation names it. Its review
  is the one its scores name, or the one a diagnosed finding's reference names, in the repository and issue its rows
  were stored under. A response whose line was refused whole (for example `missing`) names none, and the read does not
  guess one. Its `task_ref` is the one the answering run's records were stamped with, which names that run's task
  snapshot even where nothing of the review it answers arrived; the reviewed report's stamp is the review's own
  `task_ref`, unknown for a review no batch or finding of arrived, and the two can differ. `delivered` is the count its
  diagnostics record, else the `count` of its review's counting batch, else unknown. Each repeated answer to one review
  is its own response. A line refused whole is read as a response even where no request was delivered: two lines nobody
  asked for earn `duplicate` rather than `unrequested`, as a repeated line answering a request that delivered no finding
  does. So `responses`, the `None` rubric group, and `unlinked_responses` can include such diagnostic-only attempts:
  their diagnostic counts no delivered finding, and the records do not say whether any request was delivered.
- **Diagnostics.** `diagnostics` lists every current `observation_diagnostic` record and every diagnostic a current
  review batch carries, in record order. Each keeps the `task_ref` its record was stamped with, which is all a refused
  task snapshot leaves of its task. A batch's diagnostic has `kind` `review_batch`, the reviewer as its `source`, and
  the `review_ref` its batch names, `None` where that reference failed to compute.
- **Scores by rubric version.** `rubrics` holds one `RubricScores` per `rubric_version`, ascending, with the responses
  whose scores name no one version last under `None`. Each holds its score distribution (`scores`, and `scored` summed
  over it), `responses`, `delivered` and `unscored` summed over the responses whose delivered count is known,
  `unknown_delivered` for the rest, `truncated` explanations, and `incomplete` responses. `unscored` counts the
  delivered findings that have no synced valid score: one the reply left unscored or scored invalidly, and one whose
  score was lost in a partial write before the sync.
- **Collection gaps.** `gaps` counts what could not be linked:
  - `orphan_reviews`: reviews no batch arrived for.
  - `incomplete_reviews`: reviews holding fewer findings than their counting batch declared and did not omit, or
    whose every batch records a failed step (`parse_failed`, `redaction_failed`, or `serialization_failed`).
  - `incomplete_responses`: responses whose recording failed a step before the append, or whose scores and diagnostics
    name fewer findings than were delivered, as a partial append leaves them. Where the delivered count is unknown, a
    score still proves its item and every one before it was delivered, since the recording writes a score or a
    diagnostic for each: records naming fewer findings than the highest item a score names count too, while `delivered`
    stays unknown. Unless a recording step failed, a response whose line was refused whole (`missing`, `malformed`,
    `unsupported`, `misplaced`, `duplicate`, or `oversized`) is not counted: its one diagnostic accounts for every
    delivered finding though it names none.
  - `unlinked_responses`: responses naming no review, diagnostic-only attempts that may have answered no request
    included.
  - `unreferenced_batches`: batches whose `review_ref` failed to compute.
  - `unreadable`: other current records lacking a field their link needs, such as a `source` that is not the object
    the writer writes.
  - `unsupported`: records at any `observation_version` other than `1`, which are counted and never read.
- **Runs.** `runs` lists every process the current records name, once each, in the order first named, with the role,
  duration, exit code, timeout, token total, input and output token counts, and stored cost its own `agent_exit` row
  states. A process with no joined row reads as `recorded=False` and states nothing. `run_totals` folds each process
  once, however many findings, scores, or diagnostics it wrote. Its `invocations` counts every named process, a
  process with no joined row included, and `recorded` only the joined ones. The cost cohort, the known tokens beside
  the runs whose total is unknown, the duration, and the runs that failed or timed out are folded from the joined
  runs alone. Cost, tokens, duration, and exit status stay on the run. No score is priced, and no run is split across
  findings.

**Coverage limits.** Every count is over the records the selection holds. An answer recorded after `end` is missing from
its review. A review whose batches were all recorded before `start` is listed as an orphan review, counted in
`orphan_reviews`, only where a selected finding or response still names it: a score, or a diagnosed finding's reference.
An answer refused whole (for example `missing`) names no review, so it counts in `unlinked_responses` instead, and a
review no selected record names is not listed at all. So select by `repo` and `issue`, or by a window wider than the
review cycles being studied. `unscored` is a collection count, not a judgment: a score lost in a partial write counts
there beside a finding the developer left unscored. A process with no joined `agent_exit` row, one an earlier build
recorded with no `invocation` included, still counts in `run_totals.invocations` but not in `recorded`, and adds nothing
to the cost, token, duration, or failure totals; its run is not inferred from a session, review round, or issue. A
finding past the 20 a batch records is in `omitted`, and its text is lost. A finding text past 6,000 characters and an
explanation past 1,000 are cut, and the stored `chars` and `truncated` fields say so. Only `observation_version: 1` is
read; another version stays `unsupported` until this read is taught it.

**Comparing with human ratings.** Compare a sample of the developer's scores with human ratings under the same rubric:

1. Read the selection and keep the scores of one `rubric_version`. Use only responses that are not `incomplete`, and
   take one response per review so a repeated answer does not weigh twice.
2. Pair each kept score with the finding and the task it was given against. Exclude every score that cannot be
   paired, and count the exclusions by reason:
   - **Finding.** Find the review in `reviews` with the response's `repo`, `issue`, and `review_ref`, and in its
     `findings` the one whose `finding_ref` equals the score's. Its `text` is the finding. Where that text was cut or
     dropped, use the item at the score's `position` in the feedback post on the review's `pr_number`. A score whose
     finding record did not arrive, or whose cut text has no `pr_number` to recover it from, cannot be paired. An
     orphan review is paired the same way from the findings, task snapshots, and `pr_number` its surviving records
     name; a response to one none of whose finding records arrived is excluded.
   - **Task.** The review's `task_ref` names `<repo>#<issue>@<requirements revision>`, the revision its report was
     stamped with. A linked snapshot shares that stamp but can have been handed other requirements, as a retry handed
     an edit is while its report keeps the pinned revision. Use the description of a snapshot in the review's
     `snapshots` only where its `requirements_revision` equals the revision `task_ref` names. Without one, use the
     issue only where its title, body, and thread as they stood can be reconstructed and reproduce that exact
     revision, the fingerprint `IssueRequirements.revision` in `orchestrator/workflow/engine/prompt_context.py`
     computes. A review with no `task_ref`, or whose task matches that revision neither way, cannot be paired.
3. Draw the sample at random from the paired scores, stratified by score, so the rare scores are rated too.
4. Give each rater the paired finding text and task, and the rubric that version names. The rubric is spelled in
   `orchestrator/workflow/engine/prompt_notes.py` and changes meaning only with a new `rubric_version`. Withhold the
   developer's score and explanation.
5. Have each rater score every finding from 1 to 5 on that rubric, without conferring.
6. Report exact agreement, agreement within one point, and a quadratically weighted Cohen's kappa for the ordinal
   scale, with a confusion matrix. Report the sample size, the exclusions by reason, and the gaps of the selection
   it was drawn from.
