# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Analytics query owners.

Destination for the read side of the operator's Postgres target: the typed
filters and connection inputs one request carries, the query families built
from them, and the read models a page renders.

The connection half is here already. ``connections`` owns what a read dials
with -- the lazily imported driver, the two connect factories, and the one
exception every driver failure is wrapped in; ``connection_cache`` owns the
persistent socket a thread reuses across many reads and the two events that
evict it; and ``execution`` owns one SELECT: whose connection it runs on and
whether that connection is closed afterwards.

So is what a read is asked for. ``requests`` owns the connection record every
public read runs on and the skeleton every read shares -- its empty answer
without dialing for an exclusion the read marks or a database not configured,
else its projection on that connection; ``filters`` owns the one hashable
selection every filtered read narrows by and the builder a predicate and its
bindings accumulate in together;
``predicates`` owns the `WHERE` clause that selection becomes against each of
the three tables it can be scanned on; and ``conditions`` owns the splice of a
table's own required condition into it, the finished-run condition the reads
narrowing to completed runs splice, plus the probe that decides whether an
event filter leaves a view-backed read any rows at all.

So is what a read answers with, one owner per result family:
``activity_models`` for the cells a volume is bucketed into by when it
happened, ``overview_models`` for what a page frames a whole window with,
``cost_models`` for the axes its spend is broken down along, ``run_models`` for
the run, issue, and traced-event rows plus the accessor behind the trace row's
public `result` name, and ``skill_models`` for the cells a skill's reach is
reported in with the share each derives.

So is one family of reads itself. ``raw_reads`` owns the five answered off the
events table row by row -- the values its filters offer, how far its data
reaches, the newest agent runs, one row per issue, and one issue's trace -- and
each names the projection owner beside it: ``filter_options``,
``agent_exits``, ``issue_summaries``, and ``issue_events`` each own one
family's SQL and the rows it is read back as.
Under them, ``query_rows`` names the columns of the widest SELECT lists so a
projection reads them by field rather than by index, and ``raw_values`` narrows
one column to what its result field declares -- a JSONB cell included, decoded
the same whether a driver adapted it or handed back its text -- plus the
cleared multiselect no row can match.

So is the second family. ``rollup_reads`` owns the seven answered off the
day-bucketed rollup instead -- what a window totalled, what the window before it
did, its daily series, and its stage, backend, repository, and throughput
breakdowns -- and again names one projection owner per read.
``summary_queries`` owns the single round-trip totals and both breakdowns come
back from and ``summary_results`` the ranking and defaulting they are read back
with; ``kpi_totals`` the trimmed scalar scan a delta is measured against;
``time_series`` the per-day-and-event cell a chart pivots; ``stage_breakdowns``
and ``backend_efficiency`` the two axes a run's spend and duration are compared
along; ``repo_breakdowns`` each repository's share of the window; and
``throughput_days`` the two terminal stages a day resolved or turned away.

So is the third. ``breakdown_reads`` owns the six whose grouping key that
rollup threw away: a review round, a cost source, and one run's own token split
are per-run facts the day bucket aggregated over, so those three scan the
agent-run view; an hour of day is what it rounded off, so the heatmap stays on
the events table; and why a run went unpriced and how many compactions it
observed ride in the `extras` blob only that table holds, so those two scan it
too. ``review_rounds`` owns the
bucketing a round is labelled by and the two roles each bucket is reported per,
``cost_coverage`` the sources a window's spend could be attributed to,
``unpriced_reasons`` the window's unpriced runs counted per model and reason,
``compaction_totals`` the window's runs counted by compaction coverage with the
compactions each class observed, and the one result it answers with,
``backend_tokens`` the per-day stack each backend contributes, and
``hourly_heatmaps`` the weekday-and-hour cell, with the offset that cell is
bucketed in bound rather than spliced.

So is the fourth. ``skill_reads`` owns the three answered from the `extras`
JSONB blob no table above the events one carries: how often a cohort reaches
for a skill at all, which of a repository's offered skills each cohort
triggered, and how many sessions that could have used one did.
``skill_trigger_rates`` owns the cohort denominator a quiet role still reports
against, ``skill_matrices`` the runs scan the observed cells are counted from
with the padding and the ranking over them, ``skill_provenance`` the catalog
scan that padding is drawn from, the narrower filtering that repository-level
scan takes, and the one offered level an unclassified load is filed at,
``skill_adoption`` the per-session ratio and the window diagnostics that ride
beside it without moving it, and ``skill_sessions`` which row belongs to which
logical session and how far back the evidence for one reaches. Beneath them,
``skill_values`` owns the coercion a JSONB name array is read through, the
cohort a row is filed under, and the ranking a matrix cell is sorted by.

So is the fifth. ``usefulness_reads`` owns the one read answered from the
observation records -- task snapshots, review batches and findings, finding
assessments, and their diagnostics -- and the runs they name: how useful the
developer judged each automated finding, and how much of that judgment was
collected. ``observation_scans`` owns its two scans: the observation records
the selection holds, read as current only at the observation version the read
was written against, and the `agent_exit` rows whose stored invocation one of
them names as its source, matched as JSONB and not bounded by the window.
``observation_rows`` owns which records make up a developer's answer, what a
record must name to be linked, and the reading each linked kind becomes;
``review_occurrences`` groups the batches and findings into one review per
repository, issue, and receipt digest, ``review_responses`` the scores and
diagnostics into one answer per responding process, and ``usefulness_links``
assembles them, with
the scores grouped by rubric version, what could not be linked, and each named
run folded once. ``review_models`` and ``usefulness_models`` are its two result
families: the linked records, and the rubric groups, gaps, and runs beside
them. Nothing in the workflow reads it, so no score decides anything.

Beneath the rollup and breakdown families, ``cache_shares`` owns the token
share a group's stated amount is allocated into cache, non-cache, and unsplit
bands by -- an allocation over the declared token totals, never a measured
cache charge -- once per set of column names the two scan targets spell it
with, and the bands those cells are read back as. ``row_cells`` owns the
reading a rollup's `day` cell passes through before it lands in a result field
-- alongside ``raw_values``, whose NULL-preserving coercions every family
projects through. ``cost_cohorts`` owns the reduction a cost display builds on:
the fragment that sums a cohort's stored evidence by basis and counts its runs
by completeness, once per scan target, the cohort those cells are read back
as, and the fold that regroups cohorts read apart -- with the same cells off
one run's own row, and the stated amount an issue ranking orders on and a
token-share split divides.
``token_totals`` owns the
fragment a token volume is summed by, each run's non-overlapping total once
and the runs whose total is unknown beside it.

Callers import the owner they need, so this initializer binds nothing, and the
connection stays under the owner that opens it -- a read model is a plain
dataclass, and importing one must not reach a database.
"""
