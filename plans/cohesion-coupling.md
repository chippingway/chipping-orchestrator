# Cohesion and coupling: what is left to do, and how to measure it

Re-read on 24 December 2026 against `main` at `0efe15e97`. This note merges two earlier ones, both kept in this
branch's history: the cohesion and coupling proposals (evidence from 21 October, commit "docs: propose module
cohesion and stage coupling improvements") and the project coherence metrics plan (26 October, commit "docs: plan
project coherence metrics and analytics integration"). Every proposal was checked against the current tree, and
every metric that git and the source can supply was run on the real history. What did not hold up is dropped in
section 4, with the reason, so that it is not proposed again.

This is a non-authoritative working note. The [contracts register](../docs/contracts.md) and the specifications
it links stay authoritative.

"The backlog" below is the refactoring backlog: `refactor.md` and the issue drafts in `refactor-issues/`, kept
untracked at the repository root. Entry numbers are that file's. Batch 1 is filed as #2626 to #2635.

## Result in short

- Seven of the eight cohesion proposals have either landed or are backlog entries. One small item is new
  (section 1).
- Two measurements are kept: exact counts of declared exceptions and boundary imports, and a co-change ranking
  for ordering the backlog. Both come from one read-only script (section 3).
- Import reach, change breadth, the research pilots and the whole analytics integration are dropped on what the
  pilot showed (sections 2 and 4).

## 1. The cohesion and coupling proposals

1. **One owner for execution facts.** `AgentResult` now keeps apart the facts the note asked for: `invoked`,
   `unfinished_steps`, `terminal_failure` (process exit code, status, error, quota), `invocation` and
   `unaccounted`. Still open: Claude's failure markers sit in `implementing/state.py` and `session_read.py`, and
   `agents/models.py` imports `observability.usage`. Those are entries 7, 53 and 61.
2. **Shared developer lifecycle out of `implementing`.** The untyped `dict[str, object]` options are gone, and
   the `(result, paused)` tuple the note objected to is entry 37. The move itself is entry 20, best after entry
   37 and #2634; entry 21 moves the read-only exit. Recovered work is the kept item below.
3. **Durable completion beside the durable launch.** Landed: `developer_completion` captures under C-01
   (`engine/completion_*`, 19 modules) and the run ledger's reservations.
4. **Publication policy above git.** Entries 10, 11, 18 and 19.
5. **Domain mutations inside the writer claim.** The section mostly restated C-05 and C-06 as they landed. Key
   and record ownership is entries 1, 15, 32, 33 and 34.
6. **Homes for the report, verification and rewrite families.** Entries 15, 16 and 17.
7. **Small, explicit stage policies.** Guidance with no deliverable of its own. The concrete parts are entries
   22, 23, 38 and 42.
8. **Measure through boundaries and failure journeys.** The import rules are entries 12, 13, 14 and 20, the
   fault hooks entry 70, the contract tests entry 72. Its success measure, less change propagation, is tested in
   section 2.

### Kept: one constructor for a result no process produced

Eight sites in seven workflow modules build an `AgentResult` by hand for a tick in which no process ran:
`implementing/spawn.py`, `unreported_recovery.py`, `late_rollback.py`, `late_candidate_recovery.py` (twice),
`documenting/run.py`, `validating/review_resume.py` and `engine/run_circuit.py`. The October note counted two.
Six of them publish committed work an earlier run left behind and repeat the same literal: exit code 0, no
timeout, empty streams, and a sentence the orchestrator wrote as the last message.

The note asked for a separate `RecoveredCandidate` type. The `invoked` flag has since taken that job: 14 modules
branch on it, among them the report contract (`engine/report_outcomes.py`) and the reviewer's verification
refusal. A second type would send a union through every disposition and add no safety, so it is dropped.

What remains is that each site sets the flag by hand. Seven set `invoked=False`. `_recovered_documenting_run` in
`documenting/run.py` leaves the default `True`. Whether that is deliberate was not established, and no test was
run.

Proposal: one constructor beside `AgentResult` for a result no process produced, used by all eight sites, with
documenting's case decided in the same change. Effort S. It belongs in the backlog as a new entry beside 42.

## 2. What the metrics showed on this repository

Run on 24 December with throwaway scripts: the standard library's `ast` over the source read as data, and
`git log`. Nothing was imported or executed. A change is the set of first-parent commits that share one `(#NNNN)`
suffix. Imports at any scope count, as module pairs.

### Import reach and propagation cost: dropped

The metrics plan's three October snapshots reproduce exactly. The series since then:

| Revision | Date | Modules | Import edges | Mean reach | p90 reach | Propagation cost |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `507cf50bd` | 26 October | 978 | 5,999 | 83.8 | 227 | 8.67% |
| `ed80cc812` | 11 December | 1,108 | 7,211 | 107.6 | 325 | 9.80% |
| `0efe15e97` | 24 December | 1,124 | 7,335 | 109.2 | 333 | 9.80% |

Reach is the number of other modules that can transitively import a module. It grew twice as fast as the module
count (30% against 15%), so the number does move. It is still the wrong measure for this refactoring:

- **Moves do not change it.** Entries 10, 12, 16, 18, 20 and 22 relocate modules and leave the edges in place.
- **It rewards hidden edges.** The 46 `import_module` calls in 22 modules are invisible to it. Entry 13 turns
  such string reaches into ordinary imports, and the number would rise for a change that makes the graph more
  honest.
- **One edge outweighs real work.** Of the 87 commits since 26 October that touch `orchestrator/`, 14 carry 59%
  of the movement in mean reach. The largest rise (5.9, `bad24d1b9`) is one import from `engine/run_reporting`
  to `analytics/trajectories/codex_launch`, which put seven Codex request-usage modules behind about 640
  dependents each. The largest fall (3.6) is #2541. Neither number says how wide the interface across the edge
  is, and that width is what a later change has to cross.

Propagation cost is the same sum divided by the module count squared, so it also falls when unrelated modules
are added.

### Change breadth: dropped

Feature and fix changes that touch production code:

| Month | Changes | Files per change, median | Lines added, median | Changes touching 10 or more files |
| --- | ---: | ---: | ---: | ---: |
| June | 91 | 2 | 100 | 2% |
| September | 133 | 7 | 491 | 38% |
| October | 149 | 9 | 419 | 46% |
| November | 20 | 13 | 837 | 60% |
| December | 18 | 11 | 366 | 56% |

Files per change rose fivefold, but so did lines per change, and the package went from 46 modules at the end of
June to 510 a month later and 1,124 now. The count measures bigger tasks and the layout's own history. Whether
the same task got broader cannot be read from it. The cohort controls the plan asks for (same scope, backend,
model, command spec and configuration) leave nothing to compare at about 20 such changes a month. Counting
packages instead of files has the same flaw, and the hand-kept map of ownership domains it needs goes with it.

### Co-change: kept, as a ranking only

Over the latest 300 changes with production code (14 September to 24 December):

- `workflow/engine` is in 182 of them (61%). As one domain it is too coarse to rank anything until entry 16
  gives its families packages.
- `git/base_sync` changed 42 times, and 26 of those also edit the engine's rewrite family (62%). From the other
  side, 26 of that family's 34 changes also edit `base_sync` (76%). This is entry 10's coupling, paid in about
  one production change in twelve.
- Stage changes that also edit `stages/implementing`, and those that edit the 20 runtime modules entry 20 would
  move (matched by today's file names, so older changes are undercounted):

| Stage | Changes | Also edit `implementing` | Also edit the runtime family |
| --- | ---: | ---: | ---: |
| conflicts | 21 | 81% | 62% |
| fixing | 32 | 69% | 47% |
| documenting | 32 | 59% | 41% |
| in_review | 24 | 46% | 33% |
| validating | 86 | 41% | 28% |
| decomposition | 66 | 41% | 24% |

- Question and discussion have seven changes each, too few to rank.
- Changes to fixing, in_review, conflicts and documenting also edit `stages/validating` in 81% to 88% of cases,
  more often than they edit `implementing`. The import graph says the opposite: 41 import edges from those four
  stages into validating against 72 into implementing. Co-change cannot tell a misplaced shared module from a
  feature that spans two stages by design; the import edges decide which it is.

What it is good for: ordering the backlog by how often a coupling is paid for, from history that already exists.
What it cannot do is prove that a move worked. A move renames the pair and the files still change together. Only
the entries that write a protocol once (32 to 38 and 43 to 46) should lower it, and with 20 to 90 changes per
stage in a window of 300, a before and after will take months to tell apart.

### Declared exceptions and boundary imports: kept

This is what is left of the plan's "competing mechanisms and unfinished transitions" once the registry is
removed (section 4). The counts are exact, cost nothing to recount, and each backlog entry names the one it
lowers. Baseline at `0efe15e97`:

| Count | Value | Lowered by entry |
| --- | ---: | --- |
| Modules with a waiver in `_CALL_TIME_HOPS` (`tests/repository/test_layering.py`) | 13 | 10 |
| `git` to `workflow` import edges, of which function-local only | 42, 32 | 10 |
| `import_module(` calls in the package, and the modules holding them | 46, 22 | 12, 13 |
| Import edges from the engine to a stage | 16 | 12, 13, 14 |
| Import edges from one stage to another | 218 | 18, 20, 21 |
| Of those, into `implementing` | 165 | 18, 20 |
| `agents` to `observability` import edges, and the reverse | 6, 4 | 53 |

The backlog's own six facts (modules at the member cap, single-importer modules, repeated pinned-key constants,
flat directory sizes, hand-kept inventories) are counts of the same kind and are already measured there.

## 3. What to do

1. Put the counts and the co-change ranking in one read-only script. It uses git and the standard library,
   builds on the import reader the layering tests already use (`every_import` in
   `tests/repository/import_test_support.py`) so that an import edge has one definition, and never imports an
   application module. It adds no dependency, event, database table or dashboard page, and it runs outside the
   polling tick.
2. Run it when a backlog batch is cut, and record the row in the backlog's State section beside that batch. Use
   the co-change ranking to order entries of equal effort.
3. When an entry lands, re-measure the number its Payoff line names (entry 20: validating's imports of
   `implementing` fall from 71 to about 30). If it did not move, say so in the same section.
4. Let the layering tests hold what was gained. `_CALL_TIME_HOPS` already fails on a waiver nothing uses, and
   entry 20 adds the stage-to-stage rule with the remaining edges declared. No new gate is needed.
5. Read effort and rework from the dashboard that exists: per-issue drill-down, review-round cohorts and the
   rework share. No new events.

A move is checked by the counts. Only a deduplication can be expected to lower co-change.

Two rules from the metrics plan stay. Show raw counts and never one score. No measurement gates a stage, mutates
pinned state or authorizes a change by itself
([C-12](../docs/contracts.md#c-12-observation-and-the-audit-recovery-exception)).

## 4. Dropped, and why

From the cohesion and coupling note:

- **A read-only `AgentResult`.** The tracked spawn stamps `invocation` and `unaccounted` on the result it
  returns (`engine/usage.py`). Freezing the record means rebuilding it through every wrapper and changes no
  behaviour.
- **A `RecoveredCandidate` type.** `invoked` covers it (section 1).
- **One attempt contract over the quota record and the docs launch record.** Each has its own recovery contract
  and tests, and the quota record is host state under C-01. Merging them is a format migration under C-03 with
  no failing case behind it.
- **The copy of the five open finalization limits.** The specification owns them
  (`docs/state-machine/delivery-stages.md`, **Open**), and the copy had already drifted: the double usage
  accounting it listed is now documented as counting nothing twice.
- **The proposed package names** (`workflow/execution/`, `workflow/developer/`, `workflow/publication/`). The
  backlog's cuts follow the measured import graph and supersede them.
- **The stage-policy guidance and the list of failure journeys.** Neither names a deliverable.

From the coherence metrics plan:

- **Import reach and propagation cost, change breadth, the ownership-domain map.** Section 2.
- **A registry of policy observations (M4).** The backlog is that reviewed register: evidence, state per batch,
  and a list of what was looked at and rejected. The plan itself warned against a second one.
- **Post-merge correction rate (M5).** It needs hand-confirmed links between a change and its correction. At
  about 20 feature and fix changes a month the result is a handful of cases, and no decision waits on it.
- **Repetition inside the workflow (M5) and delivery effort (M6).** The dashboard already shows review-round
  cohorts, the rework share and a per-issue drill-down. The cohort comparisons on top fail on sample size.
- **More attribution fields on run records.** Since October `agent_exit` names its process (#2567), review
  verdicts are recorded as batches with numbered findings (#2569), developers score each finding's usefulness
  (#2571) and task snapshots are recorded (#2538, #2563). Nothing kept here needs more.
- **Complexity concentration and redundancy (M7).** `.ast-metrics.yaml` caps a production file's aggregate
  cyclomatic complexity at 10, so the share of complexity above 10 is zero by construction. What the budgets
  displace is module count, which this measure cannot see and the backlog's second fact already counts.
- **Progress and retained behaviour across changes (M8).** It needs controlled task sequences and a suite run
  per step, and no decision is attached.
- **Review precision and recall (M9).** It needs a maintainer-adjudicated sample. #2571 records a cheaper
  signal.
- **The collector, `coherence.jsonl`, three event families and a dashboard section.** These are new persisted
  formats under C-03, plus the guards the plan needs so that existing KPIs keep their meaning. What is kept is a
  few dozen numbers per batch that a script computes in seconds.
- **Prospective validation and maintainer explanation sampling.** The plan concedes the sample cannot support a
  statistical claim.
- **The literature scan.** By the plan's own reading none of the cited work validates a coherence score. Two
  methods from it are used above, co-change mining ([Zimmermann et al.][zimmermann]) and dependency reach
  ([MacCormack et al.][maccormack]), and one rule: show the numerator and the denominator
  ([Larsen and Moghaddam][larsen]).

[zimmermann]: https://www.cs.kent.edu/~jmaletic/cs63902/Papers/Zimmermann04.pdf
[maccormack]: https://pubsonline.informs.org/doi/10.1287/mnsc.1060.0552
[larsen]: https://arxiv.org/html/2606.13298v1
