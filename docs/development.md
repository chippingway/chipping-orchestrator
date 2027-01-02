---
description: >-
  Developer-only source checkout setup, the test command, the checks run by hand, direct launch commands, the restart
  wrapper, optional analytics tools, and the parser fuzz targets.
---
# Developer guide

Source checkouts and direct poller launches are for developing chipping-orchestrator. To install and operate a
published release, use the [pipx quick start](../README.md#quick-start) and [configuration reference](configuration.md).
The [contribution guide](../CONTRIBUTING.md) covers branches, checks, pull requests, and maintainer releases; the
[develop skill](../.agents/skills/develop/SKILL.md) carries the detailed coding conventions.

## Source checkout setup

Use Linux, Git, Python 3.12 or newer, and Poetry 2.5.1:

```sh
pipx install "poetry==2.5.1"
git clone https://github.com/chippingway/chipping-orchestrator.git
cd chipping-orchestrator
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync
cp orchestrator/service/.env.example .env
```

Both templates are package data under `orchestrator/service/`: `.env.example` is the basic one and
`.env.example.advanced` holds the optional overrides and the developer settings. Those two files are the only copies,
and the built distributions ship them, so edit them there. Keep an existing `.env` when updating a checkout. Edit the
checkout's `.env` following [basic setup](configuration.md#basic-setup): set `REPOS`, `ALLOWED_ISSUE_AUTHORS`,
`HITL_HANDLE`, and any agent overrides.
Live runs act on real GitHub issues and can start agents, so use a dedicated test repository. Tokens belong in
`~/.config/<owner>/<repo>/token` or the launch environment, as described in the
[credential reference](configuration.md#github-personal-access-token). A source checkout reads the same token file as
an installed package, so [`set-token`](configuration.md#storing-a-token-with-set-token) runs from one too:
`env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m orchestrator set-token <owner>/<repo>`.

A verified source checkout reads only its own root `.env`; the installed command reads
`~/.config/chipping-orchestrator/.env`. Process environment overrides win in both cases. With `REPOS` unset or blank,
only a verified source checkout can use the
[developer fallback settings](configuration.md#developer-fallback-and-target-checks) to manage the orchestrator's
own repository or a fork. The default source-checkout log directory is `<checkout>/logs`; a checkout that keeps a
poller running sets an absolute `LOG_DIR` outside it, as [external storage](configuration/external-storage.md) lays
out.

Whether the package runs from a source checkout is read at the root of the package that is running: an ordinary
clone, a linked worktree, or an editable install of either is one, and an installed package stays installed even when
launched from inside a checkout. Setup that writes the installed `~/.config/chipping-orchestrator/.env`, such as
`chipping-orchestrator configure` or `add-repo`, therefore refuses to run from a source checkout, which would never
read that file.
Its message names the checkout's own `.env`, this guide, and the checkout's `run.sh`: set the `.env` up as above and
launch with the [restart wrapper](#development-restart-wrapper). The checks and clone defaults that setup applies are
under [setup checks](configuration.md#setup-checks-and-clone-defaults).

Run Poetry sync in each fresh worktree before checks. Add `--with docs`, `--with dashboard`, or `--with docs,dashboard`
when the change needs those optional groups, and `--with fuzz` for the [fuzz targets](#fuzzing-the-parsers). Clear
`VIRTUAL_ENV` and `CONDA_PREFIX` for every manual Poetry command; the
[dependency tooling reference](configuration/operations.md#dependency-tooling) explains why.

## Running the tests

```sh
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m tests.support.parallel                # the whole suite
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m tests.support.parallel tests/git      # the paths given
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m pytest tests/git/test_credentials.py  # one pytest process
```

The first command is the full-suite command, which CI and the agent skills use. It deals the test files into shares,
each run by a pytest process of its own, `--processes` of them at a time (one per CPU unless given), and runs every
test a single `pytest tests` runs. Use pytest itself for one test by its ID, for a `-k` expression, or to debug.

- It takes directories and files under `tests/`, all of it where none is given, and leaves out each `--ignore=PATH`.
- It exits non-zero when any process fails, errors, or is killed, and when no test was collected. The log of each
  process that failed is printed, and the output ends on every skip with its reason, every failed and errored test ID,
  then each process that was killed, with the last test it started, or that failed naming no test.
- It writes no pytest cache, so `--lf` knows nothing of its failures: run those again by the IDs it names.
- Its first line names the directory the logs are kept in, one `process-<n>.log` per process. The `process-<n>.share`
  beside each lists the files it ran, so `python -m pytest @<directory>/process-<n>.share` runs them again the same way.
- `--cov=SOURCE` measures a package in every process, prints one missing-line report over all of them, and leaves the
  combined data in `.coverage`, as `pytest --cov` does. An error in combining the data or reporting on it fails the
  run, and is named after the failed tests. Where no process leaves any data, as with `PYTEST_ADDOPTS=--no-cov`, the
  run says so and makes no report, but does not fail over it.
- `--collect-only` names every test and runs none.

The processes of one run import each probed module once between them: the first guard to ask for a module records the
import, and the others read that recording. The recordings live in a directory made for the run and removed with it, so
none is ever read by a later run.

### Checks run by hand

Some tests skip unless something a default checkout lacks is installed or running, and the run's summary names what.
The `dashboard` job of CI runs those needing the `dashboard` group, and the documentation workflow those needing the
`docs` group. No workflow runs the ones below, so run them by hand. The [contract register](contracts.md) notes the
registered checks among them: the deployment containment and lifecycle suites under
[C-11](contracts.md#c-11-credentials-and-execution-boundaries), and the Atheris run of the fuzz targets under
[C-04](contracts.md#c-04-authentic-state-and-trusted-input) and [C-08](contracts.md#c-08-agent-reply-protocols).

- **Image builds, and the deployments started from the images:** set `IMAGE_BUILD_TESTS=1`, with a Docker daemon with
  BuildKit, and the Docker CLI's Buildx and Compose plugins. A cold build downloads the base image, the Python packages,
  and the agent CLI releases.
- **The Atheris run in `test_fuzz_targets.py`:** sync the `fuzz` group, which
  [installs on Linux x86_64 alone](#toolchain-and-installation). No variable.
- **The live analytics database, `test_live_*.py`:** set `ANALYTICS_TEST_DB_URL` to the libpq URL of a running,
  disposable Postgres.
- **The analytics service, its backup and migration, and its network:** have a Docker daemon that already holds
  `postgres:16`, and the Compose CLI. No variable.
- **Chart layout in a browser, `test_lifecycle_layout.py`:** set `DASHBOARD_TEST_BROWSER` to the path of a headless
  Chrome or Chromium, with the `dashboard` group installed.

The registered deployment suites build their own images. The other image suites are listed under
[checking the images](configuration/operations.md#check-the-images) and
[checking the service](configuration/operations.md#check-the-service):

```sh
IMAGE_BUILD_TESTS=1 env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m pytest \
  tests/repository/test_deployment_containment.py tests/repository/test_deployment_lifecycle.py
```

The Atheris run replays the committed seeds through each target's entry point. The
[CI fuzz runs](#fuzzing-in-ci) fuzz the same targets, but do not run this test:

```sh
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync --with fuzz
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m pytest tests/repository/test_fuzz_targets.py
```

The live database suite applies the schema to the database the URL names and empties its events table, so never name
one whose records matter. Its modules share that database: run them in one pytest process, as here, not with the
parallel command. This starts a database in memory and removes it afterwards, and runs nothing where the container does
not start, as when the port is taken:

```sh
database=$(docker run --rm -d -e POSTGRES_PASSWORD=analytics-tests \
  -p 127.0.0.1:55432:5432 --tmpfs /var/lib/postgresql/data postgres:16) && {
  until docker exec "$database" pg_isready -q -h 127.0.0.1; do sleep 1; done
  ANALYTICS_TEST_DB_URL=postgresql://postgres:analytics-tests@127.0.0.1:55432/postgres \
    env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m pytest tests/observability/analytics/sync
  docker stop "$database"
}
```

The suites over the analytics service start disposable containers of their own, and skip rather than pull the image, so
pull it first. `test_analytics_sync_live.py` also replays into a database from the built image, which needs
`IMAGE_BUILD_TESTS=1` as well:

```sh
docker pull postgres:16
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m pytest tests/repository/test_analytics_compose.py \
  tests/repository/test_analytics_migration_refusals.py tests/repository/test_analytics_restore_rehearsal.py \
  tests/repository/test_analytics_sync_live.py
```

## Direct launch commands

Run from the checkout with its Poetry environment:

```sh
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m orchestrator run --once
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m orchestrator run --log-level DEBUG
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m orchestrator run --cleanup-terminal-artifacts
```

`run --once` performs a real polling tick, including label setup and possible agent launches. The cleanup mode reclaims
eligible worktrees and branches without polling issues or writing workflow state; its gates and remote deletions are
under [run modes](configuration.md#run-modes).
The module form and `poetry run chipping-orchestrator` both call `orchestrator/cli.py`; a bare launch of either
prints the help listing every command and exits 0.

For a local startup-settings check without connecting to GitHub:

```sh
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -c \
  'from orchestrator.runtime.startup import require_issue_authors; require_issue_authors(); print("Configuration OK")'
```

This checks local settings, targets, and the required author allowlist; agent authentication, token permissions, and
live workflow-state compatibility still need checking separately.

## Development restart wrapper

```sh
./run.sh
```

The wrapper launches `python -m orchestrator run` with its own arguments, so `./run.sh --log-level DEBUG` passes the
flag to `run`. It continuously polls and relaunches after every exit except a signal stop. Before each launch it
attempts `git pull --ff-only origin "$ORCHESTRATOR_BASE_BRANCH"` (default `main`) and refreshes dependencies. A non-base
checkout skips the pull; a failed fast-forward warns and launches the existing working tree. A self-modifying merge
can therefore restart the checkout on new code. See the [process model](architecture.md#process-model) for the full
skip-and-warn contract. Installed packages change version only through an explicit pipx upgrade or reinstall.

A non-base branch does not hold a checkout at a selected revision on its own: the Python loop's self-restart guard
still ends the poller before each polling pass once `origin/<ORCHESTRATOR_BASE_BRANCH>` has moved past the running
commit with changes under `orchestrator/`, and the wrapper then relaunches it every second without it ever polling.
To deploy a revision that cannot read the work the checkout's poller owns, follow
[deploying without migration](configuration/operations.md#deploying-without-migration), which stops and holds the
wrapper and its supervisor, keeps that work away from the new revision, and names as `ORCHESTRATOR_BASE_BRANCH` a
local branch whose name matches no ref on `origin`, branch or tag, and none of the checkout's own `origin/` tracking
refs -- the wrapper's pull resolves a tag of that name as readily as a branch, and the guard reads a stale tracking ref
as readily as a live one -- so the pull leaves the checkout where it is and the guard never asks to restart.

Run one wrapper per checkout: dependency refreshes can replace packages while other Python processes use the same
`.venv/`. Additional wrappers need separate checkouts and `.venv/` environments, with the same explicit
`WORKTREES_DIR` when coordinating on one host; see
[running more than one poller](configuration/operations.md#running-more-than-one-poller). Invalid settings or targets
cause repeated startup errors because the wrapper retries failed starts after one second.

Ctrl+C or `SIGTERM` stops the wrapper and its orchestrator process (`128 + signum`, without a restart). A second
Ctrl+C terminates immediately. Edit the checkout's `.env`, wait until no agent child is running, stop the wrapper,
and run it again to apply settings. `ORCHESTRATOR_BASE_BRANCH` is read before the wrapper's loop and requires
restarting the wrapper itself.

A self-update never reloads the wrapper either: bash keeps the loop of the `run.sh` it started with. A wrapper
started from a checkout whose `run.sh` still launches the bare `python -m orchestrator` keeps doing so after it pulls
the `run` form, and every launch then prints help and exits 0, which that wrapper relaunches each second without
polling. Stop such a wrapper and start it again once the pull has landed.

For a systemd-supervised development checkout, write a unit like the one `init` installs for a
[user service](configuration.md#running-under-systemd-user-service), since `init` refuses a source checkout: set
`WorkingDirectory=/path/to/chipping-orchestrator`, `ExecStart=/path/to/chipping-orchestrator/run.sh`, and include
the directory containing Poetry on the unit's `PATH`, with `Environment=LOG_DIR=` naming an absolute directory outside
the checkout. `SIGTERM` from `systemctl stop` propagates through the wrapper, which exits without relaunching; source
updates are handled by the wrapper. Manage that unit with `systemctl --user`: the service commands act on the unit
`init` installs, and `start` and `restart` check an installed package's setup.

### Launcher dependency refresh

Before each Python launch, `run.sh refresh_dependencies` compares the current `pyproject.toml` and `poetry.lock` git
blob IDs with the successful install stamp in `.venv/.poetry-dependencies`. A missing or mismatched stamp runs
`env -u VIRTUAL_ENV -u CONDA_PREFIX poetry install --no-interaction`. Only a successful install records the IDs.
New environments and rollbacks are checked even when the pull brings no changes.

The timeout sends SIGTERM to Poetry after 300 seconds, then SIGKILL 10 seconds later if needed.
`timeout --foreground` keeps the installer in the wrapper's process group so signals stop both together, but its
timeout signals do not cover Poetry's child processes. After a timeout, stop the wrapper and any surviving build
processes before repairing or syncing the environment. Stop other processes using the checkout's `.venv/` before a
manual install or sync too.

The additive install preserves installed optional groups and packages removed from the lock. Packages exclusive to
an optional group keep their installed versions until a sync selects that group. To upgrade those packages and
remove obsolete ones, sync with every desired group selected, for example
`env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync --with dashboard`. A failed refresh or unwritable stamp warns,
launches the available environment, and retries on each restart until it succeeds.

### Poetry migration for source checkouts

Install Poetry 2.5.1 and put it on the development service's `PATH`. Stop the service, remove the checkout's `.venv/`,
and recreate it with `env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync`, selecting any required optional groups.
Replace `uv run` in checkout crontabs and units with Poetry commands or absolute `.venv/` executable paths, then
restart the wrapper so its shell functions come from the updated `run.sh`.

For verification of this repository, update `VERIFY_COMMANDS` too. Fresh issue worktrees need a sync before checks:

```dotenv
VERIFY_COMMANDS=env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync --no-interaction && env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m tests.support.parallel;env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run ruff check orchestrator tests
```

Add optional groups to the sync when checks need them. Venv-based targets need absolute executable paths or explicit
activation in their verification commands. Create `workflow:python:pip` before Dependabot's next run, keeping
`workflow:python:uv` on historical PRs; a fresh repository also needs `workflow:dependencies` and
`workflow:github_actions`.

To roll back the source-tooling migration, revert it, stop the service, remove `.venv/`, recreate it with
`uv sync --locked`, restore the crontab, unit, and verification commands, then restart. This does not change the
package-user pipx workflow.

## Analytics tools

Analytics sync and trajectory pruning run directly from the installed pipx environment without a source checkout;
the [sync operator workflow](observability/analytics-database.md#operator-workflow) and
[trajectory operator workflow](observability/trajectories.md#trajectory-operator-workflow) carry commands and
scheduling. The two Streamlit pages need the optional `dashboard` dependencies, which pipx does not install.
Use a separate checkout environment for the pages; follow the [observability reference](observability.md) for
their data contracts. Do not access or change `analytics-db/data/` or the database's external data directory
(`POSTGRES_DATA_DIR`); they are operator-owned runtime data.

Keep this checkout dedicated to tools: do not run a poller here, including `run --once` or `run.sh`. The `.env`
settings below point at the packaged poller's log files; a poller in this checkout would write to them too, and
`TRAJECTORY_LOG_PATH` also enables trajectory writing.
In the tools checkout's `.env`, leave `REPOS` blank or configure an existing clone, since the tools validate
repository targets at startup.

### Analytics sync and dashboard

Ask the operator to provision the [analytics database](observability.md#analytics-database-analytics-db). Point the
tools at the packaged poller's existing JSONL file and the database with absolute paths in the checkout's `.env`:

```dotenv
ANALYTICS_LOG_PATH=/home/<user>/.local/state/chipping-orchestrator/logs/analytics.jsonl
ANALYTICS_DB_URL=postgresql://orchestrator:orchestrator@127.0.0.1:5432/orchestrator_analytics
```

For local-only Postgres on a checkout no deployment mounts, storing the database password in the checkout's `.env` as
part of `ANALYTICS_DB_URL` is acceptable: that credential is scoped to the analytics database and never grants write
access to GitHub. A checkout inside a tree an agent environment mounts keeps the password out of that tree: leave
`ANALYTICS_DB_URL` out of its `.env`, keep the URL in a file outside the tree with mode 0600, and launch with it in the
environment, which wins over `.env`:

```sh
ANALYTICS_DB_URL=$(cat "$HOME/.config/chipping-orchestrator/analytics-db.url") \
  env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run streamlit run orchestrator/apps/analytics_dashboard.py
```

Delete any copy already in that tree -- an `ANALYTICS_DB_URL` in the checkout's `.env`, or an `analytics-db/.env`
setting `POSTGRES_PASSWORD` -- before it is mounted, as [external storage](configuration/external-storage.md) lays out.

Replay the file into Postgres using the installed package's
[sync command](observability/analytics-database.md#operator-workflow), or use this checkout's module command when
developing the sync. Install the optional dashboard group and launch the page:

```sh
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m orchestrator.observability.analytics.sync.cli
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync --with dashboard
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run streamlit run orchestrator/apps/analytics_dashboard.py
```

For a one-off replay, add `--log-path /path/to/rotated.jsonl --db-url postgresql://other/db` to the sync command.
Inserts dedupe by `content_hash`, so replay is idempotent. Streamlit prints a `http://localhost:8501` URL.
Rerun the sync to pick up new records; relaunch the page after changing `ANALYTICS_DB_URL` or
`DASHBOARD_PARALLEL_READS`, since those values are read once per process. Neither tool affects workflow state.

Unattended replay uses the installed environment as described in the
[operator workflow](observability/analytics-database.md#operator-workflow). Do not sync or replace the dashboard
environment while a page or development replay is running.

### Trajectory viewer

Set `TRAJECTORY_LOG_PATH` in the checkout's `.env` to the absolute JSONL file written by the poller, or a mirrored
copy, then launch:

```sh
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync --with dashboard
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run streamlit run orchestrator/apps/trajectory_dashboard.py
```

The viewer reads the file directly, without Postgres or analytics sync. The
[trajectory reference](observability/trajectories.md#trajectory-operator-workflow) explains mirroring and retention.

Trajectory retention is not automatic in the polling loop. Run the packaged prune helper using the
[trajectory operator workflow](observability/trajectories.md#trajectory-operator-workflow), while the poller is stopped
or guaranteed not to append trajectories.

## Fuzzing the parsers

Two [Atheris](https://github.com/google/atheris) targets under `fuzz/` fuzz the readers that untrusted text reaches
first. `pinned_admission_fuzzer` hands `PinnedAdmission.admit` in `orchestrator/github/pinned_admission.py` one comment
body at a time, and `manifest_fuzzer` hands `_parse_manifest` one decomposer reply: its owner,
`orchestrator/workflow/stages/decomposition/manifest.py`, with `validation.py` and `child_validation.py` behind it.
Each entry script instruments every `orchestrator` module it imports and runs the real owner; the target logic beside
it, `fuzz/pinned_admission.py` and `fuzz/manifest_reply.py`, imports without Atheris, so the default suite replays the
seeds through it too.

A target holds its reader's answer to the reader's contract rather than to a copy of the reader:

- **Admission** ([C-03](contracts.md#c-03-persisted-and-externally-consumed-formats),
  [C-04](contracts.md#c-04-authentic-state-and-trusted-input)). Another author, a comment with no author, and a reader
  with no trusted account authenticate nothing. An authenticated comment is the whole-comment marker, and it is
  admitted only as a JSON object carrying the integer `schema_version` 1; a missing, boolean, float, string, or other
  version is refused, and an undecodable payload is refused as malformed. Every admitted record, and a record quoting
  the input as a key, a list member, and a value, are written back through `pinned_state_body` in both renderings and
  read back as themselves, whatever markers and terminators they carry.
- **Manifests** ([C-08](contracts.md#c-08-agent-reply-protocols)). A reply is a manifest, a refusal with a reason, or
  no block at all, and never raises. An accepted manifest closes the reply on its one fence; an accepted split holds to
  the contract `fuzz/split_contract.py` states apart from the validators, its graph walked another way than theirs.
  Written back, an accepted manifest reads back the same; quoted twice, followed by prose, or with each child's
  `depends_on` missing, null, not a list, or holding a boolean, a float, a string, a negative, an out-of-range or
  oversized index, a self-edge, or an edge closing a cycle, it is refused. Those graphs follow the edges, one cycle for
  each distinct edge however often a list repeats it, so the target's own work stays in proportion to the reply and a
  timeout is the parser's.

A refusal the reader documents is a normal answer. A raise, a broken rule (`AdmissionBreach`, `ManifestBreach`), a
`SideEffectError`, a run past the per-input timeout, and a run past the memory limit are findings, and nothing in the
targets catches them. Both targets start from `fuzz/isolation.py`. It refuses an interpreter older than 3.12. It
registers `orchestrator.config` without running its initializer: importing the pinned-state owners runs the
`orchestrator.github` initializer, and its client imports that package, whose initializer asks git about every
configured target and reads every token file, `ORCHESTRATOR_SKIP_DOTENV` notwithstanding. Every input is then parsed
under an audit hook that refuses file opens, directory listings, processes, and connections, letting through only a
read of Python source, which a coverage tracer and a traceback ask for. So a target makes no GitHub call and reads no
runtime state, and the same input always gets the same answer.

### Toolchain and installation

| Piece | Version | Pinned in |
| --- | --- | --- |
| Atheris | 3.1.0 | `poetry.lock`, in the optional `fuzz` group |
| Python | CPython 3.12, 3.13, or 3.14 on Linux x86_64 locally; 3.12.15 in the image | Atheris wheels; `Dockerfile` |
| Poetry | 2.5.1, as in every workflow | `poetry-requirements.txt`, by hash |
| Base image | `gcr.io/oss-fuzz-base/base-builder-python` with clang 22 on Ubuntu 20.04 | `Dockerfile`, by digest |
| PyInstaller | 6.10.0, the base image's own pin | `pyinstaller-requirements.txt`, by hash |
| coverage.py | 6.3.2 in coverage builds, which the base runner reads | `coverage-requirements.txt`, by hash |

The `Dockerfile` and the requirements files are under `.clusterfuzzlite/`. The image copies its Python and its Poetry
from the [shared toolchain image](#the-shared-toolchain-image) it pins, which the `Dockerfile`'s own recipe builds.

Atheris 3.1.0 publishes CPython 3.12, 3.13, and 3.14 wheels for Linux x86_64 and no source, so the `fuzz` group
installs on that combination alone; anywhere else, use the [image](#reproducing-in-the-fuzzing-image). The wheel
carries its own libFuzzer. A default `poetry sync` leaves the group out and removes it again, so neither the `ci`
workflow nor a published distribution installs Atheris; only the fuzzing image the [CI fuzz runs](#fuzzing-in-ci)
build does. Install it and check what resolved:

```sh
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync --with fuzz
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -c \
  'import atheris, importlib.metadata as m, sys; print(sys.version, "atheris", m.version("atheris"))'
```

Run the targets from the checkout's root, where `python -m fuzz.<target>` finds the `fuzz` package.

### Seeds, limits, and dictionaries

Each target's seeds are small synthetic files in `fuzz/corpus/<target>/`, one case each and named after it: supported
records and split manifests, truncation, malformed JSON, unexpected JSON types, Unicode, nesting, large numeric
literals, marker, terminator, and fence boundaries, and invalid dependency graphs.
[`../tests/repository/test_fuzz_targets.py`](../tests/repository/test_fuzz_targets.py) replays every one and fails
when the corpus stops reaching an admission status, a version refusal, the over-ceiling rendering, or a manifest
outcome. `.gitattributes` keeps the seeds byte for byte, CRLF ones included, and a seed is a text file held to the
120-character line limit unless a line is one unbroken token or the file carries a NUL byte.

`fuzz/<target>.options` holds the libFuzzer limits the runner applies: inputs up to 65536 bytes (`max_len`), 2048 MiB
of resident memory (`rss_limit_mb`), and 10 seconds an input (`timeout`). Inside those limits nothing is filtered: a
malformed, truncated, or oversized input is parsed whole. `fuzz/<target>.dict` lists the format's tokens. The runner
starts a corpus merge with no flags, so `.clusterfuzzlite/hold_limits.sh` writes the limits into each packaged
target's wrapper, ahead of whatever flags a run passes, and every run of a packaged target is held to them. Locally,
pass the limits and the dictionary as flags, as below.

### Replaying seeds and inspecting coverage

```sh
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m pytest tests/repository/test_fuzz_targets.py
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m fuzz.pinned_admission_fuzzer \
  fuzz/corpus/pinned_admission_fuzzer -runs=0
```

The pytest module replays the seeds without Atheris and, when the `fuzz` group is installed, runs each entry point over
them too. A replay prints `INFO: Instrumenting <module>` for every module it instrumented, the three pinned-state owners
under `orchestrator.github` (admission, the wire format, and the model) and the three manifest owners among them, and
`cov:` with the edges the seeds reach. To see which lines they reach, run a target under coverage.py, which the `dev`
group installs, over the seed directory for exactly the seeds plus the empty input Atheris always runs first. It then
exits through Python, which is what writes the data; a run handed the seeds as separate files, or `-runs=0`, exits
through libFuzzer and writes none:

```sh
seeds=fuzz/corpus/manifest_fuzzer
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m coverage run --branch --data-file=/tmp/manifest.coverage \
  --include='orchestrator/workflow/stages/decomposition/*.py' \
  -m fuzz.manifest_fuzzer "$seeds" -atheris_runs=$(( $(ls "$seeds" | wc -l) + 1 ))
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m coverage report -m --data-file=/tmp/manifest.coverage
```

For the admission target, include its three owners, `orchestrator/github/pinned_admission.py`,
`pinned_wire_format.py`, and `pinned_state.py`, and use its corpus. Lines the seeds leave uncovered are what a new seed
is for.

### Bounded fuzzing

```sh
mkdir -p /tmp/fuzz-manifest/corpus /tmp/fuzz-manifest/artifacts
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m fuzz.manifest_fuzzer \
  /tmp/fuzz-manifest/corpus fuzz/corpus/manifest_fuzzer -dict=fuzz/manifest_fuzzer.dict \
  -max_len=65536 -rss_limit_mb=2048 -timeout=10 -max_total_time=600 \
  -artifact_prefix=/tmp/fuzz-manifest/artifacts/
```

libFuzzer adds the inputs it finds to the first corpus directory, so the committed one goes second and stays as it
is. `-max_total_time` bounds the run; a finding stops it early and leaves `crash-*`, `timeout-*`, or `oom-*` under
the artifact prefix, outside the checkout. The admission target runs the same way with its own corpus and dictionary.

### Reproducing in the fuzzing image

ClusterFuzzLite builds `.clusterfuzzlite/Dockerfile` with the checkout's root as the context and runs the base image's
`compile`, which runs `.clusterfuzzlite/build.sh`. The root `.dockerignore` makes that context an allowlist: the
`.clusterfuzzlite/`, `fuzz/`, and `orchestrator/` trees and the files Poetry installs from, never a `.env`, a
credential, `.venv/`, caches, logs, worktrees, fuzzer artifacts, or `analytics-db/`, whose `data/` the client never
even lists. [`../tests/repository/test_fuzz_build.py`](../tests/repository/test_fuzz_build.py) builds such a context
with Docker where a daemon answers and checks exactly that. Build, package, check, and run the targets as
ClusterFuzzLite does, with the output directory outside the checkout:

```sh
docker build -t chipping-orchestrator-fuzz -f .clusterfuzzlite/Dockerfile .
mkdir -p /tmp/fuzz-out
docker run --rm -e SANITIZER=address -e FUZZING_ENGINE=libfuzzer -e FUZZING_LANGUAGE=python \
  -e ARCHITECTURE=x86_64 -v /tmp/fuzz-out:/out chipping-orchestrator-fuzz compile
docker run --rm -v /tmp/fuzz-out:/out -e SANITIZER=address -e FUZZING_ENGINE=libfuzzer \
  -e FUZZING_LANGUAGE=python -e ARCHITECTURE=x86_64 gcr.io/oss-fuzz-base/base-runner test_all.py
docker run --rm -v /tmp/fuzz-out:/out -e SANITIZER=address -e FUZZING_ENGINE=libfuzzer \
  -e FUZZING_LANGUAGE=python -e RUN_FUZZER_MODE=interactive gcr.io/oss-fuzz-base/base-runner \
  run_fuzzer manifest_fuzzer -max_total_time=600
```

`compile` leaves each target in the output directory as a PyInstaller binary with its wrapper, beside
`<target>.options`, `<target>.dict`, and `<target>_seed_corpus.zip`; `run_fuzzer` unpacks the seeds and applies the
options. `-runs=0` in place of `-max_total_time` only replays the seeds. `SANITIZER=coverage` builds the coverage
variant, which the base runner's `coverage` command runs over a corpus and whose data it merges; its report step runs
on the runner's own Python 3.11, which cannot parse the 3.12 standard library the targets bundle, so it writes no
report. Read coverage locally, as above, until the runner's Python reaches 3.12.

How the image's pieces relate to the lock:

- **From `poetry.lock`.** `build.sh` checks the lock and runs `poetry sync --only main,fuzz` in the copied checkout,
  so the runtime dependencies and Atheris are the locked versions, hash-checked, and the checked-out revision is the
  installed root package. The `dev` group is not installed.
- **Pinned in the image, outside the lock.** The base image by digest, with clang, the sanitizer runtime the wrapper
  preloads, `llvm-symbolizer`, and the compile scripts; CPython 3.12.15, built from the python.org tarball and refused
  unless its SHA-256 matches; and the tooling. Each tool is installed with `pip install --require-hashes` from a
  requirements file that pins it and every package it needs to one version and lists the SHA-256 of each artifact PyPI
  publishes for them, so pip refuses a package the file leaves unpinned and an artifact it does not hash. The
  `Dockerfile` copies `poetry-requirements.txt` in alone and installs Poetry 2.5.1 from it into an environment of its
  own. Those CPython and Poetry steps ran when the [shared toolchain image](#the-shared-toolchain-image) was built; the
  build above copies what they made from that image, pinned by digest and pulled from `ghcr.io`. After the sync,
  `build.sh` adds PyInstaller 6.10.0 from `pyinstaller-requirements.txt` to the checkout's `.venv/`, and in coverage
  builds coverage.py 6.3.2 from `coverage-requirements.txt`. That coverage.py publishes no CPython 3.12 wheel, so its
  sdist is built with `--no-build-isolation` against the setuptools PyInstaller's set installed rather than one an
  isolated build would fetch unhashed. None of the three is a dependency of the published package. The Ubuntu packages
  CPython is built against come from the base image's archive.
- **Not used.** The base image's own Python 3.11 and Atheris, which are older than this project supports.

To move the base image or CPython, change its pin in the `Dockerfile`, rebuild, and run the commands above; for
CPython, take the new release's SHA-256 from python.org, and move the `--python` constraint below with its minor
version. Those two pins and `poetry-requirements.txt` are also the inputs of the
[shared toolchain image](#the-shared-toolchain-image), whose steps a change to any of them follows: set the `toolchain`
line to `FROM recipe AS toolchain` before rebuilding, or the build still copies the CPython and Poetry of the image
pinned there.

To move a tool, or to take its dependencies' newer releases, regenerate all three requirements files: Poetry
resolves them together in a scratch project under the 14-day release hold `poetry.toml` sets, and exports each tool's
closure for every platform with every artifact's hash. Run this from the checkout's root with the export plugin
installed as the [release instructions](../CONTRIBUTING.md#publishing-to-pypi) install it, keeping Poetry at the
version every workflow pins and PyInstaller and coverage.py at the base image's own pins:

```sh
scratch=$(mktemp -d)
cp poetry.toml "$scratch/"
tools() { env -u VIRTUAL_ENV -u CONDA_PREFIX poetry -C "$scratch" "$@"; }
tools init -n --name fuzz-tools --python '~3.12'
pins=(poetry==2.5.1 pyinstaller==6.10.0 coverage==6.3.2)
for pin in "${pins[@]}"; do tools add -q --lock --group "${pin%%==*}" "$pin"; done
for pin in "${pins[@]}"; do
  tools export -q --only "${pin%%==*}" -o "$PWD/.clusterfuzzlite/${pin%%==*}-requirements.txt"
done
```

Exported entries carry the markers they apply under, so a dependency of another platform is listed and skipped.
Review the diff and update the table above if a version moved.
[`../tests/repository/test_fuzz_tool_requirements.py`](../tests/repository/test_fuzz_tool_requirements.py) fails on
an entry without an exact pin or a hash, an install without `--require-hashes`, and a build tool pinned off a version
the lock installs. Then build the image and run the address and coverage builds above, whose installs fail on any
package a file leaves out.

### The shared toolchain image

The `Dockerfile`'s `recipe` stage compiles CPython and installs Poetry on the pinned base. One line, its `toolchain`
stage, says where a build takes the two from:

- `FROM ghcr.io/chippingway/chipping-orchestrator-fuzz-toolchain:recipe-<id>@sha256:<digest> AS toolchain` copies them
  from a published image, and the build never reaches `recipe`. This is what the repository uses now.
- `FROM recipe AS toolchain` compiles them in every build.

The image holds `/opt/fuzz-python` and `/opt/poetry` alone, 109 MB compressed. The base still comes from `gcr.io` by its
own digest, and the project, its locked dependencies, PyInstaller, and both targets are built from the revision under
test either way. `recipe-<id>` is a hash of the `Dockerfile`'s instructions above the `toolchain` stage and of
`poetry-requirements.txt`; [`../tests/repository/test_fuzz_build.py`](../tests/repository/test_fuzz_build.py) fails on
a pinned image whose tag is not the current recipe's, or that is not pinned by digest. It reads neither the image nor
the registry, so that the digest is that recipe's is for the review of the pin to check, as below.
[`fuzz-toolchain.yml`](configuration/operations.md#the-fuzz-toolchain-workflow) builds the image, compares the two
forms on hosted runners, and publishes from `main`.

**What was measured.** Twenty successful pull-request jobs of January 1–2, 2027 spent a median of 217 seconds (189 to
287) before fuzzing started. The two `recipe` steps took 83 of them (74 to 126), pulling and unpacking the base 19,
exporting the built image 9, packaging and checking the targets 69, and ClusterFuzzLite's own images and clone most of
the rest. On one 8-core machine that already held the base, three clean image builds each took a median of 106 seconds
compiling the toolchain and 15 copying it from a registry on the same machine, and both then packaged the same files,
which replayed the seeds to the same edge and feature counts. On January 2, 2027, a hosted
[`compare` run](https://github.com/chippingway/chipping-orchestrator/actions/runs/53280733866) of one revision, three
builds each way, took a median of 212 seconds (178 to 254) compiling and 158 (153 to 165) copying: 45 and 49 pulling
images, 104 and 26 building, 56 and 76 packaging, 7 and 8 checking. The image came from that run's artifact, not
`ghcr.io`. On the 8-core machine, an image holding the base as well built in 2 seconds, with nothing to copy or compress
again, but would move the base's 758 MB to `ghcr.io` too.

The image is pinned because it stayed faster when pulled from `ghcr.io`. The
[`compare` run](https://github.com/chippingway/chipping-orchestrator/actions/runs/53300392284) of the revision that
pinned it, also on January 2, 2027, gave these median seconds over three builds each way:

| Toolchain | Pull | Build | Package | Check | Total (range) |
| --- | --- | --- | --- | --- | --- |
| Compiled in the build | 44 | 94 | 55 | 6 | 196 (195 to 206) |
| Copied from the pinned image | 49 | 19 | 78 | 9 | 155 (113 to 156) |

The runners' processors differed: an AMD EPYC 9V45 for all three compiling builds, and an EPYC 7763 for two of the
copying ones and an Intel Xeon 6975P-C for the third. Packaging does the same work either way, and took 78 seconds on
the EPYC 7763 and 56 on the Xeon, so its difference says nothing about the image.

**Changing an input.** An image comes only from `main`, so a change takes two pull requests:

1. Change the base digest, the CPython pins, or the Poetry requirements, and set the line to
   `FROM recipe AS toolchain`. That pull request's fuzz run, and every build of its `compare` job, use the new recipe
   before it merges.
2. After the merge, `publish` pushes the image and writes the line that pins it to its run's summary.
3. Pin that line in a second pull request. Its `compare` job pulls the published image itself: merge only if the
   median `image` total is below the median `compiled` one, and otherwise close it and keep compiling.

**Verifying an image.** The digest must be the one a `fuzz-toolchain.yml` run on `main` offered in its summary, which a
run does only for the image it built. The tag and the labels prove nothing by themselves; the label names the commit to
rebuild from:

```sh
docker buildx imagetools inspect --format '{{json .Image.Config.Labels}}' \
  ghcr.io/chippingway/chipping-orchestrator-fuzz-toolchain:recipe-<id>@sha256:<digest>
```

To rebuild it, check that commit out and run `docker build --target published -f .clusterfuzzlite/Dockerfile .`. The
inputs are the same, but file times and the build date CPython records are not, so a rebuild's digest differs; compare
what it holds, not its digest.

**Rolling back.** Set the line to `FROM recipe AS toolchain`, which needs no registry, or revert an input change and its
pin together. Never delete a published version a commit still pins: that commit's fuzz build fails without it.

**What it costs to keep.** A second pull request for each input change, a public package and its `fuzz-toolchain`
environment to look after, and a fuzz build that fails while `ghcr.io` is unreachable.

### Minimizing a crash

The packaged binary reruns itself, so minimize in the image:

```sh
cp /tmp/fuzz-manifest/artifacts/crash-<sha1> /tmp/fuzz-out/
docker run --rm -v /tmp/fuzz-out:/out -e SANITIZER=address -e FUZZING_ENGINE=libfuzzer \
  -e FUZZING_LANGUAGE=python gcr.io/oss-fuzz-base/base-runner bash -c \
  'cd /out && ./manifest_fuzzer -minimize_crash=1 -runs=20000 -exact_artifact_path=/out/minimized crash-<sha1>'
```

A local run under `python -m` cannot rerun itself, so reproduce there rather than minimize: hand the target the
artifact alone, which prints the Python traceback or the broken rule.

```sh
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m fuzz.manifest_fuzzer /tmp/fuzz-manifest/artifacts/crash-<sha1>
```

### Turning a finding into a regression

1. Reproduce it with the artifact as above, and decide whose it is: a reader answering outside its contract is a
   parser defect, while a target rule the contract does not state is a harness defect.
2. For a parser defect, add a focused test beside the owner, asserting the documented answer for the minimized input
   rather than the absence of a crash: [`../tests/github/test_pinned_state.py`](../tests/github/test_pinned_state.py)
   for admission and serialization, and
   [`../tests/workflow/stages/decomposition/test_manifest.py`](../tests/workflow/stages/decomposition/test_manifest.py)
   for the manifest envelope, decoding, and validators. Watch it fail, then fix the owner. Keep the test small and its
   assertion an answer, never a duration: a timeout or memory finding stays with the targets' limits, and a refusal
   only an interpreter's own bound produces, such as nesting past what its decoder recurses, is asked of a stubbed
   decoder rather than of an input whose fate depends on the interpreter and the stack it runs on.
3. Leave the targets' rules alone unless the contract itself changes, and then change the contract's page and its
   checks with it.
4. Add the input to the target's corpus when it reaches an outcome no seed does, inside `max_len` and readable as
   above, so every later replay keeps it.

### Fuzzing in CI

Three ClusterFuzzLite workflows run these targets on GitHub's runners, from the same `Dockerfile` and `build.sh` as
the [image above](#reproducing-in-the-fuzzing-image): every pull request fuzzes the revision it would merge for 120
seconds from the committed seeds, a daily batch run fuzzes the default branch for an hour from the corpus earlier runs
left, and a daily prune run shrinks that corpus. Their budgets, token grants, and artifacts, and which corpus a run
may reuse, are in
[`configuration/operations.md#continuous-fuzzing`](configuration/operations.md#continuous-fuzzing).

A finding fails the run: its `Fuzz the change` or `Fuzz the targets` step, or, for a prune, the
`Fail on inputs the merge stopped on` step. The run keeps two artifacts:

- `clusterfuzzlite-<pr|batch|prune>-findings-<attempt>` holds `<target>/address/crash-<sha1>` (or `timeout-`,
  `oom-`). From a pull request or batch run, each input has a `.summary` beside it: libFuzzer's output for it, with
  the Python traceback or the broken rule. Pruning writes the input alone.
- `clusterfuzzlite-<pr|batch|prune>-log-<attempt>` holds the whole fuzz or prune job's log, its color escapes kept
  (`less -R` shows them); a prune's also carries the merge's output, traceback or timeout included, for each input it
  stopped on.

Download them from the run page's **Artifacts** list, or with the GitHub CLI into an empty directory outside the
checkout; GitHub serves artifacts to signed-in users only, and the run id is the last part of the run page's URL:

```sh
mkdir /tmp/fuzz-findings
gh run download <run-id> --repo chippingway/chipping-orchestrator \
  --name clusterfuzzlite-pr-findings-1 --dir /tmp/fuzz-findings
```

Treat the download as untrusted data: a fork's pull request runs its own copy of the workflow. Replay the input on the
commit the run fuzzed. The run's `Check the fuzzed commit` step records it as `Fuzzed commit: <sha>` in the run's
summary and in the log artifact; for a pull request it is the merge commit GitHub tested, which a later merge ref no
longer names, so fetch it by its hash. Then use the [toolchain above](#toolchain-and-installation); the target prints
the traceback or the broken rule and exits non-zero:

```sh
git fetch origin <sha>
git checkout --detach <sha>
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync --with fuzz
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m fuzz.manifest_fuzzer \
  /tmp/fuzz-findings/manifest_fuzzer/address/crash-<sha1>
```

Then [minimize it](#minimizing-a-crash) in the image and
[turn it into a regression](#turning-a-finding-into-a-regression). A timeout, an out-of-memory failure, or a finding
the run marked unreproducible can depend on the limits and the run around it rather than the input alone; replay it in
the [fuzzing image](#reproducing-in-the-fuzzing-image), which applies the limits the options files set.
