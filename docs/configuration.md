---
description: >-
  Every chipping-orchestrator setting and its default: the GitHub token, target repositories, agent commands, budgets,
  the verification gate, and parallelism.
---
# Configuration reference

All settings load from a `.env` file ([which one](#where-env-is-read)) or the process environment.
[`.env.example`](../orchestrator/service/.env.example) is the basic template: `REPOS` and the few other settings a
first run needs, for one repository or several ([basic setup](#basic-setup)).
[`.env.example.advanced`](../orchestrator/service/.env.example.advanced) carries optional operational overrides and
illustrative examples for opt-in settings, then the orchestrator-developer settings in a section of their own. Both
ship inside the package, under `orchestrator/service/`, so every installation carries the pair written for its own
version; [`../tests/repository/test_env_templates.py`](../tests/repository/test_env_templates.py) holds that split and
parses every `REPOS` value the basic template writes. This page and the two beside it are the source of truth — every
setting and every default lives on one of them, and both `.env.example*` files keep their inline comments terse and
link back for the full rationale.

The orchestrator keeps no configuration state of its own: every setting here selects backends and budgets at startup,
or names files/paths outside the repo. Per-issue state lives in the issue's pinned JSON comment on GitHub, beside the
one host-local quota retirement record an Antigravity developer launch arms
([operations](configuration/operations.md#running-more-than-one-poller)).

The companion pages carry what is read on its own rather than scanned for a value:

- [`configuration/observability.md`](configuration/observability.md) — the sink paths and retention windows, the
  analytics database URL, skill-trigger tracking, the dashboard read mode, and the dashboard quickstart.
- [`configuration/operations.md`](configuration/operations.md) — package installation, upgrades and rollback,
  container images, the agent container service and cutting repositories over to it, deploying without migration,
  continuous integration, documentation publishing, run modes, moving a repository between worktree roots, the systemd
  user service, and applying `.env` changes.
- [`configuration/external-storage.md`](configuration/external-storage.md) — where the analytics database, logs, and
  backups live outside a checkout, the migration that moves an existing deployment there with evidence, its rollback,
  and the operator confirmation that gates mounting the checkout.
- [`configuration/snapshot-capability-check.md`](configuration/snapshot-capability-check.md) — the
  disposable-repository check that proves a production token and its rulesets can create, fetch, verify, and delete
  the late split's snapshot refs, and what each failure means.

Each of their sections keeps a one-paragraph pointer at its place below, so a link written against this reference
still lands on the answer.

## Where `.env` is read

One `.env` file is read at startup, chosen by where the running package sits, and a value already in the process
environment wins over the file:

- **Installed package (every layout other than a source checkout)** — reads `~/.config/chipping-orchestrator/.env`,
  and never a `.env` beside the package in its environment's `site-packages` or in the launch directory.
- **Developer source checkout** — `.env` at the checkout's root, and no
  other. A checkout without one reads none. The package counts as running from a source checkout when its root —
  the directory holding the `orchestrator/` package, which an editable install leaves inside the checkout — is the
  top of a git checkout, an ordinary clone or a linked worktree, by the same check every
  [target](#developer-fallback-and-target-checks) passes, and carries a `pyproject.toml` naming
  `chipping-orchestrator`. Neither a repository enclosing that root nor the launch directory counts.

Source-checkout setup and launch commands are in the [developer guide](development.md).

The file's directory is only where settings come from: it is never a target repository, and the worktree root is
derived from the targets rather than from it. Both locations refuse the token keys
([GitHub Personal Access Token](#github-personal-access-token)).

## Basic setup

Install with `pipx install chipping-orchestrator`, then run `chipping-orchestrator init` at a terminal, from the top of
a local clone of the repository to manage. With no `.env` yet, `init` asks for the first setup one setting at a time
-- the clone, the repository and the branch pull requests target, its token, the GitHub logins the orchestrator takes
work from and those it mentions, the agents, and any further repository -- each offering a default where one can be
read, and each held to the check the setup commands below apply. Nothing is written until the last answer confirms
it; then the answers go to those commands' own code, in process, and `init` goes on to install the
[user service](#running-under-systemd-user-service) ([onboarding](configuration/operations.md#onboarding-with-init)).

The same first setup is written without any prompt, as a script or a host without a terminal needs, by naming a local
clone of the repository to manage and the GitHub logins the orchestrator takes work from:

```sh
chipping-orchestrator configure --clone /home/alice/src/acme-api --authors alice
```

`configure` writes `~/.config/chipping-orchestrator/.env` from the basic template the installed version carries in
its package. It reads the repository, its remote, and the branch pull requests target off the clone's GitHub remote,
sets `ALLOWED_ISSUE_AUTHORS` and `HITL_HANDLE` to the authors and the agent roles to the template's own routing, and
appends an absolute `LOG_DIR` outside the pipx environment. `--repo`, `--base-branch`, `--notify`, `--dev-agent`,
`--review-agent`, and `--decompose-agent` replace those defaults; `--authors` has none, since it decides whose issues
and comments the orchestrator trusts. Every answer is checked before anything is written, and an existing `.env` is
never overwritten, so the file survives upgrades and rollbacks. The
[package setup instructions](#package-installation-upgrades-and-rollback) cover the options and refusals, and saving
the `.env.example` and `.env.example.advanced` the installed version carries for later comparison. The orchestrator's
own repository does not need to be cloned; [source setup](development.md#source-checkout-setup) is for developers.

The file `configure` writes is edited like any other. `REPOS` names what to manage, one
`owner/name|target_root|base_branch` entry per repository ([syntax](#repos-syntax)): the repository on GitHub, the
absolute path to the top of an existing local clone of it, and the branch its pull requests target. One repository
is one entry:

```dotenv
REPOS=acme/api|/home/alice/src/acme-api|main
```

Several repositories are several entries, separated by `;` because the `.env` loader reads each value from one line.
[`add-repo`](#adding-a-repository-with-add-repo) adds each one after the first to that line:

```dotenv
REPOS=acme/api|/home/alice/src/acme-api|main;acme/web|/home/alice/src/acme-web|master|upstream|2
```

The second entry also sets both optional fields: `upstream` is the git remote in that clone that points at `acme/web`,
and `2` lets two `acme/web` issues run at once. `ALLOWED_ISSUE_AUTHORS` ([required](#required)) and `HITL_HANDLE`
sit beside it, and every entry needs a token — a file at `~/.config/<owner>/<name>/token` each, which
`chipping-orchestrator set-token <owner>/<name>` proves and writes ([storing a token](#storing-a-token-with-set-token)),
or one `GITHUB_TOKEN` exported for all of them in a foreground run, which [`check`](#checking-a-setup) does not read
([resolution order](#github-personal-access-token)). Worktrees go under
`wt-orchestrator` beside the first entry's clone unless `WORKTREES_DIR` says otherwise
([workspace](#workspace-and-agent-identity)).

Nothing else is needed. [`.env.example.advanced`](../orchestrator/service/.env.example.advanced) holds optional
operational settings, each documented below, and closes with the orchestrator-developer settings `REPO`,
`TARGET_REPO_ROOT`, `BASE_BRANCH`, and `REMOTE_NAME`. Those are for working on the orchestrator itself from its source
checkout, against its own repository by default ([developer fallback](#developer-fallback-and-target-checks)), and are
ignored whenever `REPOS` is set.

### Adding a repository with add-repo

`add-repo` adds one more repository to the `.env` that [`configure`](#basic-setup) wrote, without any prompt; its token
is stored the same way as the first one's:

```sh
chipping-orchestrator set-token acme/web
chipping-orchestrator add-repo --clone /home/alice/src/acme-web
```

It reads the rest of the entry off the clone with the [defaults](#setup-checks-and-clone-defaults) `configure` uses,
and adds it at the end of the `REPOS` line the settings are read from. That is the first `REPOS` line in the file:
the loader keeps the first value it reads for a key, so a second `REPOS` line would be ignored, and `add-repo` never
writes one. Only that line changes. Its value is written back unquoted, without the blanks at either end that each
entry is read without anyway, and with the new entry joined by `;`; every other line, comment, and line end stays as
it was, a commented-out `REPOS` example and any later `REPOS` line included. The first entry stays first, so the
default [`WORKTREES_DIR`](#workspace-and-agent-identity) beside its clone does not move. The file is written whole with
mode 0600, replacing the one read, or the file a symlink there leads to, which keeps the link.

Only `--clone` is required; each other option replaces a default:

- `--repo OWNER/NAME` and `--base-branch BRANCH` — as for `configure`.
- `--remote NAME` — the clone's remote that points at the repository, in place of the one found; the base branch then
  defaults to that remote's default branch, and the entry records the remote when it is not `origin`.
- `--parallel N` — how many of the repository's issues run at once, a whole number of at least 1. The fields are
  positional, so the remote is written in front of it, `origin` included.

`add-repo` exits 1 with one message on stderr, having written nothing, when it runs from a source checkout; when
`~/.config/chipping-orchestrator/.env` does not exist, naming `configure`, or sets no `REPOS`; when an answer is
refused or the entry cannot carry it, with the message `configure` prints for the options the two share; and when
`REPOS` already lists the repository, compared without regard to case. It writes no token and loads no configuration.
A service reads `REPOS` only as it starts, so an `add-repo` that succeeds asks the user manager whether the
[service](#running-under-systemd-user-service) is active, and if it is, says to run `chipping-orchestrator restart`. A
foreground `run` reads the entry at its next start.

### Checking a setup

`check` answers whether the systemd user service could run on a setup, judged in the environment the service runs
with. It exits 0 with one line on stdout when it could, and otherwise 1 with one line on stderr per problem:

```sh
chipping-orchestrator check          # the settings, tokens, and agents, then one GitHub call per repository
chipping-orchestrator check --local  # the same without any GitHub call
```

A user service does not inherit the login shell's environment, so `check` takes only `HOME`, `USER`, and `PATH` from
the shell it runs in, and of `PATH` only the absolute entries: an empty or relative entry names a directory relative to
wherever a command runs, and the service runs in its home. Everything else comes from where the service reads it,
settings from the [`.env` it loads](#where-env-is-read) and tokens from the
[token files](#github-personal-access-token), so an exported `GITHUB_TOKEN`, `REPOS`, `ALLOWED_ISSUE_AUTHORS`,
`CLAUDE_BIN`, `CODEX_BIN`, `AGY_BIN`, `ORCHESTRATOR_SKIP_DOTENV`, or any other setting cannot make it pass where the
service would fail. The settings are resolved in a fresh interpreter started with that environment and in that home,
as the service's own process starts. A package running from its own source checkout reads that checkout's `.env`
instead, so `check` refuses to run from one, with the refusal [setup](#setup-checks-and-clone-defaults) gives it; the
checkout is told apart in that same interpreter, by the call the settings choose their `.env` with, so no git setting
the shell exports can hide it. Otherwise `check` reports:

- settings that do not resolve, as a start reports them, every [target](#developer-fallback-and-target-checks) that
  is not a checkout named at once; nothing else is checked then;
- an `ALLOWED_ISSUE_AUTHORS` that names nobody, with the refusal every launch makes ([required](#required));
- each `REPOS` entry without a token, naming the file it would be read from: `~/.config/<owner>/<name>/token`, or the
  one an `ORCHESTRATOR_TOKEN_FILE` in `.env` names; a file that exists but cannot be read is named with the error
  reading it raised;
- each agent binary a role runs that cannot be launched: the backend `DEV_AGENT`, `REVIEW_AGENT`, or `DECOMPOSE_AGENT`
  starts with, as the `CLAUDE_BIN`, `CODEX_BIN`, or `AGY_BIN` in `.env` names it, once per binary with every role that
  runs it. A bare name has to be an executable on that `PATH` and an absolute path an executable, while a relative
  path holding a directory, such as `./tools/claude`, is refused outright: each agent starts in its issue's worktree,
  which is where such a path would be read from.

Without `--local`, `check` then proves each token reads its repository with one read-only call per `REPOS` entry, the
call [`set-token`](#storing-a-token-with-set-token) makes. It is sent from that same interpreter, through the network
settings the service has, and the token never leaves it; a refusal names the repository and GitHub's answer. Neither
form polls an issue, writes a label, pinned state, or comment, or starts an agent, and a pass does not prove the
token's write permissions or an agent's login. The
[compatibility check](configuration/operations.md#check-compatibility-and-start) runs it beside the package version
and dependency checks before a start, and the [service's](#running-under-systemd-user-service) `start` and `restart`
run the local form themselves, in the environment and directory the service would get.

A warning the settings print as they load, such as for a token key found in `.env`, stops nothing and is not repeated,
and a check whose interpreter stops before it reports is one problem naming its exit status and the last line of its
error.

## Package installation, upgrades, and rollback

Install the published PyPI package with `pipx install chipping-orchestrator`. For unconstrained, unpinned installs,
upgrade with `pipx upgrade chipping-orchestrator` after stopping the poller and reviewing release notes. Confirm the
installed version matches the reviewed release before restarting. Constrained installs upgrade by repeating the
[pinned procedure](configuration/operations.md#pin-a-release-and-runtime-dependencies) with the new release's
constraints. The [operator instructions](configuration/operations.md#package-installation-upgrades-and-rollback) cover
saving the templates the installed version carries, checks, backups, upgrades, rollback, optional runtime constraints,
and migration from v0.13.0's dedicated venv. Installed packages use `~/.config/chipping-orchestrator/.env` and the
explicit `REPOS` targets above. Review release notes and compare both versions' templates before changing settings:
local overrides, changed defaults, and validation rules can affect both the upgrade and a later rollback. Package
changes are initiated by the operator.

The [v0.17.0 upgrade notes](release-timeline.md#v0170) cover optional container deployment, the new Codex reviewer
park, and changes to cost estimates and trajectory storage. v0.17.0 accepts v0.16.0 pinned state and keeps the
analytics schema. The analytics database's Compose file requires an absolute `POSTGRES_DATA_DIR`. Follow the
[external storage procedure](configuration/external-storage.md#migrating-an-existing-deployment) to move an
existing database and logs out of the checkout.

Upgrading from v0.15.0 or earlier also changes the review and fix prompts. The
[v0.16.0 upgrade notes](release-timeline.md#v0160) cover the text the analytics log collects, per-request usage
on trajectory records, and the one feedback post an interrupted handoff can repeat.

Upgrading from v0.14.0 or earlier also crosses the v0.15.0 boundary. The
[v0.15.0 upgrade notes](release-timeline.md#v0150) cover the required version-1 pinned state, current-format
boundaries, final documentation handoff, usage accounting, and analytics schema update. Pinned records written by
v0.14.0 lack `schema_version: 1` and cannot resume under v0.15.0 or later; use
[deploying without migration](#deploying-without-migration) before restarting. Existing analytics databases need
their schema reapplied and daily rollup rebuilt before the new sync or dashboard reads them.

Upgrading from v0.13.0 or earlier also moves polling to `chipping-orchestrator run`:
the bare command prints help and exits 0, so a launch line, script, or hand-written unit's `ExecStart` that runs it
needs `run` appended before the upgraded package starts. The
[upgrade warning](configuration/operations.md#upgrade-a-package) covers the unit and a rollback.

The [v0.14.0 upgrade notes](release-timeline.md#v0140) cover those command and service changes, packaged templates,
verification recovery, and the earlier Claude output-token correction. For upgrades from
v0.12.0, also read the [v0.13.0 notes](release-timeline.md#v0130) on the required author allowlist, installed targets,
Poetry migration, worktree paths, and the report and verification contracts.

A version that cannot read the live workflow state is deployed as [below](#deploying-without-migration), and returning
an older version to state a newer one wrote is not a supported procedure for this release.

## Container images

The root `Dockerfile` builds, from a checkout and without credentials, an `agent` image that runs
`chipping-orchestrator run` beside Git, ripgrep, and pinned Linux releases of Codex, Claude Code, and Antigravity, and a
smaller `runtime` image with the installed package alone, both as a non-root account whose UID and GID are build
arguments. A container upgrades by rebuilding its image and being recreated from it, never by following the checkout.
The [container image runbook](configuration/operations.md#container-images) covers the build, the account's IDs, the
CLI pins, provenance, rebuilds and rollback, installing a published release instead, and images derived for a
target's toolchain, such as Poetry for this repository or Swift. The agent's home is a named volume that keeps the
CLIs' sign-ins, histories, and caches across containers; the
[sign-in runbook](configuration/operations.md#signing-the-agent-clis-in-in-a-container) provisions it, signs Codex,
Claude Code, and Antigravity in to their accounts from a setup shell that never polls, and covers what the daemon's
start refuses, backups, reauthentication, and each provider's limits. The
[service runbook](configuration/operations.md#running-the-agent-container-as-a-service) runs the agent image as a
contained Compose service: one project directory and the external logs leaf as its only writable host paths, beside
each repository's token file bound read-only on its own where the repositories read token files, a read-only root
without capabilities, bounded resources, an executable `/tmp`, and a bridge whose outbound policy the operator
installs from an example and verifies with reachability probes. The same settings file names the repositories it polls,
its worktree root, logs and sinks, issue authors, and verification commands, and the runbook covers starting,
recreating, and rolling it back, and [cutting a repository over](configuration/operations.md#cutting-a-repository-over)
between a host poller and a container in either direction. The `runtime` image runs the deployment's
[scheduled analytics sync](observability/analytics-database.md#scheduled-sync-in-a-container): a one-off Compose
service of its own that a cron launcher starts against the existing analytics database, mounting only the external logs,
read-only, and the database's password file.

## Deploying without migration

A build that cannot read the work the running pollers own -- a package version or source commit that no longer reads
a format some issue, record, or artifact still carries -- is deployed without migration, under the policy
[C-03](contracts.md#c-03-persisted-and-externally-consumed-formats) sets: nothing converts the earlier state, no final
0.x release has to run first, and the work the selected build cannot read does not resume. Take an inventory of the
pollers, their supervision and updates, the selected version or commit, the repositories and `WORKTREES_DIR`, and the
issues, pull requests, branches, worktrees, and recovery records they own.
Stop and hold every poller with its agents, supervisor, and updates; exclude or retire what the selected build cannot
read, among them every issue whose pinned comment carries no integer `schema_version` of `1` -- every one a build
predating that field wrote, which the selected build refuses and leaves as it stands -- and old issues with no pinned
comment that would look like fresh pickup, since an obsolete bare label on one is not authoritative state and nothing
migrates it; keep pinned comments, branches, worktrees, host records, and the audit log for manual disposition; then
install, check, and start the selected build deliberately. The package and source-checkout steps, and the three
procedures this release does not support, are in
[`configuration/operations.md#deploying-without-migration`](configuration/operations.md#deploying-without-migration).

## Required

- `GITHUB_TOKEN` — default _(required, env-only — not read from `.env`)_. fine-grained personal access token.
  A token written into `.env` is ignored with a warning at startup.
- `REPOS` — default _(unset)_, required for an installed package. the repositories to manage, one
  `owner/name|target_root|base_branch` entry each ([syntax](#repos-syntax)), every `target_root` a local
  git checkout. Unset or blank, an installed package exits with status 1 before any GitHub call; only a source
  checkout falls back to the [developer settings](#developer-fallback-and-target-checks). The analytics sync given both
  its JSONL path and its database URL replays without it
  ([analytics settings](configuration/observability.md#settings)).
- `ORCHESTRATOR_TOKEN_FILE` — default `~/.config/<owner>/<repo>/token` for each configured repository. path to one
  personal access token file that answers for every repository (used when `GITHUB_TOKEN` is not in env)
- `HITL_HANDLE` — default `geserdugarov`. comma-separated GitHub logins to @-mention when a human is needed
- `ALLOWED_ISSUE_AUTHORS` — default _(required)_. comma-separated GitHub logins the orchestrator takes work and
  comments from; what it gates is under [agent roles](#agent-roles). While it names nobody — unset, empty, or left
  empty once blanks, commas, and leading `@` are stripped, such as `,,` or `@` — every launch mode, `--once`
  included, exits with status 1 before any GitHub call or agent launch, printing `ALLOWED_ISSUE_AUTHORS must contain
  at least one GitHub login. Configure it before starting the orchestrator, for example:
  ALLOWED_ISSUE_AUTHORS=alice,bob`

### GitHub Personal Access Token

`GITHUB_TOKEN` is the fine-grained personal access token the orchestrator uses for every GitHub call. Required scopes on
the target repository:

- **Contents** — read/write (worktree branches and squash commits)
- **Issues** — read/write (label transitions, pinned-state comments, `HITL_HANDLE` @-mentions)
- **Pull requests** — read/write (opening PRs and posting PR comments; the orchestrator never merges PRs)
- **Metadata** — read-only (issue / PR enumeration)

Create the personal access token at <https://github.com/settings/personal-access-tokens>.

The token is deliberately NOT loaded from `.env`. The implementer agent runs in a sibling worktree with sandbox bypass,
so anything readable inside `REPO_ROOT` (including `.env`) is recoverable by a prompt-injected agent via a relative-path
read like `cat ../chipping-orchestrator/.env`. `GITHUB_TOKEN` (and the aliases `GH_TOKEN`, `GITHUB_PAT`,
`GH_ENTERPRISE_TOKEN`, `GITHUB_ENTERPRISE_TOKEN`, `GIT_TOKEN`) found in either [`.env` location](#where-env-is-read)
is logged-and-skipped at startup.

Token resolution order, for each configured repository — every `REPOS` entry, or the developer fallback's `REPO` when
`REPOS` is unset:

1. `GITHUB_TOKEN` exported in the orchestrator's launch environment, unless blank, for every repository alike.
2. `ORCHESTRATOR_TOKEN_FILE`, when set: one file for every repository alike.
3. The file at `~/.config/<owner>/<repo>/token`, path derived from that repository's own `owner/name`. A `REPOS`-only
   setup therefore needs one file per entry and no `REPO`. Pick a path the agent worktree cannot reach via known
   relatives, and `chmod 600` it; [`set-token`](#storing-a-token-with-set-token) writes this one owner-only.

The GitHub client and the git fetch and push each resolve their repository's token when they need it. Startup also
resolves every configured repository's token once, so the stderr and command output the orchestrator surfaces mask
each of them, file-backed ones included. [`check`](#checking-a-setup) resolves them the same way in the service's
environment, where nothing is exported: only an `ORCHESTRATOR_TOKEN_FILE` set in `.env` and the per-repository files
answer there.

#### Storing a token with set-token

`set-token` writes a repository's token file, the third source above, after proving the token reaches the repository:

```sh
chipping-orchestrator set-token acme/api              # on a terminal: paste the token at the hidden prompt
chipping-orchestrator set-token acme/api < token.txt  # in a script: pipe or redirect the token in
```

The token is read from standard input, never from an argument, since arguments land in shell history and the process
list. A command line naming `set-token` that cannot be parsed — a further argument, an option such as `--token=...`,
or a value given to a flag that takes none, anywhere on the line, the command's own flags and those before it alike —
is refused with status 2 without any of it printed back, and a repository that is not written `owner/name` is refused
with status 1 without being quoted, since either may be the token; `--help` and `--version` still answer. The
repository is held to the [setup check](#setup-checks-and-clone-defaults) before anything is read, so a mistyped one
asks for no token. At a terminal the prompt does not echo, and a terminal whose echo cannot be turned off is refused
with status 1 before anything is read from it. The blanks and line ends around the token are dropped, and input that
is then not one run of visible ASCII — two tokens, or text around one — is refused without being quoted.

The proof is one read-only call, `GET /repos/<owner>/<name>` on `api.github.com`, made with Python's standard library
and without loading any configuration, so it works before `.env` exists. It shows the token is valid and can read the
repository, not that it holds the write permissions listed above. A redirect is refused rather than followed, so the
token goes to no other host, and a renamed or transferred repository is asked for under its current name. A refusal
names GitHub's status and message, with the token masked: 401 for a mistyped, expired, or revoked token, 403 when
GitHub refuses it access, its message saying why, 404 for a repository the token cannot see, and GitHub being
unreachable.

A proved token is written to `~/.config/<owner>/<name>/token`, replacing any token there. The file is mode 0600 in a
directory made 0700 even where a looser one already stood, and an owner directory or `~/.config` it has to create is
made 0700 too; each mode is set outright, whatever the umask. The file is written whole beside the old one and renamed
over it. Empty input, a terminal that cannot hide the token, a refused token, an unreachable GitHub, and a write that
fails before that rename each exit 1 and leave an existing token as it was; Ctrl+C at the prompt exits 130 and writes
nothing. `.env` is never touched, and an exported `GITHUB_TOKEN` that is not blank, or an exported
`ORCHESTRATOR_TOKEN_FILE`, still answers in front of the file it writes.

At first setup, `init`'s [onboarding](configuration/operations.md#onboarding-with-init) asks for each repository's
token the same way: at a hidden prompt, offering a non-empty exported `GITHUB_TOKEN` by name as its default, held to the
same shape and proved with the same call. It keeps the token in memory until its last question is answered yes, then
writes it with `set-token`'s own code; a token file already in place is kept without asking.

## Target repository

`REPOS` names the repositories to manage, one entry each, for a single repository as for several, and an installed
package requires it ([basic setup](#basic-setup)). The single-repo quartet `REPO` / `TARGET_REPO_ROOT` /
`BASE_BRANCH` / `REMOTE_NAME` is the developer fallback, kept in the developer section of
[`.env.example.advanced`](../orchestrator/service/.env.example.advanced): read only while `REPOS` is unset and the
package runs from a source checkout, and ignored whenever `REPOS` is set
([which targets a start selects](#developer-fallback-and-target-checks)).

- `REPOS` — default _(unset)_. the managed repositories, entries separated by newlines or `;`
- `REPO` — default `chippingway/chipping-orchestrator`. developer fallback: `owner/name` of the single repo to manage
- `TARGET_REPO_ROOT` — default `REPO_ROOT` (self-bootstrap). developer fallback: path to the local clone of `REPO` —
  worktrees are `git worktree add`-ed from here
- `BASE_BRANCH` — default `main`. developer fallback: branch PRs target
- `REMOTE_NAME` — default `origin`. developer fallback: git remote in `TARGET_REPO_ROOT` that points at `REPO` on GitHub

<a id="multi-repo-repos-syntax"></a>

### `REPOS` syntax

Each entry is `owner/name|target_root|base_branch` — the repository on GitHub, the path to the top of its local clone,
and the branch its pull requests target — with two optional trailing fields:

- fourth `|remote_name` — defaults to `origin`;
- fifth `|parallel_limit` — defaults to `MAX_PARALLEL_ISSUES_PER_REPO`. Positional: to override `parallel_limit` you
  must also write the `remote_name` (use `origin` explicitly to keep the default).

Write `target_root` as an absolute path: `~` and `$HOME` are not expanded, and a relative path is read against the
launch directory. Entries are separated by `;` or newlines, and blank entries and entries starting with `#` are
skipped. The `.env` loader reads each value from a single line, so a `.env` separates them with `;`; a value exported
in the process environment may use either:

```dotenv
REPOS=acme/api|/srv/clones/acme-api|main;acme/web|/srv/clones/acme-web|master|private|2
```

Validation happens at import — a malformed entry, empty owner/name, empty base branch, empty `remote_name`, a
non-integer or non-positive `parallel_limit`, or a duplicate slug aborts startup with a clear error. Once every entry
has parsed, each `target_root` has to be a git checkout ([target checks](#developer-fallback-and-target-checks)).

Each repo can have its own personal access token at `~/.config/<owner>/<repo>/token`, or a single `GITHUB_TOKEN` or
`ORCHESTRATOR_TOKEN_FILE` covering every listed repo. Worktrees are namespaced `WORKTREES_DIR/<owner>__<name>/issue-N`
under the [one shared root](#workspace-and-agent-identity) and PR branches are
namespaced `orchestrator/<owner>__<name>/issue-N`, which keeps two repos with the same issue number apart on disk and on
the branch ref unless their slugs derive one name ([shared clones](configuration/operations.md#what-it-looks-for)) —
important when several `REPOS` entries share a `target_root` (e.g. one local clone with multiple
remotes), where git would otherwise refuse to check the same `orchestrator/issue-N` ref out in two worktrees. Every
issue works the namespaced forms only. An issue whose pinned record names a pull request with no branch beside it, or
pins the flat `orchestrator/issue-N` or any other name, is refused before any checkout, agent launch, or push, with
nothing derived in its place ([branch refusal](state-machine/labels-and-state.md#branch-refusal)). Artifact ownership
and cleanup recognize the namespaced forms only too: a flat `orchestrator/issue-N` branch or `WORKTREES_DIR/issue-N`
checkout is never attributed to a repository, and no terminal, late-split, or scheduled cleanup deletes one
([artifact ownership](security.md#scheduled-artifact-reclamation)).

Slugs whose repo name contains `..` or ends in `.lock` (both rejected by `git check-ref-format`) or in `.` get an extra
`__h<16-hex>` suffix on the branch segment so two distinct slugs that would otherwise collapse to the same form (e.g.
`owner/foo.lock` and `owner/foo_lock`) stay on distinct branches. The worktree directory keeps the readable
`<owner>__<name>` form because filesystems tolerate these characters; only the branch ref carries the hash.

### Setup checks and clone defaults

The setup code an installed package carries, under [`orchestrator/service/`](architecture/platform-modules.md#the-map),
checks every answer before it writes anything and reads the rest of a `REPOS` entry off the clone. Each check refuses
with one message, the same whether the answer came from an option or a prompt, and none of it loads this
configuration, so it answers on a host with no `.env` at all. `configure` ([basic setup](#basic-setup)) and `add-repo`
([adding a repository](#adding-a-repository-with-add-repo)) apply them, naming the option of an answer its field's own
check refused. An answer the clone itself contradicts, such as a remote it does not have, is refused by a message
naming the clone, not the option.
`init`'s [onboarding](configuration/operations.md#onboarding-with-init) applies them at its prompts,
printing each refusal beneath the question and asking it again. These rules are stricter than what the settings
accept from a hand-edited `.env`, which is read as described above.

- **Clone** — the top of a local clone or linked worktree, by the same check every
  [target](#developer-fallback-and-target-checks) passes. `~` is expanded, a `~user` naming no account is refused,
  and only a path still relative after that is read against the current directory, so an absolute path does not
  depend on it, while a relative one under a directory since removed is refused. A `..` steps to the parent of
  wherever the path so far leads, as the filesystem does, so `link/../api` beside a symlink into another directory is
  the clone beside the link's target, and it steps out only of a directory that is there: `api/missing/..` and
  `api/README.md/..` are refused with the error the lookup itself raises. A symlink before a `..` is written as where it
  leads, even where that `..` only undoes a directory after it, as in `link/docs/..`; one after the last `..` stays as
  typed, and the path written holds no `..`.
- **Repository** — `owner/name` in the characters GitHub allows: letters, digits, and `-` in the owner, and `.` and
  `_` besides in a name that is not `.` or `..`.
- **Base branch** — a name git allows for a branch, by the rules of `git check-ref-format --branch`: no blank, control
  character, `~`, `^`, `:`, `?`, `*`, `[`, or `\`, no `..` or `@{`, no component beginning with `.` or ending in
  `.lock`, no leading `-` or `/`, and no trailing `.` or `/`. `HEAD` and `@`, which git reads as `HEAD`, are refused
  too, so `feature branch` never reaches an entry.
- **Token** — one run of visible ASCII once the blanks around it are dropped, refused without being quoted;
  [`set-token`](#storing-a-token-with-set-token) and onboarding also prove it reads the repository before writing it.
- **Logins** (`ALLOWED_ISSUE_AUTHORS`, `HITL_HANDLE`) — at least one GitHub login, separated by commas, with a leading
  `@` dropped and repeats kept once, as the settings read them. A login is accepted as letters, digits, and `-`, with an
  optional `[bot]` suffix, so `alice bob` is refused rather than kept as one login nobody has.
- **Agents** — `claude`, `codex`, or `agy`, with an executable of that name on the `PATH` it is checked against.
- **Remote** — a name that is not blank, and one of the clone's own remotes.
- **Parallel limit** — a whole number of at least 1, the limit a `REPOS` entry is held to.

Unless an answer gives them, the repository, the remote, and the base branch come from the clone itself, read locally
with nothing fetched:

- The remote is `origin` when its URL names a repository on GitHub, otherwise the only remote that does, and the
  entry then records that remote's name. A URL is read after any `insteadOf` rewrite, in these forms for `github.com` —
  `https://`, `http://`, `git://`, `ssh://` and its `git+ssh://` and `ssh+git://` spellings, and
  `github.com:owner/name` with or without a `user@` in front — and in the SSH forms on
  `ssh.github.com`, GitHub's endpoint on port 443. A host alias out of the SSH config names no repository. Several
  candidates with no `origin` among them, or none, are refused rather than guessed.
- A repository given outright selects the remote naming it. Where none does, an `origin` whose URL names no GitHub
  repository, such as an SSH host alias, stands for it; one naming another GitHub repository does not.
- The base branch is the remote's default branch as the clone recorded it, `refs/remotes/<remote>/HEAD`, which
  `git clone` sets, and otherwise the branch checked out. A detached `HEAD` with nothing recorded needs the branch
  given.

The entry is written in the fewest fields that carry it: the remote field only when the remote is not `origin` or a
parallel limit follows it, so a clone that reaches GitHub through `upstream` is recorded as
`owner/name|path|branch|upstream`. A field this syntax would split or strip — one holding `|`, `;`, or a line break,
or blanks at either end — is refused, under the option answering for it: `--clone` for the path, `--base-branch`
for a branch whether given or read off the clone, since another one given there replaces it, and `add-repo`'s
`--remote` for a remote it names.

Setup uses the installed package's own locations under the home it runs with: settings in
`~/.config/chipping-orchestrator/.env`, the file an installed package reads
([where `.env` is read](#where-env-is-read)), and logs in `~/.local/state/chipping-orchestrator/logs`. A package
running from a source checkout reads its own `.env` instead, so setup that writes the installed file, and the
[check](#checking-a-setup) of what an installed service reads, refuse to run from one and point at the checkout's
[developer guide](development.md#source-checkout-setup) and `run.sh`.

### Developer fallback and target checks

Which targets a start selects depends on where the running package sits ([source or installed](#where-env-is-read)):

- **`REPOS` set** — its entries, in either layout. The developer settings are ignored, so a leftover
  `TARGET_REPO_ROOT` that is not a checkout does not stop the start.
- **`REPOS` unset or blank, source checkout** — the developer fallback: one repository, `REPO`, cloned at
  `TARGET_REPO_ROOT`, which defaults to the orchestrator's own checkout.
- **`REPOS` unset or blank, installed package** — none. The start exits with status 1 on an error that begins
  `orchestrator: REPOS is unset, and an installed package has no default target`. `REPO`, `TARGET_REPO_ROOT`, the
  package's location, and the launch directory are never a target there, and the user-location `.env` names targets
  only through the `REPOS` it carries.

Every selected target then has to be a directory git itself opens as the top of a working tree: an ordinary clone,
or a linked worktree whose `.git` file names its git directory. The answer is git's own, because whether git opens a
checkout depends on rules that change from one git version to the next. That covers the `gitdir:` format, a valid
`HEAD`, a config git can parse (continued lines included), a repository format and extensions this git supports, and a
`core.bare` that leaves a working tree. Startup runs this in each target, read-only:

```sh
git --git-dir=<target>/.git rev-parse --is-bare-repository --show-toplevel
```

It uses the launch environment the way the orchestrator runs a plain git command, minus the variables that would point
git at another repository (`GIT_DIR`, `GIT_WORK_TREE`, and the like). Git is handed the target's own `.git` rather than
left to discover one, so a repository around the target is never asked, even one whose `core.worktree` names the target.
A directory without a `.git` of its own is only asked whether it is itself a bare repository, which decides how its
refusal reads. Naming the repository that way skips the one check git makes only on discovery — that the checkout
belongs to the user running git, or that `safe.directory` trusts it — so a target that passes is asked once more, with
`git rev-parse --show-toplevel` run inside it. With its own `.git` already proved whole, that discovery stops there, and
it refuses exactly the checkouts git would refuse every later command in. A target passes when git names that directory
as the top of its working tree and opens it from inside. The configuration still imports nothing from the git layer: it
starts `git` as a program, so `git` has to be on `PATH`.

A missing path, a file, a plain directory (one inside a checkout, or one a surrounding repository claims as its work
tree, included), a bare repository (a clone configured bare included), a checkout another user owns that no
`safe.directory` entry trusts, and anything else git refuses to open are refused. A refusal exits with status 1 and
names every unusable target at once, one line each, with the setting it came from, its path, and its repository; for a
target git refuses, the first line of git's own error follows in parentheses:

```text
orchestrator: REPOS target /srv/clones/acme-web for 'acme/web' does not exist; point it at a local clone or linked worktree of acme/web
```

Both checks run while the configuration is imported, after `REPOS` has parsed and before a launch in any mode connects
or touches anything: no GitHub client is connected, no label is bootstrapped, nothing is polled, and no maintenance
pass runs until every selected target has passed.

## Agent roles

The first token of each role spec selects the backend (`codex` / `claude` / `agy`); remaining tokens are forwarded
as backend-CLI args (model, reasoning effort, etc.). See
[`workflow/command-specs.md`](workflow/command-specs.md) for the spec format, in-flight session lock, and full
examples.

- `DEV_AGENT` — default `claude`. implementer command spec
- `REVIEW_AGENT` — default `codex`. reviewer command spec
- `DECOMPOSE_AGENT` — default `claude`. decomposer command spec (validated even when `DECOMPOSE=off`); also drives the
  `question` and `discussion` stages
- `DECOMPOSE` — default `on`. enable the `decomposing` stage; `off` reverts to the legacy
  "no label → `workflow:implementing`" pickup, and sends an issue already sitting on `workflow:decomposing` the same
  way through that stage's own handler (once any half-finished split above it is settled) rather than spawning
  another decomposer. It also gates the **late size gate** below: with the switch off a clean committed candidate is
  published unmeasured — pushed from the checkout as it stands, with no reading taken, since the lease that push
  carries is what answers a remote somebody else moved. The one road it does not save that reading on is the one with
  no push behind it: a squash recovery that finds an interrupted rewrite never ran drops the record and hands the
  branch back unchanged, so it reads the pull request whatever this switch says rather than handing
  `workflow:documenting` a branch whose publication has left. What the switch decides in
  both directions is what
  ENTERS a decomposition, never what is already in one — a live late generation is adjudicated, cancelled, cleaned up,
  and restarted with the switch either way, and a candidate this issue already has a recorded generation for goes on
  being measured, because turning the switch off must not publish work nobody adjudicated. What it does not gate at
  all is the two operator-applied conversation labels: `question` and
  `discussion` still run on the decomposer's spec with `DECOMPOSE=off`, which is why that spec is validated either
  way
- `CODEX_BIN` — default `codex`. executable launched when a role's first token is `codex`; override only if `codex` is
  not on `$PATH`
- `CLAUDE_BIN` — default `claude`. executable launched when a role's first token is `claude`; override only if
  `claude` is not on `$PATH`
- `AGY_BIN` — default `agy`. executable launched for the Antigravity backend; override if it is not on `$PATH`.
  Give each of `CODEX_BIN`, `CLAUDE_BIN`, and `AGY_BIN` as a bare name found on `$PATH` or as an absolute path: an
  agent is started in its issue's worktree, so a relative path holding a directory is read from there, and
  [`check`](#checking-a-setup) refuses one
- `ALLOWED_ISSUE_AUTHORS` — default _(required; see [above](#required))_. comma-separated GitHub logins; only
  auto-pick-up unlabeled issues from those authors — the one path that runs an outsider's issue anyway is the restart
  of a cancelled late split, authorized by an operator removing `rejected`, a write only a repository's own people may
  make
  ([`configuration/operations.md`](configuration/operations.md#restarting-an-issue-whose-cycle-was-cancelled)) — and
  the per-tick sweep labels open PRs from anyone outside the list with
  `workflow:community_contribution` and @-mentions `HITL_HANDLE` once per PR (bot-authored PRs such as Dependabot are
  excluded via `user.type == "Bot"`, and an issue's own PRs — the token's own account's, and any on this repository's
  `orchestrator/` branches — are never swept, listed or not). It is also a comment trust boundary: comments from
  authors outside the list
  stay visible on GitHub but are dropped from the conversation text fed to every agent prompt
  (implement / review / documentation / decompose / question / discussion / conflict, the awaiting-human resumes, and
  the `in_review` / `fixing` PR-feedback loop), from the base-sync auto-rebase retry-unpark signal, and from the
  `user_content_hash` drift signal, so an outsider on a public repo cannot inject workflow-driving instructions into
  an agent, resume an awaiting-human session, retry a parked auto-rebase, reset the review-round cap via
  `/orchestrator add-review-rounds`, widen a spent lifetime agent-run allowance via `/orchestrator add-agent-runs N`,
  publish an oversized committed candidate unsplit via `/orchestrator authorize-oversized <commit>`,
  route `in_review` to `workflow:fixing` (or set its pending-fix bookmark), or
  shift the hash to re-trigger drift. Login comparison is case-insensitive, and on these prompt / resume /
  PR-feedback surfaces a Bot/App login is gated like any other author — excluded unless its login is on the list.
  One prompt keeps something the allowlist would drop: the `discussion` stage rebuilds the whole conversation for a
  round with no session to resume, and retains the orchestrator's *own* posted comments there — by the ids it recorded
  when it posted them — so a deployment that lists its humans and not the token's account still hands that agent both
  halves of the thread. No third-party comment is ever retained. See
  [`state-machine/delivery-stages.md`](state-machine/delivery-stages.md#user-content-drift-detection) for the
  full drift-hash filter list and
  [`security.md`](security.md#comment-trust-boundary-allowed_issue_authors) for the trust-boundary rationale

## Cadence and budgets

- `POLL_INTERVAL` — default `60`. seconds between polling ticks
- `CLOSED_ISSUE_SWEEP_EVERY_N_TICKS` — default `1`. how many ticks apart the closed-issue recovery sweep runs (see
  [GitHub rate limits](#github-rate-limits) below). The sweep issues one `GET …/issues?state=closed&labels=<L>` per
  canonical non-terminal workflow label the repository defines — the eight recovery labels plus the four cleanup ones,
  `workflow:decomposing` and `workflow:umbrella` where a late adjudication runs, and `workflow:ready` and
  `workflow:blocked` where an interrupted cancellation can be left — **per repo**; across many repos at a short
  `POLL_INTERVAL` that fixed cost dominates request volume and is the main driver of GitHub *primary* rate-limit
  (5000 req/hour/PAT) exhaustion. `1` runs it every tick (unchanged behavior). Raise it (e.g. `4`–`5`) on multi-repo
  deployments; the only cost is that an externally-merged/closed issue may take up to `N-1` extra ticks to finalize to
  `done`. The latency-sensitive open-issue poll always runs every tick. A closed `discussion` is the one issue the
  sweep keeps costing: with no plan PR published it waits the same `N-1` ticks to finalize to `rejected`, and with one
  still open it deliberately keeps its `discussion` label so the sweep goes on yielding it every pass until the humans
  decide that pull request — a verdict `N>1` therefore picks up that many ticks later as well. A closed snapshot
  owner behaves the same way: it keeps its `workflow:decomposing` / `workflow:umbrella` label, so the cleanup sweep
  revisits it every pass until its obligation ledger is fully reconciled, and `N>1` stretches how long a superseded
  branch or an unreclaimed snapshot ref survives by that many ticks. A closed owner whose pinned comment the build
  refuses is the exception: a close observed on it stays held in memory, so it gets a refused cleanup pass every tick
  whatever `N` is, until the comment is dealt with or the poller restarts.
- `DEPENDENCY_POLL_EVERY_N_TICKS` — default `5`. how many ticks apart the dependency walk of an **open**
  `workflow:blocked` / `workflow:umbrella` issue is due (see [GitHub rate limits](#github-rate-limits) below). Both
  handlers spawn nothing, but each can read every child of its waiting parent, so walking them every tick can spend
  GitHub requests on parents whose children have not moved. Counted on the same polls as
  `CLOSED_ISSUE_SWEEP_EVERY_N_TICKS` — the first poll is due and every Nth after it — and on the ticks between,
  an issue the poll reads on either label is dropped before the family / fan-out partition: no walk is submitted, and no
  worker client is minted for it. Two cases are submitted even then: an issue reopened while a close this process saw is
  still pending, for its cleanup, and a family-bucket issue whose label the poll could not read or read as another,
  which can be walked if its worker then reads either label.
  The cost is a wait of up to `N` ticks until the next walk is due, the one that can activate a child whose
  dependencies are `done`, complete a parent whose children all landed, or detect an umbrella's drift
  (a `workflow:blocked` issue's edit waits for its release to `workflow:ready` whatever the cadence). Due is not
  dispatched: where the scheduler refuses the family bucket on a due tick, as while an earlier one still runs, its walks
  wait for the next due tick.
  `workflow:decomposing`, unlabeled pickup, fan-out work, and a closed owner's cleanup keep their own cadence, and a
  due tick still serializes the whole family bucket. `1` makes the walks due every tick. Must be a positive integer; an
  invalid value aborts at startup.
- `AGENT_TIMEOUT` — default `1800`. wall-clock cap per agent invocation, seconds
- `REVIEW_TIMEOUT` — default (= `AGENT_TIMEOUT`). wall-clock cap per reviewer invocation, seconds
- `SHUTDOWN_GRACE_SECONDS` — default `30`. seconds after SIGTERM/SIGINT before the loop force-terminates in-flight
  agent subprocesses and hard-exits (`128 + signum`). Keep below the systemd unit's `TimeoutStopSec` (90s) so
  a `stop` or `restart` sees a clean stop instead of escalating to SIGKILL — without it the drain waits on in-flight
  workers bounded only by `AGENT_TIMEOUT` (1800s) or a blocking GitHub retry/backoff, which overruns the stop deadline.
- `TERMINAL_ARTIFACT_CLEANUP_INTERVAL_SECONDS` — default `86400` (a day). how long apart the terminal-artifact
  maintenance passes run: the bounded reclamation of the worktrees and branches of issues this orchestrator has
  finished with. With no `TERMINAL_ARTIFACT_CLEANUP_WINDOW` set, the polling loop fits one in *between* passes (never
  inside a tick) once this long has elapsed on its own monotonic clock; a set window replaces this cadence for the
  polling loop, and `chipping-orchestrator run --cleanup-terminal-artifacts` runs one on demand regardless of either.
  Must be `>= 1`: a zero or negative interval would put a host-wide teardown between every pair of polling passes,
  each one holding scheduler admission closed while it proved the host quiet. Nothing is persisted, so a restart
  costs at most one extra pass — a repeated pass reads the host again, rediscovers what is still there, and has no
  result for a candidate with nothing left.
  Raising it only delays how long a finished issue's checkout survives; the pass never blocks workflow progress
  either way, since a host it cannot prove quiet defers the whole pass. An issue whose pinned comment the build
  refuses keeps every artifact on every pass, however it ended, until a human disposes of the record. The setting
  bounds the polling process's own passes; the one-shot mode below runs when asked and defers whenever a polling
  process is live on the host. What the pass finds, what it deletes and in what order, what each per-candidate result
  means, and what an interrupted pass needs afterwards (nothing) are in
  [`configuration/operations.md#reclaiming-a-finished-issues-artifacts`](configuration/operations.md#reclaiming-a-finished-issues-artifacts);
  the bounded record each candidate earns on the analytics sink is
  [`observability/event-streams.md#terminal_artifact_cleanup-records`](observability/event-streams.md#terminal_artifact_cleanup-records).
- `TERMINAL_ARTIFACT_CLEANUP_WINDOW` — default unset (disabled). the local wall-clock window the polling process's own
  terminal-artifact maintenance passes are scheduled in, spelled as 24-hour `HH:MM-HH:MM`: each endpoint is exactly
  two-digit hours `00`–`23` and minutes `00`–`59`, joined by one `-` with no spaces inside (whitespace around the whole
  value is ignored). The start is inclusive and the end exclusive; an end earlier than the start crosses midnight
  (`23:00-01:00`), and identical endpoints name no window and are rejected. For example:

  ```dotenv
  TERMINAL_ARTIFACT_CLEANUP_WINDOW=03:00-05:00
  TERMINAL_ARTIFACT_CLEANUP_TIMEZONE=Asia/Novosibirsk
  ```

  A set window takes precedence over `TERMINAL_ARTIFACT_CLEANUP_INTERVAL_SECONDS` for automatic scheduling and
  requires `TERMINAL_ARTIFACT_CLEANUP_TIMEZONE`; `--cleanup-terminal-artifacts` still runs whenever asked. The polling
  loop attempts a pass at its first boundary between polling passes inside the window. What spends a window, when a
  deferred pass is retried, and what a missed window, midnight, a daylight-saving change, or a restart does to the
  schedule are in [`configuration/operations.md#when-it-runs`](configuration/operations.md#when-it-runs). Unset or
  blank — including a key left behind with its value removed — disables the window and falls back to the interval with
  its own default and validation, and the timezone is then not read at all. A malformed window or identical endpoints
  abort at startup with an error naming this setting.
- `TERMINAL_ARTIFACT_CLEANUP_TIMEZONE` — no default; required while `TERMINAL_ARTIFACT_CLEANUP_WINDOW` is set. the
  IANA timezone the window's clock is read in, such as `Asia/Novosibirsk` or `UTC`, resolved once at startup through
  Python's standard `zoneinfo` against the host's time zone database. While a window is set, a blank value or a name
  that does not resolve aborts at startup with an error naming this setting; with the window unset or blank it is
  ignored, whatever it holds.
- `MAX_REVIEW_ROUNDS` — default `3`. review/fix iterations before parking on `awaiting_human`
- `MAX_CONFLICT_ROUNDS` — default `3`. auto-conflict-resolution rounds before parking on `awaiting_human`
- `MAX_RETRIES_PER_DAY` — default `3`. fresh implementer spawns per issue per 24h window, the fresh decomposer
  spawns and the one correction a refused initial manifest earns counted alike (`0` = unbounded, and an
  unbounded budget keeps no counters — it drops the window it finds, so turning it back on opens a fresh one). An
  exhausted budget parks the issue as `retry_cap`, and that park outlives both the window elapsing and a later change
  to this setting: the notice asked for a human, and neither the clock nor a wider cap is one. Where a stage routes
  the park to a resume a reply on the thread lifts it; on the three roads that spend this budget — the initial
  decomposition, the late size adjudication running under the same `workflow:decomposing` label, and
  `workflow:implementing` — only a trusted `/orchestrator continue` does, and the issue holds everything it carries
  until one arrives: the manifest and the children on the first, the frozen candidate and the pull request it stands
  under on the second, the developer's commits and their pull request on the third. Either
  renewal buys exactly one
  spawn, recorded on the issue as the attempt itself, so moving this setting between the word and the spawn neither
  swallows that attempt nor multiplies it
- `DEV_SESSION_MAX_RESUMES` — default `10`. resumes of one dev session before it is retired and respawned fresh from
  durable state (issue body + recent comments + the committed branch), so a growing `--resume` transcript cannot creep
  into a `Prompt is too long` context overflow. `0` = resume forever. The reactive overflow handler still recovers a
  session that blows the window in fewer resumes.
- `MAX_AGENT_RUNS_PER_ISSUE` — default `50`. lifetime ceiling on the agent runs one issue may spend: every agent run
  charged to that issue, in every role and at every stage — decomposer, developer, reviewer, and the conversation
  agents — not only the implementer spawns `MAX_RETRIES_PER_DAY` meters. What it counts is a process start rather than
  a tick, so budget it that way: a reply-driven resume is a run exactly as a fresh spawn is, whichever stage makes it,
  and one tick spends two where a developer resume lands on a transcript the backend has lost and the fresh retry
  behind it recovers the session. It is the backstop *under* the per-stage budgets rather than one more of them: each
  of those bounds how often a single road may be retried, and an issue that walks enough of those roads in turn spends
  more than any one of them ever sees. `0` = unlimited. A negative or non-integer value aborts at import, like the
  parallelism caps: a ceiling under zero is one no run could ever come in under. The setting carries the ceiling
  alone, validated at import and published on `orchestrator.config`; the per-issue ledger it is judged against, and
  the charge taken before every spawn, are in
  [the agent-run circuit](state-machine/labels-and-state.md#the-agent-run-circuit). Three things follow for an
  operator. The count goes on running while this setting is `0`, so turning the ceiling on reads a real lifetime total
  rather than zero. A run that crashed, timed out, was killed mid-flight, or came back to an issue you had just
  `paused` is still spent, which is also why the count can sit above the `issue_agent_runs` figure the terminal
  receipt reports, since that one records only the runs whose usage parsed and whose accounting landed. And unlike the
  daily budget nothing here reopens on a clock: an issue that has spent it all parks `awaiting_human` with the
  `agent_run_limit` reason and is kept off every stage handler by the dispatcher's
  [hold](state-machine/delivery-stages.md#the-agent-run-limit-hold-every-dispatch-ahead-of-every-handler), which
  steps aside only for work that has ended, and what lifts that park is one trusted
  [`/orchestrator add-agent-runs N`](../README.md#holding-and-unsticking-an-issue) on the thread, bounded per
  command by `MAX_RUNS_PER_COMMAND` (50), which writes `agent_run_allowance` = `used + N` on the issue and, once that
  lands, takes it off this setting for good. Each charge, start, and lifetime park whose write is known to have landed,
  and each grant made, is offered to both observability sinks as an `agent_run_budget` record, carrying this setting
  beside the allowance held to or asked for; what a failing sink costs is in
  [`observability/event-streams.md`](observability/event-streams.md#agent-run-budget-records-both-sinks).
- `MAX_ADDED_LINES` — default `4000`. size ceiling a pull request may publish under, counted in the
  textual lines it **adds**: the frozen remote base commit against the exact committed
  candidate commit, across every path. It is applied to the first publication and to every dev fix pushed onto a
  pull request the remote already carries, and in both cases to that same cumulative pair — so a branch cannot
  be grown past the ceiling one small fix at a time.
  Binary content contributes nothing (git has no lines to report for it), and a moved file counts the lines its edit
  adds, so a pure move counts zero and a package can move with its tests in one pull request. A new path is a move when
  git finds it at least 50% similar to a base file the candidate **deletes**, and each deleted file is credited to at
  most one new path: the one that changes the fewest lines, the same file name settling a tie. Everything else counts in
  full, and a deletion takes nothing off it: a new file, a copy of a file that stays, every further destination of one
  deleted file, a move too heavily edited for git to match, and an ambiguous one. An unedited move is ambiguous where
  more new paths hold the text than deleted files did, unless no more of them carry its file name than deleted files
  did. An edited move is ambiguous where another file of the base, deleted or not, is as near the new path as the
  deleted file is, or another new path, an unedited move aside, is as near the deleted file, nearness being the lines
  changed and then the file name. So an edited copy of a file that stays counts in full unless a deleted file is nearer
  to it, and so does every edited file of a group that is equally alike. Where several deleted files held one text, an
  unedited move uses up the one with its file name, or any one of them where none has it, and equally near edited files
  that kept the names of more than are left count in full. Two that compete for one name leave the others alone.
  There is no exemption for lockfiles, generated code, migrations, snapshots, golden fixtures, i18n catalogs,
  notebooks, or vendored trees — an exemption list is a bypass anybody can move work into, and the number has to be
  reproducible from the diff a reviewer opens. What decides which paths have lines, and how many, is pinned to the
  commit rather than to the checkout — attributes are read from the candidate's own tree, so an uncommitted
  `.gitattributes` cannot make textual work report as binary, and the diff algorithm, the case an attribute's path is
  matched in, the similarity a move needs, and the size of the search for one are named, so the same two commits cannot
  count differently on two hosts whose clones hold the history that joins them — a shallow clone without it counts
  within the boundary it records — and a reading that cannot be pinned (an `info/attributes` file, a diff driver in the
  repository's config) is a typed failure, never a count of zero. The comparison is **strictly greater than**: a
  candidate landing exactly on the configured value publishes the way it always has, and only one past it is oversized.
  Positive integer, validated at import like the parallelism caps —
  `0` or a negative would call every candidate oversized. Global on purpose; a per-repository override waits on
  telemetry that shows repository skew. Where it is spent is the one seam every clean committed candidate publishes
  through: a candidate at or below it pushes and opens its pull request as always, one past it is held unpublished
  and routed to `workflow:decomposing` for adjudication, and one that could not be measured parks rather than
  publishing. It is spent at every seam that publishes a committed candidate, not just the first: the implementing
  stage's own push that opens the pull request, and the ten that push onto one the remote already carries -- the
  dev-fix publication and the no-feedback bounce behind it, both validating recoveries, the three conflict
  publications, the base sync's auto-rebase and its crash recovery, the final docs pass, and the squash on approval.
  It is also what a proposed CHILD is sized against once a candidate reaches adjudication: the late decomposer is told
  the ceiling its own candidate was measured at, every child of a `split` declares the lines it will add across all of
  its paths, a file it moves by the lines its edit adds, and one declared at or above that ceiling is refused, since a
  split whose children are each still oversized is not a split. That declaration is kept rather than spent on the
  refusal: it is recorded with the
  verdict, so a tick that crashed before the children existed does not pay for a second adjudication to recover it,
  and it is stated on the child issue the slice becomes — over every path that child commits, tests, documentation
  and generated files included — so whoever picks the child up reads the size it was proposed at. A recorded manifest
  with a slice that declares no budget is no answer, so no child is created from it: its candidate is adjudicated
  again, or parks once its split has begun, and a child an earlier build already created from one stays as it was
  opened. So lowering the value narrows what an adjudication may propose as well as what may publish — what finally
  decides a child is the cumulative measurement of its own diff, on the value in force when that child is measured. See
  [`state-machine/delivery-stages.md`](state-machine/delivery-stages.md#_handle_implementing-label-workflowimplementing)
  and [`workflow/roles.md`](workflow/roles.md#what-a-late-adjudication-is-asked-and-what-it-may-answer)
- `ORCHESTRATOR_BASE_BRANCH` — default `main`. base branch of the orchestrator's own repo, used by the self-update
  path. The [self-restart guard](architecture.md#process-model) fetches it only when the orchestrator runs from its own
  source checkout; an installed package never fetches it and never restarts for a merge to it. Naming a local branch
  that no ref on `origin` and none of the checkout's `origin/` tracking refs match holds a source checkout at that
  branch's revision, which is how a [deployment without migration](#deploying-without-migration) keeps one
- `SQUASH_ON_APPROVAL` — default `on`. after the reviewer emits `VERDICT: APPROVED`, squash the dev's commits on the
  PR branch into a single subject-only commit and force-push with lease. The subject reuses the dev's first commit
  subject when it carries a reusable `<prefix>:` form (Conventional **or** repo-local such as `event:`/`career:`);
  otherwise it is synthesized with a prefix inferred from recent base-branch history. Either one is then normalized
  to the references `PR_REF_IN_SUBJECT` describes — the pull request's kept exactly once, the tracked issue's own
  dropped — and that normalization is also what puts a **one-commit** branch through the same rewrite whenever it
  would write that branch's subject differently. `off` leaves the per-step commit history
  intact and rewrites none of the developer's commits, for the reference or anything else (useful when
  downstream tooling depends on that history). What the switch decides is whether a **new** rewrite
  is made: one an earlier tick already made is finished either way, because the commits it replaced are off the branch
  and the remote either carries the object that replaced them or does not, so an install that flips the switch off
  between the rewrite and the push does not abandon reviewer-approved work off the pull request. Finishing it still
  publishes only under the approval it was begun under, still standing, or as the no-op of a push the issue's own
  receipt proves already landed; anything else parks under `squash_failed` for a human. An issue with no
  squash recorded costs such an install nothing at all — no probe, no reading, and no write. Parsed as a boolean:
  `1` / `true` / `on` / `yes` enable, anything else disables.
- `PR_REF_IN_SUBJECT` — default `on`. end the subject of each commit the orchestrator publishes onto a pull request
  with a reference to that pull request — exactly one space, `(#`, the number, and `)` — so a rebase-merged `main`
  shows `<subject> (#N)` and github.com renders the number as a link to the pull request. The commits it covers are
  the ones that land on `main` in the default configuration: the approval squash, a branch carrying a single commit
  included, and the documenting pass's `docs:` commit. With `SQUASH_ON_APPROVAL=off` the dev's own commits are not
  rewritten for it, while the `docs:` commit still is, since that one is published by the orchestrator. The suffix is
  idempotent: a subject already ending in ` (#N)` for the same pull request is left as it is, so a second approval
  round, a retried tick, or a recovered commit never doubles it, and a suffix naming somebody else's number is left
  where it stands — with the tracked issue's own number the exception both publishers below drop. It is a plain
  reference, never a closing keyword such as `Fixes #N`, so GitHub does not treat the
  number as an issue to close. `off` suffixes nothing, leaves a single-commit branch unrewritten, and does not amend
  the `docs:` commit. Turn it off on a target repo that lands pull requests with GitHub's **Squash and merge** and its
  default commit message: GitHub appends its own `(#N)` to the squash commit title, so a single-commit pull request
  would carry the number twice. The approval squash and the documenting pass both read it. On the squash, the reused
  first-commit subject and the synthesized one alike end in the reference to the pull request the reviewer approved —
  or to the one the pinned comment records, when the recovery of an unfinished squash rewrites the branch afresh — and
  the tracked issue's own reference goes with the same normalization, so a developer subject that copied the issue
  number out of recent history, and the `<subject> (#issue) (#PR)` a developer commit and an earlier publication each
  wrote half of, both land as `<subject> (#PR)`. `off` leaves that message exactly as it was selected — nothing
  appended and nothing stripped — while a rewrite the recovery finishes keeps the subject it was committed under. A
  branch of **one** commit is decided by this switch alone: `on`, a subject the normalization would write differently
  — one missing the reference, and one still carrying the tracked issue's beside it — is rewritten, through the same
  `reset --soft`, hardened commit, size gate, and `--force-with-lease` push a collapse goes through, reported as one
  commit replaced and announced by no `:package:` notice; a subject that already reads as the normalization writes it,
  and every one-commit branch with the switch `off`, is left exactly as the developer committed it. On the docs
  pass, the `docs:` commit is amended in place before every road that publishes
  it, keeping its author, tree, and body, and its subject is normalized against the tracked issue as well as the pull
  request: the request's own body is what links that issue, so a subject the docs agent left ending in the issue's
  number — alone, or beside a reference an earlier publication had already appended — comes out ending in the pull
  request's reference and nothing else. A commit whose subject already reads that way is published unamended, and one
  whose amendment fails is never published without the reference — the issue parks `subject_amend_failed` with the
  commit still on the branch. Parsed as a boolean:
  `1` / `true` / `on` / `yes` enable, anything else disables.
- `EXPOSE_TRACKED_REPOS` — default `on`. tell working agents about the *other* repos this orchestrator tracks (slug,
  local `target_root`, base branch) for cross-repo reference. Inert for single-repo hosts — the awareness block is
  emitted only when more than one repo is configured, so a default deployment sees zero added prompt tokens. The
  disclosed data is operator-configured and non-secret (no tokens, no remote URLs), and write-containment is unchanged.
  `off` forces the disclosure off globally. Parsed as a boolean: `1` / `true` / `on` / `yes` enable, anything else
  disables.

### GitHub rate limits

A single fine-grained PAT gets **5000 REST requests/hour** (the GitHub *primary* rate limit). Each tick spends a roughly
fixed number of `GET /repos/…` requests **per repo**, independent of how much real work the repo has:

- the open-issue poll (`list_pollable_issues`): one `GET …/issues` request per page of open issues, pull requests
  included — each listed row is told apart from a pull request by what its page carried, so an open issue adds no
  detail read of its own,
- the closed-issue sweep: one `GET …/issues?state=closed&labels=<L>` per non-terminal workflow label, asked for by
  its canonical name only (12 today — the six PR-carrying stages plus `question` and `discussion`, each of which has a
  terminal a closed issue may still owe, and `workflow:decomposing`, `workflow:umbrella`, `workflow:ready`, and
  `workflow:blocked`, whose closed issues are swept for snapshot cleanup only), and
- the community-contribution PR sweep: 1 `GET …/pulls` request.

On top of that floor comes work that grows with what the repo holds rather than with the tick. The part priced here
is the open dependency walks: each open `workflow:blocked` / `workflow:umbrella` issue can read every child it records,
so that cost scales with the number of waiting parents and their children, is zero on a repo holding none, and is
spent on the ticks `DEPENDENCY_POLL_EVERY_N_TICKS` makes due, with the exceptions [its entry](#cadence-and-budgets)
names.

With `R` repos at `POLL_INTERVAL` seconds, the floor is roughly `R × (12 + sweep) × 3600 / POLL_INTERVAL`
requests/hour even when every repo is idle. Past ~5–6 repos at the 60s default this exceeds 5000/hour: the budget is
spent partway into each hour, GitHub starts returning `403: Forbidden` with an `X-RateLimit-Reset` in the future, and
PyGithub's `GithubRetry` sleeps (uninterruptibly) until the reset — typically a ~15–18 minute stall **every hour**, on
the hour. The signature in `orchestrator.log` is repeated `github.GithubRetry: … failed with 403: Forbidden` followed
by `Setting next backoff to <hundreds-to-1000+>s`.

Two built-in mitigations reduce the floor without touching `POLL_INTERVAL`:

- **Workflow-label objects are cached** per repo client. They are immutable after `ensure_workflow_labels`, so the
  closed sweep fetches each one once rather than every tick — eliminating 12 `GET …/labels/<name>` requests per repo
  per tick automatically (the eight terminal-arc states, plus the four cleanup ones, whose closed issues the sweep
  yields for cleanup only). Only canonical names are looked up, and only a resolved label is kept: a lookup that
  fails — a 404 for a label the repository lacks, or a 403 from rate-limit exhaustion, which is no answer about
  whether the label exists — logs a warning, skips that label's query for the sweep, and is asked again on the next
  one (see [`state-machine/labels-and-state.md`][pollable-issues]).
- **`CLOSED_ISSUE_SWEEP_EVERY_N_TICKS`** batches the closed-issue recovery sweep to once every N ticks (see the list
  above). At `N=4`–`5` the closed-label queries are amortized down by the same factor while the open-issue poll
  stays every tick.
- **`DEPENDENCY_POLL_EVERY_N_TICKS`** (default `5`) works on the variable dependency-walk cost above rather than on
  the floor: it makes the walks of open `workflow:blocked` / `workflow:umbrella` issues due once every N ticks, on the
  same polls the closed sweep counts, so the child reads those walks can spend are divided by about that factor;
  [its entry](#cadence-and-budgets) gives the latency that costs.

If you still approach the cap, the remaining levers are operator-side: raise `POLL_INTERVAL`, split repos across more
than one PAT (one token file per slug under `~/.config/<owner>/<repo>/token`), or reduce the number of tracked repos.
Check current consumption with `curl -H "Authorization: Bearer $TOKEN" https://api.github.com/rate_limit`.

## Local verification gate

`VERIFY_COMMANDS` is also what a reviewer's approval has to vouch for: the reviewer is told the configured commands,
and an approval reaches this gate only where the verification it declared — commands it ran on the reviewed head, or
the current evidence it reused — has settled on the pull request, passed, and lists every configured command exactly
as written; anything short of that parks under `reviewer_unverified` instead (see
[the reviewer verification contract](workflow/conversations.md#the-reviewer-verification-contract)). An empty setting
requires no particular command: only that the declared evidence lists at least one command, every one exiting 0.
Commands declared beside the configured ones are allowed, and refuse the approval only where one did not exit 0.

When the reviewer agent emits `VERDICT: APPROVED`, `_handle_validating` runs the configured `VERIFY_COMMANDS` in the
per-issue worktree **before** posting the approval comment, squashing, seeding watermarks, or relabeling to
`workflow:documenting`. A clean run advances the issue as usual; any failure parks the issue on `workflow:validating`
with `awaiting_human=True` and a typed `park_reason`, so an operator can fix the breakage and resume. The park lands
only while the subject the reviewer approved still stands behind the gate and behind the park's own notice: a push, an
issue or report edit, or a later report landing while the commands ran makes the failure one about work nobody
reviewed, so the run is recorded without a park and the next tick's fresh reviewer answers the head as it stands. An
empty `VERIFY_COMMANDS` advances too, but its result is an explicit `not_run` rather than evidence that anything
passed.

The final docs pass runs the same commands, under the same `VERIFY_TIMEOUT`, on exactly the docs commit it publishes,
since no review of that commit follows: a passing run is recorded as this orchestrator's own evidence of the docs
commit, beside the approval rather than in it, and the issue goes on to `in_review`; any failure parks it on
`workflow:documenting` with the same typed `park_reason`, nothing offered for merge, until a bare
`/orchestrator continue` resumes the docs pass over that commit and what it leaves passes. An empty `VERIFY_COMMANDS`
runs nothing there either, and the pass records that nothing verified the docs commit, which the ready ping accepts
only while the setting stays empty.

What the approval rests on is the reviewer's settled verification. A squash that publishes another head carries
evidence onto it only where both commits read as the tested tree and the verification context these two settings mint
is unchanged, and the evidence it carries is the gate's own run where that run passed whole on the approved head:
published as orchestrator-executed evidence with its own transcript, naming the approved head as the commit that ran
and the squashed head as an equivalent-tree target. With an empty `VERIFY_COMMANDS` the gate runs nothing, and the
reviewer's evidence is what is carried; so it is when an interrupted squash is finished on a later tick, which runs no
gate. That carry copies the reviewer's artifact, and until it settles that artifact has to still say what was copied:
editing or deleting it meanwhile -- before a retried publication included -- refuses the carry. A squash that
rewrites nothing publishes nothing from the gate. Changing `VERIFY_COMMANDS` or `VERIFY_TIMEOUT` between an
approval and its squash -- while the squash runs, or before a refused relabel behind it is retried --
refuses the carry: the evidence is invalidated and the squash handoff dropped, and the head goes back to a fresh
reviewer (see [`_handle_validating`](state-machine/delivery-stages.md#_handle_validating-label-workflowvalidating)).

The same commands verify a head an automatic base rebase published, where no current evidence carries onto it -- an
equal full tree under these two settings -- and a reviewer was already handed a report of the rebased head: a pass is
recorded as orchestrator-executed evidence of that head, and its artifact posted and settled, before it is routed to
`workflow:validating`, and a failure is
recorded on the pinned comment and posted on the pull request once, with the failing command and its output's tail,
before the route. Without that review -- the usual case,
since the rebased head's report refresh has not run yet -- nothing runs: evidence the rebase moved past is
invalidated, and the fresh reviewer runs the verification itself (see
[base-rewrite evidence](state-machine/delivery-stages.md#the-verification-evidence-transaction-every-dispatch)).
An orchestrator that stops after a rebased head's push and before its run is recorded runs the commands again when it
recovers that push on a later tick; a run already recorded is never run again, and one whose configuration,
requirements, review, or base moved in between is set aside for the fresh reviewer instead. A base that advances while
the commands run leaves their result unrecorded, and the head is rebased again before anything routes it.

A run records the commit and full tree it tested, both read before the first command; the exact ordered
`VERIFY_COMMANDS`; each attempted command's outcome, exit code, and redacted, bounded output; `VERIFY_TIMEOUT`; and a
context revision digested from those commands and that timeout. The worktree has to read clean before the first
command and after each one, and HEAD and its tree have to read unchanged after each one; a reading that fails refuses
exactly as a change would.

The verify gate is the first gate after the reviewer agent — it catches regressions locally so an obviously-broken
branch never reaches `in_review`. GitHub CI still runs against the PR; the human merging the PR is the consumer of CI's
verdict, since the orchestrator never merges from `in_review` itself.

### Secret stripping

The verify shell shares the agent's environment filter (`agents.environment.filter_agent_env`, called with
`allow_provider_auth=False`). Stripped from the verify environment:

- GitHub-token aliases (`GITHUB_TOKEN`, `GH_TOKEN`, …).
- Secret-shaped vars: anything matching `*_TOKEN` / `*_KEY` / `*_SECRET` / `*_PASSWORD` / `*_PAT` / `*_CREDENTIAL`, plus
  the bare names `TOKEN` / `KEY` / `SECRET` / `PASSWORD` / `PAT` / `CREDENTIAL`.
- Credential-file locators: `*_TOKEN_FILE`, `*_KEY_FILE`, `*_SECRET_FILE`, `*_PASSWORD_FILE`, `*_CREDENTIAL_FILE`,
  `*_CREDENTIALS`, `*_CREDENTIALS_FILE`, plus bare `TOKEN_FILE` / `CREDENTIALS` / `CREDENTIALS_FILE`. Explicitly covers
  `ORCHESTRATOR_TOKEN_FILE`, `GOOGLE_APPLICATION_CREDENTIALS`, `AWS_SHARED_CREDENTIALS_FILE`.
- Write-credential locators: `SSH_AUTH_SOCK`, `SSH_ASKPASS`, `GIT_ASKPASS`, `GIT_SSH_COMMAND`.
- The agent's own provider-auth keys: `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_OAUTH_TOKEN`,
  `OPENAI_API_KEY` (stricter than the agent-subprocess case — a verify command runs operator-configured shell against
  agent-produced code, and a hostile dependency reading `$ANTHROPIC_API_KEY` would gain billable access to the
  operator's model account).

The shared filter removes `VIRTUAL_ENV` and its `bin` directory from `PATH` in agent and verify environments for every
managed repository, so worktree commands cannot select the orchestrator's virtualenv through either. It preserves
Conda activation markers and their `PATH` entries for Conda-based target repositories. Their setup and verification
commands must select the intended environment.

**Do not embed secret literals in `VERIFY_COMMANDS`.** Verify failures park `awaiting_human` with the offending command
string published *verbatim* in the GitHub issue comment -- a rebased head's failure is posted the same way on the pull
request -- and every approving reviewer declares each configured command
exactly as written, with the output it quotes, in a verification artifact the orchestrator publishes on the pull request
— kept in its hidden payload, out of the rendered thread but in the comment's source for anybody who reads it — so an
inline `ANTHROPIC_API_KEY=sk-… pytest` entry would leak the literal secret on the first failure or the first approval.
If a verify command legitimately needs a secret-shaped var, load it from disk inside a wrapper script and reference the
script from `VERIFY_COMMANDS` — `VERIFY_COMMANDS=./scripts/run-verify.sh` where the script reads the value from a file
outside the worktree (`~/.config/<provider>/key`) and exports it before running tests.

### Settings

- `VERIFY_COMMANDS` — default _(empty — no verification)_. Ordered shell commands run sequentially in the per-issue
  worktree on `VERDICT: APPROVED` and on a rebased head no evidence carries onto, and the commands every approving
  reviewer has to declare. Entries are separated by
  `;` or newlines; blank lines and `#`-comment lines are skipped. Each entry runs via the shell so quoting, pipes, and
  `&&` work; stdout and stderr are merged into one captured block.
- `VERIFY_TIMEOUT` — default `600`. Per-command wall-clock cap in seconds. A single slow command parks with
  `verify_timeout`. Ignored when `VERIFY_COMMANDS` is empty.

### Failure modes and `park_reason` tokens

The park comment names the failing command, its exit code (or timeout), and a redacted / truncated tail (the last
4096 UTF-8 bytes, dropping any character the cut lands inside) of the captured output; a run refused before any
command ran names the reading that refused it instead. Output is redacted via `config.credentials.redact_secrets`
**before** truncation so a secret straddling the cut cannot leak a partial value. `park_reason` is set to one of:

- `verify_failed` — Command exited non-zero, or the commit and tree to verify could not be read (no command ran).
- `verify_timeout` — Command exceeded `VERIFY_TIMEOUT`.
- `verify_dirty` — The worktree could not be proven clean: it carried uncommitted changes before the first command (no
  command ran), a command exited 0 but left uncommitted changes, or git could not read the status. Handing off a dirty
  tree would advertise the PR as ready for human merge with state the dev never committed.
- `verify_head_changed` — Command exited 0, tree clean, but the command moved `HEAD` (e.g. ran `git commit` on its
  own). The subsequent squash + force-push would otherwise publish an unreviewed commit; the park comment surfaces the
  before / after SHAs the run could read.
- `verify_tree_changed` — Command exited 0 and left `HEAD` on the tested commit, but its tree no longer read as the
  tree recorded before the run; the park comment surfaces the before / after tree ids the run could read.

The final docs pass's own run on the docs commit it published parks on `workflow:documenting` under the same tokens,
with its docs receipt left standing, and adds one of its own:

- `verify_unrecorded` — Every command passed on the docs commit, but the run could not be recorded as evidence of it
  (its output does not fit a verification artifact), so nothing is offered for merge.

On either park a bare `/orchestrator continue` resumes the docs pass over that commit, and whatever it leaves is
verified again before the issue reaches `in_review`.

### Examples

```dotenv
# single command
VERIFY_COMMANDS=python3 -m pytest -q

# multiple commands (semicolon-separated because the .env loader cannot
# represent newlines inside a value)
VERIFY_COMMANDS=python3 -m pytest -q;ruff check .

# raise the per-command cap to 20 min for a slow test suite
VERIFY_TIMEOUT=1200
```

When exporting in a shell instead of `.env`, prefer one command per line — the parser accepts both `;` and newlines as
separators.

## Parallel processing

Each polling tick advances issues concurrently along two axes:

- **Across repos.** When `REPOS` lists more than one entry, `runtime.ticks.run_tick` fans the per-repo
  `workflow.engine.tick.tick(gh, spec, scheduler=...)` calls out across a `ThreadPoolExecutor` (one worker per repo).
  A single configured repository — one `REPOS` entry, or the developer fallback — stays in-thread.
- **Within a repo.** Per-issue handlers are dispatched to a long-lived `IssueScheduler`. Fan-out issues are submitted
  one callable per issue, and family-aware issues are folded into ONE bucket submit per repo that drains them
  sequentially; the labels of each kind are listed under **Family vs fan-out labels** below. An open
  `workflow:blocked` / `workflow:umbrella` issue joins only on the ticks `DEPENDENCY_POLL_EVERY_N_TICKS` makes due; on
  the ticks between, classification drops it before this split, with the exceptions
  [the setting's entry](#cadence-and-budgets) names.

The two caps below are the levers:

- `MAX_PARALLEL_ISSUES_PER_REPO` — default `1`. per-repo cap on concurrent in-flight per-issue handlers. Each `REPOS`
  entry can override via its fifth pipe-separated field. Must be a positive integer.
- `MAX_PARALLEL_ISSUES_GLOBAL` — default `3`. global cap across all configured repos. Must be a positive integer;
  raise only with the CPU / memory headroom to run that many agent CLIs at once. No-agent family buckets
  (`workflow:blocked` / `workflow:umbrella`) are cap-exempt and run on a dedicated executor.
- `WORKFLOW_TRANSITION_GUARD` — default `warn`. governs the workflow-label transition-legality check in
  `set_workflow_label`, and in `move_workflow_label` beside it, against the declared `ALLOWED_TRANSITIONS` table (see
  [`state-machine/labels-and-state.md`][transition-guard]). `warn` logs an illegal transition and
  proceeds; `enforce` raises; `off` disables it. The label *typo* guard is always strict regardless of this setting.
  One write is exempt even under `enforce`: the late size gate putting a label back where a human moved it from,
  which is a repair of a move the transition graph never declared an edge for — enforcing there would strand the
  issue under the wrong label for as long as the guard stayed on. Invalid values abort at startup.

Both caps are enforced by a single `IssueScheduler` (`orchestrator/scheduler/`) built once at startup and threaded
through every `workflow.engine.tick.tick` call. Every caller hands `submit` one frozen `SubmissionRequest` naming
the repository, the issue, the worker, and its family, cap-exemption, and per-repository-cap fields. A submit is
skipped this tick (and retried next pass) when:

- the `(repo_slug, issue_number)` pair is already in flight (duplicate-active gate),
- the global or per-repo cap is reached,
- another family worker on the same repo is already in flight (family mutex).

Those gates answer for one process. An admitted worker also skips its issue, doing nothing for it, when another
poller on the same host holds the issue's writer claim — keyed on the repository's numeric GitHub id, not on any name
it goes by — and the next pass retries it; a close the poll read for the issue is kept in this process's latch, tied
to a late cycle only by a read that proves the close ended it. See
[`configuration/operations.md#running-more-than-one-poller`](configuration/operations.md#running-more-than-one-poller).

**No-agent bucket exemption.** When every family-aware issue in this tick's bucket runs a no-agent handler —
`workflow:blocked` or `workflow:umbrella`, both pure label / dep-graph walks — the dispatcher submits the bucket as
cap-exempt: it does not consume cap slots and runs on a dedicated executor pool. This keeps a cheap-polling parent
from being starved by ordinary implementation work; in particular a blocked parent waiting on its own children would
otherwise deadlock those children for the only per-repo slot under the default `parallel_limit=1`. The family mutex
still applies. A bucket containing `workflow:decomposing` (spawns the decomposer agent) or an unlabeled-pickup issue
stays cap-counted. A CLOSED issue the poll read on `workflow:decomposing` / `workflow:umbrella` / `workflow:blocked`
never joins the bucket: its handler is the cleanup sweep over a snapshot owner's obligation ledger rather than the stage
its label names, so it fans out with its own `cap_exempt=True` submit and cannot be starved by whatever else the bucket
holds. A closed issue whose label the poll could not read does join it, and leaves it cap-counted, unless a close an
earlier tick observed is still owed on that issue. On the ticks `DEPENDENCY_POLL_EVERY_N_TICKS` skips, an open
`workflow:blocked` / `workflow:umbrella` issue is dropped before the split, with the exceptions
[the setting's entry](#cadence-and-budgets) names, so a bucket left with nothing else is not submitted and
mints no worker client.

**Family vs fan-out labels:**

- **Family-aware** (`workflow:decomposing`, `workflow:blocked`, `workflow:umbrella`, unlabeled): read and write
  cross-issue state (parent ↔ child) and must never run two at a time on the same repo.
- **Fan-out** (`workflow:ready`, `workflow:implementing`, `workflow:documenting`, `workflow:validating`, `in_review`,
  `workflow:fixing`, `workflow:resolving_conflict`, `question`, `discussion`): only touch per-issue state; fan out
  concurrently up to the caps.

The pre-tick base refresh (`_refresh_base_and_worktrees`) is scheduler-aware: per-issue worktrees whose handler is
currently in flight are skipped this tick, so a base advance cannot rebase a pre-PR worktree under a still-running
agent. The skip is conditional on active state. Every other worktree is synced under its issue's writer claim, so one
another poller on the host is dispatching or refreshing is skipped too, with nothing read or written, and synced on a
later tick.

`shutdown(wait=True)` runs on process exit (normal `--once` return, `SIGINT` / `SIGTERM`, or self-modifying-merge
restart) so any in-flight workers complete cleanly. The signal handler also calls `scheduler.shutdown(wait=False)`
synchronously the instant the signal lands, so the submit path is closed mid-tick.

**Maintenance barrier.** `scheduler.maintenance_barrier(timeout=...)` is the one hold that closes admission without
closing the scheduler: both admission paths refuse for its duration — `submit` with `reason=maintenance`, and
`track_active` by handing back `claimed=False`, which the family bucket already treats as "another worker has it" and
retries next pass — and the work already admitted is then waited out within the bound it was given. Nothing running
is cancelled or hurried. The hold answers `True` only when every counted worker and every tracked claim is gone
while it keeps new ones out; a bound that expires, a `shutdown` that started, a scheduler already closed, or a hold
somebody else has answers `False`, and the caller does nothing. Admission is given back around the body whatever
the body did, so a pass that raised cannot leave a host refusing work. The one caller is the terminal-artifact
maintenance pass (`runtime.artifacts`, cadence `TERMINAL_ARTIFACT_CLEANUP_INTERVAL_SECONDS` or, where set,
`TERMINAL_ARTIFACT_CLEANUP_WINDOW`).

The barrier is bounded by what a scheduler knows, and two things sit around it for what it does not. A granted hold
is a snapshot, so the pass re-reads `state.running`, `scheduler.is_closed()` and its own host-hold budget **up to
twice per candidate** — before it is looked at, and again before the teardown of one that cleared, since the readings
in between (the issue, its pull requests, the remote) are where most of a candidate's seconds go — and it keeps the
scheduler's per-candidate `is_active` check underneath as defense in depth. Each candidate is then taken under its
issue's writer claim, the one every dispatch and the base refresh take, before the issue is read and through the
teardown: a candidate another holder has, or whose claim cannot be taken at all, is kept with nothing read or touched.

Another *process* is outside the barrier and those readings: its workers are in its own scheduler, and the writer
claim answers only for an issue some process is writing at that moment, not for a host another process may be about to
work in. So `runtime.exclusion` takes a `flock` claim on `WORKTREES_DIR/.artifact-maintenance.lock`. Every polling
run holds it shared for its whole life, and
**every** pass holds it exclusively while it acts — the one-shot mode from the moment it has connected, a polling
run's own recurring pass by handing its presence over and taking it back — so no process reclaims while another
could be submitting, including a second daemon on the same host. The handover happens **inside** the barrier: a
presence says work may be running in the process holding it, so it may only be given up once that process has closed
admission and drained, and it has to be back before admission reopens. A pass refused the claim defers whole; a
poller wanting it waits without a deadline, because polling through a teardown is never safe, and what bounds that
wait is the pass giving the host back at a candidate boundary once it has held it for 120s — the one host scan in
front of the candidates included — plus the candidate in hand. Only a lock somebody *holds* is waited for at all:
one that does not work (no `flock` on that filesystem, a full lock table) is not contention, so it is reported
instead and leaves a poller polling with no claim and a pass declining to act.
That is what makes running the one-shot mode on the same host as
the daemon safe: it declines to run rather than trusting per-candidate gates against work it cannot see.

`runtime.ticks.run_tick` calls `scheduler.reap()` exactly once per polling pass (right before
`retention.prune_with_retention_logging()`) so worker failure-completion records drain before the next iteration.
`_dispatch_via_scheduler` deliberately does NOT reap.

Non-positive or non-integer values for either cap (or for a per-entry `parallel_limit`) abort startup with a clear
error.

## Workspace and agent identity

- `WORKTREES_DIR` — default `wt-orchestrator`, in the parent of the first configured target's path. where per-issue git
  worktrees are created, one root for every configured repository; layout
  is `WORKTREES_DIR/<owner>__<name>/issue-N`. No symlink is resolved: a target named through one keeps its root
  beside that spelling. The first `REPOS` entry's `target_root` is first made absolute
  against the launch directory, so a relative `.` entry still puts the root beside that checkout rather than inside it.
  That works on the names alone, so a `..` drops the name before it, and `link/../repo` puts the root beside `link`,
  wherever `link` leads. With `REPOS` unset, `TARGET_REPO_ROOT` is taken exactly as written: its own default puts the
  root beside the orchestrator checkout, while `.`, its own parent as written, puts it inside the checkout.
  The default never depends on where the package is installed or where `.env` was read from, but it does follow the
  order of `REPOS`: set it explicitly before reordering entries on a host with issues in flight, and on a host whose
  pollers list their repositories differently, since every poller on one host has to resolve the same root — see
  [running more than one poller](configuration/operations.md#running-more-than-one-poller). Its `.issue-writer-claims/`
  directory also keeps each issue's Antigravity quota retirement record, which a restore has to carry over
  ([backups](security.md#backup-and-restore-drills)). A repository whose root changes takes its records, worktrees,
  and conversations along, as
  [moving a repository between roots](configuration/operations.md#moving-a-repository-between-roots) describes.
- `LOG_DIR` — default `<REPO_ROOT>/logs`. directory `runtime/logs.py` attaches its `FileHandler` under
  (`orchestrator.log`, rotated ~10 MiB × 5). Also the default parent for `ANALYTICS_LOG_PATH`
  (`LOG_DIR/analytics.jsonl`). In a source checkout this is `<checkout>/logs`; in an installed package it is inside
  the Python environment's `site-packages`, where recreating or uninstalling the environment can delete logs.
  `configure` ([basic setup](#basic-setup)) sets an absolute `LOG_DIR` outside that environment. Keep it outside every
  checkout and project mount too; [external storage](configuration/external-storage.md) moves existing logs there.
- `AGENT_GIT_NAME` — default `chipping-orchestrator`. `GIT_AUTHOR_NAME`/`GIT_COMMITTER_NAME` injected into agent
  spawns, and the name on the commits the orchestrator creates itself: the approval squash is authored and committed
  under it, and the documenting pass's `PR_REF_IN_SUBJECT` replacement of the `docs:` commit is committed under it
  while keeping that commit's own author
- `AGENT_GIT_EMAIL` — default `chipping-orchestrator@users.noreply.github.com`. `GIT_AUTHOR_EMAIL`/`GIT_COMMITTER_EMAIL`
  injected into agent spawns, and the email on those same orchestrator-created commits

## In-review behavior

The orchestrator is permanently manual-merge-only: humans click Merge. `_handle_in_review` routes fresh PR feedback to
`workflow:fixing`, pings the HITL handles once per head SHA when the PR is mergeable and the current head completed
the reviewer-approved final-docs handoff (or carries a real GitHub APPROVED review) — and only over current passing
evidence of the configured `VERIFY_COMMANDS` proved at the ping
([the readiness proof](state-machine/delivery-stages.md#the-readiness-proof-at-the-ping)) — and parks awaiting human
attention for an unmergeable PR. The one exception is the head a final docs pass's recorded completion names: it is
pinged only over that completion proved whole at the ping, its verification resting on the approval's retained
evidence, a passing run of exactly that head, or — while `VERIFY_COMMANDS` stays empty — nothing at all. Ahead of all
three it asks whether a requirements edit has already retired the approval this label stands on — an edit's resume
still owing the pull request its developer report, or the marker a hand-back left when its own relabel did not land —
and sends such an issue back to `workflow:validating` for a fresh review, so no ready ping goes out on an approval the
edit ended.

- `IN_REVIEW_DEBOUNCE_SECONDS` — default `600`. quiet window the `fixing` stage honours before resuming the dev on PR
  feedback. Newer comments arriving while already labeled `workflow:fixing` reset the window. `_handle_in_review`
  itself routes fresh feedback to the fixing loop immediately and does NOT apply the debounce.

## Observability

Every sink path, retention window, and observability switch — `EVENT_LOG_PATH`, `ANALYTICS_LOG_PATH`,
`ANALYTICS_RETENTION_DAYS`, `ANALYTICS_DB_URL`, `TRAJECTORY_LOG_PATH`, `TRAJECTORY_RETENTION_DAYS`,
`TRACK_SKILL_TRIGGERS`, and `DASHBOARD_PARALLEL_READS` — is documented in
[`configuration/observability.md`](configuration/observability.md), together with where each is parsed and which
process reads it. What the sinks record, and how the database, dashboards, and usage parser read them back, is on the
pages [`observability.md`](observability.md) maps. The analytics sink is on by default at `LOG_DIR/analytics.jsonl`,
and besides its metrics it collects a developer's short task description, each numbered finding of an automated
review, and the explanation beside each score a developer gives one, bounded and redacted of
credentials but not of issue or repository content; the sink's disable values and retention window cover them too
([`ANALYTICS_LOG_PATH`](configuration/observability.md#settings)).

### Analytics dashboard quickstart

The analytics pipeline, its settings, and where the sync and the Streamlit pages run are described in
[`configuration/observability.md#analytics-dashboard-quickstart`](configuration/observability.md#analytics-dashboard-quickstart),
with links to each part's setup and launch commands.

## Continuous integration

[`../.github/workflows/ci.yml`](../.github/workflows/ci.yml) runs four jobs for every push to `main` and every pull
request. The `lint` job runs `ruff check orchestrator tests fuzz .github/scripts` and
`flake8 orchestrator tests fuzz .github/scripts --select=WPS` once, on Python 3.14, under a 10-minute job timeout. The
`repository` job runs the tests under `tests/repository/`, which check the repository's own files, once, on Python
3.14, under a 15-minute job timeout. The `ci` job runs every other test directory with an informational missing-line
coverage report, `poetry build`, and, from the wheel and sdist in fresh environments with their declared runtime
dependencies, a launch of `chipping-orchestrator --help` and a read of both packaged `.env` templates, as separate
mandatory steps. The `dashboard` job installs the optional `dashboard` group and runs the dashboard tests once, on
Python 3.14, under a 10-minute job timeout: those that need Plotly or pandas skip in the `ci` job, which goes without
the group, and a test skipped in this one for anything but a missing browser fails it. These three jobs run their
tests with the [parallel command](development.md#running-the-tests), one pytest process per processor of the runner at
a time. The checks no job runs are under [checks run by hand](development.md#checks-run-by-hand).
The `ci` job runs its set on Python 3.12, 3.13, and 3.14 — the versions a run proves, out of the open-ended
range `requires-python = ">=3.12"` admits — under a 30-minute job timeout, and on every one of them coverage.py
measures lines with its `sys.monitoring` core (`COVERAGE_CORE=sysmon`). The sweep that imports every module and the
tests of the scripts the container image runs are in `tests/repository/`, so neither is run on Python 3.12, the
distribution's floor and the image's Python. What checks the floor is the `ci (3.12)` leg and Ruff, which reads it
from `requires-python` on whatever interpreter it runs.
Mark `lint`, `repository`, `dashboard`, `ci (3.12)`, `ci (3.13)`, and `ci (3.14)` required
([`security.md#required-checks`](security.md#required-checks)).
A second push to a pull request cancels the run its earlier push started, while a run on `main` is cancelled by
nothing, queued or started. Dependabot opens weekly `workflow:dependencies` update PRs. The coverage report has no
minimum threshold.
[`../.github/workflows/vulnerability-scan.yml`](../.github/workflows/vulnerability-scan.yml) adds the standing half of
dependency scanning: on a weekly `schedule` and on `workflow_dispatch` it audits every version pinned in
[`../poetry.lock`](../poetry.lock) — not what a PR changes — and fails when a published advisory names one.
[`../.github/workflows/scorecard.yml`](../.github/workflows/scorecard.yml) grades the repo's supply-chain posture with
OpenSSF Scorecard and [`../.github/workflows/codeql.yml`](../.github/workflows/codeql.yml) analyzes the Python source,
each uploading its results to code scanning.
Three ClusterFuzzLite workflows fuzz the [parser targets](development.md#fuzzing-the-parsers): every pull request for
120 seconds from the committed seeds, the default branch daily for an hour from the corpus earlier runs left, and a
daily prune of that corpus, with no secret, and with the job's token reaching only the batch and prune source
checkout and the steps reading artifacts and logs back. A fourth,
[`../.github/workflows/fuzz-toolchain.yml`](../.github/workflows/fuzz-toolchain.yml), runs when an input of the CPython
and Poetry toolchain they build on changes: it compares compiling that toolchain with copying it from an image and, from
`main` alone, publishes the image
([`configuration/operations.md#the-fuzz-toolchain-workflow`](configuration/operations.md#the-fuzz-toolchain-workflow)).
Every `uses:` in
every workflow names a full commit SHA with its release in a trailing comment, and Dependabot's `github-actions`
updates rewrite that pair. The lint contract the Ruff run enforces — its own defaults plus `E501`, with no baseline
of this repo's own — the per-file lint scopes, the repository-wide 120-column target, workflow token permissions, the
rules an inline `# noqa` may name, the order imports are sorted into, the commit-SHA pins, the job timeouts, the
run-cancellation rule, the lint and repository jobs, the three interpreters, the coverage core, the packaging smoke
checks, the dependency review, and how the scheduled scans work are in
[`configuration/operations.md#continuous-integration`](configuration/operations.md#continuous-integration); the fuzzing
budgets, artifacts and their retention, corpus restoration and pruning, reuse limits, and the post-merge checks of the
hosted runs and of Scorecard are in
[`configuration/operations.md#continuous-fuzzing`](configuration/operations.md#continuous-fuzzing).

## Publishing the documentation

[`../mkdocs.yml`](../mkdocs.yml) builds this reference set into a static site at
<https://chippingway.github.io/chipping-orchestrator/>. The optional `docs` dependency group provides MkDocs, and
[`../.github/workflows/docs.yml`](../.github/workflows/docs.yml) checks every pull request and deploys updates from
`main` to GitHub Pages. Local preview commands, the link and anchor rules, the `description` front matter a page
summarizes itself with, and the one-time repository settings are in
[`configuration/operations.md#publishing-the-documentation`](configuration/operations.md#publishing-the-documentation).

## Run modes

The installed `chipping-orchestrator run` polls continuously. Add `--once` after `run` for a single tick or
`--log-level DEBUG` for verbose logs; see [run modes](configuration/operations.md#run-modes). Use
`run --cleanup-terminal-artifacts` for a maintenance-only run that reclaims eligible worktrees and branches, locally
and on the remote, without polling or writing workflow state; see the
[cleanup runbook](configuration/operations.md#reclaiming-a-finished-issues-artifacts). The polling flags are accepted
only after `run`. The bare `chipping-orchestrator` prints the help listing every command, and
`chipping-orchestrator --version` prints the installed version; both work without any configuration.

### Launcher dependency refresh

The source wrapper's dependency refresh applies to developer checkouts. Its fingerprints, timeout behavior,
optional groups, and environment isolation requirements are in the
[developer guide](development.md#launcher-dependency-refresh). Published packages are upgraded explicitly with pipx.

## Running under systemd (user service)

For persistent operation, run the installed package as a systemd **user** service. With `.env` and the token files
written, `chipping-orchestrator init` runs the full [`check`](#checking-a-setup), writes
`~/.config/systemd/user/chipping-orchestrator.service` for the interpreter it runs under and the absolute entries of
its shell's `PATH`, and runs `systemctl --user daemon-reload` and `enable` without starting the service. It enables
linger where `loginctl` does not report it, which boot-time start requires, and where logind refuses names the
`sudo loginctl enable-linger <user>` that does it. Running `init` again rewrites only the unit, leaving `.env` and the
tokens as they are, and says to restart a running service. Where no `.env` exists, at a terminal it first asks for the
setup and writes it once the last answer confirms it
([onboarding](configuration/operations.md#onboarding-with-init)); without a terminal it refuses, naming `set-token`
and `configure`. It also refuses a source checkout, a host whose user manager cannot be reached, and the hand-written
`~/.config/systemd/user/orchestrator.service` that releases up to v0.13.0 documented, which has to be stopped,
disabled, and deleted first.

From then on the service is managed by command, none of which loads the configuration in its own process:

- `chipping-orchestrator start` and `restart` run the local [`check`](#checking-a-setup) in the environment and the
  working directory the service would get -- what the unit and its drop-ins set over what the user manager's
  `ManagerEnvironment=`, `DefaultEnvironment=`, and `environment.d` hand every service, a `HOME` among them -- read
  off the files as systemd assembles them, and
  while it finds a problem print it and ask systemd nothing, so a running service keeps running and no GitHub outage
  can block them. A drop-in whose environment only systemd could resolve, such as an `EnvironmentFile=`, is refused
  the same way. Unlike `check` and `init`, they accept a `GITHUB_TOKEN` an `Environment=` line sets, since the
  service takes it. Then they have the user manager reload its units, so it launches the definition just checked, and
  start or restart the service, watch it for 5 seconds, ending within 7 whatever the manager's answers take, and
  report it active, or print what it is now with the last lines of its journal and exit 1.
- `chipping-orchestrator stop` stops it, leaving it enabled for the next time the user manager starts.
- `chipping-orchestrator status` prints the package version, the `.env`, and the unit before
  `systemctl --user status --no-pager`, and exits with that command's status.
- `chipping-orchestrator remove` stops and disables the service, deletes its unit, reloads the manager, and clears
  a remembered failure. It keeps `.env`, the token files, the logs, the worktrees, and linger, and with no unit
  installed does nothing.

The unit, each refusal, linger, the migration from the hand-written unit, what each command prints and refuses, and the
journal are in
[`configuration/operations.md#running-under-systemd-user-service`](configuration/operations.md#running-under-systemd-user-service).

## Applying `.env` changes

`~/.config/chipping-orchestrator/.env` is read once, when `chipping-orchestrator run` starts, so most edits take effect
on the next process start. There is no signal to make a running process re-read configuration. Which restart is safe,
what each launch style needs, and when each individual setting takes effect are in
[`configuration/operations.md#applying-env-changes`](configuration/operations.md#applying-env-changes).

### What survives a restart

Per-issue progress lives in the issue's pinned JSON comment on GitHub, in the per-issue worktree, and -- for an
Antigravity developer launch -- in the quota retirement record on the host, so restarting between ticks on the same
host, onto a build that reads the same formats, loses nothing; one that cannot read them is a
[deployment without migration](#deploying-without-migration). The hazards that are not covered by that — a live
`codex` / `claude` / `agy` child, an `agy` launch whose poller dies before its record is settled, and the agent spec
pinned into an in-flight session — are in
[`configuration/operations.md#what-survives-a-restart`](configuration/operations.md#what-survives-a-restart).

## Control labels

- `backlog` — Apply to an issue (typically at creation) to keep the orchestrator from picking it up. The dispatcher
  skips the issue entirely while the label is present; remove the label to release the issue for processing.
- `paused` — Same hard skip as `backlog`, but intended for an already in-flight issue: apply it to freeze processing
  (no handler runs, no worktree is rebased, no PR-stage relabel) without discarding the issue's state, and remove it
  to resume where it left off. Removing the label is the whole resume action, honored on the next poll; there is no
  un-pause command, and `/orchestrator continue` is unrelated — it retries a specific `awaiting_human` session-failure
  park (`agent_silent` / `agent_timeout` / `agent_execution_failed`) across the dev stages (`implementing`,
  `documenting`, `validating`, `fixing`, `resolving_conflict`), and renews a spent spawn budget on a
  `retry_cap`-parked `workflow:decomposing` or `workflow:implementing` issue, but never a `paused` hold. Applying
  `paused` while a developer agent is mid-run also takes effect: every stage that resumes a dev agent (`implementing`,
  `validating`, `documenting`, `in_review`, `fixing`, `resolving_conflict`) re-reads the label after the run returns,
  once its accounting and any quota retirement it owes have settled and ahead of its disposition, and where that read
  shows the hold discards the result rather than pushing, opening a PR, relabeling, advancing watermarks, or posting
  comments, so the committed work stays on the branch. A read that fails shows no hold, and the stage goes on to the
  result. Once the label is removed, the stage's own
  recovery decides what becomes of it: ordinarily it republishes, behind any park the stage still has to answer. A
  reviewer-requested fix that captured no report and left a commit the recovery's branch reading finds missing from the
  pull request, its change request still handed, is parked for the report that commit owes instead,
  nothing pushed; and a documentation pass under a pinned Antigravity command, with no such park standing, is parked for
  an `/orchestrator continue` before anything it left is published ([documenting
  recovery](state-machine/delivery-stages.md#_handle_documenting-label-workflowdocumenting)). The two conversation
  stages honor it on the same terms: a `paused` that same read shows once a `question` or `discussion` round returns
  suppresses every disposition below it, so nothing of it is posted, parked, or written to pinned state. What a paused
  run may still write, in every stage, is [C-10](contracts.md#c-10-pauses-and-parks)'s to say. Its accounting is
  one checkpoint on the per-issue usage counters, attempted as the run returns and before the pause is read, and
  buys the run no replay.
  An accounting or a retirement left unsettled suspends the disposition as the hold does, with the label unread. A run
  that finished on its report has it captured as it returns (`developer_completion`), unless its road refuses the
  report or the capture does not land -- an implementing run (the first
  implementation, a human-reply resume, or an `/orchestrator continue` retry), the fix a reviewer's
  change request hands its developer (the run its handoff launches, or the `workflow:fixing` resume of its parked
  round), the `workflow:fixing` resume answering a pull request's human feedback, the session resume a
  requirements edit buys on any stage, a reply that answers its park included, the `workflow:validating` resume
  asking for a rewritten head's fresh report, and the `workflow:decomposing` revision a human's guidance buys under a
  late adjudication, which consumes none of that guidance and advances no generation while held: once the label comes
  off, the
  dispatcher recovers a report so captured with no second developer run, settling only what that run was handed -- a
  comment posted
  after the run's prompt was built stays unread for the next round, and an edit meanwhile retires the capture for the
  next tick to answer afresh. What the work still has to pass before the report is published is the
  [captured-completion recovery](state-machine/delivery-stages.md#the-captured-completion-recovery-every-dispatch)'s to
  say.
  An `ACK:`, a question, or a failure is no report, so a paused one captures nothing, and the input it was handed is
  still unanswered once the label comes off.
  A discussion round that had just committed the confirmed plan keeps that commit on its branch. Where the tick after
  the label comes off finds the tip moved off the round anchor the stage wrote before the spawn, it takes a valid plan
  to the
  publication the round would have reached, which parks one with no recorded session to name instead of publishing it;
  anything else parks too. A tip it does not find moved, on a clean checkout, opens the round again ([when a commit is
  missed](state-machine/conversation-stages.md#_handle_discussion-label-discussion), under **Preflight**).
- `workflow:community_contribution` — Applied automatically (not by an operator) by the per-tick open-PR sweep: any
  open PR whose author is outside `ALLOWED_ISSUE_AUTHORS` is labeled and `HITL_HANDLE` is @-mentioned once per PR so a
  human reviews the community-submitted work. Bot authors (Dependabot, Renovate, CI bots) are skipped, and so are an
  issue's own PRs — those the token's own account opened, and any standing on a branch of this repository under
  `orchestrator/`, which a publication adopts whoever opened it — since they belong to their issues' own dispatch. It
  carries the
  `workflow:` prefix — unlike the two controls above — because the orchestrator writes it itself, and only that
  spelling marks a PR as already pinged: a bare `community_contribution` is a repository label like any other, so a PR
  carrying only it is pinged and labeled as an unmarked PR is, and keeps the bare label.

[pollable-issues]: state-machine/labels-and-state.md#pollable-issues-and-finalization
[transition-guard]: state-machine/labels-and-state.md#typed-states-and-the-transition-guard
