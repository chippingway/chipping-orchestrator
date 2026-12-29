# Agent trajectories

The opt-in, default-off third JSONL sink (`TRAJECTORY_LOG_PATH`) that records what an agent run actually *did* — the
ordered timeline of tool calls, results, and text turns, plus the final output — together with the operator workflow
that mirrors and prunes the file and the dedicated Streamlit viewer that reads it. It is deliberately kept apart from
the numeric [event streams](event-streams.md): the free-text bodies never enter the analytics rollup, the Postgres
sync, or the analytics dashboard.

Read the privacy contract under the [trajectory sink](#trajectory-sink-trajectory_log_path) before enabling it:
redaction masks secret-shaped values, not repository content, so an enabled trajectory file carries the same
sensitivity as the repositories the orchestrator works on. Where the write, prune, and viewer paths sit in the
package tree is in
[`architecture/observability-modules.md`](../architecture/observability-modules.md), at the package boundary; the
knobs are in [`configuration/observability.md`](../configuration/observability.md).

## Trajectory sink (`TRAJECTORY_LOG_PATH`)

A sibling, opt-in JSONL sink for agent *reasoning trajectories* — the ordered timeline of tool calls / results
interleaved with the assistant / user text turns, plus the final output a run produced — written by
`orchestrator/observability/analytics/trajectories/`, its two knobs (`TRAJECTORY_LOG_PATH` /
`TRAJECTORY_RETENTION_DAYS`) parsed alongside the analytics ones by `observability/analytics/environment.py`. It is
kept deliberately **separate** from the analytics sink so the large free-text trajectory bodies never enter the
numeric usage rollup, its Postgres aggregation, or the dashboard.

**Producer: `record_agent_exit`.** After the baseline `agent_exit` analytics record (and the opt-in skill parse) are
produced, `record_agent_exit` calls `trajectories.persistence.maybe_record_trajectory`, which — only when
`TRAJECTORY_LOG_PATH` is enabled —
parses the run's trajectory from the same stdout (`observability/usage/trajectory.py`'s `parse_agent_trajectory`),
redacts and truncates it, and appends one `event="agent_trajectory"` record. `_run_agent_tracked` (in
`workflow/engine/usage.py`) forwards its
orchestrator-built `prompt` so it can land as the redacted `user_input`; `record_agent_exit` also threads through the
`UsageMetrics` it already parsed for the baseline record so the trajectory can carry a denormalized `run_usage` summary
without a re-parse. The whole block rides its **own** inner fail-open `try/except`: a failure that reaches it, such as a
parser's or the redactor's, logs (`log.exception`) and is swallowed, while the append below it has already downgraded an
`OSError` to a `log.warning`, so neither can ever drop the baseline `agent_exit` usage / cost record,
written before it runs, or the `skill_triggered` audit events, emitted once the exit is recorded. The run's request
usage is collected once per exit, before the usage parse and either record -- a Codex run's whatever this sink's
setting, since its estimate can price each request the collection sizes, and every other run's only while the sink is on
(`persistence.collected_request_usage`) -- behind a guard of its own, which covers the field's serialization as the
sink writes it, so a collector that raises, or a collection that would not serialize, logs and leaves a field stating
`collector-error` while the trajectory beside it is written whole. While the sink is on, the baseline `agent_exit`
record takes only the [compaction count and its coverage](event-streams.md#agent_exit-records) off that collection,
every marker it kept counted before this record's budget drops any, and the trajectory carries the same collection, so a
failed collection leaves that count `unavailable` and is never collected twice. A Codex run's requests are
in its native session log, so the same guard covers looking that log up and reading it (`codex_sessions`), by the
session id the run returned and the launch the tracked spawn observed for it: just before starting a Codex process,
whatever this sink's setting, `_run_agent_tracked` records the `CODEX_HOME` its effective environment names, for a
resume the whole lines the session's log already holds, read once within the lookup and byte bounds, and then the launch
moment (`codex_launch.observed_launch`), and hands them to `record_agent_exit` as `launch_observation`, changing nothing
the CLI is launched with; the run's own lines are the ones past that count. No other backend's launch is observed.
A stream the usage parser refuses -- a line
the JSON decoder refuses although it parses -- still writes no `agent_exit` record and publishes no total, and nothing
is reconstructed from it; the block then writes a
record carrying only the run's context -- its `invocation` included, so the process is named even where no baseline
record is -- its `user_input`, the request usage the collector read past the refusal -- its
requests naming no trajectory turn, since the record has none -- and a `stream_refused` flag set to true, with no
`run_usage` and no steps. With the sink off (the default) the block is a no-op before any parse work, the prompt is
never read into a record, and the `agent_exit` record carries no compaction count or coverage, its shape otherwise the
same; only a Codex run's launch is still observed and its native session log looked up and read where the exit can
place it, for its estimate alone, and nothing of that collection is written beyond the run's cost. Whichever
this sink's setting, that record is written only where the usage parse was accepted and carries the run's
`invocation`. `runtime.ticks.run_tick` does not yet call
`prune_trajectory_records`, so trajectory retention stays operator-driven for now.

**Record shape.** One `agent_trajectory` record per tracked run carries the standard envelope (`ts`, `repo`, `issue`,
`event`, `stage`) plus correlation context (`agent_role`, `backend`, `session_id`, `invocation`, `review_round`,
`retry_count`) and the redacted trajectory: `user_input` (the orchestrator prompt), `system_prompt`, `tools` (the
offered-tools set — read
from claude's or agy's stream, and for codex backfilled with `skills.discovery.discover_codex_tools()` as a baseline
since its stream carries no offered-tools frame), `skills_triggered` / `skills_available` (names-only — for codex the
`skills_available` set is backfilled from the out-of-band
`skills.discovery.discover_local_skill_sources(cwd)` filesystem scan, since its stream carries no offered-skills
catalog; the source level that scan also reports rides the `agent_exit` record, not this one), a `run_usage` summary,
a claude-only per-turn `turns` array, a codex-only `source_items` accounting with its `source_item_counts` summary and
`source_items_truncated` flag, a `request_usage` field (below), a `stream_refused` flag on
the record of a run whose stdout the usage parser refused (above), an ordered `steps` array (each
`{kind, name, tool_id, content}` plus a `turn` index on the billed steps, where
`kind` is `tool_call` / `tool_result` / `assistant_message` / `user_message` / `unsupported_item` and `content` is the
redacted tool input, tool result, or text turn — `name` / `tool_id` are `null` on the message turns, and an
`unsupported_item` is the metadata-only placeholder a codex item type the parser does not normalize leaves behind,
naming the item type in `name`, its id in `tool_id`, and its reported status in `content` — `null` for an item type
that reports none), and the final `output`. `run_usage`
is the denormalized `UsageMetrics` (`models`, `input_tokens`, `output_tokens`, `cached_tokens`, `cache_read_tokens`,
`cache_write_tokens`, `turns` count, `cost_usd`, `cost_source`, `cost_evidence`, `token_evidence`, and on an unpriced
run the `unpriced_reasons` its estimate gave) minus `backend` (already on the record) — the run headline, and the
codex surface too, since codex has no per-turn detail: a codex run's estimate there is each request its native
session log sizes priced at its own tier, where the collection is `complete` and they add up to its last non-zero
usage record, and otherwise that record priced once, as [`usage.md`](usage.md#usage-parser)'s Codex request tiers
describe; it is
`incomplete` where its rates charge cache writes by lifetime and its usage leaves a write's count or
lifetime unestablished, or where, priced as that record, its cumulative input passes a tiered row's threshold, and then
states no
complete amount, only the floor a write's missing count or lifetime alone can leave, an incomplete subtotal, as
[`usage.md`](usage.md#usage-parser) describes, and
an agy run's is its completed steps priced once as a Gemini API estimate, `incomplete` with no amount wherever its
model or the dated row in effect over its span is not established. Its two evidence objects, and its unpriced
reasons, are the ones the same run's `agent_exit` record carries. Each `turns[]` entry is one claude
assistant turn (`turn` index, `model`, `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens`, an
always-*estimated* `cost_usd` / `cost_source`, and that turn's own `cost_evidence` and `token_evidence`). A turn's cost
is always an Anthropic API estimate of its own message, each cache write at the lifetime its usage block reports, or
`incomplete` with no amount where that message's price is unknown — an unpriced model, a cache write of no reported
lifetime, a lifetime split contradicting its aggregate, or a Haiku 5.5 turn whose prompt the stream does not size: a
run whose CLI reported its cost records that
`cli-reported` amount in `run_usage` alone, so the run figure stays authoritative and the turns' estimates never
replace it. The evidence shapes, `recorded_cost`, `reduce_costs`, and `non_overlapping_total` are described in
[`usage.md`](usage.md#usage-parser); a record an earlier build wrote carries neither object and reads back with an
`unknown` basis. Each billed `steps[]` entry (`assistant_message` / `tool_call`) carries
the same `turn` index tying it to its turn, while a `tool_result` / `user_message` step is a turn *input* and omits
`turn`. Not every turn has a step naming it: a message printed with no text or tool call stamps none, and the record
budget can drop a turn's steps after keeping the turn. Where hand-backs are read, as
[`usage.md`](usage.md#usage-parser) describes, a subagent's closing message is a turn no step names either: the stream
prints only its hand-back's usage, so that turn is numbered after every turn the frames gave and carries its output
count alone, priced only on a flat-rate model. `build_record` drops a field whose
value is
`None`, and the serializer passes `None` for an empty one other than `steps`, so an absent
prompt, an empty system prompt, a no-trigger skill set, codex's empty per-turn array, or a claude run's absent item
accounting simply leaves its key off, while a record with no step carries an empty `steps`.

**Per-item accounting (`source_items`).** Beside the steps, a codex record carries the parser's [per-item
accounting](usage.md): one `{item_id, item_type, disposition}` row per item the exec stream identified, in first-seen
order. Exactly one of four dispositions is assigned per identified id, which is what makes the rows an accounting
rather than a sample: `stored` (the item's own steps are in `steps`), `unsupported` (nothing normalized its type, so
the `unsupported_item` placeholder step is what names it), `excluded` (the parser holds the item out whole — codex's
`reasoning` today, whose hidden text is exactly what the exclusion exists to keep out, so the row carries its id and
type and nothing else), and `empty` (its frames carried no payload to store — an `agent_message` with no text, a call
whose fields never arrived, or a frame too malformed to name a type at all, whose `item_type` is then the empty
string). It is what an `item_N` coverage audit reads — an id that reached no step is a classification the record names
rather than a silence — and it carries provider-assigned ids and item type names rather than agent-sourced content, so
like `tools` and a step's `name` it is written unredacted; everything an item actually *said* is in the step it
contributed and is redacted there. `source_item_counts` is the always-kept summary beside it: `identified`, then one
count per disposition (zeros included, so the shape is fixed). `identified` counts the ids the stream carried, so a
frame that arrived without one is outside the accounting altogether — nothing correlates it under a name, and its
steps still ride `steps`. `source_items_truncated: true` is written when the budget left room for only a prefix of the
rows — or for none of them, in which case the `source_items` key is absent while the counts and the flag still say how
many items the stream identified. A claude run identifies no codex items, so all three keys are simply absent from its
record.

**Request usage (`request_usage`).** Beside the steps, every run carries the per-request usage
[the usage parser](usage.md#request-usage-observations) collects -- an Antigravity or Claude run's from the same stdout,
a Codex run's from the invocation's own lines of its native session log: its `coverage`, its aggregate `checkpoints`,
and its lead thread's `context` summary -- absent where no request was observed, and otherwise kept through any budget
cut -- then its boundary `markers` and its `samples`, one per request, each with its `context_change`, as far as the
record budget reaches. The summary is read over every request collected,
so a record the budget cut still compares its run's first and last lead-thread requests, never a request of another
session than the process's -- for a resumed Claude run whose stream names none, the session it resumed; a resumed
run's record opens at its own first request, and a reader compares it with the run it resumed by joining the two
records on `session_id`, each naming its process by `invocation` (Join keys, below) -- never where the summary's
endpoints name another `session_id` than the record does, as a resumed Claude run whose stream names another session
than the one it resumed would, even in a record the budget cut. It is collected on every tracked
exit while the sink is on -- a Codex run's at every exit, since its estimate can price each request the collection
sizes -- a failed, interrupted, or timed-out run's, one
that returned no session id, and one whose stdout the run parsers refused included, since what the process left is
attributable to it either way -- a Codex run that returned no session id, or whose launch was not observed, is looked
up nowhere and carries a collection saying so; with the sink off only a Codex run's collector runs and its native log
is looked up and read where the exit can place it, and nothing of either is recorded beyond the run's cost. The
`request_usage` field shipped in [v0.16.0](../release-timeline.md#v0160). Records from v0.15.0 and earlier lack
the field, which means their requests were never collected. [v0.17.0](../release-timeline.md#v0170) added
`context_change` and the lead thread's `context` summary. No reader backfills either from older samples. A Claude
sample also names the trajectory turn it is numbered under by the key it is settled under (`trajectory_turn`) -- the
`turn` of its `turns` entry and of the steps it produced -- so a request's usage reads beside its turn; one numbered
only under another key links none. A sample holds allowlisted counters and
correlation metadata -- identities, positions, model and provenance, settlement, counters and their evidence -- and no
prompt, response or tool text, or reasoning, and every string in the field passes the same secret redactor as the free
text before it is charged. Nothing reads the field back into a decision.

**Join keys.** The envelope and correlation context double as join keys back to the numeric sinks. `invocation` is
the exact one: the identity the tracked spawn minted for the process and stamped on its result, written whole in the
encoding (`analytics/invocation_identity.py`) the same run's
[`agent_exit`](event-streams.md#agent_exit-records) analytics record carries under the same name and an
[observation](event-streams.md#task-snapshot-records) of its reply as `source` -- repository, issue, the pinned
comment its charge was written on, the workflow cycle (`0` where the record named none, `null` where it was damaged),
the charge's lifetime ordinal, and the random nonce. Two runs resuming one session, or carrying the round number a
reset counter started over at, are told apart by it alone, and a `stream_refused` record carries it though no
baseline record was written. A result no tracked spawn stamped an identity on leaves the key off, and a record an
earlier build wrote carries none: neither names a process, and no reader infers one. The identity ships in
[v0.16.0](../release-timeline.md#v0160), so no record from v0.15.0 or an earlier release carries it. `session_id` (the
live `result.session_id`) is a looser key onto the
[`agent_exit`](event-streams.md#agent_exit-records) analytics record and the
`agent_exit` audit event from the same run — both carry that same result id, as does every other resume of the
session. The shared context `(repo, issue, stage,
agent_role, backend, review_round, retry_count)` lines up field-for-field with the analytics `agent_exit` record (the
audit events carry the same context under their own names, with backend as `agent`). The paired `agent_spawn` audit
event is **not** keyed by this `session_id`: its `session_id` is the *resume* session id, which is omitted entirely on a
fresh spawn and points at the prior session on a resume — so correlate the trajectory to the spawn through that shared
context, not `session_id`. Either way the heavy free-text trajectory body can be correlated back to the usage / cost /
token row for the same run without ever being stored alongside it — the whole point of keeping it in a separate file.

**Redaction and truncation caps.** Every free-text field — `user_input`, `system_prompt`, each step's `content`, and
`output` — is passed through `config.credentials.redact_secrets` (the same secret-shaped-env-value masker used on
agent stderr) **before** truncation, so a secret straddling an elided boundary cannot survive as two halves. Each field
is then head/tail truncated to its first `TRAJECTORY_FIELD_HEAD` (`2000`) and last `TRAJECTORY_FIELD_TAIL` (`2000`)
characters — declared by `trajectories/models.py`, which is where a caller shrinks one, and snapshotted once per
record — with an `...[N chars elided]...` marker in between; the head keeps the
request/intent, the tail the
result/answer. The headline texts, the summaries, and the variable arrays additionally draw on one record budget: each
step is charged its full **serialized** size — the JSON
metadata (`kind` / `name` / `tool_id` / `turn`) plus its truncated content, not just `len(content)`, so even thousands
of empty- or metadata-only steps still consume the budget — and the per-turn `turns` array, the `source_items`
accounting, and the request usage `markers` and `samples` are charged **and truncated** against the same budget
(turns first, then the accounting, then the markers, then the samples, then the steps, each kept as a prefix in its
source order), so a pathological claude run of thousands of
turns with no tool calls cannot write the whole array in full and blow the budget. The first entry that would take
the running total past `TRAJECTORY_RECORD_BUDGET` (`1_000_000`) characters is dropped with every entry after it, in its
own array and the later ones, and sets a
`truncated: true`
flag, so a record with no entry to drop carries no flag whatever its size;
the headline texts and the summaries (`run_usage`, `source_item_counts`, and the
request usage `coverage` with its `checkpoints` and `context` summary) are charged first and never cut, so one
pathological run (thousands of turns or tool calls) cannot grow those arrays past the budget. The budget is no limit on
the line: `run_usage` caps no model name its `UsageMetrics` holds, so it can exceed the budget by itself, and
the run metadata, `tools`, `skills_triggered`, and `skills_available` are written whole and charged to nothing. The
request usage summary is charged as written when nothing it counts
is dropped, except that an empty `checkpoints` list is charged and then left out of the record;
one reporting dropped entries -- its `storage-budget` gap and its retained counts, even when no sample fit
-- is kept whole at the few bytes more that costs. The draw-down order is what keeps the accounting readable on exactly
the runs that overran: the ids an `item_N` audit needs outlive the steps they account for, and when the budget reaches
the rows themselves `source_items_truncated` says the surviving ids are a prefix rather than the whole set, as the
request usage coverage does of its samples by counting what was observed beside what was retained. Non-string step
content (claude tool inputs are dicts; `tool_result`
content a list) is redacted **leaf-by-leaf before** JSON serialization (`sanitize.redact_tree`) — serializing first
would escape a multiline secret's newlines into `\n`, leaving the literal `str.replace` in `redact_secrets` unable to
match the raw env value, so the secret would leak into the serialized content.

**Privacy contract — redaction is not anonymization.** The redactor masks only *secret-shaped* values: env vars whose
name is in the secret-key set or ends in a secret suffix, plus the resolved `GITHUB_TOKEN`, each verbatim occurrence
replaced with `***`. It deliberately does **not** strip issue or repository content. The prompt (`user_input`), the
`system_prompt`, every step's `content` in `steps` (tool inputs / results and the assistant / user text turns), and the
final `output` can — and routinely will — carry issue titles and bodies, quoted source from the worktree, file
paths, diffs, the MCP tool arguments a codex run issued together with whatever those servers answered, the
web-search queries it ran, the plan a codex run wrote for itself and the paths each of its patches touched, and the
agent's own text turns, all in cleartext after redaction. Two payloads a stream carries stay out of the record: a
codex `reasoning` item never enters it — the accounting names that id and its type and nothing else, never the hidden
text — and a web search records the query and the `action` it resolved to but no result body, because the stream
carries none and nothing reconstructs one. A Codex run's native session log under `CODEX_HOME`, which the tracked
spawn opens read-only at that run's launch and exit, contributes only the `request_usage` counters and correlation
metadata: none of its instructions, messages, or tool text enters the record. An enabled trajectory file therefore
carries the same sensitivity as the repositories the orchestrator works on; scope its filesystem permissions (and any
retention) accordingly. This is why the sink is off by default and why it never leaves the local filesystem (next
paragraphs).

**Opt-in, default off.** Unlike `ANALYTICS_LOG_PATH` (which defaults to `<LOG_DIR>/analytics.jsonl`),
`TRAJECTORY_LOG_PATH` defaults *off*: unset, empty, or `off` / `disabled` / `none` (case-insensitive) all disable it;
any other value is the explicit opt-in path. `TRAJECTORY_RETENTION_DAYS` defaults to `90` and mirrors
`ANALYTICS_RETENTION_DAYS` (non-positive keeps trajectories indefinitely).

**Append / prune discipline, dedicated lock.** `append_trajectory_record` reopens the file in append mode per record
after `mkdir(parents=True, exist_ok=True)`, downgrading `OSError` to a `log.warning`; `prune_trajectory_records(*,
now=None)` removes records older than `TRAJECTORY_RETENTION_DAYS` through a temp-file + `os.replace` rewrite, keeps
malformed / unparseable lines with at most their line endings normalized, and no-ops when the sink is disabled,
retention is non-positive, or the file is absent. Both reuse the shared append (`analytics/sink.py`) and
prune (`retention_scan.py` / `retention_rewrite.py`)
cores but hold a **dedicated**
`threading.Lock`, so the trajectory file serializes its own append-vs-prune race without ever blocking against — or
touching — `ANALYTICS_LOG_PATH`, the analytics Postgres sync, or the dashboard. That lock is minted on
`analytics/sink.py`, beside the analytics sink's and for the same reason: an append and the prune that rewrites the
file under it are safe only while both hold one object, and a caller is free to hold an `append_trajectory_record` it
took off the owner rather than call through a package. A lock minted beside the append would leave that reference
serializing against nothing while the prune took another, which is precisely the append-during-prune race the lock
exists to close.

**No built-in rotation.** As with the audit and analytics sinks, each append reopens the file after `mkdir`; there is no
size cap, long-lived descriptor, or compression. `prune_trajectory_records` is **not yet wired into the polling loop**,
so beyond the by-age prune (which only an in-process caller drives today) retention and rotation are entirely
operator-managed — pair `TRAJECTORY_LOG_PATH` with `logrotate` (or equivalent). Because every append re-resolves the
path, create/rename or `copytruncate` rotation is safe between writes. Leave that rotation room
above the record budget: the budget is no limit on a line, as the caps above say.
[v0.17.0](../release-timeline.md#v0170) raised the limit from 200,000 to 1,000,000 characters per record.
An ordinary record's charged fields may reach about 1 MB, and at the same workload the file grows about 60% larger than
under v0.16.0.

**Local filesystem only.** A trajectory record is never written to `ANALYTICS_LOG_PATH`, never replayed into Postgres by
the sync (which only reads `ANALYTICS_LOG_PATH`), and never surfaced in the **analytics** dashboard
(`orchestrator/apps/analytics_dashboard.py`), which renders only the Postgres rollup. The sink is one JSONL file on
local disk; the
only reader is the dedicated trajectory viewer below, which reads that file straight off disk.

**Observation-only, like every surface here.** The polling tick never reads the trajectory file back and no dispatch
decision keys off it; workflow state lives entirely in the pinned `<!--orchestrator-state ...-->` JSON comment and the
workflow label. The file is therefore safe to truncate, rotate, or delete at any time without affecting workflow state
or correctness.

### Trajectory operator workflow

There is no trajectory equivalent of the analytics sync CLI: trajectories are
deliberately file-backed only, and the analytics Postgres schema does not ingest their free-text bodies. To browse
trajectories on another host, mirror `TRAJECTORY_LOG_PATH` as a file and run the dedicated viewer on that host with
`TRAJECTORY_LOG_PATH` pointing at the mirrored JSONL. Scope the remote path like source code or issue content:
redaction masks secret-shaped values, not repository text or the agent's own text turns.

For an unattended deployment, mirror the file with SSH-based tooling such as `rsync`. Use a dedicated receiver account
whose key can only write into the trajectory directory. On an Ubuntu receiver, use a neutral shared directory such as
`/srv/orchestrator` instead of landing the file in the receiver user's home. That keeps `/home/forsync` out of the
dashboard read path and lets the Streamlit user read through a shared group:

```sh
# On the remote VPS.
sudo adduser --system --group --shell /bin/bash --home /home/forsync forsync
sudo groupadd -f orchestrator
sudo usermod -aG orchestrator forsync
sudo usermod -aG orchestrator <dashboard-user>
sudo mkdir -p /srv/orchestrator
sudo chown forsync:orchestrator /srv/orchestrator
sudo chmod 2750 /srv/orchestrator
sudo install -d -m 700 -o forsync -g forsync /home/forsync/.ssh

# Confirm rrsync is available; on current Ubuntu it is shipped by rsync.
command -v rrsync
```

Generate a dedicated cron key on the source host:

```sh
ssh-keygen -t ed25519 -f ~/.ssh/forsync_ed25519 -C "trajectory-sync" -N ""
```

Then install the public key on the remote account as one `authorized_keys` line. Pick the network restriction that
matches the deployment:

- **Private overlay / Tailscale available.** Use the exact source host tailnet IP in `from=` when possible;
  `100.64.0.0/10` is the broader Tailscale CGNAT range. A tailnet ACL that allows only the source device to reach SSH on
  the VPS is stronger, with `from=` as defense-in-depth.
- **Public SSH / no Tailscale.** Use the source host's stable public egress IP or CIDR in `from=` instead. If the source
  IP is not stable, omit `from=` and restrict port 22 at the VPS firewall / cloud security group to the narrowest source
  range you can. Keep the forced `rrsync` command and `restrict` either way.

```text
command="/usr/bin/rrsync -wo -no-del /srv/orchestrator",restrict,from="<source-ip-or-cidr>" ssh-ed25519 AAAA... trajectory-sync
```

Lock the SSH account down further with `/etc/ssh/sshd_config.d/forsync.conf`:

```sshconfig
Match User forsync
    AuthenticationMethods publickey
    PasswordAuthentication no
    PermitTTY no
    AllowTcpForwarding no
    AllowAgentForwarding no
    X11Forwarding no
    PermitTunnel no
```

Validate and reload SSH:

```sh
sudo sshd -t
sudo systemctl reload ssh
```

A small source-side wrapper is easier to test than a heavily-quoted crontab line, lets cron fail fast when SSH would
otherwise prompt, and uses the same lock name as trajectory maintenance jobs so sync and prune never overlap each other.
With the `rrsync` root above, `DEST=forsync@<host>:trajectories.jsonl` lands at `/srv/orchestrator/trajectories.jsonl`
on the receiver. `rrsync` rejects absolute destination paths; keep the destination relative to its configured root:

```sh
#!/usr/bin/env bash
set -euo pipefail

SRC=/home/<local-user>/.local/state/chipping-orchestrator/logs/trajectories.jsonl
DEST=forsync@<host>:trajectories.jsonl
LOCK=/tmp/chipping-orchestrator-trajectory.lock
KEY=/home/<local-user>/.ssh/forsync_ed25519

SSH_CMD="ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=15 -o StrictHostKeyChecking=accept-new"

echo "=== $(date -Is) trajectory sync start ==="
if /usr/bin/flock -n -E 75 "$LOCK" \
  /usr/bin/rsync -az --timeout=120 --chmod=F640 \
    -e "$SSH_CMD" \
    "$SRC" "$DEST"; then
  echo "=== $(date -Is) trajectory sync done ==="
else
  rc=$?
  if [ "$rc" -eq 75 ]; then
    echo "=== $(date -Is) trajectory sync skipped: lock held ==="
    exit 0
  fi
  exit "$rc"
fi
```

`SRC` is the poller's `TRAJECTORY_LOG_PATH`. Keep the wrapper and its output outside every checkout and project
mount, as [external storage](../configuration/external-storage.md) lays out, and install it as executable before
adding the cron entry:

```sh
chmod +x /home/<local-user>/.local/bin/sync-trajectories.sh
```

```cron
10 * * * * /home/<local-user>/.local/bin/sync-trajectories.sh >> /home/<local-user>/.local/state/chipping-orchestrator/logs/trajectory-sync.cron.log 2>&1
```

- `rsync` is a file mirror, not an append-only archive. When local retention later rewrites or shrinks the JSONL, a
  later mirror run will make the remote file match.
- The default `rsync` destination update path already writes a temporary file and renames it into place for this
  single-file mirror; avoid `--inplace`.
- Do not use `--append` or `--append-verify` for this mirror: retention pruning can shrink or rewrite the source file,
  and append-mode transfer would leave stale remote tail data or give remote readers partial in-place writes.
- `StrictHostKeyChecking=accept-new` is convenient on a trusted private network because the first cron-run pins the host
  key and later key changes still fail. The stricter alternative is to pre-seed once with `ssh-keyscan -H <host> >>
  ~/.ssh/known_hosts` and drop that option.
- `--chmod=F640` makes the mirrored file readable by the receiver owner and the shared `orchestrator` group. The setgid
  bit on `/srv/orchestrator` (`2750`) keeps replaced files in that group, so the dashboard user can read them after a
  fresh login / restarted service picks up its new group membership.
- If you migrate from an older `/home/forsync/...` landing path, move the existing file once (`sudo mv
  /home/forsync/chipping-orchestrator/trajectories.jsonl /srv/orchestrator/`) and then apply `sudo chgrp orchestrator
  /srv/orchestrator/trajectories.jsonl && sudo chmod 640 /srv/orchestrator/trajectories.jsonl`.
- Verify dashboard readability before launching Streamlit: `id` for the dashboard user must show `orchestrator`, and
  `sudo -u <dashboard-user> head /srv/orchestrator/trajectories.jsonl` should print JSONL.
- If the remote host should keep a longer archive than the local machine, mirror to dated snapshots instead of one fixed
  destination path.
- Treat the remote SSH key as sensitive. For a write-only receiver, constrain it in `authorized_keys` with a forced
  `rrsync` command, no PTY / forwarding, and either a `from=` source restriction or network-level SSH allowlist.
- Rotate `trajectory-sync.cron.log`, or send the wrapper output to the journal with `logger`, so the cron log does not
  grow forever.

The mirror cron does not lock the source file against the running orchestrator. A record that is fully appended before
`rsync` reads the file is copied; a record appended during or after the transfer may be absent until the next mirror
run. If `rsync` ever catches a final line mid-write, the remote file may briefly end with a malformed JSON line after
the destination rename; the trajectory reader skips malformed lines, and the next mirror run repairs the fixed
destination because this command mirrors the whole file rather than using `--append`.

Decide whether the remote file is a **mirror** or an **archive** before enabling retention. A fixed destination path is
a mirror: after local retention prunes old records, the next sync shrinks the remote file too. That is correct for a
remote viewer that should show only the retained window, but wrong if the remote host is meant to preserve history
before the local file is pruned. For an archive, use a different strategy, such as dated snapshots, a never-pruned local
archive file, or a custom high-water-mark shipper.

Because `prune_trajectory_records()` is not called by the polling loop, trajectory retention needs an explicit
maintenance run. The helper ships in the package and reads `TRAJECTORY_LOG_PATH` and `TRAJECTORY_RETENTION_DAYS`
from `~/.config/chipping-orchestrator/.env` or the process environment when run in the installed pipx environment.
Poetry and the optional dashboard dependencies are not needed. Run as the service user, with the poller stopped or
guaranteed not to append trajectories, from outside an orchestrator source checkout:

```sh
cd "$HOME"
"$(pipx environment --value PIPX_HOME)/venvs/chipping-orchestrator/bin/python" -c \
  'from orchestrator.observability.analytics import retention; print(f"trajectory prune removed {retention.prune_trajectory_records()} record(s)")'
```

For a one-off 30-day retention window, put `env TRAJECTORY_RETENTION_DAYS=30` immediately before the Python command;
the process environment overrides `.env` for that run. Apply the poller's process/service overrides too if they
select a different trajectory path or retention window.

For scheduled pruning during a window without trajectory appends, replace `/absolute/pipx-home` below with
`pipx environment --value PIPX_HOME`'s output and `<user>` with the service user. Adjust the external log path if needed
and create its directory before installing the cron entry:

```sh
mkdir -p "$HOME/.local/state/chipping-orchestrator/logs"
```

Cron does not inherit the poller's systemd `Environment=` or `EnvironmentFile=` settings. Copy any service-only
settings, including `REPOS`, `LOG_DIR`, `TRAJECTORY_LOG_PATH`, and `TRAJECTORY_RETENTION_DAYS`, into the installed
`.env`, or uncomment and edit the matching assignments below. The command loads the full orchestrator configuration
at startup, so `REPOS` must name valid local clones even for trajectory pruning. Crontab assignments override `.env`;
use literal values and absolute paths because they do not expand `$HOME` or other variables.

```cron
# Optional overrides: uncomment and match the poller's service environment.
# REPOS=acme/api|/srv/clones/acme-api|main
# LOG_DIR=/home/<user>/.local/state/chipping-orchestrator/logs
# TRAJECTORY_LOG_PATH=/absolute/path/trajectory.jsonl
# TRAJECTORY_RETENTION_DAYS=30
25 0 * * * cd / && /usr/bin/flock -n -E 75 /tmp/chipping-orchestrator-trajectory.lock /absolute/pipx-home/venvs/chipping-orchestrator/bin/python -c 'from orchestrator.observability.analytics import retention; print(f"trajectory prune removed {retention.prune_trajectory_records()} record(s)")' >> /home/<user>/.local/state/chipping-orchestrator/logs/trajectory-prune.cron.log 2>&1
```

Rotate the cron log, and stop maintenance jobs as well as the poller before replacing their shared pipx environment.

The shared `/tmp/chipping-orchestrator-trajectory.lock` serializes operator cron jobs with each other, but not with the
live orchestrator process: the lock the append and the prune share (minted on
`observability/analytics/sink.py`) is a process-local `threading.Lock`, not an interprocess file lock. An
external prune process can race with the live polling process and lose a record appended to
the old inode between the prune read and `os.replace`. Schedule pruning after at least one mirror run if the remote
fixed-path mirror should receive records before they age out locally. The prune rewrites only the trajectory JSONL
through the same temp-file + `os.replace` path described above; it never touches GitHub workflow state,
`ANALYTICS_LOG_PATH`, Postgres, or the analytics dashboard.

### Trajectory viewer (`orchestrator/apps/trajectory_dashboard.py`)

A deliberately **separate** developer Streamlit page from the analytics dashboard, available from a source checkout
with the optional `dashboard` group. Launch instructions are in the
[developer guide](../development.md#trajectory-viewer).
The two pages stay apart on purpose: the analytics dashboard reads the numeric usage /
cost rollup from Postgres, while the viewer reads the JSONL trajectory file **directly** — the trajectory bodies are
never in Postgres — so an operator can browse trajectories with nothing but the file on disk (no database, no sync).

**Read model (`orchestrator/observability/trajectory_viewer/`).** A pure, import-light, Streamlit-free reader (the
file-backed analogue of `observability/analytics/query/`). Its owners take the analytics settings holder as an
argument rather than resolving one themselves — the page hands down the one it resolves at call time, so a patch on
that holder intercepts every read the page makes. Together they read `TRAJECTORY_LOG_PATH`, parse each
`agent_trajectory`
record into a frozen `TrajectoryRun` (with a normalised `TimelineEntry` per step), and expose `read_trajectories`
(newest first by `ts`, file order as the tie-break), `filter_options`, `filter_runs` (repo / backend / agent-role /
stage / issue / free-text-search, each an optional keyword, every filter conjunctive and an empty multi-value meaning
"no constraint", plus an opt-in `exclude_fixtures`), and `summarize`. The owners behind `filter_options`,
`filter_runs`, and `summarize` name `TrajectoryRun` at import although none of them builds one: the functions
annotated with it are a published surface, and a name bound only for a type checker would make `get_type_hints`
raise for a caller reading them. Each run exposes a normalised `timeline` — the
leading `user_input` prompt, then the ordered `steps[]`, then the final `output`, as one ordered `TimelineEntry`
sequence that carries the run's own step entries between the two it builds for the brackets — so a run whose steps
are only `tool_call` / `tool_result` and one whose steps interleave
`assistant_message` / `user_message` text turns render the same way; `tool_calls` still counts only `tool_call` steps,
so neither the text turns nor an `unsupported_item` placeholder inflates the tally, and a codex plan or patch counts
once — as the single call its frames fold into — rather than once per frame. A step kind the timeline has no
badge for — `unsupported_item` today — falls back to rendering its own kind as the badge text, which is why a new
kind needs no viewer change. `is_fixture` flags the synthetic test-suite records an inherited file may
carry (the sentinel prompt `ignored`, a `sess-*` session id, or a `Skill`-only run), which
`filter_runs(exclude_fixtures=True)` drops. Each run names the process its record names as `invocation`, a
`RecordedInvocation` read through the one reader of that encoding (`analytics/invocation_identity.py`), the one the
analytics read of recent runs uses too: `None` for a record without one — every one an earlier build wrote — or one in
any other shape, never an identity guessed from its session id or round. Each run also exposes the record's usage: a
`run_usage` (`RunUsageView`) run
summary and a claude-only per-turn `turns` tuple (`TurnUsageView`), with convenience accessors `model` (first of
`run_usage.models`), `cost_evidence` (the run's own cost), `total_tokens`, and an O(1)
`usage_for_turn(idx)` lookup so a step's `TimelineEntry`, which carries the step's `turn` index, can find its
turn's usage while walking the timeline. Both usage views keep the raw counters beside the `cost_evidence` and
`token_evidence` the record states, read through the usage owner's `recorded_cost` and `recorded_tokens` — the same
readers every serialized usage record goes through — so the basis, the `rates_verified_on` dates, each basis's amount,
the completeness, and the cache overlap all survive the parse, and a record an earlier build wrote reads with an
`unknown` basis, completeness, and overlap: nothing is inferred from its `cost_source`, backend, or models, and nothing
reprices it against today's catalogue. A token counter is read with that owner's `is_count`, so one the line carries
no count for — absent, null, negative, or spelled as a string — is `None` rather than zero. `total_tokens` is the
non-overlapping total those readers define, `None` where the evidence cannot settle it (a nonzero cache count beside an
input of unknown overlap, or an observed counter with no count), never input plus every cache counter. The run's cost
is its own stored amount — a CLI-reported figure stays CLI-reported and is never replaced by its turns' estimates
summed — while each turn keeps its own API-estimate evidence. `summarize` folds the runs' costs
with `reduce_costs` into `total_cost` (each basis summed apart, the weakest completeness kept) and counts the runs
whose cost is `incomplete` (`incomplete_cost_runs`) or states no evidence (`unknown_cost_runs`), so an unpriced or
unattributed run leaves the total a subtotal rather than a priced zero. The sink writes `run_usage` on every record but
one marked `stream_refused`, whose run published no total, so any other whose summary is missing or not an object is a
hand-edited or damaged line; either parses with `run_usage=None`, its
cost reads as unknown, and it renders without the run-level usage row rather than failing, while its per-turn `turns`
still read as usual. The codex per-item accounting (`source_items` with its `source_item_counts`
and `source_items_truncated`) is deliberately **not** projected onto `TrajectoryRun`: the viewer renders what a run
*did*, while an id-by-id `item_N` coverage audit is a question for the JSONL file itself, so those three keys ride past
the read model untouched. So does `request_usage`: a record carrying it, whole or damaged, reads back exactly as the
same record without it, so no total, cost, turn, or step on the page is taken from a sample. The
`truncated` warning the run card draws speaks of dropped steps for the same reason — the accounting is drawn from the
budget before the steps, so a record that lost accounting rows lost its steps first. The same resilience contract the
rest of the codebase honours holds: a missing / disabled path, a line that is not JSON, a non-`agent_trajectory` record,
or a renamed field yields a smaller result, never an exception. A line that is not UTF-8, nests too deep, or holds an
integer past Python's digit limit still raises. A file that is there but cannot be read — anything raising an `OSError`
other than `FileNotFoundError`, an unreadable file or a directory in the knob's place — takes the same empty result with
a warning first, through the `orchestrator.trajectory_reader` logger. That name is spelled out literally in
`observability/trajectory_viewer/reading.py` rather than derived from the module path, so an operator's log filter keeps
selecting on it however far the module holding it moves. The records are
already redacted and truncated by the sink, so the viewer is a read-only window onto an already-sanitised file — it
adds no redaction of its own and must be scoped (filesystem permissions, who can reach the Streamlit port) with the same
care as the trajectory file itself.

**Page (`orchestrator/apps/trajectory_dashboard.py`).** Reuses the analytics dashboard's theme (CSS variables, fonts,
`fmt_*` formatters) so the two pages read as one family — the owners under `observability/trajectory_viewer/` name
`dashboard/tokens.py`, `dashboard/css.py`, and `dashboard/formatting.py` directly — and reuses `dashboard/filters.py`'s
`parse_issue_number` for the
issue filter, so `#123` and `123` mean the same thing on both pages. Streamlit is
imported lazily inside `main()`, alongside every owner the page composes, and the repo-root `sys.path` shim comes
from `orchestrator/apps/bootstrap.py` (`ensure_repo_root_on_path`). Importing that module (or the
polling tick) therefore never needs the `dashboard` group — `tests/apps/` guards the lazy-import and the
script-launch `sys.path` shape on the viewer's launch path. The layout is intentionally minimal-but-useful: a
sidebar of filters (plus a *Hide synthetic fixtures*
toggle that drives the reader's `exclude_fixtures`, off by default), a topbar + five-tile KPI strip (runs / issues /
repos / tool calls / cost), a foldable *Recorded runs*
overview table (capped at the 200 most recent, each row carrying the run's non-overlapping token total and its cost;
collapse the expander to focus on a single run), three cascading run pickers (repo → issue, highest number first →
the run's `detail_label` cohort — stage/role · backend · round · timestamp) that together still reach every match,
and a per-run detail card that lists the offered tools and triggered / available
skills — the triggered-skills row always renders, marked `none` when the record names none, so an empty list is
distinguishable from an omitted row, while the offered-tools and available-skills rows are dropped when empty — a
run-level usage / cost row (model(s), the non-overlapping token total, a chip for each counter the record observed,
turn count, the run's own cost with its basis, and the verification date of any estimate's rates — the codex surface
too), then walks the run's normalised `timeline` as one ordered sequence — the
redacted prompt, then the interleaved assistant / user text turns, tool calls / results, and any
`unsupported_item` placeholder (each rendered by its `kind`), then the final output (rendered as markdown; every
other entry is shown verbatim in a code block). For a claude
run, a compact per-turn usage strip (model · each counter the turn observed · the turn's own cost on its basis, the
rates' verification date on hover, with a *cache hit* chip when the turn read from cache) is drawn at each
assistant-turn boundary in the timeline whose turn the record holds usage for;
the copy states that the run cost is the amount the record stored, never
repriced, that a CLI-reported amount is not a verified bill and an API token estimate not a charge, that per-turn
figures are claude-only estimates that need not sum to the run total and never replace it, and that entries without
a strip (tool results, user turns) are turn inputs billed on the next turn; it also says when the token total is
unknown, and why, and that Codex's cached tokens are counted once inside its input. An observed counter the line
carries no count for is drawn as `unknown`, never as a zero. A turn no recorded
step names, such as a subagent's closing message known only from its hand-back, has no boundary to draw a strip at, so
only the run-level row's totals can reflect it. A record the read model parses with `run_usage=None` renders without the
run-level
row rather than failing, and any per-turn strips its `turns` carry are still drawn.
The fixtures `is_fixture` flags are tagged in the overview table and the run-level picker (the `[fixture]` prefix rides
the run option; and the detail card carries
a notice) so the operator can tell the inherited test-suite records from real runs even with the toggle off. When the
sink is off it renders the opt-in banner and stops; an empty file or an empty filter set renders an explanatory notice
rather than a blank page. That app file is the only launch path the viewer has. The page
owners beneath it take Streamlit in as an argument rather than importing it, so none of them puts the `dashboard`
group behind an import, and the one that reads the trajectory knob reads it off the analytics settings holder the app
hands down — a caller's world is bound for the page the same way it is for the read.

**How a cost reads on the page.** The cost tile, every table row, the run-level cost chip, and each turn strip spell a
cost through `observability/dashboard/cost_text.py`, the wording the workflow's terminal usage receipt shares and the
analytics dashboard's Cost details section names its sources by, so a basis reads alike everywhere and an amount here
never appears without it. The analytics dashboard itself shows each amount as its figure and a short status, and
explains those sources once, in its collapsed Cost details section:

| Cost the evidence states | Reads as |
| --- | --- |
| `cli-reported`, complete | `$0.83 (CLI-reported)` — what the CLI printed, never a verified bill |
| one provider's estimate, complete | `$0.40 (Anthropic API token estimate)`, `OpenAI …`, or `Gemini …` |
| several bases | `$1.23 (blended: CLI-reported $0.83 + Gemini API token estimate $0.40)` |
| an amount, `incomplete` | `$0.40 (Anthropic API token estimate, incomplete subtotal)` |
| an amount, `unknown` completeness | `$0.83 (basis unknown, completeness unknown)` for an earlier build's record |
| no amount | `unpriced` (`incomplete`), `cost unknown` (`unknown`), or `no usage` |

An AGY-only total therefore reads as a Gemini API token estimate — an API comparison basis, never an Antigravity
charge — and a mixed one as `blended` with each basis's amount beside it. The tile is labelled *Total cost* only where
the folded cost is complete (or states no amount at all); wherever a run's usage went unpriced or its cost states no
basis, it is labelled *Cost subtotal* and its foot names the basis and how many runs are `unpriced` or `without a cost
basis`. Run amounts are formatted to the cent and turn estimates to four decimals.
