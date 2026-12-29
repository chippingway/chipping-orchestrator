# Platform modules

This page maps the packages the workflow layer runs on: the package root and its two launch forms, the polling
`runtime/`, the `service/` package an installed orchestrator sets itself up and manages its service from, the `config/`,
`settings/`, and `typed_values/` packages at the bottom layer, and the `github/`, `agents/`, `scheduler/`, `git/`, and
`skills/` domains. It is split out of
[`../architecture.md#top-level-layout`](../architecture.md#top-level-layout), which keeps the top-level map and the
naming rules that hold for the tree as a whole. The `workflow/` package is in
[`workflow-modules.md`](workflow-modules.md).

Each entry below names the responsibility its module owns in a line or two, and this page is the authoritative
inventory of these modules. What a stage does with these owners is in [`../state-machine.md`](../state-machine.md). A
module's own docstring says what it owns and keeps what is local to it — the invariants and crash windows no page
records — and links the section that carries a protocol it takes part in rather than restating it.

## Enforced boundaries

Each rule below names what holds it, so a module that breaks one fails the suite rather than the next reader. The
last is held by the loader itself rather than by a check.

- **Layer position.** `config/` is the bottom layer and names nothing above itself but the service's two install
  facts. `settings/` sits beside it and names nothing else in the package at all, so every layer, `service/` included,
  can read the agent backend names off it without resolving a setting — `tests/settings/test_imports.py` holds each of
  its owners to the settings package alone. `typed_values/` sits beside them and names nothing else in the package
  either, so `git/`, `github/`, and `workflow/` type a recorded field with one reader and name a shared pinned-state
  key from one owner —
  `tests/typed_values/test_imports.py` holds each of its owners to itself and the package marker. `github/`, `git/`,
  `agents/`, `scheduler/`, and `skills/` sit above them and below `workflow/`; `runtime/` and the two launch forms
  compose the lot, and `service/` sits beside them at the top, where no domain reaches it but
  for those two facts.
  `tests/repository/test_layering.py` reads that direction twice, because deferring an import weakens where it
  lands but not whether it belongs.
- **The install facts.** Only `config/` may bind the exact service owners `checkouts.py` and `paths.py`, at any
  scope: it holds every target to the git-checkout check a setup holds its clone to, and loads the `.env` the
  source-checkout versus installed layout picks, the file a setup writes. `tests/repository/test_layering.py` also
  fails once `config/` stops reading either, so the exemption cannot outlive its reader, and matches module
  boundaries, so a sibling named for one of them inherits nothing.
- **At module scope, the workflow vocabulary.** Only `github/` and `git/` may bind the exact workflow owners
  `state.py`, `label_reading.py`, `transitions.py`, and `transition_guard.py`. They read and write the label vocabulary
  through those owners, which load no engine or stages. The check matches module boundaries, so a sibling cannot
  inherit this permission by wearing the same prefix.
- **Over every scope, declared per module.** Each remaining reach is a responsibility the workflow has not taken
  over. A base sync runs in the git layer but reports to the issue it was started for: `base_sync/conflicts.py`
  reaches `workflow/engine/comments.py` for the notice a conflicted rebase is handed to its stage with;
  `persistence` reaches `workflow/engine/guards.py` for the park every failure takes and
  `workflow/stages/implementing/late_approval_reading.py`, `late_approval_state.py`, `late_records.py`, and
  `late_transfer.py`, to read and drop the debt and the permission a rollback abandons when a refused push sends the
  branch back to where it started; `base_sync/checkpoints.py` reaches `workflow/engine/report_commits.py`,
  `pinned_commit.py`, `pinned_commit_models.py`, and `verification_records.py` to land every auto-rebase park, and a
  recovery's clear, abandonment, and record of a gate's hold, through the tick-state guarded commit, decided on the
  attempt and the evidence it guards, and to ask the comment for those records before a park's reset;
  `base_sync/terminal_handoff.py` ends an attempt a closed pull request strands;
  `base_sync/frozen.py` reaches `workflow/engine/completion_state.py`, reading a captured completion whole before the
  refresh releases a checkout over it, since a capture released on a second spelling would be one every other reader
  refuses, and `final_docs_keys.py` and `report_record_keys.py` for the keys of the final-documentation evidence
  member and its receipt;
  `replay_publication_parks.py` reads `workflow/stages/decomposition/late_relabel.py`'s answer for whether
  a live adjudication holds the label, so its stranded park never asks for a label back that guard restores; the
  base-sync transfer owners read the higher-layer records only inside their calls:
  `transfers.py` reads `workflow/late_split/exemption_reading.py`, `rewrite_reading.py`, and `rewrite_values.py`;
  `transfer_values.py` reads the phase value, `transfer_evidence.py` reads the exemption and rewrite value,
  `transfer_attempts.py` reads the exemption, and `transfer_publication.py` reads
  `workflow/stages/implementing/late_approval_reading.py` and `late_publication_state.py` for the debt and
  receipt and rejects debts belonging to another attempt. `transfer_permits.py` loads the publication permit and
  frozen entry through `late_overflow.py`, `late_records.py`, `late_transfer.py`, and `late_gate_models.py`.
  Nothing in `base_sync` enters the size gate, stages report debt, or announces or routes a landing: the ordinary
  publication of a rebase, the crash recovery's retry of an unpublished replay, and its settlement and finish of a
  push already landed enter the gate and the finish from the workflow (`workflow/engine/rewrite_publication.py`,
  `rewrite_retry.py`, `rewrite_landed.py`, `rewrite_finish.py`), so no git owner reaches up for either.
  Squash publication follows the same dependency direction. `workflow/stages/validating/squash_publication.py`
  reads the collapse claim, enters the size gate, and decides whether to keep or restore the rewrite.
  `git/publication/rewrite.py` performs the checked resets and commit. The gate sends the exact revision and
  expected remote head to `git/branch_transport.py` for the leased push.
- **Package boundaries.** Most initializers are markers; declared publishers retain explicit `__all__` surfaces.
  Other operations are reached on their defining modules. `config/__init__.py` binds each resolved setting and is
  the reload and patch target. Package import checks and `tests/config/test_surface.py` hold those boundaries;
  `tests/repository/test_package_exports.py` checks every initializer's source and namespace.
- **No second site.** No domain here sits behind a facade. Where a package replaced flat modules — `git/` and four of
  its six subpackages, `runtime/`, `skills/` — nothing resolves at a retired spelling beside the package, no export
  inventory or resolver hook names one as a target, and no aggregate over the git domains sits above them:
  `tests/repository/test_package_layout.py` holds the package root to an exact inventory and forbids those leaves
  anywhere in the tree. A retired spelling inside a package is refused by that package's own `test_imports.py` —
  `git/authentication.py`, the module the two transports were split out of, so no facade settles back at that spelling,
  and the base-sync spellings of the refresh, rewrite, recovery, and landing owners the workflow holds. The rule also
  holds one name at a time where a second binding would be invisible: each transport and the namespace listing reach the
  admission, the token lookup, the askpass session, and the session record through `credentials`; the branch transport
  reaches the `ls-remote` read a lease is taken from through `ref_transport`; the artifact discovery reaches the
  pattern listing nothing is leased to through `ref_discovery`; and the streamed runner reaches the hardened argv prefix
  and the environment assembler through `commands`, rather than importing any of them by name.
  `tests/git/test_imports.py` asserts each is bound on the owner that defines it and nowhere in the module that spends
  it — a copy beside the caller would read as the patch target a test aims at while the session, the read, or the
  listing a call actually takes stayed the owner's, and a copy of the hardening beside the streamed runner would be free
  to lose a protection the two runners it was taken from still have. Inside `git/publication/` the owners reach each
  other by module, and `tests/git/publication/test_imports.py` holds every owner on disk to binding no function or
  class a sibling defines.
- **One road to a process.** The `agents/` chain is reached at one point from above and one per hop below it: only
  `workflow/engine/usage.py` names and calls `runner.run_agent`; only `runner.py` names
  `codex.run_codex` / `claude.run_claude` / `agy.run_agy`; and only the three
  backends name `processes.run_subprocess`. That is what makes the lifetime agent-run charge taken around that single
  call a charge every role pays, since a second caller anywhere would be runs nothing counts.
  `tests/repository/test_agent_spawn_boundary.py` reads the whole chain off the source, counting a reference rather
  than a call so a spawn bound into a variable is caught where its name is written, and holds the call itself to
  `_run_agent_tracked`'s own body with the circuit asked on a line above it.
- **Operator log channels.** Four names are spelled literally rather than derived from `__name__`, because an
  operator's level and handler selection is keyed on them: `orchestrator.git_plumbing` (`git/branch_transport.py`,
  `git/credentials.py`, `git/ref_discovery.py`, `git/ref_transport.py`, `git/snapshots/refs.py`,
  `git/snapshots/mirrors.py`, and the three
  `git/measurement/` owners that log, which all report on the same token, `ls-remote`, fetch, push, and diff
  plumbing),
  `orchestrator.base_sync` (`git/base_sync/state.py`, and the workflow's per-tick refresh on
  `workflow/engine/base_refresh.py`, so one filter follows a refresh into the owners here — save a pinned record
  admission refuses, which the refresh reports on `orchestrator.workflow` through `workflow/engine/record_admission.py`,
  the line dispatch says the same refusal in),
  `orchestrator.worktree_lifecycle` (the `git/worktrees/` owners that log, plus `runtime/artifacts.py`,
  `runtime/artifact_schedule.py`, and `runtime/artifact_records.py` above them — when a maintenance pass ran, why it
  did not (including a window that closed before its pass could start), and the record one candidate's answer could
  not be written as are facts about the same artifacts the owners under it report on, so an operator filtering for what
  happened to a finished issue's checkout is told about the day the host was too busy to attempt one; a pinned record
  admission refuses is said here too, by `git/worktrees/claims.py`, in the shape of the line dispatch says it in), and
  `orchestrator.branch_publication` (`git/publication/rewrite.py`). A
  module moved between packages does not take its channel with it, and each of the four names is asserted where
  its owner is tested —
  `tests/git/test_branch_transport.py`, `tests/git/test_credentials.py`, `tests/git/test_ref_discovery.py`,
  and `tests/git/test_ref_transport.py`,
  `tests/git/base_sync/test_state.py` and `tests/workflow/test_imports.py`, `tests/git/worktrees/test_imports.py`,
  `tests/runtime/test_artifacts.py`, `tests/runtime/test_artifact_records.py`, and
  `tests/git/publication/test_imports.py`.
- **Import cost.** `import orchestrator` costs the root module and no owner behind it, and importing a `runtime/`
  owner plants neither the CLI nor an app — `tests/runtime/test_imports.py` and `tests/apps/test_imports.py`.
- **Setup without configuration.** Importing `service/` or any owner in it loads nothing from `orchestrator` outside
  `service/` but the agent backend names' owner, `settings/agent_backends.py`, and its marker, which the validator
  checks an answer against — `orchestrator.config` above all: that package resolves the settings as it is imported,
  and an installed package with no `REPOS` exits there, which is the state a first setup starts in.
  `tests/service/test_imports.py` reads every module of the package off disk and holds a fresh import of each to that
  boundary. That boundary is what lets `config/` read the two install facts from
  below, and the same module holds an import of `orchestrator.config` to planting those two, their marker package, and
  the backend names and nothing else outside `config/`: the set `tests/support/import_probes.py` declares, which every
  lower guard that admits the settings admits with them. The
  two `.env` templates are package data named under `[tool.poetry].include`, and
  `tests/repository/test_distribution_contents.py` builds the wheel and the sdist to read both back out of each.
  `settings_report.py` imports the configuration inside its call, which runs only in the interpreter `checks.py`
  starts with the service's environment, so `check`, and `init`, `start`, and `restart` which run it, answer on a host
  whose settings would stop an import.
- **Direction inside `skills/`.** Neither owner may reach the workflow engine, a stage, or an application entry
  point: a catalog is observation the tick drives, not state a handler consults — `tests/skills/test_imports.py`.
- **Secrets.** `GITHUB_TOKEN` is read from the process environment or a token file outside `REPO_ROOT` — one per
  configured repository unless `ORCHESTRATOR_TOKEN_FILE` names one for all — never from a `.env` an agent with
  sandbox bypass could read: `config/_dotenv.py` skips every secret key it finds in either location and warns instead
  of loading it — see
  [`../configuration.md#github-personal-access-token`](../configuration.md#github-personal-access-token).

## The map

The entries below name defining owners and the deliberate public package surfaces over them.

```
orchestrator/
  __init__.py           the distribution version, published as `__version__`, without loading runtime owners
  cli.py                the `chipping-orchestrator` console script: the command line, `--version`, the `run` command
                        that is the polling process's composition point, and the setup and service commands put on it
  __main__.py           the `python -m orchestrator` launch form over `cli.main`, whose `run` is what `run.sh` starts
  runtime/              the polling process's own owners
    state.py            the mutable state one run carries, plus the shell-style code a signal stop exits with
    logs.py             the stderr and rotating-file destinations a run settles before its first client
    options.py          the `run` command's flags -- which launch mode a run is and how loud -- and the refusal of one
                        given before any command, read without loading any configuration
    startup.py          the stop of every launch whose author allowlist names nobody, one client per configured repo,
                        and the scheduler every tick shares
    ticks.py            one pass over the configured repos: the per-repo tick, the fan-out, and the reap / prune drains
    loop.py             one-shot vs recurring polling, the interruptible wait, the artifact-maintenance step the
                        recurring form fits between passes, and the guaranteed scheduler drain
    artifacts.py        whether the artifacts of finished issues may be reclaimed now and what the pass may see
    artifact_schedule.py
                        when a polling run owes itself that pass: the in-memory due gate between polling passes, on the
                        monotonic interval or the local window
    artifact_records.py
                        the one bounded record each of those candidates is reported to the analytics sink as
    host_lock.py        the artifact lock's descriptor operations and interruptible acquisition wait. Only contention is
                        retried; other lock errors report that the host cannot be coordinated on
      exclusion.py      which process on this host may take the artifacts: one claim under `WORKTREES_DIR`, held shared
                        for a polling run's whole life and exclusively for as long as any pass acts
    self_update.py      the git probes behind the self-restart guard
    shutdown.py         the signal handler, the bounded-drain watchdog, and the forced exit it ends at
  service/              what an installed orchestrator carries for setting itself up and managing its service, every
                        owner answering on a host with no configuration; a marker initializer
    templates.py        the reader of the two `.env` templates beside it, through `importlib.resources`
    checkouts.py        whether a directory is the top of a git checkout, answered by git itself, and the git runner
                        pointed at that directory alone
    paths.py            whether the running package's root is a source checkout or an installed distribution, where an
                        installed package keeps its `.env` and logs, and the source-checkout refusal
    validation.py       one validator per setup field, each returning the value a setup writes or raising `FieldError`
                        with the whole diagnostic
    remote_urls.py      the `owner/name` a git remote's URL points at on GitHub, in each form git accepts for one, the
                        SSH forms on GitHub's port-443 endpoint `ssh.github.com` included
    clone_defaults.py   the `REPOS` entry a clone implies: the repository, remote, and base branch read off its remotes
                        and its recorded and checked-out branches
    repos_entry.py      the `RepositoryEntry` record and the `REPOS` entry it renders, and the validators of its two
                        optional fields, a remote's name and a parallel limit
    dotenv_text.py      a setting read off, or set in, a `.env`'s text on the line the configuration takes it from,
                        every other line kept byte for byte
    private_files.py    the 0700 directories a setup creates and the 0600 file it writes whole or not at all, every mode
                        set exactly whatever the umask
    entry_answers.py    the `REPOS` entry a setup command's answers make, each answer given held to its field's
                        validator under the option it was given as
    configure.py        `configure`, in process: the answers as typed and the basic template with their settings set in
                        place, written to the installed `.env`, never over a file
    add_repo.py         `add-repo`, in process: the answers as typed and the entry they make, joined with `;` to the end
                        of the `REPOS` line in effect, never a second `REPOS` line
    token_probe.py      the read-only GitHub calls a setup proves a token with: whether it reads a repository and whose
                        account it is
    token_prompt.py     the hidden prompt a token is typed at: `getpass` with its echo fallback refused as `EchoError`
    tokens.py           `set-token`: a repository's token read from standard input, proved, then written to
                        `~/.config/<owner>/<name>/token`
    environment.py      the environment the systemd user service runs with, built from a shell's: its `HOME` and `USER`,
                        and its `PATH` with only the absolute entries kept
    settings_report.py  what keeps the settings the running process resolves from running the service, a line per
                        problem, reported as JSON on standard output
    checks.py           `check`: `settings_report` run in a fresh interpreter of the running package, so no token,
                        setting, or git setting the shell exports reaches it
    commands.py         the setup commands' options and the function each runs, and the choice of the class `cli.py`
                        parses a command line with
    add_repo_command.py
                        `add-repo` on the command line, put on the parser beside the setup commands
    unit_file.py        the systemd user unit `init` installs, `~/.config/systemd/user/chipping-orchestrator.service`,
                        and the refusal of the hand-written `orchestrator.service` beside it
    unit_syntax.py      the part of systemd's unit-file syntax the service's environment is read through: `[Service]`
                        settings, `Environment=` assignments, and the `WorkingDirectory=` directory
    environment_syntax.py
                        the part of systemd's environment-file syntax `environment.d` is read through: each assignment
                        of a file as its parser reads one, and a value expanded against the variables set so far
    unit_drop_ins.py    the installed unit's drop-ins as systemd finds and orders them, plus the user manager's
                        `user.conf` files and the generator's `environment.d` ones
    unit_environment.py
                        the environment and the working directory the installed unit and its drop-ins give the service
    manager_environment.py
                        the variables the user manager's configuration hands every service: `ManagerEnvironment=`,
                        `DefaultEnvironment=` over it, then each `environment.d` assignment in order
    systemd.py          the user manager, logind, and the journal through `systemctl --user`, `loginctl`, and
                        `journalctl`, each call bounded and run to completion
    installation.py     `init`: the refusals, the installed `.env`, and the full check, all before the unit is written;
                        then `daemon-reload`, `enable` without a start, and linger
    lifecycle.py        what the lifecycle commands share -- `ServiceRefusal`, `answered`, the refusal of an unreachable
                        user manager, and `act` -- plus `stop`, which leaves the service enabled, and `status`
    starting.py         `start` and `restart`: the local check under the environment the manager and the unit give the
                        service, asking systemd nothing until it passes, then the job and the watch that it stays active
    removal.py          `remove`: the stop, the disable, the unit deleted, `daemon-reload`, and `reset-failed`, with the
                        `.env`, tokens, logs, worktrees, and linger kept and named as kept
    questions.py        the questions an onboarding asks at a terminal: one line read per answer after the question and
                        its bracketed default, asked again on a refusal, and a yes-or-no question
    token_questions.py  a repository's token in an onboarding: the token file kept where it exists, otherwise the token
                        typed at the hidden prompt and proved in memory; the owner's login asked too
    repository_questions.py
                        one repository's questions -- its clone, repository, branch, and token -- each defaulting to
                        what is read off the clone and held to its validator; it writes nothing
    agent_questions.py  the agent each role runs, asked in an onboarding: `configure`'s defaults shown with whether each
                        is on the service's `PATH`, kept with one answer or asked role by role
    setup_questions.py  every question an onboarding asks, in order, ending with whether to write the files the answers
                        make; `SetupAnswers` is what they make
    onboarding.py       the onboarding `init` hands a terminal where no `.env` exists: the answers, then each token
                        saved, `configure` for the first repository, and `add_repo` for each further one, in process
    service_commands.py
                        the service commands on the command line: `init`, `start`, `restart`, `stop`, `status`, `remove`
    .env.example        the basic template a setup starts from: `REPOS` and the few settings a first run needs
    .env.example.advanced
                        optional operational overrides and examples, then the orchestrator-developer settings
  config/               publishes resolved settings and `RepoSpec`, with parsing owned by its leaves
    __init__.py         reloadable settings bindings, their diagnostic funnel, and the default repo-spec accessor
    environment.py      the env-value parsers and the `_SettingsResolver` that reads and validates every knob
    _dotenv.py          the non-secret `.env` loader, reading a source checkout's own file or else the user location, as
                        `service/paths.py` tells the two layouts apart and places that location
    layout.py           the worktree root's default, from the first configured target's path
    credentials.py      process / token-file credential resolution per repository, the secret redactor, and the one
                        selection of values it masks (`secret_values`)
    models.py           the `RepoSpec` / `RepoEnvEntry` repository-config types
    repositories.py     `REPOS` entry parsing and validation, the choice between `REPOS` and the developer fallback only
                        a source checkout is offered, and the refusal of every selected target that is not a checkout
  settings/             the settings formats every layer reads without resolving a setting, `service/` included
    agent_backends.py   the agent backend names and `UnknownAgentBackendError`, the refusal the runner and the usage
                        dispatchers give any other name
  typed_values/         the generic readers a recorded field is typed with, and the pinned-state keys several modules
                        bind; no owner loads anything else in the package
    pinned_formats.py   what a hex pinned value has to look like and reads back as: a whole git object id or digest
                        (`is_hex_of`, `COMMIT_LENGTHS`, `DIGEST_LENGTHS`, `as_hex`, `optional_commit_id`), the
                        late split's refusal (`InvalidLateValue`), and its placeholder name (`UNNAMED`)
    pinned_keys.py      the pinned-state keys several modules would otherwise each bind to a constant, as constants
                        alone, read off the module as `_pinned_keys.<KEY>`; a key one module binds stays with that
                        module, whoever else reads or writes it
    pinned_text.py      what a free-text pinned value has to be and reads back as: one bounded line and the diagnostic
                        reducer to it, text UTF-8 can carry, a string whole-matching a pattern (`shaped`), and the
                        fail-closed free-text reader (`as_text`)
    pinned_values.py    what a numeric or enumerated pinned field reads back as, one fail-closed reader per field
                        contract -- a real integer (`whole_number`), count, identity, literal flag, member -- and the
                        recorded-number ceiling its own reader holds (`as_recorded_number`)
  github/               publishes `GitHubClient` and `PinnedState` from their defining owners
    client.py           authenticated PyGithub setup, the read-only `bot_login` authorship is compared against,
                        worker-thread clones, paired stage-entry records, and canonical repository identity, with
                        `repo_id` the numeric id no rename changes
    aliases.py          the descriptor a stateless helper is bound onto the client with, so class, instance, and module
                        access all answer alike
    comments.py         the `ALLOWED_ISSUE_AUTHORS` trust policy, whether a comment on a thread was written by us, the
                        reserved prefix every hidden receipt shares, the ordinary marker every comment this orchestrator
                        posts carries, and the raw low-level comment and review readers
    developer_reports.py
                        the developer-report comment format: a report appended as its own comment, ending with a hidden
                        header carrying its identity, the transaction receipt, and the text digest
    event_log.py        the audit log read back for `events.filed`: every record naming one event on the file at
                        `EVENT_LOG_PATH` and on each rotated copy logrotate leaves beside it
    edit_questions.py   the question a caller hands in for the length of its work -- whether an edit it is about to make
                        still stands on what it read elsewhere -- held per execution context
    events.py           audit event record construction and the optional JSONL sink, whether an event is already on the
                        stream (`filed`), and whether a sink is configured at all (`durable`)
    issue_polling.py    the one walk over a repository's issues a tick is served from: the open poll, the cadenced
                        closed sweep beside it, and the shared number set both filter through
    issues.py           issue writes, the query options, the wire issue-state vocabulary and its closed predicate, the
                        every-state, no-label walk that finds an issue carrying a marker, the labels whose closed issues
                        a sweep still owes a pass, and which workflow label this orchestrator applied to an issue last
    label_moves.py      the workflow relabel that sends no label set (`move_workflow_label`): the new label added, then
                        each current workflow label it replaces taken off by name
    labels.py           label vocabulary, bootstrap specs, the issue predicates, the bootstrap that creates the
                        canonical labels a repository lacks, and cached reads
    pinned_refusal.py   the refusal (`RecordRefused`) raised where something meant to act on a pinned record admission
                        refuses: the whole-state write over one, and a stage handler's admitted reading
    pinned_state.py     the pinned durable-state model (`PinnedState`), the record a state last synced with
                        (`last_synced`), the four admission outcomes (`AdmissionStatus`), what a strict rewrite came to
                        (`PinnedEdit`), and the supported schema version and its key
    pinned_wire_format.py
                        the comment wire format: the state marker, the patterns a body is read by, the comment body one
                        state is written as (`pinned_state_body`), and the length GitHub takes (`MAX_PINNED_BODY`)
    pinned_admission.py
                        the pinned comment's parser and schema-admission contract (`admit_pinned_comment`)
    pinned_comments.py  `GitHubStateMixin`: the read of the first authenticated record on an issue, the comment
                        watermarks, the whole-state write, and the strict edit a guarded commit lands through
    pull_request_evidence.py
                        what tells a developer report's or a verification artifact's comment apart on a thread: the
                        receipt it is searched by, what it has to read back as, and the refusal its kind raises
    pull_request_reads.py
                        PR status, open and commit-pinned lookup, branch enumeration, and unreadable-publication
                        evidence; a caller choosing its publication thread can narrow to a base
    pull_request_reports.py
                        the search and the post a developer report and a verification artifact share (`find_once`,
                        `publish_once`), every reading present, absent, changed, or unconfirmed and only absent posted
                        onto; the client's report operations over them, and the report reread
    pull_request_retirement.py
                        idempotent supersession notices followed by closure; an authenticated marker read can travel
                        from the caller so no extra request intervenes between its final proof and the write
    pull_request_verification.py
                        the client's verification-artifact operations over `find_once` and `publish_once`, plus
                        `reread_verification_artifact`
    pull_requests.py    PR creation, comments, body edits, labels, and remote-branch deletion; the mutation mixin
                        includes the read, retirement, and both evidence owners
    reviews.py          current-head review aggregation: approval verdicts and unread-feedback watermarks, and the pull
                        request's conversation read whole (`pr_conversation_thread`)
    verification_artifacts.py
                        the workflow verification artifact: the workflow's own evidence about a tested tree, appended as
                        its own comment beside the developer report, and when a comment reads back as one
    verification_compact_artifacts.py
                        the compact format every artifact is published in: a concise visible summary, the commands in a
                        hidden payload, and the canonical body every comment read as an artifact is held to
    verification_evidence.py
                        what an artifact reports and who witnessed it: one command, the status it exited, and its
                        bounded transcript, rendered once here, and the content revision taken over that rendering
    verification_payloads.py
                        the versioned codec for an artifact's hidden evidence: every command, the status it exited, and
                        its whole transcript, spelled as one JSON object that can sit inside an HTML comment
  agents/               publishes the run/result models, runner entry point, and process shutdown hook
    models.py           the agent result with its unfinished-step and terminal-failure diagnostics, and the run-option
                        and subprocess-result models
    environment.py      credential and virtualenv filtering and the injected git identity
    session_ids.py      the backend-agnostic session-id walk: the first UUID-shaped value in any CLI's event tree,
                        known keys first, taken as the session id of a run that resumed none
    sessions.py         Claude final-message JSONL parsing, including the terminal result event the final message is
                        taken from, published whole for the reader of the flags beside it
    codex_events.py     Codex `exec --json` terminal-turn parsing: the error the `turn.failed` closing the last turn
                        carried -- its message, and the `codex_error_info` code when the CLI printed one
    provider_failures.py
                        the transient-provider verdict asked before a final message is read as the agent's own, the
                        wider verdict of any provider refusal, and the Codex usage-limit and cybersecurity-filter stops
    agy_failures.py     the `TerminalFailure` record a failed Antigravity run carries: its exit code, the terminal
                        status and error, and the account-quota verdict with the reset interval AGY named
    process_groups.py   what a child started into its own process group costs to tear down: the bounded drain, the
                        `killpg(_, 0)` probe, the wait-then-SIGKILL escalation, and the per-timeout SIGTERM
    processes.py        the shared process registry, the agent runs spawned into it, and the shutdown sweep that
                        SIGTERMs every registered group
    runner.py           `run_agent`: backend dispatch handing each backend the caller's `AgentRunOptions` unchanged,
                        result assembly, and spawn logging
    backends/
      codex.py          Codex command construction, scratch output, and execution; its last-message file read with
                        universal newlines, its original line breaks kept beside where they differ
      claude.py         Claude command construction and execution
      agy.py            Antigravity command construction, terminal-result gating, the failure record a failed run
                        carries, and conversation resumes
  scheduler/            publishes `IssueScheduler` and `SubmissionRequest` from their defining owners
    models.py           the typed submission `submit` takes, and its field normalization
    service.py          the concrete scheduler: the caps, the tracked claims, the family mutex, dispatch, and shutdown,
                        plus the reversible maintenance barrier
    writer_claims.py    the host-local writer claim for one repository issue: an exclusive `flock` per issue in
                        `WORKTREES_DIR/.issue-writer-claims/`, keyed by the repository's numeric id and the issue number
    claim_notes.py      what the holds on an issue's writer claim tell the pollers sharing it: whether every other
                        poller's hold had let go before a poll's reading, and the late cycle a hold notes it is retiring
  git/
    branch_transport.py
                        the authenticated fetch both fetch names build one request for, the remote read that answers
                        what a branch is at without trusting a local ref, and the lease-pinned branch push, each
                        entering the credential admission
    commands.py         plain / hardened git execution in a decoded and an undecoded form, the argv hardening and
                        no-prompt environment every hardened call is spawned under, and the unsafe local-transport probe
    commit_counts.py    the one count of the commits a revision range holds, read hardened, and None where git gave no
                        number, unless the caller asks for output that is not one to raise: what an unread count means
                        stays with each caller
    credentials.py      the per-repo token lookup, the owner-only askpass script, the session record a token-bearing
                        call is spawned from, the one admission every such call enters -- token, refusal of a checkout
                        whose config could redirect it, session, in that order -- and the redaction its output goes
                        through
    locks.py            the per-target-root re-entrant lock registry and its accessor
    push_questions.py   the question a caller hands in for the length of a push -- whose checkout this still is -- held
                        per execution context and asked immediately before `git push`
    ref_discovery.py    the one remote question that starts from no name at all: every refname a remote carries under
                        one pattern
    ref_transport.py    the remote read of one refname and the lease-pinned write and delete an immutable ref namespace
                        is owned through
    streaming.py        the hardened form for an answer this process may not hold whole: the request handed in on stdin,
                        stdout passed to a consumer a chunk at a time, and stderr captured to a file
    base_sync/          the auto-rebase of every worktree the workflow's per-tick refresh walks: the selection, the
                        pre-PR rebase, and a pushed branch's gates, candidate, push, and recovery readings and parks
      refresh_selection.py
                        which discovered directories name an issue, whether that issue reads at all, and the order the
                        refusals that end a sync before any rewrite are asked in
      frozen.py         which records hold a checkout still and what ends each freeze: the ones that freeze a branch by
                        their presence, the two parks with no record behind them, and the two no write ever ends
      eligibility.py    the label, park, open-PR, and clean-tree gates one PR sync clears, the clear or park an anchor
                        under a label the refresh does not drive takes, and whether a park a stage left still owes a
                        standing anchor its recovery
      pre_pr.py         the hardened rebase and rebase-state probes, the check that a checkout holds uncommitted work,
                        and the aborting pre-PR local rebase
      startup.py        the pre-rebase HEAD guard, and the anchor, the attempt's terms, and the base tip the rebase will
                        replay onto, persisted before git runs
      attempts.py       the replay checkpoint, the announcement mark's presence checks, and the whole-record clear that
                        ends an auto-rebase attempt
      checkout_proof.py
                        the identity every rewrite the refresh makes asks last: the checkout proven the issue's own
      checkpoints.py    an attempt's checkpoints over the reading its tick last confirmed (`_lands_the_checkpoint`), and
                        the same records asked of the comment read afresh (`_still_owns_the_attempt`)
      attempt_records.py
                        validate interrupted replay terms and head as absent, declared, recorded, or damaged, and read
                        the base tip the replay was made onto (`_recorded_onto`)
      rewrite_handoffs.py
                        the frozen, data-only handoffs an automatic PR base rewrite crosses the git boundary as: the
                        candidate, the landed record of its publication, and a landed head's standing (`_BaseStanding`)
      rewrite_facts.py  reads a candidate off the checkout and the remote, reads both again before a push, and answers
                        whether a landed head still stands on its base (`_standing_on_the_remote_base`)
      rewrite_transport.py
                        publishes exactly the candidate's rewritten head, leased to its original one, classifies a
                        failed push by reading the remote again, and observes a landing without pushing
      transfer_values.py
                        the bounded transfer handoff vocabulary and settled-phase reading, loaded lazily from the
                        workflow record when needed
      transfer_evidence.py
                        rebase contribution and publication evidence over the remote-frozen base; recovery requires the
                        pending attempt to vouch for its actual checkout before reconstructing a grant
      transfer_attempts.py
                        agreement between the authorization's lease, pending publication, and adjudicated pair
      transfer_publication.py
                        whole debt and receipt proofs for recovered publication and rollback
      transfers.py      classify the exact attempt's missing, unrecorded, outstanding, settled, or unvouched handoff,
                        and require a published rotation to agree with the issue's current exemption
      transfer_permits.py
                        freeze the current publication entry and ask its transfer permit ahead of the workflow's retry
                        of a recovered replay or the leased no-op that receipts a landed one
      conflicts.py      the counter, notice, event, and relabel that hand a genuinely conflicted rebase to its stage
      handed_claim.py   the head a counted conflict round hands to `validating` (`conflict_handed_sha`), and the
                        write the conflict and validating stages both retire it with
      guards.py         the no-op completion and the unreadable-HEAD, dirty-tree, and failed-push refusals the
                        workflow's publication ends an attempt with
      snapshot.py       the branch fetch, the local / remote head reads and divergence counts, the abort an unreadable
                        one takes, and the two clears -- an ineligible label's and an unmoved head's
      recovery.py       the recovery context an interrupted attempt is resumed in: the refresh's inputs, the anchor, and
                        the attempt record read off the comment
      recovery_push.py  the git half of the workflow's two recovery roads: the candidate an interrupted attempt left,
                        read in its own terms, and the reason a landing that left the verdict behind may not be finished
      landed_recovery.py
                        why a head the pull request already carries may not be finished; reasons only: nothing here
                        parks, pushes, announces, or routes
      terminal_handoff.py
                        the end of an attempt whose PR merged or closed: the attempt and its debt dropped and its
                        permission settled or dropped, in one write landed as the attempt's checkpoint
      replay_cleanup.py
                        the clear-or-park decision for an ineligible label or a checkout back on the anchor
      replay_evidence.py
                        pure readings tying the checkout and recorded publication to this attempt, including the
                        grant-vouched window before a replay head was recorded and the finish's own relabel
      replay_refusals.py
                        the ordered preflight before a replay retry: foreign publication, announcement, rollback,
                        unvouched transfer, and unclaimed checkout. Every refusal stays ahead of publication
      outcomes.py       ordinary recovery's unknown-comparison, diverged, dirty, and failed-push parks
      replay_transfer_parks.py
                        permit and transfer refusals: reset an unlicensed replay through the guarded rollback, or retain
                        a push that landed without the verdict's rotation for human reconciliation
      replay_checkout_parks.py
                        guarded rollback for unrecorded work, an out-of-band remote rollback, an announced publication
                        the remote lost, or an undone rebase whose abandoned bookkeeping must be retired
      replay_publication_parks.py
                        keep the checkout and pinned evidence when the issue's publication or label changed, or when the
                        anchor carries none of its attempt's terms (`_park_termless_recovery`)
      recovery_holds.py
                        what no recovery road reaches: the reset and park over a checkout whose base lag cannot be
                        counted, and the dispatch hold -- whether a standing anchor keeps a stage handler back
      persistence.py    the parks and the reset-and-park tail, which drops the whole attempt and the debt it abandons
                        only once the reset has actually landed
      recovery_notices.py
                        how a recovery's park notices name the commits they are about
      models.py         the frozen contexts, requests, snapshots, and decisions
      state.py          the pinned-state keys, park reasons, refresh detour labels, and the shared logger
    publication/        what a branch becomes before review reads it
      commits.py        the commits the orchestrator creates on a branch itself -- the squash, and the documenting
                        stage's replacement of its docs commit -- under one hardened envelope
      models.py         the record a squash hands back, in the three shapes it can end in -- published, refused, or held
                        by the size gate -- with a refusal naming which of four places it left the branch
      planning.py       the merge-base, HEAD, dirty, commit-count, and subject preconditions plus the squash message
                        they select, the decision those come to, and the pre-squash head pinned beside them
      pr_references.py  which ` (#N)` references a published commit subject is left ending in, decided once for every
                        publisher, and whether a subject is still owed a rewrite
      probes.py         the two branch-geometry reads -- the divergence reading, and the fork point one revision left
                        the base at -- and nothing about what a commit says
      rewrite.py        the soft reset and the commit of the index under the orchestrator identity, each behind a proof
                        of the issue checkout, and the rollback that restores the original head and index
      resume.py         verify the recorded head, base, ancestry, and commit count against a clean checkout
      standing.py       locate the original commits after a refusal using the recorded head, the checkout's HEAD, and
                        their ancestry: intact, collapsed, buried under later commits, or unknown
      titles.py         everything a published subject line turns on: the Conventional type list and prefix patterns,
                        the subject reads they are applied to, and the prefix inference and PR-title selection
    measurement/        how large a committed candidate is, which contribution it is, and why either is sometimes
                        unknown
      models.py         the two typed failure vocabularies, the four records a reading hands around, and the version the
                        digest scheme is at
      commits.py        the remote-authoritative base freeze (fetched once when the object is missing) and the candidate
                        proof that an id resolves, is held here, and peels to the commit it names
      additions.py      the `--numstat` added-line count over the frozen pair, read under the candidate's own attributes
                        and a named algorithm, and the measurement composing the three steps
      fingerprint.py    the SHA-256 digest of the whole prospective contribution over the same three-dot range, taken
                        over git's `--raw -z` listing and then over the content of every object that listing names
    snapshots/          the immutable remote copy a superseded candidate is preserved as
      namespace.py      the one `refs/orchestrator/late-split/...` namespace a snapshot may occupy, plus the
                        `refs/orchestrator/late-split-local/<repository>/...` name this host's copy of one lands under
      refs.py           create-or-verify against the exact commit, the fetch-and-resolve that proves a child could
                        obtain it, the read-only ask whether a ref is still there, and the absent-is-success delete
      mirrors.py        the repository-qualified local name, its hardened presence and commit probes, and the verified
                        mirror removal that remote reclamation requires
    verification/       what a verify run is, and the reads a checkout is judged by
      models.py         the `VerifyResult` evidence record and its per-command `VerifyCommandOutcome`, when that record
                        is reusable passing evidence, the context revision digest, the statuses, and the output budget
      objects.py        what object an id names, read without peeling, and whether one commit's history contains another
                        (`_descends`)
      output.py         the redact-then-truncate pass over captured verify output, cut to the budget in UTF-8 bytes and
                        never inside a character
      probes.py         HEAD, branch, and tree identity, committed-path and regular-file reads, object presence and
                        ancestry
      status.py         the porcelain status in both its answers (the paths, whether git could be asked, and
                        `is_clean`), and the ignored-path read beside it
      process.py        one command's group spawn / kill / drain and its `VerifyCommandOutcome` verdict
      runner.py         the commit and tree a run verifies, read before any command, the stripped child environment, the
                        fail-fast command sequencing, and the result that records the run
    worktrees/          the per-issue checkouts an agent runs in, the read-only inventory of which issues they and the
                        branches beside them name, the classification of which of those may be reclaimed, and the
                        bounded pass that spends one of those classifications
      naming.py         slug sanitization, git-ref-safe branch segments, and the live branch resolver: the one
                        current-layout branch name an issue owns, raising `BranchRefused` over every other record
      paths.py          the one per-repository path an issue is checked out at, and the `issue-<n>` read that runs back
                        the other way
      creation.py       issue and PR worktree creation on the issue's current-layout branch, the read-only ownership
                        proof of a checkout already at the issue's path, and the unpushed-commit probe reuse turns on
      anchoring.py      the shared restore fetch and the guarded move that re-anchors a reused checkout onto a PR head
                        or its merged base, with the target-root lock held across refresh and movement
      cleanup.py        lock-held worktree removal and local branch deletion, each behind its best-effort boundary, plus
                        the fail-closed read a caller that has to record the teardown asks afterwards
      recovery.py       the unpushed-commit probe over the issue's current-layout branch alone, so no flat branch is
                        offered as work to recover, and the tip read a recorded SHA is compared against
      decomposition.py  the decomposer scratch path, its detached creation, and its best-effort removal
      terminal.py       question-stage teardown and terminal local and remote branch cleanup; a branch is deleted only
                        where it is the issue's exact current-layout name
      candidates.py     local issue artifacts, the inventory's refused repositories, where a candidate was found, and
                        the combined maintenance scan. These records describe what discovery established
      models.py         the three answers a fail-closed probe can give, branch and proven commit identities, retention
                        reasons and subjects, and the eligibility verdict over a discovered candidate
      maintenance_results.py
                        the pass's closed outcome and reason vocabularies and the result constructor carrying them
                        beside its candidate, artifact subject, and retained eligibility evidence
      branch_probes.py  the branch read a scan is built from: the `refs/heads/orchestrator/` listing in one clone,
                        answering "could not read" apart from "nothing here"
      probes.py         the checkout reads a scan is built from: the directories under the spec's own root, answering
                        "could not read" apart from "nothing here", and which git directory a checkout and a clone share
      attribution.py    which configured repository a local branch belongs to, by re-deriving each spec's own name for
                        it; a flat name is attributed to nobody and one two slugs both derive to neither
      checkout_attribution.py
                        the per-repository checkout directory's own ambiguity: two entries the path sanitizer cannot
                        tell apart are handed one directory, and both are refused outright
      inventory_roots.py
                        group configured repositories by the git common directory their targets share; an entry whose
                        store will not read is refused
      inventory.py      combine per-repository checkout listings with one branch listing per clone, reporting each
                        issue's current-layout checkout and branch, and refuse unreadable or colliding roots
      evidence_reads.py
                        hardened local reads, with clone reads serialized under the target-root lock; also whether git
                        reads a directory as its own work tree's root, and the branch an unfinished rebase is rewriting
      tip_evidence.py   local branch tips, checkout HEAD commits, authenticated remote tips, and containment in the base
                        the remote names, every read distinguishing absence from an unreadable answer
      evidence.py       checkout ownership, symbolic HEAD identity, status, and ignored-file evidence
      activity_evidence.py
                        when the checkout directory, its index, and its HEAD reflog were last touched
      checkout_listing.py
                        which branches any worktree of this clone has checked out, with the porcelain listing counted
                        against the clone's registered worktree entries
      claims.py         the GitHub side of the same question, asked about the issue: the issue fetch, the pinned read
                        held to admission, the exactly-one-terminal-label rule, and the open pull-request claims
      commit_claims.py  the same side asked about one commit: whether a terminal pull request exactly accounts for a
                        branch tip the base does not carry
      retention_tips.py
                        branch-tip retention proofs: ask the remote before base ancestry can clear a commit
      retention_checkouts.py
                        ownership and cleanliness gates for each checkout, followed by the proof for its own HEAD
      eligibility.py    the side-effect-free classifier, returning every retention reason or the exact commit each
                        artifact was cleared at
      remote_inventory.py
                        list the orchestrator branch namespace once per reachable repository and attribute it against
                        every spec sharing the clone. An unreachable remote refuses its whole repository
      candidate_layout.py
                        record whether this host still holds anything of a candidate (`current`) or only the remote does
                        (`remote_only`), read while the clone's branches are still apart
      discovery.py      merge local and remote evidence into one ordered candidate per issue, keeping only the issue's
                        current-layout branch, so a remote-only flat ref never becomes a candidate
      reclaim.py        the three commit-pinned teardown steps: the removal that does not force, the remote delete
                        leased to the proved commit, and the local `update-ref -d` naming that commit
      maintenance_guards.py
                        injected activity and continuation guards, the issue writer claim, and the quiet period every
                        checkout must satisfy
      checkout_removal.py
                        remove each checkout after re-reading its identity and the exact HEAD the classification cleared
      branch_removal.py
                        require a complete checkout listing and refuse any branch still checked out, then delete on the
                        remote before the clone
      maintenance.py    the bounded pass: active claim, then -- under the issue's writer claim -- classification, quiet
                        period, final continuation guard, then the checkout before the branch
  skills/
    catalog.py          the per-tick `git ls-tree` of a repo's `SKILL.md` definitions, the `project` level it classifies
                        every one of them at, and the one `repo_skill_catalog` record it appends
    discovery.py        the per-run scan of what a codex run was loaded with and the `project` / `user` / `harness`
                        level that defined each name, plus the skill roots, marker, and level vocabulary
```

## Inside `git/`

The root owners and the six subpackages bind their collaborators directly, so the dependency direction reads off the
owner rather than off a facade:

- the root — `commands`, `locks`, and `push_questions` import no other owner in the package; `commit_counts`,
  `credentials`, and `streaming` import `commands` alone; `ref_discovery` imports `commands` and `credentials`,
  since it takes no lock; `ref_transport` imports those two and `locks`; and `branch_transport` imports those three,
  `ref_transport` for the remote read a branch shares with a refname, and `push_questions` for the caller's question.
  Above the package, stage and engine owners fetch and push through `branch_transport`, run hardened git through
  `commands`, and count the commits a checkout is behind its base through `commit_counts`, save the base refresh,
  which logs git's own error and so takes its count from `commands`. The discussion and implementing stages hand
  `push_questions` the question a push asks.
- `publication/` — `pr_references` calls nothing; `commits` and `probes` each call `commands` and none calls
  another; `titles` calls `commands` and `pr_references`, for the tracked-issue strip its selection borrows;
  `planning` calls `commands`, `titles`, `pr_references`, and the verification probes. `rewrite` uses
  `worktrees/creation`, `commands`, `commits`, and the HEAD probe. `resume` reads checkout status, the verification
  probes' ancestry answer, and the commit count off `commit_counts`. `standing` locates the original commits by that
  same ancestry answer. The validating stage calls these owners.
  Above the package, the conflicts, documenting, and validating stages take the ahead/behind and fork-point reads
  from `probes`, and the discussion and implementing stages title a fresh pull request through `titles`.
- `verification/` — `objects` calls `commands` alone, `output` calls `models`, `process` calls `output`, `probes`, and
  `status`, and `runner` calls
  `process`, `probes`, `status`, and `models`: the baseline commit, tree, and clean status before the first command,
  and the context revision the result records.
  `status` shares the NUL framing and submodule arguments defined on `probes` so both path reads agree.
  Both subprocess owners reach the agent package for what a spawned child costs rather than keeping a second copy:
  `process` takes the bounded drain from `agents/process_groups.py`, and `runner` takes that same drain, the
  registry the shutdown sweep reads from `agents/processes.py`, and the stripped child environment a verify shell
  is spawned under from `agents/environment.py`. Above the package, stage leaves read a HEAD watermark, and the
  paths a branch's commits change against base, off `probes`.
- `measurement/` — `models` carries only data. `commits` calls `commands`, `branch_transport`, and the verification
  probes for the two object reads, and `commands` once more for the one line it keeps off a fetch that brought
  nothing back; `additions` calls `commands` and `commits`; `fingerprint` calls `commands`, `streaming` for the
  object content it hashes without holding, and those same probes and nothing else in the package, since it is handed
  two ends already proven rather than establishing them. Nothing here reaches the workflow layer, so the ceiling a
  count is compared against, the verdict that comparison earns, and what two equal digests license all stay with the
  caller.
- `snapshots/` — `namespace` is string policy and reaches nothing, which is what lets the late domain's lineage
  record consult it on every pinned read without paying for the transport; `refs` calls `ref_transport` for the
  remote read and the lease-pinned write and delete, `branch_transport` for the fetch, and `mirrors` for the
  hardened local resolution that proves what the fetch brought. `mirrors` reaches `commands`, `locks`, and
  `worktrees.paths` for the local copy and its repository-qualified name. The workflow decides WHEN a snapshot is
  taken and what its absence costs; this package decides only what a snapshot ref IS and refuses everything outside it.
- `worktrees/` — the creators call `commands`, `commit_counts`, `locks`, `branch_transport`, and their `paths`,
  `naming`, `anchoring`, and `evidence` siblings; `recovery` takes its count off `commit_counts` too. `anchoring`
  reads branch transport and moves the checkout under the target-root lock;
  `decomposition` resolves its own path helper; `terminal` composes its local teardown from `cleanup`. The read-only
  scan sits on the same owners: `inventory` combines `inventory_roots` with `branch_probes`, `probes`,
  `attribution`, `checkout_attribution`, and `paths`; `inventory_roots` groups entries by the ref store `probes`
  identifies. `probes`, `attribution`, and `checkout_attribution` reach `paths` and `naming` for the names they compare
  against. Only the two probe owners reach `commands` — `branch_probes` the `locks` its listing is taken under as well.
  `candidates` and `models` carry only data; `maintenance_results` constructs the bounded record for an outcome.
  Nothing in the scan writes, fetches, or names GitHub. Classification keeps that split visible:
  `evidence_reads` owns hardened and locked git reads; `tip_evidence` adds authenticated remote answers;
  `evidence` checks checkout identity and the verification status/ignored-path readings; `activity_evidence`
  reads timestamps, and `checkout_listing` proves its list is complete. `claims` asks GitHub about the issue,
  and `commit_claims` about one exact commit. The two retention owners compose those proofs, and `eligibility`
  returns the candidate verdict. None of these owners writes on the host or on GitHub.
  `discovery` combines `inventory`, `remote_inventory`, and `candidate_layout`. `remote_inventory` uses
  `ref_discovery` for namespace listings and `attribution` for claims against the clone groups.
  Mutations live on `reclaim`, which calls `commands`, `locks`, and `ref_transport`. `checkout_removal` and
  `branch_removal` spend the verdict's tips immediately before those mutations; `maintenance` orders their work
  after eligibility and the injected guards on `maintenance_guards`, under the issue writer claim that owner takes
  from `scheduler/writer_claims.py`. The workflow layer is never imported here.
  `runtime/artifacts.py` schedules the pass, takes the scheduler hold, and injects those guards; through
  `runtime/exclusion.py`, it claims the host against processes no scheduler hold can see.
- `base_sync/` — `models` and `state` carry only data, save the optional answers a recovery context may hold: for its
  reset (`settles_over_a_reset`), which `persistence` calls before it drops the attempt, and the proof before a park
  (`proves_before_a_park`). On the sync side the workflow's
  refresh calls `refresh_selection` before `pre_pr` and its base-rewrite coordinator, `refresh_selection` asks `frozen`
  alone, the coordinator asks `refresh_selection` again behind a recovery that took the anchor down, then
  `eligibility` and `startup` in that order, and hands a clean rebase to the workflow's
  publication, which reads its candidate through `rewrite_facts`, pushes it through `rewrite_transport`, records its
  replay through `attempts`, and ends an attempt it refuses through `guards`, which ends in `persistence`.
  On the recovery side the workflow's recovery coordinator resumes the attempt in the context `recovery` binds, and
  asks `replay_cleanup` before comparison, `snapshot` and `transfers` for the comparison, and `replay_refusals` and
  `replay_evidence` before its retry. Those refusal owners separate checkout rollback, publication identity, and
  transfer accounting. The workflow's retry reads its candidate through `recovery_push`, asks `transfer_evidence`
  and `transfer_permits` before the gate -- the latter freezes the entry for the permit it re-asks -- and takes its
  parks from `outcomes` and `replay_transfer_parks`. Its recovery of a head already published reads the same
  candidate, asks `replay_evidence` and `landed_recovery` why the landing may not be finished and parks through
  `replay_publication_parks` and `replay_transfer_parks`, asks `transfer_permits` ahead of the leased no-op an
  outstanding permission is settled through, and observes anything else through `rewrite_transport`. The retry and
  that landed road ask `transfers` as well, and the workflow's finish reads the attempt through `attempts`,
  `attempt_records`, `replay_evidence`, and `state`. `attempts` is
  under both: it owns the record one rebase attempt leaves of itself, and every owner
  that writes a member of that record or ends it calls through it rather than spelling a key of its own.
  `attempt_records` owns interrupted-replay validation, and `recovery_notices` names the commits a recovery's parks
  are about. Every finish of a landing -- the report debt, the notice and audit event, the announcement mark, and the
  route -- is the workflow's (`workflow/engine/rewrite_finish.py`). `transfer_evidence` assembles
  the rewrite the publisher or recovery hands to the size gate. `transfers` classifies the interrupted permission
  through `transfer_attempts` and `transfer_publication`, using the bounded handoff values in `transfer_values`.
  `recovery_holds` reads the refusals the dispatch hold releases for off `refresh_selection` and `frozen`, and
  answers a held anchor through `replay_cleanup` and `replay_publication_parks`. `rewrite_handoffs` carries only data
  as well; `rewrite_facts` reads it through the verification, measurement, and publication probes and the branch
  transport, and `rewrite_transport` publishes or observes it through `rewrite_facts` and the branch transport. Only
  `recovery_push` calls one of the three, to read a recovery's candidate: the workflow's publication, retry, and
  recovery of a landed push read, publish, and observe through them, and its evidence proof
  (`workflow/engine/rewrite_evidence_proof.py`) reads a landed head's base standing through `rewrite_facts`. The
  conflict route takes the `_ConflictRouteContext` its caller in `startup` builds, as the PR sync on the workflow's
  coordinator takes the `_AutoRebaseRequest` the refresh builds, each as its one signature.
