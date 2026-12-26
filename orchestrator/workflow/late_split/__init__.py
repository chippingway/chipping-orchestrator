# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The late-split domain: one generation's frozen record and its telemetry.

Home of what a late generation IS, apart from anything that drives one. A
generation is the record an oversized committed candidate is adjudicated
under -- its identities, the commits frozen for it, what it measured, which
phase its reconciliation reached, the fingerprints it re-reads human content
against, the pull request it holds, the external resources it still owes the
remote, whether it was cancelled, and whether a restart is half-written. The
owners divide by what a reader is asking about it: the vocabularies, the frozen
record itself, and the lineage depth a pinned field reads back as (``models``),
the identities it is keyed by (``identity``), what its two external ledgers
read back as (``ledgers``), the pinned keys the group is spelled by
(``keys``), what each field and each ledger is written back as (``encoding``,
``ledger_encoding``), the round trip those compose into (``state``), the
vocabulary a restored spend is bounded by (``spends``), what a cycle's ending
leaves behind past the clear (``endings``), the one commit an accepted
candidate is let past the gate on, which deliberately outlives them
(``exemption``), what authorized that commit to become the one a workflow
rewrite replaced it with (``rewrites``), the terms an operator authorized an
oversized candidate to publish on, which outlive a clear on the same footing
(``overrides``), the terms a squash records before it destroys the evidence of
itself (``collapses``) and the commit the relabel behind a finished one is
still owed over (``handoffs``), the two-phase restart marker over them
(``restart``), what one event of its life may say (``events``), what a
generation has to prove before any of it may be recorded (``validation``), the
bounded record both observability sinks carry (``records``), and the dual
emission that writes them (``telemetry``).

What any typed value has to look like and what a hand-edited or older pinned
field reads back as are not this domain's own: those generic readers live in
the ``orchestrator.typed_values`` package (``pinned_formats``, ``pinned_text``,
and ``pinned_values``), at the bottom layer, where every layer reads them.

Callers import the owner they need, so this initializer binds nothing: the
state round-trip costs the GitHub pinned-state model and the telemetry costs
the analytics recorders, and neither should be charged to a caller that wants
the other.
"""
