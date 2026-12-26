---
description: Where the analytics database, logs, and backups live outside a checkout, and how an operator moves them.
---
# External storage

The analytics database and the orchestrator's logs are runtime state. Keep them, and their backups, outside every
source checkout, worktree root, and directory an agent or an agent container's project mount can reach: a tree that
holds them hands the database, its password, and the issue and repository text in the logs to whatever that tree is
shared with. This page names the settings that place them, the layout the examples assume, the procedure that moves an
existing deployment's database and logs out of a checkout with evidence that nothing was lost, and the rollback
before and after the moved storage takes new writes.

## Who runs it, and what it gates

Only the operator performs the live migration, changes service files outside the repository -- systemd units,
crontabs, logrotate stanzas, and the settings files under `~/.config` -- and handles raw database directories. Agents
never access `analytics-db/data/` or the external data directory, and never run these steps against a live service.
The repository's own checks rehearse them on disposable containers and temporary directories instead
(`tests/repository/test_analytics_restore_rehearsal.py`).

**The storage gate.** Two things wait for the operator's confirmation that the database, its backups, and the logs
are active at their external locations, and that no retired copy of them -- the old `analytics-db/data/` directory,
old logs and their rotations, archives, or backups -- remains under the tree to be mounted:

- mounting any directory tree that contains this checkout or its runtime data into an agent's environment;
- cutting this repository over to such a deployment.

The confirmation is the operator's own: agents do not traverse the protected directory to prove it empty. A rollback
that brings the database or the logs back into the checkout closes the gate again, until the storage is external
once more and the operator confirms it again. Nothing else waits: other implementation work may merge, and a
deployment whose project directory lacks this checkout may be tried, before the confirmation.

## Layout

Any absolute paths outside every checkout and project mount work, as long as each consumer names the same ones. The
examples use one state tree for the service user:

```text
~/.config/chipping-orchestrator/
    .env                 installed poller settings, which package setup writes
    analytics-db.env     Compose settings: POSTGRES_DATA_DIR and the database credentials
~/.local/state/chipping-orchestrator/
    postgres/            POSTGRES_DATA_DIR, the PostgreSQL cluster
    logs/                LOG_DIR: orchestrator.log, analytics.jsonl, opt-in sinks, cron and maintenance output
    archives/            rotated or archived JSONL kept for one-off replays
    backups/             logical backups, migration evidence, and log manifests
```

The orchestrator's `.env` files and crontab assignments expand neither `$HOME` nor `~`. Compose interpolates `$HOME`
in its settings file, unless it is single-quoted, but a `~` reaches the start guard, which refuses it as relative.
Write literal absolute paths, `/home/<user>/...`, in all of them.

## Settings

### Database

- `POSTGRES_DATA_DIR`, in the Compose settings, is required: an absolute path to an existing directory. Compose binds
  it as the cluster's directory and never creates it. Unset, the Compose file does not render; a missing directory
  fails before the container exists; a relative path, a directory holding no cluster, and one whose cluster lacks its
  control file or holds a file the image's PostgreSQL user does not own stop the container with status 78 before
  anything is written or changes owner.
- `POSTGRES_INITIALIZE_NEW_DATABASE=yes` is for the first start of a brand-new, empty database only; remove it
  afterwards. A directory holding no cluster becomes a new database only when it is empty and outside the checkout,
  through symlinks too, and the schema directory holds a non-empty `01-schema.sql` file the image's PostgreSQL user
  can read; a filesystem mounted inside the
  checkout is not detected. A directory holding a whole cluster the image's PostgreSQL user owns starts with the setting
  or without it, inside the checkout too, as a rollback to the old directory needs. An existing database moves with the
  [procedure below](#migrating-an-existing-deployment), never by starting the service on an empty directory or by
  copying raw files.
- The port is still published on `127.0.0.1` alone, the schema directory is still mounted read-only, and neither bind
  creates its source. The health probe only resolves the name `public.analytics_events` in the configured
  `POSTGRES_DB`: a server lacking that database or table never reports healthy, but any cluster holding them does.
  The migration's `compare` and `check-service` are what tie a service to its data.
- Keep the Compose settings outside the checkout as well. Copy
  [`analytics-db/.env.example`](../../analytics-db/.env.example) to
  `~/.config/chipping-orchestrator/analytics-db.env` with mode 0600, and pass it to every Compose command:
  `--env-file` replaces `analytics-db/.env`. A checkout no deployment ever mounts can keep the gitignored
  `analytics-db/.env` instead; in a tree that is to be mounted, move an existing one out before it is mounted, as
  [step 9](#9-retire-the-old-storage) does.

```sh
cd /path/to/chipping-orchestrator/analytics-db
docker compose --env-file "$HOME/.config/chipping-orchestrator/analytics-db.env" up -d --wait
```

- A changed bind takes effect only when the container is recreated with `up -d --force-recreate`;
  `docker compose restart` and `restart: unless-stopped` keep the saved paths.

### Logs and sinks

- `LOG_DIR` holds `orchestrator.log` with its rotations and, by default, `analytics.jsonl`. Package setup already
  writes an absolute `LOG_DIR` under `~/.local/state/chipping-orchestrator/logs` into the installed `.env`; edit that
  line rather than add another. A source checkout defaults to `<checkout>/logs`: set `LOG_DIR` in the checkout's
  `.env`, or in its development unit's `Environment=`.
- `ANALYTICS_LOG_PATH` unset follows `LOG_DIR`. An explicit path stays where it names until you change it, and an
  empty value or `off` / `disabled` / `none` keeps the sink off: moving `LOG_DIR` never turns a disabled sink on.
- `EVENT_LOG_PATH` and `TRAJECTORY_LOG_PATH` are opt-in. Unset, they stay off, and neither follows `LOG_DIR`; when
  set, give each an absolute external path. Move the event log with every rotated copy, beside it and readable: a
  base-rewrite finish still to retry reads them
  ([C-12](../contracts.md#c-12-observation-and-the-audit-recovery-exception)).
- `ANALYTICS_RETENTION_DAYS` and `TRAJECTORY_RETENTION_DAYS` keep their values; moving a file changes nothing about
  what retention keeps.
- Point the logrotate stanzas, the
  [analytics sync cron entry](../observability/analytics-database.md#operator-workflow),
  the [trajectory mirror and prune jobs](../observability/trajectories.md#trajectory-operator-workflow), and every
  dashboard or maintenance output redirect at the external directories, and keep the scripts those jobs run outside the
  checkout too.
- A source checkout, whether it runs a poller or is a [tools checkout](../development.md#analytics-tools), keeps its
  settings in its own `.env`, inside its tree: name the external paths there. `ANALYTICS_DB_URL` carries the database
  password, so when the checkout lies in a tree a deployment mounts, set it in the launch environment instead -- a
  unit's `EnvironmentFile=` outside the tree, or the [dashboard launch](../development.md#analytics-sync-and-dashboard)
  that reads it from a file there -- which wins over `.env`, and delete it from the checkout's `.env` before the tree
  is mounted.

`tests/runtime/test_logs.py` holds a fresh process to this: the runtime log and the default analytics sink follow
`LOG_DIR`, explicit paths stay where they name, a disabled sink stays off, the opt-in sinks stay unset, and both
retention windows keep their defaults.

## Migrating an existing deployment

Update the checkout to a release that carries this procedure first; a package installation fetches that release's
`analytics-db/` files as [service layout](../observability/analytics-database.md#service-layout) describes. The
running service keeps its saved configuration until it is recreated, so the update changes nothing before step 7.

The steps run [`analytics-db/storage-migration.sh`](../../analytics-db/storage-migration.sh) from the checkout being
migrated. It reaches each cluster only through PostgreSQL's clients inside its container, over `docker exec`: it reads
no cluster's files, and never writes the source cluster; only a rollback's `start-cluster` serves an old directory
again, for the replay into it. It prints no password, container environment, or log content, refuses to put a
backup, evidence, a manifest, or a new data directory inside the checkout, and exits nonzero, naming the reason, on
any failure. Set the shell up once, as the service user:

```sh
CHECKOUT=/path/to/chipping-orchestrator
MIGRATE=$CHECKOUT/analytics-db/storage-migration.sh
STATE=$HOME/.local/state/chipping-orchestrator
COMPOSE_ENV=$HOME/.config/chipping-orchestrator/analytics-db.env
RUN=$STATE/backups/migration-$(date -u +%Y%m%dT%H%M%SZ)
PYTHON=$(pipx environment --value PIPX_HOME)/venvs/chipping-orchestrator/bin/python
mkdir -p "$RUN/evidence"
```

`PYTHON` is the installed package's interpreter; a source deployment sets `PYTHON=$CHECKOUT/.venv/bin/python`.

### 1. Take an inventory

```sh
"$MIGRATE" inventory orchestrator-analytics-db > "$RUN/evidence/inventory-discovery.tsv"
```

This inventory is for discovery, taken while writers may still run; [step 2](#2-stop-the-writers) takes the baseline the
cutover is checked against. It records the container's name, image and image ID, state, restart policy, Compose project,
networks, published ports, and mounts; the server version; the bootstrap role; every role's attributes, without
passwords; each database with its owner and size; the tablespaces; and per database the extensions and an exact row
count of every table and materialized view. The backup carries neither `postgres` nor `template1`, nor any other
template database or database that refuses connections, so it refuses a tablespace beyond the defaults, an owner other
than the bootstrap role of, or a grant on, `pg_default` or `pg_global`, neither of which the globals carry, any such
other database, a large object, anything a schema-only dump finds, or a missing schema or extension in `postgres` or
`template1`; extend the procedure for those before going on.

Record where the logs are written and read, by path only, in the poller's own environment:

```sh
cd / && "$PYTHON" -c '
from orchestrator import config
from orchestrator.observability.analytics import settings
for name in ("LOG_DIR", "EVENT_LOG_PATH"):
    print(name, getattr(config, name))
for name in ("ANALYTICS_LOG_PATH", "TRAJECTORY_LOG_PATH", "ANALYTICS_RETENTION_DAYS", "TRAJECTORY_RETENTION_DAYS"):
    print(name, getattr(settings, name))' > "$RUN/evidence/log-settings.txt"
```

Add any setting the poller's unit passes through `Environment=` to that command's environment. List the crontab
lines, units, logrotate stanzas, scripts, and dashboard launches that read or write those paths or the database, noting
paths rather than credential values such as `ANALYTICS_DB_URL`, and every file in the checkout's log directories
without reading it, for example `find "$CHECKOUT/logs" -printf '%y %P %s\n' | sort`.

### 2. Stop the writers

**1.** Stop and hold every poller with its agents as [stop and hold every
poller](operations.md#stop-and-hold-every-poller) describes, and wait until no agent child remains.

**2.** Suspend every job that writes these logs or the database: the analytics sync, trajectory mirror and prune,
logrotate for these files, and any backup job. Stop the dashboards and the trajectory viewer.

**3.** Replay the last records into the source, so the database holds every record of the analytics file the sync
accepts. Run it with the settings the [analytics sync job](../observability/analytics-database.md#operator-workflow)
runs with: its cron assignments, such as `ANALYTICS_DB_URL` and `ANALYTICS_LOG_PATH`, override `.env` and may be the
only place one is set, so export them in this shell first, or name the source with `--db-url` and its password in
`PGPASSWORD`, as [step 5](#5-verify-the-copy) does:

```sh
cd / && "$PYTHON" -m orchestrator.observability.analytics.sync.cli
```

Check its summary before going on. With the analytics sink enabled and its file holding records, `total_lines=` is above
zero and `inserted=` counts the records the source lacked. `total_lines=0` there, or a log line saying `ANALYTICS_DB_URL
not configured`, means it found no file or no database and replayed nothing: correct the settings and run it again. A
file retention or rotation left empty reads `total_lines=0` as well; `wc -l` on the file the sync job names tells the
two apart, and an empty one leaves nothing to replay here or in step 5, so any rotated or archived copy holding records
is replayed deliberately as below.

Each line that is not blank counts once, under `inserted=`, `duplicate=`, or `malformed=`. A malformed line -- not JSON,
not an object, or missing `ts`, `repo`, `issue`, or `event` -- is skipped and stored in no cluster, and the sync names
it in a warning, `analytics_sync: skipping line N (reason) in PATH`. So a replay covers the records the sync accepts,
not every line: with `malformed=` above zero, keep those warnings with the evidence and look at each named line before
taking the replay as complete. The database never held such a line, so the migration carries it only in the log copy of
[step 6](#6-copy-the-logs), and every later replay of the same file skips it again.

Then take the quiescent inventory step 7 compares against:

```sh
"$MIGRATE" inventory orchestrator-analytics-db > "$RUN/evidence/inventory-before.tsv"
```

With the analytics sink disabled the replay reads nothing and reports `total_lines=0`, even where an analytics file
written before the sink was disabled is still kept. To carry that file's history, replay it into the source deliberately
before the inventory with `--log-path /absolute/path/analytics.jsonl`, which reads the file it names whatever the
settings say, and check its summary the same way. Otherwise leave it unreplayed; step 5 then has nothing to replay.

Nothing may write the database or the logs again until step 8, so the counts and checksums below stay comparable.

### 3. Back up

```sh
"$MIGRATE" backup orchestrator-analytics-db "$RUN/database"
```

It writes, at mode 0600, `globals.sql` -- roles, memberships, and password verifiers, from
`pg_dumpall --globals-only` -- and one custom-format `<database>.dump` per database other than `postgres`, each read
back with `pg_restore --list`, beside the bootstrap role's name, the server version, the database list, and
`SHA256SUMS` over all of them. Keep the backup outside every project mount until the rollback window you set ends.

### 4. Restore into a separate destination

Create the new data directory empty, and restore into a throwaway container of the source's own image on a free
loopback port:

```sh
mkdir -p "$STATE/postgres"
IMAGE=$(docker inspect --format '{{.Image}}' orchestrator-analytics-db)
"$MIGRATE" restore "$IMAGE" "$STATE/postgres" "$RUN/database" analytics-db-restore 5433
```

The restore checks `SHA256SUMS` first, and refuses a data directory that is not empty or a container name in use. It
initializes the cluster with the source's bootstrap role under a throwaway password, refuses a different major
version, and applies the globals in one transaction with exactly one line left out: the bootstrap role's
`CREATE ROLE`, which initialization already ran. The `ALTER ROLE` after it restores the source's password. Each
database is then restored with `pg_restore --create --exit-on-error`; any error stops the restore. The schema scripts
never run over it: this container does not mount them, and the Compose service started on the directory later finds a
cluster and skips them. The image's entrypoint makes its PostgreSQL user, uid 999, own the directory.

### 5. Verify the copy

```sh
"$MIGRATE" compare orchestrator-analytics-db analytics-db-restore "$RUN/evidence"
```

It writes a fingerprint of each cluster, `source.fingerprint` and `destination.fingerprint`, and their
`fingerprint.diff`, and exits 1 on any difference. A fingerprint holds the roles with their attributes, memberships, and
role-wide settings; each role's password verifier by digest; the databases with their owners, encodings, locales, and
privileges; the client authentication rules; every setting changed from its default as the compare's own session in
`postgres` reads it; and per database the schemas present with their owners and privileges, the schema with owners and
grants, the extensions with their owners, each sequence's position, each large object's owner, privileges, and content
digest, and every table's and materialized view's row count and content digest. The destination's materialized views are
refreshed first, which shows the daily rollup rebuilds. A dump does not carry an extension's owner, so the restore
leaves every extension to the bootstrap role, and an extension another role owns fails the compare: this procedure does
not carry it. Nor does it carry the privileges of the `postgres` database, which the restore leaves at their defaults,
so a source that revoked every one of them fails the compare too.

The settings it compares leave out three kinds. A setting one database carries with `ALTER DATABASE ... SET` is not
read, nor one a role carries in one database with `ALTER ROLE ... IN DATABASE ... SET`. And the compare's session
sets some settings for itself, so that both clusters print values alike -- among them `TimeZone`, `DateStyle`,
`IntervalStyle`, and `extra_float_digits` -- which hides a cluster-wide value of each. Check those by hand in both
containers before every switch, a rollback's included: `\drds` in `psql` lists the first two kinds, and
`SHOW TimeZone` and the like read the third where the source changed them.

A replay into the copy of the analytics file step 2 replayed into the source -- the `ANALYTICS_LOG_PATH`
`log-settings.txt` shows, or the kept file replayed there deliberately -- then has to find every record already
there, and the dashboard's overview has to read the same from both clusters. Use your own role, database, and source
port; the password is the analytics role's:

```sh
ANALYTICS_FILE=/absolute/path/analytics.jsonl   # the file step 2 replayed into the source
read -rs PGPASSWORD && export PGPASSWORD
cd / && "$PYTHON" -m orchestrator.observability.analytics.sync.cli --log-path "$ANALYTICS_FILE" \
  --db-url postgresql://orchestrator@127.0.0.1:5433/orchestrator_analytics
"$PYTHON" -c '
import sys
from orchestrator.observability.analytics.query import rollup_reads
from orchestrator.observability.analytics.query.requests import ReadConnection
source, copy = (rollup_reads.get_summary(connection=ReadConnection(db_url=url)) for url in sys.argv[1:])
print(source, copy, sep="\n")
sys.exit(source != copy)' \
  postgresql://orchestrator@127.0.0.1:5432/orchestrator_analytics \
  postgresql://orchestrator@127.0.0.1:5433/orchestrator_analytics
unset PGPASSWORD
```

The sync's summary reads `inserted=0` with a `duplicate=` count above zero: it read the file and found each record
it accepts in the copy, and its `malformed=` matches step 2's, lines no cluster holds that step 2's warnings
account for. A summary reading `total_lines=0` read no records -- the path is wrong or missing, or the file is empty,
which `wc -l "$ANALYTICS_FILE"` tells apart -- and proves nothing; with an empty file the compare and the summary check
are the evidence. Name no other file: `--log-path` reads the file it names whatever the settings say, so a file step 2
did not replay into the source would put records into the copy that the source lacks. With the sink disabled and
nothing replayed in step 2, skip the sync and run the summary check alone: the compare above is the evidence. The
summary check exits 0.

### 6. Copy the logs

For each directory inside the checkout, or inside any tree a deployment will mount, that holds nothing but logs -- a
log, a sink, its rotations or archives, or cron and maintenance output -- copy it to an empty external directory with
a manifest of its own, such as `"$STATE/archives"` with `"$RUN/evidence/archives.sha256"` for archives. For the default
log directory:

```sh
mkdir -p "$STATE/logs"
"$MIGRATE" copy-logs "$CHECKOUT/logs" "$STATE/logs" "$RUN/evidence/logs.sha256"
```

It records the SHA-256 of every file, copies the tree with modes and timestamps, and checks the copy against the
manifest. It refuses a source that lies in or holds `analytics-db/`, where the database's settings and data live, or
that holds anything but files and directories, such as a symlink; a destination that is not empty or lies inside the
source; and a manifest that already exists or lies in either directory. A directory holding no files, such as an
empty archive, copies with an empty manifest, which `sha256sum --check` refuses: wherever a later step checks a
manifest, check such a directory by finding no file in it instead, `find DIR -type f` printing nothing. Skip only a
location already outside the checkout and outside every tree a deployment will mount, such as an installed package's
default `LOG_DIR`; one outside the checkout but inside such a tree moves like the rest.

A directory that holds anything besides logs -- the checkout itself, say, where an explicit audit sink writes
`events.jsonl` -- is never copied whole. Copy its log files alone, each with every rotation it has, under a manifest of
their own. Name them by one pattern and write the manifest as `copy-logs` does, each path `./`-prefixed and in sorted
order, so a rollback's check of a directory holding the set alone reads the same lines. `cp -n` never overwrites a
file already at the destination, and the check fails on one that differs:

```sh
(cd "$CHECKOUT" && find . -maxdepth 1 -type f -name 'events.jsonl*' -print0 | sort -z | xargs -0 -r sha256sum --) \
  > "$RUN/evidence/events.sha256"
cp -p -n -- "$CHECKOUT"/events.jsonl* "$STATE/logs/"
(cd "$STATE/logs" && sha256sum --check --strict --quiet "$RUN/evidence/events.sha256")
```

### 7. Recreate the service on the new directory

Write `$COMPOSE_ENV` first: it sets `POSTGRES_DATA_DIR=/home/<user>/.local/state/chipping-orchestrator/postgres` and
carries over every `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_PORT` the old
`analytics-db/.env` set, but not `POSTGRES_INITIALIZE_NEW_DATABASE`. Then stop the throwaway container and the source
service, and recreate the service on the new directory:

```sh
docker stop analytics-db-restore && docker rm analytics-db-restore
cd "$CHECKOUT/analytics-db"
docker compose --env-file "$COMPOSE_ENV" stop --timeout 60 analytics-db
docker compose --env-file "$COMPOSE_ENV" up -d --force-recreate --wait analytics-db
"$MIGRATE" check-service orchestrator-analytics-db "$STATE/postgres"
"$MIGRATE" inventory orchestrator-analytics-db > "$RUN/evidence/inventory-after.tsv"
diff <(grep -E '^(server_version|bootstrap_role|role|in_database|extension|rows)' "$RUN/evidence/inventory-before.tsv") \
  <(grep -E '^(server_version|bootstrap_role|role|in_database|extension|rows)' "$RUN/evidence/inventory-after.tsv")
```

`check-service` confirms the data bind is writable at the external directory, the schema bind is read-only, every
published port is on `127.0.0.1`, and the configured `POSTGRES_DB` holds the analytics events table, agent-run view,
and daily rollup. The `diff` prints nothing, unless `postgres:16` has moved
to a newer minor version since the source was created; database sizes may differ, since a restore packs tables
afresh.

### 8. Switch the consumers and resume

Point every consumer the inventory found at the external paths: `LOG_DIR` and the explicit paths of the sinks
`log-settings.txt` shows enabled, in the installed `.env`, or in the checkout's `.env` and unit for a source
deployment; the cron entries and their output; logrotate; the dashboard and viewer settings. A sink it shows as
`None` -- disabled or unset -- stays as it was. `ANALYTICS_DB_URL` stays as it was while the port does. Start the poller
deliberately ([install, check, and start](operations.md#install-check-and-start-deliberately)), resume the jobs, and
check that fresh records land at every external location: `orchestrator.log` grows under the new `LOG_DIR`; each sink
`log-settings.txt` shows enabled grows at its new path once the poller next records to it; with the analytics sink
enabled, the next sync's `inserted=` counts its new records into the new cluster; and each cron or maintenance job
writes its next output to its new path. Expect nothing of a sink shown as `None`: it stays off. The retired copies
stay as they were: check each location step 6 copied against its manifest, for example:

```sh
(cd "$CHECKOUT/logs" && sha256sum --check --strict --quiet "$RUN/evidence/logs.sha256")
```

### 9. Retire the old storage

Once the new storage is validated, move the old data directory, the old logs, and the old `analytics-db/.env` out of
the checkout and out of every future project mount, for example under `$STATE/retired/`, and delete any
`ANALYTICS_DB_URL` that carries the password from a `.env` inside that mount. The image made its
PostgreSQL user the owner of the old data directory, so moving it takes the privileges that ownership needs. Do not
leave symlinks from the checkout into the state tree. Keep the logical backup, the evidence, and the retired
directories until the rollback window ends, then confirm the [storage gate](#who-runs-it-and-what-it-gates).

## Rolling back

Both rollbacks need the old data directory, and the second the logical backup too: keep them intact, outside every
project mount, until the rollback window ends.

### Before new writes

Nothing has written the new storage since the copy, so the old storage is still current:

1. Stop the poller and the jobs as in [step 2](#2-stop-the-writers).
2. Set `POSTGRES_DATA_DIR` to the absolute path the old data directory has now and recreate the service from the
   Compose directory with
   `cd "$CHECKOUT/analytics-db" && docker compose --env-file "$COMPOSE_ENV" up -d --force-recreate --wait analytics-db`.
   Check its mounts with
   `docker inspect orchestrator-analytics-db --format '{{json .Mounts}}'`, or with `check-service` when the old
   directory now lies outside the checkout.
3. Restore the earlier `LOG_DIR`, sink paths, cron entries, units, and dashboard settings, or keep the external
   logs: each location matches its manifest from step 6 and nothing wrote them since.
4. Start the poller and the jobs. The new external directory holds nothing the old storage lacks.

### After new writes

The new storage holds records the old does not, so switching back blindly loses them. Reconcile first.

**1.** Stop the poller and the jobs as in [step 2](#2-stop-the-writers), and replay the last records into the service
with the sync command shown there, under the sync job's settings, checking its summary the same way; its inventory is
not needed.

**2.** Preserve the new storage outside the checkout:

```sh
"$MIGRATE" backup orchestrator-analytics-db "$RUN/rollback/database"
mkdir -p "$RUN/rollback/logs"
"$MIGRATE" copy-logs "$STATE/logs" "$RUN/rollback/logs" "$RUN/rollback/logs.sha256"
```

Copy every other external location the moved deployment writes -- each enabled sink's directory with its rotations, the
archives, and cron and maintenance output -- the same way, each into an empty directory of its own under
`$RUN/rollback/` with its own manifest. A directory that holds anything besides logs, such as `$STATE` when
`EVENT_LOG_PATH` names `$STATE/events.jsonl`, gives up its log files and their rotations alone, as [step
6](#6-copy-the-logs) copies them out of a mixed directory, into an empty `$RUN/rollback/` directory under a manifest of
their own.

**3.** Start the old cluster in a throwaway container beside the service, and replay into it the analytics file the
moved deployment writes, its `ANALYTICS_LOG_PATH`. Deduplication by `content_hash` inserts only the accepted records it
lacks:

```sh
IMAGE=$(docker inspect --format '{{.Image}}' orchestrator-analytics-db)
ANALYTICS_FILE=/absolute/path/analytics.jsonl   # the moved deployment's ANALYTICS_LOG_PATH
"$MIGRATE" start-cluster "$IMAGE" /path/to/old/data "$RUN/database" analytics-db-rollback 5434
read -rs PGPASSWORD && export PGPASSWORD
cd / && "$PYTHON" -m orchestrator.observability.analytics.sync.cli \
  --db-url postgresql://orchestrator@127.0.0.1:5434/orchestrator_analytics --log-path "$ANALYTICS_FILE"
unset PGPASSWORD
cd "$CHECKOUT/analytics-db"
"$MIGRATE" compare orchestrator-analytics-db analytics-db-rollback "$RUN/rollback/evidence"
```

`start-cluster` takes the bootstrap role from the migration's backup in `$RUN/database`, starting nothing when it names
none, and runs the image as its own PostgreSQL user, so the image can take ownership of nothing. A directory without a
cluster's version and control files stops the container before the image's entrypoint runs, with its mode unchanged too;
a cluster the image's user does not own fails to start without changing hands; either way the command exits 1 instead of
waiting on. Remove the stopped container before trying again. The sync's `inserted=` counts the accepted records the old
cluster lacked and its `duplicate=` the rest; its `malformed=` lines are in neither cluster, accounted for as in [step
2](#2-stop-the-writers). `total_lines=0` means it read no records, from a missing or an empty file, which `wc -l
"$ANALYTICS_FILE"` tells apart; an empty one leaves the compare as the evidence. Replay any archived file holding
records the old cluster lacks the same way, with its own `--log-path`, before the compare. With the analytics sink
disabled the moved deployment wrote no analytics file: skip the sync, since `--log-path` reads the file it names
whatever the settings say and a kept file step 2 left unreplayed would put records into the old cluster that the new one
lacks, and let the compare alone show whether anything else wrote the new cluster.

**4.** Switch only on a match, and once the by-hand settings checks of [step 5](#5-verify-the-copy) agree too. With
equal counts, a difference confined to the `analytics_events` digest and its sequence most likely comes from row ids the
replay could not reproduce, such as ids a failed sync drew on the new cluster. Do not switch on it: remove
`analytics-db-rollback` and keep the new service, or move the service onto a restore of `$RUN/rollback/database` in an
empty directory outside the checkout, as in [step 4](#4-restore-into-a-separate-destination). The poller and the jobs
stay stopped, so the restore is compared against the quiescent service, and its throwaway container is removed before
the service reuses the directory:

```sh
docker stop analytics-db-rollback && docker rm analytics-db-rollback
mkdir -p "$STATE/postgres-restored"
"$MIGRATE" restore "$IMAGE" "$STATE/postgres-restored" "$RUN/rollback/database" analytics-db-restore 5433
"$MIGRATE" compare orchestrator-analytics-db analytics-db-restore "$RUN/rollback/evidence-restore"
docker stop analytics-db-restore && docker rm analytics-db-restore
```

On a match, set `POSTGRES_DATA_DIR` in `$COMPOSE_ENV` to `$STATE/postgres-restored`, and recreate and check the service
as [step 7](#7-recreate-the-service-on-the-new-directory) does. The service then stays on `$STATE/postgres-restored`,
and the poller and the jobs stay stopped until step 5 settles the logs:

```sh
cd "$CHECKOUT/analytics-db"
docker compose --env-file "$COMPOSE_ENV" stop --timeout 60 analytics-db
docker compose --env-file "$COMPOSE_ENV" up -d --force-recreate --wait analytics-db
"$MIGRATE" check-service orchestrator-analytics-db "$STATE/postgres-restored"
```

On a difference, keep the new service on its directory.

**5.** Only when step 3's compare of the old cluster matched, remove its throwaway container with
`docker stop analytics-db-rollback && docker rm analytics-db-rollback`, then move the service back onto the old data
directory as step 2 of [before new writes](#before-new-writes) does. After step 4's restore matched instead, leave the
service on `$STATE/postgres-restored` and settle the logs alone. Either way the poller and the jobs stay stopped until
every log location is settled. Keep a location external, its settings unchanged, or return its preserved copy into an
empty directory, never over the old one: the old directory still holds files the moved deployment has
since removed from its copy, such as a rotation retention deleted, and a manifest check passes over a file the
manifest does not list. Move whatever is still at the old path aside, outside the checkout, copy the preserved set into
an empty directory there, and check that a fresh manifest of it equals the preserved one, which holds the file set to
it as well as the contents:

```sh
mv "$CHECKOUT/logs" "$RUN/rollback/replaced-logs"
mkdir "$CHECKOUT/logs"
cp -a -- "$RUN/rollback/logs/." "$CHECKOUT/logs/"
(cd "$CHECKOUT/logs" && find . -type f -print0 | sort -z | xargs -0 -r sha256sum --) | cmp - "$RUN/rollback/logs.sha256"
```

`cmp` prints nothing and exits 0 for a match, an empty preserved set included. A set copied out of a directory holding
anything besides logs, such as the checkout's `events.jsonl` and its rotations, cannot return into an empty directory
at its old path: keep it external, or return it into a new empty directory its sink setting then names. Once every
returned location matches, restore the settings that name them as step 3 of [before new writes](#before-new-writes)
lists, then start the poller and the jobs.

Storage back inside the checkout closes the [storage gate](#who-runs-it-and-what-it-gates) again.
