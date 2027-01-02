---
description: >-
  Which security controls the repository's files enforce, which GitHub settings operators own, and the trust
  boundaries around comments, pinned state, and agents.
---
# Security checklist and operator-owned controls

The project-wide trust and execution boundaries are collected in [Contracts and invariants](contracts.md).

This page maps the project security checklist to the `chipping-orchestrator` repo: what the repo files already enforce
and what is **operator-owned** (GitHub or org settings that no file in the repo can set).

The orchestrator gives `codex` / `claude` / `agy` CLI subprocesses sandbox-bypass flags on the host, so the host is
the real trust boundary — see [`architecture.md`](architecture.md#design-constraints).

## Checklist mapping

- **Required human reviews for dependency changes** — operator-owned. Branch protection + `CODEOWNERS`. See
  [Required human reviews for dependency-touching changes](#required-human-reviews-for-dependency-touching-changes).
- **Vulnerability reporting channel** — in repo + operator-owned to switch on. [`../SECURITY.md`](../SECURITY.md) is
  the external-facing policy: report privately through GitHub Private Vulnerability Reporting, never as a public
  issue, which on this repository is also an agent-workflow input. See
  [Private vulnerability reporting](#private-vulnerability-reporting).
- **Automated dependency vulnerability scan** — in repo + operator-owned to enforce. Two complementary scans.
  [`../.github/workflows/dependency-review.yml`](../.github/workflows/dependency-review.yml) gates what a PR
  *changes*, on every PR (see [Required checks](#required-checks));
  [`../.github/workflows/vulnerability-scan.yml`](../.github/workflows/vulnerability-scan.yml) audits every pin in
  [`../poetry.lock`](../poetry.lock) weekly and on demand
  ([`configuration.md#continuous-integration`](configuration.md#continuous-integration)). The standing scan is what
  sees an advisory published against a version nobody is touching — a diff gate never looks at it again after the pin
  lands. It runs on a schedule rather than on a PR, so it cannot be a required check; enabling
  [Dependabot security updates](#dependabot-security-updates) is what turns one of its findings into a patch PR.
- **Static analysis of the code itself** — in repo + operator-owned to enforce.
  [`../.github/workflows/codeql.yml`](../.github/workflows/codeql.yml) runs CodeQL advanced setup for Python; a ruleset
  decides which findings block a merge. See [CodeQL advanced setup](#codeql-advanced-setup).
- **Continuous fuzzing of the untrusted-input parsers** — in repo. Three ClusterFuzzLite workflows fuzz the
  pinned-state admission and decomposer-manifest readers: every pull request, a fork's included, from the committed
  seeds; the default branch daily, from a corpus restored only from its own scheduled or manual batch and prune runs;
  and a daily prune of that corpus. No step reads a secret and no ClusterFuzzLite step is handed a token. The job's
  own token reaches only the batch and prune source checkout, which `actions/checkout` fetches with by default and
  keeps out of the checkout, the corpus restore, and the log copies, whose jobs add `actions: read`
  ([`configuration/operations.md#continuous-fuzzing`](configuration/operations.md#continuous-fuzzing)). After a
  change to that integration merges, its hosted runs are checked
  ([procedure](configuration/operations.md#checking-the-hosted-runs)); OpenSSF Scorecard's Fuzzing check is follow-up
  evidence beside them ([procedure](configuration/operations.md#scorecard-fuzzing-detection)), never a substitute.
- **2FA for all maintainers** — operator-owned. See [2FA](#2fa).
- **Secret scanning + push protection** — operator-owned. See
  [Secret scanning and push protection](#secret-scanning-and-push-protection).
- **`main` (and any release branch) protected, no force-push** — operator-owned. See
  [Branch protection](#branch-protection).
- **Required status checks** — operator-owned. See [Required checks](#required-checks).
- **Fork PRs cannot read repository secrets** — in repo + operator-owned. Every workflow declares
  `permissions: contents: read` at the top level and references no secrets
  ([`configuration.md#continuous-integration`](configuration.md#continuous-integration)). See
  [Fork-PR secret policy](#fork-pr-secret-policy).
- **No CI publishing / deploys unless run on a protected ref** — in repo + operator-owned. See
  [No CI publishing / deploys outside protected refs](#no-ci-publishing--deploys-outside-protected-refs).
- **Backup / restore drills** — operator-owned. See [Backup and restore drills](#backup-and-restore-drills).
- **Agent container containment and outbound policy** — in repo + operator-owned. The Compose service in
  [`../docker/compose.yml`](../docker/compose.yml) confines the agent container's mounts, privileges, and resources;
  the host firewall that keeps it off the host and the LAN ranges it lists, adapted from the example policy, is the
  operator's to install and verify. See [Agent container boundary](#agent-container-boundary).
- **Review / tests / scans for AI-generated code** — in repo. See
  [AI-generated code review, tests, and scans](#ai-generated-code-review-tests-and-scans).
- **Package-registry hygiene (lockfiles, registry pinning)** — in repo. Runtime deps (`PyGithub`, `psycopg[binary]`)
  are declared in [`../pyproject.toml`](../pyproject.toml); exact versions are pinned in
  [`../poetry.lock`](../poetry.lock); CI installs via `poetry sync`
  ([`configuration.md#continuous-integration`](configuration.md#continuous-integration)). The wheel and sdist smoke
  installs use separate throwaway environments that resolve the distribution's declared runtime dependencies fresh
  from PyPI, run `chipping-orchestrator --help` outside the checkout, and read both packaged `.env` templates back out
  of the installed package. These prove what a package installer receives.
  The default `pipx install chipping-orchestrator` resolves runtime dependencies within the manifest's ranges from
  PyPI; it does not use `poetry.lock`, the tested `constraints.txt`, or Poetry's 14-day release-age hold. Use the
  [constrained package procedure](configuration/operations.md#pin-a-release-and-runtime-dependencies) for the release's
  tested runtime dependency versions.
  Operators can opt into [pipx's release-age cooldown](https://pipx.pypa.io/stable/how-to/dependency-cooldown.html):
  `pipx install --cooldown 14 chipping-orchestrator` on pipx 1.16.0+ holds back index artifacts uploaded in the last
  14 days; pipx 1.17.0+ also supports `PIPX_COOLDOWN=14`
  ([changelog](https://pipx.pypa.io/stable/changelog.html)). This policy delays fresh orchestrator releases and
  security fixes too, so it trades prompt updates for time to detect compromised or broken releases.
  pipx saves the cooldown and reapplies it to later `pipx upgrade` and `pipx install --force`; `PIPX_COOLDOWN`
  overrides the saved value for those commands, and explicit `--cooldown` overrides both. `pipx reinstall` always
  uses the saved window, ignores `PIPX_COOLDOWN`, and has no `--cooldown` option. To deliberately install a fresh
  release you have reviewed, pass `--cooldown 0` (or a shorter window) on that upgrade or install command. Installs and
  upgrades save the chosen window, including zero and values from `PIPX_COOLDOWN`; restore your usual window
  explicitly on the next package change if needed.
  Atheris, which only the [parser fuzz targets](development.md#fuzzing-the-parsers) import, is locked in the optional
  `fuzz` group, so no default install, `ci` run, or published distribution carries it. The fuzzing image the
  ClusterFuzzLite workflows build installs the runtime dependencies and Atheris from the lock with
  `poetry sync --only main,fuzz`; outside the lock it pins its base image by digest and a CPython tarball by SHA-256,
  and installs Poetry, PyInstaller, and coverage.py with `pip install --require-hashes` from requirements files under
  `.clusterfuzzlite/` that pin each tool and every package it needs and list the SHA-256 of every artifact, so a
  package left unpinned or an artifact left unlisted fails the build
  ([refreshing them](development.md#reproducing-in-the-fuzzing-image)). A fuzz build does not run the CPython and
  Poetry steps itself: it copies their result from this repository's own toolchain image, which a run on `main` built
  and published, and which the `Dockerfile` pins by digest under a tag naming its recipe. A repository check
  compares that tag with the recipe in the `Dockerfile` and reads nothing of the image, so whoever reviews a pin checks
  that its digest is one a run on `main` offered ([trust and refresh](development.md#the-shared-toolchain-image)). None
  of these tools is a dependency of the published package. The image's build context is the allowlist the root
  `.dockerignore` declares, so no `.env`, credential, worktree, cache, or `analytics-db/data/` file reaches the Docker
  daemon.
  The [container images](configuration/operations.md#container-images) the root `Dockerfile` builds pin their base
  image by digest, install Poetry and its export plugin with `pip install --require-hashes` from
  [`../docker/poetry-requirements.txt`](../docker/poetry-requirements.txt), install the runtime dependencies from the
  lock's hashed main-group export with binary wheels only, and stop on a Codex, Claude Code, or Antigravity download
  whose digest differs from its pin. The agent image installs Codex and Claude Code policies that accept only an
  account sign-in and hold back updates, and its entry point refuses to start with an API-billing setting in its
  environment or in the settings the orchestrator hands its agents, with settings that do not load, or with a CLI
  signed out. The
  [agent home volume](configuration/operations.md#signing-the-agent-clis-in-in-a-container) holds every sign-in, and
  Antigravity's keyring beside the password that unlocks it, so its backups are secrets. Their build context is the
  allowlist [`../Dockerfile.dockerignore`](../Dockerfile.dockerignore) declares
  ([what it lets through](configuration/operations.md#build-an-image)), so no `.env`, credential, worktree, cache, or
  `analytics-db/data/` file reaches the daemon. An untracked module in a tracked directory does, and would be
  packaged, so build them from a clean checkout. Dependabot moves none of these pins, and the Debian packages the
  images add come unpinned from the archive when their layer builds.
  The `ci`, documentation, and vulnerability-scan workflows accept unhashed PyPI installs for their tooling: `pipx`
  pins Poetry and the export plugin's top-level versions, while their transitive dependencies resolve fresh, unlike
  the fuzzing image's hashed tooling above. The sdist smoke install also resolves `poetry-core` through
  build isolation within the manifest's version range. These installs are outside the project's hashed lockfile;
  Scorecard's Pinned-Dependencies check may report them. CI accepts this tradeoff for tooling and package verification.
  Dependabot covers `pip` and `github-actions` in [its configuration](../.github/dependabot.yml), stamping every
  update PR with `workflow:dependencies` plus `workflow:github_actions` or `workflow:python:pip`. A maintainer selects
  the dependency queue with one label filter. Its cooldown windows for routine version updates and the `pip` entry's
  direct-dependency `allow:` rules are in
  [`configuration/operations.md#continuous-integration`](configuration/operations.md#continuous-integration).
  Dependabot's cooldowns do not delay security updates; manual Poetry resolutions need the release-age override under
  [Dependabot security updates](#dependabot-security-updates).
- **Actions pinned to immutable commit SHAs** — in repo. Every `uses:` in
  [`../.github/workflows/`](../.github/workflows/) names a full 40-character commit SHA with the release it belongs to
  in a trailing comment, so a retagged release cannot change what a run executes; Dependabot's `github-actions` updates
  rewrite the SHA and that comment together
  ([`configuration.md#continuous-integration`](configuration.md#continuous-integration)).
  [`../tests/repository/test_workflow_action_pins.py`](../tests/repository/test_workflow_action_pins.py) fails the
  suite on a `uses:` that names a tag instead. A pin fixes the action's own files, not an image it names by tag: the
  ClusterFuzzLite actions run `gcr.io/oss-fuzz-base/clusterfuzzlite-*:v1` images that OSS-Fuzz rebuilds in place,
  while the base image the fuzz targets are built on is pinned by digest.
- **Continuous supply-chain grading (OpenSSF Scorecard)** — in repo.
  [`../.github/workflows/scorecard.yml`](../.github/workflows/scorecard.yml) grades this repo's supply-chain posture
  weekly, on every push to `main`, and on demand, publishing the results the README badge and the public viewer read
  and uploading the SARIF to code scanning, where the findings become the repo's own alerts
  ([`configuration.md#continuous-integration`](configuration.md#continuous-integration)).

## Operator-owned controls (GitHub / org settings)

The items below cannot be enforced by files inside this repo — an operator must configure them once on GitHub. Walk
this list when bootstrapping a fork, an org migration, or a new release branch.

### 2FA

- Require 2FA for every maintainer's GitHub account.
- For org-owned repos, enable **"Require two-factor authentication for everyone in your organization"** at
  `https://github.com/organizations/<org>/settings/security`. Members without 2FA are removed when this is turned on.
- Prefer hardware security keys (WebAuthn) or a TOTP app over SMS.

### Secret scanning and push protection

Enable both at `Settings → Code security`:

- **Secret scanning** — alerts on tokens found in the repo's history.
- **Push protection** — blocks pushes that introduce a detected secret pattern. The orchestrator never reads
  `GITHUB_TOKEN` from `.env` ([`.env.example`](../orchestrator/service/.env.example)), so push protection is
  defense-in-depth against an accidental paste.

On org-owned repos, set the same defaults at the org level.

### Private vulnerability reporting

Enable **Private vulnerability reporting** at `Settings → Code security`.

[`../SECURITY.md`](../SECURITY.md) is the reporting policy this repository publishes, and it sends a reporter to the
Security tab's "Report a vulnerability" button — which exists only while the setting is on. With it off, the policy
names a channel that is not there, and the reporter's remaining options are a public issue (which this repository
feeds to coding agents as workflow input, so the report is acted on in the open before a fix exists) or no report at
all.

- The private advisory draft it opens carries the discussion, the temporary private fork the fix is written on, the
  CVE request, and the publication, so nothing about an unfixed vulnerability has to touch a public branch.
- It is a repository setting; org owners can turn it on for every repository at once from the org's
  `Settings → Code security`.

### Dependabot security updates

Enable **Dependabot alerts** and **Dependabot security updates** at `Settings → Code security`. These are a different
mechanism from the weekly version-update PRs [`../.github/dependabot.yml`](../.github/dependabot.yml) configures:
alerts fire when a published advisory matches a version pinned in [`../poetry.lock`](../poetry.lock), and security
updates open the PR that bumps that one dependency to the fixed version.

- **They are not subject to the cooldown windows** the `pip` entry declares — 30 days for a major, 14 for a minor or
  a patch. Those windows are there to let a routine version update age before a maintainer has to look at it; a
  security patch is the case where waiting is the cost, and the cooldown applies to version updates only.
- They are the acting half of the standing scan:
  [`../.github/workflows/vulnerability-scan.yml`](../.github/workflows/vulnerability-scan.yml) reports a vulnerable
  pin every week, but nothing inside this repository can open the bump PR that clears it. What such an update may
  bump is still bounded by the `pip` entry's `allow:` rules — direct dependencies — so a finding
  against a transitive pin needs its own rule before a PR can open for it
  ([`configuration/operations.md#continuous-integration`](configuration/operations.md#continuous-integration)).
- Alerts are visible to maintainers only, so enabling them discloses nothing about an unpatched pin.

For manual security fixes younger than 14 days, bypass Poetry's `solver.min-release-age` filter for one resolution:

- For runtime packages (`PyGithub` or `psycopg[binary]`), first raise the `>=` lower bound in `[project].dependencies`
  to the fixed version, keeping the major-version cap, then run
  `env -u VIRTUAL_ENV -u CONDA_PREFIX POETRY_SOLVER_MIN_RELEASE_AGE=0 poetry lock`. Raising the floor excludes
  vulnerable versions for installed distributions as well as checkouts; a lock-only fix protects only the checkout.
- For development, optional-group, or transitive packages, run
  `env -u VIRTUAL_ENV -u CONDA_PREFIX POETRY_SOLVER_MIN_RELEASE_AGE=0 poetry update <package>` to limit the update to
  that package and its required dependencies.

If a whole-tree update or regenerated lock is unavoidable, apply the same override and check the diff for releases
younger than 14 days across all packages. This per-command override leaves the committed policy intact; syncing an
existing lock does not need it. See
[Poetry's configuration reference][poetry-release-age].

[poetry-release-age]: https://python-poetry.org/docs/configuration/#solvermin-release-age

### CodeQL advanced setup

[`../.github/workflows/codeql.yml`](../.github/workflows/codeql.yml) is the CodeQL advanced setup. It is the one scan
here that reads the repository's own code rather than its dependencies.

- What the workflow runs, on which events, and with which token grants is in
  [`configuration/operations.md#continuous-integration`](configuration/operations.md#continuous-integration): the
  scan neither installs dependencies nor executes project code, and its job reads no secrets. The checkout and CodeQL
  actions are SHA-pinned and covered by the same Dependabot and repository-test policy as every other workflow action.
- Findings land on the Security tab, and once the baseline is clean a merge can be made to wait on them — through a
  **ruleset**, not through the required-check list. At `Settings → Rules → Rulesets`, target `main` with the
  **Require code scanning results** rule, select **CodeQL** as the tool, and set the two alert thresholds ([GitHub
  docs](https://docs.github.com/en/code-security/how-tos/find-and-fix-code-vulnerabilities/manage-your-configuration/set-merge-protection)).
  There is no status check named `code-scanning` to require in [Required checks](#required-checks); typing one in
  would name a check nothing ever reports, which blocks every merge instead of gating on the analysis.
- If default setup is already active, GitHub rejects this workflow's CodeQL SARIF upload, so the run ends red. At
  `Settings → Code security → Code scanning`, switch CodeQL to advanced setup, then rerun the failed workflow.

### Branch protection

Add a branch-protection rule for `main` (and any release branch) at `Settings → Branches`:

- **Require a pull request before merging.** The orchestrator only ever opens PRs; humans click Merge
  ([`architecture.md`](architecture.md)).
- **Require status checks to pass before merging** — list the checks in [Required checks](#required-checks).
- **Require branches to be up to date before merging** — keeps the per-tick base-sync auto rebase +
  [`workflow:resolving_conflict`](state-machine/delivery-stages.md#_handle_resolving_conflict-label-workflowresolving_conflict)
  (for
  actual rebase conflicts) flow honest.
- **Do not allow force pushes.**
- **Do not allow deletions.**
- **Restrict who can push** to `main`. The restriction applies to every protected-branch update including PR merges
  (see [GitHub
  docs](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)).
  The allowlist is the small named set of maintainers permitted to merge or push break-glass fixes. The orchestrator's
  personal access token does **not** belong here — granting it direct-push access would only widen blast radius if the
  token leaked.

### The snapshot ref namespace

The late size gate preserves a superseded candidate under
`refs/orchestrator/late-split/issue-<n>/cycle-<c>/gen-<g>` — a **custom ref namespace**, deliberately outside
`refs/heads/` and `refs/tags/`. Three things follow for an operator:

- **It is not a branch.** Nothing in the branch protection above applies to it, and nothing about it is meant to:
  the ref is written once, verified, and later deleted by the orchestrator, and no pull request, review, or merge
  ever touches it. Ruleset authors adding a catch-all `refs/**` rule should exclude
  `refs/orchestrator/**`, or the orchestrator will be unable to preserve a candidate it is
  about to supersede — which parks the issue rather than losing the work, but blocks every split until the rule is
  fixed.
- **The token needs to write and read it.** The same personal access token that pushes issue branches creates,
  fetches, and deletes these refs. It needs no *additional* scope, but a ruleset or a token permission that permits
  `refs/heads/orchestrator/*` and nothing else will refuse them. The gate that reaches them is live and on by default
  (`DECOMPOSE=on`), so prove this on a disposable repository before the first oversized candidate is split rather
  than after: [`configuration/snapshot-capability-check.md`](configuration/snapshot-capability-check.md) is the
  runbook, and a failure there blocks rollout rather than being answered by weakening a rule. Until it is proved, a
  refused ref parks the issue with the committed work intact rather than losing it.
- **Nothing is ever overwritten, and only our own content is deleted.** Every write is lease-pinned: a create leases
  the ref as absent, and a ref already carrying a different commit is reported and left alone. A delete is leased at
  the commit the split *preserved* rather than at whatever a fresh read observes — leasing against the reading would
  delete a re-pointed ref as readily as ours, and this is the one operation whose blast radius is somebody else's
  content rather than a refused push. A snapshot ref outside the namespace — anything a hand-edited ledger entry
  could name — is refused before the remote is contacted at all, so this path can neither clobber nor delete a
  branch, a tag, or a pull-request ref. Being *in* the namespace is not enough to be deleted, either: the target has
  to equal the ref this issue's own identity mints, because every generation in a lineage names the same commit and
  a sibling's ref would otherwise pass both the namespace and the lease. The **branch** cleanup beside it is held to
  the same rule from the other direction: its target also comes off a ledger a human can edit, and it has to be one
  of the exact names this repository publishes this issue under — not merely inside `orchestrator/` with a matching
  `/issue-<n>` tail, which is also another repository's branch — so a hand-edited entry naming an unprotected
  default branch, or a neighbouring repository's work, deletes nothing and holds the umbrella open instead.

- **Agent-declared content may not carry a receipt of ours.** Every hidden marker this orchestrator writes — the
  pinned state comment, the split's forward-link and supersession notices, the marker a child issue is stamped with —
  starts with `<!--orchestrator-`, and each is a claim that a step already happened. Those claims are matched as
  substrings, because that is all a body or thread search can do, so text that merely quotes one is indistinguishable
  from one this orchestrator stamped. A split manifest whose declared title or body carries such a marker is refused
  before anything is created, and an issue a receipt lookup returns is checked for carrying exactly one receipt of
  that kind — otherwise one issue could be adopted as two children of the same split, each seeded with the other's
  scope. The comment-side check is the author one: a receipt on a thread counts only when this orchestrator wrote it
  (`github.comments.authored_by_us`, the author check the marker lookup and both park-notice reconciliations gate on).
  That covers the receipts with no marker as well as the ones with: a park notice whose whole sentence is its identity
  is plain text anybody can paste back, and read from anybody it would mark a park explained that nobody ever
  explained — leaving an `awaiting_human` standing over a thread that was told nothing, on a park no later attempt
  supersedes. The `workflow:ready` decision's receipts — its own pickup sentence, and the receipt marker its reroute
  notice carries — ask for one thing more, because the token account may be a human's too and a pickup found is
  entered in this orchestrator's comment ledger, which takes it out of the requirements: the comment also has to carry
  the hidden marker every post of ours carries, or an id that ledger already records, so a human quoting the sentence
  on the shared account stays requirements text
  ([`_handle_ready`](state-machine/delivery-stages.md#_handle_ready-label-workflowready--workflowimplementing)).

The refs hold objects, so they hold *content*: a snapshot is a copy of a candidate that was never published. It
lives in the same repository under the same visibility as the branch it came from, and it is deleted once every
recorded direct consumer has ended — at the umbrella's own terminal, on the park a rejected or hand-closed child
earns that parent, or in the closed-owner cleanup sweep for an issue a human closed mid-cycle. The delete is taken
under every one of those consumers' writer claims, held through the notices behind it, and only where each consumer's
pinned record, read behind its claim, is one admission takes or there is none: a consumer whose record admission
refuses — closed and wearing a terminal label, or an original the parent's manifest no longer tracks — keeps the ref
on the remote for whoever disposes of that record, and is told nothing even where an earlier delete already took the
ref. A ref whose delete the remote refuses holds that terminal open rather than being silently abandoned. It is not a
place to put anything the repository itself may not hold.

This host keeps its own copy under `refs/orchestrator/late-split-local/<repository>/…`, qualified so that two
configured repositories sharing one clone cannot read each other's, and it is taken down **first** — the remote ref
is not touched until this copy has provably gone, and a copy that cannot be proved gone refuses the whole
reclamation. That order is what lets a child read a surviving copy as "nothing has been reclaimed" without spending
a request, and it is only sound because the copy is read for the exact commit it carries: the ref store belongs to
the clone the agents' own worktrees share, so a name that merely resolves proves nothing about what is under it.
One consequence for an operator: deleting a snapshot ref on the remote by hand leaves this host's copy behind, and a
child on that host goes on working from it until the copy is deleted too.

### Scheduled artifact reclamation

Once every `TERMINAL_ARTIFACT_CLEANUP_INTERVAL_SECONDS` (a day by default), or once per local
`TERMINAL_ARTIFACT_CLEANUP_WINDOW` where one is set, the polling process reclaims what the issues it has finished with
left behind — the per-issue checkouts on this host, and the `orchestrator/`-namespaced branches those issues were
published under, in the clone *and* on the remote. The same pass runs on demand under
[`run --cleanup-terminal-artifacts`](configuration/operations.md#run-modes). It is the one deletion path here that no
issue transition triggers, so what bounds it is worth an operator's attention.

The window is scheduling, not a safeguard. It decides only when a pass may *start* — read again after the pass has
drained its workers and taken the host lock, and spent immediately before discovery — and nothing below is relaxed
inside it or skipped outside it. A pass that started runs under every bound that follows and its own host-hold
budget, whatever the clock does next, and the scheduling state is in memory only, so a restart inside the window may
repeat a pass. What bounds the pass itself:

- **It can only name this repository's own current-layout artifacts for this issue.** The candidates come from
  re-deriving the one branch name this repository publishes an issue under, `orchestrator/<slug>/issue-<n>`, and the
  one checkout path it writes, `WORKTREES_DIR/<slug>/issue-<n>`. A directory has to be a real directory under the
  exact name, reached through no symlink below `WORKTREES_DIR` — neither at the issue's path nor at its per-repository
  parent — a worktree of this repository's own clone, and on that exact branch. A flat
  `orchestrator/issue-<n>` branch or `WORKTREES_DIR/issue-<n>` checkout an earlier layout left is no repository's
  artifact, even where a single configured entry is its only possible owner: it is never a candidate, and it stays on
  this host and on the remote for manual disposition. A tree standing on a candidate's branch — flat, foreign, or an
  operator's own — keeps that branch. A name several configured `REPOS` entries derive identically, a checkout
  standing on such a name whatever directory it sits in, and every name under a checkout directory two of them are
  handed, is attributed to none of them and left alone, and a name outside
  the owned namespace is never a candidate at all. No tag, pull-request ref, or default branch is reachable from this
  path.
- **Nothing is taken on a stale reading.** Every claim is re-established inside the pass that acts, never carried
  over from an earlier tick: the issue is closed and carries exactly one terminal workflow label, no open pull
  request stands on the issue's branch, on the branch its record names, or on the recorded number, and each
  artifact's tip is re-read immediately before the mutation it gates and compared against the commit that was proved,
  a checkout's identity — its path, its clone, and its branch — with it. An artifact that moved in between, a
  checkout switched onto another branch at the same commit included, is kept for the next pass rather than deleted,
  and each branch delete additionally names that commit (the remote's below).
- **One orchestrator writer from the first reading to the last deletion.** Each candidate is taken under its issue's
  host-local writer claim — the one every dispatch and the base refresh take, on the same key — before the issue is
  read, and the claim is held through the teardown, so no other orchestrator writer on this host can relabel the issue
  or rewrite its record between the reading and the deletions spent on it. A claim another holder has, or one that
  cannot be taken at all, leaves the candidate exactly as it stands for a later pass.
- **A pinned record admission refuses keeps everything.** An authenticated pinned comment that is unversioned, under
  a version this build does not admit, or no state at all is never read as an issue that recorded nothing: its
  candidate is kept even when the issue is closed on a terminal label and every artifact would otherwise qualify. No
  checkout is removed, no branch is deleted in the clone or on the remote, and nothing is written to the issue, its
  pull requests, or the comment. The refusal is reported on this host's log with the repository, the issue, and the
  version found against the one supported, and the record and its artifacts stay for manual disposition.
- **Every pull-request lookup is owner-qualified.** A branch query names the head as
  `<this repository's owner>:<branch>` rather than the bare branch name, so a fork carrying a branch of the same name
  is never read as this candidate's pull request — neither as an open one that would keep the artifact, nor as an
  ended one whose commits would account for it. The pinned number is looked up on this repository directly. A
  fork therefore cannot reach either side of the decision by naming its branch after ours.
- **Nothing unmerged is deleted, and every unread question keeps the artifact.** Every commit an artifact holds — a
  branch's tip, and the commit a checkout's own HEAD is on — has to already exist somewhere that outlives it: inside
  the configured base, or inside a pull request that has ended. Ambiguous evidence fails closed: every probe answers
  "confirmed", "refuted", or "could not read", and the third is never collapsed into either, so a reading that failed
  keeps the whole candidate exactly as a reading that said no does.
- **A checkout with anything of its own in it is kept.** Modified or untracked files keep it, and so does content the
  repository's own ignore rules cover — a `.env`, a virtualenv, a build directory — which git reports as neither
  dirty nor a reason to refuse a removal. That is read deliberately, because removing the tree would take all of it.
- **The removal is never forced.** `git worktree remove` runs without `--force`, so a tree Git's own removal check finds
  modified or untracked files in refuses to come down and the candidate is reported as failed rather than deleted. That
  check is narrower than the readings the proof took, and a later change it does not detect goes with the tree.
- **Anything running for the issue stops the pass touching it.** The live scheduler is asked per candidate, on top of
  the barrier that already emptied it, and an answer that could not be read keeps the artifacts.
- **Each remote delete is leased at the proved commit.** Like the snapshot delete above, it is a leased push rather
  than an API call by name, so a branch somebody pushed to between the proof and the delete is refused by the remote
  instead of removed. A ruleset that forbids deletions under `refs/heads/orchestrator/*` therefore blocks tidying
  and nothing else: the attempt is reported, the local ref is kept so the candidate is found again, and no issue is
  parked or relabelled — the pass writes no label, no pinned state, and no comment at any point.
- **What it reports is bounded.** Each candidate earns one `terminal_artifact_cleanup` record on the analytics sink
  carrying the repository, the issue, the outcome, the closed reason, the layout, and — only where the reason names
  one — a branch re-derived from that repository and issue rather than copied. No command, git output, exception
  text, checkout path, file name, or tree content reaches a sink through it; the per-artifact detail stays on this
  host's own `orchestrator.worktree_lifecycle` log. See
  [`observability/event-streams.md#terminal_artifact_cleanup-records`](observability/event-streams.md#terminal_artifact_cleanup-records).

Two orchestrator processes cannot run it at once, and it never runs beside live work: it holds this host exclusively
for as long as it acts (`WORKTREES_DIR/.artifact-maintenance.lock`) and holds its own scheduler's admission closed
while it does, so a nightly timer on a host whose orchestrator is polling defers instead of overlapping. The mechanism
is in [`configuration.md#parallel-processing`](configuration.md#parallel-processing), and the operator-facing runbook —
what each result means and what to do about a candidate that is kept or refused — is in
[`configuration/operations.md#reclaiming-a-finished-issues-artifacts`](configuration/operations.md#reclaiming-a-finished-issues-artifacts).

**Where that boundary ends.** Every control above is an application check, and application checks bind only the
processes that make them. A `flock` claim is advisory: it stops another orchestrator, not an arbitrary process running
as the same OS user, which can read the checkouts, write into them between the proof and the removal, hold the ref
store, or delete the same branches itself — and the pass's own fail-closed readings then protect the artifacts, not
the host. Nothing in this program can create that boundary from inside it. Where it is required, put it in the
operating system: run the orchestrator under a dedicated user account whose home, `WORKTREES_DIR`, and clone roots no
other workload can reach, separate it from anything untrusted at the process level, or confine it to a container or VM
with its own filesystem — and treat the orchestrator's token, `.env`, and worktrees as belonging to that boundary
rather than to the host at large.

### Required human reviews for dependency-touching changes

A PR that adds, removes, or pins a dependency — or that edits a workflow file pulling actions — should not merge on
green CI alone. The automated [Dependency Review scan](#required-checks) flags known-vulnerable versions; a human
reviewer covers license, maintainership, and supply-chain judgment calls the scanner cannot.

Two GitHub-side controls combine to enforce this:

1. **Branch protection — "Require approvals" ≥ 1** in the `main` branch-protection rule.
2. **`CODEOWNERS` for the dependency surface.** Add `.github/CODEOWNERS` listing the dependency-touching paths against
   the maintainer set, then enable **"Require review from Code Owners"** in the same rule. Recommended pattern set:

   ```
   /pyproject.toml          @<maintainer-handle>
   /poetry.lock             @<maintainer-handle>
   /poetry.toml             @<maintainer-handle>
   /.clusterfuzzlite/       @<maintainer-handle>
   /.dockerignore           @<maintainer-handle>
   /Dockerfile              @<maintainer-handle>
   /Dockerfile.dockerignore @<maintainer-handle>
   /docker/                 @<maintainer-handle>
   /.github/dependabot.yml  @<maintainer-handle>
   /.github/workflows/      @<maintainer-handle>
   ```

   Replace `@<maintainer-handle>` with the GitHub login(s) or team slug that should sign off. The right reviewer set
   varies by deployment (solo maintainer vs. team vs. org), so the orchestrator does not create or maintain this file.

### Required checks

Mark these checks **required** in the branch-protection rule (job names as they appear on the PR):

- `lint`, `repository`, `dashboard`, `ci (3.12)`, `ci (3.13)`, and `ci (3.14)` from
  [`../.github/workflows/ci.yml`](../.github/workflows/ci.yml)
  — `lint` runs Ruff and WPS (`flake8 orchestrator tests fuzz .github/scripts --select=WPS`) once, on Python 3.14,
  under a 10-minute job timeout; `repository` runs the tests under `tests/repository/`, which check the repository's
  own files, once, on Python 3.14, under a 15-minute job timeout; each `ci` job runs every other test directory with
  an informational coverage report, which coverage.py measures with its `sys.monitoring` core, and a launch of
  `chipping-orchestrator --help` and a read of both packaged `.env` templates from the built wheel and sdist in fresh
  pip environments, under a 30-minute job timeout; `dashboard` runs the dashboard tests once more, on Python 3.14, with
  the optional `dashboard` group that the `ci` jobs leave out, under a 10-minute job timeout, and fails on a test
  skipped for anything but a missing browser. Lint and tests install from [`../poetry.lock`](../poetry.lock). The
  `ci` job is a matrix over the three tested interpreters, and each matrix job reports its own check name. The sweep
  that imports every module and the tests of the scripts the container image runs are in `tests/repository/`, so
  neither is run on Python 3.12, the oldest interpreter the distribution supports and the image's own; `ci (3.12)` and
  Ruff, which reads that floor from `requires-python`, are what check it. No other job runs Ruff and WPS over the
  tree — the documentation `build` below lints only its build hook — no `ci` job runs `tests/repository/`, and the
  tests needing the `dashboard` group skip in every `ci` job, so a failure of any of these blocks a merge only while
  `lint`, `repository`, and `dashboard` are on this list
  ([`configuration/operations.md#continuous-integration`](configuration/operations.md#continuous-integration)).
- `dependency-review` from [`../.github/workflows/dependency-review.yml`](../.github/workflows/dependency-review.yml)
  — fails when a PR introduces a vulnerable or non-compliant dep.
- `build` from the [documentation workflow](../.github/workflows/docs.yml) — lints the site's build hook, builds the
  site once with `mkdocs build --strict`, and checks the links, anchors, search index, sitemap, page descriptions, and
  homepage AI buttons of that build before any upload; links in the Markdown sources are checked by `repository` above
  ([`configuration/operations.md#publishing-the-documentation`](configuration/operations.md#publishing-the-documentation)).
  Its `pull_request` trigger carries no path filter, so every PR reports it, whatever files the PR changes.

All CI jobs, `dependency-review`, and the documentation `build` run on `pull_request` and declare
`permissions: contents: read`, so the `GITHUB_TOKEN` minted for each run is read-only. Scorecard and the vulnerability
scan belong on neither list, because no pull-request event triggers either one, so neither reports a check a PR could
wait on.
[`../.github/workflows/scorecard.yml`](../.github/workflows/scorecard.yml) reports what it finds as a code-scanning
alert rather than as a failing run
([`configuration.md#continuous-integration`](configuration.md#continuous-integration)), and
[`../.github/workflows/vulnerability-scan.yml`](../.github/workflows/vulnerability-scan.yml), triggered by `schedule`
/ `workflow_dispatch`, is watched on the Actions tab — a red run is triaged there rather than by a blocked merge.

Keep `deploy` from the documentation workflow off the list: it validates nothing on a PR. Its `if:` limits it to
`main` outside `pull_request`, so GitHub skips the job on every PR, and a job skipped by its `if:` reports success —
requiring it would pass every merge without checking anything. A path filter skips differently: it keeps the whole
workflow from running, so none of its checks reports, and a required one stays pending and blocks the merge. Restore a
path filter to that workflow's `pull_request` trigger only after taking `build` off the list.

`fuzz` from the [ClusterFuzzLite PR workflow](../.github/workflows/clusterfuzzlite-pr.yml) is off the list too, by
default, as a bounded fuzzing run rather than a gate; its `pull_request` trigger carries no path filter, so it reports
on every PR and can be added.

Keep `toolchain`, the six `compare` checks, and `publish` from the
[fuzz toolchain workflow](../.github/workflows/fuzz-toolchain.yml) off the list. Its `pull_request` trigger does carry a
path filter, so a PR that changes none of the toolchain's inputs reports none of them, and a required one would block it
([`configuration/operations.md#the-fuzz-toolchain-workflow`](configuration/operations.md#the-fuzz-toolchain-workflow)).

CodeQL is the one scan off this list that can still hold a merge, and it does so beside the list rather than on it:
its results are enforced by the **Require code scanning results** ruleset rule with CodeQL selected, which is a
separate mechanism from the required-status-check names above. See [CodeQL advanced setup](#codeql-advanced-setup).

### Fork-PR secret policy

- Workflows already use no secrets, and `contents: read` is the top-level grant in each of them. The Scorecard job's
  `security-events: write` + `id-token: write` elevation is on a workflow no pull-request event triggers. The CodeQL
  analysis job adds `security-events: write` and does run on `pull_request`; GitHub downgrades a fork PR token to read
  only but still accepts code-scanning uploads from the `pull_request` event. The documentation deployment job adds
  `pages: write` + `id-token: write`, runs only on `main` outside `pull_request`, and is limited to the `github-pages`
  environment. The ClusterFuzzLite pull-request fuzz job hands `github.token` to no step; its `log` job, which copies
  that job's log, adds only `actions: read`. The batch and prune jobs hand it to their source checkout, which does not
  persist it, and to the corpus restore, add `actions: read` for the latter, and run only on `schedule` and
  `workflow_dispatch`. The fuzz toolchain workflow's `publish` job holds `packages: write` and runs only on a push to
  `main`; its other jobs, which a fork's pull request runs too, stay read-only and hand the token only to their source
  checkout, which fetches with it by default and does not persist it. Do **not** enable write tokens for fork PRs or add
  `pull_request_target` triggers, `secrets.*` references, or higher token permissions without a written justification.
- A fork's pull request runs the fuzz workflow as the fork wrote it, so whatever its run uploads is the fork's: the
  findings and log artifacts carry no secret, and no later run restores a corpus from a pull request's run
  ([`configuration/operations.md#continuous-fuzzing`](configuration/operations.md#continuous-fuzzing)). Download such
  an artifact as untrusted data.
- At `Settings → Actions → General → Fork pull request workflows from outside collaborators`, set **"Require
  approval for first-time contributors who are new to GitHub"** (or stricter).
- For org-owned repos, mirror this default at the org level.

### No CI publishing / deploys outside protected refs

No workflow in [`../.github/workflows/`](../.github/workflows/) publishes the Python package. CI builds a distribution
on every push and pull request, but only to install the wheel and sdist and check that the console script launches
and the packaged `.env` templates read from each: no step uploads those artifacts, keeps them past the job, or holds a
registry credential they could be pushed with
([`configuration/operations.md#continuous-integration`](configuration/operations.md#continuous-integration)).

Maintainers publish to PyPI locally using an API token scoped to `chipping-orchestrator`. Store the token in a
credential store outside the repository and expose it as `POETRY_PYPI_TOKEN_PYPI` only for the upload. Keep it out of
`.env`, GitHub Actions secrets, and Poetry's saved configuration. For the procedure, see
[Publishing to PyPI](../CONTRIBUTING.md#publishing-to-pypi).

The [documentation workflow](../.github/workflows/docs.yml) publishes the static site on pushes to `main` and manual
runs on `main`, through the `github-pages` environment. Restrict that environment's deployment branches to `main`
([`configuration/operations.md#github-pages-setup`](configuration/operations.md#github-pages-setup)).
The [fuzz toolchain workflow](../.github/workflows/fuzz-toolchain.yml) publishes one container image, the CPython and
Poetry the fuzzing image copies in, from its `publish` job on a push to `main`. That job checks nothing out and runs
nothing from the checkout: it pushes the image an earlier job of the same run built, through the `fuzz-toolchain`
environment, which an operator restricts to `main` and gives required reviewers, with the run's own `packages: write`
token and no stored credential. It offers as a pin only the digest of the image its own run built, once the registry
serves that digest under the recipe's tag without a credential, and offers none for another image already there. A
version pushed to that package any other way changes neither that nor what a pinned digest resolves to
([`configuration/operations.md#the-fuzz-toolchain-workflow`](configuration/operations.md#the-fuzz-toolchain-workflow)).
The Scorecard workflow's `publish_results` publishes only this repo's own score to the OpenSSF API, authenticated by
OIDC rather than a secret and reachable from `main`, the weekly schedule, and `workflow_dispatch` alone.
For any package-publishing or additional deploy workflow:

- Run it only on `push` to `main` (a protected branch) or on pushes of tags covered by a **protected tag ruleset**
  (`Settings → Rules → Rulesets → New tag ruleset`). Never on `pull_request` or `pull_request_target`, and never
  on an unprotected tag pattern. Without a protected tag ruleset, drop the tag trigger and publish from `push` to `main`
  only.
- The protected tag ruleset must restrict tag creation / update / deletion to the same named maintainer set as the
  `main` rule, so an attacker who lands a benign PR cannot then push a release tag to trigger the deploy.
- Put the credentials behind a GitHub **environment** with required reviewers, and scope the environment to the
  protected branch / tag patterns (`Settings → Environments → Deployment branches and tags`) so secrets cannot be
  read from any other ref.
- Keep `permissions:` minimal — only the scopes the job actually needs (`id-token: write` for OIDC, `contents: read`
  for checkout, etc.).
- Do not call `actions/upload-artifact` with sensitive content from a fork-PR-triggered job.

### Backup and restore drills

GitHub holds the durable state:

- **Code and history** — the git repository on github.com.
- **Per-issue workflow state** — the workflow label + pinned `<!--orchestrator-state ...-->` JSON comment on each
  Issue (schema in [`state-machine/labels-and-state.md`](state-machine/labels-and-state.md#pinned-state)).

One per-issue record lives on the orchestrator host instead: the quota retirement record an Antigravity developer
launch arms, `WORKTREES_DIR/.issue-writer-claims/repo-<id>-issue-<n>.quota-retirement`
([format and recovery](configuration/operations.md#running-more-than-one-poller)). Until the pinned comment takes the
retirement of a conversation an account quota stopped, that record is the only place it is owed, and every developer
launch on the issue reads it first. Restoring an Issue restores its progress, except for an owed retirement the
comment never took: a host restored without the record could resume the stopped conversation.

Operator drill checklist (run at least once after setup, then on a recurring cadence):

1. Confirm a current clone of the repo exists off the orchestrator host, tracking `main`.
2. Export open / recently-closed Issues via the GitHub API (`gh issue list --state all --json …`) off-host. The
   pinned-state JSON comment is part of the export.
3. Back up `WORKTREES_DIR/.issue-writer-claims/` with the pollers stopped, and restore it into the new
   `WORKTREES_DIR` before the first poller starts; moving one repository between roots on a host, such as into an
   agent container's, moves its records with `docker/deployment.sh transfer-records`, which backs up both roots'
   records of it first, as the [runbook](configuration/operations.md#moving-a-repository-between-roots) describes.
   Where they cannot be restored, list every Issue an Antigravity developer ran on whose record did not read `{}`,
   and settle or write each one by hand on the new host, as the
   [runbook](configuration/operations.md#running-more-than-one-poller) describes, before any poller runs.
4. Verify that restoring target clones, that directory, and running `chipping-orchestrator run` against the restored
   `WORKTREES_DIR` recovers in-flight Issues from their labels + pinned comments and those records — the documented
   restart contract ([`configuration.md#what-survives-a-restart`](configuration.md#what-survives-a-restart)).
5. Confirm each configured repository's `~/.config/<owner>/<repo>/token` (or whatever `ORCHESTRATOR_TOKEN_FILE` points
   at) is backed up out-of-band; the personal access token is not stored in the repo and not recoverable from a code
   restore alone.
6. Where the analytics database holds history worth keeping, take its logical backup with
   `analytics-db/storage-migration.sh backup` while the sync is suspended, and rehearse a restore of it into a
   throwaway container and an empty directory with `restore` and `compare`, as steps 3 to 5 of the
   [migration procedure](configuration/external-storage.md#migrating-an-existing-deployment) run them. A replay
   rebuilds only the records the analytics JSONL file or an archived copy still holds: retention prunes the file and
   a disabled sink writes none, so the backup is what keeps older history.

The analytics database, its backups, and the logs are runtime state outside every checkout and project mount
([external storage](configuration/external-storage.md)): a tree an agent can reach exposes the database password, the
analytics records, and the cleartext issue and repository text the logs carry. Only the operator moves them, and
mounting a tree that contains this checkout or its runtime data into an agent's environment waits for the operator's
confirmation that they are external, as the
[storage gate](configuration/external-storage.md#who-runs-it-and-what-it-gates) describes.

Worktrees under `WORKTREES_DIR` are cache, not state — losing them only forces the next tick to re-create the worktree
from `origin/<base>`. Its `.issue-writer-claims/` namespace is not: the claim files are disposable once every poller
has stopped, but a quota retirement record beside one may carry an obligation GitHub does not.

### AI-generated code review, tests, and scans

Every PR opened by the orchestrator is AI-generated, so the policy is the workflow's normal path, not an extra step:

- **Independent reviewer agent.** The `validating` stage spawns a fresh reviewer against `git diff
  origin/<base>...HEAD`
  ([`state-machine/delivery-stages.md#_handle_validating`](state-machine/delivery-stages.md#_handle_validating-label-workflowvalidating)). It uses a
  different agent role from the implementer (`REVIEW_AGENT` vs. `DEV_AGENT`) and starts with no shared session state.
- **Local verify gate.** When the reviewer says `APPROVED`, the orchestrator runs `VERIFY_COMMANDS` in the per-issue
  worktree before relabeling to `workflow:documenting`
  ([`configuration.md#local-verification-gate`](configuration.md#local-verification-gate)). Set
  `VERIFY_COMMANDS=python3 -m pytest -q;ruff check .` (or your project equivalent) so an AI-produced regression is
  caught locally before the PR is advertised to humans for merge.
- **CI on every PR.** The `lint`, `repository`, `dashboard`, `ci`, `dependency-review`, and documentation `build`
  checks run on every PR, and [Required checks](#required-checks) lists what each one covers. Mark every one of those
  checks **required** in branch protection.
- **Human merge by default.** The orchestrator is permanently manual-merge-only — it pings HITL handles when a PR is
  mergeable, and its GitHub client has no merge call. A human clicks Merge on every PR that lands.
- **Sandboxing reminder.** Agents are spawned with sandbox-bypass flags; the host (or container / VM) is the real trust
  boundary. Agent env is stripped of GitHub tokens, production-secret-shaped vars, and credential-file locators, but a
  hostile dependency executed inside a verify command still runs as the orchestrator's OS user. Keep the orchestrator on
  its own host or in a dedicated VM / container; do not co-locate it with other workloads' secrets on the same user
  account. The [agent image](configuration/operations.md#container-images) carries the orchestrator and the three
  agent CLIs for such a container; whatever the container mounts, its agents can reach. The
  [agent container boundary](#agent-container-boundary) lists what its Compose service confines and what stays the
  operator's.

## Agent container boundary

Agents run with their CLIs' approval and sandbox checks off, so what they can reach is whatever their environment
can. The [agent service](configuration/operations.md#running-the-agent-container-as-a-service) narrows that
environment to a container. This section says what that container holds back and what it does not.

**What the files set.** [`../docker/compose.yml`](../docker/compose.yml) mounts the agent home volume, one project
directory, and the external logs leaf, and no other host path, device, Docker socket, or SSH agent; in token-file mode,
`deployment.sh up` adds a bind of each listed token file alone, read-only. It runs the image's non-root account on a
read-only root with no capability, `no-new-privileges`, Docker's default seccomp profile, and private IPC and cgroup
namespaces; bounds CPU, memory without swap, processes, `/tmp`, and Docker's log of the container; and joins a bridge of
the deployment's own that carries no traffic between its containers.
[`../docker/deployment.sh`](../docker/deployment.sh) `check` refuses settings that would mount the host's home, the
settings file, the external state directory outside its logs leaf, Docker's data root, or the home volume's storage,
whether through the project directory, the logs leaf, or an existing directory a local home volume binds. It compares
resolved paths alone: a filesystem mounted beneath one of those directories, which a bind mount
[carries with it](https://docs.docker.com/engine/storage/bind-mounts/#recursive-mounts) by default, is the operator's
to keep sensitive storage out of.
[`../tests/repository/test_deployment_containment.py`](../tests/repository/test_deployment_containment.py) checks
the container Docker creates from them and what it reaches from inside.

**What the container is given.** The service passes only the settings the start and the polling need, each named in the
file: the repositories, the worktree root, the log directory and sinks, the issue authors, the verification commands,
and the CLIs to check. The orchestrator inside still reads the `.env` in the home volume for every other setting, as on
a host, with the service's environment winning for those it passes and any GitHub token there ignored. A GitHub token
reaches the container one of two ways, never through a settings or `.env` file: each repository's token file bound alone
and read-only at the path the orchestrator reads it from, with neither `GITHUB_TOKEN` nor `ORCHESTRATOR_TOKEN_FILE` in
the container's environment, or a `GITHUB_TOKEN` the shell starting the service exports, passed by name. On the host,
`deployment.sh check`, which `up` runs first, refuses a repository left without one, by name, a token given both ways,
a settings file that gives `GITHUB_TOKEN`, an alias of it such as `GH_TOKEN`, an `ANALYTICS_DB_URL`, off or not, or a
`POSTGRES_PASSWORD` or `PGPASSWORD`, and a token file that does not exist, lies inside a directory the container mounts,
or is the settings file; `render` and `probe` refuse a credential the settings file gives, and a token given both
ways, before running anything. All three refuse, before Compose reads the settings with the value of a credential
the shell exports in them, so that neither its diagnostics nor what it renders can quote one, a setting Compose fills in
from a token, an `ANALYTICS_DB_URL` that is not off, or a database password the shell exports, as a verification command
reading `$GITHUB_TOKEN` outside single quotes would be, which would carry the credential past the filters that keep it
from the agents and verification commands, and a value spanning lines a further line of which reads as a setting, which
would hide one from the check; `probe` checks the settings with its `REPOS` placeholder in place, as it runs them.
Compose's diagnostic for a line of the settings file it cannot parse may quote that line, whatever it holds, a
credential the file gives included. In the container, the start checks refuse, before anything polls, a repository whose
token is missing, empty, or unreadable, by name, a token file that does not decode as UTF-8 among settings that do not
load, naming neither, an `ORCHESTRATOR_TOKEN_FILE` in place of the files, an `ANALYTICS_DB_URL`, and a
`POSTGRES_PASSWORD` or `PGPASSWORD`.
[`../tests/repository/test_deployment_credentials.py`](../tests/repository/test_deployment_credentials.py) and
[`../tests/repository/test_deployment_lifecycle.py`](../tests/repository/test_deployment_lifecycle.py) check both modes.

**The analytics sync.** The deployment's
[scheduled analytics sync](observability/analytics-database.md#scheduled-sync-in-a-container) runs in a container and
Compose project of its own, from the `runtime` image, with no agent: it mounts the external logs directory read-only
and the database's libpq password file as a secret, no other host path, carries no GitHub token, clone, agent home, or
sign-in, and joins the database's network alone. The password reaches it in that file only, and
[`../docker/analytics-sync.sh`](../docker/analytics-sync.sh) `check` refuses a password file its group or others can
open, and a settings file that sets the database URL or a password, unless the launching shell exports the same name,
whose value Compose reads in the file's place and so hides the file's from the check.
[`../tests/repository/test_analytics_sync_compose.py`](../tests/repository/test_analytics_sync_compose.py) and
[`../tests/repository/test_analytics_sync_live.py`](../tests/repository/test_analytics_sync_live.py) check it.

**Recreation, rollback, and host polling.** Nothing a deployment keeps lives in its container, so the operator
recreates it with `deployment.sh up`, which stops the old container with `SIGTERM` first, ending each agent's process
group, and rolls back by setting `AGENT_IMAGE` to the previous tag kept on the host and running `up` again, as
[start, recreate, and roll back the service](configuration/operations.md#start-recreate-and-roll-back-the-service)
describes; a rollback returns the code alone, and an older build reads only the formats it knows. Host polling with
the systemd user service or [`run.sh`](development.md#development-restart-wrapper) stays supported for repositories no
deployment polls. Each repository has exactly one poller, and moving one between a host poller and a deployment, in
either direction, stops every poller over either worktree root first, keeps the root of every repository left behind
where it was, and moves its host records, worktrees, conversations, and the audit log a retried rebase finish reads,
as [cutting a repository over](configuration/operations.md#cutting-a-repository-over) orders; a rollback restores that
state and restarts the host poller before the deployment's outbound policy is removed.

**What stays the operator's.**

- **The host and the LAN.** A bridge keeps containers apart from each other, not from the host: without a firewall,
  the container reaches every port a host service listens on beyond the host's loopback, through any of its
  addresses, a port the host publishes on all of them included, and every machine the host routes to. A port bound
  or published on the host's loopback alone, as [`../analytics-db/compose.yml`](../analytics-db/compose.yml)
  publishes the analytics database's, stays out of reach with or without a firewall. The operator adapts
  [`../docker/outbound-policy.nft`](../docker/outbound-policy.nft), one table listing every deployment's bridge and,
  beside the private ranges it starts with, every other prefix the LAN uses; installs it before the service starts;
  verifies it with the reachability probes against a baseline probed without it; and owns it from then on. Nothing
  in this repository installs or changes a host rule. The policy judges new connections: one already established
  when it loads, or when a reload closes its destination, carries on until it ends.
- **The public internet.** The example policy leaves every public address open, since the providers, GitHub, and
  package sources need it. An agent can send what it can read, its sign-ins and the code included, anywhere public;
  narrowing egress to named hosts takes a filtering proxy, which these files do not provide.
- **The tokens.** The agents' and the verification commands' environment carries no GitHub token, since the
  orchestrator filters it out, but the agents run as the orchestrator's account and can read what it can: a bound
  token file, or the orchestrator's own environment holding a launch token. Docker also shows a launch token in the
  container's configuration to anyone the daemon answers. Give each repository a fine-grained token limited to it,
  which bounds what one can do.
- **What the mounts hold.** Everything under the project directory is the agents' to read and change: the clones
  with their history and hooks, and every worktree. Mounting `~/git` instead adds every sibling checkout, its ignored
  files, such as `.env` files and tokens, and its uncommitted work. The logs carry the issue and repository text the
  orchestrator logs, and the home volume the sign-ins the agents spend; the agents can read both. A checkout of this
  repository under a mount is theirs to rewrite too, so the operator runs the deployment's Compose commands, scripts,
  and policy installation from one outside every mount.
- **Storage bounds.** Docker bounds neither a bind mount nor a local volume. The project directory, the logs, and
  the home volume are bounded only by the filesystems the operator puts them on, and a local volume shares Docker's
  data root with every other volume, image, and container unless it is bound to a filesystem of its own.
- **The shared kernel.** A container is not a virtual machine. It shares the host's kernel, so a kernel flaw
  reachable through the system calls the default seccomp profile allows can break out of it. Docker does not remap
  users unless configured to, so the container's account is the host account with the same IDs, the account that
  owns the project and log directories: whatever else that account can reach on the host, an escape reaches next.
  Keep the kernel and Docker patched, give the deployment a host account that owns nothing else, and run the
  container on a host or virtual machine of its own where an escape must not reach anything more. Rootless Docker
  or user-namespace remapping narrows an escape further, but changes the IDs the image and the home volume have to
  match, which these files do not set up.

## Comment trust boundary (`ALLOWED_ISSUE_AUTHORS`)

The orchestrator feeds issue- and PR-thread comments to coding agents as workflow-driving instructions. On a public
repo that is a prompt-injection surface: any account can post a comment that steers an agent, resumes a parked session,
or re-triggers work. `ALLOWED_ISSUE_AUTHORS` is the operator's control, and it is required: the maintainer logins it
lists are both the pickup allowlist and a comment trust boundary enforced by the shared `github/comments.py` helpers
(`is_trusted_author` / `filter_trusted`). The env-var reference is in
[`configuration.md#agent-roles`](configuration.md#agent-roles); the full per-surface filter list is in
[`state-machine/delivery-stages.md#user-content-drift-detection`](state-machine/delivery-stages.md#user-content-drift-detection).

The security posture:

- **Required, so never open by omission.** An allowlist that names nobody would trust every author, so no launch mode
  starts on one: while the setting is unset, empty, or left empty once blanks, commas, and leading `@` are stripped,
  every run — `--once` and `--cleanup-terminal-artifacts` included — exits with status 1 and an error naming the
  setting, before it makes a GitHub call, claims the host, or launches an agent. A deployment that forgets it fails
  loudly at startup rather than running with the boundary down.
- **Visible, not deleted.** An untrusted comment stays on the GitHub thread for humans to read; the orchestrator never
  hides, edits, or deletes it. What changes is only its *use as workflow input* — it is omitted from agent prompts,
  the `user_content_hash` drift signal, every awaiting-human resume signal (including the base-sync auto-rebase
  retry-unpark, the `/orchestrator add-review-rounds` review-cap command, the `/orchestrator continue` that
  renews a spent per-issue spawn budget under `workflow:decomposing` or `workflow:implementing`, and the
  `/orchestrator add-agent-runs N` that widens a spent lifetime agent-run allowance, and the
  `/orchestrator authorize-oversized <commit>` that publishes an oversized committed candidate unsplit), and the
  `in_review` / `fixing`
  PR-feedback loop. So an outsider on a public repo cannot inject instructions into an agent, resume a parked session,
  retry a parked rebase, buy an agent run out of an exhausted budget or off a spent lifetime ceiling
  ([below](#bounded-agent-spend-per-issue-max_agent_runs_per_issue)), bypass the added-line ceiling on a change
  nobody reviewed, route
  `in_review` to `workflow:fixing`, or shift the drift hash, while the audit trail of what they said stays intact. An
  untrusted request for more agent runs is not even answered: a receipt is a comment somebody else's word paid for,
  and posting one would spend the watermark a trusted operator's own command is read against.
- **One retention, and it is the orchestrator's own words.** The `discussion` stage rebuilds the whole conversation
  into a prompt whenever a round has no session to resume, and it is itself half of that conversation: with the
  allowlist naming the maintainers and not the account the token belongs to — the shape an operator lands on by
  writing down only the humans — the rebuild would otherwise hand a fresh agent the human's answers by number with
  the numbered questions they answer missing. So that prompt keeps comments the orchestrator *posted*, and only
  those. The evidence is the `orchestrator_comment_ids` recorded at post time, never the `_ORCH_COMMENT_MARKER` in
  the body: the marker identifies the same comments to the scans that DROP them, where anyone pasting it costs only
  themselves their own comment, whereas admitting a comment on it would be an allowlist bypass any author could write.
  No third-party comment is retained anywhere, and any other prompt that retains one keeps it by those same ids. The
  recovery follow-up's own `<!--orchestrator-recovery-followup-->` marker is read the same drop-only way, and is bounded
  the same way: it is how a self-recovered park recognizes the notice it already posted, so pasting it suppresses one
  "no action needed" follow-up and leaves the operator's original @-mention standing — noisier, never more permissive.

  One road adds to that ledger without having posted, and it is bounded so the same bypass is not available there
  either. The implementing size gate's authorization park posts before any write records the id of what it posted,
  so a process dying in that one API call leaves a sentence of the orchestrator's own that nothing can attribute —
  read back as a human's guidance, it would resume a developer against the orchestrator's own prose and carry the
  watermark over whatever an operator wrote beneath it. What answers that is the **receipt**
  (`implementing/late_authorship.py`): a `sha256` over a fresh secret AND the exact body, recorded on the pinned
  record before the comment exists, with the secret itself carried in the comment that goes out. The repair
  recomputes that hash over each candidate body and admits the EARLIEST comment whose own body answers it — so the
  digest is never matched as text, which matters because the record holding it is itself a public comment: pasting
  it back proves nothing, and a reply quoting the sentence is a different body and hashes differently. No watermark
  moves and the entry is dropped, so what an attribution buys is one comment recognized as ours and nothing else.
- **Filtering is fail-safe.** A comment whose author failed to load (empty login) is untrusted. On the awaiting-human
  resume paths (and the auto-rebase retry-unpark) the filter runs on the whole comment batch up front, so an untrusted
  comment there never advances the consumed-watermark nor is marked read — it is re-filtered on each later tick
  rather than silently absorbed as a new baseline. The late size gate's own content fingerprints read the same way:
  they are taken over the trusted thread alone, and both the watermark they advance and the shared
  `last_action_comment_id` they mark read stop at the highest TRUSTED comment, so an outsider posting above one is
  neither folded into a baseline nor marked read on their behalf. The `in_review` drift path answers the same
  question on its own second surface: an untrusted PR-conversation comment reaches neither the prompt nor the
  delivered half of that prompt's frozen record, but the record still NAMES it, as refused. That is what lets the
  watermark carry behind the run cross it, so a later tick does not re-scan it as fresh feedback — and it is why
  refusing an entry outright would be the worse answer here, since a comment nothing recorded stops that walk on it
  for good.
- **Third-party Bot/App handling is deliberate.** Two distinct mechanisms apply. The `user_content_hash` drift hash,
  the late size gate's local content fingerprints beside it, and the community-contribution PR sweep exclude Bot /
  GitHub-App accounts (Dependabot, Renovate, CI bots) structurally via GitHub's `user.type == "Bot"` flag, independent
  of the allowlist. The comment trust boundary itself does not: on the
  prompt / resume / PR-feedback surfaces a bot is gated like any other author — trusted only when its own login is
  explicitly listed. So an intentionally allowlisted automation account still works; an unlisted one does not. The
  community sweep also leaves alone every pull request that is an issue's own artifact: one the token's own account
  opened, matched against the login [pinned state is authenticated by](#pinned-state-authentication), and one standing
  on a branch of this repository in the orchestrator-owned `orchestrator/` namespace, which a publication adopts
  whoever opened it. What is written to such a pull request is that issue's dispatch to decide.
- **The pickup half has exactly one bypass, and it is a repository permission.** The allowlist's other job is gating
  *automatic pickup* of an unlabeled issue — the one route a stranger reaches by filing one. The restart of a late
  split whose cancellation completed does not ask it. That path is reachable only by an operator **removing** the
  `rejected` label from a reopened issue, which GitHub grants only to accounts with write access to the repository,
  and it is decided against the orchestrator's own authenticated pinned comment
  ([below](#pinned-state-authentication)) rather than against anything the issue's author wrote. So the authorization
  is the gesture plus that record, and an outsider acting alone reaches none of it — while an outsider's issue an
  operator has deliberately restarted does run. This is the same standing a human already has by applying a workflow
  label by hand, which is the documented way to drive any issue the allowlist would otherwise skip
  ([`configuration/operations.md`](configuration/operations.md#restarting-an-issue-whose-cycle-was-cancelled)).
- **Scope is comment content, not capability.** This boundary keeps untrusted *words* out of agent prompts and workflow
  signals; it is not a sandbox. Agents still run as the orchestrator's OS user with sandbox bypass, so the host remains
  the real trust boundary (see [above](#ai-generated-code-review-tests-and-scans) and
  [`architecture.md#design-constraints`](architecture.md#design-constraints)).

## Bounded agent spend per issue (`MAX_AGENT_RUNS_PER_ISSUE`)

The scarce resource this deployment actually spends is agent time on the host: every workflow label an issue wears can
put a `codex`, `claude`, or `agy` process in front of it, with sandbox bypass, for as long as the agent takes.
The comment trust boundary above decides *whose words* reach one of those processes;
this control decides *how many of them one
issue may ever start*. Both matter, because the loops that spend agent time are not all reachable by a stranger — a
review that keeps requesting changes, a resumed session that keeps failing, a candidate that keeps coming back
oversized, and a rebase that keeps resetting the review round are all things the workflow does to itself.

`MAX_AGENT_RUNS_PER_ISSUE` (default 50, `0` = unlimited) is the bound. The env-var reference is in
[`configuration.md#cadence-and-budgets`](configuration.md#cadence-and-budgets); the mechanism is in
[`state-machine/labels-and-state.md#the-agent-run-circuit`](state-machine/labels-and-state.md#the-agent-run-circuit).
The security posture:

- **One boundary, charged before the process exists.** The charge is taken at the single low-level call every role
  starts a process from, and it lands durably *before* the spawn. A run that crashed, timed out, or was killed by the
  shutdown sweep is therefore still spent — those are exactly the runs a crash loop would otherwise repeat for free.
  A gate written into each spawning handler would be a gate the next handler is added without.
- **Lifetime, and no clock reopens it.** Unlike the 24h spawn budget, which empties on the clock, and the
  review-round cap, which a base rebase or a recovered conflict puts back to zero, nothing returns a run: not the next
  day, not a park a human answered, not a cancelled cycle, not a restart, and not an operator widening the setting
  afterwards. The counters that *do* reset — `review_round` after a base rebase or a recovered conflict,
  `dev_resume_count` behind session rotation, the retry window — are deliberately not this one, so an issue cannot
  loop its way to unbounded spend through any of them.
- **Work that has ENDED steps past it, and buys nothing doing so.** A closed issue, or a recorded pull request that
  has merged or been closed, reaches a terminal below rather than a road that spends anything — and a park nothing
  lifts would otherwise stand over work a human already decided, since a lifetime total buys no clock. That reading
  is taken BEFORE the command below is read, so an issue whose work is over never consumes a grant, never widens an
  allowance, and never collects a receipt for one. It fails *open*: a remote that would not answer lifts nothing.
- **The one thing that BUYS past it is trusted and bounded.** A spent ledger parks the issue on `agent_run_limit`,
  held by the dispatcher ahead of every stage handler. The only answer is `/orchestrator add-agent-runs N` from an
  author the `ALLOWED_ISSUE_AUTHORS` boundary trusts, on a line of its own, with `N` a whole number no larger than
  `MAX_RUNS_PER_COMMAND` (50) — so a typo costs at most one bounded grant and a human who wants more says so again, on
  the record. The grant writes an absolute ceiling (`agent_run_allowance` = `used + N`), never an increment, so a
  command read twice buys the same runs once. An untrusted request is not even answered.
- **Never read below the usage meter.** The count is never read below the `issue_agent_runs` meter the usage
  accounting keeps. Every exit that meter counts was a launch charged first, so it never runs ahead of the count; it
  answers only where the count itself is gone or unreadable — a hand edit with the orchestrator's own login, a
  truncated write — which then reads what the meter saw rather than zero, instead of handing the issue a fresh
  lifetime.
- **Turning it off is a deliberate act.** `MAX_AGENT_RUNS_PER_ISSUE=0` means nothing turns a run away. The meter keeps
  counting under it — so an operator who turns the bound back on is measuring against a real total rather than
  against zero.
- **Scope is spawn count, not capability or cost.** This bounds how many processes an issue starts; it is not a token
  budget, not a rate limit, and not a sandbox. Token and cost accounting is the usage parser's
  ([`observability/usage.md`](observability/usage.md)), and the host remains the real trust boundary
  (see [above](#ai-generated-code-review-tests-and-scans)).

## Pinned-state authentication

The workflow's durable state — the `<!--orchestrator-state ...-->` JSON comment — is authenticated separately from the
`ALLOWED_ISSUE_AUTHORS` boundary above. That allowlist decides which comments are *workflow input*; it does **not**
decide which comment holds *authoritative state*. `read_pinned_state` trusts a comment as state only when **both** hold:
it is authored by the account backing the orchestrator's token (resolved once from `GET /user` and threaded into
worker-thread clients), **and** its entire body is the state marker — exactly what `write_pinned_state` emits.

- **Author, not marker presence.** Any account can post — or edit an older comment to carry — the hidden state marker.
  Trusting the first marker by document order would let an outsider preempt the real pinned state and steer agent
  session fields, branch / PR selection, and terminal branch cleanup (CWE-345). A foreign author's marker is skipped
  before its body is parsed, so it cannot even shadow state with malformed JSON. A client that does not know that
  account authenticates no comment at all rather than fall back to the marker alone: it reads no record and writes
  none, since it could not tell a refused record from an issue with nothing pinned.
- **State-only body, not embedded substring.** The author check alone is not enough: the orchestrator posts ordinary
  comments (e.g. decomposer rationale via `_post_issue_comment`) whose text is attacker-influenced, and does so before
  the real state comment exists on a manually-labeled issue. Such a comment that merely embeds a marker in prose is not
  state-only, so it is never mistaken for state — only a comment that is *nothing but* the marker qualifies. Where the
  payload runs is decided by the ordinary comment marker, which the comments the orchestrator posts through its shared
  helpers carry —
  appended at its end, or wherever its text already put it — and which a state comment carries only inside a JSON
  string, a key or value it had no room to escape. Whatever the payload is — an object closed by its brace or cut short
  of it, an array, a string, `7` — it is read as JSON strings and the text between them: a string spans anything, raw
  terminators and that marker included, and one cut open runs to the terminator, even where the cut fell inside an
  escape; the text between strings never spans the marker, and the body may not end on it. So a corrupted record a
  truncated write or a hand edit left — `[]`, `["-->"]`, a raw object cut short — is identified and refused whatever
  its strings quote, save one cut exactly where it ends on a quoted marker, which is byte for byte an ordinary comment
  carrying the appended one; ordinary prose opening on a forged marker — terminated or not, or followed by the
  appended marker — never reads as state. The one ordinary comment that still reads as a record is one whose text is
  built as JSON quoting the marker inside a string, which nothing in a comment's content can tell from a record that
  quotes it.
- **Version-1 admission and refusal.** Authenticated comments undergo schema-version admission
  (`github.pinned_admission.admit_pinned_comment`): only an object carrying an actual integer `schema_version` equal to
  `1` is admitted as current state. Missing versions, booleans, strings, floating-point numbers including `1.0`,
  unsupported integers, malformed JSON, and non-object payloads are refused, JSON the reader will not decode (an
  integer past the digit limit, a number that is not finite such as `NaN` or `1e309`, nesting past the recursion
  limit, a bound the reader holds itself whatever the interpreter's decoder would build) included, so no payload
  raises out of admission without its comment's identity. Refused records are preserved unchanged
  on GitHub and retain refusal reasons and version metadata locally; neither `write_pinned_state` nor
  `edit_pinned_state` may overwrite them, create replacements beside them, or silently stamp them as current, and the
  whole-state write raises `RecordRefused` over one rather than returning, so its caller stops.
  Both decide on one walk of the thread that admits every comment it passes, the one they rewrite included, and land
  from that same read, so a stale comment id cannot steer a write onto a refused record, and no second read leaves a
  gap for a record turned refused between the admission and the write. Genuinely new pins are stamped with
  `schema_version: 1` on their first write.
- **The strict edit authenticates its target again.** The in-place edit a guarded commit lands through
  (`edit_pinned_state`) rewrites the comment it names only while that comment still passes both checks above, is
  admitted as supported, and still reads as the record the write was derived over. An authenticated comment refused
  admission ahead of it stops the edit, so a stale id never reaches past it to a later comment, and so does a supported
  record ahead of it, which every reader now takes instead, so nothing is laid on either; an outsider's comment ahead
  is no record and blocks nothing. Neither writer sends a state the next reading would refuse. It never posts:
  a pinned comment
  that was deleted, or edited into
  anything that is no longer state, is refused rather than recreated beside whatever replaced it. The legacy write keeps
  recreating a vanished record for the callers that rely on it when no authoritative record exists.
- **Independent of the comment boundary.** This authenticates *which comment is state*; `ALLOWED_ISSUE_AUTHORS`
  authenticates *which comments are input*. Both are enforced independently, and the state boundary does not depend on
  which logins the allowlist names.

## What a trusted pinned record still cannot license

The section above authenticates *which comment is state*. It does not make that comment's contents true: the account
backing the token wrote it, but a maintainer's hand edit, a half-written record a crash left, and a remote that moved
since all leave a trusted comment claiming something GitHub no longer agrees with. What a publication does is
irreversible there — a force-push over somebody's work, a second pull request opened over work the first already
carries — so the publication side proves the record against the remote rather than acting on it. An authenticated
comment refused admission licenses nothing at all: it reads back empty and flagged unparsed or unsupported, ordinary
dispatch of its issue stops before any guard or handler with nothing written, the base refresh rebases, pushes,
resets, and recovers nothing in its worktree, the terminal-artifact maintenance pass keeps every checkout and branch
of its issue, every guarded commit over it refuses, a verification-evidence write over it holds rather than landing, a
parent's split seed, recovery repair, or dependency release of a child carrying one writes nothing to that child and
leaves the split unpublished, and a parent's merge finalize or snapshot notice writes nothing to such a child, nor
deletes the snapshot it was cut from
([C-03](contracts.md#c-03-persisted-and-externally-consumed-formats)).

- **An agent's own verdict cannot waive the added-line ceiling.** `late_exempt_sha` records that a late adjudication
  ruled a committed candidate one coherent change, and an adjudicator is an agent — so on its own it says a decision
  was made and nothing about who made it, which is the one claim a guard against agents publishing unreviewed bulk
  may not be waived by. A commit it names alone is therefore measured like any other candidate, and an oversized one
  parks `late_unauthorized_exemption` for an operator instead of publishing. What skips the reading is that field
  asked together with the `late_override_*` group a trusted whole-comment `/orchestrator authorize-oversized
  <commit>` writes, both naming the same commit — and the group is PROVED rather than read, since every term of it
  but one is the pinned comment agreeing with itself: the contribution between the pair it records is fingerprinted
  again at the gate and held to the digest it carries, so a hand edit that names this candidate over a pair nobody
  froze costs a measurement rather than buying a bypass. An exemption whose authorization went with the answer it was
  given for, one a hand edit damaged, and one whose digest no longer agrees are the same answer, and none of them is
  repaired or deleted to reach it. The same question is asked of a publication DEBT before it is spent and of a
  rewrite before an exemption may move onto the commit it produced
  ([`state-machine/labels-and-state.md`](state-machine/labels-and-state.md#pinned-state)). Both halves are bound to
  one commit on one issue, and neither travels: work committed on top of the authorized commit is measured as the
  fresh candidate it is, and a child a split creates carries neither record — so no decision an operator made about
  one change reaches work nobody has read. A workflow rewrite moves both only from one exact commit onto one other, and
  only where the owner that ran it proved the rewritten contribution fingerprints canonically to the accepted one: a
  reviewer's fix, the documentation pass, an agent's conflict resolution, and a replay that changed one covered byte
  are each measured afresh, and no addition count, commit subject, similarity score, or `git patch-id` is ever read as
  that proof
  ([`state-machine/labels-and-state.md#exemption-identity-and-rotation`](state-machine/labels-and-state.md#exemption-identity-and-rotation)).
- **A record nobody wrote authorizes nothing.** Every writer of an approval or a permission records the whole of
  it, so a reader takes the absence of a required member as no grounds rather than as an earlier producer's default.
  An approval with no `review_approved_subject` read whole covers no report and no requirements, whether or not a
  report has settled; one beside no `review_approved_evidence` claim rests on no evidence; either is handed back
  for a review rather than moved on, documented, or announced as ready. A recorded squash is published -- by its
  recovery, or by the reconciliation paying its size gate's debt on any label -- only while its approval reads whole,
  names the head the squash was planned over, rests on evidence still standing, and still covers the report and
  requirements standing now; where the pull request seems to stand waives none of that, and a collapse record that will
  not read binds no approval. Otherwise it is parked rather than published -- save a landing the issue's own publication
  receipt proves, over a checkout on exactly the receipted commit with no other push owed. The recovery is bound to that
  commit: a checkout that moves off it refuses, and the push is leased on it, so it publishes nothing new before a fresh
  review. A `late_approved_sha` with no `late_approved_basis` this build can read is damage, never the gate's own debt,
  so it buys no unmeasured push. A rewrite permission beside an attempt record with no declared terms is bound to no
  publication and is *unvouched*, and an anchor beside none of its terms is parked by the recovery that reaches it, with
  the attempt kept: nothing is pushed, reset, or finished on it there. On a label the refresh drives, the pull request
  is asked for ahead of that recovery, and the handoff that ends the attempt of one merged or closed asks for no terms.
  The one absence still read as current is an exempt commit with no semantic identity, which the settlement records
  whenever the accepted contribution would not fingerprint: it exempts that exact commit and nothing else, and
  confers no transfer and no authorization
  ([C-03](contracts.md#c-03-persisted-and-externally-consumed-formats),
  [C-09](contracts.md#c-09-reports-review-subjects-and-verification)).
- **A base-relative reading is only as good as the base, and the base ref is agent-writable.** A transfer moves an
  exemption onto a rewritten commit only where both contributions fingerprint alike, and a contribution is what a
  candidate adds *over its base*. A rebase chooses that base, and the fork point behind the object it produces is
  resolved against `refs/remotes/<remote>/<base>` — a ref in the object store the issue's own worktree shares, which
  anything running there can repoint after this tick's fetch. Replayed onto a base carrying work no remote has, the
  rewrite fingerprints to exactly the digest the adjudication recorded while the commit it produced carries that
  work and the adjudicated change together, so the permit would waive the reading for bulk nobody saw. The permit
  therefore freezes the base branch from what the REMOTE says it is at and refuses a recorded base that tip does not
  reach — reachability rather than equality, since the branch advances on its own and a squash collapses over a fork
  point the branch has had for days. Refusing costs the transfer and never the decision: the exemption stays where
  the adjudication put it and the ordinary cumulative gate measures the rewritten commit.
- **A publication receipt is a group, and a partial one is damage.** `implementing_published_sha`,
  `implementing_published_lease` and `implementing_published_pr` are written in one call and cleared in one call, so a
  group that reads back partial — a key that has gone, a value this build cannot read, a commit with no number beside
  it — is a record nothing here produced. Every other reader in the domain is fail-closed and sees such a member as an
  absence, which is exactly wrong for one deciding whether the record is *sound*: read as "no receipt" the candidate is
  published, and the write behind that push puts a fresh group down over the damage, destroying the only evidence an
  operator had. So it is refused at the size gate's own door, and by their own reconciliations on the two roads that
  have no such door — `DECOMPOSE=off` with no caller-named candidate, and the accepted settlement. The park writes
  nothing else: the receipt, the recorded number, the approval and any debt all stand for the terminal or the retry.
- **A receipt is proof of nothing until the remote agrees.** It records what this stage last pushed and nothing about
  where that went or whether it is still there, and it is never cleared — so a branch published rounds ago carries one
  for the rest of the issue's life. A candidate is therefore waved past the size reading only where the pull request
  the receipt *itself* names is open, in this repository, on the branch that seam would push, and standing on that
  exact commit. Anything short of it parks rather than republishing, since measured and found small the commit would be
  force-pushed onto a branch nothing could confirm.
- **A recorded branch is not ownership.** The question and PR-terminal teardowns and a late split's superseded-branch
  reclamation delete a branch only when it is the issue's exact current-layout name, `orchestrator/<slug>/issue-<n>` for
  that repository and issue. The name tested is the one the record pins, not the live resolver's reading of it, so a
  record naming the flat `orchestrator/issue-<n>`, another repository's branch, or any other name inside the
  `orchestrator/` namespace or outside it deletes nothing on either host, and no derived name is deleted in its place:
  the branch the record named stays for an operator. With nothing pinned, a record naming no pull request is fresh work
  and the derived name is tested; one naming a pull request names no branch at all, so nothing is deleted. The live
  resolver refuses all of these the same way before any checkout, launch, or push
  ([branch refusal](state-machine/labels-and-state.md#branch-refusal)). The checkout at the issue's
  own path comes down only where it is proven a worktree of the clone standing on the issue's exact branch, at that path
  rather than through a symlink below `WORKTREES_DIR`, so a tree on the flat or a foreign branch, and a flat checkout a
  symlink reaches, keep every file in them, and neither the tree nor the branch is touched where another configured
  repository derives the same branch name or checkout directory. An `orchestrator/` prefix, a flat name, or an authentic
  pin alone is never ownership evidence ([C-05](contracts.md#c-05-writer-claims-and-artifact-maintenance)).
- **A fork cannot answer for one of this repository's publications.** A fork carries this repository's ref names over
  this repository's commits, so a pull request opened from one agrees on the branch and the head together. Every reader
  that freezes or proves a publication therefore asks `github/client.py` whether the head repository is this one —
  against the name GitHub itself uses, matched case-insensitively, so neither a fork nor a setting an operator typed in
  another casing decides the question. The same qualification the artifact pass makes on the reclamation side
  ([Scheduled artifact reclamation](#scheduled-artifact-reclamation)), made where the effect is a push rather than a
  delete ([`state-machine/labels-and-state.md`](state-machine/labels-and-state.md#pinned-state)).
- **A verification comment is evidence only in the current artifact format.** Its header is an HTML comment anybody
  can paste and a maintainer can edit a comment that stays attributed to the token's account, so neither the marker
  nor the author is proof. A comment is an artifact only where that account posted it and its whole body re-renders
  exactly from the identity in its header and the commands decoded from its hidden payload
  (`github/verification_artifacts.py`). One with no payload -- commands shown in view, as an earlier build published
  them, included -- is no artifact whatever its header or its visible commands say: it supplies no current
  verification, reviewer reuse, approval, ready ping, or recovered settlement, a transaction whose receipt it carries
  settles nothing over it and posts nothing beside it, and nothing rewrites or deletes it
  ([C-09](contracts.md#c-09-reports-review-subjects-and-verification),
  [C-03](contracts.md#c-03-persisted-and-externally-consumed-formats)).

## Cross-repo awareness disclosure (`EXPOSE_TRACKED_REPOS`)

When more than one repo is configured (`REPOS`) and `EXPOSE_TRACKED_REPOS` is on (the default), working-agent prompts
carry a compact block naming the *other* tracked repos — each repo's slug, its local `target_root` checkout, and its
base branch — so an agent reasoning about a sibling repo knows it is monitored and where its source lives. The env-var
reference is in [`configuration.md#agent-roles`](configuration.md#agent-roles); the prompt content is in
[`workflow/conversations.md`](workflow/conversations.md#tracked-repository-awareness-in-working-agent-prompts).
The security posture:

- **Disclosure, not escalation.** Agents already run as the orchestrator's own OS user with sandbox bypass, so the host
  is the trust boundary (above, and [`architecture.md#design-constraints`](architecture.md#design-constraints)). Every
  other repo's `target_root` is already on that host and already readable by the agent — it could enumerate the
  checkouts by walking the filesystem today. Naming the paths is information disclosure of data the agent could already
  obtain; it grants no new capability.
- **No secrets in the block.** The block carries only slugs, base branches, and the `target_root` paths the operator
  themselves wrote into `REPOS`. No tokens, no `ORCHESTRATOR_TOKEN_FILE`, no provider keys, no remote URLs — there is
  nothing secret-shaped to redact because nothing secret is included by construction.
- **Write-containment is unchanged.** The orchestrator pushes only the *current* issue's branch from the current
  worktree, via an explicit refspec under the hardened git envelope. Wherever the decision to push came from
  inspecting a commit — the discussion stage's plan publication, and every implementing publication, measured,
  exempt, or resolved from the checkout when the size gate was switched off — it is that exact validated SHA, and a
  checkout that cannot name the commit it is on publishes **nothing**: the plan publication reads an unread tip as
  unpublishable and the implementing publication parks, rather than falling back to a refspec that would send
  whatever the branch had become. Every push the shared publication seam makes onto a pull request the remote
  already carries is named by the size gate — among them the docs pass, the `validating` and `fixing` pushes, the
  conflict publications, the squash rewrite, the base-sync rebases — under a lease that refuses a remote which moved.
  The default `HEAD:refs/heads/<branch>` is left for the one push that could name no commit at all: a gated push on an
  install running with `DECOMPOSE=off` whose checkout would not prove its own head
  ([`architecture.md#push-path`](architecture.md#push-path-gitbranch_transport_push_branch)). If a misled
  agent edits a sibling
  checkout, nothing the orchestrator does publishes it — it surfaces as a dirty foreign tree, never as a PR. The
  block's framing also states every listed path is read-only.
- **Prompt-injection blast radius.** Untrusted issue / comment text could now point an agent at a named sibling path,
  but (a) the path was already discoverable and (b) exfiltration still needs an egress channel, and
  `agents.environment.filter_agent_env` already strips the GitHub token, secret-shaped vars, and credential /
  write-credential locators, leaving the agent only its own model-provider auth. The net-new exposure is a *map*,
  not a new *door*.
- **Local paths in GitHub.** An agent could quote a `target_root` into a PR body or park comment. Paths are not secret,
  but an operator who treats them as sensitive flips `EXPOSE_TRACKED_REPOS=off` to suppress the disclosure globally.

The feature defaults on but is **inert for single-repo hosts** — the block is emitted only when more than one repo is
configured — so a default deployment discloses nothing. `EXPOSE_TRACKED_REPOS=off` is the operator kill switch and
reverts to today's behavior with zero added prompt content.
