# Observability modules

This page maps `orchestrator/observability/` — the four surfaces that watch a run without steering it: the analytics
sink and everything downstream of it, the parser that meters one finished agent run, the Streamlit page over the
operator's Postgres target, and the file-backed trajectory viewer beside it — together with the two `streamlit run`
targets under `orchestrator/apps/` that compose the pages. It is split out of
[`../architecture.md#top-level-layout`](../architecture.md#top-level-layout), which keeps the top-level map and the
naming rules that hold for the tree as a whole. The packages these owners observe are in
[`platform-modules.md`](platform-modules.md) and [`workflow-modules.md`](workflow-modules.md).

Each entry below is the responsibility its package holds, and it answers there and on no second site. What each sink
writes, what the database a replay fills holds, and what the two pages report over them are in
[`../observability.md`](../observability.md) and the focused pages under it; the knobs are in
[`../configuration/observability.md`](../configuration/observability.md).

## Enforced boundaries

The first four rules below are held by checks that walk the tree off disk, so an owner added anywhere under it is
covered the day it lands. The last two are held against a declared list instead — the analytics owners' own import
guard for the first, and the owner's own tests for each channel of the second, save the sink's, which is convention.

- **Observation-only.** Nothing here sits on the workflow's decision path, so no module may import the workflow
  engine, a stage, or an application entry point — the CLI and the runtime loop on one side, the two `streamlit run`
  targets under `apps/` on the other. The dependency runs one way and an entry point composes these owners rather
  than the reverse. That is also what makes every surface safe to truncate, rotate, or delete. Nor does a workflow
  module import `dashboard/`, `trajectory_viewer/`, or the vocabulary the usage parsers share, `usage/protocol.py`, at
  any scope: `tests/repository/test_layering.py` holds those three imports out with no exceptions. The `AGY` name that
  `implementing/developer_run.py` and `documenting/failed_pass.py` compare a backend with is imported from
  `settings/agent_backends.py`.
- **An initializer binds nothing, with two declared exceptions.** Importing one owner must not charge the importer
  for its siblings: the recording path runs inside every tracked agent run, and a binding would put the query owners
  and the database driver behind that import. `usage/` and `analytics/recording/` pay that cost deliberately, since
  each is reached through its package rather than through an owner, and the check that excuses them is keyed on
  their `__all__`, so a third publisher is a deliberate edit rather than a silent one. What a publisher may charge
  for beyond its own owners is declared per package: recording buys the analytics configuration, the shared sink,
  the shared invocation identity, the usage parsers, and the trajectory writers, and nothing else. Both also buy the
  agent backend names the usage parsers dispatch by, on `settings/agent_backends.py` below every domain, which reads no
  setting and imports nothing.
- **No second site.** Nothing under the tree carries an export manifest, a resolver hook, or a `.pyi` stub — a
  re-export is the owner's own object, bound once at import, so a lookup lands on the module that defines the name
  rather than on something answering for it. `tests/repository/test_package_layout.py` holds the whole production
  tree to that, and requires a mirrored tests package for each package.
- **Streamlit and Plotly stay function-local.** Both live in the optional `dashboard` dependency group, so every
  module has to import cleanly with the two blocked outright *and* with no attempt on either recorded — a
  module-scope import that swallows its own `ImportError` is still a load in the install that has the package.
  `tests/repository/test_clean_imports.py` imports every module in the production tree that way.
  Pandas joins them one level up: no launch path under `apps/` may cost one of the three at import.
- **One knob binder, and one lazy reach past it.** `analytics/environment.py` parses the six sink and database knobs —
  the disable vocabulary with them, so what "off" spells is settled once — and `analytics/settings.py` is the sole
  module that binds them, and the sole caller of those parses but for the sync's two below, so a knob answers the same
  way wherever it is read. Reading one back is the configuration owner beside them: every adapter resolves a knob off a
  holder inside the call rather than at import, which is what lets a caller settle *which* holder answers — the
  trajectory app hands its page one explicitly, while the analytics page resolves the live one through the configuration
  owner as it reads. That holder is also the only place a knob is read out of `orchestrator.config`: the `.env` its
  import loads, and the `LOG_DIR` the default sink lives under. The holder imports it before parsing, whatever the
  launch environment exports; the parse of an unset path defers its own import to a call, and nothing on the append path
  pays for either until it first reads a knob off the holder.
  The sync alone reads two knobs without the holder: given both its source
  and its destination, as arguments, exported variables, or settings in the `.env`, it still binds the holder first, and
  only where the configuration refuses, as an installed package's without `REPOS` does, calls the path's and the URL's
  parses itself for the ones no argument gives. That configuration loads its `.env` before it refuses, so the host's
  settings there, the libpq ones among them, still reach the driver, and a value exported or set there is the one the
  holder would bind. The one other reach into the configuration layer is not a knob at all: the trajectory writer and
  the observation redaction each import the secret redactor inside the call that redacts, so importing either loads no
  credential owner; the first knob read off the holder does, sink on or off, since `orchestrator.config` imports that
  owner itself.
- **Operator log channels are spelled literally** rather than derived from `__name__`, because an operator's level
  and handler selection is keyed on them: `orchestrator.analytics` for a refused sink write or a lost observation,
  `orchestrator.analytics.sync` for a replay, `orchestrator.analytics.connection` for a read-path driver failure,
  `orchestrator._dashboard_read_dispatch` for the one `dashboard.load:` line an operator A/Bs the fan-out with, and
  `orchestrator.trajectory_reader` for a trajectory file the viewer could not read. A module moved between packages
  does not take its channel with it.

## The map

Each line is the responsibility its package holds; which owner inside it decides what is in that module's own
docstring. A package publishes a surface only where the entry says so — everywhere else the initializer is a marker
and callers import an owner directly.

```
orchestrator/
  observability/        the four surfaces that watch a run without steering it, one package each; nothing sits flat
                        beside them
    analytics/          the JSONL sink and everything downstream of it: the parse of the six sink and database
                        knobs, the process-wide holder bound over it and the view an adapter reads one back
                        through, the record envelope and locked line both sinks reach disk through, the one encoding
                        of the agent process a run record names and its reading, and the by-age prune that bounds
                        each of them
      observations/     what an agent reply carries for analytics beside its workflow outcome: the shared attachment
                        header fields and the reader that decodes the candidates the workflow located, the bounds a
                        telemetry copy of text is held to and the redaction that masks every credential in it, the
                        versioned task snapshot and diagnostic payloads, the numbered-item reader of a reviewer's
                        feedback and the review batch and finding payloads, the reader of the scores a developer
                        gives the findings its prompt delivered and their payload, and the best-effort recorders
                        whose one failure boundary covers decoding or reading through append. The workflow records
                        attachments developers supply on completed runs, and the verdicts live automated reviewers
                        return, when the analytics sink is enabled.
      recording/        the append side, publishing the seven recorders a producer appends through (`__all__`): the
                        envelope and the append beneath them, and the token, cost, skill, and catalog steps a
                        finished agent run is summarized by before one of them writes
      query/            the read side of the Postgres target: the connection record a read runs on, the one
                        selection it narrows to, what it dials with, and the five families it is answered by — the
                        events table, the day-bucketed rollup above it, the per-run breakdowns that rollup does
                        not answer, the skill facts recorded in an `agent_exit` row's `extras`, and the
                        review observations linked to the runs that name them — each over frozen result models a
                        caller can consume with no driver installed
      sync/             the JSONL → Postgres replay and the `-m` command an operator schedules: what a record must
                        carry and hash to, the dedup and batching one pass is made of, the driver boundary beneath
                        it, and the transaction shape a run guarantees
      trajectories/     the opt-in per-run reasoning sink: the caps a record is measured against, the redaction and
                        head/tail truncation it passes through, the request usage field it charges and keeps, the
                        Codex launch observation and the bounded lookup and read of a Codex run's native session log,
                        and the fail-open write the whole of it rides, beside the request collection made once per
                        exit, before the usage parse and either record and under a guard of its own -- a Codex run's
                        whatever the sink, since its estimate can price each request the collection sizes -- which the
                        baseline `agent_exit` record reads its compaction count off while the sink is on
    usage/              the provider payload parsers, publishing the parser surface and the result types it returns
                        (`__all__`): token and cost metering, skill evidence, and per-run trajectories, one family
                        per backend over a shared JSONL vocabulary and the first-party rate tables, beside the
                        provider-neutral per-request usage records, normalization, coverage, context changes, and
                        bounded scan, and the Antigravity, Claude, and Codex request collectors dispatched through
                        them -- the Codex one reading native session log lines it is handed, with no I/O of its own --
                        and the one wording a cost reads in, its amount beside its basis and completeness
    dashboard/          the Streamlit analytics page: the visual theme both pages are drawn in, the window and
                        filters one run of it carries, the two waves a load is staged into from the one table of
                        reads they are made of, the cost details, banner, and headline numbers drawn between
                        them, and the panels, tables, and inline markup the rest of the page is
      charts/           the Plotly figures those reads are drawn as: what every family is built out of, the frame
                        the horizontal cost families share, the weekday-by-hour grid and the per-day throughput
                        strip, and the usage hero figure
    trajectory_viewer/  the file-backed trajectory page: the read model over the sink's JSONL, the filters and
                        totals a page narrows it to, the inline HTML it is drawn as, and the controls, picker, and
                        rendering one run of the page is driven by
  apps/                 the two `streamlit run` targets, one per page — the analytics dashboard and the trajectory
                        viewer — over the standard-library `sys.path` shim a script launch needs; the polling loop
                        is launched at `cli.py` instead
```

## How these packages depend on each other

- Inside `analytics/`, the environment parse and the configuration view over the holder it fills are the bottom, and
  the shared sink sits above every write package: it imports none of `recording/`, `trajectories/`, or
  `observations/`, so an `agent_exit` composing a trajectory write reaches the envelope and the line above both rather
  than back through the recorders that called it, and the direction runs one way — recording names the trajectory
  writers, never the reverse. `observations/` names neither: its recorder writes the lines it serialized through the
  sink's locked write itself, so a refused append reaches its own failure boundary rather than the sink's warning.
  The invocation identity sits beside the sink for the same reason: the observation payloads, the `agent_exit`
  record, and the trajectory record each spell the run's process through it, and `query/`'s recent-runs and review
  usefulness reads and the trajectory viewer's parse each take it back through it, while it names none of them. The
  rows those reads return — `query/`'s `AgentExitRow`, its review records and runs, and the viewer's
  `TrajectoryRun` — name its `RecordedInvocation` at import, so their annotations resolve at runtime; the owner is
  plain code, so that reach costs a caller no driver or optional group. The review usefulness read names
  `observations/` only for the event names and diagnostic vocabularies those records are written in, and calls no
  recorder.
  Each sink's lock is minted on that shared owner once per process, which is what makes an append and the
  prune that rewrites the file under it serialize against each other without either sink blocking on the other's
  file.
- `query/` and `sync/` both keep psycopg behind a call — the read path defers the driver import to its connect
  factory, the replay keeps it inside the two adapters a caller may replace — so the result models, the row layout,
  and the content hash a replay deduplicates on are all usable on a machine with no driver installed.
- `dashboard/` composes downward and nothing reads back up. The controls normalize a run's selections into the
  filters and the pair of cache keys both waves are bound to, and a panel is the card and the figure together: a
  section names its own builder under `charts/` rather than being handed a chart handle. The style owners are read
  back under one name, and a page passes that object down to the sections whose own arithmetic needs a hue or a
  formatter; the sections drawn from a figure or a hand-rolled table take none, since the chart family reads its
  hues off the palette owner directly and the table markup is painted by the stylesheet the page injects. Under
  `charts/`, a family names only the style owners, its own siblings, and the `query/` result model its rows arrive
  as — and, where it words a cost, the dashboard's compact cost wording, the same owner the tiles above it read, so a
  chart's hover and the headline mark an amount's status alike while the Cost details section alone names its
  sources.
- `trajectory_viewer/` runs the same way: the parse sits above the record and the views bound onto it, the file read
  above the parse, and the filter, summary, and markup owners open nothing. Which file a read opens comes off the
  settings holder the page hands down rather than one an owner captured, and nothing here imports Streamlit — the
  owners that draw take it in as an argument. Its usage views read a record's cost and token evidence through
  `usage/`'s own readers and fold costs with its reduction rather than a second copy of either, so every owner that
  names a usage view pays for the `usage/` package, which is standard-library code and needs no optional group. A cost
  on the page is worded by `usage/cost_text.py`, beside the evidence it words: the one owner a basis and its
  completeness are worded through, and the one the analytics page's Cost details section names its sources by. The
  workflow's terminal usage receipt (`workflow/engine/issue_usage.py`) words an issue's pinned cost evidence through it
  too, so an amount reads with the same basis and qualifier on the issue thread as on the trajectory page.
- The two `streamlit run` targets are the one launch path each page has and own nothing the page decides:
  everything they compose is imported inside the pass that reaches it, Streamlit and pandas included, so importing
  an app costs the `sys.path` shim and nothing else.
