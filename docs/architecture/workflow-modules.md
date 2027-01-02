# Workflow modules

This page maps `orchestrator/workflow/`: the state and transition owners, the `auto_rebase/` owners that decide which
branches the base refresh may touch, start, license, and refuse the rebase of a published one, and account for, clear,
or park an interrupted one, the `dev_session/` owners of the developer session several stages share, the `engine/`
owners one tick is composed of, the `late_split/` domain the late size gate is defined by, and the stage subpackages
the label dispatch routes into. It is split out of
[`../architecture.md#top-level-layout`](../architecture.md#top-level-layout), which keeps the top-level map and the
naming rules that hold for the tree as a whole. The packages this one decides with are in
[`platform-modules.md`](platform-modules.md).

Each entry below names the responsibility its module owns in a line or two, and this page is the authoritative
inventory of these modules. What a stage does per label is in [`../state-machine.md`](../state-machine.md); what the
agent it spawns is prompted with and allowed to write is in [`../workflow.md`](../workflow.md). A module's own
docstring says what it owns and keeps what is local to it — the invariants and crash windows no page records — and
links the section that carries a protocol it takes part in rather than restating it.

## Enforced boundaries

Each rule below names the check that holds it. The last is a convention the tree keeps rather than one a test can
see, and is called out as such.

- **Callers name the state and tick owners directly.** `workflow/state.py` defines the label vocabulary,
  `label_reading.py` resolves its canonical labels, `transitions.py` declares the graph, and `transition_guard.py`
  guards writes. The public `workflow.tick` shim resolves `workflow.engine.tick.tick` inside the call. Both take a
  client, a repository spec, and an optional `scheduler` alone: the scheduler is the only concurrency a tick has, and a
  call without one runs its issues one at a time. The initializer re-exports labels and guards but imports no engine or
  stage, so `github/` and `git/` can import the vocabulary without loading the engine or pointing back into their own
  initialization. `tests/workflow/test_imports.py` probes the import paths in a clean interpreter, and
  `tests/repository/test_layering.py` holds the direction under them.
- **The stage handlers are resolved at call time.** `engine/stage_targets.py` pairs each label with the module
  its handler lives on and imports it when it dispatches, for the stage `engine/pickup.py` starts an issue on
  too: the stage tree imports `engine/`, so a module-scope bind would point that edge back at itself.
  `tests/workflow/engine/test_dispatch.py` pins that the handler is read off its owner per call rather than
  bound at import, and `tests/workflow/stages/test_imports.py` that every labelled target lands on a stage
  package here, which module and handler each label gets, that pickup reads the implementing handler off that same
  owner, and that the cleanup sweep's target resolves and is no label's. The implementing and validating stages' pinned
  keys (`stages/implementing/state.py`, `stages/validating/state.py`) and the code-publication receipt's reader and
  soundness check (`late_publication_state.py`, `late_receipt_damage.py`) import no engine module, so they close no
  such edge, and the engine owners that read them import them at module scope.
- **No stage reaches the dispatch guards.** `dispatch_guards.py`, `dispatch_anchor.py`, `dispatch_closure.py`,
  `run_limit_dispatch.py`, `cleanup_observation.py`, and `contended_closes.py` run only under the dispatcher, so they
  import the stage owners they call at module scope and read each member off its module when they call it.
  `tests/workflow/test_imports.py` reads every import statement under `stages/` and `dev_session/`, whose owners the
  stages import, and fails on one naming any of the six, or an `engine/` or `auto_rebase/` owner whose own imports lead
  to one.
- **The engine's owners import one way.** No module under `engine/` or `auto_rebase/` reaches itself back through the
  owners of the two packages its import statements name, whether the statement sits at module scope or inside a
  function: a helper whose call closes a ring moves to the owner the call ends on. `tests/workflow/test_imports.py`
  reads every import statement in the two packages' modules and fails on a cycle; an owner loaded by name through
  `importlib`, and a ring closed through a module of another workflow package, are outside what it reads.
- **The shared developer session names no stage.** No module under `dev_session/` imports a stage package, at any scope,
  so every stage may import it. What it needs of the size gate's two parks that only their own roads may answer, the
  park reasons and the two reservations, is on `dev_session/reserved_replies.py`. The gate names both reasons from
  there and asks the measurement reservation too; the authorization command it reads off the thread itself.
  `tests/workflow/dev_session/test_imports.py` reads every import statement in the package. What it loads through the
  engine is outside that check: some engine owners import a stage's pinned keys at module scope.
- **The stage packages import one way, along listed edges.** `_STAGE_EDGES` in `tests/workflow/stages/test_imports.py`
  is the whole list of which stage package imports which, and no stage reaches itself back along it. That test reads
  every import statement in every stage package, at any scope, and fails on an edge the list leaves out, on a listed
  edge no import is left along, and on a ring. What several stages need sits below them: the developer session on
  `dev_session/`, the retirement of a counted conflict round's handed claim on `auto_rebase/handed_claim.py`, beside
  its one key, and the wording of a failed verify run on `engine/verify_failure_notices.py`. That owner names no stage,
  and neither does `engine/rewrite_finish_notices.py`, which words a landed rewrite's failed verification through it;
  `tests/workflow/test_imports.py` holds the two to that.
- **A stage reads what an attempt left without the route.** The stages name an attempt's keys and park reasons off
  `auto_rebase/state.py` and the handed claim off `auto_rebase/handed_claim.py`.
  `tests/workflow/auto_rebase/test_imports.py` reads which `auto_rebase/` owners the stages and `dev_session/` name off
  their source, and holds a fresh import of each to loading no engine or stage module and none of the owners an attempt
  is started, licensed, refused, and parked through, and `state.py` to the label vocabulary alone.
- **Operator log channels, spelled literally.** The engine, `dev_session/`, `late_split/`, and stage owners report on
  `orchestrator.workflow`, `workflow/transition_guard.py` on `orchestrator.state_machine`, and
  `engine/base_refresh.py` and the `auto_rebase/` owners on `orchestrator.base_sync`, the channel of every git
  base-sync owner a refresh route runs through — save a refused pinned record, which the refresh says on
  `engine/record_admission.py`'s line as dispatch does. A module moved between packages does not take its channel
  with it — `tests/workflow/test_imports.py` walks the package and checks every owner that declares a logger.
- **Nothing sits flat beside the package.** The retired spellings — `orchestrator.state_machine`,
  `orchestrator.workflow_drift`, `orchestrator.workflow_messages`, and the export and dependency manifests — resolve
  to nothing: `tests/repository/test_package_layout.py` holds the package root to an exact inventory, and its
  repo-wide naming rule keeps the `workflow_` family from returning one level down.
- **A module several stages import sits below them (convention).** A stage package keeps what is its own. A module
  several stages import belongs in a package below the stages, as the developer session does in `dev_session/`. It may
  stay in a stage package only where its importers reach it along the edges listed above — fixing's quiet window
  imports `_comment_created_at` from `in_review/watermarks.py` — so a stage that would need a new edge moves the module
  down instead of listing one. Wherever it sits, each borrower names the module that defines it. The edges are checked;
  that a shared module moves down, and that nobody copies it, is not: a second copy would drift from the owner and from
  the tests aimed at it.

## The map

`auto_rebase/`, `dev_session/`, `engine/`, `late_split/`, and every stage package publish nothing, so naming one costs
no owner behind it. Each stage package is listed with the labels its handlers answer for: eight own one label each, and
`decomposition/` owns four — `run.py` for `workflow:decomposing`, `blocked.py` for both `workflow:ready` and
`workflow:blocked` (the `workflow:ready` handler reading the claimed record and handing it to `ready.py`), and
`umbrella.py` for `workflow:umbrella`. That is twelve of the dispatch table's thirteen targets; the thirteenth is the
unlabeled entry, which `engine/pickup.py` answers rather than a stage package.

```
workflow/                   publishes labels, transition guards, and the lazy per-repo tick entry point
  state.py                  the exact `WorkflowLabel` / `ControlLabel` strings and the `workflow:` namespace boundary;
                            `stage_name` gives the bare stage tag the event sinks and sessions record
  label_reading.py          canonical-only label lookup, the first canonical label as an issue's state, strict coercion
                            that refuses obsolete bare names, and the current workflow labels a write replaces
  transitions.py            the forward spine and declared interrupt sources, and the stage sets publication and
                            the rewrite evidence read
  transition_guard.py       the same-label allowance and off/warn/enforce write guard, with strict rejection details and
                            the literal `orchestrator.state_machine` channel operators filter on
  auto_rebase/              which branches the base refresh may touch, and one attempt at rebasing a published branch:
                            its gates and anchor, its records, checkpoints, and guarded reset, the conflict handoff
                            and refusals ahead of its push, the evidence an
                            exemption's transfer onto the replay is granted on, with the permit a recovery asks over it
                            and how far an interrupted one got, what an interrupted attempt's record vouches for, and
                            the clear or the park its recovery takes short of a landing
    refresh_selection.py    which discovered directories name an issue, whether that issue reads at all, and the order
                            the refusals that end a sync before any rewrite are asked in
    frozen.py               which records and parks hold a checkout still; when each does, and what ends it, is under
                            "Base refresh" in `docs/state-machine/labels-and-state.md`
    eligibility.py          the label, park, open-PR, and dirty-path gates one PR sync clears, the clear or park an
                            anchor under a label the refresh does not drive takes, and whether a park a stage left
                            still owes a standing anchor its recovery
    startup.py              the pre-rebase HEAD guard, and the anchor, the attempt's terms, and the base tip the rebase
                            will replay onto, persisted before git runs
    attempts.py             the replay checkpoint, the announcement mark's presence checks, and the whole-record clear
                            that ends an auto-rebase attempt
    attempt_records.py      validate interrupted replay terms and head as absent, declared, recorded, or damaged, and
                            read the base tip the replay was made onto (`_recorded_onto`)
    checkpoints.py          an attempt's checkpoints over the reading its tick last confirmed (`_lands_the_checkpoint`),
                            and the same records asked of the comment read afresh (`_still_owns_the_attempt`)
    persistence.py          the parks and the reset-and-park tail, which drops the whole attempt and the debt it
                            abandons only once the reset has actually landed
    conflicts.py            the counter, notice, event, and relabel that hand a genuinely conflicted rebase to its stage
    handed_claim.py         the head a counted conflict round hands to `validating` (`conflict_handed_sha`), and the
                            write the conflict and validating stages both retire it with
    guards.py               the no-op completion and the unreadable-HEAD, dirty-tree, and failed-push refusals the
                            engine's publication ends an attempt with
    transfer_values.py      the bounded transfer handoff vocabulary and the settled-phase reading of a permission
    transfer_evidence.py    rebase contribution and publication evidence over the remote-frozen base; recovery requires
                            the pending attempt to vouch for its actual checkout before reconstructing a grant
    transfer_attempts.py    agreement between the authorization's lease, pending publication, and adjudicated pair
    transfer_publication.py
                            whole debt and receipt proofs for recovered publication and rollback
    transfers.py            classify the exact attempt's missing, unrecorded, outstanding, settled, or unvouched
                            handoff, and require a published rotation to agree with the issue's current exemption
    transfer_permits.py     freeze the current publication entry and ask its transfer permit ahead of the engine's retry
                            of a recovered replay or the leased no-op that receipts a landed one
    recovery.py             an interrupted attempt's context as it is resumed: the refresh's own, marked as recovering,
                            with the attempt record read off the comment and the reply that brought it back
    snapshot.py             where an interrupted attempt's checkout and remote stand, with the divergence counts between
                            them, the abort an unreadable fetch or remote head takes, and the two clears -- an
                            ineligible label's and an unmoved head's
    recovery_push.py        the candidate an interrupted attempt left, read in its own terms for the engine's retry and
                            its landed road, and the reason a landing that left the verdict behind may not be finished
    landed_recovery.py      why a head the pull request already carries may not be finished; reasons only: nothing here
                            parks, pushes, announces, or routes
    terminal_handoff.py     the end of an attempt whose PR merged or closed: the attempt and its debt dropped and its
                            permission settled or dropped, in one write landed as the attempt's checkpoint
    replay_cleanup.py       the clear-or-park decision for an ineligible label or a checkout back on the anchor
    replay_evidence.py      pure readings tying the checkout and recorded publication to this attempt, including the
                            grant-vouched window before a replay head was recorded and the finish's own relabel
    replay_refusals.py      the ordered preflight before a replay retry: foreign publication, announcement, rollback,
                            unvouched transfer, and unclaimed checkout. Every refusal stays ahead of publication
    outcomes.py             ordinary recovery's unknown-comparison, diverged, dirty, and failed-push parks
    replay_transfer_parks.py
                            permit and transfer refusals: reset an unlicensed replay through the guarded rollback, or
                            retain a push that landed without the verdict's rotation for human reconciliation
    replay_checkout_parks.py
                            guarded rollback for unrecorded work, an out-of-band remote rollback, an announced
                            publication the remote lost, or an undone rebase whose abandoned bookkeeping must be retired
    replay_publication_parks.py
                            keep the checkout and pinned evidence when the issue's publication or label changed, or when
                            the anchor carries none of its attempt's terms (`_park_termless_recovery`)
    recovery_notices.py     how a recovery's park notices name the commits they are about
    recovery_holds.py       what no recovery road reaches: the reset and park over a checkout whose base lag cannot be
                            counted, and the dispatch hold -- whether a standing anchor keeps a stage handler back
    models.py               the one context an attempt is threaded through in, and the frozen snapshots and decisions
    state.py                the pinned-state keys, park reasons, and refresh detour labels
  dev_session/              the developer session every stage that launches a developer shares: how the pinned
                            conversation is read, resumed, rotated, and retired, the checkout and the frozen replies a
                            resume is handed, the run each attempt goes through, and the parks a run that published
                            nothing takes. It imports no stage package
    session.py              the command pin every developer launch takes, the four session retirements, the plan of the
                            session a resume opens with, the post-run persistence, and the fresh-spawn prompt
    session_read.py         the locked session read (`dev_agent` and `dev_session_id` only), the pinned conversation id
                            read, the result a recovered worktree stands in for, and the stale / overflow / quota
                            classifiers
    session_retirement.py
                            the record of a developer conversation retired as failed (`dev_session_retirement`): the
                            retirement that records it, the pin a fresh spawn's id goes through, and its guarded commit
    quota_retirement.py     the trigger that record is retired by live: an exhausted account quota on a developer
                            attempt's normalized failure record
    quota_record.py         the host record beside the issue's writer claim: armed before an Antigravity launch, settled
                            by its return, and resolved to the conversation a quota stop retires
    resume.py               the two resume entry points: the generic one every stage owning a dev session hands one
                            typed request, and the human-reply one handed its caller's frozen batch
    resume_batch.py         the frozen reply batch every `implementing` and `validating` awaiting-human resume reads,
                            cut from one whole-thread fetch, and its settlement after the run
    parked_replies.py       the one cut of a parked thread's fresh replies the batch above and the command roads share,
                            less a bare `/orchestrator add-agent-runs`
    reserved_replies.py     which replies only the size gate's authorization or measurement park may consume, with the
                            two park reasons: what the batch above leaves alone and the gate's own roads answer
    resume_request.py       the typed request one resume is handed, frozen before a run is built: the issue, the pinned
                            state, the text, and its options as named fields
    fresh_retry.py          checkpoints the failed session's removal and any replacement a handed request owes
    execution.py            one resume, the command its plan locked pinned to `dev_agent` before its first attempt, its
                            poisoned-session retry, and what each attempt is allowed to persist
    developer_run.py        the coordinated developer run every attempt goes through, its bounded AGY command-recovery
                            coordinator, and the identity an attempt is charged under (`_DevLaunch`)
    worktree.py             the checkout a resume runs in -- its branch resolved first, a standing checkout proven the
                            issue's own, restored when reaped -- and the read-only admission of it (`_admitted_resume`)
    completion_roads.py     what a report-producing implementing road freezes before its launch, the prompt it hands
                            each attempt (`asked`), and the capture an attempt on it earns
    captured_report.py      the run's own pending capture handed to the report delivery or withdrawn ahead of a park,
                            and the commit a capture is about (`captured_source`, `pending_source`)
    drift_road.py           what a requirements-drift resume freezes before its launch, on whichever stage it runs: the
                            `requirements_drift` road over one frozen reading (`DriftReading`)
    captured_rereads.py     the admission a recovery owner has read again immediately before its capture is handed to
                            the delivery or withdrawn beside a park (`rereads`)
    park_correlation.py     the bounded payload the two parks below report beside their reason: the caller's route, the
                            session and exit status off the result, and the pinned counters
    checkout_parks.py       dirty and unreadable checkout refusals, operator messages, and staged park events
    parks.py                classify session limits, unfinished commands, transient provider failures, real questions,
                            and silent exits; retryable failures keep their reason and streak, a question clears both
    models.py               the plan one resume runs on (`_DevResumePlan`), frozen before its first attempt
    state.py                the pinned-state keys, park reasons, and CLI marker tuples the owners here share, and the
                            label a developer report is recorded under where its road names no other
  engine/                   what every stage is driven by
    agent_diagnostics.py    what a park comment and a WARNING say about a run that left no usable message: its stderr,
                            exit code, and the provider's own words for a quota or usage-limit stop
    comments.py             the orchestrator marker, bound from the GitHub trust owner, the bounded id ledger shared
                            by issue and pull-request comment posts, and whether a notice is already said under its
                            marker (`said_under`)
    delivery_receipts.py    the receipt a notice posted once carries: its minting, the well-formedness a recorded one
                            is held to, and the comments of ours on a thread reading that carry it
    verification_comments.py
                            one verification artifact published onto a pull request and recorded in the ledger above
    prompt_inputs.py        immutable issue text, comment values and authors, and a developer attempt's prompt,
                            requirements revision, and the change request it delivers, if any (`findings`)
    prompt_context.py       `IssueRequirements` (the issue and comments frozen for rendering and hashing), conversation
                            excerpts, the issue-context preamble (body, thread, bounded tracked-repository context)
                            the implement, respawn, documentation, review, question, discussion, decompose, and late
                            adjudication prompts open on, and the read for recorded prompt deliveries
    delivery_fields.py      the names a prompt's delivery is spelled in: the four input surfaces, input statuses,
                            refusal reasons, and the pinned watermark fields a settlement writes, two of them named
                            from `typed_values/pinned_keys.py`
    delivery_records.py     the record of the inputs a developer prompt's settlement is decided on, each under its own
                            surface and status (`PromptDeliverySnapshot`, `IssuePromptDelivery`), and the `apply_bounds`
                            excerpt bound
    prompt_delivery.py      the classification of the raw inputs a caller hands it, the delivery snapshot built over
                            them, and `human_replies`, the same classification asked as a list question
    delivery_settlement.py  the conservative settlement of a delivery record: `consumed_pairs` derives the forward
                            watermark updates a record earns and `settle` writes the same pairs into pinned state
    thread_delivery.py      the stretch of the issue thread developer prompts were handed (`delivered_after_comment_id`,
                            `delivered_through_comment_id`), kept apart from the reply boundary a park waits above
    community.py            the sweep of open pull requests this orchestrator never opened, each earning one
                            `workflow:community_contribution` label and one HITL ping
    completion_verdicts.py  the reviewer's `VERDICT:` line and the documentation run's `DOCS: NO_CHANGE` marker
    review_verification_models.py
                            the reviewer verification vocabulary: the `VERIFICATION: RUN` / `VERIFICATION: END` block,
                            the `VERIFICATION: REUSED` line, the two accepted outcomes, and the closed refusals
    review_verification.py  the strict reader of the reviewer's verification declaration
    review_findings.py      a reviewer's findings as a human is shown them: the body above its `VERDICT:` line with the
                            verification protocol lines and the output of each passing check dropped
    review_findings_entries.py
                            the failure entries a reviewer writes in its findings, each read for its name, its error,
                            and its `Reproduce:` code block (`FailureEntry`), and shown with what it leaves out said
    review_findings_failures.py
                            the lead above each check `review_findings` shows failing, in the labels of the reviewer's
                            failure entries, naming each failure pytest's short summary reports
    review_findings_fences.py
                            where the code of a reviewer's findings -- fences and indented code -- is read to open and
                            end, and, by more of Markdown's rules, where a developer reply's fences do
    markdown_html_blocks.py
                            raw HTML block boundaries used by the Markdown fence reader
    markdown_paragraphs.py  what a developer reply's text lines make of the paragraph above, for the same reader: a
                            Setext heading's underline and a GFM table's delimiter row
    markdown_quoted_fences.py
                            the code and raw HTML a developer reply's block quotes hold, for the same reader
    review_findings_pytest.py
                            the sections pytest's output holds, read once per check's output (`PytestOutput`), and the
                            section of its own run each summary line takes
    review_findings_pytest_runs.py
                            the walk over pytest's output (`Walk`) settling where each of its lines stands and where
                            each run closes
    review_findings_pytest_regions.py
                            where one line of pytest's output stands (`Where`): its region, whether in what pytest
                            captured, the run it stands in, and the exception the failure above it shows
    review_findings_pytest_shapes.py
                            the shapes of pytest's lines the section and run readers share -- a title, rule, or heading
                            opening a section, the statistics closing a run -- and what a traceback says (`exception`)
    review_findings_summary.py
                            a line of pytest's short summary, read for the failure it reports (`SummaryLine`): its
                            outcome, node ID or path, and message
    stage_targets.py        exact label-to-handler and cleanup targets, with stage imports deferred to the call; also
                            the stage owners a report measurement replays and captured-completion recovery hands to
    poll_models.py          poll-time closure evidence and family/fanout/cleanup partitions, preserving deferred issues
                            absent from enumeration and the blocked/umbrella family capacity exemption
    run_limit_dispatch.py   hold exhausted work, replay its owed notice, and admit grants or terminal cleanup; an
                            implementing plan PR does not prove that implementation work ended
    dispatch_guards.py      pinned-state admission, restart before cancellation, publication reconciliation, and
                            operator controls, with the holds and reconciliations answered ahead of the stage handler
    dispatch_anchor.py      the hold a standing auto-rebase anchor puts on a dispatch, asked behind a captured completion
                            and the replay's handoff to a live adjudication
    poll_reading.py         classify labels and hard-skip controls while admitting observed-close cleanup; drop open
                            blocked/umbrella dependency walks on the ticks `DEPENDENCY_POLL_EVERY_N_TICKS` skips
    dispatch_closure.py     persist poll and refetch closes and retain them across ordinary processing
    cleanup_observation.py  keep a close through cleanup exceptions and unsettled endings; settle only after the
                            defining stage proves it complete
    dispatch_partition.py   combine fresh poll results and still-owed closes, record every closed reading's receipt
                            before submission, and include deferred issues that enumeration did not yield
    issue_processing.py     the issue writer claim every dispatch seam takes; apply controls, select cleanup or guarded
                            stage dispatch, hold publication through the handler, and record timed evaluation analytics
    record_admission.py     the admission every reading a dispatch acts on past its gate is held to, the one local line
                            a refusal is said in (`refuses`), the close owners' included, and `admitted_state`,
                            `written`, `strictly_written`, `teardown_admitted`
    dispatch_workers.py     take the writer claim at each worker entry, then refetch on the worker's own client,
                            keeping ordinary and cleanup observation scopes
    scheduled_dispatch.py   drain the family bucket under active tracking, enforce capacity rules, and submit fanout
                            with claims released after execution or refusal
    dispatch.py             drive the sequential poll's closure classification under the issue's writer claim, or submit
                            its partition to the scheduler
    observation_state.py    the process-local close, receipt, scan, retirement, publication, deferred-settlement, and
                            restart registries behind one lock
    observations.py         latch, scope, read, enumerate, and settle observed closes
    contended_closes.py     what a poll refused an issue's writer claim keeps of the close it read -- its own fresh
                            latch and nothing on GitHub
    observation_receipts.py
                            generation-scoped exclusive receipt-post claims, landed memos, and owed thread scans
    retiring_cycles.py      the held cycle id across a retirement write and its final barrier, and `restarting()`, which
                            holds every close read before this process's own restart write ended off the fresh cycle
    publication_holds.py    counted holds taken when a worker is admitted and nested around handler execution; only the
                            final release settles a deferred close
    content_hash.py         the user-content hash and its filters (pinned records, orchestrator output, bots, untrusted
                            authors, three whole-comment operator commands), `recorded_revision`, and `unbaselined`
    drift.py                baseline persistence and comparison, and the dev resume a requirements edit earns
    drift_delivery.py       the prompt a requirements edit is answered with and the record of what it quoted, frozen
                            together off ONE read
    guards.py               what a finished agent run may leave behind: the never-invoked, shutdown-interruption, and
                            freshly-read pause refusals, the awaiting-human park, and the shared park vocabulary
    owed_events.py          the events this process files behind a durable word that they may be out -- a landed
                            rewrite's `base_rebased` record -- owed until filed
    park_watermarks.py      the bounded answer to how far a park ending an agent run may record the thread read --
                            through the comments our id ledger names -- the `bounded_parks` scope that asks it, and
                            the refusal a bare `/orchestrator continue` earns on a park waiting for real guidance
    messages.py             an agent's `ACK:` acknowledgement, the blockquote form for agent output, the capped path
                            list notices and prompts name, and the human commands `/orchestrator continue` and, syntax
                            alone, `/orchestrator authorize-oversized`
    pinned_commit_models.py
                            the vocabulary of a guarded pinned-state commit: capture, refusals, statuses, and outcome
    pinned_commit.py        the guarded commit itself: a candidate derived over a fresh reading of the captured comment
                            rather than written from the caller's state (`prepare`, `commit`, `reread`, `takes_in`)
    pinned_adoption.py      a caller's state taking over what a commit landed or a fresh reading showed, as a copy:
                            the whole reading (`adopts`) or some of its fields (`lays_back`)
    report_commits.py       the developer report's guarded commits: `ReportWrite` declares one, `ReportCommit` lands it
    report_outcome_models.py
                            the developer report vocabulary: the `REPORT: READY` / `REPORT: END` and `REPORT: VERIFIED`
                            spellings, the two successful outcomes, the closed refusals, and `PublicReport`
    developer_reply.py      reads the original developer reply by line, retaining report markers, the public text and
                            the original attachment spans; owns the v1 task-snapshot and finding-assessments headers
    report_markers.py       the report outcome a reply's own text closes with -- the READY / END pair or the VERIFIED
                            line -- and the marker spellings the developer reply framing shares
    task_snapshots.py       returns the public developer result to its stage and hands supplied attachment spans, by
                            kind, to their recorders for an identified, completed invocation
    report_outcomes.py      `DeveloperResult`, the public reply and its report outcome carried into disposition,
                            whether a run finished on an outcome or reached for the contract at all, and the refusals
                            of a run that never completed (`INCOMPLETE_RUNS`)
    report_fences.py        which lines of an agent's message a code fence may enclose, erring towards fenced, and
                            `definite_fences`, the closed fences that pass its stricter checks
    report_prose.py         what of a description is left as prose once what may be code is taken out, for the closing
                            keywords GitHub does not act on inside code
    report_link_fields.py   what of a text a link, an image or a definition reads and shows nothing of
    report_code_spans.py    the inline code spans of a text, POSSIBLE and CERTAIN
    report_html_literals.py
                            what HTML shows literally or hides -- `<pre>`, `<code>` and their kind, and what renders as
                            nothing -- and the tag reader (`TagEnds`)
    report_redelivery.py    whether a run that moved no head is ANSWERING a report this issue owes rather than asking a
                            question
    report_records.py       the four additive pinned records one developer report goes through -- the DELIVERED report,
                            the PENDING transaction, the CURRENT report, and the HANDOFF receipt -- and `HandedRun`,
                            what a caller tells the recording about the run
    report_record_values.py
                            what each recorded transaction field may be -- receipt, slug, branch, report text -- the
                            widths two of them are bounded by, and `RecordRefusal`: a report quoting a receipt marker,
                            one past `MAX_REPORT_TEXT`, or any other invalid record
    report_consumed_values.py
                            the bookkeeping a recovered record may write, per key and per shape: the delivery watermarks
                            and requirements baseline a completion advances, and the round and bookmark fields it closes
    report_record_keys.py   the wire keys every report record, the rewrite debt included, is written under, each spelled
                            once and constants only, and read from here by the evidence and final-docs records for the
                            members they write alike
    record_round_trips.py   `round_trips`, whether a record written reads back as itself, which writers of report,
                            evidence, final-docs and rewrite-debt records ask; it returns the written object and the
                            decoder's answer
    report_record_fields.py
                            the groups more than one report record shares, read and written one way: the subject and the
                            location, the routing and the mode's own half, and the transaction's whole pinned object
    report_record_reading.py
                            what one recorded object reads back as, or why it reads back as nothing, for both
                            outstanding records, each read once into either the record or its `RecordRefusal`
    report_record_room.py   which measurement of the pinned comment refused a report record, and by how much
                            (`CommentOverflow`), and the worlds the later writes beside it make (`with_later_writes`)
    report_record_state.py  the pending record's round trip, with presence asked apart from meaning, its write refused
                            rather than truncated, and the whole settling write's payload with the fit test over it
    report_delivery_state.py
                            the delivered report's round trip, its acceptance (`stage_delivered_report`), and the write
                            that BINDS one -- the delivery dropped and the transaction recorded together or not at all
    report_minting.py       the record one finished run's report outcome earns: its outcome, the revision minted one
                            past every recorded report that reads, and the requirements revision the run was handed
    report_delivery.py      the report one finished run earns, recorded before any code it hands over is pushed; the
                            `report_undeliverable` park over a report this build cannot record or a completed run that
                            handed over no usable one; and whether the issue still owes a report (`owes_a_report`)
    completion_routes.py    the report-producing roads a developer completion may be captured on, each with the labels
                            its report records under, and whether one return qualifies
    completion_records.py   the immutable capture of one returned run (`developer_completion`): PENDING with its
                            invocation and frozen handoff, and the HANDED_OFF and RETIRED stages that keep no report
    completion_values.py    what each member of a capture may be: bounded single lines, recorded numbers, a frozen
                            handoff of at most twenty named digests, and a report the report records' reading takes
    completion_spelling.py  the flat wire object each stage is spelled as, and the strict whole reading of one
    completion_frozen.py    a road's handoff frozen as one digest per pinned record its launch was decided on, which of
                            those records a later reading spells otherwise, the thread stretch a road delivered, and the
                            head a frozen code-publication receipt names (`published_over`)
    completion_frozen_reads.py
                            whether a record a fix round's or a drift resume's road froze still reads, by its name, so a
                            move of one is told from its damage
    completion_state.py     the state's view of its capture, a claim asked apart from a reading: whether a handed-off
                            capture is still owed to its report (`source_owed`), what holds a delivery's binding
                            (`binding_hold`), and whether a capture nothing has decided stands (`unresolved`)
    completion_commits.py   what every write over a capture is bound to -- the caller's comment read afresh and
                            admitted, and the invocation -- and the four answers it comes to
    completion_handoff.py   the transfer of a pending capture into the delivery, the capture rewritten HANDED_OFF in the
                            commit that records its report; and what a capture is admitted on (`admits_the_capture`)
    completion_checkpoint.py
                            the capture of one eligible return, landed owning its own field alone and decided on it, the
                            cycle and the delivered and pending reports; its read-back; and its retirement
    completion_recovery_models.py
                            the five answers a reading of a pending capture gives -- applicable, invalid, uncertain,
                            damaged, waiting -- and the immutable `AdmittedCompletion` an applicable one is handed on as
    completion_admission.py
                            what a pending capture is owed, each reading asked in turn and nothing written to GitHub:
                            its read-back, the issue fetched again, the road it reported on, the requirements, and the
                            sources behind them
    completion_effect.py    what a decision's effect stands on, read again behind the issue's last fetch before it: for
                            a handoff the issue, checkout, and pull request, for a retirement the reading that proved it
    completion_closes.py    the closes a pending capture's recovery reads, for a road whose owner a close of its issue
                            ends (`CLOSE_OWNERS`), each handed to that owner in place of what was decided
    completion_evidence.py  what an invalidation is decided on: the whole reading its proof was taken over
                            (`DecidedOn`), so a field moved, restored, or added since refuses it
    completion_prerequisites.py
                            what a pending capture's road still has to stand on: its pull request, the rewritten-head
                            debt, the live adjudication a late revision answers, and the records its handoff froze
    completion_sources.py   whether the branch the live resolver names, the issue's own checkout and the commit it
                            stands on, and the recorded pull request are still the ones a pending capture reported on
    completion_recovery.py  the dispatch guard that decides a pending capture ahead of every stage handler: handed to
                            its road's owner (`ROUTE_OWNERS`), retired as stale, or held
    report_refusal_notices.py
                            what a human and the log are told about a delivery that refusal held: one notice per
                            refusal, each with its own recovery
    handoff_fields.py       the one spelling both settled handoffs, a report's and an evidence transaction's, are
                            written and read through, with what differs between them in each family's `HandoffSpelling`
                            row
    report_settlement_state.py
                            the current report and the handoff receipt, written in the one durable write that drops the
                            pending record, each refused rather than stored when its own reader would not hand it back
    report_locations.py     which places on a pull request this issue's reports claim, asked of all three records; what
                            a description has to say; and which publication the SETTLED pair is about
    report_evidence_models.py
                            the four answers a reading gives: PROVED, which alone licenses a publication; HOLD for one
                            nobody could take; DEFER for everything structural; ENDED for a pull request that is over
    report_evidence.py      the affirmative evidence a completion needs, composed in one order behind the pull-request
                            reading the caller takes; `refuses_for_good`, whether an owed transaction can ever settle
    report_checkout_evidence.py
                            the checkout half: on this host, clean by a reading that HAPPENED rather than by an empty
                            path list, and standing on the commit the report is about
    report_remote_evidence.py
                            the remote half: the recorded branch fetched, and one divergence reading deciding unpushed
                            commits, a remote that moved on, and a tip that is not the commit the report is about
    report_publication_evidence.py
                            the pull-request half: ONE pull request read by the number the record froze, still open, on
                            the recorded branch, with a head in this repository and STANDING on the recorded commit
    report_replay_guards.py
                            whether a record and the settlement beside it are about one thing, and whether the two
                            settled records agree with each other
    report_publishing.py    the two ways a proved transaction finishes -- a receipt-scoped post, its comment entered in
                            the ledger, and a re-read of a trusted location that still hashes to the revision
                            verified -- and the settlement of either
    report_settling.py      the one guarded commit a finished transaction settles in: the current report and the
                            handoff, the pending record's drop, and the bookkeeping, fixing MARK, debt, and park it owns
    report_settled_reading.py
                            a SETTLED report read again where it settled, posting nothing, and held to the road the
                            record says settled it; `carried_text` returns the text as well
    report_binding.py       what a publication does with the report its run delivered once the push has landed: bound to
                            its pull request, branch and commit in one write BEFORE anything is posted, then published
    report_transaction.py   the reconciliation the dispatcher runs ahead of every handler: it settles what it can prove,
                            holds what nobody could read, and parks on a record it may not act on
    report_rewrite_debt.py  the report debt a rewrite of the pull request's head leaves, as one additive record, `null`
                            once dropped as paid; and whether the settled report pays the debt
    report_rewrite_room.py  whether the debt owner refused a rewrite for nothing but the pinned comment's room -- the
                            one refusal a writer holds on rather than handing the head on
    report_squash_lineage.py
                            the proof that a settled report's approved commit is the one this orchestrator's approval
                            squash rewrote into the head a rewrite debt replaced; it writes nothing
    report_docs_lineage.py  the proof that a settled report's approved commit is the one a final docs pass documented
                            into the head a rewrite debt replaced; which proof a refresh stands on (`refresh_verdict`);
                            and the claim a published docs commit leaves (`documented_rewrite`)
    rewrite_finish.py       the one finish of a landed automatic PR base rewrite, whichever road reached it: report
                            debt, evidence, announcement, relabel to `workflow:validating`, and the attempt's retirement
    rewrite_finish_models.py
                            the finish's input -- the typed landing, the issue, its pinned state and label, and the road
                            (`FinishRoad`) -- and what it came to (`FinishOutcome`)
    rewrite_finish_debt.py  the debt a landed rewrite leaves, staged only where the announcement write it rides and the
                            comment as it stands have room (`fits`); and the park notice of a debt with no room
    rewrite_finish_evidence.py
                            the finish's evidence step for a head it routes: asks the policy and lands what the decision
                            requires in one guarded commit before the announcement
    rewrite_finish_captured.py
                            the helpers for a transaction an earlier finish of the landing recorded for its head and
                            never routed: read, proved again, held to the last word, or abandoned
    rewrite_finish_settlement.py
                            the landed head's evidence resolved before the finish announces it (`resolves`), and the
                            publication and settlement of the transaction the evidence step recorded (`settles`)
    rewrite_finish_failures.py
                            the notice a landed head's failed verification is owed, kept on the pinned comment
                            (`auto_base_rebase_failed_verification`) until the retirement clears it, and its publication
    rewrite_finish_notices.py
                            the pull-request notice a finish announces with, said once per landed head (`announces`),
                            and the notice of a configured verification the landed head failed
    rewrite_finish_events.py
                            the `base_rebased` event a finish files behind its notice, and the method it names: once per
                            landed head, recorded on the attempt (`pending_auto_base_rebase_announced_event`)
    rewrite_finish_writes.py
                            the guarded commits the finish writes through: checkpoint, evidence write, retirement, debt
                            park, abandonment (`ABANDONMENT`), and the `base_rebased` event's record (`ANNOUNCED_EVENT`)
    rewrite_evidence.py     the evidence policy for a landed rewrite's head, writing nothing: a carry-forward, a fresh
                            `VERIFY_COMMANDS` run, or the reviewer, and whether the current evidence is invalidated
    rewrite_evidence_proof.py
                            the readings a landed head's evidence route is held to: the binding proved again
                            (`proves_again`), its base tip (`standing_refusal`), and the last word (`last_word`)
    rewrite_evidence_models.py
                            the policy's decision (`RewriteEvidence`) and route (`RewriteEvidenceRoute`: fresh, carried,
                            reviewer, failed, or moved); `stages` retires invalidated current evidence into history
    pickup.py               an unlabeled issue's first tick: the author allowlist, the `DECOMPOSE` route's table entry,
                            and the greeting / hash / label / state order its one start publishes in
    prompt_notes.py         shared empty-context placeholders, execution instructions, the commit-subject and developer
                            report contracts, session-limit continuation notes, and the finding-assessments request
    prompts.py              implementation, documentation, fixing, conflict-resolution, fresh-session, and
                            report-refresh prompt builders
    review_prompts.py       the fresh reviewer's prompt and the handover it is built over -- the implementing backend,
                            the resolved subject, and the verification evidence proved current for it
    review_evidence_prompts.py
                            what a reviewer is told about verification: the handed evidence (`HandedEvidence`), the
                            configured `VERIFY_COMMANDS`, the declaration, and each failure's entry in the findings
    review_subjects.py      what one review is of -- pull request, head, requirements, and report -- recorded as
                            `review_subject`, `review_returned_subject`, and `review_approved_subject`
    review_report_refusals.py
                            why the settled report, or the subject naming it, may be handed to no reviewer, off the
                            pinned records alone: a damaged pair, a stale report, or a thread past what was due
    review_verdict_records.py
                            the returned verdict (`review_returned_verdict`) and the evidence claim it or an approval
                            rests on (`review_approved_evidence`): their members, each read whole or not at all
    verification_records.py
                            the verification-evidence records and their pinned keys -- pending, current, history,
                            handoff, and the revision floor -- and the receipt spelling
    verification_record_keys.py
                            the wire keys the evidence records add to the ones they share with the report records, each
                            spelled once and constants only
    verification_record_fields.py
                            the pinned object a binding and a pending transaction are written as, a carry's
                            `copied_from` receipt included
    verification_settled_fields.py
                            the pinned object current evidence is written as, the evidence handoff's row of the shared
                            handoff spelling (`HANDOFF`), and the members every current and history record share
                            (`record_members`)
    verification_history_fields.py
                            the pinned object one history entry is written as: the whole binding of a retired record
                            and why it was retired
    verification_record_state.py
                            the pending transaction's round trip: presence and reading, minting, and recording
    verification_settlement_state.py
                            current evidence, its bounded history, and the handoff: read fail-closed, settled as one
                            composed write, and retired into history
    verification_local_runs.py
                            what one local `VERIFY_COMMANDS` run is worth as evidence: only a run `is_reusable` vouches
                            for, bound with exactly the commands that ran
    verify_failure_notices.py
                            what a local `VERIFY_COMMANDS` run that did not pass says to the operator and the `verify_*`
                            park reason it is filed under, worded once for the approval gate, the docs pass's park over
                            its own commit, and a landed rewrite's failure notice
    verification_world.py   the branch and object half of the evidence proof: a checkout on this host, the branch held
                            to the target head, and both commits carrying the one tree the run recorded (`tree_of`)
    verification_subject.py
                            the subject half: the pinned pull request, no report owed, the bound review subject equal to
                            the applicable record (`applicable_subject`), the settled report, and the requirements
    verification_proof.py   the whole proof, the publication ahead of the rest, in the report transaction's
                            verdict vocabulary (`binding_verdict`, `recorded_verdict`, `current_evidence_verdict`)
    verification_current.py
                            whether the current record is still what the pull request carries, whether the latest
                            revision spent is unknown or past a given one (`outranked`), and whether a carry
                            (`carry_answers`) and the evidence it copied (`copied_source_verdict`) still hold
    final_docs_keys.py      the wire keys the final-documentation completion adds, each spelled once and constants only
    final_docs_records.py   the final-documentation completion (`docs_final_provenance`), recorded apart from the
                            approval it followed, with `final_target`, `entry_target`, and `answers_for`
    final_docs_claims.py    the evidence the approval's own claim names, as a completion relies on it (`claim_refusal`,
                            `claimed_artifact_refusal`)
    final_docs_proof.py     the proof of that completion, each link apart and nothing written: the approval, the
                            evidence its claim names, the verification, and the lineage
    verification_carries.py
                            a refused carry -- a transaction carrying a run onto a head it did not run on -- put to
                            abandonment with the approval it was recorded for, in one guarded commit (`ABANDONS`)
    verification_carry_forward.py
                            the carry-forward decision, exposed only when the tested commit's and the target head's full
                            trees are the tested tree and the configured context is the recorded one
    verification_publishing.py
                            posting a proved transaction's artifact, scoped by its receipt, with the settlement's
                            guarded commit prepared before the post
    verification_settling.py
                            the settlement of a landed post: the whole proof taken again over fresh readings, then one
                            guarded commit (`SETTLES`)
    verification_live_work.py
                            whether an issue is live work evidence may settle for -- not closed, not `done` or
                            `rejected`, not held by a hard-skip control label, and wearing a workflow label
    verification_unguarded.py
                            the readings of a transaction no guarded commit holds, taken right before the post and right
                            before the settlement's commit (`unguarded_refusal`)
    verification_durable.py
                            the evidence domain's adapter over the guarded commit: the comment read afresh, the capture
                            (`guarded`), a retirement's commit (`lands`), and the refusal vocabulary (`refusal_of`)
    verification_transaction.py
                            the evidence reconciliation the dispatcher runs directly behind the report transaction:
                            holds, drops, abandons, or publishes and settles a recorded transaction, and never parks
    conversation_prompts.py
                            question, discussion, PR-feedback follow-up, and developer human-reply resume prompts
    decomposition_prompts.py
                            the decomposition prompt and reply contract (`_MANIFEST_CONTRACT`), a rejected manifest's
                            correction prompt, and the notes or `split_rationale` carried into implementation
    park_notice_values.py   the spec a park owing its thread a notice declares (`ParkSpec`: reason, notice key, event,
                            label, boundedness, message and stage readers, phases), `NoticeReading`, and the
                            unreadable-thread sentinel
    park_notices.py         the notice protocol the run-limit and retry-cap parks share over their spec: whether the
                            park stands, bot-authored reconciliation and its watermark repair, delivery, and the held
                            replay
    retry_values.py         daily-retry decisions, notice phases, pinned keys, and the bounded continuation and
                            fixed-window constants
    retry_ledger.py         daily slot consumption, window expiry, and the remaining granted attempt; a standing
                            retry-cap park refuses even when time or configuration would otherwise reopen the budget
    retry_park_state.py     the durable retry-cap park, its recorded stage, and the exact notice still owed to the
                            thread, declared to the shared protocol as the unbounded `RETRY_CAP_PARK`; settling the
                            sentence grants no launch
    retry_budget.py         the shared charge-or-park form, persist-before-post ordering, stage-entry notice replay, and
                            the one bounded continuation
    retry_hold.py           the hold a standing retry-cap park takes: the owed notice asked before the thread is read,
                            then the trusted command, the grant, and the refusal recorded, on each stage's answers;
                            the guard a stage wraps its own thread read in, holding the park when that read fails
    run_budget_models.py    the four budget-event phases, refusal vocabulary, and the logical launch identity
                            used to correlate a charge
    run_budget_fields.py    the complete ledger payload, explicit unlimited remainder, reservation id combining a
                            bounded fingerprint and used count, and guarded stage lookup for an extension
    run_budget.py           budget events its callers emit behind the write each describes, an extension whether or not
                            that write is known to have landed; audit and analytics writes are guarded
                            independently so either may fail without costing the other or the tick
    run_charge_state.py     the issue and caller-state context of a launch charge, its fresh pinned reads and guarded
                            durable writes, and the launch owed once (`OwedLaunch`)
    run_circuit.py          the ordered reserved and started writes before the sole process invocation; each durable
                            step emits its budget event, and exhaustion parks on the same reading
    run_grant.py            the one command that answers the spent-ledger park below: a trusted `/orchestrator
                            add-agent-runs N`, which writes an allowance of exactly `used + N`
    run_grant_request.py    what a `/orchestrator add-agent-runs N` comment has to say before the owner above acts on
                            it: a whole line of its own with a positive count no larger than `MAX_RUNS_PER_COMMAND`
    run_ledger_models.py    immutable allowance, used-count, and reservation snapshots; the reserved/started vocabulary
                            and predicates for unlimited, spent, and reusable launch charges
    run_ledger_values.py    the pinned ledger field names and validated readings
    run_ledger.py           ledger snapshots and the reserve/start mutations; PROJECTED_KEYS retains the
                            allowance and count across state projection
    run_limit_values.py     the lifetime-limit notice record, the audit phases, the pinned park fields, and
                            `DisplacedPark`, the park a run-limit park goes up in front of
    run_limit_state.py      the standing lifetime-limit park and its owed sentence, declared to the shared protocol as
                            the bounded `RUN_LIMIT_PARK`, and the park it stands in front of, recorded and put back
                            (`_restore_displaced`)
    run_limit.py            persist a supplied exhaustion reading before its budget event and the notice the shared
                            protocol reconciles and delivers
    terminal_reading.py     one guarded linked-PR reading for both endings, retaining failed reads and deferring a
                            merged publication to its merge path when recovering a human-closed issue
    terminal_context.py     the issue, publication, pinned state, and stage one ending is attributed to, with its
                            recorded PR number and conflict-round semantics
    terminal_effects.py     terminal stamps, labels, usage verdicts, pinned writes, events, issue closure, and branch
                            cleanup in their defined order
    terminals.py            select merged, rejected, and human-closed endings from their fresh readings; failed reads
                            leave the decision for a later tick, and the merged-PR path precedes closed-issue rejection
    tick.py                 one repo's polling pass and the order it drives: base refresh, community-contribution sweep,
                            skill-catalog emission, and scheduler handoff or, called directly, the sequential loop
    base_refresh.py         the per-tick base refresh: the fetch of `<remote>/<base>`, the worktree walk under the
                            issue's writer claim, and the route to the `pre_pr` rebase or the base-rewrite coordinator
    base_rewrite.py         the base-rewrite coordinator for a PR-having worktree: the order the `auto_rebase/` gates
                            and startup, the publication, and an anchor's recovery are asked in, writing nothing itself
    rewrite_publication.py  the ordinary publication of a clean rebase, from the candidate the git owner reads to the
                            shared finish, through the size gate and the leased push (`CandidatePush`)
    rewrite_recovery.py     the recovery an interrupted attempt is owed: the decision the coordinator takes ahead of any
                            rebase, the fetch and remote comparison, and every road off that comparison
    rewrite_retry.py        the retry of a replay the crash kept off the pull request, from the candidate
                            `auto_rebase/recovery_push` reads in the attempt's own terms to the shared finish
    rewrite_landed.py       the recovery of a push an interrupted tick already landed, with nothing pushed again or
                            measured: the landing proved or observed, then handed to the finish's recovery road
    rewrite_landing_moved.py
                            the recovery's helpers for the evidence transaction a finish of the attempt captured
                            (`abandons_off_the_landing`, `abandons_unproved`, `abandons_over_the_reset`)
    rewrite_landing_records.py
                            what the evidence records say a finish already did for the head it published (`saw_land`,
                            `resolved`, `out_of_step`), and whose a pending transaction is (`captured`)
    rewrite_takeover.py     the handoff of an unpublished replay the size gate handed to an adjudication, from the
                            attempt to the live late generation (`takes_over`), proved off the pinned record alone
    rewrite_takeover_parks.py
                            the parks on either side of that handoff, by owner -- the attempt's, the late domain's,
                            everybody else's -- and the hold on a taken-over adjudication (`holds_the_adjudication`)
    rewrite_replies.py      which replies to an auto-rebase attempt's park are the attempt's: a bare retry phrase or
                            `/orchestrator continue` is the retry the park asked for, anything more is guidance
    locked_session.py       the agent session a role's conversation is locked to (`LockedSession`), read off the role's
                            own pinned keys (`SessionPins`) with its configured agent as the fallback; the developer,
                            decomposer, question, discussion, and late adjudication reads all go through it
    run_requests.py         agent invocation requests, stable logical-round fingerprints, launch identities, the review
                            round and retry count a developer launch is made under, and optional runner arguments
    run_reporting.py        agent-exit audit and analytics records, configured-model fallback, the launch a tracked
                            spawn hands its exit, and triggered-skill emissions
    issue_usage.py          cumulative per-issue usage totals and their terminal receipt: the cost evidence, the
                            non-overlapping token total, and an earlier build's totals (`EarlierUsage`)
    usage_counters.py       the usage totals as the accounting checkpoint holds them, and the per-total transformations
                            over a fresh reading
    invocations.py          the identity of each actual agent process (`agents.models.AgentInvocation`), minted over the
                            durable reading its charge was started on
    usage_receipts.py       the bounded `issue_usage_receipts` ledger of invocations the usage counters cover: recent
                            ordinal and nonce pairs above a floor, read strictly
    usage_checkpoint.py     account one invoked run's usage once: its increment and receipt in one guarded commit owning
                            only the usage totals and the ledger; the counters' one writer
    usage.py                the tracked agent invocation: charge the issue budget, call the runner, record its exit and
                            skills, account its usage through the checkpoint, and return the result to the stage
  late_split/               the late size gate's own domain: what one generation IS, apart from anything that drives one
    phases.py               durable phase vocabulary and the in-flight, settled-split, and pre-transaction boundaries
    models.py               verdict and failure vocabularies, the frozen generation's measurement, bounded lineage,
                            ordered child register, and lifecycle, and the lineage depth a pinned field reads back as
                            (`as_depth`)
    obligations.py          resource kinds, states, and entries, with frozen resource and consumer ledgers; keyed
                            updates are idempotent, and opaque ledgers refuse updates that a write would discard
    publication.py          frozen publication context with validated entry and a fail-closed completeness predicate,
                            with the auto-rebase replay a generation took over beside it as provenance (`replayed_as`)
    identity.py             the monotonic cycle and generation identities, the child depth the bound still allows, the
                            two local content fingerprints, and the bounded name-free print of a ledger entry
    ledgers.py              what the two external ledgers read back as, the verbatim copy anything else is preserved
                            through, and the all-or-nothing reading of the ordered child register
    keys.py                 the `late_*` pinned keys one GENERATION owns, spelled once, as the tuple a clear is defined
                            as dropping exactly
    encoding.py             what each of those fields is spelled as on the way out: the wire string a vocabulary member
                            is recorded under and the empty value every field is dropped at
    ledger_encoding.py      what the two external ledgers are written back as, the verbatim copy outranking the typed
                            view wherever the reader could not type the whole of one
    state.py                the round trip over the generation's own group -- the fail-closed read, the write, and the
                            clear -- and the all-or-nothing read and write of the hold's route bookkeeping
    spends.py               the vocabulary that bounds a restored spend: every field a route may close, paired with what
                            that field may be set TO
    endings.py              what a cycle's ending leaves behind past the write that clears it: the cycle a retirement
                            dropped, and the two-phase terminal record beside it
    ancestry.py             frozen inherited ancestry, snapshot transforms, child and release receipt markers, and the
                            body reader that recovers a child's claimed lineage when its pinned write was lost
    lineage.py              durable inherited fields, fail-closed snapshot reads, and parent corroboration; keys and
                            write omission rules preserve ancestry after the child's own generation is retired
    entitlement.py          what a late record proves its own split made, the snapshot a replacement child could be
                            pointed at, and whether a proved split entitling nothing is settled or refuses a replacement
    provenance.py           the read-only decision of which late lineage an ordinary decomposition's children inherit --
                            none, the root and depth already charged, or a refusal where the depth is unproven
    exemption_reading.py    exact-commit exemption reads, their key groups, and whole semantic identities
    exemption.py            exemption and semantic-identity writes outside the generation's lifetime; moving the exempt
                            commit drops its old identity, and writing the same commit retains the identity it earned
    rewrite_values.py       persisted rewrite kinds, phases, and proof vocabulary, frozen authorization values, and the
                            valid kind/stage pairs; automatic rebases use the state graph's base-refresh stage set
    rewrite_fields.py       rewrite keys and wire shapes, bounded field reads, and validated encodings; the phase
                            chooses whether the accepted or rewritten commit binds the group to the exemption
    rewrite_reading.py      rewrite claims, whole authorizations, outstanding permissions, and pending reporting proofs;
                            unreadable claims cannot be replaced as though no authorization were recorded
    rewrites.py             rewrite grants before a push and publication rotation after one, staged for the caller's
                            settlement write
    overrides.py            the one oversized candidate an OPERATOR authorized to publish as it stands, bound to the
                            exact candidate SHA a human read; read whole or not at all
    collapses.py            the three terms a squash says it is about to replace, written before the reset that destroys
                            them: the head being replaced, the base it is rewritten over, and how many commits go in
    handoffs.py             the commit the relabel behind a finished collapse is still owed over,
                            `late_collapse_handoff_sha`: what the write that ends the claim leaves in its place
    restart.py              the two-phase restart marker: the closed pair of labels it may apply, the cycle it mints,
                            the whole-marker check, and the fresh cycle it projects
    events.py               the eight families, the per-family schema an event is refused against, and the closed
                            vocabulary a verdict category is chosen from
    validation.py           what a generation has to prove before a record of it may be written: the required identity
                            and the format of every field a sink would carry
    records.py              the bounded payload both sinks carry and the fields a duplicate record is deduplicated on
    telemetry.py            the dual audit / analytics emission, the refusal turned into a logged non-emission, and the
                            guard on each half that keeps a sink from reaching workflow
  stages/
    conflicts/              `workflow:resolving_conflict`
      handler.py            the order one tick asks its questions in: the missing-`pr_number` park, the terminal arcs,
                            and the rebase road behind them
      routing.py            the one reading every road runs behind -- the worktree restored, the branch fetched, the
                            checkout compared to it -- and everything that reading can report that is not a rebase
      guards.py             the worktree restore and the two probes that license a force-publish over a stale PR head
      divergence.py         admission over a stale PR head this issue recorded, a recorded replay, or a body edit's
                            recorded publication, and the recovered push through the size gate under the original lease
      recovery_guards.py    recovery parks for an unreadable candidate, unpinned remote tip, or dirty/unreadable
                            checkout, and the refusal of a recovered push no report would describe
      rebase.py             the branch and base fetches, the pre-rebase head every exit leases its push against, the
                            fork point, the rebase, its `merge_attempt` event, and the three-way disposition
      publication.py        the unproven-tree and unreadable-head parks, the no-op flip, the rebased-head push, and the
                            hand-off of real conflicts to the dev
      evidence.py           live and recovered rewrite evidence -- the replayed input pair and the new fork point -- and
                            the proof that a diverged branch is the publication a body edit's resume recorded
      resume_records.py     the publication a body edit's resume owes -- the head its push is leased against, the commit
                            it sends, and the pull request -- staged with the report it returned
      replay_records.py     two-step replay persistence, before rebase and before publication; whole-commit reads and
                            the original publication identity keep a record of another push from proving this one
      resume.py             the three dev-resume entry points, the shared run, and the `/orchestrator continue`
                            classification
      captured_drift.py     the recovery of either drift run's held capture, finished with no developer run
      resume_reports.py     the developer report a body edit's resume returns, carried into the report transaction, and
                            the same road for the reply to a park that left a report owed
      outcomes.py           the interrupt / timeout / mid-rebase parks read before HEAD, a stop an account quota caused
                            taken as the session limit instead, and the push a completed resolution earns
      parks.py              park notices, durable reasons, and the predicate that preserves a human question through
                            transient refusals
      transitions.py        held-round receipt reads and writes, exact-head recovery, round increments, and handoff to
                            validation
      handoff.py            the move a counted round owes `validating` -- the count written with the head it hands on,
                            then the relabel -- and the proof that a checkout stands on a recorded commit
      report_debt.py        the report debt a head this stage rewrote is owed, read off the code-publication receipt the
                            push left
      models.py             frozen conflict context, checkout and resume results, live replay pairs, and recorded replay
                            values handed between the stage's owners
      state.py              the transient park reasons, the settled pair one held round is named by, and the
                            `conflict_replay_*` and `conflict_resume_*` groups a rebase and a body edit's resume write
    decomposition/          `workflow:decomposing`, `workflow:ready`, `workflow:blocked`, and `workflow:umbrella`
      run.py                one `decomposing` tick: the drift / recovery / kill-switch order before the agent, the
                            pause, dirty-worktree, and interruption checks after it, and the worktree's teardown
      retry_cap.py          the standing spent-budget park an initial decomposition meets: the stage-entry replay and
                            the replies, session retirement, and write its `retry_hold` hold answers with
      handoff.py            the two ways this label hands an issue to implementation -- the kill switch and a candidate
                            the size gate settled
      session.py            the locked decomposer session: the spec read, the fresh spawn that pins it, the human-reply
                            resume on the pinned command and session, and the retirement
      replies.py            the one read of the thread a `decomposing` tick decides on: what a park had already read,
                            and the replies past its boundary
      drift.py              what a body edit resets on an issue already wearing this label: the manifest markers
                            wiped in one step and the session retired, the wipe the `ready` and umbrella reroutes take
      manifest.py           the fenced-block envelope rules both modes are held to, the JSON decode, and the parse entry
                            point the stage routes on
      child_validation.py   child text and dependency shapes, every malformed field refused before graph traversal
      validation.py         bounded nonempty child envelopes, optional boolean umbrella flags, and graph acyclicity
                            after child validation, asked through the one `_split_manifest_error`
      outcomes.py           the live-pause and timeout settlement, the read-only park, and the manifest dispositions:
                            the unparsed park, the `single` finalize, and the `split` hand-off
      correction_records.py
                            the one manifest correction an initial decomposition may be allowed, as
                            `decomposer_correction` spells it: its source and the pending, exhausted, and retired stages
      correction_room.py    the room that attempt needs on its comment, and the longest stretch of a park's notice the
                            comment can hold (`notice_held`)
      correction_standing.py
                            what one reading grants that attempt -- eligible, or started, stale, unproved, crowded,
                            resolved, displaced, or damaged -- and the `run_charge_state.OwedLaunch` of its one launch
      correction_commits.py
                            what a write over the attempt is bound to and comes to: the landed, standing, unconfirmed,
                            and refused answers with what the comment says of the attempt
      correction_checkpoint.py
                            the attempt's arming, read-back, exhaustion, and retirement, one attempt at a time
      correction_source.py  the gate on which rejected answer earns that attempt, and the launch it buys: that session
                            resumed under the pinned command's backend and arguments in the issue's read-only checkout
      correction_road.py    the attempt asked for at the rejection: the run's disposition so far written whole, the
                            attempt armed behind that write, and the launch
      correction_budget.py  the daily retry that launch pays, the slot staged with the lifetime charge (`pays`), and the
                            retry-cap park taken where the budget is spent
      correction_live.py    the issue read afresh around that launch and its answer: held, moved, disowned by a close or
                            a relabel, unread, or standing
      correction_settlement.py
                            what the correction's answer may come to: the parks it reaches (`parks`), a usable answer
                            acted on, the retirement of a moved attempt, and a held park notice dropped (`discards`)
      correction_notices.py
                            the hidden receipt every park over an attempt ends on, the notice held on the record before
                            it is posted, and the park written (`recorded`) or owed by a later tick (`parks_once`)
      correction_reconcile.py
                            what a later tick owes an attempt -- the park it is owed (`recovers_park`), then a launch, a
                            retirement, or an exhaustion -- and the run the tick then makes (`run_for_the_tick`)
      replacement_lineage.py
                            the late lineage an ordinary split seeds its children with, its
                            `replacement_lineage_unproved` park, and the `SeedRepair` made of each recorded child
      split_receipts.py     the hidden receipt every ordinary split child's body carries, its reader, and the recovery's
                            adoption of the one child a crash can leave unrecorded
      split_seeds.py        the lineage a body's last whole receipt says its split owed (`owed_by`), the dispatcher's
                            hold on a child whose seed is not what that receipt owes, and the seed a restart keeps
      child_claims.py       the writer claim a parent's handler takes on a child before acting on it, the admitted
                            reading under it (`admitted_child`, `admitted_children`), and the seed write (`write_seed`)
      child_baseline.py     the drift baseline a split's child is seeded with: `user_content_hash` over the title and
                            body its create answered (`at_creation`), and the rule that records it once (`seed`)
      child_creation.py     ordinary child creation, the parent's record of each child, and pinned-state seeding
      split.py              decide the children's lineage, persist the dependency graph, create the planned children,
                            and publish the summary and parent label before activating children without dependencies
      split_summary.py      the summary an ordinary split finalizes its parent with, and the `blocked` or `umbrella`
                            label the manifest asked the parent to wait under
      recovery.py           what a tick that died mid-split -- or a split that met a held child -- left behind: the
                            stale-manifest markers, the orphan-child repair, and the incomplete park
      split_repair.py       the seed write of that repair onto one recorded child, inside the hold `recovery.py` takes
      parents.py            the fresh child scan, the rejected and manually-closed parks it earns, a closed child's
                            merge finalize, and the drift reroute the umbrella takes
      activation.py         the dep-graph walk that releases the next children, the latch asked before EVERY relabel,
                            and the held-dependency line it logs
      ready.py              what `workflow:ready` decides before anything implements: unchanged requirements handed off,
                            changed ones rerouted to `workflow:decomposing` with the `ready_reroute` marker
      ready_notice.py       the notice a `ready` reroute owes its thread: the record its reset lands with (`minted`) and
                            the saying of it (`says`), and the changed-requirements text the `decomposing` reset and
                            the umbrella reroute post too (`changed`)
      ready_handoff.py      the handoff an unchanged `ready` issue takes: the pickup, the reply-boundary ratchet, any
                            staged baseline landed as one guarded commit, the relabel, and the implementer run
      ready_readings.py     what the ready decision reads between its claimed record and its effects: the thread once
                            (`thread`), the issue ahead of each effect (`fresh`), and its own receipts (`found`)
      blocked.py            the `workflow:blocked` poll -- a parent whose children all resolved goes back to its own
                            work -- and the `workflow:ready` handler, which hands the claimed record to `ready.py`
      umbrella_terminal.py  resolution text, usage totals, and cycle/generation receipts for published late splits;
                            retire the live cycle while retaining its obligations, then label done and close
      umbrella.py           the `workflow:umbrella` poll and barriers around child activation, cleanup, and completion
      late_coordinator.py   the late mode's order: admission, park retirement, content settlement, then reuse a recorded
                            answer or buy one fresh adjudication
      late_admission.py     recover owed owner reads and park notices before the live-generation gate; behind it, refuse
                            a record naming no branch live work may use or a checkout not proven the issue's own
      late_evidence.py      prove the record belongs to this issue and carries every frozen field its readers need, then
                            prove both commits on this host before a pull-request hold or agent spawn
      late_attempt.py       the durable attempt identity and the retry accounting its pre-spawn write omits, with the
                            close-latch checks that restore the unspent counters
      late_execution.py     spend the shared retry budget and start one admitted adjudication, checking the close latch
                            around its durable attempt record
      late_completion.py    defer a run a live pause stopped or whose accounting stayed unresolved, refuse unstarted,
                            timed-out, interrupted, or mutated-candidate answers, and record the session and verdict
      late_retry_cap.py     the standing spent-budget park on the adjudication's own road: its spawn gate, and the
                            replies, spend, generation write, and own notice its `retry_hold` hold answers with
      late_run_reading.py   read the pinned role, locked spec, session, source pair, and validated verdict payload;
                            recover adjudications and resume only a session bound to this candidate generation
      late_result_payloads.py
                            encode verdicts, bounded rationales, and child estimates, and measure the actual serialized
                            pinned payload against the whole-comment budget with notice headroom
      late_session.py       persist spawn, bounded session, and result records and invoke the tracked adjudicator
      late_owed_replies.py  the trusted replies an adjudication still owes a whole quote, quoted in full after the
                            bounded thread excerpt to every late run
      late_hold_text.py     exact cycle-marked descriptions for the unpublished and published hold forms, the two it
                            recognizes as this cycle's
      late_hold_reading.py  choose the held, published, or issue-recorded pull request, read it once, and require plan
                            provenance for the issue pointer; missing or unreadable evidence refuses the hold
      late_hold_release.py  restore only descriptions matching this cycle's hold, and release a stale hold before its
                            replacement is taken
      late_hold.py          preserve the chosen pull request's identity, head, and body before applying its hold; refuse
                            unrecorded or displaced descriptions and report moved heads without restamping them
      late_verdict.py       what one finished reply decides: the record persisted before anything is posted, a recorded
                            question's announcement, and the sentences a read reply hands the issue back under
      late_outcome.py       what every completion leaves on the record: the write that closes one, the answer a crashed
                            tick reads back, and the verdict, typed late failure, and cancellation emissions
      late_parks.py         the decisions that take, stage, retire, or answer a late park
      late_park_state.py    the park reasons, standing-claim predicates, and shared generation write every
                            late writer uses; the reply boundary and every consumed content reading are recorded here
      late_park_delivery.py
                            the release, redelivery, and reconciliation of a persisted park's notice
      late_notice_fences.py
                            safe Markdown fencing for a whole recorded explanation; candidate fence caps preserve line
                            endings, split hostile closing runs into blocks, and select the shortest complete rendering
      late_notice.py        durable park notices, explanation insertion, comment-size fallbacks, and authenticated
                            receipt reads
      late_owner_reading.py
                            fresh open/closed/unreadable owner readings, with the close-observation latch checked before
                            GitHub
      late_owner_settlement.py
                            persist cleared claims, cancellation, and unreadable-owner parks, and deduplicate recovery
                            follow-ups within the park episode before clearing its state
      late_owner.py         guard late outcomes and child activation, claim completion ahead of the owner reading,
                            reconcile pending checks, and release or discard staged parks after that reading settles
      late_snapshot.py      the immutable copy every child of a split is cut from: the ref this generation's identity
                            names, its create-or-verify and proving fetch, and the one park every refusal takes
      late_child_content.py
                            child scope, declared budgets, ancestry, immutable-snapshot reuse instructions, the one
                            reader of every snapshot ref issue text names, and exact slice receipts
      late_child_records.py
                            retain the child walk, write each child on every parent ledger before seeding its ancestry
                            and drift baseline, and seal a cancelled consumer ledger
      late_child_adoption.py
                            recover the exact issue for a resumed slice or create it after the close latch, hashing a
                            created child's drift baseline off the create's answer
      late_children.py      walk the manifest with a fresh owner check before each slice; create or adopt, record, then
                            seed each child
      late_split_preparation.py
                            validate the manifest and ledgers before publishing a snapshot, prove that immutable ref
                            before creating any child, and return the durable children and ref together
      late_retirement.py    retire the generation with the umbrella label before activating children through the shared
                            guarded walk, then reconcile the recorded branch obligation
      late_split_notices.py
                            forward links and cycle-bound supersession notices naming the snapshot and ordered children;
                            thread receipts recover announcements whose pinned writes were interrupted
      late_supersession_state.py
                            persist reconciled or failed publication obligations and their parks before the split
                            resumes
      late_supersession_reading.py
                            prove the published head and this cycle's supersession still hold; moved, merged, or
                            reopened publications withhold child activation and reclamation
      late_supersession.py  release held descriptions and supersede the exact publication; re-read published work
                            immediately before closure and record completion only after its proof and effects succeed
      late_transaction.py   prepare the snapshot and children, announce the split, supersede its publication, and retire
                            onto the umbrella
      late_cleanup_state.py
                            pass and reclamation values, obligation updates, and the shared close barrier that persists
                            cancellation once while retaining the current generation and its debts
      late_cleanup_reading.py
                            owed branches, held snapshots, opaque-ledger refusal, fresh consumer scans, and exact
                            generation-derived snapshot ownership
      late_cleanup_proof.py
                            prove the complete consumer ledger from its recorded phase, count, or cancellation seal,
                            then require every consumer to be freshly known closed before reclaiming its snapshot
      late_branch_reclamation.py
                            delete only this issue's superseded branch and verify both local branch and checkout
                            teardown; either remote or local refusal leaves the obligation failed
      late_consumer_release.py
                            deliver cycle-bound snapshot reclamation receipts once per child, checking closure around
                            every thread read and post
      late_snapshot_reclamation.py
                            persist reclamation intent, refresh the consumer proof, and delete the exact snapshot under
                            every recorded consumer's writer claim; recover missing refs and interrupted receipts
      late_reclamation.py   select owed work, apply close and publication barriers, and retain attempted and changed
                            entries separately so unchanged failures require no pinned-state rewrite
      late_cleanup.py       settle and report attempts, persist changed entries, and hold the umbrella terminal until
                            every obligation and the superseded publication settle
      late_reuse_reading.py
                            snapshot reuse verdicts from the owner's reclamation receipt, corroborated ancestry, trusted
                            local mirror, and exact remote ref; unreadable evidence defers the dispatch
      late_reuse.py         hold or park the child before its label handler runs, distinguishing reclaimed and repointed
                            snapshots and repairing unseeded lineage from the evidence the child's body earns
      late_sweep.py         the cleanup-only pass over an owner a human closed mid-cycle, reached by being closed on
                            `decomposing`, `umbrella`, `ready`, or `blocked`, never by the label alone
      late_cancellation_reading.py
                            outstanding cleanup and pull-request obligations, unprovable holds, and the combined
                            settled-ledger proof required before a cancelled cycle may end or restart
      late_cancellation_state.py
                            persist cancellation before telemetry and reconstruct a retired cycle from retained
                            obligations and this issue's ancestry; the checkpoint every ending's step is written through
      late_close_reading.py
                            fresh owner and cycle readings, close-receipt markers, and the proof that cleanup ended
      late_close_observation.py
                            claim and post observed-close receipts, adopt them after a process restart, and turn fresh
                            or latched closure into durable cancellation without letting a later reopen erase it
      late_cancellation_pr.py
                            release and close the held pull request with a cycle receipt, persist changed obligations,
                            report their outcome, and verify the publication again after cleanup
      late_cancellation_cleanup.py
                            reconcile the held publication, adopt an unrecorded superseded branch, scan consumers,
                            settle cleanup, and discharge child receipts before the final publication proof
      late_cancellation_terminal.py
                            record the owed rejected terminal, apply its label, and confirm it; recover confirmation
                            from the orchestrator's own label history so restart requires a terminal that really landed
      late_cancellation.py  route closed or reopened cancelled owners through the same cleanup and terminal rules;
                            hard-skip controls defer effects, and an ordinary handler never resumes a cancelled cycle
      late_authorization_proof.py
                            recompute the frozen contribution for trusted consent and retained publication overrides;
                            every frozen term and the digest must still match before publishing unsplit
      late_authorize.py     consume trusted whole-comment oversized authorizations against the recorded single verdict;
                            record the override, clear the park, and consume its reading in one write
      late_unsplit.py       the park a `single` hands the issue to a human under: the sentence naming the frozen
                            candidate, the two replies that end it, and what the verdict said stopped a split
      late_settlement.py    what a guarded verdict earns: a question's announcement, a split passed on to its
                            transaction, a `single`'s park, and the ORDER an operator-authorized candidate is settled in
      late_reconcile.py     the two reconciliations that order opens with: the hold RESTORED rather than rewritten, and
                            the pull request settled against the measured commit in any state
      late_proof.py         where that publication has to be STANDING, and the refusal every unconfirmed reconciliation
                            takes
      late_verdict_push.py  the push an authorized settlement of a candidate taken past publication makes, plus the
                            checkout proved on the road out
      late_replay_debt.py   the report debt that push leaves where the candidate is an auto-rebase replay the generation
                            took over
      late_handback.py      the effects a settled decision licenses, in the order a crash in them is safe in: the push,
                            the label handed to the stage the record names, the accepted notice, and the retirement
      late_publication.py   the pull request a verdict taken PAST the first push was measured on, read once for both
                            roads out of the adjudication, plus whether the one a SETTLED split closed is still closed
      late_budget.py        the declared addition-budget field and positive whole-line reader, plus fresh-reply bounds
      late_prompt.py        the late-only prompt: the committed candidate, the frozen diff, the measurement, the
                            lineage, and the three outcomes with the bounds they are judged against
      late_reply.py         the late reply envelope and its three structured decisions
      late_content.py       WHICH content the two late-local fingerprints are taken over, what a comparison against a
                            recorded baseline says moved, and the floor a comment has to clear to be a REPLY
      late_content_replies.py
                            which fresh reply is a requirement a developer may be resumed against, and which is the
                            `/orchestrator authorize-oversized <commit>` that licenses a publication past the size gate
      late_guidance.py      initial content baselines, drift parks, and routing of trusted guidance or bare continues
                            over the same frozen candidate
      late_issue_baseline.py
                            the longest prefix of a reading that reproduces the recorded `user_content_hash` beside the
                            title and body as they now read, which is all a first late baseline may cover
      late_answers.py       parked-answer dispatch, reverted edits, certification, question reopening, and reply
                            consumption
      late_revision.py      the developer run guidance buys -- the locked session resumed under `agent_role=developer`
                            and `stage=decomposing` -- and the followup it is resumed with
      late_revision_obligations.py
                            the refusal a candidate the last adjudication already acted on earns instead of a revision:
                            children it created, or a recorded snapshot obligation
      late_revision_reconciliation.py
                            the clean tree, re-frozen commit, and fresh measurement a finished run's result is proved
                            through, and the `ACK:` marker reading that decides whether an UNCHANGED commit is an answer
      late_revision_road.py
                            what a late developer revision's launch freezes for the capture of the report it finishes on
                            (`road`): the `late_revision` road under `decomposing`, the requirements, and the handoff
      late_revision_landing.py
                            what the reconciliation's writes do with the run's report: the re-measured candidate's write
                            (`lands_the_revision`), the park's (`lands_the_park`), and its withdrawal (`withdraws`)
      captured_revision.py  the owner the dispatcher's recovery hands an applicable `late_revision` capture to, finished
                            with no developer or adjudicator run, verdict, child, label, or publication
      captured_revision_guards.py
                            what that recovery asks before each write behind its reads, and how it lands them: guarded
                            commits (`committing`) and the owner read's question of the issue it fetches (`holds`)
      captured_revision_closes.py
                            the closes that recovery reads, the cancellation each asks for, and what leaves one
                            latched for its cycle instead
      late_relabel.py       the `workflow:decomposing` label a live generation pins: the kill-switch route and dispatch
                            it refuses, the hand relabel it repairs, and the dispatcher's own pinned-comment reading
      late_restart_effects.py
                            deduplicate and adopt restart notices by cycle receipt, then establish the chosen label;
                            reapply a foreign label so the fresh cycle has the restart's own history boundary
      late_restart_state.py
                            repair restart identity, persist its marker, and project the fresh cycle while retaining
                            thread attribution, cumulative usage, and a split child's receipted seed
      late_restart.py       admit and resume an authorized restart only after cancellation and every obligation settle
      late_result_models.py
                            late-run identity, adjudication answers, guarded splits, and settlement dispositions, plus
                            the rationale bound, its truncation marker, and the two verdicts that keep one
      late_content_models.py
                            frozen content fingerprints, trusted authorization replies, drift signals, and the outcome
                            of consuming one reading
      late_models.py        mutable tick context, owner readings, held pull requests, and staged park values
      models.py             the run plan and its worktree policy, the split plan, and the child scan with the readings a
                            release walk and a merge finalize ask of it
      state.py              the pinned-state field names the owners share (`split_attempt`, `decomposer_correction`,
                            `ready_reroute` among them), the strict parent-link check, and the issue-reference renderer
    discussion/             `discussion`
      handler.py            the order one round asks its questions in: whether the conversation is over, whose turn it
                            is, what the checkout holds, and what the round left behind
      terminal.py           the order the endings are asked in: the recorded plan PR, the marker lookup that finds a PR
                            a crash left unrecorded, and the pre-PR close
      plan_terminal.py      what the humans did with the plan PR: the fetch by recorded number and the verdict -- merged
                            to `done`, closed unmerged to `rejected`, an open one writing and reaping nothing
      session.py            the pinned agent and session a conversation is locked to, the filter its replies are drawn
                            through, and the prompt paired with the replies it read
      round_evidence.py     what the checkout was holding before a round could open over it: the tree read as a status,
                            and the tip compared against the anchor the last round recorded
      run.py                one round in the issue's own worktree, the restorer that checkout is rebuilt by, and the
                            branch and SHA it records opening on
      settlement.py         one reading of the tree and the round anchor, and the ownership test the commit it finds is
                            settled by: this stage's to publish, or somebody else's to report
      outcomes.py           the pause, timeout, write, and response decisions one finished round is classified by, and
                            their routing
      publication.py        the re-runnable order a publishable commit earns: the durable marker that makes the attempt
                            recognizable, the lease the push is held to, and the push itself
      artifact.py           one reading of what the branch carries -- the tree, the base-relative diff, the plan in
                            HEAD, and whether HEAD is the branch -- plus the fetch that makes a remote tip askable there
      settled_prs.py        the pull requests that leave a commit nothing to publish: the merged or closed one found by
                            commit, and the open one whose head the humans moved past it
      recovery.py           a publication a tick died in the middle of: the marker that answers for the branch, the
                            remote reading that tells a landed plan from a reset branch, and the stale refusal
      plan_pr.py            the plan's own pull request: the open one reused or the new one opened and announced, its
                            title and body, and the refusal of a plan no session can be named for
      records.py            what a finished publication writes down: the adoption of a PR already carrying the commit,
                            and the plan path, branch, number, the tip the artifact was read at, and the round anchor
                            moved onto it
      parks.py              the funnel every way the stage hands the issue back goes through, which stamps each park's
                            reason, restores the consumed ceiling, and builds the bounded correlation the park reports
      checkout_parks.py     the endings the per-issue checkout earns: the agent's loose edits, the tree that would not
                            read, the tip that moved with no round in flight, and the reply no round may open on
      publication_parks.py  the endings a reading of the committed plan earns: the unpublishable commit, the published
                            plan, the plan no session can be named for, and the diverged and failed pushes
      outcome_parks.py      the endings the run itself earns: the timeout, the silent backend and its diagnostics, and
                            the analysis a finished round posts
      park_messages.py      what those endings quote: the bounded path list, the reading of a committed artifact, the
                            shared refusal frame, and the stale-publication standing and remedy
      models.py             the run and the road it opened on, the prompt and its replies, the round, the outcome, and
                            the publication artifact
      state.py              the park reasons and wire keys, the open-round and in-flight publication markers, the three
                            park predicates, and the stage, role, and route names a record is attributed by
    documenting/            `workflow:documenting`
      handler.py            the order one final-docs tick asks its questions in, and which run it drops unread
      preconditions.py      the terminals, the missing-`pr_number` guard, the parked-no-input fast path, and the refused
                            bare continue
      run.py                the branch refresh and diverged-worktree guard, the earlier pass's verdict dropped as this
                            one begins, and the resume, recovered-commit, and fresh-spawn shapes
      outcomes.py           the timeout / dirty / failed run / commit / `DOCS: NO_CHANGE` order a finished run is read
                            in, and the park a pass that fell short takes
      failed_pass.py        what a pass that fell short is, and `docs_launched_sha`, which every Antigravity docs launch
                            lands before it is made and which stands until the outcome is recorded
      subject.py            the single ` (#N)` reference the docs commit's subject is normalized to end in under
                            `PR_REF_IN_SUBJECT`, and the amendment that makes it or parks `subject_amend_failed`
      publication.py        the size gate a docs commit passes, then the push, and which completion a pass earns -- a
                            published docs commit's or a clean no-change's -- and what its PR notice says
      final_completion.py   what every finished pass ends in, straight into `in_review`: a published docs commit's
                            completion, an unchanged head's, and the park a configured run that did not pass earns
      owed_completion.py    a pass already finished whose completion a later tick still owes, finished with no second
                            agent run
      retention.py          whether the verification evidence the approval rests on outlives a docs pass that changed
                            nothing, and the return to `workflow:validating` a refusal earns
      final_verification.py
                            the stage's own verification of the head a pass completed on, staged as the
                            final-documentation completion: `retained`, `unconfigured`, or `executed`
      drift.py              a body edit mid-hop: the dropped approval, the unwind sentinel, and the relabel to
                            `workflow:validating`
      drift_reset.py        the fetch / probe / hard-reset that puts the worktree back on the PR head, and the parks
                            each failure earns
      handoff.py            the completion every finished pass ends in -- the stamp, the `pr_last_comment_id` ratchet,
                            the PR notice, the relabel to `in_review` -- and the hand-back to `workflow:validating`
      parks.py              the shared awaiting-human park, the missing-PR, dirty-tree, and question parks, and the hold
                            a park taken during a drift unwind applies inside its own write
      models.py             the frozen records the owners hand each other
      state.py              the pinned-state keys they share, the unwind sentinel and the boundary its silence is kept
                            behind among them
    fixing/                 `workflow:fixing`
      handler.py            the order one tick asks its questions in, plus the preflight terminals, the
                            missing-`pr_number` park, and the no-feedback bounce that hands the PR back to the reviewer
      feedback.py           the rescan past the three in_review watermarks, the quiet window a fresh batch settles
                            through before a resume, and the settlement a consumed batch earns
      bookmarks.py          the `pending_fix_*` ids a replay rebuilds the triggering batch from, and the clear each
                            round earns
      requirements.py       the frozen issue title, body, and earlier human guidance accompanying PR feedback on an
                            existing developer session
      resume.py             the dev run, the three refusals that will not count one as a delivery, the delivered batch's
                            settlement, the ACK fast path, and a published report's `workflow:validating` relabel
      reporting.py          the settlement-driven form of the report contract every reported round is disposed through:
                            which reply this is, the record carrying the round's consumed readers through the shared
                            fix recorder, and the hand-back
      report_publication.py
                            the one fresh reading of the pull request the report roads take: the publication's whole
                            identity, and the description that comes back with it
      report_recovery.py    what a tick coming back owes the report contract: a hand-back whose relabel never landed, a
                            round whose report settled unseen, and a record a crash left unbound
      round_marks.py        whether the mark a settlement raised still places the round in hand, the one reading the two
                            owners that could relabel over one share
      roads.py              what either route's resume freezes before its launch: the change request's road or the
                            pull request feedback road under `workflow:fixing`, the records each is frozen over
                            (`FROZEN`), the fingerprint the run is handed, and the pairs the batch settles
      captured_fixes.py     the owner the dispatcher's recovery hands an applicable capture of a reviewer's change
                            request, or of a pull request feedback round, to
      parked.py             the five answers an `awaiting_human` tick can reach and the order they are asked in
      continue_command.py   `/orchestrator continue` on a parked fix: the replay and what it may hand the dev, the two
                            refusals, and the guidance passthrough for retryable session failures
      drift.py              the `workflow:resolving_conflict` reroute a stuck transient park earns when its
                            worktree has fallen behind base or stands on another head than the pull request
      models.py             the frozen records the owners hand each other, the batch among them carrying the whole
                            issue-thread read it was cut from
      state.py              the pinned-state keys they share, and the one park reason this stage files itself: what a
                            no-feedback bounce holds a branch it could not place under
    implementing/           `workflow:implementing`
      handler.py            the order one tick asks its questions in, opening with the retry-cap notice a stranded park
                            still owes
      spawn.py              awaiting-human vs active, the restorer the checkout comes back from, the recovered-worktree
                            shortcut and the certified baseline it stands down for, and the retry-gated fresh spawn
      disposition.py        run-output attribution, inherited floors, timeout parks and their recovery, and agent-result
                            settlement
      captured_completion.py
                            the owner the dispatcher's recovery hands an applicable capture of the first implementation
                            or an implementing resume to, and what every other road's owner settles its run through:
                            the session, the agent action's stamp, and the rebuilt result (`settled_run`)
      captured_drift.py     the shared staging every stage's recovery of a drift capture opens with (`settled_resume`),
                            the reading reduced to its revision (`frozen_reading`), and this stage's own recovery
      candidate_recovery.py
                            exact-commit recovery for approved and frozen work, timeout-commit evidence, and publication
                            through a proved clean tree and the size gate
      unreported_recovery.py
                            committed work a recovery republishes, held under `report_undeliverable` before anything is
                            measured, pushed or opened, and an incomplete run's `implementing_incomplete_run_sha`
      late_gate.py          prove the caller's committed candidate, ask receipts and existing permissions, and then take
                            a fresh or resumed measurement; the verdict carries the basis admitting publication
      late_gate_permission.py
                            read the authorized exemption, frozen remote tip, unspent approval, and proved receipt; an
                            unknown candidate reaches the switch only after those records have answered
      late_authority.py     whether the human behind an adjudicated commit is one this issue can show: the exemption and
                            the `late_override_*` authorization asked together and both held to naming one commit
      late_delivery.py      what the publication receipt has to prove before it vouches for anything, and the pull
                            request that proof was about
      late_consent_state.py
                            durable authorization parks, candidate-scoped notice receipts, quiet delivery settlement,
                            and consumption through the command reading's watermark; later human replies remain unread
      late_consent.py       request an operator's authorization for an adjudicated oversized commit, validate the named
                            candidate, and record the measured terms while retiring the park
      late_command_reading.py
                            whole-comment command parsing, valid comment ids, and stage attribution from the id ledger
      late_command.py       select the last fresh trusted human reply from one thread reading, carry its furthest
                            watermark, and read through later attributed stage comments without crossing human guidance
      late_recovery.py      the ordered recovery dispatcher ahead of every developer spawn: stranded authorship, a held
                            park, the measurement retry, authorization, then a restored candidate
      late_candidate_recovery.py
                            re-measure committed work on a trusted bare continue, or republish an approved candidate
                            restored to its checkout
      late_authorization_recovery.py
                            answer the authorization park's named command only on its own committed candidate; guidance
                            returns to the ordinary resume and silence holds without another reading
      late_authorship.py    which comments on the authorization park's thread are this stage's own words, on two
                            records: the id in `orchestrator_comment_ids` and a digest receipt, plus the ledger repair
      late_rollback.py      one handoff into the publication seam and what it is held across: the park, its reason and
                            its watermark, put down on the record before the call and put back after it
      late_reading.py       the reading itself, on the two roads into one: a fresh pair frozen before it is counted, and
                            a recorded one acted on only once its base is proved present
      late_overflow.py      what a gate call taken past publication freezes before it may measure -- the stage, the pull
                            request, and its head -- and the seven refusals that make freezing them fail closed
      late_publication.py   the answer half, between that entry and the push: the switch, the record, and the count
                            asked in one place, and whether that publication has ended
      late_push.py          the one call the gated pushes onto a pull request the remote already carries go through: the
                            measurement, the leased push, and the record of what reached the remote
      late_transport.py     the two-step push a caller may hand `late_push` in place of the branch push -- the reading
                            it is decided on, then the push -- typed as a protocol
      late_accepted.py      the push an adjudication already accepted, taken with no measurement but still named against
                            the commit that was decided and pinned to the head the reading was taken over
      late_collapse_state.py
                            durable head/base/count claims written before reset; failed writes restore in-memory state,
                            and handoff or proved rollback clears the claim
      late_squash_proof.py  prove the checkout still holds the squash, decide whether approval, receipt, generation, or
                            a changed checkout keeps it standing, and choose the receipt-proved retry lease
      late_rewrite.py       enter and publish a squash, hand the actual pre-squash pair to transfer, and drop abandoned
                            approval, transfer permission, and collapse claim after proved rollback
      late_transfer_reading.py
                            pending permissions and operator authorization; a damaged claim cannot be overwritten as a
                            grant, and an existing grant must agree with this reading's fingerprint
      late_transfer_evidence.py
                            bounded rewrite kind, stage, endpoint, and publication evidence; frozen and recorded PRs
                            agree with the lease, with a rewritten remote tip admitted only by its pending permission
      late_transfer_checkout.py
                            fresh clean-checkout, lease-object, unchanged-owner, and remote-backed base proofs; an
                            observed close, control label, relabel, or unprovable base refuses the transfer
      late_transfer_contribution.py
                            immutable permit results and fingerprints of accepted, claimed, and rewritten pairs; the
                            recorded adjudication reproduces locally and every claimed contribution agrees
      late_transfer.py      ask evidence and live-proof questions in order, then grant and persist the permission with
                            its publication debt; restore failed writes and abandon a permission after proved rollback
      late_rotation.py      what the receipt of a landed push does with the permission behind it -- spent, dropped, or
                            left standing -- staged into the push tail's own write
      late_transfer_telemetry.py
                            the one record a settled transfer leaves on both sinks: one `late_transfer` event naming
                            both pairs, the pull request, the rewrite kind, and which reading proved the push
      late_terminal.py      whether the work a late record still owes a push for has already ended, asked ahead of every
                            road the reconciliation takes
      late_reconcile.py     the reading the dispatcher takes for a pair frozen and never counted: at or under the
                            ceiling the candidate is published, past it routed to the adjudication, and a refusal parks
      late_claims.py        what a post-publication record claims and what it cannot produce: whether a live one still
                            owes its count, and the five refusals a record that cannot make a claim whole earns
      late_debt.py          the approval the dispatcher pays ahead of every handler, where a crash past the write that
                            granted one left no generation to reconcile from
      late_gate_models.py   frozen gate calls, publication provenance, caller-owned route spending, and gate verdicts
      late_identity_reading.py
                            retained measurement misses, inherited root/depth, and generation identity validation;
                            unreadable or foreign records cannot supply a reportable identity
      late_records.py       gate construction and candidate-generation minting; identities advance durably, the frozen
                            candidate owns its spent readings, and existing publication context is retained
      late_freeze_guards.py
                            reject missing measurement fields and foreign identities before a retained pair is used; an
                            unfinished base permits only that field to remain absent, preserving its original ceiling
      late_freeze.py        prove the candidate, freeze or recover its exact base, and account for failed base reads;
                            refuse a head differing from the caller's commit
      late_evidence.py      what a recovery proves before it acts: the checkout, both recorded objects, and a head that
                            is still the candidate or the commit an approval owes a publication for
      late_verdict_retirement.py
                            retire the generation inside the observation window; a close before or inside its write
                            leaves a durable cancelled cycle for cleanup, including reinstatement after retirement
      late_verdict_debt.py  keep unmeasured candidate, lease, basis, and route spends together; stage debt with a
                            transfer or persist it before publication
      late_verdict.py       approve accepted or authorized work, route oversized work with its unpublished notice,
                            retire answered parks, and coordinate generation retirement with route and publication debt
      late_approval_reading.py
                            whole candidate/lease/basis approval reads and explicit operator-backed bases; a standing
                            approval whose basis is absent, null, or unknown reads as damage
      late_approval_state.py
                            coordinated approval writes, verbatim preservation of an existing candidate's basis, a
                            minted basis where no approval stood, and debt retirement with its owed route spends
      late_publication_state.py
                            exact commit, lease, and PR receipt reads and writes; the recorded issue pointer stays
                            distinct, and recovery receipts must match the attempt's head and publication
      late_receipt_damage.py
                            whole-receipt validation, distinguishing absent or empty records from missing members,
                            unparseable claims, and nonempty receipts lacking a commit or publication
      late_measurement_state.py
                            notice ownership and quiet transport-retry coordinates, including held parks; reaching the
                            base clears misses and a completed measurement also clears its failure
      late_park_retirement.py
                            targeted retirement of measurement, authorization, and settled-split parks, and explicit
                            supersession of the current wait; unrelated park reasons remain standing
      late_park_state.py    persist generations and route spends, retire a measurement park bound to another candidate,
                            and consume a held authorization's command watermark monotonically
      late_park_notices.py  operational failure descriptions, stage-attributed events, and measurement park notices
      late_measurement_reply.py
                            bare-continue batches reserved for the active measurement park; mixed feedback stays with
                            its stage and the current reason and wait must agree
      late_parks.py         quiet transport retries and announce-once measurement failure handling
      publication.py        the push, named against the commit the gate decided and pinned to the head its answer was
                            about, the pull request opened or reused for it, and the receipt naming both
      report_handoff.py     a landed push to the handoff: the description judged on a fresh read, the report the run
                            delivered bound and published, and the relabel reached last
      push_barrier.py       what may have ended between this tick's readings and the push it is about, asked on the way
                            into that push: a close a poll latched, and the pull request this push would join
      checkout_guards.py    the proof that the worktree is still the thing that was measured, asked of the commit and of
                            the tree before the push and again once the pull request is open
      checkout_recovery.py  whether the checkout is the commit that was decided about, on the two parks that turn on it:
                            a handoff refused for its checkout, and the authorization park
      dev_pr.py             what the pull request says and whose work it says it carries: its title, the body pairing
                            `Resolves #N` with the dev session, and the reuse of whatever is already open on the branch
      pr_description.py     the report-aware verdict on a reused description, read afresh by number: one closing this
                            issue and carrying the attribution line stands, and any other is held for a human
      handoff.py            the one write and the one relabel to `workflow:validating` a finished publication is handed
                            on by: the park reasons spent, the pull request and branch recorded, and the counters reset
      drift.py              a body edit mid-implementation: the resume it earns and the `ACK:` that answers it
      drift_disposition.py  what that resume's run is made into: a commit, or the commits an owed report covers,
                            published, a timeout parked, and an `ACK:` or a question answered in words; the `ACK:`
                            notice is also the one the validating stage's edit resume posts
      drift_models.py       the frozen record that route's resume hands its disposition: the checkout it ran in, the
                            run, the head before it and whether the run moved it, and the delivery record
      drift_preflight.py    a pre-session edit handed on rather than consumed, the refusal that records its own reason
                            durably, the quiet timeout recovery, and the awaiting-human resume
      continue_command.py   `/orchestrator continue` on a parked issue for retryable session failures (`agent_silent`,
                            `agent_timeout`, `agent_execution_failed`), classified over the tick's one frozen batch
      retry_cap.py          the standing spent-budget park on this stage's road, held against the three that would read
                            it as an ordinary one: the replies, watermark and session retirement, and write its
                            `retry_hold` hold answers with
      read_only_relabel.py  the `question` / `discussion` relabel screen: which park it answers for, and the acceptance
                            write that retires the conversation's records
      relabel_hazard.py     what a relabeled issue's branch and checkout are carrying, with every reading that convicts
                            reported together so one refusal names all of it
      relabel_evidence.py   what those readings have grounds to vouch for a tip sitting on -- the tip the round opened
                            on, the head the plan PR is on, and the ahead-of-base question a merged plan takes back
      relabel_refusal.py    the idempotent `<stage>_unsafe_relabel` park a finding earns, and the remediation aimed at
                            the tip worth keeping
      plan_reading.py       what the recorded plan PR carries and where that leaves the branch, read afresh by both
                            halves rather than remembered
      plan_handoff.py       the reconcile that keeps an accepted plan handoff in step with its PR while the branch
                            stands on its baseline, and the marker that makes its own re-anchor recoverable
      models.py             the frozen records the owners hand each other, including what a fresh spawn quoted and what
                            a requirements edit leaves the rest of the tick
      state.py              the pinned-state keys and park reasons they share, and how many measurement misses the size
                            gate retries quietly before it parks
    in_review/              `in_review`
      handler.py            the order one tick asks its questions in, and the missing-`pr_number` park
      feedback.py           the four surfaces scanned before the drift check, their author filters, and the park that
                            stays silent for the base-sync retry loop
      fixing_route.py       the pending-fix bookmarks, the hash refresh, and the `workflow:fixing` relabel
      drift.py              a body edit on an open PR: its dev resume, the move to `workflow:validating` it owes, and
                            the hand-back of an issue whose approval an edit made stale
      captured_drift.py     the recovery of that resume's held capture
      merge_gate.py         the unmergeable park, and the gates in front of the one HITL ready-ping an approved,
                            unvetoed head earns per head SHA
      completion.py         a final docs pass's completion as the ready ping announces its head: whether it qualifies
                            the head, and the final-documentation proof taken in place of the ordinary one
      ready_ping.py         the ready ping's publication: the `ready_ping_pending` arming, the post carrying its
                            receipt, the `ready_ping_sha` settlement, and the recovery of a ping left pending
      surfaces.py           the two reads the shared IssueComment id space is taken as -- the issue thread and the PR
                            conversation -- and the raw merged read tagged by surface that the watermark walks consume
      watermarks.py         how far a park's own notice may carry the issue-side mark, and the initialization of every
                            mark found unset
      models.py             the per-tick handles and the drift-resume record, which carries the delivery its prompt was
                            built from
      state.py              the marker of a `workflow:validating` label move this issue owes, the predicate reading it,
                            and the hand-back's staged write
    question/               `question`
      handler.py            the order one tick asks its questions in, the closed-issue finalize that outranks them, and
                            both worktree teardowns
      run.py                the resume and fresh-spawn routes, the tracked spawn they share, and the park funnel every
                            exit lands on, with the bounded correlation every park reports
      session.py            the locked question-agent identity, the trusted-reply consume, and both prompt builders
      outcomes.py           the read-only violations checked before any answer, and the park each outcome earns
      models.py             the tick record and the road it opened on, and the outcome
      state.py              the park reasons and pinned-state keys they share, plus the role a run is attributed to and
                            the two route names a park is recorded under
    validating/             `workflow:validating`
      handler.py            the order one review tick asks its questions in, and the pinned comment as the tick read it,
                            handed to the reviewer round
      reviewer.py           the round cap, the tracked reviewer spawn and its two refusals, what a round that ran
                            records about the reply or grant that bought it, and the verdict fan-out
      provider_stops.py     the park a Codex reviewer its provider stopped takes -- `reviewer_usage_limit` or
                            `reviewer_cyber_policy` -- and which batch answers it (`answers_the_park`)
      collapse.py           the recovery of a squash this issue began and did not finish, the label move a settled
                            squash handoff is owed, and the invalidation of carried evidence that no longer answers
      approval.py           the verify gate and the squash-and-hand-off tail both roads run: the approval comment, the
                            optional squash and its parks, and the `workflow:documenting` relabel
      handoff.py            what the approval's tail posts on the pull request, seeds after, and holds its writes to:
                            the approval comment, the squash notice, the in_review watermarks, and the records in hand
      squash.py             the squash of an approved branch: its plan, the interrupted-collapse check, and the entry
                            and record of a fresh rewrite, which SQUASH_ON_APPROVAL controls
      squash_publication.py
                            the publication of fresh and recovered squash commits through the same size gate, each push
                            leased to the frozen PR head
      squash_approval.py    what a recorded squash may publish under the approval it was begun under (`allowance`), and
                            the dispatcher's guard ahead of the publication reconciliation (`holds_the_dispatch`)
      squash_writes.py      the guarded commit every write of an approval's tail lands through (`lands`), the collapse
                            records a squash's writes own (`COLLAPSE_RECORDS`), and the client the squash is handed
      verify.py             the approval's local verify gate: its run of the configured `VERIFY_COMMANDS` under
                            `VERIFY_TIMEOUT`; how a refused result reads is `engine/verify_failure_notices.py`'s
      squash_evidence.py    the verification evidence an approval's squash carries onto the head it published: the
                            carry-forward decision, and what the handoff write stages for a carry or an invalidation
      watermarks.py         the walk every in_review watermark is seeded, ratcheted, or initialized off, and the ratchet
                            that never regresses one
      requested_changes.py  the PR feedback and `workflow:fixing`-labeled dev fix, plus the no-VERDICT park and the
                            split that tells a provider's failure from a reviewer's
      feedback_posts.py     a change request's reviewer-feedback post: the words and hidden receipt it is posted with,
                            how a later tick finds it (`finds`), and what a prompt quoting the request delivers
      dev_fix.py            what a finished dev fix leaves behind: the publishable reading and its lease, the size gate
                            every fix route publishes through, the push, and the bounded timeout park; a validating
                            caller freezes its round and hands it to the gate, counted by `rounds.py`, while a fixing
                            resume with a report outstanding hands nothing and carries its round on that report
      fix_disposition.py    the one disposition every finished dev fix reaches, in one order, read against the frozen
                            road each entry declares (`FixRoad`): the recorder ahead of the gate, the publisher, the
                            unfinished-work park, and the entry for the road that records no report
      stranded.py           one reading of a branch against the publication it is on, answered in words rather than
                            yes-or-nothing: `stranded`, `in_sync`, and six refusals
      awaiting.py           the three park-reason claims on the context's one frozen reply batch, and the dev attempt
                            they fall through to
      awaiting_resume.py    the order those claims are asked in, the resume none of them wanted, and the drift reading
                            of that resume's answer where the park was over a report this stage owes
      drift.py              a body edit mid-review: the parks that defer, the owed report that outranks a deferral, and
                            the frozen prompt its resume settles once the run is back
      drift_models.py       the frozen record that route's resume hands the helper that finishes it, and the round a
                            publication lands on where a recovery decided it
      captured_drift.py     the recovery of a held drift capture on this stage, the body edit's and the drift-park
                            reply's alike
      drift_outcomes.py     the road a drift resume comes down, whose `ACK:` reply must not park and whose report
                            reply is recorded as `reported`, pending its binding, and the claim the edit is unanswered
      drift_reports.py      the report contract for a drift resume on an open pull request: nothing this road publishes
                            may be work no report describes, proved ahead of the handoff and withheld until described
      fix_reports.py        the road that holds the `CHANGES_REQUESTED` run this stage spawns itself to that same
                            contract, which is the half of the fix loop it owns
      fix_road.py           what a reviewer's change request freezes before its developer is launched: the
                            `requested_changes` road, the requirements baseline, and the report's round settlement
      captured_fix.py       the recovery of the direct round's capture, disposed with no developer or reviewer run
      fix_report_evidence.py
                            what a report with no code in it has to prove before it is recorded, what its refusal owes,
                            and the consumed-input write every park owes
      report_settlement.py  a recorded report bound to the publication the code-publication receipt names, and the
                            `report_undeliverable` park for a refusal no retry changes
      report_hold.py        the hold that keeps the reviewer off while the issue still owes a report, settling what it
                            can first and parking for what no retry settles
      report_refresh.py     the rewritten-head report debt the report hold asks once nothing else is owed: what pays it,
                            and the locked-session resume on the report-refresh prompt for a claim owed a fresh report
      report_refresh_models.py
                            the frozen record that refresh hands the owner reading its run
      refresh_road.py       the `report_refresh` road a refresh's run is launched on (`road`), and which return it
                            captures (`RefreshRoad.source`)
      report_refresh_outcomes.py
                            what a refresh run left: a `REPORT: READY` recorded, bound, and settled on the same tick, or
                            the `report_undeliverable` and agent-failure parks
      captured_refresh.py   the recovery of a held refresh's capture, disposed with no developer or reviewer run and no
                            round spent
      review_report.py      the report a reviewer is handed once nothing is owed -- the one last settled, re-read where
                            it settled -- and its refusal, parked under `report_undeliverable`
      review_comment.py     the pinned comment a review is bound to: the re-reads holding it to the records and pull
                            request the subject was resolved from, and what they carry onto the state in hand
      review_coverage.py    whether an approval still covers the subject standing when it is acted on, and a returned
                            verdict held to its subject the same way (`_verdict_still_stands`)
      review_records.py     what a reviewer round writes onto the pinned comment -- staging only -- and the reservation
                            of the whole round at its widest
      review_writes.py      the guarded commits a reviewer round's writes land through: the launch, a return's records
                            and its park, and a verdict's persistence, drop, and park
      review_evidence.py    the current verification evidence a reviewer is handed: only a record bound to exactly the
                            subject it is about to review, proved current again
      review_verdicts.py    what stages, hands over, and drops the `review_returned_verdict` record, and the room it is
                            staged against
      review_claims.py      what a returned reviewer's verification declaration earns: a minted transaction, a reuse of
                            the current evidence it was handed, or the reason it earns none
      review_disposition.py
                            the returned-verdict disposition: a returned run's verdict persisted and prepared, then
                            acted on or parked, and a waiting one finished by a later tick
      review_observations.py
                            the analytics observation of a verdict a tracked reviewer run returned
                            (`records_the_review`), named by its receipt digest
      review_handoffs.py    a persisted change request handed to the one developer it owes: the feedback post, the
                            relabel, and the launch, and whether that launch is still owed (`HandedLaunch.owed`)
      review_launch_hold.py
                            the hold a handed change request's developer launch is made behind at the run circuit
      review_launch_park.py
                            the park a handed change request's developer launch takes where it may have run and left
                            nothing to show, and what moves such a request on instead (`has_moved_on`)
      review_resume.py      the recovery of a verdict an earlier tick persisted and never disposed of, on
                            `workflow:validating` and on `workflow:fixing`, running no reviewer
      review_parks.py       the two parks a verdict takes instead of being acted on -- `reviewer_unverified` and
                            `reviewer_unrecorded` -- the funnel both take, and the park a failed squash takes
      approved_evidence.py  the evidence an approval was proved over: the proof of a claim (`refusal`), and the
                            `review_approved_evidence` record (`records`) later roads hold the approval to (`stands`)
      unverified_approvals.py
                            whether a persisted approval rests on evidence it may be acted on over
      recovery.py           the silent retry of a push race or dev timeout, both through the size gate, and the one
                            sentence a park that healed itself owes the thread
      rounds.py             the `review_round` a fix pays for on the one event `MAX_REVIEW_ROUNDS` counts, the pair a
                            reviewer-requested round closes, and the publications that spend nothing
      models.py             the frozen records several owners in this stage hand each other: the awaiting context, the
                            park clear every awaiting road takes, and the two settlements an awaiting road may take
      state.py              the pinned-state keys, park reasons, and outcome tokens they share, with the grouping of the
                            reviewer-side parks whose reply buys a fresh reviewer
```

## Inside `auto_rebase/`

- **What they share.** `models` and `state` carry only data. One context threads an attempt, and says whether it is the
  refresh's own or an earlier tick's being recovered (`recovering`): the refresh builds the first for the coordinator,
  `recovery` marks it as the second with the record the attempt left, and `recovery_holds` builds the second for an
  anchor the dispatcher holds a handler back for. `attempts` owns the list of fields one attempt's record is made of,
  the recording of its replay, and the clear that ends it; `startup` and the engine's finish write the members they
  record under the names `state` gives them. `attempt_records` owns interrupted-replay validation.
- **Parks and checkpoints.** `persistence` makes the guarded reset through git, and lands each park through
  `checkpoints`, which the clears in `snapshot` and `terminal_handoff` and the engine's recovery land through too: a
  commit on the engine's `report_commits`, decided on the attempt and its evidence. For an attempt being recovered
  `persistence` asks `engine/rewrite_landing_moved.py` about evidence an earlier finish captured: abandoned before a
  landed reset drops the attempt, and ahead of a park that keeps it, proved again over a checkout on disk or, with the
  checkout gone, abandoned in the park's own write with nothing proved. Behind a landed reset it drops the debt and the
  permission the rollback abandons through `stages/implementing/`'s owners of each.
- **The refresh's selection.** The per-tick refresh asks `refresh_selection` before either route, and that owner asks
  `frozen` alone which records hold a branch. The base-rewrite coordinator asks `refresh_selection` again behind a
  recovery that took the anchor down.
- **The gates and the start.** The coordinator asks `eligibility` ahead of `startup`, and a clean rebase goes on to the
  engine's publication, which ends an attempt it refuses through `guards`. `eligibility` hands an anchor under a label
  the refresh does not drive to `replay_cleanup`, and one whose pull request is over to `terminal_handoff`.
- **A transfer's evidence and permit.** The engine's publication and its retry take the rewrite they hand the size gate
  from `transfer_evidence`, and the retry and the recovery of a push already landed ask `transfer_permits` ahead of that
  gate.
- **How far a transfer got.** `transfers` classifies the permission an interrupted attempt left through
  `transfer_attempts` and `transfer_publication`, in the handoff values of `transfer_values`, off the exemption and the
  rewrite record `late_split/` reads and the debt and receipt `stages/implementing/` reads. The engine's recovery
  coordinator, its retry, and its landed road ask `transfers`; `replay_cleanup` asks it before a clear,
  `replay_refusals` asks `transfer_publication` about a rollback, and `landed_recovery` asks it what accounts for a
  landing.
- **The recovery.** The engine's recovery coordinator (`engine/rewrite_recovery.py`) asks `replay_cleanup` before any
  comparison, `snapshot` and `transfers` for the comparison, and `replay_refusals` and `replay_evidence` before a
  retry. The retry (`engine/rewrite_retry.py`) and the recovery of a push already landed (`engine/rewrite_landed.py`)
  read their candidate through `recovery_push`, which reads the checkout through `git/base_sync/rewrite_facts.py`; that
  landed road asks `replay_evidence` whether the attempt was made for this publication and `landed_recovery` why the
  landing may not be finished. The helpers for evidence an earlier finish captured (`engine/rewrite_landing_moved.py`)
  read the landing they prove again through `recovery_push` too, and they and the finish's recovery road
  (`engine/rewrite_finish.py`) read the issue's label as a stage through `replay_evidence`. `snapshot` decides over the
  heads `git/base_sync/fetched_branch.py` reads: a failed fetch, or a remote head that failed to resolve or named no
  commit, ends in its own abort, while a local head git would not name goes on to the comparison as none. The parks are
  kept apart by what they are about: `outcomes` for the comparison and the push, `replay_checkout_parks` for the
  checkout and a rollback, `replay_publication_parks` for whose publication or label the attempt is, and
  `replay_transfer_parks` for the permission. The coordinator, the retry, and the landed road take theirs from those
  four, and every one of them parks through `persistence`, which makes the guarded reset where the park asks for one.
  `replay_publication_parks` reads `stages/decomposition/late_relabel.py`'s answer for whether a live adjudication
  holds the label, so its stranded park never asks for a label back that guard restores.
- **Held anchors.** `recovery_holds` reads the refusals the dispatch hold releases for off `refresh_selection` and
  `frozen`, and answers a held anchor through `replay_cleanup` and `replay_publication_parks`. The dispatcher
  reaches it through `engine/dispatch_anchor.py`, and the recovery through `engine/rewrite_recovery.py` over a checkout
  whose base lag cannot be counted.
