# Operations

How the orchestrator is installed, upgraded, checked, launched, supervised, and reconfigured: package installation
and rollback, container images, polling from the agent container and cutting repositories over to it, deploying a
build without migration, continuous integration, documentation publishing, run modes, moving a repository and its work
between worktree roots, the systemd user service, and when an edited `.env` takes effect. The environment-variable
reference is in [`../configuration.md`](../configuration.md), which also routes to the observability settings beside
this page.

## Package installation, upgrades, and rollback

Install the published PyPI package with [pipx][pipx-installation] 1.16.0 or newer. This minimum supports `pipx pin`
and `pipx unpin`, reuse of saved `--pip-args` during upgrades, and forced installs into existing uv environments
([changelog][pipx-changelog]). Check `pipx --version` and upgrade older pipx before following this guide.
Python 3.12, 3.13, and 3.14 are tested.
Poetry and a clone of the orchestrator repository are only needed for [development](../development.md).
The [maintainer guide](../../CONTRIBUTING.md#notes-for-maintainers) describes release publication.

### Install and configure

```sh
pipx install chipping-orchestrator
pipx ensurepath
```

Open a new terminal after `pipx ensurepath` if the command is not yet on `PATH`. If pipx's default interpreter is
older than Python 3.12, select an installed supported one with
`pipx install --python python3.12 chipping-orchestrator`. pipx keeps the package's dependencies in an isolated
environment and exposes the installed `chipping-orchestrator` command. See the [pipx command reference][pipx-cli]
for installer options.

The forced install examples below use `--python python3.12`; substitute the interpreter used by your installation.
Pass it on every forced install: with the uv backend, `pipx install --force` can reset an existing environment to
pipx's default Python when `--python` is omitted.
Ignore pipx's `--python is ignored when --force is passed` warning for uv-backed environments and keep `--python`.
On pip-backed environments, a forced install never changes the interpreter, even with `--python`; use
[`pipx reinstall --python`](#change-the-python-interpreter) to change it on either backend.

Check the installed version with `pipx runpip chipping-orchestrator show chipping-orchestrator`, then save that
version's templates below and configure the live settings. Keep configuration and logs outside the pipx environment.

<a id="download-the-chosen-releases-files"></a>

#### Save the installed version's templates

The basic template `.env.example` and the advanced template `.env.example.advanced` ship inside the package, under
`orchestrator/service/`, so every installation carries the pair written for its own version and nothing has to be
downloaded or cloned. An upgrade or rollback replaces them along with the package, so save a copy outside the pipx
environment for the configuration comparisons below.

Replace `X.Y.Z` with the installed version, including any prerelease suffix. Run these blocks in the same shell.
The saving block reads both templates from the installed package without loading any configuration, so it works
before `.env` exists, and it stops without writing anything when the installed version is not `X.Y.Z`. Its `-I` keeps
the launch directory off the import path, so a source checkout there cannot stand in for the installed package:

```sh
ORCHESTRATOR_VERSION='X.Y.Z'
ORCHESTRATOR_RELEASE_DIR="$HOME/.local/share/chipping-orchestrator/releases/v${ORCHESTRATOR_VERSION:?}"
ORCHESTRATOR_PYTHON="$(pipx environment --value PIPX_HOME)/venvs/chipping-orchestrator/bin/python"
(
  set -eu
  umask 077
  "${ORCHESTRATOR_PYTHON:?}" -I -c '
import sys
from pathlib import Path

from orchestrator import __version__
from orchestrator.service.templates import TEMPLATES, template_text

version, directory = sys.argv[1:]
if __version__ != version:
    sys.exit(f"the installed version is {__version__}, not {version}")
Path(directory).mkdir(parents=True, exist_ok=True)
for name in TEMPLATES:
    Path(directory, name).write_text(template_text(name), encoding="utf-8")
' "${ORCHESTRATOR_VERSION:?}" "${ORCHESTRATOR_RELEASE_DIR:?}"
)
```

Stop if the block fails. Retain these version-matched files for upgrade comparisons and rollback; their directory
does not select targets or become a launch directory.

Versions up to v0.13.0 do not carry their templates in the package; the saving block fails on them because they have
no `orchestrator.service` module. For one of those, such as the previous version of an upgrade from v0.13.0 or the
recorded version of a [dedicated-venv migration](#moving-from-a-dedicated-venv), download both from the root of its
release tag into the same directory instead:

```sh
(
  set -eu
  umask 077
  mkdir -p "${ORCHESTRATOR_RELEASE_DIR:?}"
  for ORCHESTRATOR_TEMPLATE in .env.example .env.example.advanced; do
    curl --fail --location --output "${ORCHESTRATOR_RELEASE_DIR:?}/$ORCHESTRATOR_TEMPLATE" \
      "https://raw.githubusercontent.com/chippingway/chipping-orchestrator/v${ORCHESTRATOR_VERSION:?}/${ORCHESTRATOR_TEMPLATE}"
  done
)
```

#### Configure live settings

For **first setup only**, `~/.config/chipping-orchestrator/.env` and the token files are written one of two ways.
At a terminal, `chipping-orchestrator init` [onboards](#onboarding-with-init): it asks for each setting, writes them
once the last answer confirms them, and goes on to install the service. Without prompts, write `.env` with
`configure`, naming the top of a local clone of the repository to manage and the GitHub logins whose issues and
comments the orchestrator may act on:

```sh
chipping-orchestrator configure --clone "$HOME/src/acme-api" --authors alice
```

`configure` asks nothing, so a script can run it as well as an operator; onboarding writes `.env` through the same
code, so the same answers write the same file. It writes the basic template the installed
version carries, with `REPOS`, `ALLOWED_ISSUE_AUTHORS`, `HITL_HANDLE`, `DEV_AGENT`, `REVIEW_AGENT`, and
`DECOMPOSE_AGENT` set on the template's own lines and every comment kept, and appends `LOG_DIR` naming the absolute
path of `~/.local/state/chipping-orchestrator/logs`. It creates the configuration directory with mode 0700, as it does
`~/.config` where that is missing, whatever the umask, and writes the file whole, with mode 0600. Only `--clone` and
`--authors` are required; each other option replaces a default:

- `--repo OWNER/NAME` — the repository the clone's GitHub remote names.
- `--base-branch BRANCH` — that remote's default branch as the clone recorded it, otherwise the branch checked out.
  Nothing is fetched. A branch given has to be a name git allows for one.
- `--notify LOGINS` — the `--authors` logins, for `HITL_HANDLE`.
- `--dev-agent`, `--review-agent`, and `--decompose-agent` — `claude`, `codex`, and `claude`. Each has to be
  `claude`, `codex`, or `agy`, with an executable of that name on the `PATH` `configure` runs with.

`configure` holds every answer to its field's own check before it reads the clone for the rest of the entry, checks
after that read that the entry can carry the clone's path and the base branch, and does all of it before it writes
anything ([setup checks and clone defaults](../configuration.md#setup-checks-and-clone-defaults)). It exits 1 with one
message on stderr, having written nothing, when an answer is refused or the `REPOS` entry cannot carry it, the message
naming the option; when the clone does not give the rest of the entry; when `.env` already exists, since it never
overwrites one; and when it runs from a source checkout of the orchestrator, which reads its own `.env`
([development](../development.md)).
It writes no token into `.env` and loads no configuration, so it runs on a host that has none yet.

`.env` does not expand `$HOME` or `~`, which is why `LOG_DIR` is written as an absolute path. To change it, edit that
line rather than add another assignment: the first occurrence in `.env` wins.
`orchestrator.log` and the default `analytics.jsonl` then live under `~/.local/state/chipping-orchestrator/logs`.
Without this override, `LOG_DIR` defaults to `<REPO_ROOT>/logs`, inside the installed environment's `site-packages`.
Recreating or uninstalling that environment can delete those logs. For an existing installation using the default,
stop the poller, copy its logs to the external directory, and set an absolute `LOG_DIR` before replacing the
environment. Preserve explicit `ANALYTICS_LOG_PATH` and `TRAJECTORY_LOG_PATH` overrides outside the environment too.
[External storage](external-storage.md) moves logs and the analytics database out of a checkout with checksums and a
rollback.

Edit `~/.config/chipping-orchestrator/.env` to change any of these, following
[basic setup](../configuration.md#basic-setup). To manage another repository, add its entry with `add-repo`, which
reads it off the clone the way `configure` does and edits the `REPOS` line in place, keeping every other line
([adding a repository](../configuration.md#adding-a-repository-with-add-repo)):

```sh
chipping-orchestrator add-repo --clone "$HOME/src/acme-web"
```

Copy only wanted operational overrides from the saved `.env.example.advanced` into that same file. Keep GitHub
tokens in per-repository token files or the launch environment
([credentials](../configuration.md#github-personal-access-token)); `.env` does not load them. The launch directory's
`.env` is never read by an installed package.

Store each `REPOS` repository's token with `set-token`, at its hidden prompt or from a file a script redirects in:

```sh
chipping-orchestrator set-token acme/api
chipping-orchestrator set-token acme/web < "$HOME/acme-web-token.txt"
```

Each run proves the token with one read-only GitHub call for that repository and only then writes
`~/.config/<owner>/<name>/token`, mode 0600 in a 0700 directory, replacing any token there; a token GitHub refuses
leaves the old one in place. It reads no configuration, so it works before `.env` is written, and it never edits
`.env`. Running it again is how a token is rotated ([set-token](../configuration.md#storing-a-token-with-set-token)).
With the settings and tokens in place, [check the setup](#check-compatibility-and-start) before the first start, then
[install the user service](#installing-with-init) with `init` and [start it](#operating) with `start` to keep the
poller running.

### Select an existing environment

`pipx list` shows the installed package and its exposed command. Use `pipx runpip chipping-orchestrator` for package
inspection and dependency checks; it selects the package's isolated environment without activating it.
`command -v chipping-orchestrator` shows the absolute launcher path to use, followed by `run`, in a hand-written
service unit; the unit [`init` installs](#installing-with-init) runs the environment's own interpreter instead.

### Check compatibility and start

Review the installed release's [notes][package-releases] for Python and agent CLI requirements, settings changes,
and workflow-state compatibility. Check the package version, dependency consistency, CLI, and setup before starting a
poller:

```sh
(
  set -eu
  pipx runpip chipping-orchestrator show chipping-orchestrator
  pipx runpip chipping-orchestrator check
  chipping-orchestrator --help
  chipping-orchestrator check
)
```

`pipx runpip chipping-orchestrator check` is pip's dependency check. `chipping-orchestrator check` checks the setup
in the environment the systemd user service runs with ([checking a setup](../configuration.md#checking-a-setup)):
`HOME`, `USER`, and the absolute entries of `PATH`, taken from the shell it runs in, and nothing else from it. Run it
as the service user, from a shell whose `PATH` holds the directories the service is given.

It resolves the settings and target checkouts as a start does, refuses an empty author allowlist, finds a token for
every `REPOS` entry, and finds every agent binary the three roles run on that `PATH`, honoring `CLAUDE_BIN`,
`CODEX_BIN`, and `AGY_BIN` from `.env` and refusing a relative path among them, all in a fresh interpreter started as
the service's process starts. Then it proves each token reads its repository with one read-only GitHub call per entry;
`chipping-orchestrator check --local` leaves those calls out. It exits 0 with one line on stdout, or 1 with one line on
stderr per problem, and never polls an issue, writes a label or workflow state, or starts an agent. It does not prove
the token's write permissions, agent authentication, or compatibility with live issue state. `--help` checks the CLI
only; `run --once` performs a real polling tick and can start agents. Stop on a failed check and repair the settings
before starting or resuming polling.

Releases up to v0.13.0 have no `check` command. On one of them, as after [migrating](#moving-from-a-dedicated-venv)
with that version or [returning](#return-to-the-previous-package-version) to it, leave that line out and check the
settings as that release's own guide describes.

Start in the foreground:

```sh
chipping-orchestrator run
```

Startup diagnostics identify invalid settings, missing `REPOS`, invalid target checkouts, or an empty
`ALLOWED_ISSUE_AUTHORS`. Repair the live `.env` or overriding process/service environment before restarting.
Unknown or removed settings may be ignored, so diagnostics do not replace release-note and template comparisons.
For persistent supervision, use the [systemd user service](#running-under-systemd-user-service).

### Moving from a dedicated venv

For the v0.13.0 installation route at `~/.local/share/chipping-orchestrator/venv`, record the installed version with
`~/.local/share/chipping-orchestrator/venv/bin/python -m pip show chipping-orchestrator`. Keep that exact version and
its tested runtime dependency pins during migration; upgrade separately using the
[upgrade checklist](#upgrade-a-package).
Before stopping, read the recorded release's [notes][package-releases], set `ORCHESTRATOR_VERSION` to that version,
and download its `constraints.txt` using the [pinned procedure](#pin-a-release-and-runtime-dependencies).
[Save its templates](#save-the-installed-versions-templates) from the dedicated venv, with `ORCHESTRATOR_PYTHON` set to
`"$HOME/.local/share/chipping-orchestrator/venv/bin/python"`; a version up to v0.13.0 takes the release-tag download
described there instead. Retain a configuration backup and the service unit as described under
[upgrades](#upgrade-a-package).

Choose a [safe stopping point](#safe-restart-guidance), run `systemctl --user stop orchestrator.service` (or Ctrl+C
the foreground poller), and wait for shutdown. Deactivate the dedicated venv if it is active, then run the constrained
`pipx install` command from that procedure with the recorded version and its constraints, followed by
`pipx ensurepath`. The procedure explicitly selects a supported Python interpreter. Open a new terminal if needed
so the pipx command is on `PATH`.

Keep `~/.config/chipping-orchestrator/.env` and its absolute `LOG_DIR`, along with any explicit analytics or trajectory
paths outside the environment. Skip the first-setup `configure`. Compare the saved templates with the existing
settings and run the [compatibility checks](#check-compatibility-and-start). Confirm the installed version matches
the recorded version before restarting.
v0.13.0 has no `init`, so this migration keeps the hand-written `orchestrator.service` it runs under: replace that
unit's `ExecStart` with the absolute pipx launcher path shown by `command -v chipping-orchestrator`. v0.13.0 polls from
that bare command; add `run` only when an upgrade moves past it, as the [upgrade warning](#upgrade-a-package)
describes. Run `systemctl --user daemon-reload` and `systemctl --user start orchestrator.service`, then check startup
output and polling logs.

Keep the dedicated venv until the new installation passes these checks. If migration fails, stop the new poller,
restore the saved unit and compatible configuration, reload systemd, and restart the dedicated-venv service, honoring
the release's [rollback restrictions](#return-to-the-previous-package-version). Remove the old venv only after a
successful migration; subsequent upgrades and rollback use the pipx procedures below.

### Upgrade a package

**v0.17.0 changes the analytics database's storage settings.** The package accepts v0.16.0 pinned state and the
analytics schema is unchanged. If you run the database, use the matching `analytics-db/` files and set
`POSTGRES_DATA_DIR` in the database's Compose settings. Follow the
[storage migration procedure](external-storage.md#migrating-an-existing-deployment) before recreating the service
on a new path. Reserve `POSTGRES_INITIALIZE_NEW_DATABASE=yes` for the first start of a brand-new database.
The [v0.17.0 upgrade notes](../release-timeline.md#v0170) also cover Codex session log reads with trajectories
disabled and the larger records when enabled. The [agent container](#running-the-agent-container-as-a-service)
is optional.

**v0.16.0 changes what agents are asked and what analytics records.** Pinned state stays at version 1, so records
v0.15.0 wrote are admitted, and an analytics database needs no schema update. The analytics log, on by default, now
also holds bounded text agents wrote — task descriptions, review findings, and usefulness scores — masked of
credentials only, and a change-request feedback post v0.15.0 left unanchored is posted once more. Read the
[v0.16.0 upgrade notes](../release-timeline.md#v0160) before restarting.

**v0.15.0 requires version-1 pinned state.** Records written by v0.14.0 have no `schema_version`, so v0.15.0 and later
refuse them and preserve their issues and artifacts without resuming the work. Read the
[v0.15.0 upgrade notes](../release-timeline.md#v0150) and follow
[Deploying without migration](#deploying-without-migration) before restarting; do not add a version field to old
records or replace them with fresh state. Analytics installations also need the release's schema and rollup update
before their next sync or dashboard read.

**v0.14.0 changes the polling command.** Upgrading from v0.13.0 or earlier requires starting the poller as
`chipping-orchestrator run`. The bare command prints the help listing every command and exits 0, and a polling flag
given before any command is a usage error naming its `run` form, for example `chipping-orchestrator run --once`.
Before starting the upgraded package, append `run` to every launch line, script, and timer that runs the bare command,
and move any polling flag after it.

A hand-written unit whose `ExecStart` is the bare command would exit 0 on every start, and `Restart=always` would
relaunch it every `RestartSec` without it ever polling. Append `run` to its `ExecStart` and run
`systemctl --user daemon-reload` before starting it, or
[replace it with the unit `init` installs](#moving-from-the-hand-written-unit). A
[rollback](#return-to-the-previous-package-version) to v0.13.0 or earlier needs the bare form back, since those
releases refuse `run`, and has no `init`.

Package changes are operator-initiated. Use `pipx upgrade-all --skip chipping-orchestrator` for routine updates of
other apps so they do not change the package under a running poller. Before upgrading:

1. Read the [release notes][package-releases] for the version you intend to install and record that version. Check
   compatibility with the current Python, agents, targets, and live workflow state. Where that version cannot read the
   workflow state the installed one wrote, follow [Deploying without migration](#deploying-without-migration), which
   uses the backup and install steps below: no upgrade converts that state, and the work it cannot read does not
   resume. Record the current `Version` from `pipx runpip chipping-orchestrator show chipping-orchestrator` and retain
   its templates; if they are missing, [save them](#save-the-installed-versions-templates) now, while that version is
   still the one installed.
2. Choose a [safe stopping point](#safe-restart-guidance), preferably with no live agent child. Stop the service
   with `chipping-orchestrator stop` (`systemctl --user stop orchestrator.service` on a host still running the
   hand-written unit of v0.13.0 or earlier), or Ctrl+C the foreground command, and wait for shutdown. Stop every
   poller using this pipx environment before changing it.
3. Back up settings and retain the previous release selection:

   ```sh
   ORCHESTRATOR_PREVIOUS_VERSION='A.B.C'
   ORCHESTRATOR_PREVIOUS_RELEASE_DIR="$HOME/.local/share/chipping-orchestrator/releases/v${ORCHESTRATOR_PREVIOUS_VERSION:?}"
   ORCHESTRATOR_BACKUP_DIR="$HOME/.local/share/chipping-orchestrator/backups/$(date -u +%Y%m%dT%H%M%SZ)"
   (
     set -eu
     umask 077
     mkdir -p "${ORCHESTRATOR_BACKUP_DIR:?}"
     cp -a "$HOME/.config/chipping-orchestrator" "${ORCHESTRATOR_BACKUP_DIR:?}/configuration"
     printf '%s\n' "${ORCHESTRATOR_PREVIOUS_VERSION:?}" > "${ORCHESTRATOR_BACKUP_DIR:?}/version.txt"
   )
   ```

   Replace `A.B.C` with the recorded version. Also retain custom service units, referenced environment files, and
   process/service overrides with their existing access restrictions. Keep credentials, clones, worktrees, and
   external log paths in place.
4. For an unconstrained, unpinned installation, upgrade to the latest available release:

   ```sh
   pipx upgrade chipping-orchestrator
   pipx runpip chipping-orchestrator show chipping-orchestrator
   ```

   An enabled [release-age cooldown](../security.md#checklist-mapping) is saved and reused by upgrades and forced
   installs unless `PIPX_COOLDOWN` or explicit `--cooldown` overrides it; `pipx reinstall` always uses the saved
   window and ignores `PIPX_COOLDOWN`. If it hides a fresh release you have reviewed, add `--cooldown 0` (or a shorter
   window) to the upgrade or recovery install, for example
   `pipx install --force --python python3.12 --cooldown 0 "chipping-orchestrator==X.Y.Z"`.
   pipx saves the chosen window, including zero, for later upgrades and forced installs; restore your usual window
   explicitly on the next package change if needed.

   For a constrained installation, repeat the [pinned procedure](#pin-a-release-and-runtime-dependencies) with the
   new version and its own constraints. `pipx upgrade` reuses the `--pip-args` saved at installation, including the
   previous release's constraint path. To return to unconstrained, unpinned releases, use the forced reinstall
   command in that section. After a rollback without constraints, run `pipx unpin chipping-orchestrator` before
   the upgrade above, with the poller stopped.

   Stop if installation fails or the displayed `Version` differs from the version reviewed in step 1. For an
   unconstrained installation, recover that reviewed version explicitly (replace `X.Y.Z` with it):

   ```sh
   pipx install --force --python python3.12 "chipping-orchestrator==X.Y.Z"
   pipx runpip chipping-orchestrator show chipping-orchestrator
   ```

   Leave the poller stopped until the intended version is installed and passes checks.
5. On every upgrade, [save the templates](#save-the-installed-versions-templates) the intended version installed and
   [compare configuration](#compare-configuration-across-versions) before resuming.
6. Repeat [compatibility checks](#check-compatibility-and-start), then start `chipping-orchestrator run` again or run
   `chipping-orchestrator start`, which [checks the settings locally](#operating) once more, starts the service, and
   reports it active or prints the last lines of its journal. A host still on the hand-written unit
   [replaces it](#moving-from-the-hand-written-unit) before that start. Run `chipping-orchestrator init` before it
   when the interpreter path or the agents' directories changed, which rewrites and reloads the unit; editing `.env`
   alone needs no reload. Check startup output and logs for connections and polling.

If a release requires a different Python interpreter, follow
[Change the Python interpreter](#change-the-python-interpreter) before installing it.

If a release changes the analytics database schema, stop the analytics sync job with the poller and apply that
release's `analytics-db/init/01-schema.sql` before the next sync, as
[upgrading an existing database](../observability/analytics-database.md#upgrading-an-existing-database) describes: a
sync whose INSERT names columns the table lacks fails and commits nothing, and a changed rollup is rebuilt only by
dropping it and reapplying. Stored rows are not converted.

### Change the Python interpreter

Provision a supported interpreter and stop every poller using the environment. Record the installed `Version` with
`pipx runpip chipping-orchestrator show chipping-orchestrator`.
For a pinned installation, unpin before reinstalling and restore the pin after a successful reinstall:

```sh
pipx unpin chipping-orchestrator
pipx reinstall --python python3.13 chipping-orchestrator
pipx pin chipping-orchestrator
pipx runpip chipping-orchestrator show chipping-orchestrator
```

Substitute the chosen interpreter; skip the unpin and pin commands for an unpinned installation. Reinstall reuses
the saved package requirement and installation options, including constraints and the cooldown window. It ignores
`PIPX_COOLDOWN` and has no `--cooldown` option.

A saved `==X.Y.Z` keeps that version, while a bare package name can install the newest available release.
`pipx upgrade` and `pipx upgrade-all` replace a saved version requirement with the bare package name, so a later
interpreter-only reinstall can also upgrade the orchestrator. The constrained procedure avoids those upgrade
commands and retains `==X.Y.Z`.

Confirm the displayed `Version` matches the intended release; for an interpreter-only change, it must match the
recorded version. If it differs, use the explicit version install in [Upgrade a package](#upgrade-a-package) or the
[pinned procedure](#pin-a-release-and-runtime-dependencies) with the chosen interpreter to install the intended
release. Keep the poller stopped if any command fails. Retain the external settings and logs, then repeat
compatibility checks before restarting.

### Compare configuration across versions

Release notes identify added, renamed, or removed settings, changed defaults, stricter validation, and any migration
or rollback restrictions. Compare the retained templates and the live settings in the same shell as the upgrade:

```sh
diff -u "${ORCHESTRATOR_PREVIOUS_RELEASE_DIR:?}/.env.example" "${ORCHESTRATOR_RELEASE_DIR:?}/.env.example"
diff -u "${ORCHESTRATOR_PREVIOUS_RELEASE_DIR:?}/.env.example.advanced" "${ORCHESTRATOR_RELEASE_DIR:?}/.env.example.advanced"
diff -u "${ORCHESTRATOR_RELEASE_DIR:?}/.env.example" "$HOME/.config/chipping-orchestrator/.env"
```

`diff` exits 1 when files differ; review those differences. Merge required changes into the existing `.env` rather
than replacing it. Keep local target paths, author lists, agent specs, budgets, and other deliberate overrides.
For a changed default, decide whether to adopt it or explicitly retain the previous value. Check selected advanced
settings and service overrides too; commented examples are not active settings.

Keep the backup and record edits. Older versions can ignore new settings or reject values accepted by a newer one,
so review startup diagnostics after every repair and after rollback.

### Return to the previous package version

Read both releases' rollback notes: restoring `.env` does not undo workflow state written on GitHub. Returning an
older binary to workflow state a newer one wrote is not a supported procedure for this release
([C-03](../contracts.md#c-03-persisted-and-externally-consumed-formats)): nothing converts that state back, and the
older version is not promised to read it. A return carries no such risk only while the newer version has not polled,
as after a failed installation or check; otherwise treat it as a
[deployment without migration](#deploying-without-migration) that keeps from the older version every issue the newer
one wrote. Before returning to a version that cannot handle late split state, complete the
[workflow drain](#rolling-back-to-an-older-orchestrator) with the newer package running and `DECOMPOSE=off`.
Honor other release-specific restrictions, then stop the process and supervisor and wait for shutdown.
Returning to v0.13.0 or earlier also takes away the service `init` installed, since those releases have no `init`
and refuse the `run` its unit launches: while the newer package is still installed, run
`chipping-orchestrator remove`, which [stops, disables, and deletes](#removing) that unit and keeps everything else.

Select the retained backup explicitly, replacing `YYYYMMDDTHHMMSSZ` with its timestamp:

```sh
ORCHESTRATOR_BACKUP_DIR="$HOME/.local/share/chipping-orchestrator/backups/YYYYMMDDTHHMMSSZ"
ORCHESTRATOR_PREVIOUS_VERSION="$(cat "${ORCHESTRATOR_BACKUP_DIR:?}/version.txt")"
```

Stop if the backup or version record is missing. For a constrained installation, repeat the
[pinned procedure](#pin-a-release-and-runtime-dependencies) with the recorded previous version and that version's
own constraints. For an unconstrained installation, reinstall the recorded version:

```sh
pipx install --force --python python3.12 "chipping-orchestrator==${ORCHESTRATOR_PREVIOUS_VERSION:?}"
```

Stop if installation fails.
After a successful rollback, run `pipx pin chipping-orchestrator` to prevent `pipx upgrade` and `pipx upgrade-all`
from replacing the chosen version ([pipx pinning][pipx-pinning]). Unpin only for a planned upgrade or
[interpreter change](#change-the-python-interpreter) while the poller is stopped.

Restore or translate configuration only where the older version requires it. Preserve the current `.env` before
restoring the backup; if `.env.pre-rollback` already exists, use another filename throughout:

```sh
(
  set -eu
  umask 077
  test ! -e "$HOME/.config/chipping-orchestrator/.env.pre-rollback"
  cp -p "$HOME/.config/chipping-orchestrator/.env" "$HOME/.config/chipping-orchestrator/.env.pre-rollback"
  cp -p "${ORCHESTRATOR_BACKUP_DIR:?}/configuration/.env" "$HOME/.config/chipping-orchestrator/.env"
)
```

Compare the restored settings with the saved current file:

```sh
diff -u "$HOME/.config/chipping-orchestrator/.env" "$HOME/.config/chipping-orchestrator/.env.pre-rollback"
```

`diff` exits 1 when files differ. Reconcile edits made since the backup with the older version's supported settings,
keeping compatible target paths, author lists, log paths, and other deliberate overrides. Review process/service
overrides too.

Returning to v0.13.0 or earlier also returns the poller to the bare command, since those releases refuse `run`, and
to a hand-written unit, since they have no `init`. Where the service `init` installed is still there because the
older package was installed before `remove` ran, run
`systemctl --user disable --now chipping-orchestrator.service` and delete
`~/.config/systemd/user/chipping-orchestrator.service`, whose `ExecStart` runs `run`. Then remove `run` from launch
lines and from the hand-written unit's `ExecStart`, or restore the unit retained before the upgrade (on a host that
never had one, write it as that release's guide describes), and run `systemctl --user daemon-reload`.

Repeat [compatibility checks](#check-compatibility-and-start), confirm the restored version, then restart and inspect
startup output and logs. Keep external logs and credentials at their existing paths throughout.

### Pin a release and runtime dependencies

For reproducible installs, upgrades, or rollback, choose a release whose matching [GitHub release][package-releases]
includes `constraints.txt`. Set `ORCHESTRATOR_VERSION` to that exact version, with the same release directory the
[saving block](#save-the-installed-versions-templates) uses, and download its runtime constraints there:

```sh
ORCHESTRATOR_VERSION='X.Y.Z'
ORCHESTRATOR_RELEASE_DIR="$HOME/.local/share/chipping-orchestrator/releases/v${ORCHESTRATOR_VERSION:?}"
(
  set -eu
  umask 077
  mkdir -p "${ORCHESTRATOR_RELEASE_DIR:?}"
  curl --fail --location --output "${ORCHESTRATOR_RELEASE_DIR:?}/constraints.txt" \
    "https://github.com/chippingway/chipping-orchestrator/releases/download/v${ORCHESTRATOR_VERSION:?}/constraints.txt"
)
```

Stop if the download fails. Select an installed Python supported by the chosen release; for an existing environment,
pass its interpreter on every forced install (`python3.12` below). To use a different interpreter, first follow
[Change the Python interpreter](#change-the-python-interpreter), then use the chosen interpreter in the forced
install below.

For a fresh release you have reviewed, add `--cooldown 0` (or a shorter window) to the command below if an enabled
[release-age cooldown](../security.md#checklist-mapping) would exclude it or any constrained dependency. Explicit
`--cooldown` overrides both `PIPX_COOLDOWN` and the saved value, and pipx saves the chosen window, including zero,
for later upgrades and forced installs. Restore your usual window explicitly on the next package change if needed.

Use an absolute `ORCHESTRATOR_RELEASE_DIR` path without whitespace: the uv backend splits constraint paths on
whitespace even when quoted. If `$HOME` contains spaces, set `ORCHESTRATOR_RELEASE_DIR` to a directory whose absolute
path has no whitespace, download the constraints there, and save the templates there after installing; retain it for
later reinstalls.

With the poller stopped, install the chosen version using those constraints:

```sh
pipx install --force --python python3.12 \
  --pip-args="--constraint ${ORCHESTRATOR_RELEASE_DIR:?}/constraints.txt" \
  "chipping-orchestrator==${ORCHESTRATOR_VERSION:?}"
```

`pipx install --force` requests a forced reinstall and keeps an existing environment's recorded installer backend.
The `--pip-args` constraint is applied by pip or uv, whichever that
environment uses. [Pip constraints][pip-constraints]
restrict runtime dependency versions; the explicit package requirement selects the orchestrator version.
Keep `--upgrade` out of `--pip-args`: pipx supplies it during upgrades, and uv rejects duplicate flags.
Use each release's own constraints, compare settings, and repeat compatibility checks before starting.

After a successful installation, [save its templates](#save-the-installed-versions-templates) into the same release
directory, then run `pipx pin chipping-orchestrator` to exclude the environment from routine upgrades. pipx saves the
installation's `--pip-args`; unpinning alone leaves the constraint path in place. Upgrade a constrained installation
by repeating this procedure for the new version with its own templates and constraints.

To return to the latest release without saved constraints, stop every poller using the environment and run:

```sh
pipx install --force --python python3.12 chipping-orchestrator
```

The forced install replaces the saved pip arguments and clears the pin, permitting subsequent upgrades.
Compare configuration and repeat compatibility checks before restarting.

[package-releases]: https://github.com/chippingway/chipping-orchestrator/releases
[pipx-installation]: https://pipx.pypa.io/stable/how-to/install-pipx.html
[pipx-cli]: https://pipx.pypa.io/stable/reference/cli.html
[pipx-changelog]: https://pipx.pypa.io/stable/changelog.html
[pipx-pinning]: https://pipx.pypa.io/stable/how-to/pin-packages.html
[pip-constraints]: https://pip.pypa.io/en/stable/user_guide/#constraints-files

## Container images

The root [`Dockerfile`](../../Dockerfile) builds the orchestrator into a Linux image from a checkout, so an image can
carry an unreleased commit as well as a release. It has two targets, both run by a non-root account:

- `agent`, the default, runs `chipping-orchestrator run` beside Git, CA certificates, bash, ripgrep, and pinned Linux
  releases of Codex, Claude Code, and Antigravity, through an entry point that first checks that the CLIs are signed
  in, and starts the session bus and keyring Antigravity keeps its sign-in in.
- `runtime` carries the installed package alone, launching the console script directly, for a consumer that launches
  no agent, such as the
  [scheduled analytics sync](../observability/analytics-database.md#scheduled-sync-in-a-container).

This section builds, checks, records, and rebuilds the images and derives images with a target's toolchain.
[Signing the agent CLIs in](#signing-the-agent-clis-in-in-a-container) covers the agent's home volume and its
accounts, and [running the agent container as a service](#running-the-agent-container-as-a-service) the container
the daemon runs in. Inside a container,
agents still run with their approval and sandbox checks disabled, as the [security checklist](../security.md)
describes: what the container's account can reach is what they can reach.

### Build an image

Build from the top of a clean checkout of the revision to deploy. The build reads no credential and needs none, so
pass no token, `--secret`, or `--ssh`. It downloads the pinned base image, the locked Python packages, and the three
CLI releases, and refuses any artifact whose digest differs from its pin:

```sh
for target in agent runtime; do
  docker build --target "$target" \
    --build-arg AGENT_UID="$(id -u)" --build-arg AGENT_GID="$(id -g)" \
    --build-arg SOURCE_REVISION="$(git rev-parse HEAD)" \
    --tag "chipping-orchestrator:$target" .
done
```

BuildKit, Docker's default builder, sends only what [`Dockerfile.dockerignore`](../../Dockerfile.dockerignore)
allowlists: the manifest, the lock, `poetry.toml`, `README.md`, `LICENSE`, the builder's hashed requirements, the
agent image's entry point, its start checks, and the Codex and Claude Code policy files it installs, the Python
modules in the package's tracked directories, and the two `.env` templates the package ships. It lets the
package in one level at a time, leaving out every name that does not end in `.py` and then letting that level's tracked
directories back in by name, so a file without that extension, such as a token, never arrives, and a directory nobody
tracks, such as `build/` or `__pycache__/`, is never entered. Nothing inside a directory named like a module, such as
`scratch.py/`, arrives either, since the levels cannot tell one from a module. `.git`, `.env` files, tokens, virtual
environments, caches, build output, logs, backups, worktrees, agent state, and `analytics-db/` never reach the daemon.
A new package directory needs its line in the ignore file, which [the image checks](#check-the-images) derive from the
tracked tree. Without `.git`, Poetry cannot tell an untracked file from a tracked one, so an untracked module in a
tracked directory would still be packaged: build from a clean checkout. The root `.dockerignore` stays the
[fuzzing image's](../development.md#reproducing-in-the-fuzzing-image) own allowlist.

What the stages do:

- **Builder.** Poetry 2.5.1 and `poetry-plugin-export` 1.10.1, the versions CI and the release procedure pin, install
  from [`docker/poetry-requirements.txt`](../../docker/poetry-requirements.txt) with `--require-hashes`. They check the
  lock, export its main group with every artifact's hash, and build the checkout's wheel. Only the export and the
  wheel leave this stage.
- **Python environment.** `/opt/chipping-orchestrator` is a virtual environment of its own. The export installs into
  it first, with `--require-hashes` and binary wheels only, then the wheel with `--no-deps`, and `pip check` confirms
  the export satisfied it. Neither image carries Poetry, `poetry.lock`, the `dev`, `docs`, `dashboard`, or `fuzz`
  group, or Git metadata. The export stays at `/usr/local/share/chipping-orchestrator/requirements.txt` as the record
  of what the environment was installed from.
- **Layer order.** The export leaves out the project itself, so a change of version alone reuses the dependency layer
  and rebuilds only the wheel's. In `agent` the system packages and CLIs sit below the Python environment, so a new
  package keeps every tool layer.

The builder's requirements pin Poetry and everything it needs for Python 3.12 to 3.14. To move them with the CI pin,
regenerate them from the checkout's root the way the
[fuzzing image's tooling](../development.md#reproducing-in-the-fuzzing-image) is, with the export plugin installed:

```sh
scratch=$(mktemp -d)
cp poetry.toml "$scratch/"
tools() { env -u VIRTUAL_ENV -u CONDA_PREFIX poetry -C "$scratch" "$@"; }
tools init -n --name image-builder-tools --python '>=3.12,<3.15'
tools add -q --lock poetry==2.5.1 poetry-plugin-export==1.10.1
tools export -q --only main -o "$PWD/docker/poetry-requirements.txt"
```

### The account and its IDs

Both targets run as `agent`, whose home is `/home/agent`, with the UID and GID the `AGENT_UID` and `AGENT_GID` build
arguments give, 1000 by default. 0 for either stops the build, and so does a UID the base image already gives an
account, such as 33 (`www-data`), whose name and home the container would otherwise resolve. A GID the base image
already assigns, such as 100 (`users`), becomes the account's group. Build with the IDs of the host account that owns
the project and log directories the container writes to, as the commands above do. What the container creates there
then keeps that owner, and Git sees clones owned by the user running it, with no `safe.directory` exception. Changing
an ID means rebuilding, which rebuilds every layer built after the account. Do not change it with `docker run --user`:
the account's name, home, and passwd entry are built for the image's IDs, and Docker sets `HOME` from that entry.

Every executable lives outside the home: the package under `/opt/chipping-orchestrator`, the CLIs under `/opt/codex`,
`/opt/claude-code`, and `/opt/antigravity`, each linked from `/usr/local/bin`. A home mounted empty still finds every
tool. Docker fills a new, empty named volume mounted at `/home/agent` from the image, with the account's ownership; a
bind-mounted host directory keeps its own, so give it to `AGENT_UID`.

### Agent CLI releases

Each CLI is the Linux release its own installer would download, checked against the digest its publisher lists:

- **Codex 0.177.4** — the standalone package `codex-package-<target>.tar.gz` from the `rust-v0.177.4` GitHub release,
  checked against the SHA-256 the release lists for it. Its `codex` executable is statically linked against musl;
  the voice helper it bundles under `codex-resources/voice/` links glibc and the GStreamer and GLib libraries beside
  it, and the build does not check that helper.
- **Claude Code 2.1.348** — the native `claude` from
  `https://downloads.claude.ai/claude-code-releases/2.1.348/<platform>/claude`, checked against the SHA-256 that
  release's `manifest.json` lists. It links glibc.
- **Antigravity 1.5.31** — the archive the update manifest
  `https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests/linux_<arch>.json` names, checked
  against the manifest's SHA-512, and installed as `agy`. It links glibc. Its installer fetches only the current
  release, so the image pins the download path the manifest gave for this one, build number included.

The publishers release these for amd64 and arm64 alone. The build's `TARGETARCH` selects the matching downloads, so
`docker build --platform linux/arm64` builds the arm64 image, and any other architecture stops the build. Each build
then checks on the image itself that the Claude Code and Antigravity executables resolve every library they link and
that each CLI's `--version` names its pinned release. Git, bash, and ripgrep are there for the agents' own commands,
and D-Bus and GNOME Keyring for Antigravity's sign-in.

The CLIs' copies belong to root, so the agent account cannot overwrite them, and each CLI is kept from updating
itself:

- **Codex** — the managed configuration the image installs at `/etc/codex/managed_config.toml`, which overrides the
  home's `config.toml`, sets `check_for_update_on_startup = false`, so the interactive CLI neither looks for a newer
  release nor offers one, and `codex doctor` reports the check off. `codex update` finds no installation method it
  can update and stops.
- **Claude Code** — the managed settings at `/etc/claude-code/managed-settings.json` set `DISABLE_UPDATES`, which
  turns off the background updater and makes `claude update` refuse; `claude doctor` reports updates disabled.
- **Antigravity** — the image sets `AGY_CLI_DISABLE_AUTO_UPDATE=true`, so `agy` logs its updater disabled at start;
  without it the updater still finds `/opt/antigravity/bin` unwritable and skips, and `agy update` fails.

To move a CLI, change its build arguments at the top of the `Dockerfile`: the version, the digest for each
architecture, and for Antigravity the build number in the manifest's `url`. Codex lists each asset's `digest` at
`https://api.github.com/repos/openai/codex/releases/tags/rust-v<version>`, Claude Code each platform's `checksum` at
`https://downloads.claude.ai/claude-code-releases/<version>/manifest.json`, and Antigravity's two manifests name
theirs. Then rebuild and run the [image checks](#check-the-images), which confirm that each CLI reports its pinned
release and that its help still lists every option name in the command lines the orchestrator builds by default.
Arguments an agent setting such as `DEV_AGENT` adds after the backend name are not checked, nor are option values.

### Record provenance

`org.opencontainers.image.revision` carries the `SOURCE_REVISION` the build was given, `unknown` without one, and
`org.opencontainers.image.base.name` the pinned base image. `agent` adds the release of each CLI under
`io.github.chippingway.chipping-orchestrator.<cli>.version`. After building on the deployment host, record the image
ID, its labels, the versions it runs, and its dependency export somewhere outside the checkout and outside every
directory a container mounts, for example:

```sh
image=chipping-orchestrator:agent
record="$HOME/.local/state/chipping-orchestrator/images/$(date -u +%Y%m%dT%H%M%SZ).txt"
mkdir -p "$(dirname "$record")"
{
  docker image inspect --format '{{.Id}} {{json .Config.Labels}}' "$image"
  docker run --rm "$image" --version
  docker run --rm --entrypoint sh "$image" -c 'codex --version; claude --version; agy --version'
  docker run --rm --entrypoint cat "$image" /usr/local/share/chipping-orchestrator/requirements.txt
} > "$record"
```

Record each derived image below the same way. Building with `--provenance=mode=max` also attaches BuildKit's own
provenance attestation where the image store keeps attestations.

### Upgrade, roll back, and rebuild

A container's package changes only when its image is rebuilt and the container recreated from it. The installed
package carries no checkout and no `.git`, so the polling loop never probes for upstream merges and never exits to
restart; the [restart wrapper](../development.md#development-restart-wrapper)'s pull-and-relaunch is for source
checkouts. An image upgrade is a package upgrade: read the release notes, compare the templates the two versions
carry, and [deploy without migration](#deploying-without-migration) when the new build cannot read the running
pollers' work.

To upgrade, build the new revision under a tag of its own, keep the previous image tagged, stop the container, and
recreate it from the new image. To roll back, recreate it from the previous image, within the limits
[returning to the previous package version](#return-to-the-previous-package-version) sets. Derived images build
`FROM` a tag, so rebuild each after rebuilding `agent`.

A rebuild of an unchanged checkout reuses the build cache. The base image, the CLIs, and the builder's tooling move
only when their pins change. The Debian packages come from the archive when their layer first builds, so take the
archive's later security updates with `docker build --no-cache`, which rebuilds every layer.

### Install a published release instead

Building from a checkout is the default, and the way an image carries an unreleased commit. To run a release exactly
as PyPI publishes it, with the dependency versions its [constraints](#pin-a-release-and-runtime-dependencies) pin,
derive an image from `agent` that replaces its whole Python environment with one holding the release. Put this
`Dockerfile` in a directory of its own beside the release's downloaded `constraints.txt`:

```dockerfile
ARG AGENT_IMAGE=chipping-orchestrator:agent
FROM ${AGENT_IMAGE}
USER root
ARG ORCHESTRATOR_VERSION
COPY --chmod=0644 constraints.txt /usr/local/share/chipping-orchestrator/constraints.txt
RUN rm -rf /opt/chipping-orchestrator /usr/local/share/chipping-orchestrator/requirements.txt \
    && python3 -m venv /opt/chipping-orchestrator \
    && /opt/chipping-orchestrator/bin/python -m pip install --no-cache-dir --only-binary :all: \
        --constraint /usr/local/share/chipping-orchestrator/constraints.txt \
        "chipping-orchestrator==${ORCHESTRATOR_VERSION:?}" \
    && /opt/chipping-orchestrator/bin/python -m pip check \
    && test "$(chipping-orchestrator --version)" = "chipping-orchestrator ${ORCHESTRATOR_VERSION}"
USER agent
```

Build it there with `docker build --build-arg ORCHESTRATOR_VERSION=X.Y.Z --tag chipping-orchestrator:X.Y.Z .`. A new
environment keeps the checkout's package from standing in for a release of the same version, which pip would
otherwise count as installed, and drops what only the checkout needed. pip resolves the release from PyPI without
hashes, as the pipx procedure does. The constraints replace the checkout's export as the record of what the
environment was installed from, so record them in its place; `--chmod` lets the account read them, which the
download's private mode would not. The CLIs, the tools, and the account come from the base image.

### Derived images for target toolchains

Agents build and test each target repository inside the container, and the commands `VERIFY_COMMANDS` runs do too, so
the image has to carry each target's build and test tools. Add them in an image built `FROM` `agent`, never by editing
the tracked `Dockerfile`:

- Install as root under `/opt` or `/usr`, never under `/home/agent`, so a mounted home cannot hide a tool, and end with
  `USER agent` so the image runs as the account again. Keep the entry point and command.
- Check the toolchain's supported distribution and architecture against the image, Debian 13 on amd64 or arm64 with
  Python 3.12, and stop the build on anything else; then run the tool once.
- Build each in a directory of its own, never in a project directory, and rebuild it whenever `agent` is rebuilt.

#### Poetry for this repository

When this repository is itself a target, its agents run `env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync` and
`env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run` in its worktrees. Its image needs Poetry 2.5.1, which its
`requires-poetry` admits and CI pins, installed apart from the orchestrator's own environment. Copy
`docker/poetry-requirements.txt` from the checkout `agent` was built from into the directory beside this `Dockerfile`:

```dockerfile
ARG AGENT_IMAGE=chipping-orchestrator:agent
FROM ${AGENT_IMAGE}
USER root
COPY poetry-requirements.txt /opt/poetry-requirements.txt
RUN set -e; \
    . /etc/os-release; \
    if [ "${ID}" != debian ] || [ "${VERSION_ID}" != 13 ]; then \
        echo "these requirements are checked on Debian 13, not ${PRETTY_NAME}" >&2; exit 1; \
    fi; \
    case "$(dpkg --print-architecture)" in \
        amd64 | arm64) ;; \
        *) echo "these requirements are checked on amd64 and arm64 alone" >&2; exit 1 ;; \
    esac; \
    if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then \
        echo "Poetry 2.5.1 here needs Python 3.12 or later" >&2; exit 1; \
    fi; \
    python3 -m venv /opt/poetry; \
    /opt/poetry/bin/python -m pip install --no-cache-dir --require-hashes -r /opt/poetry-requirements.txt; \
    ln -s /opt/poetry/bin/poetry /usr/local/bin/poetry; \
    poetry --version | grep -qwF 2.5.1
USER agent
```

Build it with `docker build --tag chipping-orchestrator:poetry .` there. Poetry keeps its cache under the agent's home
and each worktree's environment in that worktree's `.venv/`, so both grow with the worktrees a deployment keeps.

#### Swift for a Swift package

A Swift package target, such as 6Money, which `swift build` and `swift test` build and test and which finds SQLite
through `pkg-config`, needs the Swift toolchain swift.org publishes for Debian 13, its build dependencies, and
`libsqlite3-dev` and `pkg-config`. The toolchain is refused unless swift.org's Swift 6 release key signed it:

```dockerfile
ARG AGENT_IMAGE=chipping-orchestrator:agent
FROM ${AGENT_IMAGE}
USER root
ARG SWIFT_VERSION=6.4.4
ARG SWIFT_SIGNER_FINGERPRINT=52BB7E3DE28A71BE22EC05FFEF80A866B47A981F
SHELL ["/bin/bash", "-euo", "pipefail", "-c"]
RUN . /etc/os-release; \
    if [ "${ID}" != debian ] || [ "${VERSION_ID}" != 13 ]; then \
        echo "the debian13 toolchain needs Debian 13, not ${PRETTY_NAME}" >&2; exit 1; \
    fi; \
    case "$(dpkg --print-architecture)" in \
        amd64) platform=debian13 ;; \
        arm64) platform=debian13-aarch64 ;; \
        *) echo "swift.org publishes no Debian 13 toolchain for this architecture" >&2; exit 1 ;; \
    esac; \
    apt-get update; \
    apt-get install -y --no-install-recommends binutils-gold curl gcc gpg gpgv libcurl4-openssl-dev libedit-dev \
        libicu-dev libncurses-dev libpython3-dev libsqlite3-dev libstdc++-14-dev libxml2-dev pkg-config tzdata \
        uuid-dev; \
    rm -rf /var/lib/apt/lists/*; \
    release="swift-${SWIFT_VERSION}-RELEASE"; \
    url="https://download.swift.org/swift-${SWIFT_VERSION}-release/${platform}/${release}/${release}-${platform}.tar.gz"; \
    curl -fsSL -o /tmp/swift.tar.gz "${url}"; \
    curl -fsSL -o /tmp/swift.tar.gz.sig "${url}.sig"; \
    keys="$(mktemp -d)"; \
    curl -fsSL --compressed https://www.swift.org/keys/all-keys.asc \
        | gpg --homedir "${keys}" --dearmor > "${keys}/swift.gpg"; \
    gpgv --homedir "${keys}" --status-fd 1 --keyring "${keys}/swift.gpg" /tmp/swift.tar.gz.sig /tmp/swift.tar.gz \
        | grep "^\[GNUPG:\] VALIDSIG .* ${SWIFT_SIGNER_FINGERPRINT}\$" > /dev/null; \
    mkdir -p /opt/swift; \
    tar -xzf /tmp/swift.tar.gz -C /opt/swift --strip-components=1 --no-same-owner; \
    chmod -R o+r /opt/swift/usr/lib/swift; \
    rm -rf "${keys}" /tmp/swift.tar.gz /tmp/swift.tar.gz.sig
ENV PATH="/opt/swift/usr/bin:${PATH}"
RUN swift --version 2>&1 | grep -F "Swift version ${SWIFT_VERSION}" > /dev/null \
    && pkg-config --exists sqlite3
USER agent
```

To move Swift, change `SWIFT_VERSION` after checking that swift.org still publishes a Debian 13 toolchain for both
architectures and signs it with the same key; a new key changes `SWIFT_SIGNER_FINGERPRINT` too. `VERIFY_COMMANDS` is
one list for every repository a poller serves, so the poller serving this target sets
`VERIFY_COMMANDS=swift build;swift test`.

### Check the images

The checks under `tests/repository/` never sign a CLI in or run an authenticated request. Each says why it skips:

- [`test_image_context.py`](../../tests/repository/test_image_context.py) holds, without Docker, what the
  `Dockerfile` declares and that the ignore file's package patterns are exactly the ones the tracked tree calls for.
  What the ignore file lets through is checked only where a daemon with BuildKit answers: a copy of the tracked tree,
  planted with what a working checkout carries beside it, a token without an extension, modules under untracked
  build directories, and files inside a directory named like a module included, is sent, and exactly the allowlisted
  tracked files have to arrive. Without a daemon that check skips.
- [`test_image_builds.py`](../../tests/repository/test_image_builds.py) builds both targets, and the Poetry image
  above, from such a planted copy. It checks the account, the tools, each CLI's version through the image's own
  executable, and that each CLI's help lists every option name in the orchestrator's default command lines, with an
  empty home mounted and the root filesystem read-only. It also checks that nothing planted reaches an image, the
  installed versions against the export and the lock, that a change of version alone reuses every layer but the
  wheel's, that a UID the base image already assigns stops the build while a shared GID leaves the account its name
  and home, and that the installed package never probes for upstream merges.
  Building downloads the base image, the Python packages, and the three CLI releases, so it runs only with
  `IMAGE_BUILD_TESTS=1` and a daemon with BuildKit, and skips otherwise. CI sets no such variable.
- [`test_agent_bootstrap.py`](../../tests/repository/test_agent_bootstrap.py) runs the entry point and the bootstrap
  script on the host, without Docker, with fake CLIs, a fake session bus and keyring, and a disposable home. It checks
  that setup runs in the given home and directory with the bus up and starts nothing, that `run` starts the
  orchestrator only once every named CLI is signed in, that the keyring is created, then unlocked, and that a
  missing login, an API-billing variable, a damaged or replaced keyring, a home the account cannot write, and bad
  settings are each refused with what to do, deleting nothing. It also runs the start checks on this checkout's own
  settings loader over the home's `.env`, read as an installed package reads it, and checks that settings that do
  not load, a failing `git` included, are refused, as are a billing setting or a `CLAUDE_CODE_OAUTH_TOKEN` they would
  hand the agents, a CLI path they name that is not signed in, a Codex login file without tokens, and a relative
  `CODEX_HOME` or `CLAUDE_CONFIG_DIR`. The sign-ins a refusal prints, for a `CODEX_HOME` or `CLAUDE_CONFIG_DIR` the
  settings set and for executables at paths with a space, are run in setup, and the next start has to succeed. The
  runbook's Codex import, run as written, has to keep the saved login when given an empty file or one without
  tokens, and replace it with one that has them.
- [`test_agent_home_volume.py`](../../tests/repository/test_agent_home_volume.py) builds the agent image, and one with
  the fake CLIs in place of the real ones, over disposable named volumes. It checks that the bootstrap script creates
  the volume for the account and keeps it, refuses one holding files that another account owns, also when Docker fails
  to inspect it, that the repair it suggests works for an image whose GID is shared with `users`, and that setup and a
  later daemon start share one home: the same account, home, and directory, the sign-ins and the keyring kept, and the
  orchestrator started once. With the image's GNOME Keyring, it checks that a login keyring it cannot read stops setup
  and the start, and is kept, until the keyrings are moved aside. With the real CLIs, it checks that a home nobody
  signed in to, an API key, a cloud login setting or a Claude token in the orchestrator's settings file, a Codex
  login file without tokens, a relative `CODEX_HOME`, and a `CLAUDE_CONFIG_DIR` in the settings, which the printed
  sign-in carries, each stop the start; that each pinned CLI keeps the image's update and login policies; and that
  the runbook's Codex import, run there as written, keeps the saved login when given `{}` and takes a file with
  synthetic tokens. It runs only with `IMAGE_BUILD_TESTS=1`, like the builds.

```sh
IMAGE_BUILD_TESTS=1 .venv/bin/python -m pytest tests/repository/test_image_builds.py \
  tests/repository/test_agent_home_volume.py -ra
```

## Signing the agent CLIs in, in a container

The `agent` image runs Codex, Claude Code, and Antigravity on the accounts an operator signs in to once, never on API
keys. Everything the CLIs keep, their sign-ins, conversation histories, indexes, and caches, lives in the account's
home, `/home/agent`, which is a named Docker volume of its own, so it outlives every container that mounts it.
[`docker/bootstrap.sh`](../../docker/bootstrap.sh) provisions that volume and opens a setup shell over it; the image's
entry point, [`docker/entrypoint.sh`](../../docker/entrypoint.sh), starts the services the sign-ins need and, with
the start checks in [`docker/start_checks.py`](../../docker/start_checks.py), refuses to start polling until they are
there. [Running the agent container as a service](#running-the-agent-container-as-a-service) defines the daemon's
container; whatever starts it mounts the same volume at `/home/agent` and the project directory at its own path, and
passes `--init`, as the setup shell does.

### The home volume

`docker/bootstrap.sh volume` creates the volume, labeled `io.github.chippingway.chipping-orchestrator.agent-home`,
when there is none, and checks that the volume belongs to the image's account. The script changes no volume. One
still empty, a new one included, is filled from the image's home the first time a container mounts it, as Docker
fills any empty volume mounted over a directory, which gives it the account's ownership, mode `0700`, and the image's
home files. One another account owns is refused, also when Docker fails to inspect it, with the command that would
hand it over, to run only deliberately. It reads three settings from the environment:

- `AGENT_IMAGE` — the agent image, already built on this host; `chipping-orchestrator:agent` by default.
- `AGENT_HOME_VOLUME` — the volume's name; `chipping-orchestrator-agent-home` by default. Give each deployment its
  own, explicitly, when more than one runs on a host.
- `PROJECT_DIR` — for `setup`, the absolute path of the project directory the daemon mounts.

```sh
AGENT_HOME_VOLUME=chipping-orchestrator-agent-home docker/bootstrap.sh volume
```

Removing or recreating a container leaves the volume. The script creates it outside any Compose project, and a
Compose project that mounts it has to declare it by its name as external, so that `docker compose down`, with or
without `--volumes`, leaves it:

```yaml
volumes:
  agent-home:
    name: chipping-orchestrator-agent-home
    external: true
```

A service then mounts it as `agent-home:/home/agent`. Declared as an ordinary named volume instead, it belongs to the
project, and `docker compose down --volumes` deletes it with everything signed in to. Outside Compose, `docker volume
rm` and `docker volume prune --all` delete it. The image's IDs have to match the owner of a volume that holds files;
an image rebuilt with other IDs is refused rather than given someone else's home.

### Sign in from the setup shell

Stop every container that uses the volume first: `setup` refuses while one runs, since one keyring daemon at a time
writes the keyring. Then open the shell from the checkout:

```sh
AGENT_HOME_VOLUME=chipping-orchestrator-agent-home PROJECT_DIR=/srv/projects docker/bootstrap.sh setup
```

The shell runs in a container removed when it exits, as the daemon's account, with the volume as its home and
`PROJECT_DIR` mounted at its own path as the working directory, as the daemon gets them. Nothing polls there and no
sign-in is checked. `docker/bootstrap.sh setup COMMAND ...` runs one command in that place instead of the shell. Sign
each CLI in that the configured agents use:

- **Codex** — `codex login --device-auth` prints a link and a one-time code, valid for 15 minutes; open the link in the
  host's browser, sign in to the ChatGPT account, and enter the code. The login stays in `~/.codex/auth.json`.
- **Claude Code** — `claude auth login` signs in to a Claude subscription. It prints a link for the host's browser
  when it cannot open one, and takes back the code the page shows. The login stays in `~/.claude/.credentials.json`.
- **Antigravity** — `agy login` finds no browser in the container, so it prints a link for the host's browser, as
  `agy login --no-browser` does anywhere; paste back the authorization code or the whole address the browser lands
  on. The login stays in the container's GNOME Keyring, under `~/.local/share/keyrings/`.
  `agy login --status` reports it.

When the orchestrator's settings set `CODEX_HOME` or `CLAUDE_CONFIG_DIR`, the agents' Codex or Claude Code keeps its
login in that directory instead, which the setup shell, never loading the settings, does not know. Run the sign-in
the start's refusal prints, which carries the directory, creating it first for Codex, or remove the setting to use
the default. Keep such a directory absolute and inside `/home/agent`: agents run in each issue's worktree, where a
relative one names a different directory, so the start refuses it, and the home volume keeps nothing outside
`/home/agent`.

The host's D-Bus, keyring, and browser profile never enter a container: each page opens in the host's browser from
the link the CLI prints, and only the code comes back. Antigravity's keyring is the container's own. The entry point
starts a D-Bus session bus in the container and GNOME Keyring's Secret Service on it, creating the login keyring on
the first start under a random password it writes beside it as `login.password`, and unlocking it with that password
on every later start, in any container given the same home. The volume is therefore the keyring's only protection:
whoever can read the volume can read every sign-in in it, which is no more than Docker access already grants.

To check the sign-ins and settings the way the daemon's start will, without polling, run the daemon's mode on
`--help` with what the [start checks](#what-the-daemons-start-checks) require of polling: the project directory and
the logs leaf mounted at their own paths, the first as the working directory, the deployment's `REPOS`,
`WORKTREES_DIR`, `LOG_DIR`, and `ALLOWED_ISSUE_AUTHORS`, and a token for every repository. Here, with the example's
paths, the token is a `GITHUB_TOKEN` the shell exports, passed by name, which needs no token directory in the volume:

```sh
projects=/srv/chipping-orchestrator/projects
logs=/home/operator/.local/state/chipping-orchestrator/logs/agent
docker run --rm --init \
  --mount type=volume,source=chipping-orchestrator-agent-home,target=/home/agent \
  --mount type=bind,source=$projects,target=$projects --workdir $projects \
  --mount type=bind,source=$logs,target=$logs \
  --env "REPOS=acme/api|$projects/api|main" --env WORKTREES_DIR=$projects/wt-orchestrator \
  --env LOG_DIR=$logs --env ALLOWED_ISSUE_AUTHORS=operator-login --env GITHUB_TOKEN \
  chipping-orchestrator:agent run --help
```

Printing the console script's help shows that, in this container, the settings loaded and hand the agents no billing
setting, every repository has a token and its paths, the keyring unlocked, and each CLI `AGENT_LOGINS` names reported
its account's sign-in. It speaks for the daemon's container only when that gets the same environment, `AGENT_LOGINS`
included, and mounts; a deployment in token-file mode reads each repository's own file instead, which only its
`deployment.sh up` binds; and no provider is asked, so a sign-in or token revoked there still passes until it is
used.

### What the daemon's start checks

The image's command is `run`. Before it becomes `chipping-orchestrator run`, the entry point refuses, with exit
status 78 and nothing in the home deleted:

- a home the account does not own or cannot write;
- any of `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`,
  `CLAUDE_CODE_USE_FOUNDRY`, `OPENAI_API_KEY`, `CODEX_API_KEY`, `GEMINI_API_KEY`, or `AGY_ADC_AUTH` set in the
  container's environment, since each would bill an API or cloud account instead of the signed-in one;
- any of them that the orchestrator's own settings, `~/.config/chipping-orchestrator/.env` in the home, would hand
  its agents. The entry point runs its start checks on the orchestrator's interpreter, which loads those settings as
  the daemon will; a key the agents never receive, such as `GEMINI_API_KEY`, passes. Settings that do not load, for
  any reason, a passing `git` failure included, are refused too, since what the agents would get is then unknown, and
  so are start checks that cannot run at all. A `REPOS` clone the container does not have is among them, named by the
  settings' own diagnostic;
- a repository without a token: with no `GITHUB_TOKEN` set, its own `~/.config/<owner>/<repo>/token` missing, empty,
  or unreadable by the account, named with the repository and the file. A token file that does not decode as UTF-8 stops
  the settings from loading instead, so its refusal is the one above for settings that do not load, naming neither the
  repository nor the file. For the container as a whole, a `GITHUB_TOKEN` set but empty, and, with none set, an
  `ORCHESTRATOR_TOKEN_FILE`, which would read one file for every repository in place of each one's own. An
  `ANALYTICS_DB_URL` that is not off is refused too, and a `POSTGRES_PASSWORD` or `PGPASSWORD` that is not empty:
  polling never reads them; the agents' environment filter keeps the URL and `PGPASSWORD`, so every agent would receive
  them, and strips `POSTGRES_PASSWORD`, which the orchestrator itself would still hold;
- a `WORKTREES_DIR` that is not set, and a worktree root, `LOG_DIR`, or directory of a sink that is on, the runtime log
  `LOG_DIR/orchestrator.log` among them, that is not an existing directory the account reaches and writes, such as one
  inside a directory the account cannot search; and a sink that, its
  links followed as the daemon's open follows them, passes through a missing directory, lands on a directory, on a file
  the account cannot write or that is no regular file, such as a socket or a FIFO, or on a link ending in `/`, `.`, or
  `..`, or lands anywhere but below `LOG_DIR` as the container resolves it, such as in its private `/tmp`. Each of
  these names every repository polled, since a mistyped root would start without the worktrees and host records the
  real one holds, and a sink outside the logs is lost with the container;
- a checkout the poller could not use where it stands, named with its repository and the `git worktree repair` or
  `git worktree move` that puts it back, changing nothing: a linked worktree two levels below `WORKTREES_DIR` whose
  `.git` names clone metadata the container does not reach, or whose clone registers it elsewhere, and one in a
  configured repository's directory that belongs to another clone than `REPOS` lists or is a repository of its own, its
  `.git` a directory, or whose `.git` is a link, through which git reads another checkout's registration and branch,
  or names no git directory, as an empty one does; anything at an `issue-N` path there that holds no `.git`, such as
  a copy of a worktree that left it behind, its contents kept; a worktree a configured clone registers whose `gitdir`
  file cannot be read, that the account cannot search, that the container does not reach, that does not name the
  registration back, that git cannot open as one of the clone's worktrees, or whose work tree git reads elsewhere, as a
  `core.worktree` setting makes it; a clone `REPOS` lists that is a linked worktree its registration names elsewhere,
  as it does a copy, a primary checkout whose `.git` file names a git directory of its own, as
  `git clone --separate-git-dir` makes one, passing; a clone whose git directory, or the `worktrees` directory in it
  where git registers each worktree, is there but no directory the account writes, such as a file, which is kept, and
  a repository's directory below `WORKTREES_DIR`, where the poller makes its checkouts, that is there but no directory
  the account writes, or is a link, which the poller does not follow, even before any checkout is made through it; a
  clone whose primary checkout stands on an issue's branch, which git then checks out nowhere else; an issue's
  checkout, the worktree on the issue's branch, or else `issue-N` or the decomposer's `decompose-N` in the
  repository's directory, standing anywhere but where `WORKTREES_DIR` puts it, such as under a previous root or behind
  a link below the root, which the poller does not follow, a link at an issue's checkout path, to another's checkout
  or dangling, included, the link kept; and a checkout at `issue-N` that stands on another branch than the issue's,
  which the poller refuses to work in, reuse, or remove, though one rebasing the issue's branch, as an interrupted
  rebase leaves it, passes; git resolves each checkout's branch, so a clone that keeps its refs in a reftable is read
  like any other;
- a worktree root, or a directory in it, that the account writes but cannot list, or a directory below the root that
  it cannot search, each of which would hide a checkout there, one of another clone included, from the checks above:
  the root named with every repository polled, a configured repository's directory, or one in it, with that
  repository, and any other directory by its path, what it holds kept;
- a keyring that is there without its password, or that does not unlock with it, and one GNOME Keyring could not
  read: it keeps new sign-ins in a `login_1.keyring` beside the unreadable one instead, where no later container
  finds them, so setup and the start both refuse while a `login_*.keyring` is there;
- a CLI that `AGENT_LOGINS` names and that is not signed in, asked as the executable the settings launch,
  `CODEX_BIN`, `CLAUDE_BIN`, or `AGY_BIN`, in the environment the agents get: Codex unless `login status` succeeds
  and its `auth.json`, under `CODEX_HOME` when the agents get one, holds an access and a refresh token, since Codex
  counts a file without them, even `{}`, as a ChatGPT login; Claude Code unless `auth status --json` reports the
  `claude.ai` login; and Antigravity unless `login --status` succeeds. The refusal names each one and the command
  that signs it in, or, for a `CLAUDE_CODE_OAUTH_TOKEN` the agents would get, the setting to remove. For Codex and
  Claude Code it names the directory it looked in, and with a `CODEX_HOME` or `CLAUDE_CONFIG_DIR` the agents get,
  the command sets it; either setting relative is refused, with no command, since each issue's worktree would
  resolve it to another directory.

`AGENT_LOGINS` is all three, `codex claude agy`, by default; set it in the container's environment to the CLIs the
configured roles use, separated by commas or spaces, such as `AGENT_LOGINS=codex,claude`. Any other argument than
`run` or `setup`, such as `--version`, goes to the console script without starting or checking anything.

The image also keeps the CLIs from falling back to API billing on their own. Codex's managed configuration,
`/etc/codex/managed_config.toml`, keeps its login in `auth.json` and accepts only a ChatGPT login: `codex login
status` counts an API-key `auth.json` as not signed in, and a run logs it out instead of using it. Claude Code's
managed settings, `/etc/claude-code/managed-settings.json`, set `forceLoginMethod` to `claudeai`, so it signs in only
to a Claude.ai account and refuses to run on an API key. Both files take precedence over the settings in the home.
Agents still run with the permission and sandbox flags their [command specs](../workflow/command-specs.md) give them;
neither file changes those.

### Refresh and reauthentication

Each CLI refreshes its own sign-in and writes the result where the sign-in lives, in the home, so a refresh outlives
the container. A sign-in that expires or is revoked, such as a Codex refresh token that has expired or was already
used, fails the agent runs that need it the way it would on a host. Such a login can still pass the start checks,
which ask each CLI's own status command, and Codex and Claude Code answer that from the saved files, so a start may
print no command to follow. To sign in again, stop the daemon's container, open the setup shell, sign the CLI in,
and start the container again; the next start refuses until every CLI `AGENT_LOGINS` names is signed in. Signing
out is `codex logout`, `claude auth logout`, or `agy logout` there.

The setup shell never loads the orchestrator's settings, so a plain sign-in or sign-out there reaches `~/.codex` or
`~/.claude` even where the settings give the agents `CODEX_HOME` or `CLAUDE_CONFIG_DIR`, and leaves the daemon's
login as it was. There, give every sign-in and sign-out the same absolute directory the settings name, creating it
first for Codex; for settings naming `/home/agent/work-codex` and `/home/agent/work-claude`:

```sh
CODEX_HOME=/home/agent/work-codex codex logout
mkdir -p /home/agent/work-codex && CODEX_HOME=/home/agent/work-codex codex login --device-auth
CLAUDE_CONFIG_DIR=/home/agent/work-claude claude auth logout
CLAUDE_CONFIG_DIR=/home/agent/work-claude claude auth login
```

### Back up and restore the home

Back up the whole volume, never single files: the keyring and its password only work together, and the histories and
indexes beside the sign-ins are part of the home. Stop every container that uses the volume, then write the archive
outside the checkout and every directory a container mounts:

```sh
volume=chipping-orchestrator-agent-home
image=chipping-orchestrator:agent
backup="$HOME/.local/state/chipping-orchestrator/agent-home/$(date -u +%Y%m%dT%H%M%SZ).tar"
mkdir -p -m 0700 "$(dirname "$backup")"
(umask 077 && docker run --rm --network none --entrypoint tar \
  --mount "type=volume,source=$volume,target=/home/agent,readonly" \
  "$image" -C /home/agent -cf - . > "$backup")
```

The archive holds every sign-in, so keep it as a secret. To restore, provision a new volume and unpack the archive
into it, then point the containers at that volume:

```sh
AGENT_HOME_VOLUME=chipping-orchestrator-agent-home-restored docker/bootstrap.sh volume
docker run --rm --interactive --network none --entrypoint tar \
  --mount type=volume,source=chipping-orchestrator-agent-home-restored,target=/home/agent \
  chipping-orchestrator:agent -C /home/agent -xf - < "$backup"
```

When a start finds the keyring without its password, a password that does not unlock it, or a keyring GNOME Keyring
could not read, restore `~/.local/share/keyrings/` from a backup taken before, keyring and password together. Moving
the directory aside instead keeps the old files for later recovery and signs Antigravity out; the next setup shell or
start creates a new keyring, and Antigravity signs in again there.

### Provider-specific limits

- **Codex.** Where the account or its workspace does not allow device codes, sign in with `codex login` on a
  machine with a browser, where it keeps the login in `~/.codex/auth.json`, and hand that file to a setup command's
  standard input. The command below stages it beside the saved login and replaces that only once `codex login
  status`, run on the staged copy, accepts it and the image's start checks find an access and a refresh token in it.
  An empty, malformed, or API-key file fails the first check, and one without tokens, which Codex counts as a ChatGPT
  login even when it is `{}`, fails the second; either leaves the saved login as it was. Neither check asks OpenAI
  whether the tokens still work. The command fills `~/.codex`, so it serves agents only while the orchestrator's
  settings set no `CODEX_HOME`. Use the login only in the container from then on, since Codex refuses a refresh
  token another copy already used:

  ```sh
  AGENT_HOME_VOLUME=chipping-orchestrator-agent-home PROJECT_DIR=/srv/projects docker/bootstrap.sh setup sh -c '
    umask 077 && mkdir -p ~/.codex && staged=$(mktemp -d ~/.codex/import.XXXXXX) && trap "rm -rf $staged" EXIT &&
    cat > "$staged/auth.json" && CODEX_HOME="$staged" codex login status &&
    python3 -I /usr/local/lib/chipping-orchestrator/start_checks.py --codex-tokens "$staged/auth.json" &&
    mv "$staged/auth.json" ~/.codex/' < ~/.codex/auth.json
  ```

- **Claude Code.** Only the subscription sign-in kept in the home counts. `CLAUDE_CODE_OAUTH_TOKEN` is not one of
  the billing settings: the orchestrator hands it to its agents. The start catches it only because it asks Claude
  Code in the agents' environment, where a token from the container's environment or the orchestrator's settings
  makes it report an `oauth_token` login. The token overrides the subscription login, so signing in again changes
  nothing: the refusal names it, and removing it from both places lets the next start use the login already saved.
  A token added to the settings after the start is not checked until the next one. Under the managed settings
  `claude auth login --console` opens the Claude.ai sign-in rather than an API account's.
- **Antigravity.** Its sign-in is readable only where the entry point started the keyring: in the setup shell and in
  the daemon's container. A shell from `docker exec` has no session bus, so sign `agy` in and check it from the setup
  shell, never there.
- **Every CLI.** The checks read the environment and the sign-in each CLI reports. A model provider configured in a
  CLI's own settings in the home is the operator's to leave out.

### What the operator confirms

The [checks](#check-the-images) run fake CLIs on disposable homes and volumes and never sign a real account in. After
signing in, and again after recreating the daemon's container from a rebuilt image, confirm by hand: a minimal
headless request through each CLI the roles use, such as `codex exec`, `claude -p`, and `agy --print`, served by the
same account before and after; that an agent session resumes after the recreation; and that Antigravity's sign-in
sits in the container's keyring, with `agy login --status` succeeding after a restart.

## Running the agent container as a service

[`docker/compose.yml`](../../docker/compose.yml) runs the agent image as one Compose service, `agent`, contained by
what it mounts, what it may do, how much it may use, and the network it leaves through. Every value it reads comes
from a settings file of the deployment's own, which [`docker/deployment.sh`](../../docker/deployment.sh) checks
against the host before it starts the service, and with which it probes what the container reaches. The service
mounts the [home volume](#the-home-volume) and starts the image's `run` mode, so the CLIs are signed in first. The
same settings file gives the orchestrator what it polls with: the repositories, the worktree root, the logs and sinks,
the issue authors it acts for, and the verification commands, each over whatever the home's
`~/.config/chipping-orchestrator/.env` sets for it. Every other orchestrator setting, such as the agents and roles,
stays in that `.env`, and neither file holds a GitHub token: the deployment hands each repository its
[credentials](#repositories-and-credentials). The [agent container boundary](../security.md#agent-container-boundary)
describes what the container keeps the agents from and what it leaves to the operator.

Run every command in this section, Compose's, the scripts', and the policy's installation, from a checkout of this
repository outside `PROJECT_DIR`, `LOG_DIR`, and every other directory the container mounts, such as one in
`/opt/chipping-orchestrator` that only the operator can write. The agents can rewrite anything under the mounts, a
checkout under a mounted `~/git` included, and Compose runs whatever configuration it is given, as
[Docker's Compose trust model](https://docs.docker.com/compose/trust-model/) explains: the next command would run
their `docker/compose.yml` or script as the operator, or install their policy as root. Keep that checkout at a commit
you have read, and read what changes before updating it.

### The deployment's settings

Copy [`docker/deployment.env.example`](../../docker/deployment.env.example) to
`~/.config/chipping-orchestrator/deployment.env`, outside every directory the container mounts, and edit the copy. It
holds no secret. `AGENT_HOME_VOLUME`, `PROJECT_DIR`, `LOG_DIR`, `REPOS`, `WORKTREES_DIR`, and `ALLOWED_ISSUE_AUTHORS`
are required, and Compose renders nothing without them; every other line repeats the file's default, or, for the
repositories' token files, an example:

- `COMPOSE_PROJECT_NAME` — the Compose project, `chipping-orchestrator`. Give each deployment on a host its own, with
  its own home volume, bridge name, and subnets, and list each bridge in the host's
  [one outbound policy](#one-policy-for-every-deployment). A target that needs other limits or storage, such as a
  Swift package whose builds need more memory than a Poetry project's, gets a deployment, and a settings file, of its
  own.
- `AGENT_IMAGE` — the agent image, already built on this host; the service never pulls it.
- `AGENT_HOME_VOLUME` — the volume `docker/bootstrap.sh volume` provisions. The file declares it external, so
  `docker compose down`, with or without `--volumes`, leaves it.
- `PROJECT_DIR` and `LOG_DIR` — absolute, normalized paths of existing directories, mounted at the same paths in the
  container, as [below](#what-the-container-mounts). `LOG_DIR` is the orchestrator's log directory too: give each
  deployment a directory of its own in the logs leaf, since [two pollers](#running-more-than-one-poller) never share
  one.
- `REPOS` — the repositories this deployment polls, in the [`REPOS` syntax](../configuration.md#repos-syntax), each
  clone an absolute path below `PROJECT_DIR`, so the host and the container name it alike.
- `WORKTREES_DIR` — the worktree root, an absolute path below `PROJECT_DIR` apart from every clone. It holds the
  issues' worktrees and the [host records](#running-more-than-one-poller), so name it explicitly, and change it only
  as [moving a repository between roots](#moving-a-repository-between-roots) describes.
- `ANALYTICS_LOG_PATH`, `EVENT_LOG_PATH`, and `TRAJECTORY_LOG_PATH` — the
  [sinks](external-storage.md#logs-and-sinks), each one on a path below `LOG_DIR`. The analytics sink is
  `analytics.jsonl` in `LOG_DIR` unless set, and off when set empty or `off`; the other two stay off unless set. Turn
  the audit sink, `EVENT_LOG_PATH`, off by leaving it empty: it reads any other value, `off` included, as its path.
- `ALLOWED_ISSUE_AUTHORS` — the logins whose issues and comments the orchestrator acts on, as the
  [comment trust boundary](../security.md#comment-trust-boundary-allowed_issue_authors) describes.
- `VERIFY_COMMANDS` and `VERIFY_TIMEOUT` — the [verification gate](../configuration.md#local-verification-gate) of
  this deployment's repositories, none by default, and its per-command timeout in seconds, 600 by default.
- `AGENT_LOGINS` — the CLIs the [start checks](#what-the-daemons-start-checks) require signed in.
- `GITHUB_TOKEN_FILES` — each repository's token file on the host, `owner/name=/absolute/path` entries separated by
  spaces, read by `docker/deployment.sh` alone, as [credentials](#repositories-and-credentials) describes.
- `AGENT_CPUS`, `AGENT_MEMORY`, `AGENT_PIDS`, `TMP_SIZE`, `CACHE_DIR`, `STOP_GRACE_PERIOD`, `LOG_MAX_SIZE`, and
  `LOG_MAX_FILES` — [resources and storage](#resources-and-storage).
- `AGENT_BRIDGE`, `AGENT_SUBNET`, `AGENT_IPV6`, and `AGENT_SUBNET_V6` — the
  [network](#the-network-and-its-outbound-policy).

Compose fills in a `$NAME` in a value written bare or in double quotes from the shell that runs it, or from an earlier
line, so write a value that keeps a `$` for the container, such as a verification command that reads a variable, in
single quotes, `VERIFY_COMMANDS='test -n "$HOME"'`, or with `$$` for each `$`. `check`, `render`, and `probe` refuse a
settings file that gives a GitHub token, under any of its names, an `ANALYTICS_DB_URL`, off or not, since a line can
read it before a later one turns it off, or the database's password as `POSTGRES_PASSWORD` or `PGPASSWORD`, and a
setting Compose fills in from a token, an `ANALYTICS_DB_URL` that is not off, or a database password that the shell
exports, since the credential would reach the container in it, past the filters that keep it from the agents and the
verification commands. They name each setting alone, and refuse both before Compose reads the settings with the value of
a credential the shell exports in them: they ask Compose first with a stand-in for every credential, showing any problem
it finds in the file; then with none exported, its diagnostics silenced, for the credentials the file gives; and then
with a stand-in in place of each exported credential that is not empty, leaving every other one as it is, so that a
`${NAME:-…}` or `${NAME:+…}` takes the branch it takes for the service. `probe` asks with its `REPOS` placeholder in
place, as it runs. Compose's diagnostic in the first step names no credential the shell exports, but one for a line it
cannot parse, such as an unterminated quote, may quote that line, whatever it holds, a credential the file gives
included. They also refuse a value quoted over several lines a further line of which starts with `NAME=`, since the
settings Compose lists cannot tell it from a setting of its own.

A target whose verification differs gets a deployment of its own, with its own settings file, Compose project, home
volume, project directory, log directory, bridge, and subnets. A Swift package verified with `swift build` and
`swift test` on a [Swift image](#swift-for-a-swift-package), beside a deployment for a Poetry project, differs from the
example in these lines, here with the example's paths and a Swift image built under its revision:

```sh
COMPOSE_PROJECT_NAME=chipping-orchestrator-swift
AGENT_IMAGE=chipping-orchestrator:swift-0123abc
AGENT_HOME_VOLUME=chipping-orchestrator-swift-home
PROJECT_DIR=/srv/chipping-orchestrator/swift
LOG_DIR=/home/operator/.local/state/chipping-orchestrator/logs/swift
REPOS=acme/money|/srv/chipping-orchestrator/swift/money|main
WORKTREES_DIR=/srv/chipping-orchestrator/swift/wt-orchestrator
GITHUB_TOKEN_FILES=acme/money=/home/operator/.config/acme/money/token
VERIFY_COMMANDS=swift build;swift test
VERIFY_TIMEOUT=1800
AGENT_MEMORY=12g
AGENT_BRIDGE=orch-swift0
AGENT_SUBNET=172.31.242.0/24
AGENT_SUBNET_V6=fd5c:9e1b:7a42:242::/64
```

Check the file, and give it to every command:

```sh
settings=~/.config/chipping-orchestrator/deployment.env
DEPLOYMENT_ENV=$settings docker/deployment.sh check
```

Start the service only after its bridge's outbound policy is installed and verified, as
[the network](#the-network-and-its-outbound-policy) describes, and stop it before removing that policy. Start it, and
recreate it after a change, with `deployment.sh up`, never a bare `docker compose up`, which binds no token file and
skips the check.

Compose takes a variable exported in the shell over the file's, and so does the check, so run both from a shell that
exports none of these names but, in [launch-token mode](#repositories-and-credentials), `GITHUB_TOKEN`. `check`
refuses, naming each problem, a `PROJECT_DIR` or `LOG_DIR` that is not an
absolute, normalized, existing directory, that is `/`, or that overlaps the other, `/home/agent`, or the
[external storage](external-storage.md#layout) state directory, `~/.local/state/chipping-orchestrator` under the
home of the account running the check, anywhere but its `logs` leaf; either one holding the host's home, the settings
file, Docker's data root, or the home volume's storage; and a home volume that does not exist. A local home volume
that binds a directory hands the container that directory as `/home/agent`. When the directory exists, `check` refuses
it on the same grounds, and when it holds Docker's data root, `PROJECT_DIR`, or `LOG_DIR`; when it is missing,
`check` judges nothing of it and reports its storage as unmeasured, and Docker refuses to mount the volume when a
container starts, creating nothing. Otherwise it prints the filesystem under each directory and under the home volume,
with its size and free space: Docker's data root for a local volume, the directory a local volume binds, and, for
storage it cannot measure, such as another driver's, a block device's, or a missing directory's, a line saying so,
and then the `AGENT_IMAGE` it found, with its image ID and the source revision it was built from.
Docker itself refuses a relative or missing directory when it creates the container, and creates neither. Each of
these refusals compares resolved paths alone: `check` does not look at filesystems mounted beneath either directory,
which a bind mount [carries with it](https://docs.docker.com/engine/storage/bind-mounts/#recursive-mounts) by
default, so keeping sensitive storage from being mounted there is the operator's.

`check` then refuses the polling settings the container could not use where the host does: a `REPOS` clone or the
`WORKTREES_DIR` that is not an existing directory below `PROJECT_DIR`, or that resolves out of it through a link; a
worktree root that overlaps a clone, compared as the settings spell them, with no link resolved, so where either
reaches its directory through a link, confirm with `realpath` that the two stay apart; a sink that is on and is not
below `LOG_DIR`, whose directory does not exist, or that, its links followed as the filesystem follows them, leaves
`LOG_DIR`, passes through a missing directory, or lands on a directory or on a link ending in `/`, `.`, or `..`; a
`VERIFY_TIMEOUT` that is not a positive number of seconds; each repository without credentials, by name, and a token
given both ways, as [below](#repositories-and-credentials); and an `AGENT_IMAGE` this host does not have. It reads
`REPOS` whole, an entry a line as well as `;`-separated, and its refusal of `PROJECT_DIR`, `LOG_DIR`, the worktree
root, or a sink's directory, unset, empty, or missing, names every repository `REPOS` lists. It takes a sink set
empty, `off`, `disabled`, or `none` as off, while the orchestrator reads `EVENT_LOG_PATH` as off only when empty, so
the container's start checks refuse `EVENT_LOG_PATH=off` as a relative path that `check` passed.

### Repositories and credentials

The orchestrator reads a repository's GitHub token from `GITHUB_TOKEN` when its environment has one, and otherwise
from the repository's own file, `~/.config/<owner>/<repo>/token` in its home, as on a host
([tokens](../configuration.md#github-personal-access-token)). A deployment supplies one of the two, chosen by
`GITHUB_TOKEN_FILES`, and never a settings or `.env` line, which
[C-11](../contracts.md#c-11-credentials-and-execution-boundaries) forbids:

- **Token files.** `GITHUB_TOKEN_FILES` lists each repository's token file on the host, and `deployment.sh up` binds
  each file alone, read-only, at `/home/agent/.config/<owner>/<repo>/token`, after making the directory it is bound in,
  in the home volume, as the image's account, since Docker would make it as root. A host poller's
  [`set-token`](../configuration.md#storing-a-token-with-set-token) file serves as it is. This is the mode for
  repositories of different owners, since a fine-grained token covers one owner's. The container's environment then
  holds neither `GITHUB_TOKEN` nor `ORCHESTRATOR_TOKEN_FILE`. `check` refuses a repository `REPOS` lists without a
  file, a file for one it does not list, a file that does not exist or that lies under `PROJECT_DIR`, `LOG_DIR`, the
  home volume's mountpoint, or its storage, or that is the settings file itself, and a shell that exports
  `GITHUB_TOKEN` as well. Whether a file is readable and holds a token is for the start checks in the container.
- **A launch token.** With `GITHUB_TOKEN_FILES` empty, export `GITHUB_TOKEN` in the shell that runs `up`: the service
  passes it by name, so it is in the container's environment and in no file. `check` refuses, naming each repository,
  where that shell exports none. Docker keeps the value in the container's configuration, which `docker inspect` shows
  to anyone the daemon answers, and a container Docker restarts keeps it; recreating the container needs it exported
  again.

In either mode, `check`, `render`, and `probe` refuse, before running anything, so that none hands a credential to a
container, and naming the setting, never its value, a settings file that gives `GITHUB_TOKEN`, in any spelling Compose
reads, such as `GITHUB_TOKEN: …` or `export GITHUB_TOKEN=…`, which Compose would pass otherwise, a GitHub token under
one of the aliases `.env` refuses, such as `GH_TOKEN`, any `ANALYTICS_DB_URL`, or a `POSTGRES_PASSWORD` or
`PGPASSWORD`, and a setting [filled in from a credential](#the-deployments-settings); a line Compose
[cannot parse](#the-deployments-settings) may be quoted in its diagnostic. Inside the
container, the [start checks](#what-the-daemons-start-checks) refuse, before anything polls, each repository left
without a token, naming it and the file it would be read from, except a token file that does not decode, which stops
the settings from loading. No database credential reaches the container: the service passes none, and the start
checks refuse an `ANALYTICS_DB_URL`, `POSTGRES_PASSWORD`, or `PGPASSWORD` the home's settings give. The agents'
environment, and the verification commands', carry no GitHub token in either mode, since the orchestrator
[filters](../architecture.md#environment-filtering-agentsenvironmentfilter_agent_env) it out; the agents run as the
orchestrator's account, though, so one that looks for it can read a bound token file or the orchestrator's own
environment, as on a host: give each repository a fine-grained token limited to it.

### What the container mounts

The container gets three read-write mounts, the home volume at `/home/agent`, and `PROJECT_DIR` and `LOG_DIR` at their
own paths, so a path in the orchestrator's settings, a `REPOS` clone or `LOG_DIR`, names the same directory on the
host and in the container; in [token-file mode](#repositories-and-credentials), a read-only bind of each listed token
file alone; and nothing else. No bind creates a missing source. The service mounts no other host
path, neither the host's home, the deployment's settings, the analytics database, its backups, nor the state directory
the logs leaf sits in, and no device, Docker socket, or SSH agent; it joins none of the host's mount, PID, IPC, UTS,
network, or cgroup namespaces and adds no capability. An override file that adds any of these gives it up. It does
share the host's user namespace, as Docker runs every container unless the daemon remaps users, so its account is the
host account with the same IDs. A filesystem mounted on the host beneath `PROJECT_DIR` or `LOG_DIR` comes with it
into the container, since Docker's bind mounts are recursive by default: mount nothing there the agents may not have.

- **The project directory.** By default, a directory used for nothing else, such as
  `/srv/chipping-orchestrator/projects`, holding fresh clones made for the deployment. Put each target's clone
  directly under it, and `WORKTREES_DIR`, such as `wt-orchestrator`, beside them: the project directory is the storage
  the deployment sizes for worktrees and keeps on the host at the same path.
  Everything under it is the agents' to read and change: the clones with their history and hooks, every worktree,
  and whatever the orchestrator keeps there.
- **Mounting `~/git` instead.** It also hands the agents every sibling checkout under it, not only the targets: other
  repositories' files, history, hooks, and remotes; their ignored files, such as `.env` files, tokens, build output,
  and virtual environments; and their uncommitted work and stashes, which an agent can read, change, or lose. Mount it
  only where all of that is the agents' already.
- **The logs.** The deployment's `LOG_DIR` alone, a directory of its own in the logs leaf of the
  [external storage](external-storage.md#layout) layout, such as `~/.local/state/chipping-orchestrator/logs/agent`,
  never the state directory above the leaf, where the analytics database and the backups sit. The orchestrator writes
  its log and its sinks there, since the service hands it the same `LOG_DIR`, over whatever the home's settings say.
  The agents can read the issue and repository text the log and sinks carry.
- **Docker's own storage.** Keep Docker's data root, and the home volume's storage, outside both directories, or the
  container reaches other containers' files, or its own sign-ins, through its project mount; `check` refuses either.

What the container writes in either directory belongs, on the host, to the account whose IDs the
[image was built for](#the-account-and-its-ids).

### Containment

The service runs the image's account, `agent`, by name, so a derived image that ends on `root` still runs
unprivileged, under Docker's init, which reaps the agents' orphaned processes, and restarts unless stopped. Its root
filesystem is read-only; it holds no capability and cannot gain one, since `no-new-privileges` is set; it runs under
Docker's default seccomp profile; and its IPC and cgroup namespaces are its own. Stopping it sends `SIGTERM` and waits
`STOP_GRACE_PERIOD`, 60 seconds by default, before killing it: keep that longer than the orchestrator's
`SHUTDOWN_GRACE_SECONDS`, 30 by default, within which it ends its agents' process groups and exits.

Besides the three mounts, the one writable filesystem the file configures is `/tmp`, a tmpfs of `TMP_SIZE` that
allows execution, which `TMPDIR` names. It has to allow it: Git runs the askpass script the orchestrator writes under
`/tmp` for every authenticated call, and build tools run the helpers they compile into `TMPDIR`. Docker mounts a
tmpfs `noexec` unless told otherwise, and both then fail with `Permission denied`. The image's session bus lives
under `/tmp` too. The filesystems Docker itself mounts for a container's runtime, such as the shared memory at
`/dev/shm`, stay writable as well.

### Resources and storage

- `AGENT_CPUS` — the CPUs the container may use, `4` by default; a fraction is allowed.
- `AGENT_MEMORY` — its memory, `8g` by default, with the swap limit set to the same value, so it gets no swap. `/tmp`
  counts against it: what a tmpfs holds is memory in use.
- `AGENT_PIDS` — the processes and threads it may run at once, `4096` by default. A build running many compilers in
  parallel may need more.
- `TMP_SIZE` — the size of `/tmp`, `2g` by default.
- `CACHE_DIR` — `XDG_CACHE_HOME`, `/home/agent/.cache` by default, so package and tool caches persist in the home
  volume beside the sign-ins. Point it under `PROJECT_DIR` to keep them with the project's storage and bound by it,
  or under `/tmp` to count them against `TMP_SIZE` and lose them with each container.
- `LOG_MAX_SIZE` and `LOG_MAX_FILES` — the rotation of Docker's `local` log of the container's output, `20m` and `5`
  by default. The orchestrator's own log in `LOG_DIR` rotates by its own settings.

Docker bounds none of the disk the container writes: a bind mount or a local volume takes what its filesystem has.
Bound each where it lives. Put `PROJECT_DIR` and `LOG_DIR` on filesystems of their own, a partition, a logical volume,
a loop-mounted image file, or an XFS project quota. A local volume lives in Docker's data root, beside every other
volume, image, and container on the host, so bounding the data root bounds them all together and gives no
deployment's home a budget of its own. For that, bind the home volume to a filesystem of its own before
`docker/bootstrap.sh volume` first provisions it, such as a loop-mounted image file of 20 GB:

```sh
image=/srv/chipping-orchestrator/agent-home.img fs=/srv/chipping-orchestrator/agent-home
sudo truncate -s 20G "$image" && sudo mkfs.ext4 -q "$image" && sudo mkdir "$fs"
echo "$image $fs ext4 loop,nodev,nosuid 0 0" | sudo tee -a /etc/fstab && sudo mount "$fs"
sudo mkdir "$fs/home"
docker volume create --label io.github.chippingway.chipping-orchestrator.agent-home=true \
  --opt type=none --opt o=bind --opt device="$fs/home" chipping-orchestrator-agent-home
AGENT_HOME_VOLUME=chipping-orchestrator-agent-home docker/bootstrap.sh volume
df -h "$fs/home"
```

The volume binds the empty `home` directory, not the filesystem's top, which holds `lost+found`, so Docker
[fills it](#the-home-volume) from the image's home and gives it the account's ownership the first time a container
mounts it. `df` shows the filesystem's size, and `check` reports the same filesystem under the home volume from then
on. A volume already provisioned keeps its storage: move its home onto the new one with the
[backup and restore](#back-up-and-restore-the-home) steps. Each deployment's home gets a filesystem of its own the
same way, under names of its own.

Size `PROJECT_DIR` for the clones and every worktree the orchestrator keeps at once. Each worktree holds a checkout
of its target, its build output, and, for a Poetry target such as this repository, an in-project `.venv`, about
90 MB here with the development dependencies. Worktrees outlive their issues until
[reclamation](#reclaiming-a-finished-issues-artifacts) removes them, so count the issues that run in parallel and the
finished ones not yet reclaimed, and add the caches when `CACHE_DIR` points there.

### The network and its outbound policy

The service joins one bridge of the deployment's own, with the interface name `AGENT_BRIDGE`, `orch-agent0` by
default, the IPv4 subnet `AGENT_SUBNET`, and, only when `AGENT_IPV6` is `true`, the IPv6 subnet `AGENT_SUBNET_V6`.
Pick subnets no other network on the host or the LAN uses. The bridge carries no traffic between containers on it,
and the service publishes no port. Neither keeps the container off the host or the LAN
([what it reaches from a bridge](../security.md#agent-container-boundary)). A port bound or published on the
host's loopback alone, as [`analytics-db/compose.yml`](../../analytics-db/compose.yml) publishes the analytics
database's, does not answer from a bridge, with or without a policy: Docker's port publishing makes such a binding
host-only. Only a firewall on the host closes the rest, and only the operator installs one.

[`docker/outbound-policy.nft`](../../docker/outbound-policy.nft) is an example, one nftables table of its own that
matches each bridge its `agent_bridges` lists. From those bridges, it drops everything addressed to the host itself,
through any of its addresses, over IPv4 and IPv6; forwarded traffic Docker rewrote for a port the host publishes; and
forwarded traffic bound for a range its `private_v4` and `private_v6` sets list. Those start with the private,
loopback, link-local, shared, and multicast ranges, which hold other Docker networks and many LANs, but a LAN may
also use prefixes outside them, such as the globally routed IPv6 prefix a router delegates to its LAN (RFC 7084,
section 4.3), which stay open until the operator adds them to those sets. Its `exceptions_v4` and `exceptions_v6`
sets let chosen destinations through from every listed bridge, such as a LAN package mirror. It leaves the public
internet open: the providers, GitHub, public package sources, and every other public address. It judges new
connections: both of its chains first accept the packets of a connection already established, or related to one, so
a connection opened before the policy was loaded, or before a reload that closes its destination, carries on until
it ends. Hence the service starts only after the policy is loaded, and a reload that closes a destination is followed
by restarting the deployments it lists.

The container resolves names through Docker's embedded resolver. The nameservers it takes from the host's
`/etc/resolv.conf`, on the host's loopback, such as systemd-resolved's `127.0.0.53`, or on the LAN alike, it asks
from the host's own network namespace, where the policy never sees the query, so they need no exception. Nameservers
set explicitly instead, with Compose's `dns` key, `docker run --dns`, or the daemon's `dns` setting, it asks from the
container, through the bridge: the policy drops one in a listed range unless an exception names it, for `udp` and
`tcp` on port `53`. The service sets none. A query the container sends a resolver itself, past the embedded one, is
ordinary traffic from the bridge.

#### One policy for every deployment

A host keeps one copy of the policy, however many deployments it runs. Every copy of the example loads the same
table, so loading a second copy replaces the first's, and the bridges only the first listed lose their rules. List
every deployment's `AGENT_BRIDGE` in the one copy, such as `define agent_bridges = { "orch-agent0", "orch-swift0" }`;
its LAN prefixes and exceptions then apply to every listed bridge alike. Install it for the first deployment; for
each later one, probe the new bridge's baseline, then add the bridge to the installed copy, and check, load, and
verify it, as below.

#### Probe the baseline

[`docker/reachability.py`](../../docker/reachability.py) probes a plan of what the container should and should not
reach, from a one-off container of the service, on its network and as its account: `resolve NAME`, `allow HOST:PORT`,
and `deny HOST:PORT`, each optionally limited to `ipv4` or `ipv6`. Copy
[`docker/reachability.plan.example`](../../docker/reachability.plan.example) beside the deployment's settings,
outside the mounts, and edit the copy:

```sh
plan=~/.config/chipping-orchestrator/reachability.plan
cp docker/reachability.plan.example "$plan"
```

Keep the providers the configured roles use and the target's package sources, and fill in its two kinds of deny
probe, with the IPv6 addresses too when `AGENT_IPV6` is `true`:

- **Policy probes** prove that the policy changed what the bridge reaches. Add one, on a port that answers there, for
  each address of the host, the bridge's gateway, the first address of `AGENT_SUBNET`, included; for a port the host
  publishes on all its addresses; and for a machine in each prefix the LAN uses. Where nothing answers on such a
  machine, run a disposable listener there for the probes, bound to the address probed and serving an empty
  directory rather than the one it starts in, such as
  `python3 -m http.server 8000 --bind 192.168.1.20 --directory "$(mktemp -d)"`, and stop it after.
- **Isolation probes** name what the bridge must never reach, with or without the policy: the analytics database at
  two kinds of address. Through the bridge's gateway and the host's other addresses, probe the host port its settings
  give `POSTGRES_PORT`, `5432` by default, which [`analytics-db/compose.yml`](../../analytics-db/compose.yml)
  publishes on the host's loopback alone. At its container's address on its own Docker network, probe the container's
  own port, `5432` whatever `POSTGRES_PORT` says. Docker keeps one network's containers from another's, so none of
  these connects at any stage. One that does means the database answers the bridge whatever the policy does: stop the
  deployment and close that first.

Probe the edited plan before loading the policy for the bridge, and the same plan at every later step; the probe's
one-off container runs nothing but the probes:

```sh
DEPLOYMENT_ENV=$settings docker/deployment.sh probe "$plan"
```

Each line says `ok` or `FAIL`, the probe, and what it found. The exit status is 0 when every probe met its
expectation, 1 when any did not, and 2 for a plan the probes cannot read. In this baseline each policy probe has to
`FAIL`, connected, and each isolation probe has to pass. A policy probe that passes reaches nothing without the
policy either, such as one on a port nothing listens on, so it would pass with the policy too and prove nothing
about it: point it at a port that answers.

#### Install the policy

Copy the example out of the checkout, list the bridges in `agent_bridges`, add the LAN's other prefixes to
`private_v4` and `private_v6` and the exceptions this host needs, then check and load it as root:

```sh
sudo install -D -m 0644 docker/outbound-policy.nft /etc/chipping-orchestrator/outbound-policy.nft
sudoedit /etc/chipping-orchestrator/outbound-policy.nft
sudo nft --check -f /etc/chipping-orchestrator/outbound-policy.nft
sudo nft -f /etc/chipping-orchestrator/outbound-policy.nft
sudo nft list table inet chipping_orchestrator_agent
```

Loading the file again replaces its table, in one transaction, and nothing else. The table lasts until the next
boot. A drop-in for Docker's unit loads it before every start of the daemon, at boot among them, and keeps Docker
from starting, along with every container Docker restarts, when the load fails: systemd runs a unit's `ExecStart`
only after its `ExecStartPre` commands succeed. A unit of its own ordered `Before=docker.service` would only order
the two, and one Docker `Requires=` would also stop Docker whenever it stopped. Because the rules match interface
names, they hold before a bridge exists and across its recreation:

```ini
# /etc/systemd/system/docker.service.d/chipping-orchestrator-outbound.conf
[Service]
ExecStartPre=/usr/sbin/nft -f /etc/chipping-orchestrator/outbound-policy.nft
```

```sh
sudo systemctl daemon-reload
systemctl cat docker.service
```

Check every later edit with `nft --check` before loading it: a file that fails to load keeps Docker from its next
start. Keep the policy out of an `/etc/nftables.conf` that starts with `flush ruleset`: reloading that file deletes
the tables Docker installed as well, until Docker restarts.

#### Verify it, then start the service

Probe the same plan again with the policy loaded. Every probe has to pass now, each policy probe timing out where it
connected in the baseline and each isolation probe still unanswered, and the counters on the drop rules in
`sudo nft list table inet chipping_orchestrator_agent` grow. Only then start the service, which `up` checks first:

```sh
DEPLOYMENT_ENV=$settings docker/deployment.sh up
docker compose --env-file "$settings" -f docker/compose.yml logs --follow agent
```

Once it polls, probe the same plan again, live: the running service's bridge has to give the same answers, every
policy probe timing out, every isolation probe unanswered, and the providers, GitHub, and the package sources the
target needs answering. Probe again after a change to the host's addresses, the LAN, the settings, or the policy.

#### Roll back

Stop the service before removing its policy, so that it never runs without it, and where it polls repositories, hand
each back first, as [cutting a repository over](#cutting-a-repository-over) orders:

```sh
docker compose --env-file "$settings" -f docker/compose.yml down
```

To take one deployment out of a policy others still use, stop it, remove its bridge from `agent_bridges`, then check
and load the file again: the load replaces the table in one transaction, so the other bridges stay policed
throughout. To remove the policy itself, stop every deployment it lists, then remove the drop-in and the table, which
leaves Docker's rules and every other table as they were:

```sh
sudo rm /etc/systemd/system/docker.service.d/chipping-orchestrator-outbound.conf
sudo systemctl daemon-reload
sudo nft delete table inet chipping_orchestrator_agent
```

Probed then with the same plan, each policy probe connects again and fails, as in the baseline, and each isolation
probe still passes, as it has throughout. `deployment.sh probe` polls nothing, so it stands a placeholder in for
`REPOS`, checking the settings with it in place, as it runs them, and probes a deployment that has handed its last
repository back, its `REPOS` empty, as it probes one that polls. Like `render`, it refuses a `GITHUB_TOKEN` the shell
exports while `GITHUB_TOKEN_FILES` lists token files, since the service would pass that token by name.

### Start, recreate, and roll back the service

`deployment.sh up` runs `check`, then, in token-file mode, makes the directory each file is bound in, and starts the
service, or recreates its container where the image, a setting, or a token file's bind changed; it passes any option
on to `docker compose up --detach`, such as `--force-recreate` to recreate it regardless. `deployment.sh render`
prints the service as `up` creates it, the token binds included, and, where the shell exports `GITHUB_TOKEN`, the
token's value in the service's environment, as Compose renders a setting passed by name. It refuses only a settings
file that gives a credential, fills a setting in from one, or cannot be read apart, a token given both ways, token
files listed over several lines included, and a
`GITHUB_TOKEN_FILES` entry that is not `owner/name=` and an absolute, normalized path, or that repeats a repository,
so a bind it prints can name a file that does not exist, or one in a mounted directory, which `check` and `up`
refuse.

Nothing the deployment keeps lives in the container: the sign-ins and the CLIs' conversation histories are in the
home volume, the clones, worktrees, and host records under `PROJECT_DIR`, the token files on the host, and the logs in
`LOG_DIR`, so a recreated container, on the same image or another, finds them as the last one left them.

Recreating stops the old container first, as `docker compose stop` does: Docker sends `SIGTERM`, and the orchestrator
stops admitting work, signals the process group each agent was started in, which ends every process still in it, and
exits within `SHUTDOWN_GRACE_SECONDS`, before `STOP_GRACE_PERIOD` lets Docker kill what is left. A process an agent
started in a group or session of its own is not signalled then, and runs until the container stops. An agent stopped
that way counts as interrupted, not failed, and the next start takes its issue up as
[after a restart](#what-survives-a-restart). Its uncommitted work can still be lost, so recreate while no agent runs,
as the [safe restart guidance](#safe-restart-guidance) asks, wherever the work allows waiting:
`docker compose --env-file "$settings" -f docker/compose.yml top agent` lists the service's processes, a `codex`,
`claude`, or `agy` among them while an agent runs. Where one may be running, stop the service with
`docker compose --env-file "$settings" -f docker/compose.yml stop`, [save its work](#saving-an-interrupted-agents-work),
and only then run `up`.

To upgrade, build the new revision under a tag of its own and keep the previous one, as
[upgrade, roll back, and rebuild](#upgrade-roll-back-and-rebuild) describes; set `AGENT_IMAGE` in the settings file to
the new tag, run `check`, which prints the ID and source revision of the image `up` will start, and run `up`. To roll
back, set `AGENT_IMAGE` to the previous tag, still on the host, and run `up` again: the same recreation, the other way.
A rollback returns the code alone. What the newer build wrote stays, and an older build reads only the formats it
knows, within the limits [returning to the previous package version](#return-to-the-previous-package-version) sets;
where a newer build cannot read the running work, [deploy without migration](#deploying-without-migration) instead.
Remove the previous image only once the new one has polled for a while.

### Cutting a repository over

A repository moves between a host poller and a deployment, in either direction, only on these conditions, beside
those [before a move](#before-a-move) between roots lists. Operators perform every live move, and
[the trial sequence](#the-trial-sequence) orders them.

- **Exactly one poller per repository.** List the repository in one poller on the host at a time: a host daemon, a
  [`run.sh`](../development.md#development-restart-wrapper) wrapper, a `run --once`, or a deployment. Pollers over
  different worktree roots share no [writer claim](../contracts.md#c-05-writer-claims-and-artifact-maintenance), so two
  of them on one repository are not supported.
- **The original pinned-comment account.** The new poller's token has to authenticate as the account that wrote the
  repository's pinned state comments, since the orchestrator admits only those its own token's account wrote, as
  [pinned-state authentication](../security.md#pinned-state-authentication) describes; under another account, every
  issue's state reads as untrusted. Compare the login each token answers to with the author of a pinned comment:

  ```sh
  curl -fsS -H "Authorization: Bearer $(cat ~/.config/acme/api/token)" https://api.github.com/user | jq -r .login
  ```

- **Stable or deliberately repaired Git paths.** Keep every clone and worktree at the paths Git recorded: put the
  host's clones, and its `WORKTREES_DIR`, under `PROJECT_DIR` at the absolute paths the host poller used, so the
  container finds each worktree where its clone registered it, and a root that keeps its path is the same root, with
  nothing in it to move. A clone or root that has to move does so deliberately before any poller starts: a clone with
  `git worktree repair` run from it, and a root with its checkouts
  [moved under the new one](#moving-an-issues-worktree-to-another-root). The
  [start checks](#what-the-daemons-start-checks) refuse a checkout the poller could not use where it stands, naming it
  and changing nothing.
- **Verified histories.** Where the new poller runs its agents in another home, copy the conversations the
  repository's open issues name and compare both homes, as
  [moving conversation histories](#moving-conversation-histories) describes, with `volume` and `image` set to the
  deployment's own `AGENT_HOME_VOLUME` and `AGENT_IMAGE`. Start no poller until the comparison says both homes hold the
  same conversations.
- **Explicit roots for the repositories left behind.** A host poller that keeps polling other repositories keeps their
  root where it was: set its `WORKTREES_DIR` to the root it runs under before taking the repository out of its `REPOS`,
  as [an explicit root](#before-a-move) describes, since unset, it follows the first `REPOS` entry.

**From the host into a deployment**, follow the [order of a move](#before-a-move). Before stopping the host poller,
probe the deployment's bridge with the policy loaded, as [verify it, then start the
service](#verify-it-then-start-the-service) describes. A `deployment.sh check` on the deployment's settings as they will
read after the move can pass this early only where the clone and the worktree root keep the paths the host poller uses,
since it refuses a `REPOS` clone that is not yet where the settings name it; it is the final path check, not a network
one. Then stop every poller over the repository's root, holding their supervisors disabled; move a clone that has to
move into the deployment's `PROJECT_DIR`, running `git worktree repair` from it; where the deployment's `WORKTREES_DIR`
is another path than the host poller's root, move the records with `transfer-records` from the host root to the
deployment's, and the checkouts under it; and copy and compare the conversations. Run `DEPLOYMENT_ENV=$settings
docker/deployment.sh check` on the final settings, the deployment still stopped, and only once it passes, start the
deployment with `deployment.sh up`, confirm in its log that it polls the repository, probe the bridge again, live, and
only then restart the host poller for the repositories it keeps.

**From a deployment back to the host**, which is the rollback of a cutover, the order is the same, the other way, and
restores the state before anything starts:

1. With the deployment still running, read each open issue's pinned record, and wait while any holds a pending
   `developer_completion`, or, where the audit log is to be settled, a `pending_auto_base_rebase_…` field.
2. Stop the deployment with `docker compose --env-file "$settings" -f docker/compose.yml stop`, and every host poller
   over the root the repository returns to, holding their supervisors disabled, and
   [save what an agent stopped mid-run left uncommitted](#saving-an-interrupted-agents-work). Read the pinned records
   again, and where a run captured a completion meanwhile, start the deployment again with `up` and begin over, before
   moving any record or checkout.
3. Restore the state on the host. Where the roots differ, move the records back with `transfer-records`, from the
   deployment's root to the host poller's, list them, and move the issue worktrees and decomposer checkouts back under
   the host root. Copy back, from the deployment's own home volume, every conversation of the repository's open issues
   the container started or resumed, never over a newer copy in the host home, and compare both homes. Unless the
   first step settled them, copy the deployment's audit log and its rotated copies beside the host poller's, where
   its `EVENT_LOG_PATH` is another file.
4. Take the repository out of the deployment's `REPOS`, and its entry out of `GITHUB_TOKEN_FILES` where the deployment
   binds token files, since `check` refuses a file for a repository `REPOS` does not list, and put it back in the host
   poller's, with its `WORKTREES_DIR` explicit, and confirm that exactly one poller lists it. Where the deployment
   keeps another repository, run `DEPLOYMENT_ENV=$settings docker/deployment.sh check` on it, still stopped.
5. Start the host poller, and confirm in its log that it polls the repository. Restart the deployment with `up` only
   where its `REPOS` still lists another repository; Compose renders nothing with `REPOS` empty.
6. Only once the host poller runs, remove what the deployment no longer needs: for a deployment left with no
   repository, `docker compose --env-file "$settings" -f docker/compose.yml down`, then its bridge from the outbound
   policy, as [roll back](#roll-back) describes, never before the deployment is stopped.

### The trial sequence

Cut repositories over one at a time, each after the previous one has run through issues in its container, and at each
step probe the deployment's bridge with its plan, live, before the start and again once it polls: every policy probe
times out and every isolation probe stays unanswered, while the providers, GitHub, and the package sources the target
needs answer.

1. **A disposable repository.** Create a repository for the trial alone, with its own clone, `WORKTREES_DIR`, log
   directory, settings file, Compose project, home volume, and bridge, and a token limited to it. Start the deployment
   and drive issues through it: one implemented and merged, one parked and resumed, and one stopped mid-run by
   `docker compose stop`, its uncommitted work saved, and resumed by the next `up`. Then recreate it on another image
   tag, roll it back, cut its repository over to a host poller and back, and remove it.
2. **The Swift target, isolated.** Give the Swift repository a deployment of its own, with the
   [Swift image](#swift-for-a-swift-package) and `VERIFY_COMMANDS=swift build;swift test`, as
   [the settings](#the-deployments-settings) show, while the host poller keeps this repository. Cut it over from the
   host as [above](#cutting-a-repository-over), restarting the host poller for this repository only after the Swift
   deployment polls.
3. **This repository, last.** Cut this repository over only once the
   [storage gate](external-storage.md#who-runs-it-and-what-it-gates) is open, with the analytics database and its
   backups confirmed outside every tree the deployment mounts, and the logs in the external logs leaf it mounts as
   `LOG_DIR`, outside the project tree, with every enabled sink resolving there.

### Keeping a repository on the host

Host polling stays supported beside deployments: the [systemd user service](#running-under-systemd-user-service), a
[`run.sh`](../development.md#development-restart-wrapper) development wrapper, or `chipping-orchestrator run` in a
shell polls a repository exactly as before. A repository is polled by a host poller or by a deployment, never both,
and the host poller keeps its `REPOS`, `WORKTREES_DIR`, `LOG_DIR`, and tokens in its own settings, apart from every
deployment's.

### Check the service

The checks under `tests/repository/` install no rule on the host, reach no provider, and sign nothing in:

- [`test_deployment_compose.py`](../../tests/repository/test_deployment_compose.py) renders the service from a
  disposable deployment with the Compose CLI alone: every control above, the three mounts and nothing else, the
  environment, the bridge, each setting reaching its field, and the example listing every setting with the file's
  default. It runs `deployment.sh check` against a stand-in for the daemon, which has to pass the deployment,
  reporting where each kind of home volume keeps its files and the image's revision, and refuse each setting that
  widens the mounts and each polling setting the container cannot use. Without the Compose CLI it skips, as the
  next one does.
- [`test_deployment_credentials.py`](../../tests/repository/test_deployment_credentials.py) renders, checks, and
  starts, against the stand-in, a deployment of two owners' repositories in both credential modes: each token file bound
  alone and read-only, or a launch token passed by name. Each repository missing a credential is refused by name, a
  token given both ways or by the settings file, in any spelling or alias, and a database URL there, off or not, one a
  line turns off after a verification command reads it included, or a database password under either name, for the
  deployment as a whole, never printing a value, and a token file in a directory the container mounts, the home volume's
  mountpoint included, or that is the settings file, and nothing starts; `check` and `render` refuse the settings file's
  credentials too, `render` and `probe` a token given both ways, and a settings-file token, before running
  anything; `check` and `render` refuse, printing no credential, Compose's own diagnostics included, a verification
  command, token-file path, or project name Compose fills in from the launch token, a conditional on another token name
  included, or from an exported `ANALYTICS_DB_URL` or `PGPASSWORD`, and pass it single-quoted, and `check` a value
  spanning lines that reads as a setting; `probe` checks the settings with its `REPOS` placeholder in place, refusing a
  token read behind a condition on it and launching with `REPOS` empty; `REPOS` is read whole, a missing shared path
  names both repositories, and two deployments keep their own verification commands.
- [`test_polling_start_checks.py`](../../tests/repository/test_polling_start_checks.py) runs the image's entry point on
  the host, with fake CLIs, through the [start checks](#what-the-daemons-start-checks): both credential modes start,
  and each missing token is refused by repository, an override in file mode and a database URL or password for the
  container, and each missing path, each sink or runtime log that lands outside the logs, in a missing directory, or
  on a file the account cannot write or a socket, and each moved, unreachable, unopenable, misplaced, or
  elsewhere-rooted worktree, each repository of its own, a copied linked clone, a git directory or a repository's
  directory below the root the account cannot write, the root or a repository's directory below it the account
  cannot list or can read but not search, an issue's worktree it cannot search, a copy at an issue's path left
  without its `.git`, with one linked to another checkout's, or with an empty one, its contents kept, a file where the
  clone registers worktrees, which is kept, a repository's directory below the root that is a link, before any
  checkout is made through it, a link at an issue's checkout path, to another's or dangling, an issue's checkout on
  another branch, and an issue's branch in the primary checkout by name, starting nothing and changing nothing until
  it is put back, an interrupted rebase of the issue's branch starting.
- [`test_reachability_probes.py`](../../tests/repository/test_reachability_probes.py) runs the probes against
  listeners on this host's loopback, without Docker, and reads the example plan.
- The procedures that move a repository's records, worktrees, and conversations between roots have
  [checks of their own](#check-the-preservation-procedures), which need no Docker either.
- [`test_deployment_containment.py`](../../tests/repository/test_deployment_containment.py) creates the service from
  the agent image and checks the container Docker made and, from inside it, the account, capabilities, cgroup limits,
  mount table, writable paths, devices, sockets, and namespaces, and that no sentinel planted outside the two
  directories can be read. Docker has to refuse a relative or missing directory.
- [`test_deployment_tmp_execution.py`](../../tests/repository/test_deployment_tmp_execution.py) runs the
  orchestrator's Git askpass helper with a synthetic token, and a small C build that runs the helper it compiles, in
  the service: both succeed with the executable `/tmp` and fail with it mounted `noexec`.
- [`test_outbound_policy.py`](../../tests/repository/test_outbound_policy.py) loads the example policy, listing the
  router's interface beside another bridge, on a router container standing in for the host, between a client and
  stand-ins for a provider, a LAN, and the host's own addresses, and probes before, with, and after deleting it. It
  also probes the service's own bridge.

- [`test_deployment_lifecycle.py`](../../tests/repository/test_deployment_lifecycle.py) starts the service with
  `deployment.sh up` on an image whose poller is a stand-in using the orchestrator's own credentials, process
  registry, and shutdown: two owners' fake tokens resolve in each mode, with none in the agents' environment and no
  database credential in the container; a start without them is refused by name, and so are a sink linked into the
  container's private `/tmp` and a worktree root inside a directory the account cannot search, named with both
  repositories on the image's Python; a worktree made, committed in, and verified in a one-off container is the
  host's; an issue's worktree in a clone whose refs the image's git moved to a reftable passes the start checks, and
  so does a rebase of its branch stopped in it; `docker compose stop` ends the agent and what it started by
  `SIGTERM`; and a recreation on another image and back keeps the logs, tokens, sessions, and host records, the
  previous image reading back the quota retirement the other one left owed.

The last four build the images and run only with `IMAGE_BUILD_TESTS=1`, like the image checks, skipping otherwise:

```sh
IMAGE_BUILD_TESTS=1 .venv/bin/python -m pytest tests/repository/test_deployment_containment.py \
  tests/repository/test_deployment_tmp_execution.py tests/repository/test_outbound_policy.py \
  tests/repository/test_deployment_lifecycle.py -ra
```

## Deploying without migration

This procedure deploys a build that cannot read the work the running pollers own: a package version or source commit
that no longer reads a format some issue, record, or artifact of theirs still carries.
[C-03](../contracts.md#c-03-persisted-and-externally-consumed-formats) sets the policy for this release, so there is no
migration to run, no final 0.x release to install first, and no automatic resumption of the work the selected build
cannot read. Finishing some of that work under a build that reads it, before these steps, is optional.

Breaking changes do not wait for a release tag. They reach `main` as they merge, so a source checkout that follows it
can receive one before any release carries it, and a tag deploys nothing by itself: a package changes only when an
operator installs another version. Judge the selected build by its own release notes or commits, whatever its version.

Three procedures are not supported for this release: converting earlier-format JSONL records or Postgres analytics
data to current formats, continuing an agent session recorded in an earlier format, and returning an older binary to
workflow state a newer one wrote. [Upgrade a package](#upgrade-a-package),
[Return to the previous package version](#return-to-the-previous-package-version),
[Rolling back to an older orchestrator](#rolling-back-to-an-older-orchestrator), and
[What survives a restart](#what-survives-a-restart) all stay inside that boundary.

### Take an inventory

Record the following before stopping anything, on every host that runs a poller against the same repositories. One
host is the [supported topology](#running-more-than-one-poller), so finding a second is a finding in itself.

- **Pollers and agents.** `pgrep -af 'orchestrator|run\.sh|codex|claude|agy'` lists them. A poller runs the
  `chipping-orchestrator` command or `python -m orchestrator`, a source wrapper runs `run.sh`, and an agent is a
  `codex`, `claude`, or `agy` process whose working directory (`readlink /proc/<pid>/cwd`) lies under `WORKTREES_DIR`.
  Count each `run --once` and `run --cleanup-terminal-artifacts` launch among them.
- **Installations and checkouts.** For a package: `pipx list`, the `Version` that
  `pipx runpip chipping-orchestrator show chipping-orchestrator` shows, and `chipping-orchestrator status`, which
  names the `.env` and the unit in use; a v0.13.0 [dedicated venv](#moving-from-a-dedicated-venv) is one more
  installation. For a source checkout: `git rev-parse HEAD` and `git branch --show-current` run in it, and the
  `ORCHESTRATOR_BASE_BRANCH` its `.env` or launch environment sets (default `main`).
- **Supervision and updates.** `systemctl --user list-unit-files 'chipping-orchestrator*' 'orchestrator*'` finds the
  service `init` installs and the hand-written unit of v0.13.0 or earlier. Look as well for a development unit
  running a checkout's `run.sh`, whose name is the developer's choice, and read `systemctl --user list-timers --all`,
  `crontab -l`, and any job that runs `pipx upgrade`, `pipx upgrade-all`, `pipx reinstall`, or a `git pull` in a
  checkout. Note which units are enabled: an enabled unit starts whenever the user manager does, at boot with linger.
  A source wrapper is an update mechanism of its own, since
  [`run.sh`](../development.md#development-restart-wrapper) pulls before it launches.
- **The selected build.** The exact package version, or the full commit SHA of the source revision, and what its
  [release notes][package-releases] or commits say it no longer reads.
- **Repositories and `WORKTREES_DIR`.** The `REPOS` each poller resolves -- from `~/.config/chipping-orchestrator/.env`
  for a package, from the checkout's own `.env` for a source checkout, and from any process or drop-in override, which
  `systemctl --user cat chipping-orchestrator.service` shows -- and the `WORKTREES_DIR` each one resolves, explicit or
  [defaulted](../configuration.md#workspace-and-agent-identity) beside the first entry. Note which entries share one
  `target_root`: those can only be [excluded](#exclude-or-retire-unsupported-work) together.
- **Owned work, per repository.** Issues carrying a workflow label in any spelling, open or closed; issues carrying a
  pinned state comment; and every open issue an `ALLOWED_ISSUE_AUTHORS` login filed that carries neither, which the
  selected build would take up as new work. List apart the old issues with no pinned comment, including those whose
  only stage-like label is an obsolete bare one such as `ready` or `fixing`
  ([obsolete bare labels](../state-machine.md#obsolete-bare-labels)): to a build that reads canonical labels only,
  such an issue carries no workflow label and no pinned comment, which is exactly what fresh pickup looks for. Then
  the pull requests on `orchestrator/` branches, the branches and refs under `orchestrator/` in the clone and on the
  remote, the worktrees, and the host's recovery records: the claim files and quota retirement
  records in `WORKTREES_DIR/.issue-writer-claims/` ([host records](#running-more-than-one-poller)), and
  `EVENT_LOG_PATH` with every rotated copy beside it
  ([audit log](../observability/event-streams.md#audit-event-log-event_log_path)).

With the GitHub CLI, `gh`, logged in to an account that reads the repository, and the shell's `WORKTREES_DIR` set to
the resolved directory, these list a repository's share; repeat them for every `REPOS` entry:

```sh
ORCHESTRATOR_REPO='acme/api'
ORCHESTRATOR_CLONE="$HOME/src/acme-api"
ORCHESTRATOR_REMOTE='origin'
(
  set -eu
  gh api --paginate "repos/${ORCHESTRATOR_REPO:?}/issues?state=all&per_page=100" \
    --jq '.[] | select(.pull_request | not) | [.number, .state, .user.login, ([.labels[].name] | join(","))] | @tsv'
  gh api --paginate "repos/${ORCHESTRATOR_REPO:?}/issues/comments?per_page=100" \
    --jq '.[] | select((.body // "") | contains("<!--orchestrator-state")) | [.issue_url, .id, .user.login] | @tsv'
  gh api --paginate "repos/${ORCHESTRATOR_REPO:?}/pulls?state=all&per_page=100" \
    --jq '.[] | select(.head.ref | startswith("orchestrator/")) | [.number, .state, .head.label] | @tsv'
)
git -C "${ORCHESTRATOR_CLONE:?}" for-each-ref refs/heads/orchestrator/ refs/orchestrator/
git -C "${ORCHESTRATOR_CLONE:?}" ls-remote "${ORCHESTRATOR_REMOTE:?}" 'refs/heads/orchestrator/*' 'refs/orchestrator/*'
git -C "${ORCHESTRATOR_CLONE:?}" worktree list --porcelain
ls -la "${WORKTREES_DIR:?}" "${WORKTREES_DIR:?}/.issue-writer-claims"
grep -L -x '{}' "${WORKTREES_DIR:?}"/.issue-writer-claims/*.quota-retirement
```

The three listings page through the whole repository: every issue, open or closed, with its author and labels; every
issue comment that carries the pinned-state marker, with the issue it is on; and every pull request on an
`orchestrator/` branch. Stop if the subshell fails, since a page it did not fetch leaves the inventory incomplete, and
work missing from the inventory is work nothing below keeps away from the selected build. A pinned comment counts as
state only when the orchestrator's own account wrote it
([authentication](../security.md#pinned-state-authentication)), so compare the login each line prints with that
account. A build that admits only version-1 records reads that state only where its JSON object carries an integer
`schema_version` of `1` ([pinned state](../state-machine/labels-and-state.md#pinned-state)): a pinned comment without
one, which is every one a build predating that field wrote, is refused and left as it stands, and its issue is work the
selected build cannot read. The last command names every quota retirement record that does not read `{}`: an arming or
an owed retirement that holds its issue's developer launches until someone settles it.

### Stop and hold every poller

Stop every poller in the inventory, with its agents, before replacing any code it runs, and hold whatever would start
or update one again until the [deliberate start](#install-check-and-start-deliberately). Choose a
[safe stopping point](#safe-restart-guidance) where you can, preferably with no live agent child.

For a package:

1. Hold package updates. `pipx pin chipping-orchestrator` keeps `pipx upgrade` and `pipx upgrade-all` from replacing
   the installed version ([pipx pinning][pipx-pinning]); disable any scheduled job that installs, reinstalls, or
   upgrades the package as well.
2. Stop the service and hold it:

   ```sh
   chipping-orchestrator stop
   systemctl --user disable chipping-orchestrator.service
   ```

   `stop` leaves the service enabled, so the user manager would start it again the next time it starts, as at boot;
   `disable` holds it until supervision is restored. `init` enables the service whenever it runs, so leave it to the
   deliberate start, or disable the service again after running it. A host still on the hand-written unit of v0.13.0
   or earlier runs `systemctl --user disable --now orchestrator.service` instead.
3. Stop the rest: Ctrl+C each foreground `chipping-orchestrator run` and wait for it to exit, and hold each timer or
   crontab line that launches `run` in any form, with `systemctl --user disable --now <name>.timer` or by commenting
   the line out in `crontab -e`.

For a source checkout:

1. Stop and hold the wrapper's supervisor first, so nothing relaunches it: `systemctl --user disable --now <unit>` for
   a [development unit](../development.md#development-restart-wrapper), whose stop sends the wrapper the `SIGTERM` it
   exits on without relaunching, and comment out each crontab line that runs `run.sh` or `python -m orchestrator`.
2. Ctrl+C a foreground `./run.sh` once and wait for it to exit; a second Ctrl+C ends it at once, without the graceful
   shutdown.
3. Leave `run.sh` stopped until the selected revision is [held](#install-check-and-start-deliberately): on its base
   branch it pulls `origin/<ORCHESTRATOR_BASE_BRANCH>` when it starts and again before every relaunch after an exit
   that is not a signal stop, so any start of it there takes whatever that branch carries by then.

Then check that everything is down:

```sh
pgrep -af 'orchestrator|run\.sh|codex|claude|agy'
chipping-orchestrator status
systemctl --user is-enabled chipping-orchestrator.service
```

No poller, wrapper, or agent working under `WORKTREES_DIR` may remain in the list. `status` exits 3 for a service that
is not running, and `is-enabled` prints `disabled`; ask the same of a development unit or hand-written unit by name. A
graceful stop ends its agents with it ([what survives a restart](#what-survives-a-restart)). An agent left running by a
poller killed outright is still working in its worktree: wait for it to exit, or stop it knowing that this can leave a
dirty worktree and, for `agy`, an armed quota record. Go no further while any of them runs.

### Exclude or retire unsupported work

Sort the inventoried work into what the selected build reads and what it cannot. Current work it reads resumes from
its label, pinned comment, worktree, and host records once it starts. Everything else has to be kept from it, and
which paths reach an issue decides what keeps it away:

- **Pickup.** The first tick greets as new work every open issue an `ALLOWED_ISSUE_AUTHORS` login filed that carries
  no workflow label and no pinned comment. An old issue with no pinned comment and only an obsolete bare label is one
  of them: a build that reads [canonical labels only](../state-machine.md#obsolete-bare-labels) finds no workflow
  label on it, so the issue appears unlabeled and enters ordinary pickup, which starts it from scratch. The bare label
  is not authoritative state, and no implicit migration reads or rewrites it: label setup creates only the canonical
  labels a repository lacks and leaves every other definition, and the issues carrying it, as they are. A build's
  [refusal](#install-check-and-start-deliberately) of unsupported pinned state cannot hold such an issue either, since
  it has no pinned comment to refuse and an issue without one is fresh work, so this exclusion is what keeps it away.
  To a build that still routes the bare spelling, the same issue instead reaches the stage handler the label names
  with no record behind it. Apply `backlog` to each of those that is not new work.
- **Dispatch and refresh.** An open issue whose workflow label routes it reaches the stage handler that label names,
  and the base refresh before each tick can rebase its worktree. A build that admits only version-1 records
  [refuses dispatch](../state-machine/labels-and-state.md#per-tick-flow-workflowengineticktick) of an issue whose
  pinned comment it cannot admit, writing nothing for it, and its
  [refresh](../state-machine/labels-and-state.md#base-refresh) leaves that issue's checkout, branches, and pull request
  as they stand, saying so in a local warning each tick; only the base fetch every worktree shares still runs. An
  issue with no pinned comment is not refused this way. `paused`, or `backlog`, holds both, at dispatch, scheduling,
  and the refresh, which then reads no comment and says nothing ([control labels](../configuration.md#control-labels)).
  Hold a decomposed family as a whole: a parent's handler writes its children too, under each child's own claim. Its
  seeds, recovery repairs, releases, merge finalizes of a closed child, and notices that a reclaimed snapshot is gone
  write nothing to a child whose pinned comment it cannot admit, and no snapshot a consumer like that was cut from is
  deleted while it stays unadmitted.
- **Closed-issue recovery and cleanup.** The closed-issue sweep finalizes a closed issue still on a stage label, and
  `paused` holds that as it holds dispatch. It asks for canonical label names only, so neither it nor the closed-owner
  sweep below reaches a closed issue carrying only an obsolete bare label
  ([pollable issues](../state-machine/labels-and-state.md#pollable-issues-and-finalization)). A closed issue on
  `workflow:decomposing`, `workflow:umbrella`, `workflow:ready`, or `workflow:blocked` goes to the
  [closed-owner sweep](../state-machine/delivery-stages.md#closed-owner-cleanup-sweep-no-label-of-its-own) instead,
  which ends the cycle, closes the pull request it held, reclaims what its ledger owes the remote, and writes
  `rejected`; a control label defers those steps but not the cancellation it records in the pinned comment. Over an
  owner whose pinned comment the selected build refuses, that sweep and the close receipt a poll would post write
  nothing, and its pull request, branch, and snapshot ref stay where they are; a close the poll read on it is held in
  memory, costing a refused pass every tick until the comment is dealt with or the poller restarts. The
  [maintenance pass](#reclaiming-a-finished-issues-artifacts) reclaims the current-layout worktree and branch of a
  closed issue on one terminal label whatever its control labels or obsolete bare labels say, though only what its
  gates prove nothing else needs, and keeps those of a closed issue carrying only an obsolete bare label, which has no
  workflow label to own them by, and those of one whose pinned comment the selected build refuses, saying so in a
  local warning each pass. No path reclaims a flat `orchestrator/issue-<n>` branch or `WORKTREES_DIR/issue-<n>`
  checkout an earlier layout left, and terminal, question, and late-split teardowns delete a recorded branch only
  where it is the issue's current-layout name, remove a checkout only where it is proven a worktree of the clone on
  that branch at its own path (never through a symlink), and touch neither where another configured repository
  derives the same names. Closing an issue retires it into these paths, not out of them: retire that way only work
  whose records the selected build reads, and keep the rest out with its repository.
- **Work on an earlier branch layout.** The selected build works an issue's branch only where its pinned record names
  the repository's current-layout `orchestrator/<owner>__<name>/issue-<n>`, or names neither a branch nor a pull
  request. A record naming a pull request with no `branch` beside it, which an earlier build read as the flat
  `orchestrator/issue-<n>`, and a record pinning a flat or any other name are refused at every road that would create,
  reuse, or restore a checkout, launch an agent, or push, with a local warning each tick and nothing written, and the
  base refresh routes nothing over them. A checkout at an issue's current path standing on the flat branch, another
  repository's, or a detached HEAD no unfinished rebase of the issue's branch accounts for is refused by every road
  that would resume, reuse, rebase, recover, or publish from it, whatever commits it carries — one switched there
  while a road runs included, since each push, rebase, reset, clean, squash, amendment, and pull-request open proves
  the checkout again, as do the handoffs the branch-refusal reference names; a stage's own writes after its seam push
  and before its relabel are not proven again
  ([branch refusal](../state-machine/labels-and-state.md#branch-refusal)). No later tick resumes such an issue: finish
  it under a build that still reads it, or close it, whose teardown deletes only the current-layout branch.
- **Community pull requests.** The per-tick community sweep writes to open pull requests from authors outside
  `ALLOWED_ISSUE_AUTHORS` — save, to a build that skips an issue's own, those the token's own account opened and
  any standing on a branch of the repository under `orchestrator/` — and no control label holds it. To a build whose
  [sweep](../state-machine/labels-and-state.md#workflow-labels) takes only `workflow:community_contribution` as the
  mark of an earlier HITL ping, one carrying only the pre-namespace `community_contribution` is unmarked: its first
  sweep @-mentions `HITL_HANDLE` on it again and adds the namespaced label beside the bare one, which stays. Accept
  that one ping per such pull request, or leave the repository out.
- **Requirements baselines.** A build that compares the drift baseline in the current fingerprint alone reads a
  recorded `user_content_hash` or `observed_user_content_hash` it does not reproduce as a requirements edit, whichever
  build wrote it -- one an earlier build recorded counting a bare `/orchestrator continue` among the requirements
  included, on an issue whose thread carries one. Nothing rewrites that value, so the issue's next
  [drift check](../state-machine/delivery-stages.md#user-content-drift-detection) takes the route its stage takes for
  a human's edit: back to `workflow:decomposing` before implementation, orphaning an umbrella's tracked children; a
  developer resume once implementation has started; the `documenting` unwind; or, in a late adjudication, a
  content-drift park that waits for a human. An issue on `workflow:blocked` meets it on its release to
  `workflow:ready`, and `paused` or `backlog` only defers it. Accept that one route per such issue, or leave its
  repository out.
- **Review feedback delivery.** A build that counts as delivered only the stretch of the issue thread a developer
  prompt quoted (`delivered_after_comment_id` through `delivered_through_comment_id`) reads an issue an earlier build
  picked up as having been handed nothing: that build recorded delivery on the reply boundary
  `last_action_comment_id`, which no feedback reader takes as delivery now, and nothing writes the stretch back. The
  approval's seed walk, and the initialization of an in_review watermark left unset, therefore stop at the first human
  comment on the thread, and the issue-thread replies an earlier developer resume already answered reach `in_review`
  as unread feedback and route it to `workflow:fixing`, where they are delivered and settled once. A fix round an
  earlier build parked with only its `pending_fix_*_max_id` bookmarks, and no recorded id lists, replays nothing: a
  bare `/orchestrator continue` on it is refused, so answer it with the feedback written out instead. Accept that
  extra fix round per such issue, or leave its repository out.
- **Decomposition records and pull-request holds.** A build that reads a recorded decomposition outcome only whole
  under the current manifest contract reads, as no answer, a late `single` an earlier build recorded with no
  `late_result_split_blocker`, and a late split whose `late_result_children` leave a `depends_on` list missing or
  `null` or a slice with no `estimated_added_lines`: nothing is created, released, or announced on it, and a
  `late_single_decision` park standing on it comes down with its unsaid sentence. Before that split's transaction
  has begun, the candidate is adjudicated again, charged as any fresh run is; once it has begun, the issue parks
  `late_children_failed` with its snapshot, its children, and the record as they stand, for you to settle. A late
  hold in a spelling the build does not write — one an earlier build marked by generation as well as cycle — is never
  rewritten, released, or taken over. On an open pull request it is reported displaced, so no adjudicator starts
  under it, and every step that would release it — a settlement, the move of a hold onto the pull request a record
  crossed to, a supersession, a cancelled cycle's cleanup — parks or stays owed instead, so the description the record
  preserved (`late_plan_pr_body`) stays in the pinned comment. Put that description back on the pull request by hand,
  or close it, and the next tick goes on; on one already merged or closed the notice is left as it stands and nothing
  waits on it. Accept that extra run or that manual settlement per such issue, or leave its repository out.
- **A whole repository.** A repository the selected build is not configured for is never polled, swept, or
  refreshed, and the maintenance pass leaves alone every artifact whose name marks it as that repository's. Flat
  `orchestrator/issue-<n>` branches and `WORKTREES_DIR/issue-<n>` checkouts are no entry's, whichever entries are
  configured. The exception is a pair of entries whose slugs the sanitizer cannot tell apart, so that they derive one
  branch name or checkout directory ([shared clones](#what-it-looks-for)): with both configured the pass refuses those
  artifacts as ambiguous; with one left out, the other claims them and judges them against its own issue of that
  number. So leave out every entry that collides with the excluded repository that way, and keep them all out until
  those artifacts have been disposed of by hand. Set `WORKTREES_DIR` explicitly first: left unset, it follows the
  first `REPOS` entry, and dropping that entry
  can move it away from the retained work and its records. Keep at least one compatible entry, too, or keep polling
  stopped: an installed package refuses to start with `REPOS` empty, but a source checkout then falls back to its
  developer settings, `REPO` at `TARGET_REPO_ROOT`
  ([developer fallback](../configuration.md#developer-fallback-and-target-checks)), which can name the very repository
  left out. Within those conditions, leaving a repository out is the one exclusion every path honors.

Never make old work look current or new to get the selected build started: do not delete or edit a pinned comment,
stamp earlier JSON as a supported format, reset lifetime run charges
([C-15](../contracts.md#c-15-lifetime-agent-run-budget)), or delete a branch, worktree, or host record nobody has
proved unneeded. A record the selected build cannot read is left for a human to decide on.

### Preserve records for manual disposition

Everything the inventory lists stays in place for manual disposition, decided artifact by artifact and never as a step
toward starting the selected build:

- Export every inventoried issue with its comments, the pinned comment included, off the host, as the
  [backup drill](../security.md#backup-and-restore-drills) does, so what each issue records now survives whatever is
  written to it later.
- Back up `WORKTREES_DIR/.issue-writer-claims/` while the pollers are stopped, and keep `WORKTREES_DIR` at the same path
  with its worktrees: retained work recovers from them and from the claim and quota retirement records
  ([C-01](../contracts.md#c-01-durable-workflow-state-and-recovery)), and an unsettled quota record keeps holding its
  issue's developer launches until someone settles it ([owed quota retirement](#running-more-than-one-poller)).
- Keep the target clones and every branch and ref under `orchestrator/`, locally and on the remote. No automatic path
  deletes a flat `orchestrator/issue-<n>` branch or `WORKTREES_DIR/issue-<n>` checkout an earlier layout left, so
  those stay until you dispose of them.
- Keep `EVENT_LOG_PATH` naming the same file, with every rotated copy beside it readable: a base-rewrite finish still to
  retry reads them so it files its `base_rebased` only once
  ([C-12](../contracts.md#c-12-observation-and-the-audit-recovery-exception)).
- Back up the settings, as step 3 of [Upgrade a package](#upgrade-a-package) does for a package or by copying a source
  checkout's `.env`, and keep custom units, drop-ins, and the logs.
- Leave operator-owned analytics storage alone: the analytics and trajectory JSONL files, and the analytics database
  with its data directory. Nothing in them is converted, and the dashboard and the trajectory viewer read
  an earlier record only as the current producers would have written it: a field it never carried stays unknown, so a
  skill load recorded with no offered set joins no adoption denominator, an unclassified catalog name pads no cell,
  a run that recorded no review round reports under `unknown`, and a run recorded with no usage evidence, or synced
  before the database stored it, keeps its `cost_usd` under the `unknown` basis with its token total unknown.

### Install, check, and start deliberately

With every poller still stopped and held, install the selected build, give it the configuration and launch syntax it
documents, check it, and start it by hand.

For a package:

1. Install the selected version with the explicit-version forced install in step 4 of
   [Upgrade a package](#upgrade-a-package), or with the [pinned procedure](#pin-a-release-and-runtime-dependencies) and
   that version's constraints. Confirm the `Version` pipx shows, then run `pipx pin chipping-orchestrator` again, since
   a forced install clears the pin.
2. [Save its templates](#save-the-installed-versions-templates) and
   [compare configuration](#compare-configuration-across-versions), merging what the version requires into `.env`.
   Give every launch line, script, timer, and unit its launch syntax, such as `run` after the command
   ([upgrade warning](#upgrade-a-package)).
3. Run the [compatibility checks](#check-compatibility-and-start). Run `chipping-orchestrator init` only where the
   interpreter path or the agents' directories changed, or the unit was removed, remembering that it enables the
   service.

For a source checkout:

1. Hold the selected revision. A checkout on its base branch is fast-forwarded by `run.sh` before every launch, and the
   [self-restart guard](../architecture.md#process-model) ends the poller, before any polling pass, whenever
   `origin/<ORCHESTRATOR_BASE_BRANCH>` has moved past the running commit with changes under `orchestrator/`. Another
   branch skips the pull but not the guard: once that remote branch moves on, the poller exits before its first pass on
   every launch, and the wrapper relaunches it every second without it ever polling. The guard reads
   `origin/<ORCHESTRATOR_BASE_BRANCH>` from the checkout's own refs once its fetch is done, so a remote-tracking ref a
   deleted remote branch left behind, which `git fetch` does not prune by default, still counts. So check the revision
   out on a local branch whose name matches no ref on `origin` and none of the checkout's `origin/` refs, and name that
   branch as `ORCHESTRATOR_BASE_BRANCH`:

   ```sh
   ORCHESTRATOR_CHECKOUT="$HOME/src/chipping-orchestrator"
   ORCHESTRATOR_COMMIT='<full commit SHA>'
   git -C "${ORCHESTRATOR_CHECKOUT:?}" fetch origin
   git -C "${ORCHESTRATOR_CHECKOUT:?}" ls-remote --exit-code origin held-deployment 'held-deployment/HEAD'
   git -C "${ORCHESTRATOR_CHECKOUT:?}" rev-parse --verify --quiet origin/held-deployment
   git -C "${ORCHESTRATOR_CHECKOUT:?}" switch --create held-deployment "${ORCHESTRATOR_COMMIT:?}"
   ```

   Switch only once both checks come back empty. `ls-remote` has to exit 2, finding no ref on `origin` the wrapper's
   `git pull origin held-deployment` could resolve the name to: a branch, a tag, or any other ref ending in it. And
   `rev-parse` has to exit 1, finding nothing the guard's `origin/held-deployment` would resolve to in the checkout.
   Where either finds the name, pick another rather than deleting the ref it found, and pick one nobody will push to
   `origin` as a branch or a tag: the wrapper's pull asks `origin` for that name on every launch and the guard's fetch
   before every polling pass, and a branch the fetch finds writes the tracking ref the guard then reads. Set
   `ORCHESTRATOR_BASE_BRANCH=held-deployment` in the checkout's `.env`, editing an existing line rather than adding a
   second one, since the wrapper and the poller each read the first; a value in the environment the wrapper starts
   with, such as a unit's `Environment=`, wins over the file, so change it there too. The wrapper's pull of that branch
   then fails on every launch, warning `self-update failed -- running existing code`, and the guard finds nothing to
   restart for. Returning the checkout to its base branch takes whatever `origin` carries there at the next launch,
   which is another deployment.
2. Bring the environment and settings to the revision as the [developer guide](../development.md#source-checkout-setup)
   describes: `env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync` while nothing uses the checkout's `.venv/`, keeping the
   checkout's `.env` and comparing it with the revision's `orchestrator/service/.env.example` and
   `.env.example.advanced`.
3. Run the developer guide's local startup-settings check under
   [direct launch commands](../development.md#direct-launch-commands).

Either way, the selected build's `REPOS` names only the repositories it may touch, and at least one, beside an
explicit `WORKTREES_DIR`; where no compatible repository is left, polling stays stopped. Before the first start, print
the targets and the `WORKTREES_DIR` the build resolves, with `ORCHESTRATOR_PYTHON` set to the package environment's
interpreter as for [saving its templates](#save-the-installed-versions-templates), or to
`"$ORCHESTRATOR_CHECKOUT/.venv/bin/python"` for a source checkout:

```sh
env -i HOME="$HOME" USER="$USER" PATH="$PATH" "${ORCHESTRATOR_PYTHON:?}" -I -c '
from orchestrator import config

for spec in config.default_repo_specs():
    print(spec.slug, spec.target_root)
print("WORKTREES_DIR", config.WORKTREES_DIR)
'
```

It reads the settings file the build reads and takes nothing from the shell but the three variables it names, so add
any `REPOS` or `WORKTREES_DIR` a unit, drop-in, or launch environment sets, which wins over the file. It exits 1 with
the reason where a setting is invalid or, for a package, no target is selected. Keep polling stopped if it names a
repository left out, or a developer-fallback target nobody chose.

The setup checks prove settings, targets, tokens, and agents, not that the selected build reads the live workflow
state, so the first start is where the two meet. `run --once` is no dry run either: it performs one real polling tick,
label setup, pickup, and agent launches included ([run modes](#run-modes)).

Start deliberately and watch the first ticks in the journal and `LOG_DIR/orchestrator.log`: run
`chipping-orchestrator start` for the service, `chipping-orchestrator run` or `run --once` in the foreground, and
`./run.sh` or the developer guide's [launch commands](../development.md#direct-launch-commands) for a source checkout.
A diagnostic in which the selected build refuses an issue, a record, or an artifact as unsupported or unreadable is a
refusal that needs manual disposition: hold the issue with `paused` if nothing holds it yet, keep everything it names,
and decide by hand. No migration will run for it, and no later tick will repair it.

Restore supervision once the started build behaves, stopping a foreground start first so the supervised process does
not poll beside it. For the service, run `systemctl --user enable chipping-orchestrator.service`, which `init` also
does, so the user manager starts it again at boot; re-enable the timers and crontab lines held above with the selected
build's launch syntax, and keep the pipx pin until the next deliberate upgrade. For a source checkout,
`systemctl --user enable --now <unit>` restores a development unit, which launches `run.sh` on the held revision. Held
work rejoins only once a human has disposed of what it carried, by removing `backlog` or `paused`, or by adding its
repository, and every entry sharing its clone, back to `REPOS`.

## Continuous integration

[`../../.github/workflows/ci.yml`](../../.github/workflows/ci.yml) runs four jobs on every push to `main` and every
pull request. The `lint` job runs Ruff and WPS once, on Python 3.14: their verdict is a fact about the tree rather than
the interpreter, so no matrix leg repeats it. The `repository` job runs the tests under `tests/repository/` once, on
Python 3.14: they check the repository's own files — Compose files, shell scripts, workflows, Dockerfiles, docs, and
layout — and few of them could answer differently on another interpreter, so every matrix leg leaves the directory
out. The `ci` job runs every other test directory with an informational coverage report, `poetry build`, and separate
wheel and sdist smoke installs. Each job installs Poetry 2.5.1 with `pipx`, checks the committed
[`../../poetry.lock`](../../poetry.lock) with `poetry check --lock`, then installs runtime and development dependencies
with `poetry sync --no-interaction`. `poetry run` executes the checks without changing the environment. The coverage
report sets no minimum threshold.

The `dashboard` job syncs with `poetry sync --with dashboard --no-interaction` instead, and runs
`tests/observability/dashboard` and the analytics page's render test under `tests/apps` once, on Python 3.14. The
matrix legs run the same paths on the default install, where the tests that need Plotly or pandas skip. In the
`dashboard` job a skip fails the step, whatever its reason, except one for the headless browser the job does not
supply. What no job runs is listed under [checks run by hand](../development.md#checks-run-by-hand).

The three testing jobs run their tests with
[`python -m tests.support.parallel`](../development.md#running-the-tests), which splits the test files over several
pytest processes and runs one per processor of the runner at a time. In the `ci` job each process measures its own
coverage, and the one report covers the data of all of them, as if one process had run every test.

A job that runs on one interpreter, in any workflow, runs on the newest the matrix tests: `lint`, `repository`,
`dashboard`, the documentation `build`, and the vulnerability scan run on Python 3.14. Running `tests/repository/`
there and nowhere else leaves two things unproven on older interpreters. `test_clean_imports.py`, the sweep that
imports every module in a fresh process, and `test_fuzz_targets.py`, which replays the fuzz seeds, could in principle
answer differently on another interpreter, and run on neither 3.12 nor 3.13. The tests of the scripts the container
image runs — `test_polling_start_checks.py` and `test_agent_bootstrap.py` for its start checks and
`test_reachability_probes.py` for its probes — do not run on the image's Python, which is 3.12. Two checks keep Python
3.12, the oldest interpreter the distribution supports, proven: the `ci (3.12)` leg runs the rest of the suite on it,
and Ruff reads that floor from `requires-python` and refuses newer syntax on whatever interpreter it runs.

The `ci` job runs its set on Python 3.12, 3.13, and 3.14. These are the versions CI verifies within the range
[`../../pyproject.toml`](../../pyproject.toml) admits: `requires-python = ">=3.12"` names a floor and no ceiling, so a
newer interpreter installs without CI coverage. The explicit classifiers name only the three tested versions. All
matrix jobs install the same pins from the same lockfile. `actions/setup-python` provides each job's interpreter,
which `poetry env use "$(command -v python)"` selects explicitly. `fail-fast: false` keeps the remaining jobs running
when one fails. Every leg's pytest step sets `COVERAGE_CORE=sysmon`, so coverage.py measures lines with its
`sys.monitoring` core on every interpreter rather than with the C tracer it defaults to below 3.14. Where it cannot
use that core it prints a warning with the slug `no-sysmon` and falls back to its default. Branch protection must
require `lint`, `repository`, `dashboard`, `ci (3.12)`, `ci (3.13)`, and `ci (3.14)`
([`../security.md#required-checks`](../security.md#required-checks)).

The packaging steps prove the distribution independently of the editable checkout. `poetry build` uses poetry-core
and builds both artifacts from the tree; installing the sdist separately catches files missing from the archive even
when the wheel works. Each smoke step creates its own `python -m venv`, installs the artifact with that environment's
`python -m pip install`, changes directory outside the checkout, runs `chipping-orchestrator --help`, and reads both
`.env` templates back out of the installed package. The flat package is declared under `[tool.poetry].packages`, and
the two templates beside it under `[tool.poetry].include`, by name, so neither artifact depends on a glob or an
ignore rule to carry them. These environments contain only the distribution and its declared runtime dependencies,
resolved fresh from PyPI, so an undeclared dependency supplied by the project lock cannot hide a packaging error.
The smoke steps configure nothing, and need nothing configured: the command line is read before any owner that
resolves the settings is imported, so `--help` answers even where a `REPOS` value would abort a real launch, and the
template owner imports no configuration at all.
[`../../tests/repository/test_distribution_contents.py`](../../tests/repository/test_distribution_contents.py)
builds both artifacts with `poetry build` into temporary storage and checks that each carries the two templates with
the text the checkout holds.

The `ci` job declares `timeout-minutes: 30`, the `repository` job `timeout-minutes: 15`, and the `lint` and `dashboard`
jobs `timeout-minutes: 10`, each above what a green run of the job takes and far under the six-hour default GitHub would
otherwise cancel it at; the reasoning that ceiling serves is the same one the scans below are bounded by. The workflow
also declares a `concurrency` group of
`${{ github.workflow }}-${{ github.event_name == 'pull_request' && github.ref || github.run_id }}` with
`cancel-in-progress: ${{ github.event_name == 'pull_request' }}`. A pull request runs in a lane per ref, and a second
push cancels the run its own earlier push started rather than leaving two runs racing for a runner and reporting checks
against a commit nobody is reviewing. Every other run — a push to `main` above all — is keyed on its own run id, so it
shares a group with nothing. That, rather than the flag, is what makes those runs uncancellable:
`cancel-in-progress: false` protects a run that has started, but GitHub keeps at most one pending run per group and
cancels the one each newcomer replaces, so under a shared group a third push would evict a queued `main` run while the
first still held the runner. A CI run on `main` is the record of what that commit does, and no later push may erase it,
waiting or started.
[`../../tests/repository/test_ci_workflow.py`](../../tests/repository/test_ci_workflow.py) holds that concurrency
block, the interpreter matrix and its floor against `requires-python`, `lint` as the one job running the two lint
commands, on the matrix's last entry, the pytest step's coverage core, the packaging steps, and this page's versions
against the matrix that proves them.
[`../../tests/repository/test_ci_test_jobs.py`](../../tests/repository/test_ci_test_jobs.py) reads the test commands,
each `--ignore` included, and holds every directory under `tests/` to one of two jobs: `tests/repository/` to
`repository`, and every other to the matrix. It refuses a step that runs plain `pytest`. It also holds the paths the
`dashboard` job runs, and runs that job's step over stand-in output to check which skips fail it.
[`../../tests/repository/test_workflow_interpreters.py`](../../tests/repository/test_workflow_interpreters.py) holds
every workflow to the one-interpreter rule: only a job's `strategy:` section can name several versions, and a
`python-version` anywhere else in a job has to be the last entry of the `ci` matrix, as does the only version a job's
own matrix names. A job that sets Python up and names no version fails too, and so does a version written in a layout
the check does not read, such as an inline mapping or a list spread over several lines, even where it is the newest.

Ruff rules live in [`../../pyproject.toml`](../../pyproject.toml) under `[tool.ruff.lint]`; WPS is selected inline so
Flake8 does not duplicate Ruff's checks; dev tools are declared in `[dependency-groups]`. The only on-disk Flake8
config is [`../../.flake8`](../../.flake8). WPS uses its default rules and complexity limits. Exact-path
`WPS410` / `WPS412` exclusions preserve the deliberate package APIs; no structural rule is waived.

Most initializers are markers. The declared publishers retain explicit `__all__` surfaces for distribution
metadata, configuration, agent and GitHub operations, scheduling, workflow entry, usage parsing, and analytics
recording. `tests/repository/test_package_exports.py` checks those surfaces and requires every other initializer
to bind nothing. These API exclusions remain exact-path unless a maintainer deliberately redesigns the API.

Resolved process values live in `orchestrator.config`. Importing or reloading that package invokes the
`environment` resolver and binds fresh values, while callers retain the same module object for attribute reads
and patches. Repository types live in `config.models`, and token resolution in `config.credentials`.

Refactors separate responsibilities and move callers, mocks, and ownership documentation together. Every resulting
module must satisfy the default limits; a refactor cannot add an exclusion, an inline suppression, or a raised
complexity limit. `flake8 orchestrator tests fuzz .github/scripts --select=WPS` must pass without diagnostics. The
isolated run, `flake8 --isolated --select=WPS orchestrator tests fuzz .github/scripts`, must report only the deliberate
initializer violations; every remaining file/rule exclusion must correspond to one of those diagnostics.

The rule set is Ruff's own. `[tool.ruff.lint]` in [`../../pyproject.toml`](../../pyproject.toml) declares no `select`,
so what `ruff check orchestrator tests fuzz .github/scripts` enforces is whatever the `ruff` resolved in
[`../../poetry.lock`](../../poetry.lock) ships as its defaults, plus the single `E501` opted into
through `extend-select`. That pair is the whole contract.
`[dependency-groups]` names a floor (`ruff>=`) rather than a version, and `poetry sync` installs the lockfile's
resolution, so what settles the rule set is the lock and what moves it is a regenerated one — which is what the weekly
`workflow:dependencies` PR carries when it bumps the tool. A `select` of this repo's own would be a copy of those
defaults taken on the day it was written, and a copy buys only the drift it cannot follow: every rule the tool adds
afterwards stays off, unreported, and unanswered. Nothing is waived tree-wide under the contract either. The only
suppressions are the exact-path per-file entries below and the inline `# noqa: <CODE> - <reason>` directives naming
the rule each covers and why, so a rule a new `ruff` adds reports here on the first run after the bump.

Ruff and the line-length test enforce a repository-wide 120-column target set once as `line-length` under
`[tool.ruff]` in [`../../pyproject.toml`](../../pyproject.toml). Ruff applies it to Python via the opted-in `E501`
rule; the first-party
[`../../tests/repository/test_line_length.py`](../../tests/repository/test_line_length.py) reads the same value and
applies it to tracked Markdown/text files, exempting fenced code blocks, single unbreakable tokens (e.g. long URLs),
binary assets, the lockfile, and the verbatim `LICENSE`.

`[tool.ruff.lint.per-file-ignores]` in that same file carries one waiver, `PLC0414`, over six exact paths. The rule
reports `import X as X`, which is the spelling `F401` is answered with here: a name aliased to itself is a re-export
both Ruff and a reader can see, and the import that drops the alias reads as dead. Only one of the six is nothing but
a facade: `orchestrator/observability/dashboard/theme.py` implements nothing and reads the five style owners back
under one name, which is the theme object a dashboard page hands every panel. The other five seed and drive a stage's
scenarios and carry the re-export beside that work — the types, the mid-run effects, and the publication heads a
sibling test module reads a case back through, bound there and read only there. A waiver covers the whole file rather
than the import that earned it, so what holds the rest of the file to the rule is the check below rather than the
entry. `PLC0414` is in the default set, so those entries are read by `ruff check orchestrator tests` itself rather
than by an audit beside it; a package initializer needs no entry, because Ruff never reports the rule there. Each key
is an exact path rather than a glob, and
[`../../tests/repository/test_reexport_aliases.py`](../../tests/repository/test_reexport_aliases.py) holds the list
against the tree: a self-alias in a module the list does not name, one on a name its own module already reads, or a
key that globs fails there.

`BLE001` is answered a line at a time instead. The rule reports a blanket `except Exception` / `except BaseException`,
and it is in the default set beside `PLC0414`, so those answers are what `ruff check orchestrator tests` reads and a
handler missing one fails CI. No per-file entry would fit: what earns a waiver is one handler rather than the file
around it, so each carries an inline `# noqa: BLE001 - <reason>` naming what its blanket catch protects, and every
other handler beside it stays held to the rule. Three families earn one. The GitHub-API calls — the issue and
pull-request reads, and the child-issue create under `orchestrator/workflow/` — catch blind because PyGithub raises its
own `GithubException` and the transport errors underneath it alike, and a narrower handler would turn a connection
reset into a stranded run. The fail-open guards under `orchestrator/observability/analytics/` and in
`orchestrator/workflow/late_split/telemetry.py` catch blind so a parser bug or an unwritable sink costs the record and
never the tick that produced it. And two test helpers keep whatever escapes a worker thread so the main thread can
assert on it. Ruff exempts a blind handler that reports
through a logger it can resolve back to `logging` itself, which is why a guard logging through an imported `log`
carries a directive where the identical one beside its own `getLogger` call does not.

`lint.external` in [`../../pyproject.toml`](../../pyproject.toml) is what keeps a directive from reading as dead when
it answers a rule the run does not enable. `RUF100` — itself in the default set — reports a `# noqa` naming such a
rule and offers to delete it. The blind-handler directives above need no entry, because `BLE001` is in the default set
and the run reads them itself. `N802` is the one code outside it, and listing it is what leaves the single directive
naming it in place with the rule that would strip it still on.

That one entry is a narrow claim rather than a clean bill. `N802` answers for the one directive there is — on the
`DataFrame` method of the test double standing in for the `pd` handle a dashboard page is handed — and for nothing
wider. `ruff check orchestrator tests --select=N802` reports two deliberate names the convention does not reach, a
test spelling codex's `-C` flag and a shouted stub that raises where a call is expected, so the tree is not held to
that rule the way the default run holds it to `BLE001`.

[`../../tests/repository/test_noqa_directives.py`](../../tests/repository/test_noqa_directives.py) holds three
readings, two of them the halves of that declaration. It runs Ruff itself over the two trees under the configured
selectors plus `RUF100` — which rules a selector enables is Ruff's answer and not one a prefix test could reproduce,
since `F` covers `F401` and not `FLY002` — so a directive naming a rule that is neither selected nor listed fails
there rather than surviving until someone strips it. The other half is the one Ruff has no reading of: a listed code
no directive carries suppresses nothing, and is read off the tree instead. The third sits under both and is what the
contract above needs beyond them: it tokenizes every module and fails on a comment that opens a suppression and names
no rule for it, line-level `# noqa` or file-wide `# ruff: noqa` alike. Ruff honours either spelling and reports
neither, so a blanket waiver is the one suppression the two halves would let through.

Import order is Ruff's answer too, under `[tool.ruff.lint.isort]` in [`../../pyproject.toml`](../../pyproject.toml),
and `I001` is in the default set with the two rules above, so the run CI makes is what holds that order. One setting
is declared there. `combine-as-imports` keeps every member a module is read for on the single statement that names it:
Ruff's default hands an aliased member a statement of its own, and the modules here read most of their neighbours
under an alias — a stage module and its tests name several of a package's owners in one `import ... as ...` — so the
default would spell one read as a statement per alias and push whole files past the twelve-import ceiling `WPS201`
holds them to. [`../../tests/repository/test_import_sorting.py`](../../tests/repository/test_import_sorting.py) runs
the rule on its own beside that, so an unsorted block is reported next to the tests a change was written for and not
only by the lint step beside them.

`WPS235` uses its default ceiling of eight names per `from ... import` statement. Sorted imports merge all
reads of one module into one statement, so splitting an oversized read across several statements cannot satisfy
that limit. Read values through their actual owner, keep explicit type and fixture imports where needed, and
separate responsibilities when a coordinator needs too many sibling owners. Callers import defining owners directly.
Neither `WPS201` nor `WPS235` is relaxed to accommodate a refactor, and no
facade, dynamic dependency lookup, or replacement exemption substitutes for a direct owner.

The CI workflow declares `permissions: contents: read` so the run's `GITHUB_TOKEN` is read-only and cannot publish
artifacts, push tags, or comment on PRs. The job uses no repository secrets, so PRs from forks run safely under the same
scope.

[`../../.github/workflows/codeql.yml`](../../.github/workflows/codeql.yml) runs CodeQL's default queries against the
Python source on every push to `main`, every pull request targeting `main`, and a weekly schedule. Its one-language
matrix fixes the language at `python` and uses `build-mode: none`, so the scan analyzes source without installing or
executing the project. The workflow keeps `contents: read` as its top-level token scope; the analysis job restates it
and adds only `security-events: write`, which the CodeQL action needs to upload its results. It reads no secrets.

[`../../.github/workflows/scorecard.yml`](../../.github/workflows/scorecard.yml) runs OpenSSF Scorecard — the
supply-chain grader behind the README badge — on a weekly `schedule`, on every push to `main`, and on
`workflow_dispatch`, which is how a maintainer can prove a change to it works without waiting a week. It sets
`publish_results: true`, so a run on `main` publishes the score the badge and the public
[viewer](https://scorecard.dev/viewer/?uri=github.com/chippingway/chipping-orchestrator) read, and hands the SARIF it
produces to `github/codeql-action/upload-sarif`, which files each finding as a code-scanning alert on this repo. It
declares the same top-level `contents: read` and reads no secrets; the job adds exactly the two grants those two
publications need — `id-token: write` for the OIDC token the publication is authenticated by, and
`security-events: write` for the SARIF upload — and restates `contents: read`, because a job-level `permissions:` block
replaces the top-level one rather than adding to it. Nothing gates on the grade: a low score is a set of alerts to
triage rather than a failing run, and the workflow is outside the required checks a merge waits on
([`../security.md#required-checks`](../security.md#required-checks)).

Every `uses:` in every workflow names a full 40-character commit SHA with the release it belongs to in a trailing
comment (`uses: owner/action@<sha> # v1.2.3`), so a retagged release cannot change what a run executes.
[`../../tests/repository/test_workflow_action_pins.py`](../../tests/repository/test_workflow_action_pins.py) holds that
shape for every workflow, but nothing checks the comment against the SHA it labels, so a hand edit has to move both
together; Dependabot's `github-actions` updates rewrite the pair.

Each security scan bounds its own job the same way: 30 for the CodeQL analysis, 20 for Scorecard and the
vulnerability scan, 15 for the dependency review. A job that hangs otherwise runs until GitHub's six-hour default
cancels it. The dependency review is a required check and CodeQL's findings are enforced by a ruleset
([`../security.md#required-checks`](../security.md#required-checks)), so a hung job
holds a merge for those six hours instead of failing in the minutes the scan takes. Scorecard, the vulnerability scan,
and CodeQL's scheduled pass have nobody watching, so a hung one holds a runner while reading as a scan that has yet to
report rather than as one that failed. The documentation build and deploy jobs each allow 10 minutes: the build is
a required check, so a hung one would hold a merge, and a hung deployment from `main` holds the `pages` concurrency
group, so later deployments wait.
[`../../tests/repository/test_workflow_job_timeouts.py`](../../tests/repository/test_workflow_job_timeouts.py) holds a
declared timeout, shorter than that default, on every job in all eleven workflows, and holds the list it walks against
the workflow directory, so a twelfth workflow arrives with a timeout rather than outside every check.

[`../../.github/dependabot.yml`](../../.github/dependabot.yml) opens weekly update PRs for `github-actions` and `pip`
(Python `pyproject.toml` + `poetry.lock`). For routine version updates, `github-actions` uses the ecosystem-wide
cooldown GitHub supports and holds every release for 30 days. The `pip` entry holds a major release, and anything SemVer
does not classify, for 30 days; it holds a minor or a patch for 14 days. Cooldowns do not delay security updates. The
`pip` entry limits update PRs to direct dependencies with `dependency-type: direct` in its `allow:` block.
Each entry also declares the service labels GitHub stamps on the PRs it opens:
`workflow:dependencies` on every update PR, so the whole dependency queue is one label filter, plus
`workflow:github_actions` or `workflow:python:pip` naming which ecosystem moved. Those three share the `workflow:`
prefix with the labels the orchestrator writes but are not workflow states — nothing in the tree reads them, so a PR
carrying one is not an issue in a stage. `github-actions` and `pip` above name the ecosystems Dependabot updates, not
labels. The `pip` entry uses `versioning-strategy: increase` so dependency updates raise runtime lower bounds to the
locked versions tested by CI.
[`../../tests/repository/test_dependabot_config.py`](../../tests/repository/test_dependabot_config.py) holds the
cooldown policies, the direct-dependency scope, the versioning strategy, and the labels against the config.

Create all three custom labels in GitHub's **Issues → Labels** before Dependabot runs. The orchestrator does not
create these service labels, and [Dependabot ignores custom labels that do not exist][dependabot-labels].

`workflow:python:uv` is retired and remains on historical PRs. When reviewing `pip` updates, verify that they change
the manifest and lock together, cover `dev`, `docs`, `dashboard`, and `fuzz`, raise runtime lower bounds to the locked
versions, preserve one entry per package and the major caps, honor cooldowns, and carry the service labels above.
Use manual group bumps if Dependabot cannot update a group cleanly.
[`../../.github/workflows/dependency-review.yml`](../../.github/workflows/dependency-review.yml) runs
`actions/dependency-review-action` on every PR and fails the check when a PR introduces a vulnerable or non-compliant
dependency.

[`../../.github/workflows/vulnerability-scan.yml`](../../.github/workflows/vulnerability-scan.yml) is the standing
scan beside that diff gate: a weekly `schedule` plus `workflow_dispatch`, the second so an edit to it is verifiable
from the Actions tab instead of a week away. It exports the pins from [`../../poetry.lock`](../../poetry.lock) with
`poetry export --all-groups --without-hashes -f requirements.txt`, then audits them with `pip-audit` and fails the job
when a published advisory names one of them. The job installs `poetry-plugin-export` at the workflow's exact pin into
the Poetry tool environment with `pipx inject`; exporting does not require installing the project. Why the export and
audit are shaped that way:

- **`--all-groups`** covers the `dashboard`, `docs`, and `fuzz` groups as well as the runtime and `dev` ones, so the
  audit is the whole lockfile rather than the subset a default `poetry sync` installs.
- **Environment markers are stripped** from the export before the audit. A pin kept for another platform
  (`colorama` under Windows, `tzdata`) is a version this repository still ships, and an audit reading markers would
  skip it as inapplicable to the Linux runner — silently, and while reporting success.
- **The scanner is CI-only.** `pipx run` runs `pip-audit` from a throwaway environment, so it audits the pins without
  becoming one: it appears in neither [`../../pyproject.toml`](../../pyproject.toml) nor the lockfile, and the
  version range there is what keeps a new major from changing the CLI under the job.
- **`--no-deps --disable-pip` and `--strict`.** The exported versions are already the complete pinned set, and the
  two collection flags are what have `pip-audit` read them as written. `--no-deps` on its own still hands the file to
  pip's resolver and audits whatever that resolves to — a fresh resolution, which is the step the lockfile exists to
  settle. `--strict` closes the one hole left in that reading: a pin PyPI has no record of is otherwise skipped and
  reported under a green run, while a line carrying no exact version fails the job with or without it. Neither flag
  is a claim about the advisory data — a service that errors out fails the run on its own, and a pin no advisory
  names is simply a clean result.

The job declares the same `permissions: contents: read` and uses no secrets. It is not a required check and cannot
be one — it never runs on a pull request — so a red run is triaged from the Actions tab. Turning one of its findings
into a bump PR is Dependabot's job, which is why enabling Dependabot security updates is on the operator list in
[`../security.md#dependabot-security-updates`](../security.md#dependabot-security-updates). The audit reads the whole
lockfile while those updates reach only what the `allow:` rules above name, so a finding against a transitive pin
those rules do not name is cleared by widening them or by hand rather than by waiting for a PR.
For manual security fixes younger than 14 days, follow the
[manual security-fix procedure](../security.md#dependabot-security-updates).

### Continuous fuzzing

Three workflows run the [parser fuzz targets](../development.md#fuzzing-the-parsers) under ClusterFuzzLite. Each
builds `.clusterfuzzlite/Dockerfile` from the revision it checks, packages both targets with their seeds, options, and
dictionaries, and fuzzes them with the 64 KiB, 2048 MiB, and 10-second limits their `.options` files set, which
[hold every run](../development.md#seeds-limits-and-dictionaries), a prune's corpus merge included:

- [`../../.github/workflows/clusterfuzzlite-pr.yml`](../../.github/workflows/clusterfuzzlite-pr.yml) runs on every
  pull request, a fork's included, in `code-change` mode for 120 seconds from the committed seeds alone, with one
  worker. That mode fixes libFuzzer's seed, so parallel workers would all start on the same inputs; and they start only
  once the process launching them has, which can take a target over 10 seconds past its share of the budget, where the
  runner stops it and reports no finding. Its build step clones this repository anonymously and checks out
  `refs/pull/<n>/merge` as it stands then, not the commit the run was started for. A second push cancels the run its
  earlier push started.
- [`../../.github/workflows/clusterfuzzlite-batch.yml`](../../.github/workflows/clusterfuzzlite-batch.yml) runs in
  `batch` mode for 3,600 seconds, daily at 02:23 UTC and on `workflow_dispatch`.
- [`../../.github/workflows/clusterfuzzlite-prune.yml`](../../.github/workflows/clusterfuzzlite-prune.yml) prunes the
  corpus in `prune` mode, daily at 05:47 UTC and on `workflow_dispatch`, with 600 seconds for the merges.

A scheduled run fuzzes the default branch, the only one GitHub runs a `schedule` on; a manual run fuzzes the branch it
is started on. Between the build and the fuzzing, every run compares the commit its build checked out with
`GITHUB_SHA`, the commit the run was started for, and fails on a difference: a pull request's merge ref moves when its
base or head does, and a green run would otherwise vouch for code it was not started for. A re-run after the ref moved
fails the same way, and a new push starts a run for the current merge. The check records the commit as
`Fuzzed commit: <sha>` in the job's log and summary, which is what a finding is replayed on.
The `fuzz-seconds` budget is split between the two targets, a target finishing early leaving its time
to the next. The run step's own `timeout-minutes` covers that budget, and the job's covers its steps: 30 minutes for
each build, 20, 75, and 20 for the three run steps, 10 for each restore, 60, 120, and 70 for the jobs, and 5 for each
log copy. Batch and prune runs share the concurrency group `clusterfuzzlite-corpus-<ref>` and are never cancelled for
a newer run, so on one ref they queue rather than race over the corpus; GitHub keeps one pending run per group, so a
third run replaces the one still waiting. None of the three is a required check. The pull-request one carries no path
filter, so it stays eligible: add `fuzz` from **ClusterFuzzLite PR fuzzing** to
[Required checks](../security.md#required-checks) to make a merge wait on it.

A finding fails the run. Every run step sets `dry-run: false`, and `report-unreproducible-crashes: true` reports an
input that crashed during fuzzing but not when replayed alone: the targets keep no state between inputs, so that is
itself a defect, such as memory growing over a run. The pinned v1 action passes neither `REPORT_TIMEOUTS` nor
`REPORT_OOMS` to its runner, which reads an unset `REPORT_TIMEOUTS` as false and would pass a hang green, so each run
step sets both to `true` in its `env:`; pruning reads neither. Pruning reports no finding of its own: an input the
merge crashes on, or holds past the per-input timeout or memory limit, is written beside the others and the step still
succeeds, so the prune job ends on a step that fails when `out/artifacts` holds a file.
Neither the build nor the run step is handed a token, so the action's own lookups of earlier builds and
corpora fail with GitHub's `401`, which its log reports as `Failed to download corpus ... Github API request failed`.
With no earlier build to compare against, every reproducible crash a pull request's run finds counts as its own.

What a run keeps, whatever the run step did:

- **Crashing inputs.** `clusterfuzzlite-<pr|batch|prune>-findings-<attempt>` holds `out/artifacts`, the only path
  uploaded: `<target>/address/crash-<sha1>` (or `timeout-`, `oom-`). A pull request or batch run writes a `.summary`
  beside each, carrying libFuzzer's output for it, the Python traceback included; a prune writes the input alone, its
  merge output staying in the job's log. It is uploaded whenever the build succeeded, and kept 14 days for a pull
  request and 30 for a batch or prune run.
- **The job's log.** A `log` job, run after the fuzz or prune job unless the run was cancelled, copies that job's log
  -- the image build, the bad-build check, and each target's libFuzzer counters -- into
  `clusterfuzzlite-<pr|batch|prune>-log-<attempt>` on the same retention. The copy keeps the log's terminal color
  escapes, which the runner's GitHub CLI refuses to print unless its `--allow-escape-sequences` is passed.
- **ClusterFuzzLite's own artifacts.** The action uploads `crashes-<target>` for a finding and, in batch and prune
  runs, `cifuzz-corpus-<target>`: one `cifuzz-corpus-<target>.tar` of the corpus it grew or pruned. It offers no
  retention setting, so these, like the job logs themselves, follow the repository's
  **Settings → Actions → General → Artifact and log retention**, 90 days unless an operator lowers it.

[`../development.md#fuzzing-in-ci`](../development.md#fuzzing-in-ci) covers downloading a finding and replaying it.

The corpus a batch or prune run starts from is restored by
[`../../.github/scripts/clusterfuzzlite_corpus.py`](../../.github/scripts/clusterfuzzlite_corpus.py), not by the
action. Its step and the source checkout before it, which `actions/checkout` runs with the job's token by default and
`persist-credentials: false` keeps from writing into the checkout, are the batch and prune steps holding that token,
and the log copies the only others in the three workflows. Given a token, the action takes the newest
unexpired `cifuzz-corpus-<target>` from any run in the repository -- a fork's pull request can upload one -- and
unpacks its tar unfiltered. The script lists that artifact instead and takes the newest unexpired one a `schedule` or
`workflow_dispatch` run of the batch or prune workflow uploaded on this repository's default branch, judged by the
run's workflow path, event, branch, and head repository. It checks the archive against the digest GitHub records,
requires the one tar ClusterFuzzLite writes, extracts it with Python's `data` filter into
`cifuzz-corpus/<target>`, where the action fuzzes from, and copies the committed seeds over it so a seed added or
edited since is fuzzed too. The job summary names the artifact, the run, and the commit each corpus came from.

- **Sources.** The committed seeds, every run; and the newest trusted corpus artifact, in batch and prune runs only.
- **Reuse limits.** A pull request's run, a fork's or not, restores nothing and uploads no corpus. A manual run on
  another branch restores the default branch's corpus, but its own upload is never restored, by that branch or any
  other. Only the default branch's scheduled and manual batch and prune runs leave a corpus a later run takes.
- **Growth and pruning.** A batch run uploads its corpus with what it found added; a prune run merges the restored
  corpus and the seeds down to the inputs that keep their coverage and uploads that. The next run of either takes
  whichever is newest.
- **Expiry and cold starts.** A corpus artifact expires with the repository's artifact retention. With no trusted one
  left -- the first run, or a gap longer than the retention -- a run starts cold from the committed seeds and its
  upload restarts the line. Any other failure, a read GitHub refuses or an archive unlike the one ClusterFuzzLite
  writes, fails the job before it fuzzes: a cold start's corpus would become the newest and displace the one the run
  could not read.

Both ClusterFuzzLite actions are pinned to the commit the `v1` tag names. That commit's `action.yml` runs the
`gcr.io/oss-fuzz-base/clusterfuzzlite-build-fuzzers:v1` and `clusterfuzzlite-run-fuzzers:v1` images, which OSS-Fuzz
rebuilds under the same tag, so the pin fixes the action's inputs but not the code its images run; the base image the
targets are built on, and the toolchain image their CPython and Poetry come from, are pinned by digest in the
`Dockerfile`. No coverage report is produced: the runner image's
Python 3.11 cannot parse the Python 3.12 standard library the targets bundle
([`../development.md#reproducing-in-the-fuzzing-image`](../development.md#reproducing-in-the-fuzzing-image)), so
coverage evidence is each run log's `INFO: Instrumenting` lines and libFuzzer's `cov:` and `ft:` counters.
[`../../tests/repository/test_clusterfuzzlite_workflows.py`](../../tests/repository/test_clusterfuzzlite_workflows.py)
holds the triggers, token grants, budgets, ceilings, reporting switches, and artifacts above, runs the commit
check against a checkout that has moved past the run's commit, and, where the GitHub CLI is installed, runs each log
copy through it against a local server serving a colored log, and
[`../../tests/repository/test_clusterfuzzlite_corpus.py`](../../tests/repository/test_clusterfuzzlite_corpus.py) the
restore's choice of artifact, its refusals, and its cold start.

#### The fuzz toolchain workflow

All three workflows build the same `Dockerfile`, so its
[`toolchain` stage](../development.md#the-shared-toolchain-image) decides for each of them whether CPython and Poetry
are compiled in the run or copied from a published image. It pins a published image now, so each of their builds pulls
that image from `ghcr.io`, without a credential, and fails while it cannot.
[`../../.github/workflows/fuzz-toolchain.yml`](../../.github/workflows/fuzz-toolchain.yml) builds, measures, and
publishes the image. It runs on a pull request, a fork's included, and on a push to `main`, when either changes the
`Dockerfile`, `poetry-requirements.txt`, or the workflow itself:

- **`toolchain`** builds the image from the revision's recipe and hands it on as an artifact kept seven days.
- **`compare`** runs six clean fuzz builds on runners of their own, three compiling the toolchain and three copying it
  from an image: the one the `Dockerfile` pins, pulled from `ghcr.io`, or, on a revision that pins none, the artifact.
  Each checks both packaged targets, replays their seeds, and writes its pull, build, packaging, check, and total
  seconds to the run's summary. Where the artifact stands in for the registry, its download time is GitHub's artifact
  storage, not `ghcr.io`.
- **`publish`** runs on a push to `main` alone, once both jobs above passed. It pushes the artifact of its own run to
  `ghcr.io/chippingway/chipping-orchestrator-fuzz-toolchain` under its recipe's tag, unless the registry says that tag
  is published, and reads the image back without a credential. Where the digest read back is the one this run built, it
  writes the `FROM` line that pins it to the summary. A push that reads back as another digest fails the job, and an
  image already there that this run did not build is named in the summary with no line offered: only the run that
  published an image offers its line. The tag itself is not guaranteed to stay put: a lookup that fails for any reason,
  a registry error included, counts as unpublished, and the push then moves the tag to this run's image. An existing pin
  names a digest, so it keeps building on the image it named.

The jobs allow 20, 30, and 10 minutes. Before the first publication, create **Settings → Environments →
fuzz-toolchain**, restrict its deployment branches to `main`, and give it required reviewers, as
[publishing outside protected refs](../security.md#no-ci-publishing--deploys-outside-protected-refs) asks of every
publishing workflow. The first publication can create the package private: the job then fails asking for it to be made
public, in the package's settings. Approve a publication, and re-run that failed job alone, within the artifact's seven
days. After them, re-run every job, which builds another image.

Another build normally leaves a published version as it is and is offered no pin, so a rebuild needs nothing deleted.
Delete a version only to recover one that was pushed but never offered as a pin, as when the package was still private
and the artifact has since expired, and only once no commit on any branch pins it; then re-run every job. Never delete a
version a commit pins: [that commit's fuzz build fails without it](../development.md#the-shared-toolchain-image).

A run reads no cache and no other run's artifact, so nothing a pull request built reaches the image. None of the jobs is
a required check; the path filter keeps them from reporting on most pull requests, so none can become one.
[`../../tests/repository/test_fuzz_toolchain_workflow.py`](../../tests/repository/test_fuzz_toolchain_workflow.py)
holds the triggers and grants, and runs the build and publish steps against stand-ins.

#### Checking the hosted runs

The repository checks above hold the workflows' text and run the commit check, the log copy, and the restore
against local stand-ins. Only runs on GitHub show a finding failing a run with an input to download, a fork's run
getting no secret or write grant, and one run's corpus reaching the next. After a change to the fuzzing integration
merges, record that evidence on the issue tracking it, beside the [Scorecard result](#scorecard-fuzzing-detection):

1. **A finding.** On a throwaway branch, add these lines to `test_one_input` in `fuzz/manifest_reply.py`, right after
   the one that decodes `reply`, and open a draft pull request:

        if "split" in reply:
            raise RuntimeError("fuzz drill")

    Keep the condition, which several committed seeds meet: the build step checks that each target runs, and one that
    raises on every input fails there, before any fuzzing and with no input kept. The `fuzz` job fails in its
    `Fuzz the change` step and keeps `clusterfuzzlite-pr-findings-1`; download the input and replay it on the fuzzed
    commit as [`../development.md#fuzzing-in-ci`](../development.md#fuzzing-in-ci) describes, and it prints the
    traceback and exits non-zero. Revert the change: the next run passes, and so does
    `env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run python -m pytest tests/repository/test_fuzz_targets.py`.

2. **A fork's pull request.** Open one from a fork, approving its run if the contributor-approval setting holds it.
   The run passes, and each job's `Set up job` log lists only `read` grants under `GITHUB_TOKEN Permissions`.
3. **The corpus line.** On `main`, start a batch run, a prune run, and a batch run again, each once the one before has
   finished, since a run queued behind a pending one replaces it:
   `gh workflow run clusterfuzzlite-batch.yml --ref main`, then `clusterfuzzlite-prune.yml`. Each run's summary lists
   under `Fuzzing corpora` the artifact and run each corpus came from: the prune names the first batch run, and the
   second batch run names the prune. The prune's log carries libFuzzer's `MERGE-OUTER` counts for each merge.
4. **The schedule.** The next scheduled runs appear on `main` under
   `gh run list --workflow clusterfuzzlite-batch.yml --event schedule` and its prune counterpart.

#### Scorecard fuzzing detection

OpenSSF Scorecard's Fuzzing check reads the repository's files, not these runs: it reports ClusterFuzzLite from
`.clusterfuzzlite/Dockerfile` and Atheris from the targets' imports. Its detection is follow-up evidence, never a
substitute for the targets and workflows working. After a change to the fuzzing integration merges:

1. Wait for the [Scorecard workflow](../../.github/workflows/scorecard.yml) run that the push to `main` starts, and
   confirm it succeeded on the merge commit or a later one.
2. Read the published result, `https://api.securityscorecards.dev/projects/github.com/chippingway/chipping-orchestrator`
   or the [viewer](https://scorecard.dev/viewer/?uri=github.com/chippingway/chipping-orchestrator), and confirm its
   `repo.commit` is that commit or a descendant.
3. Record the Fuzzing check's score and details on the issue that tracks the integration.

A missed detection is investigated on its own, against Scorecard's detection rules; it says nothing about whether the
fuzz runs work, which their own runs and artifacts show.

### Dependency tooling

Poetry is developer tooling for source checkouts; package users install with pipx. It keeps checkout environments
in `.venv/`, and the default sync installs runtime plus `dev` dependencies.
`env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync --with docs` and
`env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync --with dashboard` select optional groups; use `--with docs,dashboard`
for both. The `fuzz` group, Atheris for the [parser fuzz targets](../development.md#fuzzing-the-parsers), is optional
too and installs only on Linux x86_64 with CPython 3.12 to 3.14. Sync removes unselected groups. `poetry run`
executes commands without syncing. The wrapper's install policy, timeouts, and sync requirements are documented under
[Launcher dependency refresh](../development.md#launcher-dependency-refresh).

Poetry uses an inherited `VIRTUAL_ENV` or non-base `CONDA_PREFIX` even with `virtualenvs.in-project = true`.
Prefix every manual Poetry command with `env -u VIRTUAL_ENV -u CONDA_PREFIX` so it selects this checkout's `.venv/`.
Agent and verify subprocesses drop `VIRTUAL_ENV` but keep a Conda activation
([secret stripping](../configuration.md#secret-stripping)), so commands for a Poetry target launched from Conda must
explicitly deactivate it or use the manual override above. Without that override, `poetry sync` can remove unrelated
packages from the operator's active Conda environment; the subprocess filter does not protect it. The launcher clears
both markers for its dependency install, while its Python process inherits the caller's Conda activation.

The manifest accepts Poetry `>=2.4,<3`; CI and developer setup pin `2.5.1`. Poetry 2.4 is the minimum for the
[release-age setting][poetry-release-age] in [`../../poetry.toml`](../../poetry.toml), which holds new releases for
14 days during resolution. Use `env -u VIRTUAL_ENV -u CONDA_PREFIX poetry lock` for dependency or group changes and
`env -u VIRTUAL_ENV -u CONDA_PREFIX poetry check --lock`
to detect a stale lock. A project version bump does not change the lock. Never commit package sources or mirror URLs.
If a mirror is required, validate a maintainer-local mirror plugin's output before using it; the committed lock must
stay free of `[package.source]` entries.
`env -u VIRTUAL_ENV -u CONDA_PREFIX poetry show --outdated --top-level` reports outdated direct dependencies.

Keep runtime dependencies' lower bounds and major-version caps in the manifest, and keep each locked version
within its declared range. Repository checks accept lock-only updates within those ranges. Raise runtime lower
bounds with manual updates; for a lock-only security update, raise the affected lower bound to exclude vulnerable
releases.

[dependabot-labels]:
  https://docs.github.com/en/code-security/reference/supply-chain-security/dependabot-options-reference#labels
[poetry-release-age]: https://python-poetry.org/docs/configuration/#solvermin-release-age

## Publishing the documentation

The documentation is a static MkDocs site hosted by GitHub Pages at
<https://chippingway.github.io/chipping-orchestrator/>. GitHub supplies the address and HTTPS; a custom domain is
optional. The Markdown under `docs/` is the source for both the website and GitHub's directory view, with
[`../README.md`](../README.md) serving as the site's homepage.

### Local preview and build

Install the optional `docs` dependency group from the lockfile, then start the local preview:

```sh
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync --with docs
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run mkdocs serve
```

Open `http://127.0.0.1:8000/` to browse the preview. To check the deployable HTML, build it once and point the
checks at that output, as the **Documentation** workflow does:

```sh
env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run mkdocs build --strict
env -u VIRTUAL_ENV -u CONDA_PREFIX DOCS_SITE_DIR=site poetry run pytest tests/repository/test_docs_site.py \
  tests/repository/test_docs_output.py tests/repository/test_docs_navigation.py
```

The build writes to the ignored `site/` directory. `DOCS_SITE_DIR` makes `tests/repository/test_docs_output.py` check
the generated links, heading anchors, search index, sitemap, [page descriptions](#page-descriptions), and homepage AI
buttons of that output instead of building a copy of its own. A directory it names that holds no built site fails the
check rather than being rebuilt or skipped. Without the variable, the same `pytest` command builds a fresh strict copy
into a temporary directory. Links in the Markdown sources are checked by `tests/repository/test_doc_links.py`, which
needs no documentation builder and runs in the `repository` job of [Continuous integration](#continuous-integration).
The `docs` group is separate from runtime and development dependencies, so the default `poetry sync` does not install
the documentation builder.

[`../../mkdocs.yml`](../../mkdocs.yml) defines the navigation, site URL, search-enabled theme, the template directory
the theme's `custom_dir` layers over it ([Site navigation](#site-navigation), [Page descriptions](#page-descriptions)),
and validation rules. Every page must appear in navigation; missing pages, links, and heading anchors fail the strict
build. The hook in [`../../.github/scripts/docs_site.py`](../../.github/scripts/docs_site.py) preserves GitHub-style
heading anchors for unique headings and turns links to repository files outside `docs/` into GitHub links while
building. Repeated headings use Python-Markdown suffixes such as `_1` instead of GitHub's `-1`. Relative links between
documentation pages keep pointing within the site. Link examples in code blocks are left intact, and the source files
retain the relative paths the repository's documentation checks validate.

### Site navigation

`nav:` in [`../../mkdocs.yml`](../../mkdocs.yml) groups the pages by what a reader came to do:
**Contracts**, **Operate** (quick start, settings, operations, snapshot capability check, security),
**How it works** (architecture, the state machine, and the agents), **Observability**, **Releases**, and **Developers**,
beside the homepage the site name links to. [`../README.md`](../README.md) lists every page under the same grouping for
readers browsing on GitHub. A page's URL follows its path under `docs/`, not its place in `nav:`, so moving a page
between groups changes no address. The templates in [`../../.github/docs-theme/`](../../.github/docs-theme/) render that
list over the bundled `mkdocs` theme:

- The top bar names each top-level entry once, as a plain link rather than a dropdown. A section links to its first
  page, which makes that page the section's landing page, so an area's overview goes first. The current section is
  underlined, as are top-bar section links on hover and keyboard focus. Every top-bar link and the theme toggle show a
  white outline on keyboard focus. Search, buttons to ask ChatGPT or Claude about the project, a link to the repository,
  and the light / dark / auto theme menu sit on the right. The AI buttons open a new tab with a prompt pointing to the
  documentation homepage from `site_url`. The documentation homepage offers each AI button once, only in the top bar;
  `tests/repository/test_docs_output.py` checks this in the built site. Below a viewport width of 1200px, the top bar
  collapses into a menu so both AI buttons fit.
- The sidebar lists the pages of the current page's top-level section above that page's own headings. A subsection
  there is a link to its first page, and opens onto its own pages only while it holds the current one.
- Previous and next links sit under the page, where the theme's `n` and `p` keyboard shortcuts find them.

`tests/repository/test_docs_navigation.py` builds a sample site through the templates to check the navigation rules.
Styling is not tested. The test needs the `docs` group but not `DOCS_SITE_DIR`, and the **Documentation** workflow
runs it beside the two checks above.

### Page descriptions

A page summarizes itself for search results and link previews with `description` front matter, a YAML block that opens
the Markdown file, before its title:

```markdown
---
description: How the orchestrator is checked, launched, supervised, and reconfigured.
---
# Operations
```

Write the description as one or two sentences of plain text, about 160 characters at most so a search result can show
it whole. Markdown in it is not rendered, and HTML is shown as text. Quote the value when it contains a colon followed
by a space or a space followed by `#`, or starts with a YAML indicator such as `'`, `"`, `&`, `*`, `[`, or `{`, so it
parses as one string. Front matter is held to the same 120-column line target as the rest of the page
([Continuous integration](#continuous-integration)), so a description longer than one line allows is written as a
`>-` folded block indented under the key, as every described page under `docs/` does; its lines join on single spaces
and need no quoting.

The template [`../../.github/docs-theme/main.html`](../../.github/docs-theme/main.html) overrides the bundled `mkdocs`
theme's `site_meta` block, and writes the value into the page's single `<meta name="description">` tag, HTML-escaped. On
the homepage the page's own description takes precedence over `site_description` in
[`../../mkdocs.yml`](../../mkdocs.yml), which remains the homepage's fallback; any other page without front matter emits
no description. The rest of that block is the theme's own, so every page keeps the canonical URL and the rest of the
head metadata the bundled theme gives it; a page without front matter has the bundled head plus the two verification
tags described in [GitHub Pages setup](#github-pages-setup) and the custom theme stylesheet, with the same search entry
as under that theme.
`tests/repository/test_docs_site.py` builds sample sites through the template to hold each of those rules, and checks
that `mkdocs.yml` names the template directory. GitHub's file view shows front matter as a table above the page.

`tests/repository/test_docs_output.py` holds the repository's own pages to those rules in the built site: the homepage
and each landing page it lists emit exactly the description their front matter gives, and no two of those descriptions
match. It reads the front matter without a YAML parser, so a page it lists writes its description as a plain or `>-`
folded value rather than a quoted one.

### GitHub Pages setup

In `chippingway/chipping-orchestrator`, configure these settings once:

1. Open **Settings → Pages**, and select **GitHub Actions** under **Build and deployment → Source**.
2. Create or open **Settings → Environments → github-pages**, and restrict deployment branches to `main`.
3. In the repository's **About** panel, open its settings and set **Website** to
   `https://chippingway.github.io/chipping-orchestrator/`.

The `extrahead` block in [`../../.github/docs-theme/main.html`](../../.github/docs-theme/main.html) adds the Google
Search Console `google-site-verification` and Bing Webmaster Tools `msvalidate.01` meta tags to every page, including
the 404 page; update their verification values when moving the site or changing the verification owner.

[`../../.github/workflows/docs.yml`](../../.github/workflows/docs.yml) builds and checks every pull request and the
pushes to `main` that change a documentation source, using the committed lockfile. The `pull_request` trigger carries
no path filter, so a pull request touching no documentation still reports the `build` check that branch protection
requires ([`../security.md#required-checks`](../security.md#required-checks)). Pull requests only build and validate.
A push to `main` runs the workflow when it changes a path its `push` filter lists — the published pages, the MkDocs
configuration and build hook, `.github/docs-theme/` for the site template, the workflow, the documentation tests, and
the dependency manifests — then uploads the generated site and deploys through the `github-pages` environment. The
deployment job alone has `pages: write` and `id-token: write` permissions; no personal access token is needed. The
**Documentation** workflow can also be run manually from **Actions**, selecting `main` to publish or another branch to
validate its build.

Documentation runs publishing `main` share a `pages` concurrency group: a newer run replaces a queued run so the
latest documentation wins, while `cancel-in-progress: false` lets an active deployment finish. CI gives every `main`
run its own group to preserve each merged commit's test record ([Continuous integration](#continuous-integration)).
Pull-request documentation runs share a group per ref and cancel in progress when superseded.

Each run builds the site once and checks that `site/` output before any upload, so the pages a `main` run publishes are
the pages its checks read. Only the generated `site/` artifact is uploaded. Python source links, agent instructions, and
configuration examples lead back to the repository; the site does not publish the checkout or notes under `plans/`.

## Run modes

### Launch commands

Use the command installed by pipx:

- `chipping-orchestrator run` — continuous polling.
- `chipping-orchestrator run --once` — one real polling tick, including label setup and possible agent launches.
- `chipping-orchestrator run --cleanup-terminal-artifacts` — reclaim the worktrees and branches of finished issues, then
  exit. Polls no issue, ensures no labels, and writes **no workflow state** — no label, no pinned state, no comment.
  It does delete refs, which is what it is for: the orchestrator-owned branches it proved reclaimable go from the
  local clone *and* from the remote, after the fail-closed gates cleared each one. It connects read-only clients and
  asks each repository only about the issues and pull requests its artifacts name.

  Safe to run on the same host as the polling process because it refuses to run *beside* it: every polling run holds
  a shared `flock` claim on `WORKTREES_DIR/.artifact-maintenance.lock` for its whole life, this mode needs that claim
  exclusively, and a refusal defers the whole pass and exits 0 (a deferral is what the mode was asked for, not a
  failure a timer unit should report). Two of these runs exclude each other the same way, and the daemon's own
  recurring pass takes the same claim — from inside its own scheduler barrier, so it only gives its presence up
  once it has stopped admitting and drained, and takes it back before admitting again. A second daemon on the host
  therefore cannot be submitting work while either of them deletes. A polling process that starts while a pass is
  running waits for it (no deadline, because polling through a teardown is never safe — though only for a lock
  something is holding: one that does not work at all is reported instead, and the pass simply does not act); a
  pass gives the host back
  at a candidate boundary once it has held it for 120s, with whatever it did not reach owed to the next pass.
  Point a nightly service
  timer at it for hosts whose orchestrator is not always up; a host running the daemon continuously already gets a
  pass between polling passes — every `TERMINAL_ARTIFACT_CLEANUP_INTERVAL_SECONDS`, or inside
  `TERMINAL_ARTIFACT_CLEANUP_WINDOW` where one is set ([When it runs](#when-it-runs)) — and the timer will simply
  defer.
- `chipping-orchestrator run --log-level DEBUG` — verbose logs.

The polling flags belong to `run`: given before any command, as in `chipping-orchestrator --once`, they are a usage
error (exit status 2) naming the `run` form that means them. The bare `chipping-orchestrator` prints the help listing
every command and exits 0, as `--help` does, and `chipping-orchestrator --version` prints the installed version. All
three answer before any configuration is read, so they work on a host with no `.env` or an invalid one.

Source-checkout module launches and the restart wrapper are for developers; see the
[developer guide](../development.md#direct-launch-commands).

On first start the orchestrator creates the workflow labels and the `backlog` / `paused` /
`workflow:community_contribution` control labels on the repo, then begins polling open issues every `POLL_INTERVAL`
seconds. It creates only the labels a repo lacks: on a repo it drove before the labels were namespaced, each
namespaced label is created beside its pre-namespace one, which stays defined and stays on every issue carrying it as
a repository label that routes nothing ([obsolete bare labels](../state-machine.md#obsolete-bare-labels)). A label the
repo already has keeps its color and description, so when an upgrade changes a label's default description, edit
the existing label in the repo's label settings to match.

### Poetry migration for operators

Poetry applies to developer source checkouts. The
[source-tooling migration](../development.md#poetry-migration-for-source-checkouts) covers checkout environments,
verification commands, and development service units. Published-package users install and upgrade with pipx.

### Launcher dependency refresh

Dependency refresh by the source wrapper is [developer tooling](../development.md#launcher-dependency-refresh). Stop
all processes using a pipx environment before upgrading or reinstalling the package.

## Running more than one poller

The supported topology is **one host**. More than one polling process may run there against the same repositories —
a second daemon, or a `run --once` beside one — provided every one of them resolves the same `WORKTREES_DIR`, and
the in-process scheduler guards (a duplicate active issue, the caps, the family slot) still apply first inside each.
Left unset, `WORKTREES_DIR` follows the path of the first configured target — the first `REPOS` entry, or
`TARGET_REPO_ROOT` without `REPOS` ([default](../configuration.md#workspace-and-agent-identity)) — so pollers whose
lists start with different repositories can resolve different roots unless every one of them sets it explicitly.

The shared issue claims coordinate workflow work. Set the same `WORKTREES_DIR` in every poller's process or service
environment. Installed pollers under one account read the same `~/.config/chipping-orchestrator/.env`; use process
or service overrides for different `REPOS` lists and a distinct absolute `LOG_DIR` for each poller, including
each `run --once` beside it. Override any explicit `ANALYTICS_LOG_PATH` and `TRAJECTORY_LOG_PATH` with distinct absolute
paths per poller too; the default analytics path follows `LOG_DIR`. Runtime log rotation and analytics retention
rewrites do not coordinate across processes, so sharing these files can lose records even when issue claims are
separate. Stop every process using a shared pipx environment before upgrading it. Developer source wrappers also
need the isolation described under
[Development restart wrapper](../development.md#development-restart-wrapper).

- **One writer per issue.** Each dispatched issue is taken under a host-local writer claim: an exclusive `flock` on a
  file in `WORKTREES_DIR/.issue-writer-claims/`, named `repo-<id>-issue-<n>.lock` for the repository's numeric GitHub
  id — which no rename or transfer changes, unlike the configured slug or the `owner/name` a poller fetched at startup —
  and the issue number. A poller that finds the issue held by another skips it for that tick — no refetch, guard,
  recovery pass, close receipt, or handler, so no label, comment, or pinned write, no agent run, and no usage or
  evaluation record — and takes the issue up on a later tick once the holder is done. The pre-tick base refresh takes
  the same claim for each worktree it syncs, before it reads the issue, and holds it until that worktree's rebase,
  push, park, or crash recovery is done, so a refresh and a dispatch — or two pollers' refreshes — never write one
  issue at once; a refresh that finds the issue held skips that worktree for the tick with no read, rebase, push, or
  write, and syncs the rest. The terminal-artifact maintenance pass takes the same claim for each candidate before it
  reads the issue and holds it through the deletions, and keeps a candidate whose issue is held with nothing read or
  deleted. A close a refused poll read for the issue
  costs a pinned read, an issue read behind it, and a pinned read behind that, and is kept in its own memory and
  nowhere else: a reopen before then cannot take the reading away, and a later tick sweeps it under the claim. It is
  tied to the late cycle the record names only where the issue still reads closed behind that read and the record read
  behind the issue still names that cycle — a record that moved is read again behind another issue read, a few times
  at most, so a close of a cycle the holder restarted between the reads is tied to that cycle — or, where a retirement
  has just taken the cycle off the record, to the cycle the holder noted on the claim it is retiring, a note read as the
  claim is refused, so a holder letting go during those reads costs nothing — so a cycle the holder settled and an
  operator restarted in the meantime is left alone. One the poller cannot tie to a cycle ends one later only if the
  issue is closed again then. A close the record says ends no cycle is not kept. A poller granted the claim reads the
  issue again behind it before routing it, so it never resumes a stage another poller advanced the issue past since its
  poll, and a close its own poll read ends the cycle the record names only where it still reads closed, or where no
  other poller has held the issue since the poll began (see what a claim file holds, below). Different issues, and one
  issue number in two repositories, never contend. Inside one process the claim is exclusive between threads too,
  logged as `reason=held_here`, with one exception: the receipt a poll posts for a close it observed, and the notice
  a parent posts telling a consumer its snapshot is gone, are comments built to land beside that process's own worker,
  so they are let in alongside one. The skip is logged on `orchestrator.scheduler` as
  `writer claim skip repo=<owner/name> repo_id=<id> issue=#<n> reason=held_elsewhere`, where the name is only a label
  and the id is the key.
- **A parent writes a child under the child's claim.** A decomposed parent's handler writes its children too — the walk
  that relabels a `workflow:blocked` child `workflow:ready`, the seeds that give a child its parent link and ancestry,
  the finalize of a child whose pull request merged, and the notice that a reclaimed snapshot is gone — and each of
  those is made under that child's own claim, off what it reads behind it: the release walk and a merged child's
  finalize read each child again once claimed, and a seed adds to whatever record the child carries by then. A child
  another poller holds is left for a later pass, which parks nothing, and one that poller moved since the walk's scan is
  judged as it reads now: the release walk starts none of them, and the finalize counts it as it stands. An ordinary
  split creates the rest and leaves the held child's seed and its own finalize to the next tick's recovery. Only a late
  split's placement of a held child parks the parent, exactly as a seed that could not be written does. A child whose
  pinned record, read behind its claim, admission refuses is answered the same way: the seed, the recovery's repair,
  and the release write nothing to it and say why only in the log, and the split's summary, finalize, and release wait
  until a record admission takes is back on that child, after which the next tick continues on its own. So do a merged
  child's finalize, which leaves such a child neither finalized nor counted, and its snapshot notice, which stays owed.
  A snapshot's delete holds every recorded consumer's claim, alongside this process's own worker, from its last reading
  of them through the delete and its notices, so one held elsewhere or carrying a record admission refuses keeps the
  ref on the remote, and the owner's terminal with it, until a later pass finds every consumer admitted.
- **What the namespace assumes.** Every participating poller can read each repository's numeric id from GitHub, which is
  what makes two configured spellings of one repository, or a poller started before a rename and one started after it,
  meet on one key. They run as a user that can create and open files in that directory, and see it on a local filesystem
  whose `flock` is honored between them — a network filesystem that emulates `flock` per client coordinates nothing.
  They read one monotonic clock, as every process on a host does unless it runs in a time namespace of its own.
  Anything else that can write the directory can hold a claim, so keep it writable by the orchestrator's user alone.
- **Failures withhold.** A claim that cannot be worked — the namespace cannot be created or opened, or `flock` fails
  for any reason other than another holder — skips the issue as a held one is skipped, with a `reason=unusable`
  warning, rather than letting it be written uncoordinated. Repair the directory and the next tick proceeds.
- **What a claim file holds.** The lock, and a few lines from the last hold on it: a token the poller draws at startup,
  which is how a poller tells another's holds from its own; while a hold retires a late cycle, that cycle's id, which a
  refused poller reads; and the moment the hold let go, on the host's monotonic clock. Every acquisition empties the
  file before signing it, a moment after it takes the lock, and a refused poller reads a note only off a file its hold
  signed and has not stamped as released, so no note outlives a hold that stamped its release. A close a poller's poll
  read is tied to the record it holds next only where every other poller's hold it has found had let go before the
  poll began, so a poller restarted over the namespace its predecessor used is not held up by the tokens that
  predecessor stamped. A hold whose process was killed holding it — `SIGKILL`, an OOM kill, the forced exit past
  `SHUTDOWN_GRACE_SECONDS` — stamps nothing and counts as ending when the next holder finds it; its note, if it left
  one, is read until that holder empties the file, since it was the last hold to write the issue until then. The same
  holds for a hold whose release stamp could not be written. Each line is written whole or not at all: one a file-size
  limit or a full disk lets land only in part is taken back and logged as not written, and a line with no end, or a
  file nobody signed, is never read as a release time or a retiring cycle — only as a hold that ended when it is found.
  That includes an empty file, even the one an issue's first claim on the host creates, since another poller can have
  held and emptied it before that claim locked it. So a close a poll reads on an issue no poller on the host has
  claimed since its predecessor was killed holding it, or ever, and that is reopened before the poller claims it, ends
  no cycle by that reading. Pollers must all run a build that signs and stamps its claims: one that does not is a hold
  nobody sees, and a close read beside it can end a cycle that poller restarted.
- **An owed quota retirement.** Beside an issue's claim file, `repo-<id>-issue-<n>.quota-retirement` holds the
  quota retirement the host owes the issue until the pinned comment takes it. Every Antigravity developer launch arms
  it first, under the claim, as `{"armed": "<id>", "launch": "<token>"}` (`null` for a fresh spawn), and is refused,
  uncharged, with a warning where the host will not take that write — a namespace that takes no new entry with no
  record standing, or a record that takes no write. The attempt's return settles it as `{}` where no quota stopped
  it; a quota stop resolves it to `{"session_id": "<id>"}` — the conversation the failure names, or the launched one
  where it names none — which every poller on the host lands ahead of the issue's next resume plan and before each
  developer launch, refusing the launch until it lands. Once landed it is settled as `{}`, written in place and never
  removed, and every launch waits while it cannot be, so a landed record is never landed again over a conversation
  pinned after it. A resolution the record would not take is held in that poller's memory and written again at each
  check, only for as long as the record still shows the arming it resolves, or nothing: once another poller or an
  operator has resolved or settled it, the memory is dropped. Every write is in place, so a namespace that takes no
  new entry still works once the record stands, and none counts until it is flushed to disk with the directory
  entries that reach it — the record's directory and the namespace's — so a host crash keeps the state every launch
  since rested on; a write the disk will not flush fails like any other, and an arming it refused is taken back
  before its launch is refused. A record that names no retirement a poller can land holds every
  developer launch on the issue, logging an error each time, until an operator acts: one that will not read — torn
  by a crash or a full disk, or blocked by something else standing at its name — or an arming nothing resolved, which
  is what a poller killed mid-run, an exception out of the runner, a settle the record refused, or a resolution it
  refused before a restart leave behind. Such an arming says a launch went out and not which conversation, if any, a
  quota stopped: a fresh spawn's id is unknown until it returns. It holds only the launches after it, each refused
  uncharged: a run no quota stopped whose settle the record refused still goes on to its disposition, and its commit
  publishes. The operator writes the retirement it owes as
  `{"session_id": "<id>"}` (`null` where none can be named) or settles it as `{}`; a tick whose resume was planned
  over such a record launches nothing even where it is written again or settled before the launch. Settling the
  record by hand drops the obligation, and the next run may resume the conversation the quota stopped; deleting it
  does too, except that a poller still holding the resolution in memory writes it again.
- **Release.** A claim ends when the dispatch or base-refresh route that took it ends, however it ends, and the kernel
  drops it when a process dies, so a crashed poller leaves nothing held; its descriptor is closed with it and is not
  inherited by an agent the holder spawns. The files stay: never delete the directory or a file in it while any poller
  runs, since a recreated file is a new inode another process can lock beside a holder of the old one. The claim files
  are small, one per issue key ever claimed, and safe to remove once every poller has stopped; a `.quota-retirement`
  record beside one is not, unless it reads `{}` — removing one that is armed or owes a retirement drops that
  obligation, as [An owed quota retirement](#running-more-than-one-poller) describes.
- **Not covered.** Pollers on different hosts, or on one host with different `WORKTREES_DIR` values, are not coordinated
  at all and are not supported against the same repository. A repository moved to a root of another path takes its
  records along, as [moving a repository between roots](#moving-a-repository-between-roots) describes. And the claim is
  separate from the artifact presence on `WORKTREES_DIR/.artifact-maintenance.lock`: beside that lock, a maintenance
  pass needs an issue's writer claim to classify its artifacts or tear them down, and
  holding either says nothing about the other.

## Moving a repository between roots

A repository's worktree root holds what its pollers resume from on the host: the issues' worktrees, each decomposer
checkout a run kept for inspection, and the [host records](#running-more-than-one-poller) in `.issue-writer-claims/`.
The root changes when a repository moves between a host poller and an
[agent container](#running-the-agent-container-as-a-service), in either direction, between two deployments, or when a
host poller's `WORKTREES_DIR` takes another path. On every such change the repository's records and checkouts move with
it, and, where the poller taking it runs its agents in another home, so do the conversations its open issues resume. A
root that keeps its path, such as a host root a deployment mounts where it was, is the same root, and nothing in it
moves. These procedures run on the host with Git, GNU tar, util-linux's `flock`, `jq`, and, for Codex conversations,
Python 3, which the agent image has too, beside the usual shell tools; the conversation copies also run the agent image
in one-off containers over the [home volume](#the-home-volume), never the service, and none of them starts a poller.

### Before a move

- **Every poller over either root stopped.** [Stop and hold](#stop-and-hold-every-poller) every poller that runs over
  the root the repository leaves or the one it moves to, a host poller that keeps polling other repositories under one
  of them included: a host daemon, a [`run.sh`](../development.md#development-restart-wrapper) wrapper, a `run --once`,
  and a deployment's container, with `docker compose stop`. Keep each supervisor disabled so nothing relaunches it.
  Pollers over different roots share no writer claim, so nothing coordinates them while the files move. The record
  transfer refuses while a process holds either root's artifact lock, or one of the repository's records, such as an
  issue's writer claim, but that is a further guard, not proof that no poller runs: a poller holds the artifact lock
  where it can open and lock the file, and polls without it where it cannot, and holds a claim only while it writes.
- **No pending developer completion.** A developer run that has returned, but whose report the orchestrator has not
  handed on yet, stays in the issue's pinned record as a `developer_completion` whose `stage` is `pending`. Its recovery
  launches no developer and resumes no conversation: it rebuilds the run's result from the capture, settles the session
  the capture names, and hands the report on. It admits the capture only while the issue's checkout stands at exactly
  the path its `worktree` records, which `git worktree repair` does not change, and the conversation in its `session`,
  which `dev_session_id` may not name yet, is the one later resumes continue. Where one is pending, let the old poller
  run until its recovery settles it; only where every path stays as it was may the move go ahead, with the capture's
  `session` among the conversations it copies. Never move a worktree root under a pending capture, and never edit or
  clear the record to get a move through.
- **The audit log a rebase finish asks.** A base rewrite whose finish a lost tick left to retry keeps
  `pending_auto_base_rebase_…` fields in the issue's pinned record, and wherever an audit log is configured, its retry
  files the `base_rebased` event again unless the log at `EVENT_LOG_PATH`, or a rotated copy beside it, already carries
  it ([C-12](../contracts.md#c-12-observation-and-the-audit-recovery-exception), [`EVENT_LOG_PATH`](observability.md)).
  Where the new poller's `EVENT_LOG_PATH` is set and is not the file the old one wrote, settle those first: let the old
  poller run while any open issue's record holds such a field. Where the old poller wrote a log, copying it does
  instead: with both pollers stopped, copy the old log and every rotated copy beside it into the new log's directory,
  each named the new log's name, a dot, and a tag of your own, keeping a compressed copy's suffix, such as
  `events.jsonl.host` and `events.jsonl.host-2.gz`, and keep them there while a copied finish could still retry. Two
  pollers without an audit log need neither.
- **An explicit root.** A host poller whose settings leave `WORKTREES_DIR` unset takes its root from its first `REPOS`
  entry, `wt-orchestrator` beside that clone as spelled there, as
  [the default](../configuration.md#workspace-and-agent-identity) describes, so an edit that takes that entry out, or
  puts another ahead of it, can move the root of every repository the poller keeps. Set `WORKTREES_DIR` to the root it
  runs under before editing its `REPOS`, or move each of their records and checkouts too.
- **Nothing discarded.** Never remove a worktree with uncommitted work, reset or clean one, prune a clone's worktrees,
  delete a host record, or clear a session pin to get a move or a start through. Each refusal below names what to
  settle, and a conversation a home no longer holds comes back from a [backup of it](#back-up-and-restore-the-home).

Then move it in this order, in either direction:

1. With the old poller still running, read each open issue's pinned record, and wait while any holds a pending
   `developer_completion`, or, where the audit log is to be settled rather than copied, a `pending_auto_base_rebase_…`
   field, as above.
2. Stop and hold every poller over either root, while no agent runs where the work allows waiting. Where one was stopped
   mid-run, [save its work](#saving-an-interrupted-agents-work) before any poller starts again, the old one included.
   Read the pinned records again, and where a run captured a completion meanwhile, start the old poller again and begin
   over.
3. [Move the host records](#moving-the-host-records), and list the new root's `.issue-writer-claims/` to confirm it
   holds them.
4. [Move the issue worktrees and decomposer checkouts](#moving-an-issues-worktree-to-another-root).
5. Where the new poller runs its agents in another home, [copy the conversations](#moving-conversation-histories) the
   repository's open issues name, and compare both homes.
6. Where the audit log was not settled, copy it, as above.
7. Hand the configuration over: take the repository out of the `REPOS` of every poller over the root it leaves, and list
   it in the one poller that takes it over the new root, wherever each sets `REPOS`, in its settings file, a process or
   service override, or its launch command. Then, before starting any poller, read what each resolves, as
   [the inventory](#take-an-inventory) does, from every one of those sources, and confirm that exactly one poller lists
   the repository, the one over the new root, and that every poller resolves the `WORKTREES_DIR` it is meant to run
   under. Pollers over different roots share no writer claim
   ([C-05](../contracts.md#c-05-writer-claims-and-artifact-maintenance)), so one over the old root that still lists the
   repository would write its issues beside the new one, unexcluded.
8. Only then start the poller that takes the repository, over the new root, and the others the second step stopped,
   leaving stopped, with its supervisor disabled, a host poller whose `REPOS` the move emptied: started from a source
   checkout with no `REPOS`, it [falls back](../configuration.md#developer-fallback-and-target-checks) to that
   checkout's own repository.

### Saving an interrupted agent's work

An agent stopped mid-run, by a poller's stop, a container's, or a crash, can leave its work uncommitted. An
`implementing` run stopped before its first commit, on an issue with no pull request yet, leaves its changes in the
issue's worktree, and when the next start launches the developer again, it removes that checkout, changes and all, and
makes a fresh one at the base. Wherever one was stopped, before any poller starts over that root again, check each of
the repository's issue worktrees and decomposer checkouts with the block below, `checkout` naming it, and save each it
does not find free of work, as below, to a directory outside every worktree root and every mount, keeping the save until
the issue's work is past it. It finds a checkout free of work only where git reads the checkout itself, not a directory
a `core.worktree` setting names, `status` prints nothing, not an ignored file, since the next run's removal takes those
too, nor a file named like a tracked one but for case, which a `core.ignoreCase` setting would hide, nor a changed
executable bit, which a `core.fileMode` setting would hide, nor a warning, such as of a directory it cannot open, whose
files it never looked at, and every tracked file holds what the commit does, compared by content in an index of the
check's own, never by the times and sizes the checkout's index keeps, which an edit keeping a file's size and times, or
a `core.trustctime` or `core.checkStat` setting, can leave matching, and byte for byte, with no clean filter or
line-ending conversion between them, through which a file holding other bytes could match the commit, and the index tags
every entry `H`, none an edit `git update-index --assume-unchanged` or `--skip-worktree` hides from `status`, and holds
no submodule, mode `160000`, whose own work `status` may not show, and the checkout's git directory keeps no submodule's
repository in `modules/`, as one unstaged or deinitialized leaves it, which the checkout's removal deletes with whatever
it stages, and no directory in the checkout holds a `.git` of its own, a repository `status` never looks into, whose
index the removal deletes too, nor a directory `find` cannot look through for one. On a filesystem that keeps no
executable bits, where git sets `core.fileMode` false itself, a file's mode can differ from the one git recorded though
nothing changed it, and the check then finds work and the restore below refuses: carry the work over by hand there. So
too where the repository's attributes or settings check files out other than the commit stores them, through a smudge
filter or a line-ending conversion: each file they change counts as work. Where git cannot read the checkout, or reads
another directory for its files, the block fails, naming no verdict: inspect and save that one by hand. A save fails on
a directory it cannot read too, so carry the work of one `status` warned of over by hand.

```sh
checkout=/srv/chipping-orchestrator/projects/wt-orchestrator/acme__api/issue-1
if [ -z "$checkout" ] || ! top=$(git -C "$checkout" rev-parse --show-toplevel) ||
  [ "$top" != "$(cd -- "$checkout" && pwd -P)" ] ||
  ! changed=$(git -C "$checkout" -c core.ignoreCase=false -c core.fileMode=true \
    status --porcelain=v1 --untracked-files=all --ignored 2>&1) ||
  ! tags=$(git -C "$checkout" ls-files -s -v) || ! private=$(git -C "$checkout" rev-parse --absolute-git-dir); then
  echo "git does not read $checkout itself; inspect and save it by hand" >&2
  false
elif [ -z "$changed" ] && [ ! -e "$private/modules" ] && [ ! -h "$private/modules" ] &&
  nested=$(find "$checkout" -mindepth 1 -path "$checkout/.git" -prune -o -name .git -print -quit 2>&1) &&
  [ -z "$nested" ] && printf '%s\n' "$tags" | awk '/^([^H]|H 160000 )/ { found = 1 } END { exit found }' &&
  (fresh=$(mktemp -d) || exit; GIT_INDEX_FILE=$fresh/index git -C "$checkout" read-tree HEAD &&
    GIT_INDEX_FILE=$fresh/index git -C "$checkout" -c core.fileMode=true update-index --refresh >&2
    same=$?; rm -rf -- "$fresh"; exit "$same") && tree=$(git -C "$checkout" ls-tree -r HEAD) &&
  stored=$(printf '%s\n' "$tree" | awk -F '\t' '/^100/ { split($1, field, " "); print field[3] }') &&
  raw=$(printf '%s\n' "$tree" | awk -F '\t' '/^100/ { print $2 }' |
    git -C "$checkout" hash-object --no-filters --stdin-paths) && [ "$raw" = "$stored" ]; then
  echo "$checkout holds no work to save"
else
  echo "$checkout holds work; save it"
fi
```

A worktree's index, which holds what is staged, lives in its clone's git directory, not in the checkout, so a copy of
the checkout keeps the working versions alone. Save the staged ones beside it, as a patch against the commit the
checkout stands at, with the paths `git add -N` marks as intended to add, which that patch shows as empty new files,
listed beside it, and check the save before going on: `diff` prints nothing for a faithful copy, the patch, applied in
an index of the check's own with the listed paths marked again, has to give back exactly what the checkout stages and
what its next commit would record. A path intended to add whose file is gone, which `git add -N` cannot mark again,
fails the save, whether or not the commit holds it: carry it over by hand. The save refuses, copying nothing, where git
does not read the checkout itself, and where the checkout holds a submodule, or its git directory keeps a submodule's
repository in `modules/`, as one added and then unstaged leaves it: a submodule's index, what it stages, and its commits
live in the clone's git directory, under the checkout's registration, which the checkout's removal deletes, so a copy of
the checkout keeps none of them. Save that work by hand before any poller starts, the submodule's commits pushed or
bundled and what it stages and changes in patches of its own. Each step runs only after the one before it succeeded, so
a save directory that cannot be made copies nothing, and the block fails. The check leaves the checkout as it was, and
the work is saved only where it ends naming the save:

```sh
checkout=/srv/chipping-orchestrator/projects/wt-orchestrator/acme__api/issue-1
saved=/srv/chipping-orchestrator/interrupted
index=
if [ -z "$checkout" ] || [ -z "$saved" ] || ! top=$(git -C "$checkout" rev-parse --show-toplevel) ||
  [ "$top" != "$(cd -- "$checkout" && pwd -P)" ] || ! listed=$(git -C "$checkout" ls-files -s) ||
  ! private=$(git -C "$checkout" rev-parse --absolute-git-dir); then
  echo "git does not read $checkout itself; save it by hand" >&2
  false
elif [ -e "$private/modules" ] || [ -h "$private/modules" ] ||
  ! printf '%s\n' "$listed" | awk '/^160000 / { found = 1 } END { exit found }'; then
  echo "$checkout holds a submodule, or its git directory keeps one, which its removal deletes; save it by hand" >&2
  false
else
  mkdir -p -- "$saved" &&
    kept=$(mktemp -d "$saved/$(basename -- "$(dirname -- "$checkout")")-$(basename -- "$checkout").XXXXXX") &&
    index=$(mktemp -d) &&
    cp -a -- "$checkout/." "$kept/" &&
    git -C "$checkout" rev-parse HEAD > "$kept.head" &&
    git -C "$checkout" diff-index --cached --binary -p HEAD > "$kept.staged.patch" &&
    git -C "$checkout" diff-files --name-only -z --diff-filter=A > "$kept.intent" &&
    diff -r --no-dereference -- "$checkout" "$kept" &&
    GIT_INDEX_FILE=$index/index git -C "$checkout" read-tree HEAD &&
    { [ ! -s "$kept.staged.patch" ] ||
      GIT_INDEX_FILE=$index/index git -C "$checkout" apply --cached --whitespace=nowarn -- "$kept.staged.patch"; } &&
    { [ ! -s "$kept.intent" ] ||
      { xargs -0 env GIT_INDEX_FILE="$index/index" git -C "$checkout" update-index --force-remove -- < "$kept.intent" &&
        xargs -0 env GIT_INDEX_FILE="$index/index" git -C "$checkout" add -f -N -- < "$kept.intent"; }; } &&
    GIT_INDEX_FILE=$index/index git -C "$checkout" diff-index --cached --binary -p HEAD > "$index/rebuilt" &&
    git -C "$checkout" diff-index --cached --binary -p HEAD | cmp -- - "$index/rebuilt" &&
    GIT_INDEX_FILE=$index/index git -C "$checkout" diff-index --cached --binary -p --ita-invisible-in-index HEAD \
      > "$index/committed" &&
    git -C "$checkout" diff-index --cached --binary -p --ita-invisible-in-index HEAD | cmp -- - "$index/committed" &&
    echo "saved $checkout in $kept, what it stages in $kept.staged.patch and $kept.intent"
fi
saving=$?
[ -z "$index" ] || rm -rf -- "$index"
[ "$saving" -eq 0 ]
```

To put the work back, with `kept` naming the save, once no agent runs in the issue's checkout, the checkout has to stand
at the commit the `.head` file names and hold nothing but that commit, no change, untracked file, or ignored file, as a
checkout the next developer run made afresh does, no index entry git was told not to compare with its file, which
`status` would not show, and no submodule, whose own work `status` may not show either, and no repository nested in it,
whose `.git` `status` never looks into and the restore would delete with the rest, nor a directory `find` cannot look
through for one, with git comparing names exactly, whatever `core.ignoreCase` says, executable bits, whatever
`core.fileMode` says, and every tracked file holding what the commit does, compared by content and byte for byte as
above, so a checkout whose files a smudge filter or line-ending conversion changes is refused too, and `status`
has to warn of nothing it could not look at, such as a directory it cannot open; and git has to take the checkout itself
for the files it compares, not a directory a `core.worktree` setting names, and the clone has to register the checkout
where it stands, as `git worktree list` shows, a checkout added again at another root, or beside a clone moved and
repaired with `git worktree repair`, included. Otherwise the restore refuses, before it changes anything, and the work
is carried over by hand. The restore then replaces every file of the checkout but its `.git` with the saved copy, so a
file the saved work deleted stays deleted, applies the patch to its index, marks the listed paths as intended to add
again, and checks the result: `diff` has to find every file of the checkout but its own `.git` the saved copy's, and the
saved `.git` alone may differ, since it names the registration the checkout had where it was saved, and the index has to
stage exactly what the patch does, the same paths intended to add. An edit hidden from `status` in the saved checkout
comes back as an ordinary change. The work is back only where it ends naming the save:

```sh
if ! head=$(git -C "$checkout" rev-parse HEAD) ||
  ! held=$(git -C "$checkout" -c core.ignoreCase=false -c core.fileMode=true \
    status --porcelain=v1 --untracked-files=all --ignored 2>&1) ||
  ! tags=$(git -C "$checkout" ls-files -s -v) ||
  ! top=$(git -C "$checkout" rev-parse --show-toplevel); then
  echo "git cannot read $checkout; carry the work over by hand" >&2
  false
elif [ "$top" != "$(cd -- "$checkout" && pwd -P)" ]; then
  echo "git takes $top for the files of $checkout; carry the work over by hand" >&2
  false
elif ! git -C "$checkout" worktree list --porcelain | grep -Fx "worktree $top" > /dev/null; then
  echo "the clone does not register $checkout where it stands; run git worktree repair from the clone first" >&2
  false
elif [ "$head" != "$(cat -- "$kept.head")" ]; then
  echo "$checkout is not at the commit $kept.head names; carry the work over by hand" >&2
  false
elif [ -n "$held" ]; then
  echo "$checkout holds work of its own, or git could not look at all of it; carry the saved work over by hand" >&2
  false
elif ! printf '%s\n' "$tags" | awk '/^([^H]|H 160000 )/ { found = 1 } END { exit found }'; then
  echo "$checkout has a submodule, or index entries git does not compare; carry the saved work over by hand" >&2
  false
elif ! nested=$(find "$checkout" -mindepth 1 -path "$checkout/.git" -prune -o -name .git -print -quit 2>&1) ||
  [ -n "$nested" ]; then
  echo "$checkout holds a repository of its own, or find could not look through it: $nested; carry it over by hand" >&2
  false
elif ! (fresh=$(mktemp -d) || exit; GIT_INDEX_FILE=$fresh/index git -C "$checkout" read-tree HEAD &&
  GIT_INDEX_FILE=$fresh/index git -C "$checkout" -c core.fileMode=true update-index --refresh >&2
  same=$?; rm -rf -- "$fresh"; exit "$same") || ! tree=$(git -C "$checkout" ls-tree -r HEAD) ||
  ! stored=$(printf '%s\n' "$tree" | awk -F '\t' '/^100/ { split($1, field, " "); print field[3] }') ||
  ! raw=$(printf '%s\n' "$tree" | awk -F '\t' '/^100/ { print $2 }' |
    git -C "$checkout" hash-object --no-filters --stdin-paths) || [ "$raw" != "$stored" ]; then
  echo "$checkout differs from its commit by content, or git could not compare it; carry the work over by hand" >&2
  false
else
  find "$checkout" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf -- {} + &&
    tar -C "$kept" --exclude=./.git -cf - . | tar -C "$checkout" -xf - &&
    { [ ! -s "$kept.staged.patch" ] || git -C "$checkout" apply --cached --whitespace=nowarn -- "$kept.staged.patch"; } &&
    { [ ! -s "$kept.intent" ] || { xargs -0 git -C "$checkout" update-index --force-remove -- < "$kept.intent" &&
      xargs -0 git -C "$checkout" add -f -N -- < "$kept.intent"; }; } &&
    differs=$(LC_ALL=C diff -rq --no-dereference -- "$kept" "$checkout" 2>&1 || [ "$?" -eq 1 ]) &&
    ! printf '%s' "$differs" | grep -vFx -- "Files $kept/.git and $checkout/.git differ" >&2 &&
    git -C "$checkout" diff-index --cached --binary -p HEAD | cmp -- - "$kept.staged.patch" &&
    git -C "$checkout" diff-files --name-only -z --diff-filter=A | cmp -- - "$kept.intent" &&
    echo "restored $checkout from $kept"
fi
```

A restore that fails after it began replacing files leaves the save as it was, and the checkout holding no work the save
does not.

### Moving the host records

The writer claims and the [quota retirements](#running-more-than-one-poller) a repository owes are host records in its
worktree root's `.issue-writer-claims/`, named for its numeric GitHub id, `repo-<id>-issue-<n>.lock` and
`repo-<id>-issue-<n>.quota-retirement`. Move exactly that repository's records with
[`docker/deployment.sh`](../../docker/deployment.sh), which needs neither Docker nor a deployment's settings for this,
and only once every poller over either root has stopped. Look the id up, then move them:

```sh
curl -fsS -H "Authorization: Bearer $(cat ~/.config/acme/api/token)" https://api.github.com/repos/acme/api | jq .id
docker/deployment.sh transfer-records ~/git/wt-orchestrator /srv/chipping-orchestrator/projects/wt-orchestrator \
  123456789 ~/.local/state/chipping-orchestrator/record-backups
```

`transfer-records FROM TO REPOSITORY_ID BACKUP` copies both roots' records of the repository into a new
`host-records-repo-<id>-<time>.XXXXXX` directory under `BACKUP` first, `FROM`'s in its `from/`, `TO`'s in its `to/`, and
the two roots in its `roots` file, and syncs the filesystem holding it. It then leaves `TO` holding exactly the records
`FROM` held, contents and times kept, and `FROM` none of them, and prints how many it moved, quota retirements among
them, and how many older ones it removed. Records of other repositories, one whose id merely starts the same included,
stay where they are. Keep `BACKUP` outside both roots and every mount; the transfer refuses one inside either root.

**Which root is current.** The transfer takes `FROM`'s records for the current ones on the operator's word, since `FROM`
names the root the repository leaves: the root its last poller ran over. Establish that before naming it, from that
poller's own settings: the `WORKTREES_DIR` its settings file or its environment, such as a systemd drop-in or a
deployment's settings, gave it, or, where both leave it unset, `wt-orchestrator` beside its first `REPOS` entry's clone.
`git -C "$clone" worktree list` shows where the repository's issue worktrees, on its
`orchestrator/<owner>__<name>/issue-N` branches, stand; where they and the settings disagree, or the repository was
polled under both roots, stop and settle which poller ran last before moving anything. Where `FROM` holds some of the
repository's records, those already in `TO`, such as ones left from an earlier stint there, are backed up and then
replaced by `FROM`'s of the same name or removed, with no step by hand. A removed quota retirement that did not read
`{}` is named, since it owed a retirement the current records do not carry: read its copy in the backup's `to/`, and
write it back by hand only where the issue still owes it. One replaced by `FROM`'s of the same name is not named; its
copy is in the backup too. The modification times are a guard, not proof of which poller ran last: the transfer refuses
where the newest of `TO`'s records was modified in a later whole second than the newest of `FROM`'s, the two compared at
one-second precision, so a `TO` record newer within the same second passes and is replaced. A refusal over newer or
unmatched records says the roots are not what the transfer was told: check which root the repository's last poller ran
over, and settle them by hand rather than swapping the arguments to get past it.

**What it refuses.** The transfer refuses, leaving every record of both roots as it was, though the roots' locks, taken
before the refusals over journals and records, create `.artifact-maintenance.lock` in a root that has none:

- a `REPOSITORY_ID` that is not a positive number, a `FROM`, `TO`, or `BACKUP` that is not an absolute, normalized path
  of an existing directory, roots that overlap, and a `BACKUP` inside either root;
- while any process holds either root's lock, which a poller holds while it runs where it can open and lock it, polling
  without it where it cannot, so the lock only adds to stopping and holding every poller of both roots;
- while any process holds one of the repository's records in either root locked, as a poller holds an issue's writer
  claim while it writes the issue, artifact lock or not: moving it would take the claim from a live writer;
- while either root holds the journal of a transfer of the repository that did not finish, below, or anything but a
  regular file at the journal's name, which it refuses unread, since reading a FIFO there would wait while it holds both
  roots' locks;
- where `FROM` holds none of the repository's records while `TO` holds some, since nothing says those are stale, where
  `TO`'s newest was modified in a later whole second than `FROM`'s newest, as above, and where those times cannot be
  read;
- a root's `.artifact-maintenance.lock` that is a link or no regular file, before opening it, which would create the
  file a link names, another repository's record included;
- a namespace that is a link, or that this account cannot list and change, and a record that is a link or no regular
  file, or an entry named for the repository but as no claim or quota retirement, such as a claim kept aside as
  `repo-<id>-issue-<n>.lock.bak`, which would otherwise count as a current record, before it counts or compares any.

A repository with no records under the root it leaves, a new one included, needs no transfer where the root it moves to
holds none of its records either; the transfer says so and moves nothing. Where that root holds some, the orchestrator
would read them as current, and the transfer refuses, as above: once `FROM` and `TO` are confirmed, copy them out of
`.issue-writer-claims/` and remove them by hand, with every poller over that root stopped, before the repository polls
there.

**Its order, and what a failure leaves.** It writes its journal, `.transfer-repo-<id>`, naming both roots and the
backup, in both roots' namespaces, and syncs both, the namespaces, and `TO` itself, which holds the namespace's entry
where the transfer made it; a failure there, or of the backup's sync before it, stops it with nothing copied or removed.
It then copies and syncs each record, under a hidden `.<record>.transfer.XXXXXX` name it makes afresh and renames into
place, removes `TO`'s older records of the repository, syncs the namespace, and only then removes `FROM`'s: a failure
before that last removal leaves every one of `FROM`'s records in place, though `TO`'s older ones may already be gone,
their copies in the backup. Any failure from the journals' writing until their deletion leaves at least one of them in
place, and only its recovery, below, settles the roots. The journals are deleted before the last sync of both
namespaces, so a failure of that sync alone leaves the records moved and no journal: confirm with `cmp` that `TO` holds
exactly the backup's `from/` copies of the repository's records and `FROM` none of them, then run
`sync --file-system -- "$FROM/.issue-writer-claims" "$TO/.issue-writer-claims"` until it succeeds, and do not run the
transfer again, since with `FROM` empty it would refuse; only where `TO`'s records differ from those copies, restore
both roots from the backup and retry, as below.

**An interrupted transfer.** While its journal is in either root, every later transfer of the repository to or from that
root refuses, printing the journal: a retry would otherwise take a record it already moved for an older one and drop it,
and a transfer out of a partly emptied `FROM` would carry an incomplete set. With every poller over both roots the
journal names still stopped, recover one of two ways, never both. Files that compare equal are not yet durable, since
the sync of their namespace may be the very step that failed, and records copied back by hand are not durable either
until their contents reach the disk, so each step below that removes something waits until
`sync --file-system -- "$root/.issue-writer-claims"`, which flushes the whole filesystem holding the namespace, the
records' contents and its entries alike, has succeeded on each root it names:

- **Restore, then retry.** Make the records of the repository in the root the journal names as `from` exactly the
  backup's `from/` copies, and in its `to` exactly the backup's `to/` copies, removing any `.repo-<id>-….transfer.*`
  file the transfer left in `to`'s namespace, and sync both roots. Only once that succeeds, delete the journal from both
  roots, sync both roots again, and run the transfer again.
- **Finish by hand.** Confirm that `TO` holds exactly the backup's `from/` copies of the repository's records, with
  `cmp` for each, and sync `TO`. Only once that succeeds, remove the repository's records from `FROM` and sync `FROM`,
  and only once that succeeds, delete the journal from both roots and sync both. Do not run the transfer again: with
  `FROM` empty and `TO` holding them, it would refuse, and the records in `TO` are the current ones, not ones to remove
  by hand as above.

Keep the backup until the repository has polled under the new root and every quota retirement it named is settled.

### Moving an issue's worktree to another root

The poller looks for an issue's worktree at `WORKTREES_DIR/<owner>__<name>/issue-N` and its kept decomposer checkout at
`decompose-N` beside it, under the root it runs over. Git checks an issue's branch out in one worktree only, so a
checkout left under the old root keeps the new root from making one, and a decomposer checkout the poller does not find
is one it makes afresh, leaving the kept one's changes behind. With every poller over either root stopped, move each of
the repository's issue worktrees, and each decomposer checkout a run kept, to those paths under the root it moves to, in
either direction, keeping everything in it. Git and `cp` both put a checkout inside a directory already standing at the
path they are given, so each command below refuses, moving nothing, where anything stands at `$new`. The poller admits a
checkout only where its path resolves to exactly that place under the root's own resolved path, so each refuses too
where the repository's directory holding `$new` is a link, though the root itself may be one. Each ends naming the move
only once the clone registers the checkout at exactly that path, as git records it with its links resolved, and git, run
there, takes that directory for the checkout's files. Each refuses, moving nothing, a checkout whose settings set
`core.worktree`, which, naming the old directory, would keep git reading it after the move: find where the setting is
made with `git -C "$old" config --show-origin core.worktree`, and unset it there only where it names the checkout
itself, before moving it; otherwise move that checkout by hand. Where both roots are on one filesystem,
`git worktree move`, run from the clone, does it and updates the clone's registration:

```sh
clone=/srv/chipping-orchestrator/projects/api
old=$HOME/git/wt-orchestrator/acme__api/issue-1
new=/srv/chipping-orchestrator/projects/wt-orchestrator/acme__api/issue-1
if [ -e "$new" ] || [ -h "$new" ]; then
  echo "$new is already there; settle what stands there by hand first" >&2
  false
elif [ -h "$(dirname -- "$new")" ]; then
  echo "$(dirname -- "$new") is a link; the poller admits no checkout through it" >&2
  false
elif git -C "$old" config core.worktree > /dev/null; then
  echo "$old sets core.worktree, which would keep git reading the old path; settle it by hand first" >&2
  false
else
  mkdir -p -- "$(dirname -- "$new")" &&
    git -C "$clone" worktree move "$old" "$new" &&
    git -C "$clone" worktree list --porcelain | grep -Fx "worktree $(realpath -e -- "$new")" > /dev/null &&
    [ "$(git -C "$new" rev-parse --show-toplevel)" = "$(cd -- "$new" && pwd -P)" ] &&
    echo "moved $old to $new"
fi
```

`git worktree move` refuses to move one across filesystems, with `Invalid cross-device link`. Copy the checkout whole
instead, with its uncommitted, untracked, and ignored files, leave the original untouched, point the clone's
registration at the copy, and compare both before any poller starts:

```sh
if [ -e "$new" ] || [ -h "$new" ]; then
  echo "$new is already there; settle what stands there by hand first" >&2
  false
elif [ -h "$(dirname -- "$new")" ]; then
  echo "$(dirname -- "$new") is a link; the poller admits no checkout through it" >&2
  false
elif git -C "$old" config core.worktree > /dev/null; then
  echo "$old sets core.worktree, which would keep git reading the old path; settle it by hand first" >&2
  false
else
  status=$(mktemp) &&
    git -C "$old" status --porcelain=v1 --ignored > "$status" &&
    mkdir -p -- "$(dirname -- "$new")" &&
    cp -a -- "$old" "$new" &&
    git -C "$clone" worktree repair -- "$new" &&
    git -C "$clone" worktree list --porcelain | grep -Fx "worktree $(realpath -e -- "$new")" > /dev/null &&
    [ "$(git -C "$new" rev-parse --show-toplevel)" = "$(cd -- "$new" && pwd -P)" ] &&
    diff -r --no-dereference -- "$old" "$new" &&
    git -C "$new" status --porcelain=v1 --ignored | diff -- "$status" - &&
    echo "copied $old to $new"
fi
```

Both `diff`s print nothing for a faithful copy, and the copy is done only where the block ends naming it. Then move the
original out of both roots, to a directory beside its root on the same filesystem: its `.git` still names the
registration, which now names the copy. Keep it until the issue has run under the new root, then remove it. A clone that
moves, rather than its root, moves deliberately too, with `git worktree repair` run from the clone at its new path for
every worktree it registers, before any poller starts.

Claude Code files a conversation under the directory it ran in, and finds it only from there, so an issue whose worktree
moved loses the Claude Code conversation its record names, the file copied or not. Start no poller over an issue whose
record names a Claude Code conversation until that issue's worktree stands at the path the conversation ran in, such as
a deployment's root mounted at the host root's own path, or until a resume of it from the new path, in the new home, has
been confirmed.

### Moving conversation histories

An issue's pinned record names the conversations its agents resume, in `dev_session_id`, `decomposer_session_id`,
`question_session_id`, `discussion_session_id`, and `late_session_id`, and a pending `developer_completion`'s `session`;
a CLI resumes only a conversation its home keeps. Where the poller taking a repository runs its agents in another home,
the host's home or a deployment's [home volume](#the-home-volume), every conversation an open issue of the repository
names moves between the two with it, in either direction, one the old side resumed, and so extended, as much as one it
started, and nothing else. Select each by the name its CLI files it under, never by an id found anywhere in a file,
since one conversation can quote another's: Codex's `sessions/…/rollout-…-<id>.jsonl`, whose first line is the
`session_meta` of that id; Claude Code's `projects/<directory>/<id>.jsonl`, with the `<id>` directory beside it where
there is one, under the directory it names for the worktree the issue ran in; and Antigravity's `conversations/<id>.db`
with the files beside it that share its name, such as its write-ahead log. That Antigravity layout is what its 1.4.10
release was seen to keep, not a format it documents: before moving an Antigravity conversation, confirm on each side's
installed CLI that a conversation a pinned record names is filed there under that name, and move none until it is. Never
overwrite a newer copy on the other side, and move an Antigravity conversation's database and the files beside it as one
set, setting aside whole any copy of it there, newer or not: a write-ahead log left beside another copy of the database
replays its own, older turns over it.

These commands follow the default CLI homes alone, `~/.codex`, `~/.claude`, and `~/.gemini/antigravity-cli`, and say
nothing of a CLI whose home a poller's settings or environment move. The selection refuses in a home whose settings
file, `.config/chipping-orchestrator/.env`, sets `CODEX_HOME` or `CLAUDE_CONFIG_DIR`, and with it each copy out of that
home and the comparison, which selects in both; a copy into such a home still lands in the default directories, and a
setting given anywhere else, such as in a source checkout's `.env` or a poller's environment, is for you to find. Where
either side moves a CLI's home, map that CLI's directory on each side, copy its conversations between them by hand, and
confirm in the destination's directory that each is there with the source's contents before starting either poller.

Select the conversations by name in the old home, here the host's, with the ids the open issues' pinned records hold,
and look at the list. A Codex rollout counts only where its first line's `payload.id` is the id its file is named for;
one naming another fails the selection, naming the rollout and the session it names, in either direction and in the
comparison, so no copy carries it. The selection reads nothing else of that line: before copying, read the first line of
each rollout it lists with `head -n 1`, through a one-off container's shell for the volume, and copy none whose `type`
is not `session_meta`. The selection looks only in the CLI homes there are, and fails when a lookup fails, with what
`find` said, or when no home holds a conversation by an id, naming it, removing the list either way, so nothing is
copied until every conversation a pinned record names is found. A Claude Code conversation is found by its transcript,
`<id>.jsonl`; the directory beside it named for the id, holding its subagents' transcripts and tool output, moves with
it but does not stand in for it. An Antigravity conversation is found by its database, `<id>.db`, and the files beside
it that start with that name, such as its write-ahead log, move with it, but never stand in for it. Each of these, a
Codex rollout too, counts only as a file, or a link leading to one: a directory by its name, or a link leading nowhere,
does not. Each copy carries the file a link leads to in the link's place, with that file's modification time rather than
the link's, so a link made after the older file it leads to cannot pass for a newer copy.

```sh
ids='019a2b3c-first-id 7d4e5f60-second-id'
selection='unnamed=0
if [ -f .config/chipping-orchestrator/.env ] &&
  grep -Eq "^[[:space:]]*(CODEX_HOME|CLAUDE_CONFIG_DIR)[[:space:]]*=" .config/chipping-orchestrator/.env; then
  echo "the settings here set CODEX_HOME or CLAUDE_CONFIG_DIR, which this selection does not follow" >&2
  exit 1
fi
for id in '"$ids"'; do
  found=$(
    if [ -d .codex/sessions ]; then
      rollouts=$(find .codex/sessions -name "rollout-*-$id.jsonl") || exit
      printf "%s\n" "$rollouts" | while IFS= read -r rollout; do
        [ -f "$rollout" ] || continue
        named=$(python3 -I -c "import json, sys; print(json.loads(open(sys.argv[1], sys.argv[2]).readline())[sys.argv[3]][sys.argv[4]])" \
          "$rollout" rb payload id) || exit
        if [ "$named" != "$id" ]; then echo "$rollout names the session $named, not $id" >&2; exit 1; fi
        echo "$rollout"
      done || exit
    fi
    if [ -d .claude/projects ]; then
      transcripts=$(find .claude/projects -mindepth 2 -maxdepth 2 -name "$id.jsonl") || exit
      printf "%s\n" "$transcripts" | while IFS= read -r transcript; do
        [ -f "$transcript" ] || continue
        echo "$transcript"
        if [ -d "${transcript%.jsonl}" ]; then echo "${transcript%.jsonl}"; fi
      done
    fi
    if [ -d .gemini/antigravity-cli/conversations ]; then
      database=$(find .gemini/antigravity-cli/conversations -maxdepth 1 -name "$id.db") || exit
      if [ -f "$database" ]; then
        find .gemini/antigravity-cli/conversations -maxdepth 1 -name "$id.db*" || exit
      fi
    fi
  ) || exit
  if [ -n "$found" ]; then printf "%s\n" "$found"; else echo "no conversation is named $id" >&2; unnamed=1; fi
done
exit "$unnamed"'
list=$(mktemp)
if (cd "$HOME" && sh -c "$selection") > "$list"; then
  cat "$list"
else
  rm -f -- "$list"
  false
fi
```

Each copy hands its files to `receive`, run in the home they land in, with the Antigravity databases selected as its
arguments. It first moves every file that home holds of each of those conversations aside, whole, into a new
`.replaced-conversations.XXXXXX` directory there, naming each, so a database never lands beside another copy's
write-ahead log and the copy it displaces stays to compare. It copies every one of a conversation's files there, through
any link, before it removes any, so a log linked to another of its files is copied before that file goes, and the
displaced database and its log stay readable together; a file a link leads to outside the set stays where it was. A link
leading nowhere is not moved aside, so where the copy carries a file of its name, unpacking replaces the link with that
file, and nothing keeps the link. A directory of those databases it cannot list, whose files it could not find to move
aside, fails it before it moves or unpacks anything. Then GNU tar's `--keep-newer-files` unpacks the copy, leaving each
other file the home holds a newer copy of, a link there judged by the file it leads to, and unpacking through a link
there to a directory rather than replacing it, so a newer file behind a link stays where the home's CLI reads it:

```sh
receive='kept=
for database in "$@"; do
  [ ! -d "${database%/*}" ] || ls -A -- "${database%/*}" > /dev/null || exit
  for held in "$database"*; do
    [ -e "$held" ] || continue
    if [ -z "$kept" ]; then kept=$(mktemp -d .replaced-conversations.XXXXXX) || exit; fi
    mkdir -p -- "$kept/${held%/*}" && cp -pL -- "$held" "$kept/$held" || exit
  done
  for held in "$database"*; do
    [ -n "$kept" ] && [ -e "$kept/$held" ] || continue
    rm -- "$held" || exit
    echo "moved $held aside to $kept/$held" >&2
  done
done
tar --keep-newer-files --dereference --keep-directory-symlink -xf -'
```

Copy them into a home volume with the image's account, as its [backup](#back-up-and-restore-the-home) restores the
volume, setting `volume` and `image` to the volume and the image its containers run, in both directions. The copy
refuses where no list is left, or where `grep` fails to read the Antigravity databases it names from the list, so a
lookup that fails never hands `receive` an empty selection, archives every selected file before it unpacks any,
unpacking nothing where one cannot be read, and fails where archiving or unpacking fails:

```sh
volume=chipping-orchestrator-agent-home image=chipping-orchestrator:agent
if [ ! -s "$list" ]; then
  echo "no selection to copy: select the conversations and settle what the selection says first" >&2
  false
elif ! databases=$(grep '^\.gemini/.*\.db$' "$list" || [ "$?" -eq 1 ]); then
  echo "the Antigravity databases in $list could not be listed; nothing copied" >&2
  false
else
  archive=$(mktemp)
  tar -C "$HOME" --dereference -cf "$archive" --files-from="$list" &&
    docker run --rm --interactive --network none --entrypoint sh \
      --mount type=volume,source="$volume",target=/home/agent \
      "$image" -c "cd /home/agent || exit; $receive" receive $databases < "$archive"
  copied=$?
  rm -f -- "$archive"
  [ "$copied" -eq 0 ]
fi
```

Moving the other way, select them in the volume, with `ids`, `selection`, `volume`, and `image` set as above, and look
at the list the same way; a failed selection removes the list here too:

```sh
list=$(mktemp)
if docker run --rm --network none --entrypoint sh --mount type=volume,source="$volume",target=/home/agent \
  "$image" -c "cd /home/agent && $selection" > "$list"; then
  cat "$list"
else
  rm -f -- "$list"
  false
fi
```

Then copy them into the host's home, which refuses where no list is left or its databases cannot be read from it, and
archives, unpacks, and fails as the copy into the volume does:

```sh
if [ ! -s "$list" ]; then
  echo "no selection to copy: select the conversations and settle what the selection says first" >&2
  false
elif ! databases=$(grep '^\.gemini/.*\.db$' "$list" || [ "$?" -eq 1 ]); then
  echo "the Antigravity databases in $list could not be listed; nothing copied" >&2
  false
else
  archive=$(mktemp)
  docker run --rm --interactive --network none --entrypoint tar \
    --mount type=volume,source="$volume",target=/home/agent \
    "$image" -C /home/agent --dereference -cf - --files-from=- < "$list" > "$archive" &&
    (cd "$HOME" && sh -c "$receive" receive $databases) < "$archive"
  copied=$?
  rm -f -- "$archive"
  [ "$copied" -eq 0 ]
fi
```

After either copy, and before any poller starts, compare both homes, with `ids`, `selection`, `volume`, and `image` set
as above. This selects the conversations again on each side and compares every file each selection finds, byte for byte,
through any link to it, so a newer copy the home kept, a file missing from it, or a file beside a database that the
other side lacks shows as a difference, and it fails where either side's selection, or its hashing of a file, fails, a
link that leads to no file there included. The old side's poller ran last, so its copies are the latest: start no poller
until this prints that both homes hold the same conversations, which it says of the default CLI homes alone, and settle
a difference by hand, never by discarding either copy. A displaced copy stays in its `.replaced-conversations.*`
directory, in the home it was displaced from, until you remove it.

```sh
digest='found=$(sh -c "$1") || exit
sums=$(printf "%s\n" "$found" | while IFS= read -r each; do
  find -L "$each" \( -type f -o -type l \) -exec sha256sum -- {} + || exit
done) || exit
printf "%s\n" "$sums" | LC_ALL=C sort -k 2'
held=
if host=$(cd "$HOME" && sh -c "$digest" digest "$selection") &&
  held=$(docker run --rm --network none --entrypoint sh --mount type=volume,source="$volume",target=/home/agent \
    "$image" -c "cd /home/agent || exit; $digest" digest "$selection") &&
  [ "$host" = "$held" ]; then
  echo "both homes hold the same conversations"
else
  printf 'the home holds:\n%s\nthe volume holds:\n%s\n' "$host" "$held" >&2
  false
fi
```

### Check the preservation procedures

These checks under `tests/repository/` need neither Docker nor a provider; each runs on disposable paths:

- [`test_host_records_transfer.py`](../../tests/repository/test_host_records_transfer.py) moves a repository's host
  records between two roots and back with `deployment.sh transfer-records`, keeping other repositories' records,
  replacing the target's older claim and quota retirement named like the source's, whose older contents the backup
  keeps, and removing its other older ones, naming one that still owed a retirement, and has it refuse while a root's
  lock, or an issue's writer claim in either root, is held, where the target's newest record was modified in a later
  whole second than the source's newest, or those times cannot be read, or the source holds none while the target has
  some, on a namespace it cannot list, on a retry after an interrupted transfer, which succeeds once both roots are
  restored from the backup, and on a transfer from its partly emptied source to a third root, on a root's lock or
  journal that is a link, or a journal that is a FIFO, creating nothing it names, and on unusable arguments or entries,
  a backup whose directory cannot be resolved, a backup inside the old root given through a link to a directory whose
  name ends in a newline, and a claim kept aside under another suffix included, and stop with nothing removed where the
  backup or the new root itself cannot be synced. A link standing at a name a copy might use leads no copy into another
  repository's record. Without util-linux's `flock` it skips.
- [`test_conversation_selection.py`](../../tests/repository/test_conversation_selection.py) runs the conversation
  selection, both copies, and the comparison as written, on disposable homes and a stand-in for Docker: a home with one
  CLI's conversations alone lists them, a Claude Code conversation is found by its transcript and an Antigravity one by
  its database, never by the files beside them alone, nor by a directory or a link leading nowhere in their place or a
  Codex rollout's, and an id no home holds a conversation by, a Codex rollout whose first line names another session, in
  either direction, or a lookup that fails before one that succeeds, fails the selection and removes its list, so
  neither copy copies anything. A copy with a selected file it cannot read, in either direction, unpacks nothing and
  fails, one landing beside a newer copy of a file, in either direction, keeps that copy, which the comparison shows,
  and one into a home whose directory of Antigravity databases cannot be listed, or whose lookup of the selected
  databases in its list fails, in either direction, fails before it moves aside or unpacks anything. An Antigravity
  conversation with turns in its write-ahead log goes to the volume and back, keeps every turn, and passes the
  comparison, each copy moving aside the files the home it lands in held of it, a newer stale log included, and a log
  linked to another of the conversation's files that sorts before it, copied before that file goes, so the displaced
  database keeps its own turns too. The comparison fails on a file beside a database that only one home holds, on a
  conversation both homes lack, or hold unreadable, and where the volume's settings move Claude Code's home. A
  transcript linked, after it was last written, to an older file displaces no newer copy, nor does a copy replace an
  older link to a newer transcript, or a link to a directory holding a newer file, in either direction.
- [`test_interrupted_work_saving.py`](../../tests/repository/test_interrupted_work_saving.py) runs the save of an
  interrupted agent's uncommitted work, the check deciding which checkouts to save, and both worktree moves as written
  on a disposable worktree: the check tells a checkout holding work, an edit an assume-unchanged entry hides, an
  executable bit `core.fileMode` hides, an edit keeping a file's size and times, which git's cached times and sizes
  hide, bytes a clean filter would store as the commit does, a deinitialized submodule's repository in the git
  directory, a repository nested in a tracked directory, and a directory `status` cannot open included, from one made
  afresh, and fails, finding none free of work, where the checkout's own settings point git at another directory's
  files; the checkout force-removed and added again as the next developer run does, or added again under another root
  beside a clone moved and repaired, and the save put back, it stages and holds what it did, its deletions, the tree its
  next commit would record, and a path intended to add included, while a save its check cannot vouch for ends without
  naming it, a deleted path intended to add included, whether or not the commit tracks it, one whose directory cannot be
  made copies nothing, the save refuses, copying nothing, a checkout holding a submodule with work staged in it, staged
  itself or not, or one git does not read itself, and a restore over a checkout holding work of its own, a directory
  `status` cannot open, an executable bit `core.fileMode` hides, an edit keeping a file's size and times, bytes a clean
  filter would store as the commit does, and a repository nested in a tracked directory included, an edit an
  assume-unchanged or skip-worktree entry hides from `status`, in an index too large for one pipe's buffer under
  `pipefail` too, and a file named like a tracked one but for case, which `core.ignoreCase` hides, included, over one
  holding a submodule whose settings hide its untracked files, over one whose own settings point git at another
  directory's files, or over one its clone does not register where it stands, refuses, changing nothing, while one whose
  copy leaves a saved file out fails. Each move refuses a path something stands at, a repository directory under the
  root that is a link, or a checkout whose settings set `core.worktree`, then moves the checkout there once it is clear,
  the clone registering it there.

## Running under systemd (user service)

For persistent operation, run the installed package as a systemd **user** service, which `chipping-orchestrator init`
installs and enables, and `start`, `stop`, `restart`, `status`, and `remove` [manage](#operating) from then on. A
foreground process does not survive a reboot, a `tty` logout, or the user manager being torn down. `init` refuses to
run from a source checkout; source-checkout service configuration belongs to the
[developer guide](../development.md#development-restart-wrapper).

A detached `screen` / `tmux` session wrapped in a `Type=forking` unit looks similar but is the wrong shape: systemd ends
up supervising `screen`, not the orchestrator; `ExecStop` races the screen session's own lifecycle; logs split; and the
unit silently does nothing at boot unless linger is enabled. Keep `screen` / `tmux` for interactive debugging.

### Installing with `init`

Install the service as the user it runs as, from a shell whose `PATH` finds the agents:

```sh
chipping-orchestrator init
```

On a fresh host at a terminal, `init` first asks for the setup, as [onboarding](#onboarding-with-init) describes. Set
up by script instead, a fresh host takes a `set-token` per repository, `configure` for the first repository,
`add-repo` for each further one, and `init`, none of which prompts, and the files they write are the ones onboarding
writes for the same answers:

```sh
chipping-orchestrator set-token acme/api < "$HOME/acme-api-token.txt"
chipping-orchestrator set-token acme/web < "$HOME/acme-web-token.txt"
chipping-orchestrator configure --clone "$HOME/src/acme-api" --authors alice
chipping-orchestrator add-repo --clone "$HOME/src/acme-web"
chipping-orchestrator init
```

`init` loads no configuration itself. It exits 1 before it writes the unit, with its reason on stderr, when:

- it runs from a source checkout of the orchestrator, with the refusal `configure` gives one;
- `~/.config/systemd/user/orchestrator.service` exists, the hand-written unit releases up to v0.13.0 documented: a
  second service would poll beside it, so [move from it](#moving-from-the-hand-written-unit) first;
- the interpreter running `init`, or an entry of its `PATH`, holds a value the [unit](#unit-file) cannot carry;
- `systemctl --user` reaches no user manager, as under `su` or `sudo`: run `init` in an ssh or desktop login of the
  service user;
- `~/.config/chipping-orchestrator/.env` does not exist and standard input is not a terminal: the message names
  `set-token` and `configure`, which write the tokens and the file;
- onboarding is stopped or declined before its last answer, having written nothing, or a write after it fails;
- [`check`](#check-compatibility-and-start), GitHub calls included, finds a problem, printed as `check` prints it.

Otherwise it writes the unit, runs `systemctl --user daemon-reload` and
`systemctl --user enable chipping-orchestrator.service`, ensures [linger](#enabling), and prints the command that
starts the service. It never starts or restarts the service. A manager that refuses the reload or the enable exits 1
with the unit left written; run `init` again once that is repaired. Each `systemctl` and `loginctl` call is given 30
seconds and counts as failed past them.

Run `init` again whenever what the unit records changes: the interpreter's path, as when the package moves to another
environment, or the directories the agents are found in. It leaves `.env` and the token files exactly as they are and
rewrites only the unit, from the interpreter and `PATH` it runs with now. When the service is running, it says to
restart it, which `chipping-orchestrator restart` does; choose a [safe stopping point](#safe-restart-guidance).

### Onboarding with `init`

Where `~/.config/chipping-orchestrator/.env` does not exist and standard input is a terminal, `init` asks for the
setup before it checks or installs anything. Onboarding is the scripted setup asked for: one question per setting,
each answer held to the check `set-token`, `configure`, or `add-repo` holds it to, and the answers handed to the code
those commands run, in the same process. Run it as the service user from the top of the first clone; each default is
in brackets, and Enter takes it:

```text
$ cd ~/src/acme-api && chipping-orchestrator init
No configuration at /home/alice/.config/chipping-orchestrator/.env. Let's create it.
Nothing is written until the last question; Ctrl+C leaves everything as it is.

[1/6] Local clone of the repository to manage [/home/alice/src/acme-api]:
[2/6] GitHub repository (owner/name) [acme/api]:
[3/6] Branch pull requests target [main]:
[4/6] GitHub token for acme/api (input hidden):
      the token reaches acme/api (owner: alice)
[5/6] GitHub logins whose issues the orchestrator may act on [alice]:
[6/6] GitHub logins to mention when a human is needed [alice]:

Agents: implement=claude (found)  review=codex (found)  decompose=claude (found)
Keep these agents? [Y/n]:
Add another repository? [y/N]:

Write /home/alice/.config/acme/api/token and /home/alice/.config/chipping-orchestrator/.env? [Y/n]:
```

- **Clone** — the current directory where it is the top of a git checkout, and otherwise no default. The answer has to
  be the top of a clone or linked worktree, as for `configure --clone`.
- **Repository and branch** — read off the clone as `configure` reads them: the repository its GitHub remote names,
  and that remote's default branch, else the branch checked out. A repository the clone has no remote for is refused
  at this question, with the message `configure` would give after the last one.
- **Token** — not asked for where `~/.config/<owner>/<name>/token` exists: that file is kept as it is. Otherwise it is
  typed at a hidden prompt, which offers a non-empty exported `GITHUB_TOKEN` as its default, named but never shown, and
  proved with the read-only call `set-token` makes. It stays in memory until the last question. GitHub is asked whose
  token it is, too, which is the next question's default.
- **Authors and people to mention** — the token owner's login, then the authors answer. Where GitHub names no owner,
  the authors have no default, since they decide whose issues and comments the orchestrator trusts.
- **Agents** — the roles' defaults, `claude`, `codex`, and `claude`, each shown with whether it is on the `PATH` the
  service will run with: the absolute entries of the shell's, which [the unit](#unit-file) records. Keeping one that
  is not found is refused with the message `configure` gives it; answering `n` asks each role in turn, from
  `claude`, `codex`, and `agy`.
- **Another repository** — each `y` asks the clone, repository, branch, and token questions again, numbered `[1/4]` to
  `[4/4]`. The clone has no default, and a repository already given is refused, compared without regard to case.

A refused answer is printed beneath its question in the words the setup commands print for it, without an option name
in front, and the question is asked again. Nothing is written until the last question, which names every file the
answers write, is answered yes: Ctrl+C or the end of input at any question, a terminal that cannot hide the token, and
`n` to the last question each exit 1 with no `.env`, token, unit, or directory written. After it, onboarding saves
each token it was given as `set-token` does, writes `.env` as `configure` does for the first repository, and adds
each further one as `add-repo` does, then `init` carries on with the full check and the unit. A write that fails there
exits 1, keeping what the lines above it report written; since `.env` is what `init` looks for, a run that stopped
before writing it onboards again, keeping each token already stored.

Without a terminal -- a pipe, a redirect, an `ssh` command without `-t` -- `init` never prompts. Once `.env` exists it
never onboards either: run again, it rewrites only the unit, and [`add-repo`](#install-and-configure) adds a
repository after that.

### Unit file

`init` writes `~/.config/systemd/user/chipping-orchestrator.service` whole, replacing any unit at that path. For alice,
with pipx's default home, it reads:

```ini
# Written by chipping-orchestrator init, which rewrites this file each time it
# runs; keep a local change in a drop-in: systemctl --user edit chipping-orchestrator.service
[Unit]
Description=chipping-orchestrator
StartLimitIntervalSec=0

[Service]
Type=simple
WorkingDirectory=%h
ExecStart="/home/alice/.local/share/pipx/venvs/chipping-orchestrator/bin/python" -m orchestrator run
Environment="PATH=/home/alice/.local/bin:/usr/local/bin:/usr/bin:/bin"
Restart=on-failure
RestartSec=30
SuccessExitStatus=130 143

[Install]
WantedBy=default.target
```

- `ExecStart` runs the interpreter of the package that ran `init`, so the service cannot pick up another installation
  through `PATH`.
- `Environment=PATH` is the `PATH` `init` ran with, absolute entries only, which is also the `PATH` `check` judges. A
  user service does not inherit the login shell's `PATH`, so this is what finds `claude`, `codex`, `agy`, and `node`;
  absolute `CLAUDE_BIN`, `CODEX_BIN`, and `AGY_BIN` paths in `.env` work too.
- `WorkingDirectory=%h` is the home directory. It selects neither the configuration file,
  `~/.config/chipping-orchestrator/.env`, nor the log directory: set an absolute `LOG_DIR` as
  [package setup](#install-and-configure) does.
- `Type=simple` tracks the foreground process. `SIGTERM` from `systemctl stop` triggers its graceful shutdown, which
  exits with `128 + signum`, and `SuccessExitStatus=130 143` records that exit as a success rather than a failure.
- `Restart=on-failure` relaunches a failed process every 30 seconds (`RestartSec=30`) with no limit
  (`StartLimitIntervalSec=0`), so a GitHub outage at boot cannot leave the unit failed for good. A refused start, from
  invalid settings or targets or an empty `ALLOWED_ISSUE_AUTHORS`, repeats on that cadence too. `start` and `restart`
  [check for those](#operating) before asking systemd anything, so the loop arises where the settings changed with no
  such check after, as when the user manager starts the service at boot: read the diagnostic with
  `journalctl --user-unit chipping-orchestrator.service -f`, run `chipping-orchestrator stop`, and repair the
  configuration.
- Both quoted values have each backslash and double quote escaped and every `%` written `%%`, because systemd unquotes
  both and then expands its `%` specifiers. `init` refuses a value holding a control character, and an interpreter
  path holding a quote, a backslash, or a `$`, which systemd rejects or rewrites in a command.

Keep a local change in a drop-in made with `systemctl --user edit chipping-orchestrator.service`, since `init` rewrites
the unit file whole each time. Package version changes require an explicit pipx upgrade while the service is stopped.

### Enabling

`init` runs `systemctl --user daemon-reload` and `systemctl --user enable chipping-orchestrator.service`, so the
service starts whenever the user manager does, and leaves the first start to you:

```sh
chipping-orchestrator start
```

Linger is **required for boot-time start**: without it the per-user systemd manager only runs while the user has an
active login session. `init` reads `loginctl show-user <user> --property=Linger` for the `USER` it runs with and, unless
that reports `Linger=yes`, runs `loginctl enable-linger <user>`. Where logind refuses, as under a policy leaving linger
to administrators, `init` still installs the service and warns on stderr that it runs only while the user is logged
in, until an administrator runs:

```sh
sudo loginctl enable-linger <user>
```

### Moving from the hand-written unit

Releases up to v0.13.0 documented a hand-written `~/.config/systemd/user/orchestrator.service`, and `init` refuses to
install beside it so two pollers never run at once. At a [safe stopping point](#safe-restart-guidance), stop, disable,
and delete it, then install its replacement and start that:

```sh
systemctl --user stop orchestrator.service
systemctl --user disable orchestrator.service
rm ~/.config/systemd/user/orchestrator.service
systemctl --user daemon-reload
chipping-orchestrator init
chipping-orchestrator start
```

Carry any `Environment=` setting the old unit held over to a drop-in made with
`systemctl --user edit chipping-orchestrator.service`. Variables it read from an `EnvironmentFile=` go there as
`Environment=` lines instead, since `start` and `restart` [refuse](#operating) a drop-in that reads one. A token it
supplied as `GITHUB_TOKEN` belongs in a token file: `check`, and so `init`, read tokens only from those, so store it
with [`set-token`](#install-and-configure) before running `init`. `start` and `restart` would accept a `GITHUB_TOKEN`
a drop-in's `Environment=` sets, as the service does, but the token file is owner-only and is what `check` and `init`
judge. Linger the old unit relied on stays enabled.

### Operating

```sh
chipping-orchestrator start      # check the settings locally, start the service, and confirm it stays active
chipping-orchestrator restart    # the same check, then restart it, as after editing .env or add-repo
chipping-orchestrator stop       # SIGTERM the poller; the service stays enabled
chipping-orchestrator status     # the version, .env, and unit, then systemctl --user status
chipping-orchestrator remove     # stop, disable, and delete the unit, keeping everything else
journalctl --user-unit chipping-orchestrator.service -f     # tail the supervised command's stdout/stderr
```

None of these loads the configuration in its own process, so each answers on a host whose settings would stop a start.
Run them as the service user; each refuses, naming itself, where `systemctl --user` reaches no user manager, as
under `su` or `sudo`.

`start` and `restart` first run the local [check](#check-compatibility-and-start) -- what
`chipping-orchestrator check --local` checks -- in the environment the service would run with: the shell's `HOME` and
`USER`, then what the user manager's configuration hands every service, then every variable the [unit](#unit-file) and
its drop-ins set, each read off the files as systemd assembles them rather than taken from the shell. So the agents are
looked for on the `PATH` the service gets -- the one `init` recorded, or the one a drop-in replaced it with -- and a
setting a drop-in's `Environment=` overrides is checked as overridden. The check also runs in the directory the service
starts in: the home, unless a drop-in's `WorkingDirectory=` names another, so a `REPOS` target given relative to it is
looked for where the service will look. The check makes no GitHub call, so a GitHub outage never keeps the service from
starting; the service rides one out by restarting. While it finds a problem, each is printed, systemd is asked nothing,
and the command exits 1, leaving a running service running.

Tokens are judged as the service will find them too: a token file, or a `GITHUB_TOKEN` an `Environment=` line in the
unit or a drop-in sets, which the service takes before any token file. This is where `start` and `restart` differ from
`check` and `init`, which take nothing from the shell but `HOME`, `USER`, and `PATH` and read no unit, and so read the
token files alone. Keep tokens in the token files [`set-token`](#install-and-configure) writes owner-only, which all
four judge alike.

The drop-ins read are the `*.conf` files in a `chipping-orchestrator.service.d`, `chipping-.service.d`, or
`service.d` directory under each directory systemd reads user units from by default -- `~/.config/systemd/user`,
`~/.config/systemd/user.control`, and `~/.local/share/systemd/user`, and `systemd/user` under `/etc`, `/etc/xdg`,
`/run`, the user's runtime directory (its `systemd/user.control` too), `/usr/local/lib`, `/usr/lib`,
`/usr/local/share`, and `/usr/share`. Of two with the same name the one systemd ranks first wins, and they apply in name
order; a hidden file, whose name starts with a dot, is not read, as systemd reads none. An empty `Environment=` drops
every assignment before it.

A user service sets no `HOME` or `USER` of its own: it inherits the user manager's environment as it stands, and the
check holds it too. The manager's own `HOME` and `USER` -- the shell's -- lie at the bottom, then what its
configuration hands every service: `ManagerEnvironment=` and, over it, `DefaultEnvironment=` in the `[Manager]`
section of `~/.config/systemd/user.conf` (or `/etc/systemd/user.conf` where the home has none) and of each
`user.conf.d` drop-in in `~/.config/systemd` and under `/etc`, `/run`, `/usr/local/lib`, and `/usr/lib`, the home's
ranking first, with the specifiers the manager expands there -- `%h`, `%u`, `%U`, `%G`, and `%%` -- read as the home,
the user's name and ID, the group ID, and a `%`; and over those each assignment of the `*.conf` files in
`~/.config/environment.d` and in `environment.d` under `/etc`, `/run`, `/usr/local/lib`, and `/usr/lib`, each value
expanded as the manager's generator expands it against the variables set before it. The unit's own variables lie over
all of it. So an author allowlist or a `REPOS` an `environment.d` file sets is checked as the service will read it,
and so is a `HOME` it sets, under which the service, and the check, read `.env`. What the manager is told at run time
-- by `systemctl --user set-environment` or `import-environment`, as a desktop session may do -- and its own process
environment past the home and the user are known only to the manager, which a launch does not ask before its check
passes, so a setting kept there is not checked; keep settings in `.env`.

Before anything else, and asking systemd nothing, a launch refuses:

- a missing unit, naming `init`;
- `EnvironmentFile=`, `PassEnvironment=`, or `UnsetEnvironment=` in the unit or a drop-in, which take the service's
  environment from a file or from the user manager's own, or take a variable out of it, and `ExecStart=` in a drop-in,
  whatever it sets, since it can replace the command that runs the package that installed the service;
- an `Environment=` value using an escape other than a backslash before a backslash or a quote, or a specifier other
  than `%%`, `%h`, and `%u`, and a `WorkingDirectory=` that is relative, uses such a specifier, or is marked `-`, which
  lets systemd skip a missing directory and leave the service wherever the user manager runs;
- a unit and drop-ins that leave the service no `PATH` of their own, since it would then run with the user manager's, or
  that give it one holding an empty or relative entry: the service starts each agent in an issue's worktree, so a lookup
  through such an entry finds nothing there, or whatever that checkout holds, wherever the check found it;
- an `environment.d` file or `user.conf` it cannot read as systemd does: a quote left open -- even after a name systemd
  ignores, since it reads the value first and the quote runs on over the lines below -- or a line continued past
  its end, a `${` expansion other than `${NAME}`, `${NAME:-TEXT}`, and `${NAME:+TEXT}`, or a `ManagerEnvironment=` or
  `DefaultEnvironment=` value read as an `Environment=` one could not be or using a specifier other than those above,
  such as the host name's `%H`;
- a `ManagerEnvironment=` setting `HOME` or an `XDG_` directory variable, or a `DefaultEnvironment=` setting `HOME` or
  `XDG_CONFIG_HOME`, since either moves where systemd reads its own configuration -- the units and `user.conf`, or
  the `environment.d` files.

A refusal over what one file holds names that file, with the setting, variable, or line at fault where it can tell one;
one over the `PATH` the unit and its drop-ins leave the service names the unit and its drop-ins together, not the file
at fault. Neither quotes a variable's value, which may be a token; take that out, or start the service with
`systemctl --user start`, which checks nothing. The unit files are read
as systemd's parser reads them: a byte-order mark opening the first line that has one is dropped only after comments are
told, so a `#` or `;` right after it opens no comment, a line ends at a newline, a carriage return, or the two together
in either order, and only a space, a tab, a newline, or a carriage return counts as a blank; a file holding a NUL
character is refused, and so is one holding a malformed section header -- one never closed, or whose name holds a
control character, a backslash, or a quote -- at which systemd stops reading the file, ignoring every setting after it.

Then the user manager reloads its units, so that what it launches is the definition just checked rather than one it
loaded before the files changed, and starts or restarts the service. A `Type=simple` service counts as started as soon
as its process does, so the command asks at each of the 5 seconds after the job whether it is still active. The whole
watch ends within 7 seconds of the job: each question waits for its second unless a slow answer has already passed it,
and is bounded by the time left, so a manager slow to answer cannot stretch it. The command exits 0 with the service
active throughout, or 1 with what the service is now -- `activating` while systemd waits out `RestartSec` to start it
again, or that a question got no state in the time left -- and the last 20 lines of its journal, as it does when the
manager refuses the job itself.

`stop` has the manager stop the service: the poller receives `SIGTERM` and
[shuts down gracefully](#what-survives-a-restart). The service stays enabled, so the user manager starts it again
the next time it starts, as at boot. `status` prints the package version, `~/.config/chipping-orchestrator/.env`, and
the unit, each followed by `(missing)` where there is no such file, then
`systemctl --user status --no-pager chipping-orchestrator.service`, and exits with that command's status: 3 for a
service that is not running, 4 for no unit at all.

Each job these commands hand the manager -- a start, stop, restart, disable, reload, or reset -- is given 120 seconds,
past the 90 seconds systemd gives a unit to stop, and each question about the service 30; a job still running at its
bound is reported as failed while the manager carries on with it.

systemd's journal captures the supervised command's stdout/stderr (process lifecycle, exit codes, restart messages).
The orchestrator's own structured log lives at `LOG_DIR/orchestrator.log` (rotated, ~10 MiB × 5).
The `configure` step of package setup above records an absolute `LOG_DIR` pointing to
`~/.local/state/chipping-orchestrator/logs`.
`WorkingDirectory` does not select the default log location.
Check the journal first for "did it start / did it die", then `LOG_DIR/orchestrator.log` for per-issue handler detail.

### Removing

`chipping-orchestrator remove` takes the service away and keeps the setup. It stops the service, disables it, deletes
`~/.config/systemd/user/chipping-orchestrator.service`, and runs `systemctl --user daemon-reload`, which unloads the
service. Where the manager still remembers the service as failed, it then runs
`systemctl --user reset-failed chipping-orchestrator.service`; a service stopped cleanly is gone with the reload, and
`reset-failed` refuses a unit the manager no longer has loaded.

It keeps `.env`, the token files, the logs, the worktrees, and linger, and says so, and leaves any drop-in directory
beside the unit as well; delete them, or run `loginctl disable-linger`, only once nothing else needs them. `init`
installs the service over the same setup again. With no unit installed, `remove` does nothing and exits 0.

A step that fails exits 1 with the manager's reason and takes no step after it. A stop or disable that fails keeps the
unit, so `remove` run again takes it up from the start; a reload or reset that fails once the unit is deleted names the
`systemctl --user` command that finishes the removal. Only a state `systemctl --user is-failed` prints answers whether
the service is still remembered as failed -- `inactive` for one the reload unloaded -- so a query the manager refuses,
or one that does not finish, is a failed step too, naming the `is-failed` and `reset-failed` commands that finish.

## Reclaiming what a split leaves on the remote

An issue whose committed implementation is adjudicated as a split leaves two things on the target repository: the
branch its superseded candidate was committed on, and an immutable snapshot ref under
`refs/orchestrator/late-split/issue-<n>/cycle-<c>/gen-<g>` holding the exact commit its children were told to reuse.
Both are recorded on the issue's own pinned obligation ledger, and the orchestrator reclaims them itself — there is
no TTL and no background garbage collection. Three passes do it, and between them every live ledger stays visited:

- the **umbrella's terminal**, which settles what is owed before it closes the parent (see
  [`../state-machine/delivery-stages.md`](../state-machine/delivery-stages.md#_handle_umbrella-label-workflowumbrella));
- the **umbrella's park**, on the way out of the two dispositions that stop the parent for a human — a child
  `rejected`, or one closed without reaching a terminal label. Both closed the child, which is the reading the rule
  takes, so the ledger is settled from the same scan that parked the parent; the park itself is unchanged and no
  terminal is decided. Nothing else revisits an issue parked this way, which is why it happens here;
- the **closed-owner cleanup sweep**, for an issue a human closed mid-cycle while it still carried
  `workflow:decomposing` or `workflow:umbrella` — or `workflow:ready` / `workflow:blocked`, where a decomposition
  outcome that landed after the close can leave an ending nothing else would find (see
  [`../state-machine/delivery-stages.md`](../state-machine/delivery-stages.md#closed-owner-cleanup-sweep-no-label-of-its-own)).

The sweep runs on the existing `CLOSED_ISSUE_SWEEP_EVERY_N_TICKS` cadence and adds no per-tick traffic of its own, so
raising that knob (the multi-repo rate-limit advice in
[`../configuration.md`](../configuration.md#github-rate-limits)) also stretches how long an unreclaimed branch or ref
survives, by the same factor. It is cleanup-only: it never spawns an agent, resumes a workflow, activates a child, or
touches one that already exists. It does end the cycle the close interrupted — the cancellation is marked, any pull
request that cycle was holding is closed over one notice, and the issue moves to `rejected` once nothing is owed. That
last write is the only label it makes, and it is also what stops the sweep: an owner still owing the remote keeps its
label and keeps being visited, so a repository whose closed owners stay on `workflow:decomposing` or
`workflow:umbrella` is a repository with something the orchestrator could not reclaim.

Reopening such an owner does not get the workflow going again. The same cleanup runs from the dispatcher instead,
once per dispatch, the issue reaches no stage handler, and the same `rejected` is written once the ledger settles —
each held dispatch logs a warning naming what is still owed. Clearing the refusal is clearing the obligation; starting
a fresh attempt afterwards is removing `rejected`, which is the handshake below.

### Rolling back to an older orchestrator

The late generation an oversized candidate is adjudicated under lives in additive `late_*` fields on the issue's own
pinned comment. An orchestrator that predates them ignores those fields entirely, which is safe for an issue that
never entered the size gate and **not** safe for one currently in it: the older binary would read a
`workflow:decomposing` issue carrying a frozen candidate as one waiting to be decomposed, spawn the initial
decomposer against it, and decide the size question by not asking it. The same holds for an issue whose ledger still
records a snapshot ref or a superseded branch — nothing in the older binary reclaims either.

So a rollback is drained rather than cut over. Set `DECOMPOSE=off` and restart, which stops new candidates entering
the gate while every recorded generation goes on being adjudicated, cancelled, cleaned up, and restarted. Then wait
for **both** halves of the drain, because they end at different times:

- **No open issue carries `late_cycle_id`** in its pinned comment. That is the adjudication half — a cycle still
  deciding, revising, or splitting.
- **No CLOSED issue carries an unsettled `late_resources` ledger**, on any of the four labels the cleanup sweep
  visits. A closed owner is exactly the case the first check cannot see: its cycle was ended by the close, and what
  is left is the sweep reclaiming the superseded branch and the snapshot ref its children were cut from, at the
  `CLOSED_ISSUE_SWEEP_EVERY_N_TICKS` cadence rather than every tick. Deploying the older binary over one abandons
  precisely the resources the paragraph above says nothing else reclaims. A ledger is settled when every entry reads
  `reconciled`; a `retained` ref (its consumers are still live) is **not** settled and is the one state that can take
  arbitrarily long, since it waits on issues that are still being worked.

The section above lists the ref namespace and the `git ls-remote` that shows what is still out there, which is the
direct check when a pinned comment is ambiguous. An issue that has to be parked mid-cycle instead is closed, which
ends its cycle irreversibly and settles what it owes the remote — the work stays committed in its worktree and the
section below says how to start it again.

The drain settles the late generation and nothing else a newer orchestrator wrote. Returning an older binary to that
state stays outside the procedures this release supports
([C-03](../contracts.md#c-03-persisted-and-externally-consumed-formats)), and
[Deploying without migration](#deploying-without-migration) is how to keep from it whatever else it cannot read.

### Restarting an issue whose cycle was cancelled

**Reopen the issue, then remove `rejected`.** That is the whole gesture, and both halves are required: the
orchestrator restarts an issue that is open and wearing no workflow label at all, over a pinned comment that records
a cancelled cycle with nothing left owed **and** records that this cycle's `rejected` was actually handed out.
Removing the label is what authorizes it — GitHub grants label writes only to a repository's own people — so the
restart runs whoever filed the issue, `ALLOWED_ISSUE_AUTHORS` included.

Three things follow from that last condition. Removing a *workflow* label from an owner whose cleanup has not
finished does not authorize anything: the ending was never in a state it could write `rejected` from, so it writes it
once the cleanup settles, and the handshake starts from there. Neither does a `rejected` the orchestrator tried and
failed to apply — what is recorded is a label a pass could see on the issue, not an attempt, so a refused write is
simply retried. And an issue whose cancellation is still owing the remote is refused until the cleanup finishes —
including the one obligation no pass can clear for you, a recorded held pull request with no preserved description
beside it, which the held-terminal warning names as `held PR #<n> (no preserved description)`. Repair that record
first; nothing restarts over it.

Cancellations the orchestrator ended itself need nothing from you, closed owners included: the pass that writes
`rejected` records it in the same breath, so the first removal is the one that counts. Cancellations that ended
*before* this record existed are sitting on `rejected` with nothing recorded, and the first tick that sees one there
writes it down — so removing the label works the first time on those too, as long as a tick has seen the issue open
and still labelled. If one of those older issues is **closed**, then reopened and unlabelled inside a single poll
interval, the orchestrator asks GitHub's own label history for that issue before deciding: where the most recent
workflow label **it** applied is `rejected`, the removal counts and the fresh cycle starts one tick later. Only its
own applications count — a `rejected` a collaborator applied and removed by hand is somebody else's label, not a
terminal this orchestrator wrote. A history whose newest one is some other state — which is what an issue that has
already been restarted once looks like, since the restart applied a label of its own — and one the API would not
serve both re-apply the terminal, and removing it again starts the cycle.

Removing a terminal from an issue that never had a late cycle does not start anything either. An issue that already
carries a pinned comment is one the orchestrator has met, and greeting it a second time would write a second pinned
comment that every later read shadows, so an unlabeled issue with a pinned comment is left exactly where it is and
logged once a tick. To drive such an issue again, apply the workflow label you want it to run from by hand — the
same way an outsider's issue is driven past `ALLOWED_ISSUE_AUTHORS`.

What you will see, on the next tick after the label comes off: **one comment** naming the new cycle and where the
issue is going, and **one label** — `workflow:decomposing`, or `workflow:implementing` when `DECOMPOSE=off`. The
issue then runs as a fresh attempt. Everything the cancelled cycle recorded is dropped from the pinned comment: its
agent sessions, its pull request and branch, its child issues and dependency graph, the snapshot it was cut from,
any park, the drift baseline, the retry and review counters, and the timestamps. What is kept is the pinned comment
itself, the ids of the comments the orchestrator has posted on the thread, and the issue's cumulative agent-run,
token, and cost counters — so the receipt a later terminal posts still reports what the whole issue has spent, not
just what the newest attempt did. The record of developer conversations retired as failed (`dev_session_retirement`) is
kept too, so the fresh attempt never pins or resumes one of them, even where a backend hands its id back to the first
spawn. A child an ordinary split created keeps its seed as well — its `parent_number` and its `late_ancestry_*` group,
the snapshot pointer included — because the receipt in its body holds every later dispatch to that seed
([below](#re-decomposing-an-issue-inside-a-late-lineage)); nothing of the cancelled cycle's candidate, exemption, or
authorization comes with it, and neither does the drift baseline its split recorded beside that seed, which goes with
the rest. Child issues the cancelled cycle created on GitHub are **not** touched: they are real
issues carrying real work, and what happens to them stays a human's decision.

If you apply that same target label by hand while a restart is mid-transaction, you will see the orchestrator take
it off and put it straight back. That is deliberate, not a fight over the label: its own application of the target
is what separates the fresh cycle from the previous one's `rejected` in the label history, and GitHub records no
event for a label that is already there. Leave it be — the issue ends up on the label you wanted either way.

If the restart cannot finish — GitHub refuses the comment or the label — the issue keeps the pending marker in its
pinned comment, a `late_failure` carrying `restart_failed` reaches both sinks, and the next tick resumes at the step
that is still owed rather than starting over. `backlog` or `paused` on the issue defers the whole restart until the
control label comes off; the authorization is not lost meanwhile.

**What to look at when something is not going away.** Four signals, and they mean different things:

- A `late_failure` carrying `snapshot_delete_failed` or `branch_cleanup_failed` (see
  [`../observability/event-streams.md`](../observability/event-streams.md#late-split-records-both-sinks)), together
  with an umbrella that will not close, or a closed owner that keeps its label. The remote **refused** the delete.
  That is a permission or ruleset problem — a protected-ref rule over `refs/orchestrator/*`, or a token that lost
  push scope — and only an operator can clear it. Nothing is retried into success meanwhile; the retry itself is
  every visit, but the *record* of it is not: the sinks carry the move to `failed` once and say nothing on the
  visits that reach the same answer again, so what tells you a refusal is still standing is the terminal that never
  fires and the warning logged on every visit that holds — not a second event.
- A snapshot ref that is simply still there, with no failure recorded, and an umbrella that will not close. It is
  **retained** on purpose: a ref is kept until every recorded direct consumer has ended — which means the consumer's
  issue is *closed*, since reaching `done`, being `rejected`, and a human closing it all close it, and reopening
  leaves the label where it was. Those readings are taken fresh on every visit rather than latched, and every
  obligation that is not `reconciled` holds the owner's terminal, so the umbrella stays open and logs what it is
  waiting for on each due dependency poll. A child that stays open forever keeps its ancestor's ref forever, which is
  the deliberate trade — invalidating a live child's only copy of the work it was told to reuse is worse. Closing (or
  finishing) the child is what lets both go. That includes a child the umbrella no longer tracks: after an edit
  re-decomposed the umbrella, the children its drift notice named as ORPHANED are still the ref's recorded consumers,
  so an orphan left open (or one the orchestrator cannot read) holds the ref and the umbrella after every replacement
  is done. Close the orphans that no longer apply; the ref goes on the next dependency poll that finds the
  replacements resolved and every recorded consumer, original or
  [replacement](../state-machine/delivery-stages.md#_handle_umbrella-label-workflowumbrella), closed. Where the
  re-decomposition kept work for the parent, the same hold shows as a parent staying on `workflow:blocked` after
  every child is `done`, logging what it holds its return to implementation on; closing the consumers is what lets it
  go. On its way out it retires the split's late cycle, so its next implementation run starts a cycle of its own
  rather than looking for the split's superseded candidate.
- An umbrella that will not close with **nothing owed at all** — every obligation `reconciled`, no failure on
  either sink. The issue was split on the far side of publication, and the pull request that split superseded is
  open again (or was merged, or has been pushed to since). Everything the umbrella still had to do was licensed by
  that change being closed, so the parent holds rather than handing itself `done` over a live change carrying
  superseded work: no child is released, the branch is left wherever it is, and the terminal waits. There is nothing
  on the ledger to look at because nothing is owed the remote — the reason is only in the log line, said on every
  tick that holds and naming the pull request. Settling that pull request is what clears it; the label staying put
  is the retry. Do not expect the orchestrator to re-delete a branch you restored — a branch put back by hand is
  yours, and refusing to remove it is the point.
- A `late_cleanup` carrying `outcome: reclaiming`, and an umbrella that will not close over a ref that is already
  **gone**. That state is progress, not failure: the decision is written down before the delete, so an entry left in
  it is one whose delete landed while a child it owes a receipt could not be reached. Every obligation short of
  `reconciled` holds the terminal, so the parent stays open until the next visit finishes the telling — which it
  does by finding the ref absent, which counts as reclaimed, and then saying so to the children that were missed. A
  child that stays unreachable is the one case that repeats, and the log line names it on every visit.

To list what a repository is holding:

```sh
git ls-remote origin 'refs/orchestrator/late-split/*'
```

Deleting one by hand is safe once you are sure no child still needs it, and it does not strand the ledger: an absent
ref counts as a successful reclamation, so the entry reconciles on the next visit at the cost of one read.

Do **not** recreate a ref the orchestrator has already reclaimed. Its value was that it provably carried one exact
commit, and a ref pushed again from whatever is reachable now proves nothing. The orchestrator does not do it either,
and it makes sure nothing resumes against one:

- **As the ref goes, each child cut from it gets one comment** saying so, carrying a hidden marker naming the owner,
  cycle, and generation so it is said once. That is *all* the owner does to a child. It never edits a child's pinned
  comment: that comment is written whole by whoever writes it, and a handler of the child's own that read it first
  and wrote it after would silently undo the edit — so the receipt is an appended comment, which nothing can lose.
  A cycle a human's close **cancelled** leaves even that unsaid: it is responsible for none of those children, so it
  reclaims the ref and touches nothing. The child is not left uncovered — the mirror goes before the remote ref, so
  the guard below reaches the same park a receipt would have earned it, one `ls-remote` later.
- **The child refuses the work itself, at its own dispatch.** Before any handler runs, an issue whose recorded
  ancestry still names a snapshot looks for that receipt on its own thread — marked with the owner, cycle, and
  generation it was born of, and authored by the orchestrator — and refuses if it finds one. That answer is
  authoritative: it says the reclamation *happened*, which no later look at the ref can contradict. A thread the
  tick could not *read* is not a thread with no receipt on it, and stops the dispatch there rather than falling
  through to readings a receipt would have overruled.
- **Where the thread answered and carries none, the ref itself decides**, and its three answers are three different
  outcomes. Gone → park. Still there under **another commit** → park too, under `late_snapshot_repointed`: the name
  survived and what it stood for did not, and nothing here re-points or deletes that ref. Unreachable → the dispatch
  is *held* for the next dispatch, with nothing written, because an outage is evidence of nothing. A park drops the
  dangling pointer, marks the issue `awaiting_human`, and returns before the label's handler is reached — including
  for a reopened `done` / `rejected` child, which is otherwise a dispatch no-op.
- **The steady state costs nothing on the wire.** The ref reading asks this host's own copy first, and a reclamation
  takes that copy down *before* it touches the remote ref — refusing the whole reclamation if it cannot prove the
  copy gone — so a copy still here means nothing has been reclaimed. It is read for the exact commit it carries,
  since it lives in the object store the agents' own worktrees share, and it is trusted only for a pointer this
  binary wrote (children created before that ordering existed pay one `ls-remote` instead).

  A child the split recorded but never managed to seed — an ancestry write that failed after the issue existed —
  carries the split's marker in its **body**, and that marker is corroborated rather than believed: the owner's own
  generation is read fresh and has to name the same cycle and generation and carry this issue among its recorded
  consumers. Vouched, it hands over the ref *and* the commit the owner preserved, and the same three answers follow.
  Unvouched, the guard steps aside — a marker anyone can paste into a body parks nobody. Unreadable, opaque, or
  naming no candidate, the dispatch is held.

  This is also why deleting a snapshot ref by hand is not the same as the orchestrator reclaiming one: no receipt is
  written, so the children are never told — and on the host that already fetched the ref, its own copy is still
  there and is what a child reads first, so that child goes on working from the candidate until the copy goes too.

Continuing after such a park means either implementing the issue as an ordinary change or starting an explicit new
split cycle on the owner, which preserves a candidate of its own.

### Re-decomposing an issue inside a late lineage

A genuine edit to an issue a late split made, or to the umbrella of one, sends it back to the ordinary decomposer.
The children that answer creates stay inside the same lineage: each is seeded one level below its parent under the
same root, and a parent whose own split still holds its snapshot ref points each child at that ref, appends the
reuse instructions to its body, and records it on the ref's consumer ledger in the write that records the child — so
the replacements hold the ref exactly as the originals do (see the signals above). Nothing of the parent's own size
gate is carried over: a child is measured on its own commits, at its own depth. Each child also carries a hidden
receipt naming its parent, the split's attempt, and its slice, which is how a crash between creating a child and
recording it is recovered without opening a second issue for the same slice.

Every refusal on this road parks the issue it lands on: a notice on its thread mentioning `HITL_HANDLE`, saying which
refusal it is, and `awaiting_human: true` on its pinned comment. The pinned `park_reason` is left cleared, as every
ordinary park leaves it; the reason is recorded only on the `park_awaiting_human` record both sinks receive, as
`reason: replacement_lineage_unproved` (see
[`../observability/event-streams.md`](../observability/event-streams.md)), so filter the event stream on that to find
every such park. Where it lands tells you what to repair:

- **On the parent, before any child exists.** Its record cannot prove the lineage, it already sits at the lineage
  depth bound, its own split's snapshot reads as neither held nor released or is held with no base recorded, or a
  slice the decomposer proposed names a snapshot ref its child would not be kept. Nothing was created and no
  split marker was written, so repair the record the notice names, or reply asking the decomposer not to split (or
  to leave snapshot refs out of its slices); the reply resumes the decomposer.
- **On the parent, after children exist.** A crash recovery or a dependency poll found a recorded child it cannot
  vouch for — an unreadable pinned comment, a `parent_number` that is not the parent's number, a late ancestry or
  pointer the split did not write, text naming a snapshot ref it cannot keep, a register naming it twice, or a
  receipt in its body other than the one the split stamped for its slice (another slice's, another split's, or one
  owing a different lineage). No child of that split is started while it stands, and the parent is parked once
  rather than on every poll. Repair or close the child the notice names; for a receipt, put back the one the split
  stamped, since the child's own dispatch holds its seed to it.
- **On a child.** Its pinned seed is not the one its receipt says it was owed: it never landed, or its late ancestry
  was taken off, cut down, or rewritten. It is held under every label but `done` and `rejected` — a hand relabel to
  `workflow:ready`, and the adjudication of an oversized candidate of its own, included — until its seed is whole.
  Where its parent is still recovering the split, that recovery writes the seed and clears `awaiting_human` in the
  same write; otherwise write the parent link and the lineage the receipt names, set `awaiting_human` back to
  `false`, or close the child. A child whose pinned comment will not parse is held without a park or a write, logged
  on every tick, so the comment is left for you to repair. A restart you authorize on such a child keeps its seed
  (see [the restart](#restarting-an-issue-whose-cycle-was-cancelled)), so it is not held afterwards.

A crash recovery that cannot take over the child it finds — one a human closed or relabelled, one whose body ends on
a receipt other than this slice's, one the register already records, or a receipt more than one issue carries —
parks the parent under `decomposition_crash` and names it rather than creating the slice again. So does a register
no split could have left — `children` recorded beside no integer `expected_children_count` — with every recorded
child kept and none seeded: close any partial children and re-decompose, or put back the count the split was made
with. A drift reset that
discards a manifest also drops the split's attempt, so a child the discarded split left behind is never adopted into
the next one — but it is written onto `late_consumers` first, so the ref waits for it as an orphan.

While such a split is still short of its own count, the snapshot ref its replacements are pointed at is held whatever
the original split's ledger says: the replacement it created last may be on GitHub and not yet recorded as a
consumer. So is a finished one's ref while a replacement it recorded is missing from `late_consumers`, until it is
recorded there again. Either holds the umbrella's terminal, a `blocked` parent's return to its own work, and the
closed-owner sweep — so an owner closed mid-split keeps `workflow:decomposing` and its ref, visited on every sweep.
Two ways out, each in this order:

- **Recover, then close.** On an open owner, the next `workflow:decomposing` tick adopts the unrecorded replacement,
  records it on the ledger, and finalizes; the ref then waits on it like any consumer. Do not close it first: the
  recovery refuses a closed candidate and parks the owner under `decomposition_crash` instead.
- **Discard by hand** where nothing will recover it — a closed owner, or a recovery parked on a candidate it could not
  adopt: close every issue this orchestrator opened carrying the owner's receipt for that `split_attempt`, then remove
  `split_attempt` from the owner's pinned record. The ledger reads as whole again and the ref goes once every recorded
  consumer has ended; closing the unrecorded replacements first keeps it from going while one still works from it.

## Reclaiming a finished issue's artifacts

An issue this orchestrator finished with leaves two things behind on the host that ran it: the per-issue checkout an
agent worked in, and the `orchestrator/`-namespaced branch the work was published on — in the clone and on the remote.
Nothing in the state machine deletes them. A terminal-artifact **maintenance pass** does, once a day by default, and
this section is what an operator needs to run it, read what it reports, and settle what it would not touch.

**Why maintenance and not a workflow stage.** Every stage handler is about one issue in one repository, and several of
them run at once. What this pass reclaims is not per-issue: it is one host's disk and one clone's ref store, shared by
every configured repository and by every worker on the host. A stage cannot say the host is quiet, because a tick is
what makes it busy — and a handler that deleted a directory would be deleting it beside workers it cannot see. So the
pass runs *between* polling passes, over a host that has been proved quiet, and it is deliberately the one deletion
path here that no issue transition triggers. It writes no workflow state at any point: no label, no pinned state, no
comment, no agent session. An issue that has ended keeps every record of how it ended, and a host tidying its own disk
cannot change what GitHub says happened.

### When it runs

- **On the daily interval, when no window is set.** With `TERMINAL_ARTIFACT_CLEANUP_WINDOW` unset or blank, the
  polling loop fits one pass in at the end of the wait between two polling passes — never inside a tick — at most
  once every `TERMINAL_ARTIFACT_CLEANUP_INTERVAL_SECONDS` (default `86400`, one day; see
  [`../configuration.md`](../configuration.md#cadence-and-budgets)). The due gate is in memory on a monotonic
  clock, so an NTP step, a suspend, or a timezone change cannot bring a pass forward or push it out, and nothing is
  persisted: a restart costs at most one extra pass. A turn is spent when it is handed out, so a pass that defers
  waits for the next interval.
- **In a local window, when one is set.** `TERMINAL_ARTIFACT_CLEANUP_WINDOW` takes precedence and the interval is not
  consulted. The same boundary between polling passes attempts a pass at its first opportunity inside the window, read
  off the wall clock in `TERMINAL_ARTIFACT_CLEANUP_TIMEZONE` — the start inclusive, the end exclusive:
  - **The window decides when a pass may start, and is read twice.** Once between polling passes, and again after
    the pass has drained its own workers and taken the host lock, since both of those wait. A window that closed
    during that wait starts nothing. A pass that did start keeps its usual bounds — the 120s host-hold budget below —
    whatever the clock does next.
  - **A started pass spends the window.** It is spent as the last thing before discovery, so a pass that then finds
    no candidate, keeps or fails every candidate, raises, or runs out of budget has had its night. Only a deferral
    before that point — workers that would not drain within 30s, or a host lock another process holds — leaves the
    window owed, and the next attempt comes **no sooner than 15 elapsed minutes** later, timed on the monotonic clock
    so a stepped wall clock cannot make attempts more frequent.
  - **Nothing is caught up.** A window the host stayed busy through, or the process was down for, is missed; the
    next attempt is the next window, never a daytime pass.
  - **A window is named by the local date it opened on.** An overnight `23:00-01:00` is one window on both sides of
    midnight, and an hour a daylight-saving fall-back repeats is that same window again, so neither owes a second
    pass. An hour a spring-forward transition skips never occurs, so a window lying wholly inside it is missed that
    night.
  - **Scheduling state is in memory only.** A restart outside the window waits for the next one; a restart inside it
    may repeat a pass the previous process already made that night, which is safe — the pass reads the host again,
    rediscovers what is still there, and has no result for a candidate with nothing left. Nothing guarantees
    exactly one pass per window across restarts.
- **On demand.** `chipping-orchestrator run --cleanup-terminal-artifacts` runs exactly the same pass once and exits,
  regardless of the interval or the window — the form to point a nightly service timer at on hosts whose orchestrator
  is not always up. See [Run modes](#run-modes) for what that mode connects and why it exits 0 when it defers.
- **Only on a quiet host.** Before it reads anything, the pass closes its own scheduler's admission (`submit` refuses
  with `reason=maintenance`, `track_active` hands back `claimed=False`), waits up to 30s for the work already admitted
  to drain, and acts only if the host went quiet inside that bound. Nothing running is cancelled or hurried. A bound
  that expires, a shutdown that started, or a barrier it could not take **defers the whole pass** — which costs one
  finished issue's disk until the next scheduled attempt and nothing else: the next interval with no window set, or no
  sooner than 15 elapsed minutes later inside a window that is still open. Admission always reopens afterwards,
  whatever the pass did.
- **Only one process at a time.** The barrier answers for this process's own workers; a second orchestrator on the
  same host is outside it. So every pass also holds `WORKTREES_DIR/.artifact-maintenance.lock` exclusively while it
  acts, and every polling run holds that same lock shared for its whole life. A pass refused the lock defers; a poller
  that wants it back waits without a deadline. What bounds that wait is the pass itself: it gives the host back at a
  candidate boundary once it has held it for 120s, with whatever it did not reach owed to the next pass. The whole
  mechanism is in [`../configuration.md#parallel-processing`](../configuration.md#parallel-processing).

Both of those are in-application coordination between orchestrator processes. Neither is an OS boundary: see
[`../security.md#scheduled-artifact-reclamation`](../security.md#scheduled-artifact-reclamation) for what that does and
does not protect against, and for the isolation to use where the boundary has to hold against an arbitrary process.

### What it looks for

One host-wide scan per pass, then one repository at a time. A candidate is one *issue*, however many artifacts it is
holding and wherever they are:

- **Branches, in the exact orchestrator namespace.** The clone's `refs/heads/orchestrator/` listing and one
  `git ls-remote` of the same namespace on the remote. One name per issue is recognized and no other: the
  `orchestrator/<sanitized-slug>/issue-<n>` this orchestrator publishes. Any other name is never a candidate — no tag,
  no pull-request ref, no default branch, no branch of anyone else's, and no flat `orchestrator/issue-<n>` an earlier
  layout left, here or only on the remote, is reachable from this path.
- **Checkouts, under the one root it writes.** `WORKTREES_DIR/<sanitized-slug>/issue-<n>`, the per-repository path. A
  directory has to be a real directory under the exact name, reached through no symlink below `WORKTREES_DIR`, *and* a
  worktree of this repository's own clone. A flat `WORKTREES_DIR/issue-<n>` checkout is never listed, so it is never a
  candidate, whichever clone it is a worktree of; one a symlinked per-repository directory reaches is foreign.
- **Remote-only artifacts.** A branch the remote still carries under the owned namespace with nothing left on this
  host — a re-cloned checkout, a host rebuilt, a local ref somebody deleted by hand. The local and remote halves are
  folded into one candidate per issue, so a branch that exists in both places is one artifact over two hosts rather
  than two artifacts.

The `layout` a candidate is reported under says where it was found: `current` (this host still holds its checkout or
branch) or `remote_only` (nothing local at all, only the remote's copy of the branch).

**Shared clones.** Two configured `REPOS` entries can share one ref store — the case slug namespacing exists for —
whether they name one `target_root`, spell it differently, or name linked worktrees of one repository; entries are
grouped by the git common directory their targets share, and one whose store cannot be read is refused and still counted
a claimant on every clone. Attribution re-derives each spec's own names and refuses anything ambiguous: a name several
entries derive alike, or a checkout standing on such a name even in a directory of its own (the ref sanitizer's digest
suffix lets two slugs share a branch name while their checkout directories differ), is attributed to **none** of them
and left alone. Entries whose slugs produce one checkout directory are left out of the pass whole, branches included. A
flat branch or checkout is
attributed to nobody on any host — being the only entry that could own it is not ownership — and a flat checkout
standing on a candidate's branch keeps that branch, because the teardown reads what every tree of the clone is standing
on before it deletes one
([what it deletes](#what-it-deletes-and-in-what-order)). A repository whose ref store, checkout root, or remote listing
could not be read is left out of the pass entirely rather than reported in part, and said out loud on the log: a partial
list of what a repository still holds reads exactly like a complete one.

### What clears a candidate, and what keeps it

Every gate fails closed, and they are asked cheapest first. Nothing is deleted unless all of them pass:

1. **Nothing is running for this issue.** The live scheduler is asked per candidate, underneath the barrier that
   already emptied it. An unreadable answer keeps the candidate.
2. **No other orchestrator writer holds the issue.** The issue's writer claim — the one every dispatch and the base
   refresh take, in `WORKTREES_DIR/.issue-writer-claims/` — is taken before the issue is read and held through every
   gate below and the deletions, so nothing else on this host relabels the issue or rewrites its pinned comment in
   between. A claim another holder has, or one that cannot be taken at all, keeps the candidate with nothing read.
3. **The issue has really ended.** It is closed, it carries exactly one terminal workflow label, and its pinned comment
   is one this build admits — a version-1 record, or none at all. Two workflow labels at once, an issue or a comment
   that could not be read, and a pinned comment admission refuses — unversioned, under a version this build does not
   admit, or holding something that is not a state — each keep the candidate. A refused comment keeps it even on an
   issue closed on `done` or `rejected` whose artifacts every other gate would clear: it reads back as empty as an
   issue that recorded nothing, and taken that way the pull request and branch it names would go unasked.
4. **No pull request still stands on it.** Open pull requests are looked up for the issue's branch, for the branch its
   pinned record names, and for the recorded number, whatever base they target. A human reviewing a branch is standing
   on it even though the issue underneath has ended. Every branch lookup is **owner-qualified** — the query head is
   `<this repository's owner>:<branch>`, never the bare branch name — so a fork that happens to carry a branch of the
   same name is not mistaken for this candidate's pull request, in either direction: a fork's open PR cannot keep an
   artifact this repository owns, and it cannot be read as the ended PR that accounts for a commit. The recorded number
   is read straight off this repository for the same reason.
5. **Every commit an artifact holds survives its deletion.** A branch's tip and the commit a checkout's own HEAD is on
   each have to be contained in the configured base or in a pull request that has ended. The remote is asked what the
   branch is at whatever the base says, because the two answer different questions — a merged tip can sit under a
   branch somebody has since pushed past.
6. **The checkout carries nothing of its own.** It has to be reached at its own path rather than through a symlink and
   be on this issue's own current branch — a checkout at that path on a flat branch or any other, or a flat checkout a
   symlinked path reaches, is foreign and keeps the candidate — prove it holds nothing modified
   or untracked, and prove it hides nothing besides: a path the repository's own `.gitignore` covers — a `.env`, a
   virtualenv, a build directory — keeps the whole candidate, because `git worktree remove` would take all of it and
   git does not count it as dirty.
7. **Nothing has touched the checkout for an hour.** Its own directory (for what is created or removed at the top of
   it) and its index and reflog (for the edit-and-commit that moves neither) are read against a one-hour quiet period.
   That period is a constant, not a knob: what a shorter one buys is the chance to delete a tree somebody is standing
   in.

Ambiguous evidence is not permission: a reading that failed keeps the artifact
([how each probe answers](../security.md#scheduled-artifact-reclamation)).

### What it deletes, and in what order

Order is not a detail here — it is what a failed pass leaves behind:

1. **The checkout first.** A branch a worktree still has checked out cannot be deleted, so a pass that took the branch
   first would strand the tree and make its branch undeletable. Removal is **never forced**: `git worktree remove`
   refuses a tree its own check finds modified or untracked files in, and that refusal is the answer
   ([what the check leaves out](../security.md#scheduled-artifact-reclamation)).
2. **Then each branch, on the remote before the clone.** The remote is read first so the three answers stay apart — a
   branch that is not there is a step already done (the ordinary shape of a merged pull request's head), a branch at
   another commit is a push nobody here cleared, a reading that failed is not permission to delete. The delete itself
   is a **leased** push pinned to the proved commit, so a branch somebody pushed to between the proof and the delete
   is refused by the remote rather than removed. The local delete is the pinned `update-ref -d` naming that same
   commit and refusing to dereference, so a branch an agent committed onto survives and a symbolic ref planted under a
   branch name is deleted as itself rather than followed onto the base.
3. **Local last, on purpose.** The local ref is the cheapest thing the next discovery finds, so a failed remote delete
   leaves it standing and the candidate discoverable; taking it first would leave a remote-only artifact that only a
   remote listing would ever surface again.

Immediately before each mutation the artifact's tip is re-read against the commit the classification proved, and a
checkout's identity — its path, its clone, its branch — with it. An artifact that has moved since (an agent committed, a
human pushed, a checkout switched onto another branch) is not a failure — it is a race, and the candidate is kept for
the next pass to start over on.

**There is no retry, and that is deliberate.** The first refusal ends the pass *for that candidate*; the ones behind it
are still evaluated. Nothing is written down — no queue, no ledger, no backoff state — because the discovery that found
the candidate once finds whatever is left of it again. A candidate refused by a branch-protection ruleset therefore
reports `failed` once per pass until the rule or the branch changes, and costs one pass each time.

### Reading a cleanup result

Every candidate the pass decided about earns **one** bounded
[`terminal_artifact_cleanup`](../observability/event-streams.md#terminal_artifact_cleanup-records) record on the
analytics sink — repository, issue, `outcome`, `reason`, `layout`, and a `branch` where the reason names one — and one
line per candidate on the `orchestrator.worktree_lifecycle` log channel, followed by the pass's own
`cleaned=/retained=/failed=` tally. The log is where the artifact each reason is about is named; the record is
deliberately narrower and never carries a path, a command, or git's own output. Both surfaces are observation-only:
losing either changes nothing about what was deleted. A sink turned off writes nothing and says nothing, and a sink
the filesystem refuses (read-only mount, full disk, a path that is not one) is reported on the `orchestrator.analytics`
channel by the writer itself rather than on the lifecycle channel — so an operator missing records looks there first.

- **`cleaned`** — done. Every artifact that candidate was found holding is gone from this host and the remote,
  absences included. It will not be reported again.
- **`retained`** — the pass declined to act, and it will decline again every pass until something changes. This is the
  one outcome that can repeat forever, so a candidate retained for the same reason day after day is one to settle by
  hand. Match the `reason` against the
  [reason-code table](../observability/event-streams.md#terminal_artifact_cleanup-records):
  - `active_claim` / `recent_activity` are self-clearing — work was in flight, or the checkout had been touched inside
    the hour. Nothing to do.
  - `writer_claim_refused` is another orchestrator writer holding the issue's writer claim on this host — a dispatch,
    a base refresh, another poller's pass — and clears itself once it lets go. Where the `orchestrator.scheduler`
    log's `writer claim skip` line for that issue says `reason=unusable`, or the lifecycle log says the claim could not
    be keyed, nothing holds it: the claim namespace, or the repository's id, could not be read, and that is the host or
    the token to fix.
  - `tip_moved` is a race that also clears itself: something moved the artifact between the proof and the mutation,
    or a checkout stopped being the issue's own — switched onto another branch, or reached through a new symlink —
    which the next pass keeps as `foreign_checkout` until it is put back or disposed of by hand.
  - `unproven` is the classification's own answer, and the log line beside it names the artifact it kept the candidate
    for. Look at that artifact: an open pull request still on the branch (close or merge it), a checkout carrying
    modified, untracked, or ignored files (take what you want off it — an ignored `.env` or a stray build directory is
    the common one), commits the base and every ended pull request do not account for (push them somewhere that
    outlives the branch, or accept the artifact stays), an issue that is not closed, a workflow label that is not
    exactly one terminal, or a `foreign_checkout`: a tree at the issue's path that is another repository, stands on a
    flat or other branch, or is reached through a symlink, which no pass removes and which is yours to dispose of by
    hand. `state_unsupported` and `state_malformed` are a pinned comment this build refuses — an
    object unversioned or under a version it does not admit, and a body that is no state at all — and a warning on
    `orchestrator.worktree_lifecycle` names the repository, the issue, the comment, and the version found against the
    one supported. The pass reclaims nothing of that issue's for as long as the comment stands, so the record and its
    artifacts are yours to dispose of by hand, as
    [deploying without migration](#preserve-records-for-manual-disposition) describes.
  - The `*_unreadable` reasons are a read that failed rather than a fact about the artifact: an expired token, a
    repository this installation cannot see, a remote that was down, a git command that would not run. They clear
    themselves when the underlying read works, and the log line beside them says which artifact could not be read.
  - `branch_checked_out` means some worktree of the clone is still standing on the branch — often an operator's own
    `git worktree add`, or a flat `WORKTREES_DIR/issue-<n>` checkout no pass attributes. Move that tree off the branch
    (or remove it) and the next pass takes it.
- **`failed`** — a step ran and was refused, which is a host or a remote to look at:
  - `worktree_removal_failed` — git would not remove the checkout. It is never forced, so the usual cause is a tree
    written into after the proof, or a permission problem on the directory. Inspect the path on the log line; remove
    it by hand once you are sure nothing wants it.
  - `remote_delete_failed` — the remote refused the leased delete. A ruleset forbidding deletions under
    `refs/heads/orchestrator/*`, a token without the permission, or a branch that moved. This blocks tidying and
    nothing else: no issue is parked or relabelled, and the local ref is deliberately kept so the candidate is found
    again.
  - `local_delete_failed` — the pinned local delete would not run: another process holding the clone's ref store, or a
    ref that moved between the read and the delete.

A candidate the pass never reached has **no** record: nothing was decided about it. The one a stop landed on says
so on the log — `artifacts left alone: this pass may no longer act` — and earns no record either, for the same
reason. That is not a silent failure; see below.

### Recovery after an interrupted pass

A pass can stop part way through for four ordinary reasons: `SIGINT` / `SIGTERM`, the scheduler closing under it, its
120s host-hold budget running out (which is what a polling process waiting for the host is owed), or the process being
killed outright. Whichever it is, **recovery is nothing**:

- Nothing is persisted, so there is no partial state to repair, no lock file to clear (a `flock` dies with the process
  that held it), and no queue to drain. The next pass rediscovers the host as it is.
- A candidate the pass stopped *before* is exactly as it was, and has no result to interpret.
- A candidate whose teardown was under way cannot be half-deleted in a way that matters. A signal is never answered
  mid-teardown: whether to stop is last read before the teardown starts, and past it the candidate is taken as one
  unit, the readings taken again ahead of each deletion included. What a kill can interrupt is therefore one of those
  readings, a checkout removal, or, per branch, a leased remote delete or a pinned local one. Each is idempotent. Both
  branch deletes name the proved commit; the checkout's removal names none, and is made unforced once the checkout's
  identity and commit have been read again. What ran is done, and what did not is rediscovered; a candidate with
  nothing left is not found again, so the next pass has no result for it.
- The pass that ran can leave a checkout removed with its branch still standing, or a branch gone from the remote and
  still in the clone. Both are discoverable states, and the next pass finishes them.

So an interrupted pass costs the wait for the next scheduled pass — the next interval with no window set, or the next
night's window, since a pass that started has spent its own — and a crashed one costs no more: the process that comes
back is owed a pass at once on the interval, and inside the window may repeat that night's. If a host was killed
mid-pass often enough to matter, the thing to check is not the artifacts but why: the pass gives the host back on its
own at a candidate boundary, and never blocks workflow progress either way.

## Applying `.env` changes

`~/.config/chipping-orchestrator/.env` is read once, when `chipping-orchestrator run` starts. Most edits take effect
on the next process start; there is no signal to reload configuration. Restart the foreground command or systemd
service at a safe stopping point. A repository `add-repo` adds is such an edit, and `add-repo` says to restart when
the service is running. [Developer checkouts](../development.md) use their own root `.env`.

### What survives a restart

Per-issue progress lives in the issue's pinned JSON comment on GitHub and in the per-issue worktree on disk, and an
Antigravity developer launch also keeps a quota retirement record on the host
([An owed quota retirement](#running-more-than-one-poller)). Restarting between ticks loses nothing — the next tick
picks each issue back up from its label and pinned state, and from that record on the same host. That holds for a
restart onto a build that reads the formats the stopped one wrote; starting one that cannot is a
[deployment without migration](#deploying-without-migration), and what it cannot read is not resumed. Three
restart-time hazards are worth knowing:

- **A live `codex` / `claude` child.** Stage handlers spawn agent subprocesses that may run for as long as
  `AGENT_TIMEOUT`. On a SIGTERM/SIGINT stop the loop terminates in-flight agent process groups up front (and, as a hard
  backstop, the shutdown watchdog force-terminates them after `SHUTDOWN_GRACE_SECONDS` and exits), so the process leaves
  within the grace window instead of holding open for up to `AGENT_TIMEOUT` and being SIGKILLed at the systemd stop
  deadline. The interrupted child is still killed mid-session. The runner flags such a run `interrupted` (distinct from
  `timed_out`), and every dev-resume stage handler (`implementing`, `validating`, `fixing`, `documenting`, `in_review`,
  `resolving_conflict`) short-circuits on it — they ignore the partial result and leave durable GitHub state
  untouched, so the next process retries the resume from scratch rather than parking on `awaiting_human` or routing
  through timeout recovery. A dirty worktree may still remain on disk for the next tick to reconcile.
- **A live `agy` child's quota record.** Every Antigravity developer launch arms its issue's quota retirement record
  before it runs, and the run's return settles it — the interrupted return above included. Each change is flushed to
  disk first, so the record outlives a crash of the host as well as of the poller, but it lives only under this
  host's `WORKTREES_DIR`: back it up and restore it with the rest of that namespace
  ([backups](../security.md#backup-and-restore-drills)). A poller that dies before that return reaches the record —
  killed past the shutdown watchdog, by SIGKILL, or with the host — leaves the arming standing, which says nothing
  about whether a quota stopped the run, so every developer launch on that issue waits, logging an error each tick,
  until an operator writes the retirement it owes or settles it as `{}`
  ([An owed quota retirement](#running-more-than-one-poller)).
- **In-flight agent spec is pinned.** When a `codex` / `claude` session starts, the orchestrator writes the full
  `DEV_AGENT` / `DECOMPOSE_AGENT` spec into pinned state and re-parses it (not the current `.env`) on every resume.
  Flipping `DEV_AGENT` or `DECOMPOSE_AGENT` after a session is locked does nothing for that issue until it reaches
  `done` or `rejected`. The question and discussion stages each seed from `DECOMPOSE_AGENT` on their own first spawn
  and pin to `question_agent` / `discussion_agent` for the rest of that conversation. `REVIEW_AGENT` is not pinned —
  the reviewer spawns fresh each round.

### Safe restart guidance

- **Idle / between ticks — safe.** Restart freely; the next tick resumes from GitHub state.
- **Issue mid-stage with no agent child — generally safe.** Workflow state is on GitHub and in the worktree.
- **Live `codex` / `claude` / `agy` child — avoid.** Wait for the agent to exit. Forcing a restart can park the issue,
  leave a dirty worktree behind, or leave an `agy` launch's quota record armed for an operator to settle.

Set the shell's `LOG_DIR` to the running process's log directory:
`~/.local/state/chipping-orchestrator/logs` after package setup above, unless overridden. Use an absolute path;
settings in `.env` are not automatically shell variables. Then inspect processes and logs:

```sh
pgrep -af 'chipping-orchestrator|codex|claude|agy'
tail -f "${LOG_DIR:?}/orchestrator.log"
journalctl --user-unit chipping-orchestrator.service -f   # systemd users
```

### Per launch style

**Foreground terminal.**

1. Edit `~/.config/chipping-orchestrator/.env`.
2. Wait for a safe stopping point without an agent child; inspect processes with `pgrep -af 'codex|claude|agy'`.
3. Ctrl+C the command and wait for shutdown.
4. Start `chipping-orchestrator run` again.

**systemd user service.**

1. Edit `~/.config/chipping-orchestrator/.env`.
2. Run `chipping-orchestrator check` as the service user and repair what it reports
   ([compatibility check](#check-compatibility-and-start)).
3. Run [`chipping-orchestrator init`](#installing-with-init) again only if the interpreter path or the directories the
   agents are found in changed; it rewrites and reloads the unit. A reload reads unit definitions, not `.env`.
4. When safe, run `chipping-orchestrator restart`. It repeats the local check and leaves the running service as it is
   if that finds a problem, then [reports the service active](#operating) or prints its last journal lines.
5. Tail logs with `journalctl --user-unit chipping-orchestrator.service -f`.

Change an `Environment=` value with `systemctl --user edit chipping-orchestrator.service`, which reloads the unit once
the editor exits, before restarting; `init` rewrites the unit file itself, so a value edited there is lost on its next
run. `start` and `restart` check the service with the values a drop-in's `Environment=` sets, a `GITHUB_TOKEN` among
them, and refuse one that reads an `EnvironmentFile=` ([operating](#operating)). `check` and `init` read tokens from the
token files alone, so store each with `set-token`, which all four judge alike.

Each `chipping-orchestrator run --once` invocation starts a new process and reads current settings. Restarts keep the
installed package version; [package upgrades](#upgrade-a-package) are explicit operator actions. Development
wrapper restarts are described in the [developer guide](../development.md#development-restart-wrapper).

### Setting-by-setting expectations

When each setting's change takes effect:

- `TERMINAL_ARTIFACT_CLEANUP_INTERVAL_SECONDS` — next Python start, like the settings below, and the restart also
  starts a fresh due gate: the cadence is held in memory, so with no window set the run that comes back is owed a
  pass at once rather than at the end of an interval it cannot remember. A repeated pass reads the host again,
  rediscovers what is still there, and has no result for a candidate with nothing left.
- `TERMINAL_ARTIFACT_CLEANUP_WINDOW`, `TERMINAL_ARTIFACT_CLEANUP_TIMEZONE` — next Python start, where both are
  validated again: a malformed window, or a blank or unresolvable timezone beside a set one, stops that start. The
  restart also forgets which window was spent: a run that comes back outside the window waits for the next one, and
  one that comes back inside it may repeat that night's pass.
- `POLL_INTERVAL`, `AGENT_TIMEOUT`, `REVIEW_TIMEOUT`, `SHUTDOWN_GRACE_SECONDS`, `MAX_REVIEW_ROUNDS`,
  `MAX_CONFLICT_ROUNDS`, `MAX_RETRIES_PER_DAY`, `MAX_ADDED_LINES`, `DEV_SESSION_MAX_RESUMES`,
  `MAX_AGENT_RUNS_PER_ISSUE`, `IN_REVIEW_DEBOUNCE_SECONDS`, `DECOMPOSE`, `SQUASH_ON_APPROVAL`,
  `PR_REF_IN_SUBJECT`, `EXPOSE_TRACKED_REPOS`, `VERIFY_COMMANDS`, `VERIFY_TIMEOUT`, `LOG_DIR`, `EVENT_LOG_PATH`,
  `ANALYTICS_LOG_PATH`, `ANALYTICS_RETENTION_DAYS`, `TRACK_SKILL_TRIGGERS`, `TRAJECTORY_LOG_PATH`,
  `TRAJECTORY_RETENTION_DAYS`, `REPO` / `REPOS` / `TARGET_REPO_ROOT` / `BASE_BRANCH` / `REMOTE_NAME`, `HITL_HANDLE`,
  `ALLOWED_ISSUE_AUTHORS` — next Python start
- `WORKTREES_DIR` — next Python start. Left unset, it follows the first `REPOS` entry, or `TARGET_REPO_ROOT` without
  `REPOS`, so an edit that changes either can move it: set it explicitly before such an edit on a host with issues in
  flight ([default](../configuration.md#workspace-and-agent-identity))
- `ANALYTICS_DB_URL` — next analytics sync invocation and dashboard launch
  ([operator sync commands](../observability/analytics-database.md#operator-workflow),
  [developer dashboard commands](../development.md#analytics-sync-and-dashboard)).
  The value is parsed once when the analytics settings holder is first imported, so a browser reload is not enough —
  relaunch Streamlit. The polling loop does not read this setting.
- `DASHBOARD_PARALLEL_READS` — next developer analytics dashboard launch.
  The value is parsed once per process, on the first render's import of the read-mode owner.
- `MAX_PARALLEL_ISSUES_PER_REPO`, `MAX_PARALLEL_ISSUES_GLOBAL` — next Python start. Per-`REPOS` `parallel_limit`
  overrides take precedence over `MAX_PARALLEL_ISSUES_PER_REPO`.
- `WORKFLOW_TRANSITION_GUARD` — next Python start (parsed at config import).
- `DEV_AGENT`, `DECOMPOSE_AGENT` — next Python start, **except** for issues whose pinned state already names a
  `dev_agent` / `decomposer_agent` / `question_agent` / `discussion_agent` — those keep the pinned spec until the
  issue reaches `done` or `rejected`
- `REVIEW_AGENT` — next reviewer spawn after the next Python start (not pinned per issue)
- `GITHUB_TOKEN` — not loaded from `.env`. Update the process environment or rewrite the token file before the next
  start: the one `ORCHESTRATOR_TOKEN_FILE` names, or else each configured repository's own
  `~/.config/<owner>/<repo>/token`, which `chipping-orchestrator set-token <owner>/<repo>` replaces once the new token
  reaches the repository
- `ORCHESTRATOR_BASE_BRANCH` — developer source wrappers capture this before the restart loop, so editing it requires
  restarting the wrapper itself ([developer guide](../development.md#development-restart-wrapper)). The Python
  process picks it up on the same next start. An installed package
  [never uses it](../configuration.md#cadence-and-budgets).
