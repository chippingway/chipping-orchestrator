# Delivery stage handlers

The stages that carry an issue from pickup to a merged PR: pickup and decomposition, the family walks that hold a
parent behind its children, the dev / reviewer / docs loop, and the two labels a PR bounces through. Each section is
one handler — its trigger, the pinned state it reads, its internal flow in the order a tick runs it, and every
transition it may produce — plus the drift hook the drift-sensitive handlers share.

The two operator-applied conversation stages are in [`conversation-stages.md`](conversation-stages.md); the labels,
per-tick flow, and pinned-state keys these handlers are typed by are in
[`labels-and-state.md`](labels-and-state.md); the compact lifecycle reference is in [`lifecycle.md`](lifecycle.md).
Which module owns each handler is in
[`../architecture/workflow-modules.md`](../architecture/workflow-modules.md) and the dispatch that reaches one in
[`../architecture.md#stage-handlers`](../architecture.md#stage-handlers); what each agent role's prompt grants and
forbids is in [`../workflow.md`](../workflow.md).

## `_handle_pickup` (no label → `workflow:decomposing` or `workflow:implementing`)
- **Trigger**: open issue with no workflow label **and no pinned comment**. What this handler does is *greet* an
  issue — the "picking this up" comment, a drift baseline over a thread it assumes nobody has worked, and the
  issue's pinned comment — so an issue that already carries one has been through it, and greeting it again writes a
  second pinned comment that is invisible from the moment it is written (`read_pinned_state` answers with the first
  authenticated one it finds) while the finished workflow in the old one goes on deciding. The dispatcher therefore
  leaves an issue whose workflow label a human removed exactly where they left it, saying so once a tick; the way
  back in is applying a workflow label by hand. The one unlabeled issue with a pinned comment that *is* answered is
  the [restart](labels-and-state.md#late-generation-state), which reaches the same two labels by projecting the
  pinned comment it already has rather than through this path's greeting, fresh state, and author allowlist. A pinned
  comment admission refuses reads back empty, as an issue nobody met does, so it never reaches this greeting: the
  [dispatch gate](labels-and-state.md#per-tick-flow-workflowengineticktick) refuses that issue first, labelled or
  not, with nothing written.
- **Input**: issue title/body/comments; `config.DECOMPOSE` (default on); `config.ALLOWED_ISSUE_AUTHORS` (required —
  startup refuses a list that names nobody).
- **Action**: an issue authored by anyone outside `ALLOWED_ISSUE_AUTHORS` is silently skipped (log only); otherwise
  post a "picking this up" comment, anchor `pickup_comment_id` and `last_action_comment_id` on
  it where the post came back with an id (the reply boundary, and the floor the bounded park ending the first agent run
  walks from) — standing the boundary there hands nobody the thread and records no delivery, so only the stretch the
  first implementing spawn's run records
  as its bounded excerpt quoted, above the newest comment it cut or 0 through the newest it quoted, counts as delivered
  feedback (`workflow/engine/thread_delivery.py`) — snapshot `user_content_hash`
  over title + body + non-orchestrator comments, then route to `workflow:decomposing` (`DECOMPOSE=on`) or
  `workflow:implementing` (`DECOMPOSE=off`) and run that stage's handler in the same tick, so an unlabeled issue's
  first tick ends inside its second stage.

The allowlist, both routes, and the one start that publishes the comment, hash, label, and pinned state in that
order all live in `workflow/engine/pickup.py`; the same-tick handler call resolves, when called, the owner the
dispatcher pairs with the label just written — `decomposition/run.py` for one route, `implementing/handler.py` for the
other.

## User-content drift detection

The drift-sensitive handlers — `_handle_decomposing`, `_handle_ready`, `_handle_umbrella`, `_handle_implementing`,
`_handle_validating`, `_handle_documenting`, `_handle_in_review`, `_handle_resolving_conflict` — run
`_detect_user_content_change` somewhere in their flow. The hash covers the issue title, body, and every
human-authored *issue-thread* comment body the filters below keep (PR-conversation comments are not in the hash). The
hash and eight filters below live in `workflow/engine/content_hash.py`; baseline handling lives in
`workflow/engine/drift.py`, the decomposition reset the pre-implementation routes take in
`workflow/stages/decomposition/drift.py`, and the frozen prompt every drift resume is answered with — on an open pull
request as much as before one — in `workflow/engine/drift_delivery.py`. Operator-command filters read the
syntax from the owners of those commands.

`_handle_blocked` runs no check, and the check itself answers an issue whose workflow label reads `workflow:blocked`
with nothing done, whoever asks: no fingerprint taken, no baseline recorded or initialized, no drift reported for a
route to act on. An issue waiting on its prerequisites is a dependency hold
([C-10](../contracts.md#c-10-pauses-and-parks)), and an edit made while it waits — a title, a body, a trusted
comment, any number of them — is compared once, on the legitimate entry to `workflow:ready` its release makes (see
[`_handle_ready`](#_handle_ready-label-workflowready--workflowimplementing)), against the baseline nothing replaced
meanwhile. Until then its decomposition records, dependency graph, and tracked children stand, nothing is told,
orphaned, split again, or run, and the parent's walk and completion go on over it (see
[`_handle_blocked`](#_handle_blocked-label-workflowblocked)). Creation-time seeding is the separate operation that
gives a split's child the baseline that entry compares against.

`_handle_in_review` is the exception in ordering: it runs the four-surface fresh-feedback ID scan FIRST and routes any
unread human comment past those watermarks to `workflow:fixing`, so the drift check that follows reacts only to
changes the ID scan didn't catch (title/body edits, and edits to existing issue-thread comments whose ids are already
below the watermark).

`_handle_implementing` and `_handle_validating` narrow the check on a PARKED tick the same way. Each freezes its one
reply batch before asking. The check still hashes the live thread, and sets a change it finds there aside where what the
park had already read — the frozen comments at or below `last_action_comment_id` — still matches the recorded baseline:
the change is then the replies', the batch's to deliver rather than a drift that resumes the developer on the whole
thread. Any other takes the drift road: a title/body edit, an edit to a comment the park had already read, or a reply
where that baseline covers comments the watermark stops short of, as behind a prompt whose excerpt left some out.
Settling the batch records `user_content_hash` through the reply it delivered. An initial
decomposition's parked tick does the same through its own read (`stages/decomposition/replies.py`, see
[`_handle_decomposing`](#_handle_decomposing-label-workflowdecomposing), step 2): a reply past the boundary resumes
the decomposer session that parked rather than retiring it for a fresh decomposition.

Every drift road is frozen the same way the batch is, and bounded differently.
`drift_delivery._drift_resume_prompt` reads the
thread ONCE, renders the resume prompt from that read, and carries the `prompt_delivery` record of it through the run —
`_ImplementingDriftRun.delivery`, `_ValidatingDriftRun.delivery`, `_ConflictResumeRun.delivered`, and
`_DriftResume.delivery` — so what the developer was quoted and what the
issue may mark answered are one fact. What differs is the excerpt: a drift resume quotes the WHOLE thread, so it is
capped at 4000 characters like every other whole-thread prompt, while the reply batch quotes only the replies past
the park's watermark and is deliberately uncapped (`resume_batch._UNBOUNDED_EXCERPT`). A cap there would record an
omission and leave the omitted reply out of the followup, which quotes only replies the record names fully delivered;
uncapped, each nonempty reply the batch may deliver reaches the followup whole.

`in_review` is the one road whose prompt reads a SECOND surface, and
`drift_delivery._pr_drift_resume_prompt` freezes both into the one record. The pull request's unread conversation is
quoted entire below the bounded thread and recorded uncapped for the same reason the reply batch is — every comment
an agent may be shown reaches the prompt whole. The two halves stay apart in the
record because they answer different cursors and because only one of them is bounded. An outsider's comment is kept
as a refused entry rather than dropped: that reading owed it to no reader, so the watermark carry may cross it, and
with nothing recorded that walk would have stopped on it.

The rules below follow from the frozen record, and they are the general rules for feedback a prompt is settled by
— on either surface it may quote — rather than anything specific to a body edit:

- **The excerpt bound decides the mark.** Where there is one: a comment the drift resume's 4000-character excerpt
  dropped reaches no prompt, so the issue-thread watermark stops below it and it stays deliverable by the scan that
  owns it. The uncapped reply batch drops nothing and so holds nothing back. The requirements revision
  the settlement records still covers the whole read, because that field is the comparison point a later edit is
  measured against and stopping it short of the drop would re-open the same resume, on an identically bounded prompt,
  every poll.
- **A comment that arrives after the freeze is unread.** Nothing between the freeze and the settlement re-reads the
  thread, so a reply written while the agent is out is neither quoted nor crossed — and the revision recorded leaves
  it an edit for the next tick. The bounded walk an announced park takes afterwards stops below it for the same
  reason.
- **Only a run started on the prompt settles it.** The record is settled after the run and only for an outcome that
  counts the input as delivered: a shutdown kill, a live pause, and a launch the run circuit refused consume nothing,
  while a push, an `ACK:`, a timeout, and a question park all do. Delivery is not resolution — the park's reason says
  what is wrong with the answer, not with the input. Each of the three returns before the road writes anything behind
  the run (`_ignore_if_never_invoked`, `_ignore_if_interrupted`, and the live-pause flag), so a withheld run settles
  no watermark and no drift baseline. What the run circuit wrote for itself stands: a spent allowance's
  `agent_run_limit` park changes the park flags.
- **Only a cursor ONE reading can vouch for is settled.** Every drift road settles `last_action_comment_id` and the
  delivered stretch, the issue thread's own, for exactly what its prompt quoted there. `pr_last_comment_id` is nobody's
  settlement to write: it spans both IssueComment surfaces, and the one record that covers both — `in_review`'s — reads
  them a moment apart, so a comment landing on the surface read first, after that read, is in neither half while an id
  above it on the other surface is in one. That cursor is derived by the park carry instead, which re-reads both
  surfaces at one moment (see `_handle_in_review` below). `pr_last_review_comment_id` and `pr_last_review_summary_id`
  never move on any drift road, because no drift prompt quotes an inline review comment or a review summary — a road
  that crossed them would hide a reviewer's words from the `workflow:fixing` round that exists to deliver them.
- **That settlement is what records the new baseline.** `user_content_hash` moves with the prompt that answered the
  edit, and on the three roads that stage nothing ahead of the run it moves with nothing else: a deferral or a
  refusal park records none of it, and an edit no prompt has carried is still an edit on the next tick. `in_review`
  is the exception, and only for the hash: it stages the refreshed value with the marker saying the issue owes
  `workflow:validating` a move, because the two may never become durable apart (see that handler below). The
  comments are never staged there either — a withheld run leaves every one of them unread.
- **A route that invokes nobody settles nothing.** `_handle_documenting`'s drift unwind changes a label and resets a
  worktree; no agent reads anything, so no watermark moves. It records the requirements revision alone, and that
  record is about the reroute rather than the conversation: it says this stage has already answered the edit with a
  relabel, so the next poll does not announce the same one again. The comments that moved the hash stay unread for
  the reviewer the relabel hands the issue to, and for the fix round behind it.

A drift resume is launched on the drift road, frozen over that very reading
(`workflow/stages/implementing/drift_road.py`): the requirements revision the run's report is stamped with -- the one
its prompt fingerprints, which is also what a rotated, retired, or poisoned session's fresh spawn is re-grounded
with -- the watermarks its settlement advances, beside the commands a retry consumed, and the records its stage's
accounting is read off. So does every reply that remains the drift resume's continuation: the reply `validating`
reads as the rest of a drift park or an owed report, and the reply a `resolving_conflict` park owing a report is
answered with. A run that finished on its report is captured as it returns, where the capture is not refused for that
report or for room on the comment, and the capture moves nothing else: a
return a live hold, a lost write, or a restart kept from its disposition settles no baseline, delivered input,
park, round, or approval merely because the run came back. Its report is handed to the delivery as the capture's
transfer, which carries none of that input onto the report, and the dispatcher's
[captured-completion recovery](#the-captured-completion-recovery-every-dispatch) finishes a held one with no developer
run: it stages what the resume's tick settled -- the frozen reading's watermarks, which record its revision as the
baseline, never a newer one -- and answers the run through the stage's own drift disposition, on the round that stage
counts, resets, or hands on. An edit or a reply landing while the capture waits moves the requirements, and the
capture is retired rather than its report restamped; the next tick answers that edit afresh. A dependency hold is
waited through, its deferred baseline untouched. A park that hands the report to nobody -- an `ACK:` or a question
on `implementing`, a loose tree beside a report alone, a rebase left mid-flight -- withdraws the capture first.

`_handle_fixing`, `_handle_question`, and `_handle_discussion` deliberately skip the drift check. `_handle_fixing`
refreshes `user_content_hash` itself once it has consumed the PR-side feedback; `_handle_question` and
`_handle_discussion` run their own conversation flows on an operator-applied label nothing routes into, so rerouting
an edited issue to `workflow:decomposing` would take it out of the conversation a human deliberately put it in.

Non-human content is filtered eight ways:

- pinned-state comments by `PINNED_STATE_MARKER`;
- orchestrator-posted comments by `_ORCH_COMMENT_MARKER` (an HTML comment embedded via `_with_orch_marker`, invisible in
  rendered Markdown, survives id-cap eviction);
- legacy orchestrator comments by id from `orchestrator_comment_ids`;
- third-party Bot/App accounts (Dependabot, Renovate, CI bots) via GitHub's `user.type == "Bot"` structural flag;
- a bare `/orchestrator continue` operator command via `_is_bare_orchestrator_continue` — it is an operator control, not
  requirements content, so it must not shift the hash and route the nudge through drift handling instead of the stage's
  intentional session-limit retry (a comment carrying the command *alongside* genuine guidance is not bare, so it still
  shifts the hash);
- a bare `/orchestrator add-agent-runs N` command via `run_grant_request._is_bare_command`, for the same reason and
  one of its own: the dispatcher answers that command and then hands the **same tick** to the stage below, so a hash
  counting it would meet the handler as a body edit nobody made — `validating` would resume the developer on "the human
  edited the issue" instead of running the reviewer round the issue stopped mid-way through. Guidance beside the
  command is requirements here too, so it is not bare, it shifts the hash, and the drift road carries those words to
  the agent;
- a whole-comment `/orchestrator authorize-oversized <commit>` via
  `messages._authorized_oversized_candidate`, for the same reasons: it is an operator control, and
  the tick that reads it hands the **same issue** straight on to the stage the authorized publication continues at,
  so a hash counting it would meet that stage as a body edit nobody made — resuming a developer over the very commit
  an operator just authorized. Only the whole comment is the command, so a paragraph containing the line is
  requirements text, shifts the hash, and reaches the developer as the guidance it is;
- untrusted authors via `github.comments.is_trusted_author` against `ALLOWED_ISSUE_AUTHORS`, so an outsider's
  comment cannot shift the hash and re-trigger drift on a public repo.
  The same trust helpers filter conversation excerpts. In `workflow/engine/prompt_context.py`, `_recent_comments_text`
  renders the decomposition excerpt when that stage reads a thread live; the question stage's full prompt calls
  `_thread_text` over its own read, the one its watermark moves off. A fresh documentation pass
  renders the conversation captured by `IssueRequirements`. A decomposition triggered by a parked issue's edit or a
  `retry_cap` continuation quotes and settles its frozen read through `_thread_delivery`.
  The implementing fresh spawn, the validating reviewer round, and drift resumes
  use `_delivered_thread` to render the text and record which comments it contains. Drift on an open pull request
  also uses `drift_delivery._delivered_pr_conversation`. The `discussion` stage calls `_thread_text` directly
  over its own thread snapshot, retaining the orchestrator's own comments
  by recorded `orchestrator_comment_ids`, since that stage's full-context prompt rebuilds a conversation the
  orchestrator is half of (see
  [the trust boundary](../security.md#comment-trust-boundary-allowed_issue_authors)); the awaiting-human resume paths
  that quote new
  replies directly (`filter_trusted` in the implementing, validating, documenting, resolving_conflict, question, and
  discussion resumes, and `prompt_delivery`'s classification in the initial decomposing resume) plus the
  auto-rebase-park retry-unpark in `_sync_pr_worktree_to_base`; and the
  four-surface
  PR-feedback scans driving the `in_review` -> `workflow:fixing` route, the fixing dev-resume, and the `/orchestrator
  continue` batch replay (`filter_trusted` in `_scan_fresh_pr_feedback`, the drift-resume PR-conversation block,
  `_rescan_fixing_feedback`, and `_reconstruct_pending_fix_batch`). On every awaiting-human resume — and the
  auto-rebase retry-unpark — the filter runs on the whole `comments_after` batch up front, so it gates the non-empty
  check, the quoted follow-up, the consumed-watermark advance, and — in `workflow:validating` — the `/orchestrator
  add-review-rounds` review-cap command and the reviewer-respawn nudge; an untrusted comment resumes none of those
  sessions and does not advance the watermark (it is re-filtered on each later tick, never marked consumed). On the
  `workflow:implementing` and `workflow:validating` human-reply resumes that batch is frozen ONCE, by
  `implementing/resume_batch.py`, and the park-reason decisions, the quoted follow-up, and the settlement all read it;
  the initial `workflow:decomposing` resume freezes its own the same way (`decomposition/replies.py`), and its drift
  check reads that read too.
  Beside the trust filter it drops the orchestrator's own comments by recorded id and refuses a body carrying
  `<!--orchestrator-comment-->` that the id ledger cannot vouch for — the marker is text anybody may paste, and the
  token's login may be a human's. The pinned state comment is left out by its id, never by the
  `<!--orchestrator-state` marker, so a human reply quoting that marker is a reply. The same read supplies the
  conversation a FRESH spawn is re-grounded with, through the same classification (our own recorded comments stay in
  it), so a retired session's spawn is not handed a comment minutes newer than the batch the settlement records. The
  `/orchestrator continue` that renews a spent spawn budget on a `retry_cap`-parked `workflow:decomposing` or
  `workflow:implementing` issue is read through the same filter (`filter_trusted` in each stage's
  `retry_cap._trusted_replies`), so what buys an agent run there is a trusted account's word and nothing else. The
  `/orchestrator add-agent-runs N` that widens a spent LIFETIME agent-run allowance is filtered in the one place it is
  read — the dispatcher's own hold, `run_grant._lifts_the_park` — for the same reason, and an untrusted request earns no
  receipt either ([the run ledger](labels-and-state.md#pinned-state)). An untrusted comment therefore neither shifts the
  drift hash, sets a pending-fix bookmark, routes `in_review` to `workflow:fixing`, resumes an awaiting-human decomposer
  / developer / reviewer / question / documenting session, retries a parked auto-rebase, satisfies the `/orchestrator
  add-review-rounds` review-cap command, renews an exhausted spawn budget, buys an issue past its lifetime agent-run
  ceiling, authorizes an oversized committed candidate to publish unsplit, nor reaches any agent prompt.

`_detect_user_content_change` durably persists the baseline on its FIRST encounter via `gh.write_pinned_state`, so an
early-return tick cannot silently absorb a later edit as the new baseline. Where a stage recorded a reading it acted on
without consuming any of it as `observed_user_content_hash` — a late adjudication carrying on over a quiet reading of
an issue with no baseline — that first encounter compares against the observed reading instead: the current value is
persisted only where it still matches, and is otherwise reported as drift. A child an ordinary split
created carries the baseline its seed recorded off the create's answer (see
[`_handle_decomposing`](#_handle_decomposing-label-workflowdecomposing), step 7), so the first check it meets —
`_handle_ready`'s, since nothing asks while it waits on `workflow:blocked` — compares against what it was created
saying; one the split's recovery seeded — an adopted one included — carries none, and nothing records one for it
while it waits. A late split's child carries the same off its own create — its budget among what it was created saying
— and one a resumed walk seeded, recorded by an earlier pass or adopted by its receipt, carries none (see step 3).
`_handle_ready` is the one check that does not take such a child's first reading as its baseline: a split's child
carrying neither reading is rerouted to `workflow:decomposing` there, before anything implements (see
[that handler](#_handle_ready-label-workflowready--workflowimplementing)). A recorded baseline, or the observed
reading standing in for one, is compared against the one current fingerprint and nothing else: a value no current
reading of the thread reproduces — whatever producer wrote it, one that counted a bare `/orchestrator continue`
included — is drift, reported for the route below to answer and left as recorded, never recognized as an earlier
spelling or rewritten in the current one. A parked tick's narrower check (above) holds the park's answered reading to
the same one fingerprint. On drift the action depends on lifecycle position:

- **`workflow:decomposing`** — handled inline at the top of `_handle_decomposing`: post a `:pencil2: issue content
  changed` notice naming any children the reset orphans, then drop `decomposer_session_id`, wipe `children` /
  `dep_graph` / `expected_children_count` / `split_ledger_sealed` / `split_attempt` / `split_rationale` / `umbrella`,
  and clear park flags, so a tick that dies between the two detects the edit again. The same tick then goes on to
  re-spawn the decomposer against the updated body, unless the `DECOMPOSE` kill switch (that handler's step 4) or a
  refusal or hold in its step 5 takes the tick first. On a parked tick the edit is measured off the tick's one frozen
  read (see that handler's step 2): a reply past the park's boundary is no edit and resumes the locked session instead,
  while a changed title, body, or already-read comment resets — a reply beside it included, which the fresh decomposer
  reads in its conversation, rendered off the same read — and the baseline it ends on is that read's fingerprint,
  recorded by the fresh run's settlement rather than by the reset, so a run that never read the edit leaves it owed.
  An issue standing on a `retry_cap` park is held one step ahead of this (see that handler's step 1): the re-spawn it
  falls through to is exactly the spawn that park refused, so the edit waits with everything else the issue carries
  until a human continues it. The continuation moves no reply boundary, so every tick spending the attempt it bought
  measures the edit off a frozen read of its own the same way, and the replies that park held reach the fresh
  decomposer whole.
- **`workflow:blocked`** — nothing: the hold is answered only by its release, and the edit is `workflow:ready`'s to
  compare (above).
- **`workflow:ready` / `workflow:umbrella`** (no implementation has started) — route back to
  `workflow:decomposing`: the umbrella's `_route_parent_drift` takes the same state-wipe
  (`_clear_decomposition_manifest`) and notice (`ready_notice.changed`), plus a label flip to
  `workflow:decomposing`. `workflow:ready` takes the same reset as a guarded checkpoint instead, landed with its
  `ready_reroute` marker before the relabel and the notice behind it, so a lost answer is finished from the marker
  rather than read as unchanged, and the notice is said once, found again by its receipt (see
  [`_handle_ready`](#_handle_ready-label-workflowready--workflowimplementing)).
  `decomposer_agent` is preserved across this transition so a mid-flight `DECOMPOSE_AGENT` env flip cannot retarget an
  in-flight issue. Any previously-tracked children are listed in the notice as ORPHANED — the
  orchestrator no longer tracks them, so the operator must close any that no longer apply. On an umbrella a late
  split made, what the check compares against is the baseline the late adjudication recorded when it last consumed a
  reply — frozen off the reading that reply arrived in, and durable before the split's handoff — so guidance a
  developer revision already answered is not an edit here, while a comment or edit written after that reading is. An
  issue that had no baseline and consumed no reply carries the reading the adjudication went on over as
  `observed_user_content_hash`, which this first check compares against, so a comment or edit written while the
  adjudicator ran is an edit here too.
  Neither reset touches a late split's generation, which is not manifest tracking: its register, its snapshot, and
  `late_consumers` survive whole and go on naming the orphans, so the umbrella the re-decomposition leaves still
  proves that ref against them
  (see [what the terminal waits on](#_handle_umbrella-label-workflowumbrella)). The orphans are never adopted,
  relabelled, or reopened. Nor does either reset touch the `late_ancestry_*` group, which is what the re-derived
  manifest's children are seeded from: the split that answers the reroute asks which late lineage they inherit
  (`late_split/provenance.py`, see [inherited lineage](labels-and-state.md#late-generation-state)) before it creates
  one, and seeds each one level below the parent under the same root rather than as a fresh root at depth 0. Only a
  replacement pointed at the ref the parent's own split holds joins `late_consumers`, and it joins in the write that
  records it in `children`, so the ref is kept for it as well as for the orphans. A lineage the record cannot prove,
  a parent already at `MAX_LINEAGE_DEPTH`, a snapshot the parent's own ledger cannot say is held or released, or
  one held with no recorded base parks `replacement_lineage_unproved` with no child created (see
  [its contracts](../workflow/roles.md#what-an-ordinary-re-decomposition-holds-its-children-to)).
  The reset drops the discarded manifest's `split_attempt`, so no child it left behind is adopted into the next split,
  after writing those children — any unrecorded one found by its receipt — onto `late_consumers` as orphans. Both
  resets drop its `split_rationale` too, so the residual scope that split kept for the parent — which a parent on
  `workflow:ready` still records once its children are done — never reaches an implementation the re-derived
  manifest leads to.
- **`workflow:implementing` / `workflow:validating` / `in_review` / `workflow:resolving_conflict`** (a dev session
  exists and possibly a PR) — post a `:pencil2: issue body changed; resuming dev session` notice (on the issue for
  implementing/validating, on the PR for in_review/resolving_conflict), resume the locked dev session with
  `_build_user_content_change_prompt`, and route the result through `_post_user_content_change_result`. All four take a
  frozen delivery record and settle it after the run, for every outcome that reached an agent and for none that did not.
  Three of them freeze `_drift_resume_prompt` — the bounded issue-thread excerpt alone. `in_review` freezes
  `_pr_drift_resume_prompt`, which is that same excerpt plus the pull request's unread conversation quoted entire below
  it (`_drift_unread_pr_conv`, read before the notice this road posts on that surface), and records the two apart, and
  settles only the half one reading can vouch for: `last_action_comment_id`, the delivered stretch, and the requirements
  revision. `pr_last_comment_id` spans both surfaces and this record read them a moment apart, so it is left to the
  watermark carry, which re-reads both at one moment, crosses exactly the ids the record names, and stops at the first
  it cannot; `pr_last_review_comment_id` / `pr_last_review_summary_id` never move, since no prompt on this road quotes
  an inline comment or a review summary. An outsider's PR comment reaches neither the prompt nor the delivered half of
  the record — it is retained as a refused entry, which is what lets that carry cross it.
  Whatever the excerpt bound dropped, and whatever landed while the agent was out, is in neither record and is still
  unread on the next tick. On `workflow:implementing` an **unspent `retry_cap_continued`** outranks the recorded session
  and sends the edit down the no-session road instead (park cleared, nothing recorded, fall through to the gated fresh
  spawn, which builds its prompt from the body the human just wrote and settles that): an issue parked on a spent budget
  sits there for as long as it takes somebody to answer, so the requirements move under it, and what the continuation
  bought is one fresh spawn — the only run the budget counts. Resumed, the agent would run on the human's attempt while
  the grant stayed on the issue, ready to buy a second run nothing charged.
- **`workflow:documenting`** — route back to `workflow:validating` (no docs spawn) — see the handler section below.

Result routing in `_post_user_content_change_result`:

- a shutdown-`interrupted` resume short-circuits before any branch below: the helper self-guards (returns `"parked"`
  without posting, parking, or pushing) and the drift callers in turn bail WITHOUT writing pinned state (in_review /
  resolving_conflict guard ahead of the helper via `_ignore_if_interrupted`), so nothing of the killed run's
  disposition is recorded and the next process retries it;
- a clean pushed fix hands straight back to `workflow:validating` from every stage that runs the drift resume; from
  `workflow:implementing` the drift path publishes through the shared committed-work seam, so the size gate measures
  the resumed commit before `_on_commits` opens/pushes the PR;
- on `workflow:validating`, `in_review` and `workflow:resolving_conflict`, where the caller names what its resume was
  `handed`, a commit this run made is held to the developer report contract (`validating/fix_disposition.py`): the
  report is recorded as `developer_report_delivery` BEFORE the size gate reads the candidate, under that stage's route
  and the requirements revision that caller handed it — on all three the fingerprint of the read its own prompt was
  built from, which is also the baseline that read's settlement writes — never the baseline as it stands when
  publication succeeds. Once the push lands the caller writes
  its own bookkeeping — on `in_review` the relabel too, on `workflow:resolving_conflict` the counted round and its
  relabel —
  and only then binds the report to the publication the code-publication receipt names, settling through the
  [reconciliation](#the-developer-report-transaction-every-dispatch) on the same tick
  (`validating/report_settlement.py`). The pull request, its description, and the issue are all read again by number
  first: the description says whether a report VERIFIED on that very body would cost the pull request its closing
  reference and attribution, and the reconciliation proves the requirements over the fresh issue, since the one the
  tick holds was fetched before the resumed run and a title or body edited during it exists only on the new object.
  A run that completed and committed with no usable report parks under `report_undeliverable` with nothing pushed,
  under a notice naming what this road withheld: the pull request stays open on the commit it already carried, which
  is what the same park says nothing was opened of on the implementing seam.
  A run that did NOT complete is parked the same way and publishes the same nothing. The engine exempts an
  incomplete run from the report contract — a nonzero exit, a provider refusal and a launch nothing invoked are
  failures other roads answer, and on the roads that exemption serves nothing is published either way — but this
  road publishes, so a commit pushed for such a run would reach the reviewer with no account of it anywhere and no
  session left to ask. The park says so in its own words rather than the engine's, which speaks for a developer
  that finished and declined to report. A run an account quota stopped records the same debt and undescribed work
  but parks as the session limit instead, through the shared question park, since the quota and its reset are what
  the operator waits out and the missing-report park would refuse the bare continue that retries the run;
- a no-commit reply whose clean HEAD is strictly ahead of the remote PR branch (a fix a prior parked / interrupted run
  committed but never pushed) is published through the push tail and counted as a pushed fix
  (`validating/stranded._stranded_evidence`), ahead of the ack check — EXCEPT on the requirements-drift road,
  where such a commit is work no report on the pull request describes: there it stays unpublished and the
  undescribed-work flag goes down for it, so the reply keeps its own road as an ack or a question while the review
  hold behind it asks a human for the report. Which run left the commit decides nothing; a reply that IS a report
  publishes it, since a report written over the branch as it stands describes it too;
- on those same three stages a no-commit reply ending on a report outcome is `"reported"`: the report is recorded and,
  behind the caller's bookkeeping, bound to the head the pull request already carries only where the code-publication
  receipt and the checkout both name it (`report_settlement._binds_the_delivery`), needing no commit, and routed
  as an ack is. The tree is proved clean first, as every publication's is: a report over loose work describes
  something the pull request does not carry and could never settle, so the run parks on the tree with nothing
  recorded, and the reply resumes the session to finish and report again — the drift prompt
  asks for a report whenever the report has to change to answer the edit, so parking it as a question would stall a
  developer who finished;
- a reply that pushes nothing is otherwise treated as an ack ONLY when it carries the explicit `ACK: <reason>` marker
  the resume prompt instructs the dev to emit when existing work already satisfies the edit and nothing its report
  says has to change;
- any other such response falls back to `_on_question` and parks awaiting human. A run that left a tool step unfinished
  without timing out comes here even if its HEAD moved, since nothing it left is published and its backend hands over
  [no final message](../architecture.md#agent-subprocess-agentsrunnerrun_agent) to carry the marker.

Whichever of those ends the tick, the reviewer on `workflow:validating` is held until a report recorded there is
confirmed on the pull request — the report hold in [`_handle_validating`](#_handle_validating-label-workflowvalidating)
step 3 — and an edit or comment landing while the agent is out leaves the report owed rather than stamped with it,
for the next drift resume to answer with a report of its own.

Per-stage specifics:

- For **`in_review`** drift, the "pushed", "ack", and "reported" outcomes all reset `review_round` (a drift
  invalidates the prior approval) and bounce directly back to `workflow:validating` — a pushed head without waiting
  for its report, since the approval is stale either way and it is `validating` that holds the reviewer for it. The
  drift block also captures unread PR-conversation comments past `pr_last_comment_id` BEFORE posting its notice:
  the prompt quotes those its delivery record admits, and that record names the refused ones beside them, so the
  watermark carry afterwards may advance over both ([what that carry is handed](labels-and-state.md#pinned-state)).
- For **`workflow:resolving_conflict`** drift, ONLY the "pushed" outcome relabels back to `workflow:validating` (with
  `review_round=0`, `conflict_round` bumped). Ack, "reported", and parked outcomes stay on
  `workflow:resolving_conflict` — the rebase work is still unfinished, and the next tick finds the branch on its base,
  or rebases it, and hands it on. The resume is `handed` this stage's route and the revision its frozen record
  fingerprints (`conflicts/resume_reports.py`), so what the session returns is the report the pull request gets —
  recorded ahead of the gate, bound to the head the push left once the round is counted and relabelled, or to the
  head the pull request already carries for a report alone — and see
  [_handle_resolving_conflict](#_handle_resolving_conflict-label-workflowresolving_conflict) for the recovery of
  each window between the record and its settlement. A park this road takes writes no `requirements_drift_open`:
  its reply is this stage's own road, which reads the report the issue owes for itself.
  Three outcomes short-circuit BEFORE `_post_user_content_change_result` and return
  WITHOUT writing pinned state, in this order: a launch the run circuit turned away
  (`_ignore_if_never_invoked` — the refusal it recorded where it was decided is the whole of what the tick says, and
  a disposition reached anyway would park in the name of a process that never started), an `interrupted` resume
  (shutdown sweep killed the run mid-flight; the shared helper also self-guards on interrupted as a backstop,
  returning `"parked"`), and a mid-run `paused` / `backlog` (`_paused_during_agent_run`). None of them settles the
  frozen record, and nothing on this road is staged ahead of the run, so the next process re-detects the same edit and
  re-runs the drift resume. This road reads the issue thread and nothing else, so its
  settlement moves `last_action_comment_id` and the delivered stretch alone, and every pull-request surface stays
  unread for the round that owns it.
- For **`workflow:implementing`** drift, the resume runs only when a `dev_agent` command is pinned and no
  `/orchestrator continue` grant is waiting unspent on the fresh spawn it bought; a `dev_session_id` standing with no
  `dev_agent` is no session. With recovered commits past base but no session the handler parks (whoever left them,
  nothing says they answer the edited body). With no session, no recovered commits, and `awaiting_human=True`, park
  flags are cleared so the fresh-spawn branch fires
  this tick against the updated body. Clearing that park records NOTHING — not the watermark and not the baseline:
  the pre-session road hands the edit on (`state._EDIT_OWED_BY_THE_SPAWN`) and the fresh spawn settles both, against
  the conversation its own `_build_implement_prompt` quoted and only once that run counts as delivered. So a spawn
  the retry budget refuses, an interrupted one, and a live pause each leave the edit exactly as they found it, and
  the `/orchestrator continue` that buys the refused spawn answers the same edit rather than one nothing still calls
  new. The `stale_recovered_work` refusal records nothing about the edit either, since nothing ran — but it does
  record ITSELF, as a durable `park_reason`, which is the only thing that tells the next tick its own sentence from
  one still owed. Announced once, it then stands down: the road recognizes its park and falls through, so the reply
  it asked for reaches the awaiting-human resume that delivers and settles it, and the quiet `agent_timeout`
  recovery cannot publish those commits behind the operator's back (the reason is no longer `agent_timeout`). A park
  standing for any OTHER reason hears the refusal, which supersedes it: what the issue waits on now is a decision
  about the commits.
- For **`workflow:validating`** drift, the handler defers to the awaiting-human branch when `park_reason` is
  reviewer-side (`reviewer_timeout` / `reviewer_failed` / `reviewer_usage_limit` / `reviewer_cyber_policy`, and a
  returned verdict's `reviewer_unverified` / `reviewer_unrecorded` park — `state._REVIEWER_SIDE_PARK_REASONS`): a
  "retry" reply after a reviewer failure, or to a verdict whose round the reviewer has to redo, must re-spawn the
  reviewer, not the dev. The two verdict parks and the two provider-stop parks never retry themselves, so an edit
  under one nobody replied to — or, under a provider-stop park, nobody answered with `/orchestrator continue` —
  leaves the park standing and waits
  for the reviewer that reply buys. A deferral delivers the edit to nobody, so it records nothing about it — no
  watermark and
  no baseline. What it does record is `validating_reviewer_owes_a_round`
  ([pinned state](labels-and-state.md#pinned-state)), since the park is gone before that round runs and the edit would
  otherwise take a later tick down the developer's road ahead of the retry the park was taken for. The road that clears
  such a park into a round writes the same note, with the
  value saying a REPLY bought the round rather than a recovery releasing one — and a deferral never writes over a
  claim already standing, or the round would be left with nothing to record. The round that runs drops the note and
  records what bought it — the retry reply or the operator's grant — off the one read its OWN prompt was
  rendered from (`reviewer.py`), whether or not the park outlived the tick that cleared it, while a launch the run
  circuit turned away records neither, so an edit no prompt
  has carried is still an edit on the tick after this one. The cap's `/orchestrator add-review-rounds` is the one
  control road recording anything of its own, and only where the comment IS the command and nothing else
  (`awaiting._is_bare_command`, the test `/orchestrator continue` and `/orchestrator add-agent-runs` are held to):
  THAT COMMENT's words as read when it answers the command on the thread, since a grant nobody can act on must not
  come back forever, while every other comment in the batch goes into the record as an omission — the requirements
  those words arrived beside stay the round's to record, and guidance somebody wrote below the command is nobody's
  to cross. A command written INSIDE a comment of guidance records nothing at all: crossing it would cross a head
  no prompt here carried and the bounded round a grant buys may never quote, so the whole comment stays unread and
  that round delivers and records it. A command the mark is held below outlives the cap it answered — the batch a
  LATER cap freezes reaches back below it and carries the same words again — so the grant records the comment it
  was written for (`review_cap_granted_comment_id`), beside the round reset and in the same write, and reads a
  command that record already names as no command at all (`awaiting._cap_command_to_answer`). Beside rather than ahead
  of the reset because the two have to be durable together: a launch the run circuit refuses keeps the notice and
  discards both ([the review-cap grant already honored](labels-and-state.md#pinned-state)). The invalid-argument
  refusal is the other shape — its write follows its post, so the post standing above the command is what keeps it
  from saying the same thing on every poll. A command written later carries an id of its own and is new either
  way. A
  reviewer-side park's retry records none of the reply as read — the reply is the round's to read, under
  the round's own excerpt bound, and one that bound cut short must stay unread for the scan that owns the issue
  thread rather than be marked delivered out of the unbounded batch a park froze for a developer prompt.
  One thing outranks the deferral in both shapes: a report this stage still owes its pull request. No reviewer runs
  behind that debt, and the record it is owed was written against requirements a reply has already moved — which
  the reconciliation stands down on until a resume answers the edit — so the edit takes the developer's road, those
  words are delivered and recorded there, and the note stands for the round behind it.
  Where the resume does run, `_finish_validating_drift` settles its frozen
  record before the result handler posts, pushes, or spends a round, and the requirements revision that record
  fingerprints is what the run's report is stamped with: the drift check's own hash was taken a moment earlier, and
  a reply landing in between is in the prompt and in the settled baseline, so a report stamped with the older value
  would be held against requirements its own prompt contained. Both review stages name
  what their resume was `handed`, so the report contract above runs for each: a resume ending PARKED records
  `requirements_drift_open` beside that park, which is what makes the reply clearing it the rest of this resume
  rather than an ordinary fix, and any outcome that answers the edit drops the claim again. The report a `"pushed"`
  or `"reported"` outcome recorded is bound and settled AFTER the stage's own bookkeeping — the round bump and the
  pinned write here, the relabel on `in_review` — so no tick ever finds a settled report beside bookkeeping a crash
  could still lose, or a settled report beside a label still claiming the approval the edit made stale.

On `workflow:implementing`, `workflow:validating` and `workflow:resolving_conflict` the hash is re-persisted by the
settlement of the prompt that answered the edit and by nothing else, so a single edit triggers exactly one re-route
once something has read it, and a tick that delivered nothing leaves it for the next one. `in_review` stages it
ahead of the run beside the marker saying the issue owes `workflow:validating` a move, since a write that made one
durable without the other would leave an approval standing over requirements nobody has reviewed — and the
short-circuits that persist no pinned state discard both. The `documenting` unwind stages it ahead of its notice and
persists it with the write its tick ends on, a park's or the one behind the relabel, because there it is the claim that
this stage has already rerouted rather than a claim that anybody read anything; a checkout refused behind that notice
leaves it unwritten ([step 4](#_handle_documenting-label-workflowdocumenting)).

## `_handle_decomposing` (label `workflow:decomposing`)
- **Trigger**: each tick while the label is `workflow:decomposing`.
- **Input**: issue + comments + pinned state (`decomposer_agent` / `decomposer_session_id`, `decomposer_correction`,
  retry-budget keys, `children`, `dep_graph`, `expected_children_count`, `split_attempt`, `split_rationale`,
  `umbrella`).
- **Internal flow** — At entry, `_replay_owed_notice` posts and records any outstanding [`retry_cap`
  notice](labels-and-state.md#the-retry-budget). The tick then checks for late adjudication.
  0. **Late adjudication route.** Behind only that replay, and before every step below it, the tick asks which of the
     two questions wearing this label it is about (`_late_adjudication_owns_the_tick`). An issue whose record carries
     a live late generation is not waiting to be decomposed — its implementation is committed and was measured past
     the ceiling — so the whole tick belongs to the late coordinator (`late_coordinator.py`) and no step below runs,
     no scratch worktree is created, and the initial decomposer is never spawned. The coordinator is asked on *every*
     tick rather than only on the ones that look late, because its own first steps are the reconciliations an earlier
     tick left owed — a park notice a refused comment stranded, an owner read nobody could take — and those are owed
     by exactly the records the gates below would route past. On an issue that never entered the size gate it costs
     one pinned read that has already happened and answers immediately. See the [late adjudication prompt and
     outcomes](../workflow/roles.md#what-a-late-adjudication-is-asked-and-what-it-may-answer).

     A replay the base refresh's auto rebase handed to this adjudication reaches the route with its attempt already
     retired (`workflow/engine/rewrite_takeover.py`): the refresh hands it over on the tick the gate routes it, and
     the dispatcher hands over one a crash or an earlier build left pinned beside the generation ahead of its anchor
     hold, with the attempt's own park, so no relabel and no edit of the pinned comment stands between the issue and
     its adjudication. A reply that only asked the attempt's park, or the refresh's road, for a retry is recorded read
     in the write that spends it (`workflow/engine/rewrite_replies.py`) -- or, for one written to the attempt's notice
     after a handoff whose tick was lost, by the dispatcher ahead of this route's first reading of the thread -- so the
     coordinator never meets an operator's retry as guidance and resumes nobody over it; a reply that says more is
     guidance, handed to the developer as any is. A park neither the attempt's nor this route's own survives the
     gate's route and the handoff, and holds the route at the dispatcher until a trusted reply stands past the shared
     watermark, rather than
     letting a verdict's park replace it. The coordinator then adjudicates the replay like any other candidate
     measured past publication, and the human's decision on it is the only thing that publishes it (see
     [Base refresh](labels-and-state.md#base-refresh)).

     The spent spawn budget's park is asked inside that route as well as below it, because the two questions wearing
     this label reach an agent by different roads. A live generation standing on `awaiting_human` +
     `park_reason="retry_cap"` is held by `late_retry_cap._park_owns_the_tick`, behind only the reconciliations
     above and the live-generation gate: the tick ends there having proved no frozen pair, re-marked no pull
     request, read no thread as an answer to a question about the requirements, spawned nothing, and written
     nothing. What lifts it is the same trusted `/orchestrator continue`, buying the same single attempt, spent at
     the same gate in front of the adjudicator's own spawn. The refusal that TAKES that park is staged through the
     late park owner, so the generation, the frozen candidate, the hold's record of the pull request, and the
     sentence the thread is owed (`late_park_notice`, not `retry_cap_notice`) all land on one write before a word of
     it is posted — and the redelivery, the already-posted reconciliation, and the audit phases are the ones every
     other late park gets. No session is retired by the grant there: the pre-spawn record already opens a fresh
     conversation for every run that is not answering a question a human has answered.

     Which field the sentence sits on depends on which owner took the park, so the hold reads **both** before it
     reads the thread for a command. A `retry_cap` park the shared parking form took under this label — on an issue
     that had not entered the size gate, or before this owner existed — owes its sentence on `retry_cap_notice`, and
     the entry replay above is the only thing that says it. That replay stands down for exactly one reason, a thread
     it could not read, and this hold is the very next step: reading only its own field there would call the park
     explained, take a second read that may well succeed where the first failed, and buy an adjudication with words
     written before the human was ever asked.

     "Not an adjudication" is not the same answer as "never entered the gate", so one more question stands between
     the two. A record whose candidate the measurement put at or below the ceiling — a developer revision a human's
     guidance bought, re-frozen and re-measured — has had its size question **answered**: there is no verdict to
     earn and no children to create, and the initial decomposer would re-plan an implementation that is already
     written. That issue is relabelled `workflow:implementing` and falls into that handler on the same tick, exactly
     as the kill-switch route below does — so the ordinary publication reconciles the exact commit already on the
     branch. What the handback owes the pull requests first is what an accepted verdict owes them: this generation's
     "do not merge" notice comes off the held PR (a refusal parks under `decomposing` with the record untouched, so
     the retry is free), and `pr_number` is moved to the pull request the measured commit is actually on — or
     dropped where the recorded one is settled, since a merged plan PR carried into `implementing` ends the issue as
     `done` on a design the revision was never published under.

     The record itself is deliberately KEPT across the label, and retiring it is the implementing gate's own step.
     It is the only thing saying this issue's size question was asked and answered, so a tick that dropped it and
     then failed to move the label would leave a `decomposing` issue the initial decomposer could not tell from one
     that never entered the gate. Kept, the gate finds a measurement it recorded for the commit in hand and settles
     it there, retiring it (the generation dropped, its cycle kept as `late_retired_cycle_id`) durably ahead of the
     push it licenses — which is where the freeze on the base refresh and the live-cycle reading a close is answered
     against both end. A restart's fresh cycle is deliberately not this case: it carries an identity and no
     candidate at all, and it really is waiting to be decomposed.

     A developer revision the coordinator resumes on a human's guidance
     ([`../workflow/roles.md`](../workflow/roles.md#what-the-humans-can-still-change-while-a-candidate-is-frozen))
     that finishes on a `REPORT: READY` or `REPORT: VERIFIED` outcome is captured as it returns, on the
     `late_revision` road (`late_revision_road.py`), frozen over the requirements of the reading its guidance came
     off; a developer spawned fresh, or replacing a poisoned session, is re-grounded with the conversation rendered
     off that same reading, never a second read a later reply could land in. Unheld, its report is handed to the
     delivery in the very write
     that re-measures the candidate, so the publication this handback makes -- or a later accepted verdict's -- binds
     the report of exactly that commit, the handed-off capture holding the size gate to it; a report-only revision
     over the unchanged commit is re-measured on the strength of that report. A report the comment had no room to
     capture as the run returned goes through the delivery's own recording in that same write
     (`late_revision_landing.py`), whose `report_undeliverable` park this route does not wait on. Held by `paused` or
     `backlog`, the
     capture is all the run writes -- the guidance unread, the generation, the park, and any authorization as they
     stood, nothing said, relabelled, created, or published -- and
     [the captured-completion recovery](#the-captured-completion-recovery-every-dispatch) finishes it ahead of this
     route once the control comes off.
  1. **The spent spawn budget's own park** (`retry_cap._park_owns_the_tick`), asked behind the late route — which
     holds its own copy of this park for an issue under adjudication — and ahead of every step below it. An issue
     standing on `awaiting_human` + `park_reason="retry_cap"` is stopped on its budget, and each of the three steps
     below would walk past that park for a reason of its own: the drift reset clears park flags and wipes the
     manifest, the kill switch clears the same flags and routes the issue to implementation, and the awaiting-human
     resume reads any trusted reply as the answer. None of them is the answer this park asked for, so while it stands
     the tick ends here having written nothing, spawned nothing, and said nothing — which leaves the manifest, the
     children already open on GitHub, the locked decomposer session and its `decomposer_agent` spec, `pr_number`, and
     a late generation's whole record exactly as the park found them. Each held tick emits the `standing` audit phase,
     so a park that goes on refusing is visible as that rather than as a workflow that went quiet.

     A park that still owes the thread its sentence (`retry_cap_notice`) is held before the thread is read for an
     answer at all. The entry replay above is what says that sentence, so while the obligation stands, a command on
     the thread may be one written before the question was asked. The replay leaves it standing for exactly one reason,
     a thread it could not read, and a second read taken here is as likely to succeed as the first was to fail: read
     clean, it would buy an attempt with words nobody wrote in reply and consume the notice they were owed on the way
     out.

     What lifts it is a trusted `/orchestrator continue` on the thread past `last_action_comment_id` and past the
     newest comment recorded as ours there, the park's own notice where its post came back with an id
     (`_grant_continuation` — see [the retry budget](labels-and-state.md#the-retry-budget)): the renewal the park's
     own notice asks for. The command is taken with whatever else its comment carries, since a decision that arrives
     with an explanation is still the decision and the explanation reaches the fresh decomposer through the prompt it
     is spawned on; an untrusted account's copy of it buys nothing. The grant clears the park, retires
     `decomposer_session_id` while keeping the `decomposer_agent` spec — what the attempt buys is the fresh
     conversation the budget refused, and a spawn pins an id of its own only where the backend hands one back, so an
     id left standing would be replayed by the reply to a question or a timeout that surfaced none — and is written
     down BEFORE the spawn it pays for, so a tick that dies (or a run a mid-run `paused` or a shutdown declines)
     leaves the attempt where the human put it. It moves no reply boundary: the command, the words beside it, and
     any reply a bounded park held below its notice stay past `last_action_comment_id`, so every tick that spends the
     attempt reads its thread once, as a parked tick does (step 2), and the spawn is handed them whole and settles
     them only where its run read them (step 5). What it buys is one attempt, spent at the same gate in step 5 that
     refused the last one. A thread this tick could not read hands out nothing and holds the park, since a grant
     made on a read that established nothing spends an attempt no human asked for.
  2. **User-content drift check** (inline) — see drift section above. An issue
     [`_handle_ready`](#_handle_ready-label-workflowready--workflowimplementing) rerouted here arrives with that reset
     already landed beside its `ready_reroute` marker, so the marker is dropped first, in a guarded commit of its own
     decided on the marker alone (`drift._retires_ready_reroute`): left standing, the next entry to `workflow:ready`
     would read a finished reroute as one still owed and send the issue straight back. Ahead of it the reroute's notice
     is said where no comment of this orchestrator's on the thread carries the receipt the marker names — a hold may
     have stopped the `workflow:ready` tick between its relabel and its notice — so it is said once, and its ledger
     entry rides the retirement. A thread nobody could read, a `paused` or `backlog` applied meanwhile — read ahead of
     the notice, whether or not it is already on the thread, and again behind it — or a retirement refused or never
     confirmed holds the tick — no recovery, kill switch, or decomposer — with the tick's state withheld for that write,
     and the next tick asks again of the marker it then reads. A hold read once more behind a retirement that landed
     holds the tick too, with the marker gone, so no decomposer runs until a tick with the hold off goes on with nothing
     left to retire. The check behind it then compares against the baseline the reset recorded, so the reroute's own
     edit is not met a second time.

     A PARKED tick — and one spending an attempt a `retry_cap` continuation bought that no run has spent yet (step 1,
     `replies.reads_the_thread`) — reads its thread once between that retirement and the check (`replies.freeze`) —
     the whole thread, the pinned comment left out by its id — and the check, the run in step 5 (the resume, or the
     fresh decomposition a reset or a continuation buys), and that run's settlement are all cut from this one read.
     The check measures the requirements by what the park had already read, the comments at or below
     `last_action_comment_id`
     (`DecomposerReplies.answered`), so a reply past that boundary is the park's answer rather than an edit: only a
     changed title, body, or comment the park had already read resets, a reply beside it or not. That reset records no
     baseline of its own: the read's fingerprint is left to the fresh decomposition's settlement (step 5), so a run a
     shutdown killed — whose dirty worktree still parks the issue — leaves the edit owed, and the next tick resets and
     spawns fresh again rather than resuming a session that never read it. A first baseline the read stages is
     written at once, as the check writes one it reads for itself. A thread that cannot be read holds the tick with
     the park, the requirements, and any inspection worktree as they stand: nothing is reset, recovered, routed, or
     launched, and the next tick reads again.
  3. **Half-finished decomposition recovery.** If `expected_children_count` is set OR `children` is non-empty (a prior
     tick crashed mid-split, or left a child another poller held unseeded), the handler cannot safely respawn the
     decomposer. Every split writes the count before its first create, so a `children` register with no
     `expected_children_count` beside it, or a count that is not an integer, says nothing about whether the split
     finished: it parks with `decomposition_crash` before any child is adopted, repaired, summarized, or finalized,
     keeping every recorded child as it stands. When `expected_children_count` is an integer
     and `len(children) < expected_children_count`, look for the one child a crash between a create and the write
     recording it can leave behind: an issue this orchestrator opened whose body carries the receipt naming this
     parent, its `split_attempt`, and the next slice, every issue walked to find it. The only one carrying it, found
     open, still `workflow:blocked`, not already in `children`, and whose last whole receipt is that one is recorded in
     `children` — in a parent write of its own that also records it on
     `late_consumers` wherever the parent's proved lineage points its children at a snapshot, read off that lineage
     rather than off the child's text, which may have been edited since — and repaired below with the rest. Park with
     `decomposition_crash` when the register is still short — the rest were never created, and the manifest is not
     kept to create them from — when no `split_attempt` names this split (an older binary's), when more than one issue
     carries the receipt, or when the candidate is already recorded, was closed, relabelled, or ends on a receipt other
     than that one, naming it without adopting it. (The child
     itself, whose seed is not the one its receipt owes it, is held by the dispatcher under every label but a
     terminal until that seed is there — see [pinned state](labels-and-state.md#pinned-state) — and the write that
     seeds it below clears `awaiting_human` with it.) Otherwise walk the recorded children in order, repairing one whose
     pinned `parent_number` was never seeded once it is recognized as this split's own, and stopping at the first that
     is refused — and, where the parent sits inside a late
     lineage, hold every recorded child to the lineage step 7 would have given it, read off the parent's record rather
     than the child's text: while the parent's split still holds its snapshot every recorded child is owed the pointer,
     so one `late_consumers` no longer names is recorded there again (a parent write ahead of the seed and the finalize)
     and one carrying none of the `late_ancestry_*` group, or a pointer at anything else, is seeded with it; once the
     snapshot has passed to a reclamation the lineage alone is owed and a pointer still on a child is dropped with its
     `late_ancestry_mirror_first` stamp; one carrying exactly what it was owed is left — then post the split's summary
     unless a comment of ours carries that `split_attempt`'s summary receipt (a split recorded with no `split_attempt`
     gets none), and finalize to `workflow:umbrella` (when the flag is true) or `workflow:blocked`. A summary GitHub
     refused is posted by the next recovery, and one that landed ahead of a label write that failed is not posted
     again. The recovered summary is the one step 7 would have posted, rationale included: the rationale is read back
     off `split_rationale` with no decomposer run, and a record without the key, as an older binary left it, or one
     holding `null`, a blank, or a non-string says it was not recorded. Each child is repaired under its own writer
     claim, and one another poller on the host holds stops the recovery there — nothing parked, summarized, or finalized
     — for the next tick to resume. So does a child whose pinned record, read under that claim, admission refuses —
     unversioned, under a version this build does not admit, or a comment that will not parse — or whose write a human's
     edit since left the writer to refuse: nothing is written to it (no link, lineage, lifted park, or version stamp),
     the refusal is said in one local line and never on the child, and every recovery tick stops there until a record
     admission takes is back on it, which a child adopted by its receipt above is held to as well. A parent whose record
     no longer proves that lineage, or a child it cannot recognize as its own — a `parent_number` that is not exactly
     this issue's number (only a missing one is backfilled), text naming a snapshot ref the split cannot keep, any other
     group (any at all on an ordinary split's child), a register naming it twice, or a receipt other than the one the
     split stamped for its slot; the full list is [the split's
     contract](../workflow/roles.md#what-an-ordinary-re-decomposition-holds-its-children-to) — parks
     `replacement_lineage_unproved` instead. Nothing is written to that child, so none of its children is finalized into
     the walk that starts them. The repair records no drift baseline: the create's answer the split hashed one off is
     not kept past the split's own tick, the parent keeps no manifest, and a receipt proves the slice rather than its
     words, so a `user_content_hash` the split's seed landed is kept as it stands, and a child seeded here — an adopted
     one included, edited or not — is finalized with none rather than one hashed off what it says by then. A missing
     baseline holds nothing here: no recognition, seed, or finalize asks for one. A seed whose write failed, or a
     child record the recovery cannot read, parks `child_seed_failed` before any summary or finalize, so neither is
     published until a recovery has read what landed. Two owners take those markers away from this recovery: an issue
     already parked awaiting a human, and one carrying a live late generation — the split transaction writes the same
     two markers and resumes from its own durable facts, so finalizing on its behalf would hand a parent on before its
     snapshot, its supersession, or what the remote is owed had been settled. Either way the tick ends having changed
     nothing — save a park standing over a split no reading shows a child of, which a trusted reply answering it
     takes away from the human first (`recovery._release_an_empty_split`): no child recorded, a whole
     `expected_children_count`, a `split_attempt` this build mints, no live generation, and every issue this
     orchestrator's account opened numbered above the parent carrying a whole receipt and no trace of this split's
     anywhere in its body. The author is what decides which issues count, since a create that raised may still have
     opened a child, and a human may have rewritten that child's receipt and parent footer away, or appended another
     split's receipt below it. Its markers are dropped in memory and the reply resumes the session (step 5). A
     recorded child, an issue of ours carrying this split's receipt anywhere, or carrying no whole receipt, a damaged
     count, an attempt nothing can look up, or a live generation keeps the hold, as does a client with no login of its
     own wherever anyone has opened an issue since. That is evidence of absence, not proof: an issue deleted or
     transferred away is in no reading. A resumed late split has lost the original create response. For a child it
     finds in the register or adopts by receipt, it preserves any existing `user_content_hash` and leaves a missing
     one unset. The [child seeding rules](../workflow/roles.md#what-a-cleared-split-actually-does) explain why
     rendering the manifest again cannot recover the baseline.
  4. **DECOMPOSE kill switch.** If `config.DECOMPOSE` is off when this handler runs, clear decomposer-side park flags,
     ratchet `last_action_comment_id` past every visible comment, flip the label to `workflow:implementing`, and fall
     into `_handle_implementing`. Step 3 runs first so orphan children are not abandoned. An issue parked on
     `retry_cap` never reaches this step at all (step 1 holds it), so the switch cannot clear a park a human was
     asked to answer — and it loses nothing by waiting, since no decomposition runs while that park stands; the tick
     after a continuation routes it here as usual. An issue carrying a live late generation — recorded, not
     cancelled, and either oversized or still owing the post-agent owner read — takes neither branch: the tick
     returns leaving it exactly where it is, because the legacy route would publish a committed candidate measured
     past the ceiling as though a human had authorized publishing it unsplit. The owed
     read is the half a size-keyed gate misses: a revision that came back UNDER the ceiling is no longer oversized,
     and nobody has established that the issue it belongs to is still open. The same issue relabelled by hand never
     reaches a handler. The dispatcher first [restores the adjudication
     label](../workflow/roles.md#what-the-humans-can-still-change-while-a-candidate-is-frozen).
  5. **Pending manifest correction, then awaiting-human resume OR fresh spawn.** A `decomposer_correction` attempt an
     earlier tick left pending (step 7) is answered first, before any decomposer is charged behind it, since every
     charge behind it would be one its resolution covers (`correction_reconcile.py`): one the comment reads `eligible`
     on an issue no park stands on is launched now — the launch a restart behind the arming, an arming read back, a
     start the circuit refused, or an `/orchestrator add-agent-runs` grant answering its `agent_run_limit` park left
     owed — exactly as step 7 launches it, with the error the record keeps; one whose context moved (`stale`) — the
     session an edit's reset in step 2 or a continuation in step 1 retired — is retired over a reading that proves the
     move, step 2's reset written first where only it shows the move, and only over the comment the retirement read, and
     the tick goes on to the fresh decomposition the move buys only once the retirement has landed: a reset refused over
     a comment a human or another road wrote since, or a retirement refused — over a charge count nobody can read, say —
     holds the tick with the attempt pending and nothing charged; a resolved one (`exhausted`, `retired`) — or none — is
     settled too, a park notice the record still holds for it that an earlier tick's drop did not land dropped strictly
     before any run, the tick held where that drop does not land either; one `started`, `crowded`, or `unproved`, or
     whose saved command or session no resume may take, is never launched: it is exhausted, behind a park for a human
     where none stands, so the session stays theirs to resume with a reply — an exhaustion that does not land, over a
     charge count nobody can read, say, holding the tick, so no resume or fresh decomposer is charged beside the
     attempt. An `exhausted` attempt nothing has been charged behind, whose context stands, on an issue no park stands
     on and no split transaction stands on, is an answer nothing was made of — an exhaustion that landed ahead of a park
     write, a decision, or a hold behind it that did not let it on — and parks for a human too rather than spawning a
     replacement. A split's markers (`expected_children_count`, `children`) say the corrected answer was acted on, so
     step 4's split recovery finishes it instead, seeding and handing off the children it recorded.

     Those parks are taken earlier still, right behind the reroute marker's retirement and ahead of step 2's frozen read
     and drift check (`correction_reconcile.recovers_park`), so a reply written while the correction was out is the
     park's to deliver — the tick goes on as a parked one and resumes the saved session on it — rather than an edit
     retiring that session. Each is taken only where the pinned comment, read back as the tick's own reading and still
     carrying the attempt bound to its record and cycle, and then the issue, read afresh behind the receipt's thread
     read and ahead of any post or write, still stand (`correction_live.answers`): a comment moved under the tick, a
     hold, or an unread reading holds the tick with nothing said or written, and an exhaustion that does not land,
     behind the park or in its place, holds it too; a moved context or requirements takes no park and asks for the
     exhaustion of an attempt still pending, and once it reads spent a notice the record held for that park is dropped
     (`correction_settlement.discards`) and the move is left to step 2's drift road, what the tick prepares and launches
     decided on the issue fetched afresh behind that reading so the drift check and any fresh decomposition it buys read
     what moved rather than the tick's snapshot; and a close or a relabel does the same with the attempt and its notice
     and ends the tick either way, so no decomposer is charged, nor child made, on an issue another label owns. Each is
     said once and bounded: its notice ends on the receipt
     `<!--orchestrator-decomposer-correction:issue=<n>:source=<nonce>-->`; a comment of ours past the reply boundary
     already carrying it is recorded as the park, taken into our comment ledger, with nothing posted again
     (`correction_notices.py`); and either way the boundary walks our own comments and no further, so it stops short of
     a reply written before the notice — standing on the notice only where no boundary stands to walk from. A
     `decomposer_correction` claim nobody can read holds the tick there, with the claim kept as it stands and nothing
     reset, launched, created, or written, until it is repaired. A write over the attempt left unconfirmed or landing
     over a moved comment, or a thread a park could not read, holds the tick too. A tick owing an `eligible` attempt's
     launch freezes its thread in step 2 as a parked one does (`replies.reads_the_thread`), wherever a reply boundary
     stands: the rejected run settled the boundary through what it read, so a reply written since is past it — the saved
     session's next resume's, not an edit retiring it — and every park the launched correction's disposition takes is
     bounded by that read wherever its boundary is the one the requirements baseline was settled through
     (`DecomposerReplies.bounds`); the read is never settled, as the correction is handed none of its replies. With no
     boundary, a reply written since is an edit the drift check reads whole, its reset retiring the attempt.

     Then resume on a new comment; otherwise gate on the per-issue retry budget
     (shared with `implementing`; an exhausted one parks the issue durably as `retry_cap`, says so once, and is held
     by step 1 from there on — see [the retry budget](labels-and-state.md#the-retry-budget)), ensure a read-only
     worktree, resolve the spec via `_read_decomposer_session`, stage `decomposer_agent` for the run's disposition to
     write, and spawn the decomposer. A
     mid-run `paused` / `backlog` re-check (`_paused_during_agent_run`) right after the run returns -- or an accounting
     left unresolved -- short-circuits both branches BEFORE the timeout / read-only park, manifest parse, child
     creation, or relabel, so the next tick re-runs the decomposer from durable state; the run's usage, an interrupted
     run's included, went to the accounting checkpoint as it returned, at the tracked spawn, and buys its manifest no
     replay.

     The resume is asked only of a park step 2 left standing, and is handed the replies of that step's frozen read
     past `last_action_comment_id`: `prompt_delivery`'s classification — an untrusted author, the pinned comment by
     its id, our own posts by recorded id, and a body carrying `<!--orchestrator-comment-->` the id ledger cannot vouch
     for all come out — less a bare `/orchestrator add-agent-runs`, which the run-limit hold already answered. Nothing
     else is classified: a bare `/orchestrator continue` is how a human retries a timed-out or silent decomposer and is
     delivered as written. The prompt is the delivery record's own rendering, quoting every reply whole, and runs on
     the pinned `decomposer_agent` command — its backend and its arguments — and `decomposer_session_id`, whatever
     `DECOMPOSE_AGENT` says now. A read holding no such reply ends the tick with nothing more written, worktree kept.
     Nothing about the thread is staged before the run: the charge and the usage accounting each write over a
     reading of their own, but the disposition's write would carry a staged boundary, and the read-only park a
     shutdown-killed run's worktree earns would walk from past replies nobody read. Behind the run, past the pause
     and accounting holds and ahead of every park the run earns, a run that read
     the replies settles them through `delivery_settlement`: `last_action_comment_id` through the last reply delivered
     and `user_content_hash` to the frozen read's fingerprint through it, so a delivered reply is never met again as an
     edit, here or on `workflow:ready`. A launch the agent-run circuit refused, an unresolved accounting, a live hold,
     and a shutdown-killed run consume none of them. A spent lifetime ledger is held by the dispatcher before this
     handler runs at all, and the `/orchestrator add-agent-runs` grant puts back the park its refusal displaced, so the
     tick that next reaches this handler, the grant's own where no guard stops it, resumes on the reply the refused
     launch left unread.

     The fresh decomposition an edit buys on a parked tick is handed the same frozen read rather than a live one
     (`DecomposerReplies.conversation`): what the park had already read as the excerpt every decompose prompt
     quotes, and the replies past its boundary whole, as the resume quotes them, our own posts kept by recorded id.
     A run that read it settles it the same way: `last_action_comment_id` moves through the newest reply the read
     holds, and `user_content_hash` — which step 2's reset left as it stood — becomes the read's whole fingerprint,
     so a reply written while that run was out resumes the fresh session rather than reading as a second edit. A
     spent spawn budget refusing that spawn launches nothing, so its `retry_cap` park is bounded
     (`park_watermarks.bounded_parks`) and stops short of the replies the read held; the stage-entry replay of an
     initial decomposition's retry-cap notice runs in the same scope, so the repair of a lost write behind that notice
     stops there too. Behind a notice recorded as ours those replies buy nothing; the trusted `/orchestrator continue`
     written after it (step 1) buys a fresh spawn that quotes them. That spawn is handed its own tick's
     frozen read the same way, a reset beside it or not: the replies the park held, the command, and the words beside
     it reach the decomposer whole, and its run settles them as above. A run that read nothing — a launch the circuit
     refused, an unresolved accounting, a live hold, a shutdown kill — leaves them past the boundary, and all of
     those but the read-only park a shutdown-killed run's worktree earns leave the attempt unspent too, so the next
     tick reads them again and hands them to the spawn it spends. A fresh spawn on a tick that froze nothing — the
     first decomposition — follows an unparked reset that recorded the baseline itself, and quotes the live thread
     and settles nothing by it.

     A run handed a frozen read, whichever road it took, is disposed of inside a bounded-park scope
     (`park_watermarks.bounded_parks`), so every park its disposition takes is bounded: its own timeout,
     read-only, question, silent, or invalid-manifest park, and the split's below it — a lineage it cannot prove,
     a slice naming a snapshot its child would not be kept, a child it could not create or seed, a release
     refused. Each walks the boundary from what the settlement recorded through our own comments and stops at a
     comment written while the decomposer was out, which the next resume delivers. A fresh spawn on a tick that
     froze nothing parks at its notice's id.
  6. **Read-only check.** If the worktree now has commits or dirty files, park awaiting human and KEEP the worktree for
     operator inspection. The decomposer is read-only — without this guard, `_handle_implementing`'s recovery path
     would later push decomposer-authored work as implementation. A launch that never became a process
     (`invoked=False` — the agent-run circuit refused it) short-circuits ahead of this check and of the pause
     re-check above it: nothing in that worktree is its doing, and a `decomposer_dirty` park in its name would
     overwrite the durable `agent_run_limit` one the refusal took
     ([The agent-run circuit](labels-and-state.md#the-agent-run-circuit)). A charge that meets a pinned record admission
     refuses at a reading of its own or in a whole-state write raises `RecordRefused` instead, abandoning the handler;
     the worktree, otherwise torn down on every exit, is kept for whoever disposes of that record. The teardown also
     reads the record itself before it runs (`record_admission.teardown_admitted`), so a refusal a strict edit or a
     guarded commit answered rather than raised — the `DECOMPOSE=off` handoff's report, say — keeps it too, and so does
     a reading there that fails, which cannot prove the record admitted.
  7. **Parse the manifest** via `_parse_manifest` (regex captures the fenced ` ```orchestrator-manifest ` block,
     scanned only up to the reply's last closing fence, which no block runs past, so a reply full of fences nothing
     closes costs one pass rather than one for every fence in it):
     - invalid manifest → the one correction it may earn, else park `decomposer_invalid_manifest` with the parse
       error. A payload the JSON decoder will not build — an integer longer than the interpreter's digit limit, or
       nesting deeper than it recurses — is such an error like any syntax error, never an exception raised into the
       tick. A `split` is held to the shared split rules (`_split_manifest_error`): every child states a
       `depends_on` list of indexes into the children array, `[]` for none, so a child that leaves it missing or
       `null` is refused by its zero-based index and the field (`child 1 missing depends_on`, `child 1 depends_on is
       null`) — read as no prerequisites, it would be released beside a sibling its body says it needs — and invalid
       indexes, self-edges, and cycles are refused alike; nothing infers a list from a child's prose. The refusal lands
       before the lineage decision below, so no child is created and no split marker is written. The manifest itself
       is not kept, so a split already recorded is not asked those rules again: step 3 finalizes it from its markers,
       and the dependency walk releases its children by the `dep_graph` it was written with. An omitted `umbrella`
       flag and an omitted `rationale` remain current: the first is an ordinary split, the second records none.

       Only a completed run earns the correction (`correction_source.py`, whose conditions
       [the `decomposer_correction` record](labels-and-state.md#pinned-state) lists), and only with a conversation saved
       under a `decomposer_session_id` the pinned `decomposer_agent` command can resume. A run that saved none parks as
       above, the actionable park, never a fresh decomposition in its place. The run's own disposition so
       far — the session pin, the settlement of a frozen read, the stamp — is written whole first, over a comment read
       back as the one the tick read, and only while it still reads so (`record_admission.strictly_written`): one
       another road or a human wrote while the run was out or behind that read — a session pinned in its place, a cycle
       moved — holds the tick with nothing written or armed, and then the attempt is armed (`correction_road.py`, over
       the guarded `correction_checkpoint.arm`), naming the run's invocation, the requirements baseline it settled, the
       command and session, and the exact error. An arming refused parks as above; one landing on a comment with no room
       to launch it parks as above with the attempt exhausted behind the park; one sent and never confirmed, or landing
       over a comment moved since, holds the tick, and the next tick's step 5 reads back what landed. The launch is a
       retry the daily budget pays for like a fresh spawn, asked only of an attempt the comment, read back unmoved,
       still reads `eligible` on an issue that still stands as above, so no `retry_cap` park is written or announced
       over a hold or a move — a spent one takes the `retry_cap` park instead, written only over the comment the tick
       read while the issue still stands and announced only where both still stand behind its notice's thread read,
       whose `/orchestrator continue` retires the session and so the attempt, and buys the fresh decomposition it always
       bought — and is charged and accounted once by the tracked spawn under the attempt's one owed launch, its charge
       and its start each landing only over the comment reading as it was decided on, the issue and the comment asked
       once more immediately before each edit leaves, and refused with nothing invoked on any reading of the comment
       that no longer grants it, and on the issue read afresh right behind the charge (`correction_live.py`): a
       `paused`/`backlog` hold, a close, a label other than `workflow:decomposing`, or requirements that read as neither
       the whole thread nor, where a boundary stands, the stretch through it as the revision the run was handed. Every
       such check fetches the issue once more behind its thread read and judges the controls, title, and body off that
       last fetch, and the circuit asks the whole check again on each reading it charges or starts the launch from
       (`correction_live.uncontrolled`), so a hold or an edit landing while an earlier read was out still invokes
       nothing. A refused start keeps its charge reserved for the next tick's step 5 to start rather than pay again: the
       request names no retry count, so it is the same launch whatever daily window starts it, and the daily retry it
       pays is staged in the write reserving that charge (`correction_budget.py`), so a correction whose disposition is
       never written — a hold, an interruption, an unresolved accounting — still counts it, and a charge standing
       unstarted has paid it already, charging the daily budget nothing more when it starts; a spent lifetime ledger
       parks `agent_run_limit` as for any launch. It resumes the saved session under the pinned command's backend and
       arguments, whatever `DECOMPOSE_AGENT` says now, with the error and the whole output contract
       (`engine/decomposition_prompts._build_correction_prompt`, which shares `_MANIFEST_CONTRACT` with the decompose
       prompt), asking for one complete corrected manifest.

       The correction's run is disposed of on the same plan exactly as the rejected run was — step 5's holds and timeout
       park, step 6, the interruption, this parse — and earns no correction of its own. Every park its launch and its
       answer take on the rejected run's tick is bounded wherever the tick's own scope bounds it or the reply boundary
       is the one the requirements baseline was settled through (`correction_road.bounds`), so a reply written while
       either run was out stays past it for the saved session's resume rather than reading as an edit. Each park it
       reaches — a timeout, a dirty checkout, a question, silence, or a second invalid manifest, whose park quotes the
       latest error and rejected answer and says it followed the one automatic correction — is taken only where the
       pinned comment, read back so one moved since the tick read it withholds the tick's state, still carries the
       session, command, and baseline the attempt was armed under, and then the issue, read afresh, still stands as
       above (`correction_live.answers`): a pin or baseline moved, a close, a relabel, or an edit since asks for the
       attempt's exhaustion and, landed or not, parks nothing on a conversation or owner it moved to — no whole-state
       write puts a human's pin back — and a hold, an unread reading, or a withheld state parks and spends nothing. A
       park taken holds its notice on the record (`decomposer_correction_notice`) before posting it — whole, or cut from
       its end to what the comment has
       room for beside everything else it carries, saying so, its opening line naming the latest error — quoted to at
       most 1024 characters, marked where it runs on — the last of it cut — so a post that never lands is said in its
       own words — the latest error and rejected answer — by the next tick's step 5, and posts it — whole where one
       comment carries it as posted, receipt and comment marker included, else in the words held — only where the
       comment, then the issue, and then the comment once more, read afresh behind that write, still stand: a hold, a
       move, a pin, or an unread reading landing meanwhile, or a write left withheld, posts nothing and records no park,
       the notice left owed for a later tick's step 5. It lands with the attempt pending, only over the comment that
       write synced with and only while the issue, read afresh right before that edit leaves, still stands — a hold, a
       close, a relabel, or an edit landing after the post holds the park and the exhaustion behind it, the receipt left
       for a later tick's step 5 — and ends on its receipt, and the attempt is exhausted behind it, naming the
       correction's invocation, only where the park landed: one that did not is recorded over its notice by the next
       tick's step 5, and one landing unconfirmed is spent there behind the park it left standing, nothing said again. A
       hold, an unresolved accounting, or an interruption leaves the attempt pending with its start on the ledgers,
       never launched again: the next tick's step 5 parks for a human. A usable answer is acted on only once the issue,
       read afresh, still stands as above, the attempt is exhausted over a write that left the tick's state its own, and
       the pinned comment and the issue, read afresh behind that write in the order `correction_live.answers` takes
       them, still stand, the comment still carrying the session, command, and baseline the attempt was armed under,
       before the first child, split marker, or label: a comment moved since the tick's last write, or one no longer
       carrying the attempt bound to its record and cycle, withholds the tick's state and makes nothing of the answer,
       so no whole-state write puts a moved cycle back; a session or command pinned by hand, or a baseline moved, makes
       nothing of the answer; a close, a relabel, or an edit since asks for the exhaustion all the same and, landed or
       not, makes nothing of the answer — the edit taking step 2's fresh decomposition on the next tick — and a hold or
       an issue GitHub would not answer for spends nothing and makes nothing, save one met behind the exhaustion, which
       makes nothing of the spent attempt's answer
       and leaves it for the next tick to park over.
     - no `orchestrator-manifest` fence matched → treat as a question; park. One matched with nothing in it is an
       invalid manifest, since the decoder refuses an empty payload.
     - `decision == "single"` → post the collected-context comment (rationale plus the manifest's optional
       `affected_files` / `notes`, built by `_build_single_decision_comment`) so the implementer inherits the
       decomposer's groundwork in its issue-thread excerpt; label `workflow:ready`, stamp `decomposed_at`. The
       decision supersedes any split the issue recorded, so a `split_rationale` still standing is cleared to `null`
       in a write of its own ahead of the flip — the flip sets the label before it writes — and an issue recording
       none costs no extra write.
     - `decision == "split"` → first decide the late lineage the children inherit
       (`stages/decomposition/replacement_lineage.py` over `late_split/provenance.py`): an issue no late split
       charged inherits none, and an unprovable record, a parent already at `MAX_LINEAGE_DEPTH`, a split of the
       parent's own whose ledger cannot say whether its snapshot is held or released (or that holds it with no
       recorded base for the reuse instructions to name its change from), or a slice whose own title or body names a
       snapshot ref its child would not be kept (any but the one it is pointed at or this repository's mirror of it,
       read as [the split's contract](../workflow/roles.md#what-an-ordinary-re-decomposition-holds-its-children-to)
       reads every mention) parks `replacement_lineage_unproved` before `expected_children_count` is written, creating
       nothing. Then persist `expected_children_count`, `umbrella`, a freshly minted `split_attempt`,
       `split_rationale`, and the whole `dep_graph` in one parent write. `split_rationale` is the manifest's optional
       `rationale`, stripped and cut to the bound and marker a late record keeps a rationale at, and `null` where the
       field is missing, `null`, blank, or not a string — none of which refuses the split — so each split writes its
       own over whatever an earlier one recorded, and one stopped short by a failed create or a crash keeps it for its
       recovery with no decomposer run. Then for each child call `gh.create_child_issue(...)` with label
       `workflow:blocked` (the child's only birth label) and a body carrying the hidden receipt
       `<!--orchestrator-split-child:issue=<parent>:attempt=<split_attempt>:index=<slice>:lineage=<owed>-->` —
       `<owed>` the late lineage it is seeded with, or `none` — after its declared slice, record it in `children` —
       and in the same write on `late_consumers`, where the parent's own split holds the snapshot it will be pointed
       at — and seed the child's pinned state with `parent_number`, `created_at`, and that lineage, never the
       parent's measurement, exemption, or authorization, beside its drift baseline: `user_content_hash` over the
       title and body the create answered — the slice, the receipt, any reuse instructions, and the
       `Parent: #<parent>` footer the client appends — with no comment, read off the create's answer before the
       parent write or anything else asks about the child and hashed by the drift check's own definition, so an edit
       landing between the create and the seed is drift the child's own check meets rather than its baseline. A
       record already carrying a baseline keeps it. The seed is made under the child's writer claim and added
       to the record the child carries by then, lifting the `replacement_lineage_unproved` hold another poller on the
       host may have parked there first; a child that poller still holds is left unseeded while the rest are
       created, and the split then posts no summary, writes no label, and releases nothing, leaving step 3 to seed it
       under the claim, post the summary, and finalize on a later tick. The record the seed adds to is the one read
       under that claim and admitted: a child with no authenticated pinned comment is seeded with its first record,
       stamped `schema_version: 1`, and one whose record admission refuses — found under the claim, or met by the write
       — is left unseeded the same way, with nothing written to it and the refusal said only in the log, so no summary,
       label, or release is published over a seed that did not land. A child owed that snapshot is created with the
       reuse instructions a late split's own children carry appended after its receipt.
       Otherwise post the split's summary — the children, then the decomposer's rationale read back off
       `split_rationale` (on an umbrella and on a parent that is not one alike) in a Markdown fence no line of it can
       close, so its own fences and HTML comment openers are shown rather than obeyed, or a sentence saying it was not
       recorded where that holds no text — ending on the hidden receipt
       `<!--orchestrator-split-summary:issue=<parent>:attempt=<split_attempt>-->`, flip the parent to
       `workflow:umbrella` (when the flag is true) or `workflow:blocked`, and activate no-dep children through the
       dependency walk `_handle_blocked` / `_handle_umbrella` run — over
       the same fresh scan of each child's label, so a child a human rejected or closed short of a terminal while its
       siblings were still being created parks the parent and none is relabelled, and with the same lineage recheck
       and per-child recognition as any later release — flipping `workflow:blocked` → `workflow:ready` (best-effort,
       since that walk also treats no-dep children as deps-satisfied on the next poll; a parent record admission
       refuses by then is no failure to retry: its `RecordRefused` abandons the handler, the worktree kept).
- **Output**: parent → `workflow:ready` / `workflow:blocked` / `workflow:umbrella` / `workflow:implementing`, OR a
  HITL park.

## `_handle_ready` (label `workflow:ready` → `workflow:implementing`)
- **Trigger**: each tick while the label is `workflow:ready` and no `paused` / `backlog` hold stands. Reached by a
  child its parent released, a parent whose children are all `done`, and a `single`-decision issue.
- **Input**: the pinned record read under the issue's writer claim and held to admission (`user_content_hash`,
  `observed_user_content_hash`, `parent_number`, `pickup_comment_id`, `last_action_comment_id`, `ready_reroute`, and
  the manifest fields a reroute resets). A record admission refuses abandons the handler with nothing done, and one
  nobody could read fails the tick the same way.
- **Internal flow** (`stages/decomposition/ready.py`, `ready_handoff.py`, `ready_readings.py`):
  0. **One reading of the thread** — as `comments_after` answers it, the comment it takes for the pinned one left out —
     is taken first, behind the issue fetched afresh — whose title and body, not the dispatched object's, the decision
     compares — and handed to everything the decision takes off it: the fingerprint and the receipts this orchestrator
     looks for. A receipt counts only on a comment authored by this orchestrator's account that also carries the hidden
     marker every post of ours carries, or whose id our ledger records: the account may be a human's too, and
     a quotation of ours taken for ours would drop that human's words from the requirements. A thread this first
     reading could not take holds the tick with nothing done. Ahead of each effect below — a reset landed, either
     relabel, a notice, a pickup posted, a checkpoint landed (behind the reading it consumes), and the implementer's
     launch (behind its relabel) — the issue is fetched again and a `paused` or `backlog` that fetch shows
     stops the tick there ([C-10](../contracts.md#c-10-pauses-and-parks)), and so does a relabel back to
     `workflow:blocked`, a dependency hold this decision neither hands on nor reroutes; an issue that cannot be fetched
     holds as well. Ahead of the handoff's pickup, its checkpoint, and its relabel to `workflow:implementing`, that
     fetch's title and body are compared too, so an edit it shows reroutes there (step 3) with the effect behind that
     fetch not made: found ahead of the pickup, no pickup is posted; ahead of the checkpoint, no checkpoint is landed
     and `last_action_comment_id` stays where it stands, though a pickup may already be on the thread and the anchor
     staged for it can land in the reroute's own write; ahead of the relabel, the checkpoint stands and
     nothing is implemented.
  1. **A reroute still owed.** A record carrying `ready_reroute` is one whose reroute reset already landed and whose
     relabel did not: the issue is relabelled to `workflow:decomposing`, with nothing compared, reset, or written
     again, and the reroute's notice is said unless a comment of this orchestrator's on the thread already carries
     the receipt the marker names. The reset carries the new baseline, so without the marker this tick would read
     requirements nobody changed and hand the issue to implementation.
  2. **The requirements decision**, asked before any pickup, consumption, or launch. A split's child — a record whose
     `parent_number` names an issue — carrying neither `user_content_hash` nor `observed_user_content_hash` as a
     string has no baseline proving it still says what its split cut it for, so it is rerouted without comparing; its
     current words are never taken as an unchanged baseline here. Anything else is the drift check's own answer
     ([above](#user-content-drift-detection)) over the reading, persisting nothing itself: an issue no split made
     keeps the first-encounter answer, and a child the observed reading stands in for is compared against it.
     Generated comments, bots, untrusted authors, and the three whole-comment operator commands that check filters
     stay out of the fingerprint as everywhere.
  3. **Changed, or unbaselined → the reroute.** The discarded manifest's children are accounted for first through
     `stages/decomposition/drift._account_discarded` — every child a live late split may have pointed at the snapshot,
     an unrecorded replacement found by its receipt included, written onto `late_consumers` — then the decomposition
     reset is staged (baseline set to the current fingerprint, `_clear_decomposition_manifest`: decomposer session
     retired with its spec kept, `children` / `dep_graph` / split markers / park flags cleared; the late generation,
     ancestry, and snapshot kept whole) beside `ready_reroute` — the orphaned children, whether the baseline was
     missing, and a receipt minted for the notice. All of it lands as one guarded commit over the claimed reading,
     decided on the fields the decision read and every field the reset wipes. Only a write GitHub confirmed, and the
     record read back as that very comment still carrying the reset and its marker in every field the commit was decided
     on, licenses the relabel to `workflow:decomposing` — an issue that pinned no comment gets its first record as step
     4 describes, and a first pin another pin posted meanwhile shadows licenses nothing — and the notice goes out behind
     the relabel, best-effort, carrying the receipt in the hidden marker
     `<!--orchestrator-ready-reroute:receipt=<receipt>-->`: `:pencil2: issue content changed; …` naming any
     orphans, or, for a child with no baseline, a notice saying no creation baseline is recorded. However often the
     issue comes back to `workflow:ready` before the marker is retired — an operator's relabel included — step 1 finds
     that notice by its receipt and says nothing more; a notice a hold stopped behind a relabel that landed, or whose
     post failed, is said by the `workflow:decomposing` tick ahead of retiring the marker, by the same receipt, and a
     notice whose post fails there too is abandoned once that retirement lands, nothing reading the marker after it.
  4. **Unchanged → the handoff.** Where no `pickup_comment_id` is anchored, the reading is asked for this orchestrator's
     own pickup sentence first — authored by this orchestrator, as every thread receipt is — and one found is anchored
     rather than posted again (the receipt rule of step 0). Otherwise the handoff is prepared over the comment as it
     stands, with the anchor, the watermark, and the notice's ledger entry reserved at their widest, and only then is
     the pickup posted — over the issue fetched again right ahead of it, whose title and body are compared too, so one
     edited while the decision read the thread or while the preparation ran takes step 3 with no pickup announced; an
     issue that pinned no comment at all is prepared by a fresh reading that still finds none, so
     a pin appearing since — one admission refuses above all — announces nothing and is never written beside. Then,
     whether a pickup was posted, found, or anchored already, the thread is read once more, last of all ahead of the
     checkpoint, the issue itself is fetched again behind it, and the requirements are compared again on that reading
     and the fetched title and body: a trusted comment, or a title or
     body edit, that landed while the pickup was posted is a change, and the issue takes step 3 instead, with nothing
     consumed. Unchanged, `last_action_comment_id` is ratcheted to the newest comment on that same reading (so comments
     posted while the issue sat in `workflow:decomposing` / `workflow:blocked` are no reply the implementer owes an
     answer to), recording no delivery, since only the implementer's bounded first prompt delivers them and its spawn
     records what it quoted; nothing it did not compare is consumed. The anchor, stamp, ratchet, ledger entry, and any
     baseline the check staged land as one guarded commit decided on the fields the decision read and the anchor. Only
     behind a confirmed write, and the record read back still carrying it in every field the decision rested on — a
     baseline a human removed since, above all, leaves the issue on `workflow:ready` for the next tick to
     decide on — does the label flip to `workflow:implementing` — made on the issue fetched again right behind that
     read-back, so a hold applied while it ran stops the relabel rather than being written away by labels read before it
     — and `_handle_implementing` run on the same tick, on the issue its last hold check fetched; a comment landing
     after the consumed reading is left unread for that stage to meet as an edit. That fetch ahead of the relabel is
     compared too: a title or body edited while the checkpoint landed takes step 3 over the record the handoff landed —
     its pickup and consumed reading kept — so the issue is never relabelled to `workflow:implementing` over
     requirements already read as changed; behind the relabel the issue is that stage's, whose own drift check reads a
     later edit. An issue that pinned no comment at all
     gets its first, version-1 record from the whole-state writer instead, which raises over a record admission refuses
     rather than post one beside it — and which creates a pin wherever its caller names none, so the record is read
     again right before it, a pin any other hand posted since holding the handoff with nothing created beside it and the
     next tick deciding on that record, and the first pin is read back as the issue's own record before anything rests
     on it.
- **Recovery**: a refused or unconfirmed checkpoint stops every notice, relabel, consumption, and launch behind it,
  withholds the tick's state from any whole-state write, and leaves the comment for the next tick to read. A reroute
  whose write landed with its answer lost is finished from its marker (step 1), its notice said once; one that never
  landed is decided afresh. A handoff whose write landed reads its anchor back and posts nothing; one that never landed
  finds its pickup on the thread. A record a human edited between two readings refuses the write it was decided for and
  is read as it now stands next tick; one a human edited right behind a landed write, or a first pin another pin posted
  meanwhile shadows, is read back as another record than the one landed and licenses nothing past it either, the next
  tick deciding on the record that stands. A hold stops whichever step it meets, and the tick after it comes off carries
  on from what landed. Unsupported records are never repaired or stamped here
  ([C-03](../contracts.md#c-03-persisted-and-externally-consumed-formats)).
- **Output**: `workflow:decomposing` (the reroute, its marker dropped by the `decomposing` tick it reaches), or
  `workflow:implementing` with the implementer run, or nothing moved where a checkpoint did not land or a hold stood.

## `_handle_blocked` (label `workflow:blocked`)
- **Trigger**: each tick `DEPENDENCY_POLL_EVERY_N_TICKS` makes due while the issue is open on `workflow:blocked` — the
  first poll and every Nth after it (default `5`; `1` is every tick), so a child's activation or the parent's
  completion can wait up to N ticks.
- **Input**: pinned `children` (parent only), optional `dep_graph`, `parent_number` (child only — seeded at
  child-creation time). Never the issue's title, body, or thread.
- **Internal flow**:
  0. **No requirements check, parent or child.** Nothing here — and nothing the drift check answers for an issue on
     `workflow:blocked` ([above](#user-content-drift-detection)) — hashes the issue, records or initializes a
     baseline, or reroutes it: an edit made while it waits leaves `user_content_hash`, the manifest
     (`children`, `dep_graph`, the split markers and rationale), and every tracked child as they stand, posts no
     notice, and moves no label. The steps below run over it as they would without it — the walk releases what the
     graph permits, and a parent whose children all resolved finishes waiting — and the requirements are compared
     once the issue legitimately enters `workflow:ready`
     ([that handler](#_handle_ready-label-workflowready--workflowimplementing)), before anything implements. So an
     edit never orphans a blocked parent's children, nor splits a waiting child again, before its prerequisites
     finish.
  1. No `children` and `parent_number` is set → no-op, nothing written (the parent walks the dep graph).
  2. No `children` and no `parent_number` (manual relabel suspected) → park.
  3. Read each child's current label.
  4. Any child `rejected` → park parent awaiting human.
  5. Any child closed but its label is not `done` / `rejected` / `in_review` → retry `_finalize_if_pr_merged` (covers
     an externally-merged child whose own handler has not yet finalized) before falling through to the manually-closed
     park, which a child whose recorded pull request could not be fetched reaches as well. The finalize is asked under
     the child's writer claim, off the child and its pinned record read again behind
     it, and that record is held to admission: a child another poller holds, and one whose record admission refuses —
     unversioned, under a version this build does not admit, or unparseable — is neither finalized nor counted as
     closed by hand. Nothing is written to it — no label, close or reopen, comment, pinned write, or checkout and branch
     teardown — the refusal is said in one local line naming the repository, the child, and the version found against
     the one supported, and the parent parks nothing over it, waiting until a later walk reads a record admission
     takes. A child with no pinned record at all is fresh, admitted, and counted as it reads.
  6. Every child `done` → flip parent → `workflow:ready`. The parent is fetched afresh first, and a `paused` or
     `backlog` applied while the scan ran stops it there, with nothing settled, said, written, or relabelled; it is
     fetched again behind the completion notice, a hold landing in between stopping it too, and the relabel moves
     only the workflow label (`move_workflow_label`), so a hold is never written away — the tick after the hold is
     lifted completes the parent, saying the notice again where the hold landed behind it
     ([C-10](../contracts.md#c-10-pauses-and-parks)). A parent that
     still records a late split's generation — the umbrella a split made, re-decomposed by a genuine edit into a
     manifest that keeps work for the parent — first runs the settlement the umbrella's terminal runs (see
     [what the terminal waits on](#_handle_umbrella-label-workflowumbrella)): nothing revisits that ledger once the
     parent has gone back to implementation, so a ref still held for a recorded consumer that has not ended — an
     orphaned original, or a replacement pointed at the ref — keeps the parent on `blocked`, which the next due poll
     asks again, and a reason is logged each time. So does a `late_consumers` list this binary cannot read, whether or
     not a ref is still held beside it — the retirement below keeps that ledger as history, and an unreadable one is
     none — while the superseded branch, which owes no consumer, is still reclaimed. A record whose cycle identity is
     damaged is held exactly as the umbrella's terminal holds it: any ledger left on it — typed entries, or a
     `late_consumers` list, read or not —
     has nothing to correlate a reclamation to, so the parent stays `blocked` and the error is logged. Settled, the
     parent drops its `split_attempt` and retires the split's late cycle in a write of its own ahead of the flip —
     candidate, register, and cycle identity dropped, both ledgers and `late_retired_cycle_id` kept, inside the window
     the umbrella's terminal retires in, a close latched before it or observed during it ending the cycle instead and
     keeping the parent `blocked` — so the implementation it goes back to measures a candidate of its own rather than
     recovering the superseded one, and a later split cuts a register of its own. An issue that never entered the late
     gate owes nothing and flips at once, and so does a record a retirement left once both its ledgers are readable
     and nothing on them is still owed; either drops any `split_attempt` it records in a write of its own while still
     `blocked`, since the flip sets the label before it writes. Neither drops `split_rationale`: every child is done,
     and the scope the split kept for the parent's own pass is the work the flip hands the parent back to — which its
     first developer spawn, and any fresh session replacing that one, quote off the record (see
     [a split parent's own pass](../workflow/roles.md#session-lifecycles)).
  7. Walk children: any `workflow:blocked` child whose recorded dependencies are all `done` gets relabeled
     `workflow:ready`. A child with no recorded deps is also flipped (vacuous all-done over an empty list). A child
     carrying `paused` or `backlog` is held instead, whatever its dependencies say, and logged among the held while its
     siblings go on: a finished prerequisite lifts and works past neither hold
     ([C-10](../contracts.md#c-10-pauses-and-parks)), and the next walk that reads it with the hold lifted releases
     it. A hold read only behind the claims — applied between the walk's scan and its re-read — releases none of
     them and parks nothing, as a child moved since the scan does, and the next walk scans again. Children
     an ordinary split created — anything but a late split's own register — are released only while the lineage and
     snapshot decision their split was proved on still holds off the parent's record: a refusal (a snapshot entry no
     longer held or released, a base gone, an ancestry damaged) releases none and parks the parent
     `replacement_lineage_unproved`, once. Every such child the walk would release is held to the recognition step 3's
     recovery applies before the first of them is relabelled, with its parent link required rather than
     backfilled: a `parent_number` that is not this parent's number (a float or a
     bool equal to it included), an ancestry that is not the whole group it was owed (any of it, for an issue no late
     split charged), a pointer the parent's ledger no longer keeps for it (the ref released, or the child off
     `late_consumers`), a title or body naming any other ref, a register naming it more than once, or a receipt other
     than the one its split stamped for its slot — the one the dispatcher would hold its seed to once it runs —
     releases none of them and parks the same way. Ahead of that, on a late split's register as on an ordinary
     split's, every child's record is read under its claim and admitted: one admission refuses (a comment that will
     not parse, or one under a version this build does not admit), or one nobody could read, releases none of them
     either, but parks nothing and writes nothing to the child, saying so only in the log, since what it needs is a
     human disposing of that record. That costs one pinned read per released child, and one issue read more: each
     child is read again in front of its own relabel, so a hold or a move landing on it behind the claimed re-read —
     while the records or the lineage are read — holds that child alone, its hold kept, whether its siblings were
     started already or not. Then the parent, fetched afresh: a `paused` or `backlog` applied to it while the walk ran
     releases none of the rest, logged, and the next walk once it is lifted releases what is left. The publication a
     split entered past publication superseded is asked last, so a reopen landing while the child is read holds it
     too. The relabel moves only the workflow label (`move_workflow_label`), so a hold landing even inside that
     lookup stays on the child, which is released with it still standing — and held by the dispatcher until it is
     lifted. `_handle_umbrella` walks through the same checks, and so does the
     split's own same-tick release.
- **Output**: parent → `workflow:ready` (all done and nothing a late split recorded still held), OR a sibling
  unblocked, OR a HITL park, OR a no-op — nothing written, however the issue was edited — for a child still waiting
  on its dependencies or a parent still holding a ref.

## `_handle_umbrella` (label `workflow:umbrella`)
- **Trigger**: each tick `DEPENDENCY_POLL_EVERY_N_TICKS` makes due while the issue is open on `workflow:umbrella`, on
  the same cadence as `_handle_blocked` (only ever a parent — set by the decomposer when the manifest's `umbrella`
  boolean is true).
- **Input**: pinned `children` and optional `dep_graph` on the parent, plus the late generation's obligation ledger
  when the umbrella was made by a late split.
- **Internal flow**: mirrors `_handle_blocked` for the rejected / manually-closed checks and dep-graph walk, a child
  carrying `paused` or `backlog` held as that walk holds it. It is no dependency hold itself: an edit to the umbrella
  still takes the drift reroute ahead of the walk ([above](#user-content-drift-detection)), orphaning its children by
  name, while a waiting child it tracks is asked nothing. The other difference is the all-done terminal: when every
  child reaches `done`, reconcile whatever the issue still owes a remote, and only then post a checkmark comment, stamp
  `umbrella_resolved_at`, set label `done`, and close the issue. A `children`-less umbrella is treated as corrupt
  state and parks.
- **A publication a split superseded is asked about again here.** An umbrella made by a split entered PAST
  publication has two things left that the closed pull request licensed: the children this walk releases, which are
  taking over the work that change carried, and the branch its terminal reclaims, which is the one that change points
  at. The transaction proved the supersession before each of its own steps and then stopped; this handler is what
  runs from then on. So the record's own publication group — which the split's retirement keeps for exactly this,
  alongside the identity, the commits, and both ledgers — is re-read **immediately in front of each of those two
  acts**: by the activation walk before *every* relabel it makes, and by the reclamation before *every* branch it
  deletes. Neither is asked here, one layer up, and that is the point — the child scan this handler takes is a
  request per child and the snapshot rule may spend a read-only probe of its own, so a reading taken before either
  is one the act behind it has already outlived. It is asked a **third and fourth** time on the terminal road — by
  the settlement the terminal waits on, before anything is said, and once more immediately in front of the
  retirement write, since the resolution comment and the latches between them are requests a reopen can land inside.
  A refusal at the second of those writes nothing, so the next dependency poll reads the record exactly as this one
  found it; what it does cost is a sentence already sent, which is why that sentence carries a marker and is gated
  on the **thread** as well as on the stamp the retirement write puts down. Those two are the answer no ledger
  carries: a reclamation that finished owes nothing, so a human who
  restores the branch and reopens the change afterwards finds every entry settled and `done` free to fire — over an
  open change carrying superseded work, with the retirement write behind it dropping the group that could have said
  so. How the marker is scoped, and why nothing is written back for the answer, is in
  [`../workflow/roles.md`](../workflow/roles.md#what-a-cleared-split-actually-does). A pull request somebody reopened,
  merged, or pushed to holds
  all three:
  the children stay where they are (the walk latches, so a reopen between two relabels releases the first and not
  the second), the branch entry stays owed (nothing was attempted, so nothing is recorded `failed`), the terminal
  stays held, and the reason is logged on every dependency poll that holds. It costs one lookup per release and one
  per delete;
  an umbrella the initial decomposer made, or one from a split entered before publication, reads back as no
  publication and pays nothing.
- **And the record that group sits on is not an unfinished size reading.** The same retirement that keeps the group
  drops the measurement, so what an umbrella a late split made carries on its pinned comment is a whole publication
  group, a candidate, and no count — which is also the shape of a tick that died between the freeze and the diff.
  The reconciliation the dispatcher runs
  [ahead of every handler](#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr) asks whether the
  split has settled before it reads any of that: a `late_phase` of `splitting`, `superseding`, or `cleaning_up`, or
  a non-empty `late_split_children` register, and the tick goes to this handler. Without that question every dispatch
  would be held for a human and the walk below would never run
  ([`../workflow/roles.md`](../workflow/roles.md#what-a-cleared-split-actually-does)).
- **What the terminal waits on.** An umbrella made by a late split
  ([`../workflow/roles.md`](../workflow/roles.md#what-a-cleared-split-actually-does)) owes two things — the branch its
  superseded candidate was committed on, and the immutable ref that candidate was preserved under — and this is the
  last tick that could settle either: nothing revisits a closed umbrella, and no other handler reads that ledger. So
  `late_cleanup` retries every `branch` entry that is not `reconciled` — taking down the remote ref, the checkout,
  and the local ref, and settling the entry only once a read afterwards proves all three gone — and deletes each held
  `snapshot_ref` once every recorded direct consumer has **ended** — which all-children-resolved has just made true
  only while the children this handler tracks are the ones the split recorded — proved off the child scan this
  handler already took for every consumer that scan was asked about. A recorded consumer it was not asked about is
  read afresh: after a genuine edit re-decomposed the umbrella the scan is of the replacements, and the originals the
  reroute orphaned are consumers the ref was preserved for — so one of them still open, reopened, or unreadable
  keeps the ref (and the terminal) however finished the replacements are. A replacement the re-decomposition
  pointed at the ref is a recorded consumer too, answered off the scan like any tracked child, so a replacement
  reopened after it resolved keeps the ref the same way. The settlement is asked only where this handler reaches it
  — a poll that finds every tracked child resolved, or one a child's disposition parks — so the ref goes on the first
  such poll after the last recorded consumer (an original, or a replacement pointed at the ref) ends, not on the
  first poll of any kind; an original that ends while replacements are still running frees nothing until they
  resolve or one parks the parent, and the terminal is behind the same settlement, so nothing closes over the ref in
  between. "Ended" is the consumer's
  own issue state, not its label: reaching `done`, being `rejected`, and a human closing it all close the issue, and
  reopening preserves the label — so a child reopened while still wearing `done` is live again and keeps the ref. A
  branch target outside the orchestrator namespace or belonging to another issue is refused rather than deleted; a
  consumer that cannot be proved ended keeps the ref.
- **A park settles the same ledger, and decides no terminal.** All-children-resolved is not the only reading that
  can end every consumer: a child `rejected` and a child closed by hand both park the parent for a human, and both
  closed the child — which is the reading the rule takes wherever that child is one the split recorded. The park
  proves nothing by itself: after a genuine edit the parked child can be a replacement, and an original still open
  or unreadable keeps the ref. Since nothing revisits an *open* umbrella either, a park that returned before settling
  would hold a reclaimable ref and a superseded branch for as long as the human took to answer. So the parked path
  runs the same settlement, handed the fresh scan that parked it and proving the ref against the recorded consumers
  as above, reports only what it actually did, and leaves the park itself untouched: still `awaiting_human`, still
  open, still on `umbrella`.
- **Whether the ledger names every consumer is asked first**, off the record's own phase, because the proof above is
  only as complete as the list it walks: while `splitting` stands the list may be short by a child that already
  exists, so the phase alone cannot show it complete and the ref is reclaimed there only where a sealed ledger or a
  finished child register does, as the boundaries below explain
  ([`../workflow/roles.md`](../workflow/roles.md#what-a-cleared-split-actually-does)). Either side of the loop the
  list is whole — before the split nothing has been created, and past it the loop ran to the end — which is also what
  lets an *empty* list settle a ref no child was ever cut from, the snapshot being retained ahead of the first child.
  A restarted cycle, or a phase this binary cannot type, proves nothing on its own and keeps the ref unless a ledger
  sealed for its cycle, or a child register the record shows finished, proves the list whole. Nor does any phase while
  a replacement split of the same owner (its `split_attempt` still on the record) is short of its own count or records
  a child the list lost: that replacement is off the list, so every pass keeps the ref.
- **The boundary an interrupted transaction stood at is kept, and a phase before the loop is believed only as far as
  the record bears it out.** A phase is not written only forwards: a transaction re-entered after a crash comes back
  through the whole coordinator, so the hold reconciled before anything spawns, the spawn itself, and the
  claim each completion writes would each name a boundary of their own. None of them is written over
  `snapshotting`, `splitting`, or `superseding` — the record refuses that move itself — so a re-entered split
  carries every one of those steps under the boundary it interrupted. That
  matters most in the window with *nothing* recorded, which no ledger can speak to: a child is created before the
  write that records it, so a loop that died between the two leaves an empty list beside a real issue on GitHub, and
  the phase is all that says so. Beside that, the pre-split phases (`measuring` through `snapshotting`) say "nothing
  has been cut from this ref" only on a record that shows no split ever started — a consumer or a split child on
  the ledgers, or the `expected_children_count` the transaction writes in the same durable step as `splitting`,
  ahead of its first create ([phase recovery](labels-and-state.md#late-generation-state)). That same count is then
  asked of any boundary that neither a settled phase nor a sealed ledger has already answered, ahead of the
  pre-split phases, because a record the count proves finished is whole wherever it happens to be standing — and
  more than
  one boundary needs it. `splitting` is two answers rather than one: the phase goes down before the first create
  *and again beside every child recorded*, the last one included, so a crash between that final write and the
  announcement leaves a complete ledger wearing a mid-loop boundary. `snapshotting` is the same question one retry
  later: a transaction resumed after a park rewrites it over whatever boundary it had reached, so a finished split
  comes back wearing the one it started from. Reading either as mid-flight retains the ref for good and holds the
  terminal with it, since nothing revisits a cancelled owner to move the phase on — so the count is compared
  against the positional register the loop appends to, and a register that reached it is a loop that finished. A
  stale count from an ordinary decomposition of the same issue reads the same way and is meant to — being wrong in
  that direction keeps a ref and holds a terminal, where being wrong in the other deletes the only copy of a
  child's work. Past the loop no corroboration is needed: the transaction reaches `superseding` only once every
  child is created *and* recorded.
- **The delete is a small transaction.** The proof above is a reading of live issues and cannot be reproduced, so the
  entry is written `reclaiming` *before* the delete — which is what stops a tick that died between the push and the
  record of it from leaving a ref the ledger calls retained and the remote no longer has. Every recorded consumer is
  then re-read **past that write and immediately ahead of the delete**, because the scan the pass qualified the ref
  on was taken before the branch half ran and before anything was recorded, and each of those steps is a request a
  human can reopen a consumer during. A consumer that came back inside that window keeps the ref: nothing is asked of
  the remote, the entry stays `reclaiming`, and the terminal is held. What is left is the delete request itself,
  which is irreducible.
- **That last reading is taken under every consumer's claim, over records admission takes.** The scan the pass
  qualified the ref on was taken under no claim, and the delete is a decision about every issue cut from the ref, so
  each recorded consumer's writer claim is taken — `alongside` a handler of this poller's own, as the notices are —
  in front of the re-read, and held through the delete and the notices behind it. Behind those claims each consumer's
  pinned record is read and held to admission. A consumer another poller holds, and one whose record admission refuses,
  keeps the ref exactly as a reopened one does — nothing is deleted, the entry stays `reclaiming`, the terminal or the
  parent's hand-off is held, and the refusal is said only in the log — and that holds for a consumer closed on `done`
  and for an original the parent's current manifest no longer tracks alike, since a consumer whose record this build
  cannot read is one it cannot say the ref no longer matters to. The ref stays on the remote for whoever disposes of
  that record; once every consumer reads admitted on a later pass, the delete goes ahead as above. A consumer with no
  pinned record at all is fresh and admitted. The ownership proof, the leased delete, the consumer-ledger membership,
  and the recovery below are unchanged.
- **A recorded decision buys one thing.** A later visit acts on a `reclaiming` or `failed` entry only to **finish a
  delete the remote already took**: past the consumer proof it costs one read-only ask about the ref itself and
  qualifies only if the remote no longer has it. A ref still there is one a reopened child may still be cutting
  from, and no record of a past decision outranks the reading in front of it. A transport that raises rather than
  answering is read as the refusal it is, so no attempt is ever spent without a typed `snapshot_delete_failed`
  behind it.
- **The children are told before the entry closes, and told with a comment.** After a delete the remote accepted,
  and before the entry is written `reconciled`, every recorded consumer gets one comment saying the snapshot has been
  reclaimed and that reuse now needs an explicit new split cycle. It carries a hidden marker naming this owner, cycle,
  and generation, so a consumer already holding one of ours is not told twice. The ref is never recreated. Each
  comment is posted under the consumer's claim over its pinned record read behind that claim and admitted: one whose
  record admission refuses is told nothing and said only in the log, and its notice stays owed — so the entry stays
  `reclaiming` rather than reading as delivered, even on the recovery that finds the ref already gone.
- **A cancelled cycle tells none of them.** The receipt is what a live split owes children it is still responsible
  for; an ending a human's close forced is responsible for none, and leaves each of them exactly as it found it —
  the entry reconciles on the delete alone. Nothing about the ref goes unsaid: the transport drops this host's
  mirror *before* the remote ref and refuses the whole reclamation if that copy cannot be proved gone, so a child
  reopened afterwards finds no mirror, asks the remote once, and is stopped and told by its own guard — which is
  where the receipt would only ever have been read anyway.
- **This owner never writes a consumer's pinned state.** That comment is written *whole* by whoever writes it, so a
  handler of the child's own that read it before this pass and wrote it after would silently undo anything recorded
  here — and a label is no proxy for "no writer": a terminal finalize sets `done` / `rejected` *before* its last
  write, and closed `workflow:ready` / `workflow:blocked` are swept by nothing, so a consumer left on one never
  becomes terminal at all. A comment is appended rather than rewritten, reaches a consumer in every state a consumer
  can be in, and cannot be lost. What acts on it is the child's own guard (below). A consumer the pass could not
  reach, one another poller holds, one whose record admission refuses, or one whose thread it could not read or post
  to, leaves the entry `reclaiming` rather than reconciling it — reconciling is what stops anything coming back, and
  for a closed owner this pass is the only thing that would. A refused delete tells nobody.

## The agent-run-limit hold (every dispatch, ahead of every handler)
- **Trigger**: `_route_issue_to_handler` on any OPEN issue whose pinned comment carries `awaiting_human` with
  `park_reason="agent_run_limit"` — the durable state an issue is left in once it has spent every agent run its
  lifetime ceiling (`MAX_AGENT_RUNS_PER_ISSUE`) allows. It shares the pinned read the guards beside it take, so it
  costs no extra comment walk. The park itself, the sentence it owes, and the fields behind both are in
  [`labels-and-state.md`](labels-and-state.md#pinned-state). What hands the park an exhausted reading is the tracked
  spawn boundary itself ([The agent-run circuit](labels-and-state.md#the-agent-run-circuit)), never a stage handler:
  the ledger is read where a run is about to be spent, so this hold is what a park taken there leaves behind.
- **Why here and not in a stage**: the issue this is about is one *every* handler below would touch, and each in a
  way that is right about some other park. `awaiting_human` routes `implementing` to a resume on the next trusted
  reply, the conversation stages to the answer their agent asked for, and the spent-budget holds to a command that
  buys another attempt. None of those buys back a run, and a lifetime total is spent once — no window elapses under
  this park — so it is held once, ahead of the table, rather than taught to thirteen handlers.
- **Where in the order**: behind the two guards that RUN rather than merely answer — a cancelled cycle's own ending
  and the restart an operator authorized — because both are endings rather than work, and a park that outranked them
  would leave each owed for as long as the issue is stopped. Ahead of everything else, including the
  live-adjudication and reuse guards.
- **What it does**: replays the sentence the park still owes (nothing below it runs to say one, so a notice a refused
  post or an unreadable thread left owed would otherwise stay owed for good), logs the hold once per dispatch,
  records a `standing` phase on the `agent_run_limit` event stream, and returns before the label's handler is
  reached. The notice of a park already explained is not repeated, however many dispatches meet it, though a command the
  hold refuses is still answered (below).
- **Work that has ENDED steps past it**, on the grounds the hold is a question rather than a filter: what an ending
  reaches below is a terminal that finishes the issue rather than a road that spends anything on it, and the park is
  permanent — a lifetime total buys no clock — so an ending this hold refuses is one nothing else reaches. Two facts
  say so and the free one is asked first. A closed ISSUE the object in hand already shows (the poll's own reading
  counts beside it). The PULL REQUEST the record names is the half it cannot: a merge leaves the issue open until a
  stage terminal reads it, and a close nobody merged leaves it open for good, so `implementing`, `validating` and
  `documenting` — which drain both endings at handler entry — would never get to. That reading costs a request per
  parked issue per dispatch and fails *open*: a remote that would not answer leaves the hold where it was.
  Nothing it lets through can spend a run either: the circuit every launch goes through reads the same ledger and
  refuses on it, so what a lifted hold buys is the terminal and nothing else.
- **The one thing that lifts it** is a trusted `/orchestrator add-agent-runs N` (`workflow/engine/run_grant.py`, over
  the request `workflow/engine/run_grant_request.py` reads out of the thread for it), read off the unread thread of an
  OPEN issue once the park's own sentence has been said, and nowhere else — the ended-work exemption above is asked
  first, since what an ending reaches is a terminal rather than a road that spends anything. A thread this tick
  could not read is a park held one more poll: silence buys nothing.
  Valid — an exact positive whole number no larger than `MAX_RUNS_PER_COMMAND` — it writes the allowance as exactly
  `used + N`, takes this park down and puts back the park the refused launch was on (`agent_run_limit_displaced`),
  ratchets the watermark as below, records `granted`, and lets the tick go on past the hold to the guards behind it, any
  of which can still stop it short of the stage handler. The watermark moves to the last trusted comment of the batch
  read, and past it only as the thread, read again behind the acknowledgement, allows: through our own comments and no
  further than the first that is not ours, so a comment that arrived in between stays unread with the acknowledgement
  above it, and not at all where that read fails. Where somebody else's comment comes before one of ours in the batch,
  that walk starts from the watermark as it stood instead and stops at the first comment that is not ours, which leaves
  the command unread. That is so of replies a refused resume had frozen, which the park's bounded notice left unread for
  that resume to run on from its own frozen batch once a tick reaches its stage, and of a command answered again because
  the write behind its first answer was lost, whose receipt already follows it. Anything else leaves both counts
  untouched: a malformed, zero, negative, or excessive request earns one marker-scoped receipt and a `refused` phase
  under a park that still stands, and an untrusted one is answered with nothing at all. The fields, the markers, and the
  ordering are in [`labels-and-state.md`](labels-and-state.md#pinned-state).
- **The one exemption is work that has ENDED**, and it covers two facts rather than one. What an ending reaches
  below is a terminal — the merged, rejected, and human-closed finalizers, and the cleanup sweep that settles a
  generation ledger — and each of those ENDS the issue rather than spending anything on it, so refusing them would
  leave a spent issue permanently mid-ending: a pull request nothing finalizes, a receipt nobody posts, a ledger no
  sweep settles. A closed ISSUE is the free half, and the poll's own closed reading counts beside the object's, since
  an issue closed when it was enumerated is one the tick was routed on the strength of. The recorded PULL REQUEST
  having merged or closed is the half the issue's flag cannot show — described above, read fail-*open*, and asked
  **ahead of** the command below, since reading that command mutates and nothing a human has already decided should
  buy runs it will never spend. What it means turns on the **label** the tick was routed on
  ([the `discussion` carve-out](labels-and-state.md#pinned-state)).

## The developer-report transaction (every dispatch)
- **Where it sits in a report's life**: the stations every road's report passes — who writes and who publishes it,
  its identity and location, ready versus verified, the evidence, this recovery, review-subject freshness, and the
  round each road spends — are laid out end to end in
  [the developer report lifecycle](../workflow/conversations.md#the-developer-report-lifecycle).
- **Trigger**: `_record_stops_the_tick` on any issue whose pinned comment carries `developer_report_pending`. The
  owner is `workflow/engine/report_transaction.py`; the record it reads is described under
  [pinned state](labels-and-state.md#pinned-state).
- **Why it is here rather than in a stage**: the record is durable and the publication that follows it is not, so a
  tick that dies in between leaves an issue whose pinned comment says a report is owed and whose pull request does
  not carry it. Nothing on the stage that recorded it would go back for that — the handler spawns a reviewer,
  resumes a developer, or reads a pull request it believes is up to date, while the report the next reviewer needs
  sits in a record nobody is reading.
- **What a stage does first**: the publication that records a transaction also tries to complete it, on the tick it
  pushed, over the world it has just proved for itself — the initial implementation delivery is the road that does
  (`_handle_implementing` below). The fix loop on an open pull request binds its report on the tick its push lands, or
  at once for a report alone, and completes it by calling this very reconciliation there rather
  than posting on a proof of its own — a requirements-drift resume (the
  [user-content drift](#user-content-drift-detection) routing, `workflow:resolving_conflict`'s included) and a
  reviewer-requested round on either side of a park
  (`_handle_validating`'s `changes_requested` arc and `_handle_fixing` step 9) both do, with
  `_handle_validating`'s report hold behind them for a delivery a later push carried. The rewritten-head report
  refresh that hold runs (`_handle_validating` step 3) does the same with the report alone it asks the developer for,
  binding and completing it on the tick it records it. So this reconciliation finishes the ones
  that did NOT complete there: a post GitHub refused or never confirmed, a process that died in the window, a
  settlement whose write was lost.
- **Where in the order**: behind the pause (the dispatcher's hard-skip screen, one level up in `_process_issue`),
  the restart and cancellation guards, the agent-run-limit hold above, the live-adjudication refusal, the
  hold on a recorded squash no approval stands behind publishing (`squash_approval.holds_the_dispatch`), the
  outstanding-publication reconciliation (`late_reconcile._reconciles_published_work`), and **both** readings of
  the auto-rebase anchor — the one ahead of that reconciliation and the one asked again behind it; ahead of the
  reuse guard below it and the stage handler. It is last of the reconciliations because its own evidence asks
  whether the commit the report is about reached the pull request — and a candidate the size gate froze and never
  counted is exactly the case the reconciliation above settles, so asking first would read a commit mid-gate as one
  whose code was never published and stand down every tick. The second anchor reading is the other half of the same
  boundary: a pair settled by the leased push it earns leaves the pull request carrying the replay with the anchor
  still pinned, and a report published between the two would go onto work no recovery has finalized while its own
  evidence proved that world sound. Terminal work is not a guard above it: this owner asks that itself, below.
- **Work that has ended is handed straight back**, ahead of every reading and without a write, and it is asked two
  ways. A **closed issue** is one a human ended, and the stage terminal that drains one runs *behind* every dispatch
  guard. A **`done` or `rejected` label** is the other, and it has to be asked here rather than left to the
  dispatcher: the handler table resolves a terminal label to no handler at all, so the no-op behind this guard
  protects nothing — an open issue somebody has already marked finished would otherwise publish a report and record a
  handoff on its way to that no-op. Either way the record, like the branch and the debt beside it, is left exactly as
  it stands — and for the reopen that may yet make it live again. A `paused` / `backlog` issue never reaches this
  guard at all: the hard-skip screen is one level up, in `_process_issue`, and returns before the routing that runs
  the dispatch guards.
- **What it proves before completing anything**, in this order: the pull request the record NAMES, read by its
  number, still open, on the recorded branch, whose head is in this repository and is standing on the recorded
  commit; then a checkout on this host, clean by a `git status` that actually ANSWERED, standing on that commit; then
  the recorded branch fetched, and one divergence reading against the tip it resolves showing no unpushed commits, no
  remote that has moved on, and a tip that IS the recorded commit; then the code-publication receipt read as one sound
  group and then naming both that commit and that pull request; and finally the issue's requirements still hashing to
  the revision the developer run was handed. Nothing is inferred from an absence, and no reading here answers with an
  exception: computing the requirements revision walks the issue's comments, so a request that raised would otherwise
  leave the guard through the dispatcher and out of the tick instead of holding.

  **The pull request is selected by its number, not searched for by the commit.** A number is unique in a repository
  and a search is not: several pull requests can stand on one branch carrying one commit — a replacement opened
  beside the original, a second thread raised against another base — and a search answering with whichever it
  reached first would refuse this transaction on every tick for the rest of the issue's life while the pull request
  the record names sits open on the very commit the report is about. What a search did prove and a bare number does
  not is that the work actually got there; that is not lost, because the head read off this object has to *be* the
  recorded commit, which is strictly more than carrying it. The branch and the head repository are asked of the same
  object, since a fork carries this repository's ref names over somebody else's commits. Every read of that reading sits
  inside the hold boundary and not just the fetch, so a member that will not read holds exactly as a failed fetch does.

  **The pull request is read first, past the check that the record names this repository, and that is a correctness rule
  rather than a cost preference.** The terminal that drains a merged or closed pull request runs *inside* a stage
  handler, which is behind this guard — so any refusal
  taken before the pull request has been looked at can hold the tick in front of that terminal. A merge whose branch
  GitHub auto-deleted is the case that bites: the fetch the remote reading takes fails, the tick holds, and an issue
  whose work is finished never reaches the handler that would finalize it. Asked first, a finished pull request
  retires the transaction and the stage runs. The ending is asked before the branch and the head for the same reason:
  a pull request that is over needs no report whatever those now say.

  Two of those are easy to under-ask and are worth naming. *Standing on* the commit is what licenses a report, not
  carrying it: a head pushed past it leaves the commit in history while the work under review is no longer what the
  report describes. And the receipt is asked as a GROUP before either member is believed, because
  `_record_publication` writes all three keys on every receipt and clears all three on none — read member by member, a
  partial group answers "no receipt" and the transaction would defer forever instead of naming the field a human has
  to repair.
- **Outcomes**:
  - **Settled** → for a publication, the report is posted as one comment scoped by the transaction's receipt (so a
    retry looks for what an earlier attempt landed before it posts, including the post whose response was lost),
    and the comment id it landed as is required: this road publishes a *comment*, so a location with no comment id
    would be the pull request's description — a different place holding somebody else's text — and recording that
    would be a false "exact" location for every later reread; for a verification, nothing is posted and the named
    location is re-read, requiring both a trusted author and content that still hashes to the revision verified.
    Either way one `developer_report_current`, one `developer_report_handoff`, the consumed watermarks, the
    route's round / bookmark fields, and the debt the record left land in a single write with the drop of the
    pending record. The handoff also names the issue's workflow LABEL, read ahead of that write off
    the issue this road re-reads for the requirements rather than off the copy in hand — a human who relabelled
    while the developer ran is invisible there — and fail-closed, since the labels are a lazy read and a settlement
    raising out of that line would leave the report published with the transaction still outstanding. The
    `fixing_round_settled` mark is REPLACED by the same write, never merely left: retired first and put back up only
    where this record's own frozen spends carry it, so a mark an earlier settlement raised elsewhere cannot outlive
    the handoff it was about. That write is
    composed whole before any of it is installed, so a settled record its own writer refuses lands none of itself
    rather than dropping the pending record beside a report nothing says the pull request carries. Reaching that
    refusal is a record this build did not write, so it is logged at ERROR and the tick is held with the
    transaction still owed rather than retried quietly. The write is the
    [guarded commit](labels-and-state.md#pinned-state) `workflow/engine/report_settling.py` lands over the comment
    read afresh behind the post or re-read: it owns exactly what it settles and is decided on every report record,
    the handoff, the debt and park it may retire, the undescribed-work flag, and the pull request, branch and
    code-publication receipt the evidence proved, so another road's evidence, verdict or usage written meanwhile
    survives, a watermark keeps both roads' moves, `delivered_through_comment_id` excepted, the comment-id ledger is
    merged within its bound (`comments._track_orchestrator_comment`),
    and anything it was decided on that moved refuses it with nothing written — see **Held** below. The tick
    otherwise carries on to the handler.
  - **Held** (tick stops, nothing written) → a reading nobody could take, and only that: an unreadable worktree or
    head, a fetch that failed, a recorded pull request that would not read, an issue whose comments would not read
    (the requirements revision is computed from them), an issue that would not re-read for the settlement's own
    last look at those requirements, a post or re-read GitHub did not confirm
    (`ReportPresence.UNCONFIRMED`), and a verification whose AUTHOR would not read — `user` comes off the object
    GitHub handed back and `login` comes off that, so either is a request that can fail, and a failure is nobody
    saying rather than an author this deployment refuses. Beside them is the one damaged reading that holds rather
    than parking: a code-publication receipt group with some of its members and not others. And beside those, the
    settlement's own guarded commit or its preparation where it did not land over the comment the tick read — a
    record it was decided on or a field it writes moved by another road, a comment replaced, no longer parsing, or
    refused admission,
    an edit refused as moved, a final candidate that would leave the reviewer round or the fixing hand-back behind it
    no room — or where it went out and was never confirmed: the tick's state is withheld, so nothing behind it is
    written, and nothing is posted where the preparation refused. Any refusal below that comes *after* the post or
    re-read went out — a reading short of PRESENT, an untrusted author, requirements edited under it — asks the
    comment once more first, and is held here instead where another road wrote it meanwhile: the tick's state is
    withheld, so the stage behind writes nothing back over that road's evidence, verdict or newer record. The next
    tick asks again — a report already posted is looked for by its receipt before any post, and a settlement
    that landed after all leaves nothing owed, its round spent and its readers advanced once. A pull
    request nobody could read holds *without* parking anything: the damage is still damage, but whether it stands
    in front of a terminal is exactly what could not be established, so the tick that can establish it is the one
    that decides.
  - **Stood down** (tick carries on, transaction still owed) → every *definite* refusal. The structural ones: a
    dirty tree, a head that moved, a checkout on another host, a commit the pull request does not carry yet, a
    publication receipt naming another commit or another pull request, a recorded pull request on another branch
    or built from a fork, requirements a human edited — asked with the rest of the evidence, and once more over the
    issue read afresh after the post or re-read and before the settlement is written, since that request is long
    enough for an edit to land under it. And the ones about the report itself: a comment of ours under
    this receipt that no longer renders as the report (`CHANGED` — somebody edited it), a verification whose
    location no longer holds anything (`ABSENT` — somebody deleted it), and a location whose author this deployment
    does not trust. And one about the pinned comment itself: a settlement that would no longer fit it. The room was
    measured when the record was accepted, but a transaction that stands down lets the routes behind this guard run
    and each of them writes to that same comment, so what was reserved can be spent by work entitled to spend it —
    and the check is taken again here, *before* the report is posted, since a refusal after it leaves a comment on
    the thread that no write can ever record. It is taken as the settlement's own guarded commit PREPARED over the
    comment read afresh, with the same measurement as its check, so room another road gave back since the tick read
    the comment is room; a comment too full that is still the one the tick read stands down here, while one another
    road moved meanwhile holds (**Held** above). The commit behind the post is held to the same room over its final
    candidate, with the settled records as they land — never more than the measurement before the post — so another
    road that filled the comment during the post refuses it with the transaction kept, rather than leaving the
    hand-back a fixing round's settlement owes no room. Each of those is cleared by a route *behind* this guard, or by
    a human on the thread — the publication gate that pushes the commit, the drift resume that answers the edit, the
    dirty-worktree park, the park whose clearing gives the room back — so holding them would strand the issue behind
    the very handler that fixes them, or in front of every route it has for as long as one edited comment stands.
    A report the thread still shows under its receipt is not posted again on that path: only an `ABSENT` reading
    reaches a post. One refusal that would
    otherwise park stands down here as well — a damaged record on an issue another route has already parked; see
    **Parked** below.
  - **Retired** → the recorded pull request has merged or closed; the record is dropped rather than retried forever.
    Reading by number is what makes this reachable at all: a thread somebody force-pushed off the recorded commit is
    invisible to a search by commit whether it is open or closed, so an ended one would otherwise stand down on
    every tick for the rest of the issue's life over work that is finished. The drop is a guarded commit decided on
    every report record, the handoff and the park reason, owning only the pending record and this owner's park: what
    another road wrote meanwhile survives, a newer record or park it wrote is never dropped with the one the tick
    read, and a drop that did not land, or landed unconfirmed, holds the tick.
  - **Parked** (`park_reason="report_record_damaged"`) → the issue CLAIMS a transaction this build may not act on,
    or claims a settled record beside it this build did not write. Every one of these is judged *before anything is
    settled* and *behind the pull-request reading*, and both halves of that matter. Before settling, because both
    companions are records a settlement writes over: a damaged current report waved through as an absence is
    replaced the moment this transaction settles — after its report has been posted, which is when the evidence an
    operator would have repaired it from is gone. Behind the pull request, because a park is the one answer the
    tick that takes it cannot take back: taken over work that has already merged it strands the issue in front of
    the terminal that would have finished it, for as long as the damage stands. An **ending retires the
    transaction whatever the records beside it say**, and nothing is written over them on that road, so the
    evidence an operator would repair them from survives the drop. Five shapes reach the park.

    A **pending record that will not read** — the one answered *ahead* of the pull request, and the only one that
    can be, since a record nobody can read names no pull request to ask an ending of. A **settled record claimed
    and unreadable** — `developer_report_current` or `developer_report_handoff` on the comment in a shape its own
    reader refuses, or missing beside the other; the first waved through as an absence is quietly replaced by this
    settlement, and the second is a completed transaction nobody can recognize whose report is then published a second
    time. A **settled pair that contradicts itself** — both records readable, naming two pull requests, two revisions or
    two commits; they are written in one write off one pending record, so a pair that disagrees is one nothing here
    produced. That one is asked of the pair alone, with no reference to the transaction in hand or to any receipt,
    because under a *previous* transaction's receipt nothing else ever would: such a pair is never compared against the
    record being reconciled, so a disagreement left standing would be replaced by the very next settlement rather
    than seen. A **handoff carrying this transaction's receipt while disagreeing with it** — believed on the
    receipt alone it would drop a record whose report was never published. The current report beside it is held to
    the pending record's **whole subject**, not just the pull request and revision the handoff can also carry,
    since a current report naming another branch, repository or requirements revision would otherwise read as this
    transaction's completion — and to the **content** as well, which is the only half of a settled record that says
    which report actually landed: a publication to the digest of the text it carries, a verification to the exact
    location and revision it read, both of which a settlement copies across unchanged. The KIND of place travels
    with that content. *Which* comment id a publication landed under is not asked — that id is GitHub's answer to a
    request the transaction had not made when it was recorded — but that there **is** one is, because this road
    posts a comment and refuses to settle a post whose comment it could not read. A `null` comment field is the
    pull request's *description*, which a verification legitimately records (it re-reads the pull request's own
    body there) and a publication never writes; accepted on the digest alone it would drop a pending record with
    its report never published. A subject and a revision
    agree between a transaction that published this text and one that published some other text at the same
    revision on the same commit, so without the content a record whose digest and location belong to nothing this
    transaction did would read as its completion. And a handoff is believed only beside a current report at all,
    since the two land in one write and a handoff without one is a settlement that never happened. Last, a
    **record a newer current report has already passed**, which settled would replace the pull request's newest
    report with an older one.

    None of the five is a shape this build produces, so which record to believe is a human's question. Announced,
    and held silently while that park stands; repairing the pinned comment, or clearing the field to abandon the report,
    resumes it with no agent run.

    A park **another route** already holds is never replaced, and no park of this owner's is taken beside it: the
    pinned flags are single, so writing over an `agent_timeout` would discard an obligation a stage is still waiting
    on — and the retirement below would then clear `awaiting_human` for a question nobody answered. That case
    **stands down rather than holding**, and the difference is whether either park is ever answered. What clears a
    foreign park is the stage handler *behind* this guard — the awaiting-human branch that reads the human's reply,
    recovers a transient park, or times one out. Held here, that branch never runs, so the park never clears, so
    `awaiting_human` stays set and the next tick holds for the same reason: both parks stand for the life of the
    issue and neither the damage nor the recovery is ever announced. Stood down, the handler runs and answers what
    it is waiting on, and the tick after that park clears is the one that takes this owner's park and announces the
    damage. Nothing is lost by waiting for it — the issue is already awaiting a human, and the record is untouched
    and still unreadable when that park goes.

    This owner's own park is its to retire as well as to take: both endings clear `awaiting_human` and the reason,
    because a park nothing takes back leaves every stage behind the guard reading the issue as waiting on a reply
    nobody owes. No other owner's park is ever touched — each of those belongs to a stage still waiting for what it
    asked for. The retirement is the drop's guarded commit, so it lands beside whatever another road wrote since the
    tick read the comment and never over a record or park that road wrote in its place.
- **Replay**: a settlement the comment already confirms for this transaction — a handoff under its receipt and the
  current report beside it, both matching the record — drops the record without publishing again. The
  settlement and the drop are one write, so only a record put back beside its own settlement reads so.
  Watermarks only ever move forward and the round is applied from the pair the transaction froze, so a replayed
  settlement counts nothing twice and swallows no comment posted since.
- **Output**: no label change, ever. This owner publishes a report and settles a record; which stage runs next is
  the handler's.
- **A captured completion's way in**: a developer return a report-producing road captured whole
  (`developer_completion`, [pinned state](labels-and-state.md#pinned-state)) enters this transaction through the
  delivery's own recording, never beside it: its transfer (`workflow/engine/completion_handoff.py`) mints the
  delivered report from the captured outcome under the road's frozen route, requirements, delivered input and round,
  decided on every record the road froze and on what the caller's road decides its own recording on, the latter held
  to the caller's own reading of the comment as a recording with no capture is, so a record another road moved
  between the caller's decision and the transfer's read refuses it, and rewrites the capture as handed off in the
  same commit, so the report has one durable owner on either side and
  the binding behind it holds the publication to the branch and commit the captured run reported on — the handed-off
  capture is neither replaced nor retired until the transaction it becomes settles, save by a later capture carrying
  it while its delivery still stands unbound, which holds that delivery to the same commit and, invalidated rather
  than handed on, retires still carrying it, and no binding lands beside a capture nobody can read. The capture
  is taken only where it, and then that transfer, the binding, and the settlement, still fit the comment with every
  terminator escaped, and the transfer, the binding, and the settlement are each measured that way again over the
  comment they land on. The implementing stage captures and transfers its runs' reports
  ([`_handle_implementing`](#_handle_implementing-label-workflowimplementing)), and so do the validating and fixing
  stages for the fix a reviewer's change request hands its developer, on the run its handoff launches
  ([`_handle_validating`](#_handle_validating-label-workflowvalidating) step 6) and the resume of its parked round
  ([`_handle_fixing`](#_handle_fixing-label-workflowfixing)), and the fixing stage for the resume answering a pull
  request's human feedback, and every stage a requirements-drift resume runs on for that resume
  ([user-content drift](#user-content-drift-detection)), whose transfer carries none of the input its road settles
  for itself; this reconciliation reads no capture of its own. A pending capture is decided behind it,
  by the [captured-completion recovery](#the-captured-completion-recovery-every-dispatch), and from the transfer on the
  delivery and this transaction hold the checkout out of the base refresh the capture held it out of before.

## The verification-evidence transaction (every dispatch)
- **Trigger** — After the developer-report transaction, `_record_stops_the_tick` checks for a pinned
  `verification_evidence_pending` before running the reuse guard. The owner is
  `workflow/engine/verification_transaction.py`. The four records and the revision floor are described under
  [pinned state](labels-and-state.md#pinned-state). Its live producers are four. The returned-verdict disposition
  (`stages/validating/review_disposition.py`) records the transaction `review_claims.py` mints from a reviewer's
  declared commands beside its verdict, in the write persisting that verdict, and publishes it through this same
  reconciliation; the recovery of a verdict an earlier tick left waiting (`stages/validating/review_resume.py`)
  records no transaction. And the approval's squash records a carry-forward onto the head the squash published -- of
  the passing run the approval's verify gate made on the approved head, or else of the evidence its approval rests on
  (`stages/validating/squash_evidence.py`, see
  [`_handle_validating`](#_handle_validating-label-workflowvalidating)), in the write settling the squash's handoff,
  for the next tick's reconciliation to publish. And the finish of a landed automatic base rewrite records a fresh run
  of its rewritten head, or a carry onto it, and publishes and settles it itself before its route, through this
  reconciliation's own answer (`verification_transaction.answers`) with the attempt still standing (the
  **base-rewrite evidence** bullets below): a standing auto-rebase anchor outranks this guard, and the guard asks the
  anchor again itself, so whoever calls it leaves that transaction to the finish -- or the recovery that completes it
  -- while the attempt stands. And a final docs pass records the orchestrator-executed run of the configured commands
  on exactly the docs commit it published, in the completion that hands the issue to `in_review`, beside the
  `docs_final_provenance` naming it ([`_handle_documenting`](#_handle_documenting-label-workflowdocumenting) step
  12), for the next tick's reconciliation to publish and settle, the record licensing that run to answer for the
  approved review at the docs commit; the base refresh holds the branch until it does. An issue without the record
  passes through reading nothing and writing nothing.
- **Why it is behind the report transaction**: evidence answers for a review subject that names the developer
  report, so a report still owed is a subject about to move — the proof defers to it, and the report settles first.
- **Stands aside**: a closed issue, a `done` or `rejected` label, a hard-skip control label, or no workflow label at
  all. Nothing is published or dropped, so a reopen or a relabel finds the record as it was. The publication asks the
  same again of the issue read afresh right before the post, and the settlement once more after it, and neither
  writes anything at all where it no longer holds (`workflow/engine/verification_unguarded.py`).
- **Outcomes**:
  - **Settled** → the pull request (the one `pr_number` pins), branch, checkout, tested and target trees, configured
    context, the recorded review subject (`review_returned_subject` for a reviewer's account, `review_subject`
    otherwise), the settled report re-read at its location as a reviewer is handed it, the subject passing that reader's
    own rules (requirements the round was due, a report not stale against it -- a report older than a baseline that is
    the subject's own requirements is not stale, since only settling the reply that bought the round leaves one), and
    the requirements all PROVED -- and, for a transaction a landed base rewrite's finish answers under its standing
    anchor, the head still on the base tip its replay was made onto, asked last
    (`verification_proof.ProofReading.anchored`); behind those requests and the settlement's room, right before the
    post, the readings no guarded commit holds are taken again (`workflow/engine/verification_unguarded.py`) -- the
    anchor's landing and base, then the issue fetched afresh, still live work and its requirements hashed over that
    very reading, and the configuration last -- so an issue edited, a base advanced, or a command configured
    otherwise while the proof's requests were answered posts nothing (a carry, or a transaction published under a
    standing anchor, is abandoned on it as on the proof's own refusal); the
    artifact is posted (or found where an earlier post's response was lost: a comment of ours under its receipt that
    reads back, in the compact format, as exactly this artifact -- identity, commands, transcripts, and digest --
    whatever body the writer would give it now, and that comment is neither rewritten nor posted again); a carry that
    copied the current evidence's transcript names that source (`copied_from`, which a carried reviewer's account
    without one reads as damage and is dropped), which is re-read ahead of the post and again at the settlement and
    has to still be the current record, its artifact the one that settled and carrying exactly what was copied
    (`verification_current.copied_source_verdict`); the issue and the pinned
    comment are read afresh, the comment has to carry every bound record as the tick held it, and the whole proof is
    taken again over them -- the artifact re-read at the comment it landed as, right behind the pull request, has to
    be exactly this transaction's (edited or deleted meanwhile, it stands down), and every other reading of the proof
    is taken behind that re-read, so a requirement edited, or a head pushed or a base advanced under a standing
    anchor, while it was answered stands
    it down too; the comment is read once more behind those requests and has to still carry every bound record --
    `review_approved_subject` among them -- as the proof read it (a subject removed or replaced meanwhile stands it
    down, the move kept); the artifact is re-read once more behind all of them and has to still be exactly this
    transaction's, so one edited while the settled report or anything else was read stands it down too; and behind
    that the readings no guarded commit holds are taken last, in this order -- the
    anchor's landing and base asked again, then the issue fetched
    once more, still live work and its requirements hashed over that very reading, and the configuration read once
    more last of all; then one guarded commit
    (`workflow/engine/pinned_commit.py`), composed
    over that last reading, makes it current, moves the earlier current evidence into history as superseded, records
    the handoff, drops the pending record, and merges the artifact's id into the ledger, within that ledger's bound
    (`comments._track_orchestrator_comment`) -- laid over the comment read
    once more, which has to still carry every bound record as that last reading did, with every field the settlement
    does not own (a usage total, a watermark, another road's verdict) kept as it reads then. The room
    for it was proved before the post: the settlement, staged at its widest with the artifact's ledger entry reserved
    against the ledger as it stands, is prepared over the comment read afresh, and a comment another road filled, or
    whose bound records moved, since the tick read it posts nothing.
  - **Held** → a reading nobody could take: the pull request, the fetch, the divergence, a lookup of what a commit id
    names that answers neither a type nor an absence, the tree of a commit this repository holds (an empty tree read
    for one is that read failing), the report's location, the requirements, an
    unconfirmed post, the issue re-read right before the post, or the issue, the pinned comment, or
    the artifact re-read before a settling or retiring write -- a pinned comment replaced, no longer parsing, or
    refused admission included, over which nothing is written -- or a
    settling commit that went out and was never confirmed. The next tick asks again, and finds either nothing owed or
    the same transaction to settle over the same artifact, with no second history entry.
  - **Stood down** → a moved head or branch, an absent checkout, an id that is not a commit itself or that git says
    names no object here, a different tree, a moved configuration, a pinned `pr_number` naming another pull
    request, a report still owed (a
    delivery, a transaction, or an undeliverable park), a review subject absent, replaced, about another head than the
    target, or carrying requirements its round was not due, a report settled after the review, stale against the
    subject, or deleted, edited, or out of step with its handoff, an issue that, read again, is no
    longer live work (read so right before the post, nothing is posted or written at all; one that ended before
    another refusal and was not read again first does not stop what that refusal does, a carry's abandonment
    included), edited requirements,
    an edited artifact (a comment of ours under the receipt that carries no hidden payload, showing its commands in
    view as an earlier build published them, reads as one and is left as it stands), a bound record that moved on the
    pinned comment before or while the
    artifact was posted or under the settling commit, a pinned comment that moved under that commit's edit, or a
    settlement the comment no longer has room for, before the post or behind it. A refusal ahead of the post, or a
    lookup that finds an edited artifact under the receipt, attempts no ledger entry. A settlement refused once the
    post or the lookup gave the artifact's comment id may record that entry with the transaction's abandonment or
    attempt it alone; which of the two, when neither is attempted, and what each refusal leaves are said with
    [the evidence records](labels-and-state.md#pinned-state). The transaction stays owed for the route that answers it
    -- save a carry onto a head it did not run on, which an approval's squash records onto the head it
    published, and the finish of a landed automatic base rewrite onto its rewritten head (the **base-rewrite evidence**
    bullets below), and which is not kept for a later route to answer: refused on anything but a reading nobody could
    take -- its proof ahead of the post, the source it copied edited, deleted, or no longer current (a publication
    retried over a lost response included), its own artifact found edited under its receipt, or the proof or either
    artifact re-read ahead of its settlement -- it is abandoned into history and the approval it was recorded for
    retired in the same guarded commit (`review_approved_subject` written `null`, `verification_carries`), so a context,
    a head, or an artifact put back afterwards moves no label over it. A transaction a landed base rewrite's finish
    answers under its standing anchor -- a fresh run as well as a carry -- is abandoned on those same refusals, since no
    route behind the anchor answers it (`verification_carries.abandons_on_refusal`). A squash's carry was recorded for
    the approval it answers for; a base rewrite's answers for the review of its rewritten head, and takes an approval
    with it only where the one recorded is exactly that review. That commit is staged on the pinned comment read afresh
    -- at the settlement, the reading behind the proof, merging the artifact's id into the ledger too, within that
    ledger's bound (`comments._track_orchestrator_comment`) -- and guarded by it:
    an approval, a transaction, or any other bound record another road moved under it refuses it with nothing written
    and the carry owed (at the settlement, the ledger entry is then attempted alone), and every field it does not own --
    a returned verdict, a usage total -- is kept as written. A bound record another road
    moved after the tick read the comment and before or during the settlement's proof refuses what the tick decided over
    rather than the carry: nothing is abandoned, the ledger entry is attempted alone, and the next tick's proof decides
    over the comment as it reads then. Only the approval the carry was recorded for goes, spelled exactly as the carry
    recorded it -- one another road recorded in its place, of another subject or respelled, stands -- and it goes even
    where the comment has no room for the carry's entry, since that write only shrinks the comment: the carry then stays
    owed, under an approval nothing acts on, for a later tick to abandon. A carry left owed for its standing approval --
    the settlement had no room, before the post or behind it, a record moved under it, or its commit did not land --
    holds the squash handoff rather than letting it drop (`squash_evidence.carried_onto`), so it stays available for a
    later tick to retry. The carry settles only where its publication is confirmed and the settling commit lands, and
    the label moves only where the settled carry then proves again and the relabel lands: a relabel that does not land
    leaves the carry settled and the handoff standing for another tick.
  - **Retired** → a record whose revision a settled or retired record already carries (a replay its own handoff
    names, or one a restored comment brought back) is dropped without a second post or history entry; an unreadable
    record is dropped; a record whose pull request is read as ended ahead of the post, past which a revision was
    spent, or beside a revision floor
    nobody can read is abandoned into history; one whose pull request ends behind the post stands its settlement down
    as any refused binding does. Every retirement here is one guarded commit staged on the pinned comment
    read afresh, which has to carry every bound record as the tick held it, and guarded by that reading, owning only the
    records it retires: a transaction, a report or a report debt, a review subject, an approval, or a floor another road
    moved before that reading or under the commit -- or the same transaction retired there first -- stands it down with
    nothing written, so a transaction recorded meanwhile is never written away nor a revision indexed twice, while every
    field it does not own is kept as it reads then; a comment that will not read or was replaced holds. A retirement the
    comment has no room for, over that reading or the one the commit takes, writes nothing and leaves the record owed;
    one that went out unconfirmed holds, and the next tick finds the record gone or retires it again, with no second
    history entry. It never parks.
- **Relying on it later**: `current_evidence_verdict` proves the current record again for a reader -- no revision
  past it spent, its handoff, its artifact re-read at the recorded comment with the pass flag its commands earn, and
  then the whole proof above -- so newer evidence posted and never settled, a deleted or edited artifact, or a flag it
  contradicts is not reported as current. Its readers are six: the approval's proof over the evidence its verdict
  names (`stages/validating/approved_evidence.py`); the squash handoff, which proves a settled carry whole again before
  the label moves over it (`stages/validating/squash_evidence.py`); a final-docs pass that changed nothing, before it
  keeps the evidence (`stages/documenting/retention.py`); the in_review ready ping, before it tells a human the head
  is ready ([the readiness proof](#the-readiness-proof-at-the-ping)); the final-documentation proof of the evidence a
  completion names (`workflow/engine/final_docs_proof.py`), which asks its own artifact re-reads between the
  publication and the rest (`ahead`), so the rest is read behind them, and which that same ping takes in place of its
  own over a recorded completion; and `stages/validating/review_evidence.py`, which
  hands a reviewer the current evidence only where the record is bound to exactly the subject that reviewer is
  handed -- pull request, head, requirements, and the complete report by revision and digest -- and it proves current,
  then re-reads the artifact for the prompt and holds it to the record again, so an edit between the two reads hands
  nothing. Anything
  short of that, a reading nobody could take included, hands nothing and holds no round, logged with its own reason --
  no record or one that will not read, another subject, the proof's refusal, or a prompt read that could not be taken
  or found the artifact gone or changed. Every reviewer round asks that reader once its launch has recorded the
  subject, and the prompt quotes what it hands over.
- **Carry-forward**: `workflow/engine/verification_carry_forward.py` decides whether current evidence answers for
  another head -- never the one it already answers for -- and only on the full tree identity of that head and of the
  tested commit, read from this repository, and an unchanged configured context, while the evidence being carried is
  still the latest and published (re-read as above, on the pull request standing on the new head). The review it then
  answers for is either a review subject recorded about the new head, or the review the evidence already answers for,
  unchanged -- still the applicable record exactly, about the tested commit -- where that is the subject
  `review_approved_subject` covers: the approval squash's own rewrite, past which no reviewer is handed the new head.
  The approval squash asks for that second way alone, so a review recorded about the new head since -- a later round,
  with whatever report and requirements it was handed -- refuses its carry rather than being adopted. The proof
  accepts a subject about the tested commit for exactly that case, holding the tested commit and the head alike to the
  tested tree. Patch ids, topic diffs, and a rewrite's name are never read. What it licenses is a new
  transaction naming the tested commit and tree unchanged, the new head as its target, and the source artifact's own
  transcript, which this reconciliation proves whole before it is published or current; the artifact says, in its
  visible lines, that the head is an equivalent-tree target the commands never ran on. A local verify run bound to
  the head it tested (`verification_local_runs.py`) is carried by the same rule (`local_run_decision`) save the
  artifact it never had: orchestrator-executed, answering for `review_subject`, with its own transcript. A refusal
  comes back as the proof's own verdict: a pull request or artifact nobody could read HOLDS, a pull request that is
  over answers ENDED, and every other refusal -- an unreadable tree included -- defers. The approval squash asks it
  ([`_handle_validating`](#_handle_validating-label-workflowvalidating)), and so does the base-rewrite evidence policy
  below, for a review recorded about the rewritten head alone.
- **Base-rewrite evidence**: `decides` (`workflow/engine/rewrite_evidence.py`) is the evidence policy for the head a
  landed automatic base rewrite publishes, asked by the finish once its push landed and before it announces or routes
  the head, for every head the finish routes -- a head the base advanced past again is rebased once more and decided
  then. It writes nothing; the finish stages the invalidation below (`rewrite_finish_evidence._invalidates`). Where the
  tree the rewrite replaced, the tree it published, and the tree the current evidence tested all read as one under the
  configured context, it asks the carry-forward decision above and takes it only for a review subject recorded about
  the rewritten head, its whole binding proved -- the settled report re-read, the requirements, the branch and the
  checkout -- so the carry names the tested commit and tree and the source it copied (**carried**). An approval of the
  replaced head is never carried across a base rewrite: the rewritten head's report refresh is what its reviewer is
  handed. A moved tree or context invalidates the current evidence into history instead, whole, and asks for a fresh
  result of the configured `VERIFY_COMMANDS`, run through the verify runner on the issue's checkout -- but only over a
  binding proved before anything runs: `review_subject` about the rewritten head and the settled report's publication
  moved to it. An empty configuration, or no such binding (the report refresh unsettled, no reviewer handed it, the
  report edited where it settled), runs nothing and records nothing, and the fresh reviewer owes the evidence
  (**reviewer**); it is never read as a pass. Behind the run, the commit, tree, and context the runner recorded as its
  baseline have to be the rewritten head, the tree the landing read for it, and the configuration proved before it
  ran: a checkout that stood elsewhere as the run began, or a baseline the runner never read, makes even a failure
  **moved**. Where that baseline holds, the issue is fetched again -- the one the finish holds
  keeps the title and body the tick read -- and its pinned comment read afresh, and the whole binding proved again
  over them (`workflow/engine/rewrite_evidence_proof.py`): a pull request, remote branch, or checkout that moved, a
  changed configuration, a review subject or settled report replaced, a title or body edited on GitHub while the
  commands ran, or an issue or comment nobody could read again -- a comment admission refuses among them -- makes the
  result **moved**, eligible for nothing whatever it said. Otherwise a run that binds
  (`verification_local_runs.py`) is **fresh**, orchestrator-executed evidence of the rewritten head carrying exactly
  its commands, exit statuses, and outputs; a
  passing run whose transcript no artifact can carry records nothing and leaves the evidence to the reviewer; and
  every other run is **failed**, returned whole so the failing command and its output stay actionable. The head is
  held to the base tip the attempt recorded its replay as made onto (`pending_auto_base_rebase_rewrite_base`, read by
  `rewrite_evidence_proof.standing_refusal`) before a carry is recorded, before a run starts, and behind the run once
  that proof holds. A refusal ahead of the carry ends that carry alone: a fresh run asks the base again before it
  starts, and where that reading stands, the commands run. At either of the run's own two checks, a base gone elsewhere
  since the head was counted, or one nobody could read, holds the route with nothing
  recorded, and the next tick continues a head the base advanced past to another rebase; a base rewound or repointed
  under the head, or no recorded tip, records nothing, and the fresh reviewer owes the evidence. A refusal at the check
  before the run keeps the commands from running; one read only behind a run that was made disqualifies its
  result as **moved**, whatever it said.
- **Base-rewrite evidence, made durable**: the finish's evidence step (`workflow/engine/rewrite_finish_evidence.py`)
  lands what that decision requires in one guarded commit (`rewrite_finish_writes.EVIDENCE`) before the announcement
  -- the notice, the `base_rebased` event, the round reset, and the mark -- the relabel to `workflow:validating`, or
  the attempt's retirement, once the debt the announcement carries is measured to fit (a debt with no room stops the
  finish at its park before anything runs or is recorded, and one this evidence's own record left without room stops it
  there behind that record; the park needs room of its own, **Parks** below), decided on
  the attempt, the debt, and every record the evidence is bound through, so a report, review subject, or evidence record
  that no longer reads as the decision was taken over refuses it. On every route, current evidence the rewrite moved
  past goes into history whole as invalidated -- asked as the write is staged, behind any commands the decision ran, so
  a command or timeout configured otherwise while they ran invalidates evidence an equal tree would have spared. A
  **fresh** or **carried** result is minted and recorded as `verification_evidence_pending`, with the
  room its settlement and later invalidation need; its artifact is posted and settled by the finish itself before the
  route (the next bullet), and only that settlement makes it current. A result the comment cannot record is recorded
  nowhere, and the head goes to the fresh reviewer. **Reviewer** and **moved** record nothing as evidence, and neither
  does **failed**: its notice -- the failing command, how it failed, and its output's tail -- is recorded in the same
  write
  (`auto_base_rebase_failed_verification`, `workflow/engine/rewrite_finish_failures.py`) and then put on the pull
  request once before the route, posted only where no comment of ours there already carries it, its id, where the post
  or the thread gave one, staged for the finish's next write (`rewrite_finish_failures.publishes`), and the retirement
  clears the record. Routed with nothing recorded, the fresh
  reviewer is handed no current evidence for the rewritten head's subject -- an exact tree's evidence stays on the
  replaced head's review, deferred -- so its prompt tells it to run the verification itself. Only a decision that
  resolved one of these ways is announced -- the notice and event said, the round reset, and the mark written -- and
  routed, and the announcement's checkpoint is decided on the evidence records as well
  (`rewrite_finish_writes.CHECKPOINT`): an evidence record that already reads otherwise than the finish resolved it as
  that write is prepared refuses it before its notice is posted, and one that moves between then and the commit refuses
  the commit behind the notice and the event, the attempt kept for the next finish to read either way. The route is held
  instead, nothing announced, relabelled, or retired, the round as it was, and the anchor left to its
  [dispatch hold](labels-and-state.md#pinned-state), for a decision short of a reading nobody could take or of a base
  that moved after the head was counted against it, an invalidation the comment has no room for, or a failure notice
  whose pull request would not read or whose post raised (`HELD`), and for an evidence write refused or never confirmed
  (`REFUSED`, `UNCONFIRMED`) -- a captured transaction's evidence write refused over a bound record it read moved hands
  that movement to the last word behind the refusal, so a record put back before that word reads the comment again
  is abandoned over all the same. The retirement behind the route is decided on every record the evidence is bound
  through too (`rewrite_finish_writes.FINISH`), so a report or review subject that no longer reads as the evidence
  was decided or settled over refuses the route, with the attempt standing for a later tick. A route that carries or
  follows a recorded decision ends in one last word asked behind the evidence step's and the settlement's requests
  (`rewrite_finish_captured.stands_before_the_route`, over `rewrite_evidence_proof.last_word`) -- a captured
  transaction's behind whatever stopped the evidence step, and once more behind its publication and settlement wherever
  they left it owed or retired it -- with two exceptions. A settlement that could not read the issue or its pinned
  comment again, or whose answer left another attempt or evidence record there
  (`rewrite_finish_settlement._answered_alone`), holds the route (`HELD`) with no word behind it, that record kept as it
  reads. And a route stopped with no transaction recorded for the head, as the finish reads the comment, ends without
  it: a fresh decision held before its write, whose write is not known to have landed, or whose failure notice nobody
  could confirm among them. With none recorded, as over evidence already settled, the last word reads the landing and
  the base alone -- behind a carry the finish has settled too, though it ran nothing. Only a fresh decision that ran
  nothing and left no transaction recorded has it read the base by itself (`rewrite_finish_evidence._decides`). Over a
  recorded transaction it reads, in one fixed
  order, the remote branch, the base, and the requirements and the review and report records over the issue and comment
  fetched once more, then the checkout's head, the local base ref it counts against, and the configuration -- and goes
  on past a reading nobody could take, so that one never hides movement
  another took, save that the records go unread behind an issue that would not read; a proof that stopped at a pull
  request nobody could read still hears the records the comment carries (`verification_proof.recorded_verdict`). A
  landing off its head, a base gone elsewhere, or a reading nobody could take holds the route; moved requirements,
  records, or configuration, or a base no longer the recorded tip, refuse the transaction the route would carry.
  Wherever any reading establishes movement, that transaction is abandoned unrun into history in a checkpoint of its own
  over the reading the tick last confirmed (`rewrite_finish_writes.ABANDONMENT`), owning only what it retires -- every
  record it does not own kept as the comment carries it, a carry's own approval going with it, and whatever the tick
  staged and has not written riding it once. The route is held where that write is refused, with nothing written -- an
  attempt that no longer reads as the finish holds it among the reasons -- or sent and never confirmed, when the
  abandonment may have landed and the next tick reads whether it did. With no room for its
  history entry the transaction is dropped and the recorded base tip blanked, refusing it for good. Nothing put back
  revives it.
- **Base-rewrite evidence, settled under the anchor**: a transaction the finish recorded for the landed head -- or a
  captured one a later finish proved again -- is published and settled by the finish itself before the announcement,
  the relabel, or the retirement, with the attempt still standing (`workflow/engine/rewrite_finish_settlement.py`),
  through this
  reconciliation's own answer (`verification_transaction.answers`) rather than a protocol of its own: the same
  receipt-scoped post, and the same one guarded commit that makes it current, while the dispatcher's guard stands
  aside behind the anchor. The proof is the reconciliation's, over the issue fetched afresh for it and a reading that
  names the anchor (`verification_proof.ProofReading.anchored`), so ahead of the post and again ahead of the
  settlement the landing is read over again, asked last -- the remote branch and the checkout still on the head, and
  the base still the tip its replay was made onto (`rewrite_evidence_proof.last_word` over the landing alone) -- and
  each of the post and the settlement asks it once more behind all of its own requests, then the issue fetched again
  and its requirements hashed over that reading, and the configuration read last, right before the post or the
  commit: a head pushed, a base advanced, an issue edited, or a command configured otherwise while the report or the
  base was read refuses it.
  Every write the answer makes but a ledger entry attempted alone -- the post's prepared room, the settlement, a
  retirement or abandonment -- is decided on the attempt
  as the finish read it beside the bound records (`ProofReading.rests_on`), so an attempt that no longer reads as the
  finish holds it refuses them, and a comment the answer leaves carrying another attempt or another pending record --
  one no write of the finish's put there -- holds the route before anything abandons over it or clears it, that
  record kept exactly as it reads for the next tick, never adopted or repaired. A
  revision already settled or spent past, a pull request that ended, and any refusal short of a reading nobody could
  take -- a moved head, report or review subject, requirements, configuration, or base, or an artifact edited under
  its receipt -- retire the transaction into history, as a carry's would (`verification_carries.abandons_on_refusal`),
  since no route behind the anchor answers it: the fresh reviewer owes the evidence and the route goes on. A
  transaction still owed behind that answer -- a post or a settlement commit nobody confirmed, a reading nobody could
  take, a settlement whose comment had no room or moved under it, an issue that stopped being live work while the
  artifact was posted -- is held to the last word over the first movement the answer itself read
  (`ProofReading.observed`: a refusal of its binding, a bound record a guard read moved, or a base read gone
  elsewhere, each kept the moment it was read whatever a reading behind it came to, put back since or not),
  or else over its proof taken again (`rewrite_finish_captured.proved_again`), which abandons it where any reading
  establishes movement and lets the route go on where nothing holds it; one nothing
  moved under holds the route (`HELD`) with the attempt standing, nothing announced, relabelled, retired, or reset.
  The route goes on only once the transaction is settled -- its artifact posted once, its transcript, revision,
  tested commit and tree, and source as recorded -- or retired, behind the last word over the landing and the base.
- **Base-rewrite evidence, recovered**: the recovery of the push already landed (`workflow/engine/rewrite_landed.py`)
  finishes a held route on a later tick under the attempt's own mark, with nothing pushed again, the notice, event,
  and round reset made once -- by whichever finish first resolves the evidence -- and no developer launched. A tick
  that died before its evidence write landed -- before the
  configured commands ran, or behind a run that completed and was never recorded -- captured nothing, so the decision
  is taken afresh and the commands run again where the policy runs them. A failure notice it recorded is published
  once with nothing run again. A transaction it recorded is a captured run or carry, never made again: its whole
  binding is proved again over the issue and comment read afresh, and it is settled exactly as recorded -- transcript,
  tested commit and tree, configuration, and source unchanged, over an artifact an earlier post landed, its answer
  lost included, found under its receipt rather than posted again -- and routed, or abandoned with nothing run where
  anything it is bound to, the landing, or the base moved since. One an earlier finish already settled -- its commit
  landed and the process died, or the commit's answer was lost -- is routed as it stands, behind the last word over
  the landing and the base, with nothing decided, run, invalidated, posted, or settled again
  (`rewrite_finish_settlement.resolves`) -- but only while the records agree it is the last word on the head: nothing
  pending beside it, the handoff naming it, and no revision spent past it. A newer transaction recorded for the head
  beside it is published and settled as any captured one, superseding it, rather than left owed behind a cleared
  attempt, and any other disagreement holds the route. The records a finish's own publication and settlement leave
  are held to that same agreement before anything is announced or routed, so a settlement or retirement the comment
  carries that no write of the finish's made -- current evidence its handoff does not name, or a revision spent past
  it -- holds the route with the attempt standing and the record left as it reads, poll after poll. The
  same holds where the head's own evidence was retired and
  nothing is current: a pending record about any other head -- a successor about the anchor recorded over the run,
  abandoning it -- is one no finish of this landing can answer, so the route is held over it poll after poll, the
  successor and the revision floor it raised kept, with nothing announced. An abandoned transaction stays in the
  evidence history with its
  whole binding, so a later finish decides nothing afresh and runs nothing again; the history keeps only its latest
  entries, so once records another road wrote push the run out of it, the receipt the finish put on the attempt
  (`pending_auto_base_rebase_evidence_receipt`) says the same -- one naming no pending transaction is a capture
  already settled or retired (`rewrite_landing_records.capture_answered`), beside which a pending successor holds the
  route and nothing is run again. A head the base advanced past again
  is not routed: a transaction recorded for it is abandoned before its continuation is announced or the attempt
  retires -- an abandonment not known to have landed holds the continuation with nothing announced, and so does a record
  another road left unresolved beside evidence this landing already resolved, as it holds the route -- and the tick's
  rebase goes on wherever the refresh's selection, asked again, lets it (the handoff bullet below).
  Only whether the current evidence has to be invalidated is asked afresh on every resumed finish, since the
  configuration can move between the two -- evidence an earlier finish settled for the landed head included: under a
  configuration that has moved since, it answers for nothing a route could carry, so it is invalidated whole with
  nothing run again (an earlier finish's settled run counts as captured, `rewrite_finish_captured.retired`) and the
  head routed to the fresh reviewer, rather than routed as current or held over a revision a newer transaction
  abandoned over that very move spent past it. Before any road its snapshot chooses, the recovery's coordinator
  abandons the transaction a finish of the attempt captured where the remote or the checkout reads a head off it
  (`workflow/engine/rewrite_landing_moved.py`). Which transaction that is, is the attempt's own word: the finish puts
  its receipt on the attempt in the very write that records it (`pending_auto_base_rebase_evidence_receipt`, staged
  by `workflow/engine/rewrite_landing_records.py`), since it resolves the evidence ahead of any mark -- and an attempt
  from before that receipt existed recorded evidence only behind its mark, which then names the head. Whether the
  attempt's record names its replay yet says nothing either way, so an edited or not yet written replay neither
  disowns a captured run nor leaves it standing behind an abort's release. Any other pending transaction -- a newer
  head another road published, or a newer record about the same one -- is kept as that road wrote it, with its
  transcript and revision floor, whatever the snapshot reads and on every road the recovery takes. The abandonment
  comes first since every road but the landed one clears, resets, or parks the
  attempt without its route -- the checkout the fetch read asked before the remote head completes the snapshot, so a
  resolution that fails into an abort whose reset fails too leaves nothing for a human's continue to revive; the
  landed road does the same where the checkout leaves the fetched head or the remote is
  observed off it. A finish records evidence only once it has seen its push land, so with no mark down yet a replay
  any evidence record names (`workflow/engine/rewrite_landing_records.py`) -- or the attempt's record names beside a
  receipt a finish put on it, which outlives the history -- is never retried over a remote rolled back off it: it
  parks as that rollback, with nothing pushed over it. A head nobody could read abandons nothing by
  itself, but a recovery that stops there -- or on a
  landing the finish refuses, a base count nobody could take among the reasons, or behind a gate's hold -- proves the
  run again over every other reading first and abandons it where any moved. Every recovery park that keeps the
  attempt -- the abort or a rollback whose reset did not land, an issue relabelled out of the stages the refresh
  drives, whether the refresh or the dispatcher's hold answers it, a landing made for another publication than the
  issue records or one its record does not account for -- keeps it for the reply that finishes it once the issue is
  put right, so the transaction is proved again before each such park
  (`workflow/auto_rebase/persistence._proves_before_the_park`,
  over `rewrite_landing_moved.abandons_unproved`), on readings no failed fetch is needed for, and abandoned where
  anything it rests on moved, a configuration or a pull request repointed among the reasons: putting that back before
  the reply revives nothing, while one that still proves is kept for that finish; a checkout gone from disk abandons
  it in the park's own write -- or, with no room for its history entry, drops it with the recorded base tip blanked,
  so the attempt that park keeps runs nothing for that landing again. An abandonment not known to have landed --
  refused, or sent and never confirmed -- holds the tick with nothing reset, cleared, or parked, the anchor keeping the
  reconciliation off whatever transaction the comment still carries. A reset that lands --
  every road's, and the abort over a snapshot nobody could take or a checkout whose lag against base could not be
  counted (`rewrite_recovery.answers_an_unreadable_checkout`) -- is movement, so the transaction is abandoned on the
  state the park writes (`workflow/auto_rebase/persistence.py`), in the one write that releases the attempt or not at
  all; a reset that failed keeps both, save a transaction the snapshot already read the landing move under. Publishing
  and settling the recorded transaction is the finish's own, under the anchor (the bullet above). Evidence a finish
  already settled for the head is held to none of these: no recovery road retires it over a landed reset or before a
  park that keeps the attempt. The recovery reads the attempt and its evidence once the issue writer claim is taken
  -- by the base refresh before it reads the issue, or by the dispatch whose anchor hold answers it -- and holds it
  through its final write, so its own writes are checkpoints of one sequence rather than moves another writer made:
  each park, each clear, its abandonment of a captured transaction (`rewrite_landing_moved`), and its record of a
  gate's hold lands through the tick-state guarded commit over the reading the tick last confirmed, carrying what the
  tick staged since -- a gate's records, a reply recorded read -- once, and decided on the attempt and
  its evidence (`workflow/auto_rebase/checkpoints._lands_the_checkpoint`); the abandonment acts on the movement already
  read and reads nothing again for it. A reset, every road off a completed comparison -- the retry's gate and push, the
  landed road's transfer report and finish -- and the end of a merged or closed pull request's handoff are taken only
  once the comment, read afresh, still spells the attempt and its evidence as the tick last confirmed them
  (`checkpoints._still_owns_the_attempt`), since each opens on an effect or a whole-state write no guarded commit
  precedes, and a clear lets the tick's rebase go on only once it landed. A write refused, one whose answer was lost,
  and an attempt or evidence record found moved without the recovery -- nothing on this host writes either under the
  claim -- stop that operation before anything it would push, reset, or relabel behind it, logged, the comment left as
  it stands rather than put back or repaired; the next tick's reading takes up whatever it then records, under hold and
  park behaviour already described. A human's edit, the pull request, the remote branch, the configuration, and the
  checkout are what the readings above are taken again for.
- **Base-rewrite evidence, handed off**: behind the evidence the finish resolved comes the tail of its route -- the
  announcement (the notice, the `base_rebased` event, and the checkpoint writing the round reset and the mark), the
  relabel to `workflow:validating`, and the write retiring the attempt -- and a tick can die between any two of
  them: behind the evidence settled, retired, or handed to the fresh reviewer and before the announcement, between
  the notice, the event, and the checkpoint, behind the checkpoint and before the relabel, or behind the relabel and
  before the retirement. Each leaves the attempt standing, so the anchor keeps its
  [dispatch hold](labels-and-state.md#pinned-state) and nothing
  reviews the head, and the recovery of the push already landed finishes it on a later tick from what the records,
  the pull request, and the event stream say was done, the evidence taken up where it stands (the bullet above):
  - **The announcement is the existing checkpoint's.** A head the mark already names gets no second notice,
    `base_rebased` event, or round reset, and an issue already on `workflow:validating` under that mark is not
    relabelled again, so it files no second stage-entry event. The notice and the event go out ahead of that
    checkpoint, so each is recovered on its own (`rewrite_finish_notices.announces`). A finish reads the pull
    request's conversation before it posts anything, and a comment of ours already announcing the head -- posted by
    a tick whose checkpoint was refused, went unconfirmed, or died -- is that notice made, entered in the ledger and
    not posted again. A look-alike from another author does not count. Before posting, the finish checks that both
    the event record and the full checkpoint fit the latest pinned comment. An unreadable conversation or a failed
    post that cannot be found on a second read holds the attempt.

    Until the checkpoint lands, `rewrite_finish_events` checks for `base_rebased` before filing it, even if the
    attempt lacks `pending_auto_base_rebase_announced_event`. The [event record](labels-and-state.md#pinned-state)
    defines the guarded write, audit-log lookup and recovery without a log. An unreadable log or a refused or
    unconfirmed write stops the finish. The next tick checks what landed before retrying.
  - **The relabel is said once too.** The retirement is prepared before the relabel and lands behind it, owning the
    attempt, the round, the park's flags, a spent reply, and a failure notice the route no longer owes, and decided
    on every record the evidence is bound through: a record another road moved -- while the relabel was made, say --
    refuses it with the attempt standing, and the next recovery finds the issue already on `workflow:validating`
    under its mark and routes it with no second relabel.
  - **The rebase behind a continuation is the refresh's again.** A landed head the base advanced past again is
    announced only where the dead tick had not announced it, its attempt is retired unrouted, and a rebase replaces
    it. The refresh chose the worktree beside the anchor, so only the late claims were asked to hold it; once the
    recovery has taken the anchor down -- here, or by clearing an attempt that never started -- the coordinator asks
    the refresh's whole selection again over the comment as the recovery left it (`workflow/engine/base_rewrite.py`).
    A developer report recorded and not yet settled -- a refresh of the landed head's report among them -- holds that
    rebase, as it holds an uninterrupted journey's: the report reconciliation ahead of the next handler settles it on
    the head it is about, with no park, and the refresh behind it rebases onto the advanced base. A reply the recovery
    did not spend is left unspent for that rebase. The continuation hands the new head no earlier binding: its report
    refresh is owed afresh, and its fresh reviewer is handed that report and owes its evidence.

  So whichever boundary a tick dies at, the journey ends as the uninterrupted one does -- save the two at-most-once
  exceptions the contract below names (**Supported interruptions**): one notice and one `base_rebased` event
  per rewrite that actually landed, no round reset, relabel, stage-entry event, or evidence publication repeated, and
  no developer launched on any recovery road -- the report refreshes a later `workflow:validating` tick asks for are
  the same ones the uninterrupted journey asks for.
## The base-rewrite finalization contract
The finish of a landed automatic base rewrite (`workflow/engine/rewrite_finish.py`) is one operation with one owner.
Its protocol is the four **Base-rewrite evidence** bullets above -- made durable, settled under the anchor, recovered,
and handed off -- and this is what it guarantees and what stops it.

- **Owner**: the issue writer claim, which the base refresh takes before it reads the issue and holds through the
  route (`workflow/engine/base_refresh.py`). The ordinary publication (`rewrite_publication`), the retry of a replay
  an interrupted tick never published (`rewrite_retry`), and the recovery of a push already landed (`rewrite_landed`)
  each hand their landing to `rewrite_finish.finalizes` under that claim, and nothing else finishes a landing. No
  other orchestrator writer moves the issue inside the claim, so the finish adopts, reconciles, or repairs nothing
  another writer wrote ([design constraints](../architecture.md#design-constraints)).
- **Inputs**: the landing the git layer reports (`git/base_sync/rewrite_handoffs._LandedRewrite`), and the pinned
  record and label as read once the claim was held -- the attempt, its replay record and base tip, its evidence
  receipt, the mark, the evidence records, and the report debt. The requirements, the report and review records, the
  pull request, the remote branch, the base, the checkout, and the configuration are external inputs. Which of them
  the last word (`rewrite_evidence_proof.last_word`) reads again, and which stops skip it, is in the made-durable
  bullet above; no route is held to it again behind the announcement's or the relabel's requests (**Open** below).
  Whatever changed between ownership periods -- a human's edit, a
  refreshed report, a transaction another tick recorded -- is read as it stands.
- **Completion**: `ROUTED` -- the evidence resolved (settled current, retired into history, or left to the fresh
  reviewer, a failed run's notice on the pull request), the landing announced once, its reset round and mark
  checkpointed with the debt where one is recorded, the issue relabelled to `workflow:validating`, and the attempt
  retired; or `CONTINUED` -- a head the base advanced past again, a transaction captured for it abandoned, announced
  once and its attempt retired unrouted, for the tick's rebase to replace it.
- **Durable checkpoints**: every write is a guarded commit over the reading the tick last confirmed
  (`workflow/engine/rewrite_finish_writes.py`): the evidence decision (`EVIDENCE`), the settlement of a recorded
  transaction (the reconciliation's own commit), an abandonment no route may take back (`ABANDONMENT`), the record of
  the `base_rebased` event (`ANNOUNCED_EVENT`), the announcement (`CHECKPOINT`), and the retirement behind the relabel
  (`FINISH`) -- or the debt's park (`PARK`). A write that lands advances that reading, so the next one is decided
  over it, and carries whatever the tick staged and had not written -- once, save behind the event's record
  (**Open** below). The anchor stands until the retirement lands, so a stop ahead of it leaves the attempt for a later
  tick to resume from the last checkpoint that landed; a retirement sent and never confirmed may have landed, and then
  leaves nothing to resume.
- **Supported interruptions**: a process killed, or a write refused or sent and never confirmed, anywhere in that
  order -- before the evidence write, behind a run before its record, behind the artifact's post or the settlement,
  between the notice, the event, and the checkpoint, behind the checkpoint, or behind the relabel. The resuming
  finish runs the commands again only where no run was captured, finds an artifact under its receipt rather than
  posting it again, settles nothing twice, and reads the announcement off the mark, the pull request, and the event
  stream and the relabel off the mark and the label, so no notice, `base_rebased` event, round reset, relabel, or
  stage-entry event is made twice for one landing, and no developer is launched. Each is made once, with two
  exceptions where it is made at most once: with no audit log configured, the attempt's record of the event counts
  as the event filed unless this process still owes it (`workflow/engine/owed_events.py`), so a process lost
  between that record and the event files none; and the relabel is read made off the mark and the label alone, so
  a finish lost between the label write and its stage-entry event -- or, on an issue that already wore
  `workflow:validating` before its rebase, between the checkpoint and the relabel -- files no stage-entry event,
  where an uninterrupted route files one (**Open** below).
- **Holds** (`HELD`, `REFUSED`, `UNCONFIRMED`), the attempt standing -- save where an unconfirmed retirement landed --
  and nothing made that depends on the stop: a reading nobody could take -- the issue, the comment, the pull request,
  its conversation, or the event stream; a base that moved after the head was counted, where the evidence step or the
  settlement reads it; an evidence decision, invalidation, abandonment, or failure notice that could not be made good; a
  write refused or never confirmed; and an attempt or evidence record that reads otherwise than the tick last confirmed
  it, which inside the claim only an edit from outside the orchestrator makes -- left exactly as it reads for the next
  tick, save the settlement edit the artifact's ledger write takes in (**Open** below). A landing the record does not
  account for is `UNFINISHABLE`: it gets no announcement, round reset, relabel, or retirement, though a transaction
  recorded for its head can still be abandoned, or dropped with the recorded base tip blanked where history has no room.
- **Parks** (`PARKED`): a proved report debt the comment has no room for stops the finish at the park
  `auto_base_rebase_unrecorded_debt`, with the push and the attempt kept, before anything is announced; nothing is run
  or recorded ahead of it either, save where the evidence's own record is what took the room. A park whose own write is
  refused as it is prepared, as where the comment has no room for it either, posts nothing and answers `REFUSED`. A
  reply once room is made resumes a parked finish.
- **Kept as specified above**: verification provenance (a captured run goes on with its own transcript and tested
  and source provenance, or not at all), subject binding (evidence becomes current only against the settled report
  and applicable review subject), reviewer responsibility (where nothing is recorded the fresh reviewer owes the
  evidence), publication authority (the finish pushes nothing; the transport proved the landing), event identity
  (`base_rebased` and its payload as always filed), and run accounting (the finish launches and reserves no agent
  run; usage the tick staged is the **Open** item below). Evidence an earlier finish settled and left
  current is routed as it stands behind the last word over the landing and the base; the reviewer the route hands it
  to proves it current before relying on it (**Relying on it later** above), and is handed none where it moved.
- **Open** -- what the route does not yet do, each left to a decision of its own:
  - Settled evidence that something moved under between ownership periods -- a requirements edit, or a report or
    review subject refreshed, after an earlier finish settled it and before the recovery resumes -- is not
    invalidated before the route: it stays current while the recovery announces, relabels, and retires the attempt
    (`rewrite_finish_settlement.resolves`), and only the reviewer's proof refuses it.
  - A relabel whose stage-entry event never went out is not told apart from one made: the label write lands before
    its event is filed (`github/issues.set_workflow_label`), and the route reads the relabel made off the mark and
    the label (`rewrite_finish._routes`), so a finish lost between the two -- or, on an issue already on
    `workflow:validating` before its rebase, between the checkpoint and the relabel -- files no stage-entry event
    for the landing.
  - Nothing reads the base, the landing, or the binding again behind the announcement's requests: a base that
    advances while the notice is posted, the event filed, or the relabel made -- the fresh reviewer owing the
    evidence, or a settlement already behind the finish -- is routed over, the attempt retired
    (`rewrite_finish._checkpoints`, `_routes`).
  - The settlement's ledger write takes the comment in whole where its own commit was refused
    (`verification_settling`), so an edit from outside that settled the captured transaction while its artifact was
    posted reads as this finish's own answer: nothing is left pending, and the route goes on over it
    (`rewrite_finish_settlement._behind_the_answer`) rather than holding with that record kept as it reads.
  - The record of the `base_rebased` event lands over a copy of the tick's state, carrying what the tick staged and
    had not written, while the tick takes in that one member alone (`rewrite_finish_events._records`), so the
    checkpoint behind it lands the same staged fields again, spelled as before. Nothing a tick stages adds up -- a
    run's usage is accounted at the tracked spawn and never staged -- so the second landing counts nothing twice.

## The rewritten-head report debt (every dispatch)
- **Trigger**: `_record_stops_the_tick` (`workflow/engine/dispatch_guards.py`) on any issue whose pinned comment claims
  `developer_report_rewrite_debt`, readable or not, directly behind the verification-evidence transaction and ahead of
  the reuse guard. The record is described under [pinned state](labels-and-state.md#pinned-state) and owned by
  `workflow/engine/report_rewrite_debt.py`.
  [`_handle_resolving_conflict`](#_handle_resolving_conflict-label-workflowresolving_conflict) records one for every
  head its own push rewrites, and the per-tick base refresh one where its finish of a landed clean auto rebase
  lands the write that carries it, before
  it clears its attempt or routes to `workflow:validating` (`workflow/engine/rewrite_finish_debt.py`) -- its crash
  recovery's retry of a replay nothing published and its finish of a push already landed included (see [Base
  refresh](labels-and-state.md#base-refresh)). Neither records one over a standing claim the rewrite cannot be carried
  onto, which is left as it is, or where the comment has no room for it, which holds the head back instead.
  The authorized settlement of a replay a late generation took over
  from its auto rebase records one for the push it makes, before its label (`late_replay_debt.py`) -- which hands the
  head to `workflow:validating`, as the refresh's own finish does, and never to the two roads held below. A final
  docs pass records none: [`_handle_documenting`](#_handle_documenting-label-workflowdocumenting) completes the docs
  commit it publishes straight into `in_review`, recording it beside the approval rather than as a rewrite of the
  head the report is about. Where the issue comes back to `workflow:validating` for a review over that docs commit
  all the same -- requirements that moved past the approval, a stale approval `in_review` hands back, a relabel --
  the report hold stages the claim the docs commit leaves there, from the head its pass was entered on onto it, while
  the pull request still stands on it and the settled report is still the approved one
  (`report_docs_lineage.documented_rewrite`), and answers it as any other. An issue without the record passes
  through reading nothing.
- **Holds**: `workflow:documenting` and `in_review`, the roads past an approval that would carry a head no report is
  about to the human who merges it. Nothing is written, posted, or relabelled; the claim is left for validating, and
  the hold is logged once a tick. No claim on either is a docs pass's own, so every one -- whatever head or pull
  request it names, readable or not -- is held alike.
- **Runs**: every other label -- `workflow:validating` above all, whose report hold
  ([`_handle_validating`](#_handle_validating-label-workflowvalidating) step 3) holds the reviewer against the debt,
  resumes the developer for a fresh report of the rewritten head with no human reply, and pays the debt once a
  published report of the head the pull request stands on settles -- and any issue whose debt is paid (`null`) or was
  never recorded.
- **Why it sits here**: behind the auto-rebase anchor readings, since a replay no recovery has published is no head a
  debt can name yet, and ahead of the handler it keeps off.
- **Approval-squash lineage**: a settled report of the approved commit an approval's squash replaced is of neither
  head the claim names, so it pays nothing and is owed nothing on its own. `lineage_verdict`
  (`workflow/engine/report_squash_lineage.py`) proves whether this orchestrator squashed that commit into the head the
  claim replaced, and the report hold asks it only where that is the one thing left to know: a readable claim naming
  the pinned pull request, the head it stands on, and the branch the issue pins, whose settled report is of neither
  head, on the claim's pull request and branch, and written against the current `user_content_hash` (`squashed` on
  `RewriteDebt.owes_a_refresh`). PROVED makes that claim owed a fresh report of its `rewritten_head`, once the
  report re-reads intact at its location; DEFER leaves the report to the reviewer road's refusal; HOLD holds the
  reviewer with no developer run. It is PROVED only where the claim reads whole and names the pinned pull request,
  the head it stands on, and the settled report's pull request and branch, and a recorded evidence carry answering
  for a review of the commit it tested -- which only the approval squash writes, since a base rewrite's carry answers
  for a review of the head it lands on ([evidence transaction](#the-verification-evidence-transaction-every-dispatch))
  -- is of that settled report exactly: the commit it is about, its pull request, revision, digest, and requirements, on
  the same repository and branch, onto the claim's `previous_head`. The carry is read owed, current, or from history
  whatever retired it, since the question is what the squash did rather than whether its evidence is current, and
  both commits read again in the checkout (`verification_world.tree_of`) have to be the tree it recorded. Equal trees
  alone, ancestry, and the `late_collapse_*` recovery fields prove nothing; so does a claim, report, or carry that
  disagrees on any member, or a commit read as another tree, each DEFERRING. A checkout not on this host or a commit
  git would not read HOLDS. The proof writes nothing: `developer_report_current` keeps the commit it was written
  about, and the claim keeps its fields, its actual replaced head, and its retargeting, so a claim a later base
  advance retargeted still proves for the latest head it names.
- **Final-docs lineage**: where the head the claim replaced is the docs commit a final docs pass completed on --
  `docs_final_provenance` read whole, naming that commit as its final head and a different entry head -- the report
  hold asks `lineage_verdict` of `workflow/engine/report_docs_lineage.py` in place of the squash's: the claim read as
  above, the approved subject the completion records covering the settled report exactly (its pull request,
  revision, digest, and commit), the entry head that approved commit or the squash an approval's own carry of that
  approved review proves (`report_squash_lineage.squash_verdict`), and the docs commit having the entry head in its
  history in this host's checkout. PROVED owes the claim a fresh report of its `rewritten_head` on the same terms,
  the refresh told the approved commit was documented, in a final docs pass, into the head the rewrite replaced;
  DEFER and HOLD read as the squash's do. So a base rebase or conflict resolution of a completed docs commit is
  refreshed and reviewed like any other rewrite.

## The captured-completion recovery (every dispatch)
- **Trigger**: `capture_holds_the_tick` (`workflow/engine/completion_recovery.py`), asked by `_record_stops_the_tick`
  directly behind the rewritten-head report debt and ahead of the reuse guard, by the adjudication's own road behind
  its reconciliation, by the in-tick handoff into `workflow:implementing` a `ready` decision or a decomposing
  route makes, before that handler runs, and -- where an auto-rebase anchor stands -- ahead of that anchor's hold
  (`dispatch_anchor._anchor_holds_the_tick`). An issue carrying no `developer_completion`, or a handed-off or retired
  one, passes through reading nothing, and so does one under an operator's `paused` or `backlog` on the one road a
  held issue reaches the guards -- a close somebody observed. The implementing handler asks it first of its preflight
  too, for the pickup that hands an unlabeled issue there in-tick. The capture is described under
  [pinned state](labels-and-state.md#pinned-state); the first implementation and an implementing resume take one as
  their developer returns ([`_handle_implementing`](#_handle_implementing-label-workflowimplementing)), and so does
  the fix a reviewer's change request hands its developer, on either half of that round: the run its handoff launches
  ([`_handle_validating`](#_handle_validating-label-workflowvalidating) step 6) and the resume a reply or an
  `/orchestrator continue` buys on the far side of a park that round took
  ([`_handle_fixing`](#_handle_fixing-label-workflowfixing)), and so does the resume the fixing stage makes over a
  pull request's human feedback on the in_review route, on the `pr_feedback` road, and so does a requirements-drift
  resume on the `requirements_drift` road ([user-content drift](#user-content-drift-detection)): the body edit
  `implementing`, `validating`, `in_review`, or `resolving_conflict` resumes the session on, and the replies that
  remain its continuation -- the reply `validating` reads as the rest of a drift park or an owed report, and the reply
  a conflict park owing a report is answered with -- and so does the fresh report a rewritten head's refresh asks the
  developer for, on the `report_refresh` road ([`_handle_validating`](#_handle_validating-label-workflowvalidating)
  step 3), but only where no quota stopped its run and it left the checkout clean on the rewritten head as it
  returned, and so does the developer revision a human's guidance buys under a late adjudication, on the
  `late_revision` road ([`_handle_decomposing`](#_handle_decomposing-label-workflowdecomposing) step 0), where it
  finished on a `REPORT: READY` or `REPORT: VERIFIED` outcome. No other road captures one yet.
- **Reads** (`workflow/engine/completion_admission.py`, `completion_sources.py`), in this order: the capture read
  back afresh through its own checkpoint, which admits the comment and binds it to the invocation's repository, issue,
  comment, and cycle -- the only thing the capture is read from; the issue fetched again for its workflow label,
  hard-skip controls, and
  state; the road it is on; on its own road, an auto-rebase anchor beside it; the records that road stands on
  (`completion_prerequisites.py`): the pull request a report under `validating`, `in_review`, `fixing`, or
  `resolving_conflict` is owed to, the rewritten-head debt a report refresh answers, owed on the pull request the record
  pins and the run's branch and naming as its rewritten head the commit its run reported on, the live adjudication a
  late revision answers, and the records its handoff froze, a move of one proving the capture stale only where the moved
  record's own reader -- the debt's, the pinned number's, the returned reviewer verdict's, a final docs pass's
  completion's, which a refresh entered over that pass's lineage froze, read whole or as gone, and a fix round's
  records' (`completion_frozen_reads.py`: the feedback anchor, `pending_fix_at`, the code-publication receipt, the
  settled report pair, and the verification evidence, the current report and the current evidence each read beside the
  handoff its settlement wrote, and the `pending_fix_*_ids` lists and the pull request's three readers a pull request's
  feedback round froze, each a list of whole ids, a whole id, or cleared to `null`, and the review and conflict rounds
  and the report debt, round-reset, open-drift, and stood-down-for claims a drift resume froze, each a whole count or a
  flag, or cleared to `null`, the stood-down-for round also as the reply that bought it), and for a late record the late
  domain's check of that very
  field: the measurement evidence, the publication group, a hold's route bookkeeping --
  takes its new spelling, and a move of one no reader is registered for holding it, a late record none of those checks
  judges included; the requirements, fingerprinted as a developer prompt is handed them; the branch the live resolver
  names; the checkout, proven the issue's own at its own path and read for its head; for a run captured with its usage
  unaccounted, that run's receipt read back on the ledger beside counters its writers would write; and the recorded pull
  request, which has to be open, on the run's branch in this repository, and standing on the head the run started on or
  the one it reported on -- or, for a road that froze the code-publication receipt, the head that receipt names there,
  the publication a resume over work an earlier run left unpushed is still owed onto
  (`completion_frozen.published_over`) -- a refresh's on the one it reported on alone, as that road holds it -- a
  reading missing its
  head's branch, commit, or repository is no reading. On the implementing road, and on a late revision's of a candidate
  adjudicated before its publication, a pull request the implementing road's own classification reads as the
  `discussion` stage's plan (`implementing.handler._recorded_pr_is_the_plan`, asked of the head this reading took) is
  none of the run's: a human merges the plan to agree to the design, and the implementation still owes its
  publication.
- **Hands on** an applicable capture, admitted and immutable (`AdmittedCompletion`: the capture, the issue as its last
  fetch read it, the label, the dispatcher's reading, the pull request's head), to the owner of the road it was taken on
  (`completion_recovery.ROUTE_OWNERS`), which finishes it through the existing report recording, code publication,
  binding, and settlement, with every ownership, size, lease, and exact-revision gate those keep; the owner says whether
  the tick stops. The issue, the checkout, and the pull request are each read again behind the issue's last fetch before
  the handoff (`completion_effect.py`), and the capture is handed on only where they still admit it, the pull request at
  the head the admission read. The first implementation's and an implementing resume's owner is that stage's
  (`implementing/captured_completion.recovers`): it settles, from the capture alone, what the run's own tick would
  have -- the command it ran under pinned; a pin the launch dropped dropped again, which the capture records as no
  conversation left pinned when the run returned, and the conversation the run opened pinned where the record retires
  none of it, or the one it resumed charged one resume; the park it answered taken down, and the input its road froze
  settled, the
  spawn's thread stretch and the reply batch or retry commands a resume consumed, with nothing later on the thread
  read as delivered -- and disposes the run through the stage's own disposition, handed a result rebuilt from the
  capture, so the report reaches the delivery through the transfer, the commit the size gate -- held to the commit the
  capture reported on, so a checkout moved off it parks before anything is measured or pushed -- and the leased,
  exact-revision publication, and a run that committed nothing parks as it would have; no developer is launched and no
  run charged, and neither a synthetic commit nor an undeliverable-report park stands in for a return that was merely
  held. That disposition runs inside `implementing/captured_rereads.rereads`, as a drift owner's does, so a resume
  answering a requirements-drift park's reply or `/orchestrator continue` -- which resumes on this road, not the drift
  road -- is handed on or withdrawn only once its admission reads again behind the strict edit's walk to the comment.
  A reviewer's change request's owner is the fixing stage's (`fixing/captured_fixes.recovers`), which both
  halves of that round run under, the handoff each froze saying which half it was. The direct round froze the request
  itself, which still stands handed beside the capture, and is finished through the round's own finish
  (`validating/captured_fix.recovers`, `requested_changes._finish_requested_fix`) once its reviewed subject reads
  again as the request names it, save the head the run was asked to move -- the settled report read beside the
  handoff its settlement wrote, then as the revision reviewed, and re-read where it settled, and the evidence it
  claims still settled beside the handoff its settlement wrote, one proved superseded retiring the capture and one
  damaged or unread, the settled pair and the evidence included and asked first and a current report or current
  evidence beside no handoff that describes it damage, holding it -- and the issue, the checkout, and the pull
  request's head read again behind those reads as a handoff's effect reads them (`completion_effect.admitted_again`),
  a control applied, a label moved, a close, a requirements edit, or a push while they were taken holding it too, so
  nothing is retired or published over a head the admission never read (`captured_fix.subject_stands`):
  the session settled as above, the
  run disposed on a rebuilt result, its report handed to the delivery with the request retired in that very commit,
  decided on the request's subject as those reads took it (`review_writes.VERDICT_STANDS_ON`), so a settled report
  pair or evidence record moved or damaged while they ran refuses the transfer and holds it with nothing written,
  the commit published or the report alone settled on the head the pull request already carries, the round spent
  once, and the issue handed back to `workflow:validating` -- asked ahead of
  `review_resume.finishes_a_handed_request`, which would read that developer as a launch that may have run and drop
  the request, or park it for `/orchestrator continue`. The parked round's resume froze the route, the anchor, all
  three members of the code-publication receipt, and the settled report and every evidence record it was decided on,
  the revision floor
  included -- a report settled over the reviewed one since, or a later evidence revision, retiring it as a frozen
  move, a damaged record holding it, a current report or current evidence beside no handoff that describes it
  included -- and has its
  evidence read and that report re-read where it settled, and the
  issue, checkout, and pull request's head read again behind the read, before the park or its input is touched, a
  report gone or edited there retiring it and one unread, damaged evidence, or a control, requirements edit, or push
  meanwhile holding it; it is finished through
  the resume's own roads (`fixing/resume._finishes_the_run`): the park it answered
  taken down, the requirements baseline moved to the fingerprint the run was handed, and the reply or command it
  consumed left to the pairs that ride its report. The park comes down only in the commit that hands the report on,
  decided on the park's flags as the recovery read them (`fixing/reporting._PARK_FLAGS`), so a park an operator
  recorded during those reads -- a spent run ledger's among them -- refuses it and stands, the capture waiting with
  nothing written until a grant or reply answers that park. A pull request feedback round's owner is the fixing
  stage's too (`fixing/captured_fixes.recovers`, on the `pr_feedback` road its handoff names), asked ahead of the
  rescan that would hand the batch to a second developer, the bounce that would hand the pull request back with its
  answer unpublished, and the publication of a checkout no report describes. It re-reads no reviewed subject, since
  it answers the human's batch rather than a review: its admission already held `pending_fix_at`, the three
  `pending_fix_*_ids` lists, `pr_number`, the code-publication receipt, and the pull request's three readers to their
  frozen spellings -- a route stamped afresh, a batch bookmarked afresh, a reader somebody advanced, or another pull
  request retiring it as a frozen move, and any of them spelled as nothing its reader takes holding it -- the
  requirements to the fingerprint the run was handed, so an issue-thread reply landing during the run or while the
  capture waits retires it rather than being restamped onto its report, the checkout to the commit reported on, and
  the pull request to the head the run started on or reported on, a push over it retiring the capture and a pull
  request nobody can read holding it. The pull request the owner fetches for the round's handles is a request of its
  own behind those readings, so the issue, its controls, label, state, and requirements, the checkout, and the pull
  request's head are read again behind that fetch (`completion_effect.admitted_again`), and a control applied, a label
  moved, a close, an edit, or a push while it ran holds the capture with nothing staged or written, for the next
  dispatch to decide. It is finished through the same roads as the parked round's resume, from the
  capture alone and never from a rescan: the session settled, the park it answered taken down decided on the same
  flags, the baseline moved to the fingerprint it was handed, and the batch its prompt quoted -- each surface to the
  id its road froze, `pr_last_comment_id` no further than the bound the scan's two reads gave, the delivered stretch
  only where it reached `last_action_comment_id` -- applied with the round's reset and the cleared bookmarks by the
  write that settles the report, so a comment posted after the scan, during the run, the hold, or the recovery's own
  publication, stays unread for the next `in_review` scan and no omission is ever recorded as delivered. A report
  with no commit goes onto the head the pull request already carries, superseding the report the approval covered,
  so that approval covers it no longer, and either handover goes back to `workflow:validating`. A requirements-drift
  resume's owner is the stage it reported under (`completion_recovery.finishes_a_drift`, by `DRIFT_OWNERS`), asked
  ahead of the drift check that would resume the developer again over the same edit, and each stages from the capture
  alone what that resume's tick settled around its run (`implementing/captured_drift.settled_resume`) -- the session
  as above, the park flag the resume takes down, the frozen reading's watermarks, which record the requirements the
  run was handed as the baseline, and the commands a retry consumed -- then answers the run on its stage's own drift
  disposition, handed the reading reduced to that revision, so nothing later on the thread reads as delivered and
  the report carries none of that input. Every drift disposition -- a live tick's over its own capture, and a
  recovery's, on all four stages -- answers on the head the capture names as the one the run left, so a checkout that
  will not read again behind it never recasts a commit as a report with no code, one that reads as another commit
  once is never staged as a `resolving_conflict` candidate the size gate would park on for good
  (`conflicts/resume_reports._disposes`), and where no caller names the head the push replaces the branch's
  standing against its publication is proved before the handoff and the checkout's status read after that proof, so
  the publication proves the tree on the latest reading taken before the report was handed on. A status that did not
  return, during the proof or after it, holds the capture rather than leaving a park or a push behind a report
  already handed off, and so does any proof that did not return for a run whose head reads as unmoved, which is no
  evidence there is nothing to publish (`validating/drift_reports`). On `implementing` a report with no commit
  of its own that answers a debt the issue owes publishes the branch only once it is counted ahead of its base, and
  a count that did not return holds the capture the same way rather than retiring it as a question
  (`implementing/drift_disposition`); a reply or continue to a drift park, recovered through the stage's ordinary
  disposition, is answered on the head its capture names and held over a branch count that did not return alike
  (`implementing/disposition._run_left_commits`). That
  disposition runs inside `implementing/captured_rereads.rereads`, which
  hands the GitHub client a question its strict edit asks of every edit, behind its walk to the comment and
  immediately before the edit goes out (`github/edit_questions`), answering for the edit that moves the pending
  capture -- its transfer into the delivery, or its invalidation beside a park: every reading a handoff's effect
  stands on is taken again there, behind every request the disposition and the write took on the way -- a pull
  request fetched, a watermark carry over both comment surfaces, a remote fetch proving the tip a publication
  replaces, the transfer's or invalidation's own read of the comment, the guarded commit's, and that walk last --
  and the edit is held with nothing sent, refused to the guarded commit as `moved_behind`, where it fails, so
  a control, relabel, close, edit, checkout move, or push landing during them holds the capture with nothing
  settled, pushed, or counted. A status read of the checkout that establishes nothing is no loose tree -- and on the
  drift roads' shared publication it is read ahead of the capture's handoff, the publication proving the tree on that
  same reading (`validating/drift_reports._proved_ahead_of_the_handoff`) -- and a head that will not read behind the
  admission is no proof against the commit the capture names: in either the capture is kept and the tick held rather
  than the report handed on, withdrawn, or parked over. `implementing`'s publishes a commit -- or
  the commits the branch carries, for a report the issue owes -- through the stage's own publication and its handoff
  to review, and parks a report with nothing to carry it as the question it reads as, its capture withdrawn first
  (`implementing/captured_drift`).
  `validating`'s finishes the body edit and the reply to its drift park through the body edit's finishing helper, a
  commit spending the round that road's own tick would -- the body edit's next round, or what the reply's park owes,
  nothing where an `in_review` hand-back reset the budget, told apart by the round the body edit also froze -- and a
  report alone going onto the head the pull request carries and spending none (`validating/captured_drift`).
  `in_review`'s fetches the pull request and stages the move to `validating` the edit owes, then hands the issue back
  with the round reset, settling the reading its capture froze; its carry crosses this orchestrator's posts, the
  delivered stretch, and the comments inside the two stretches its road froze -- the issue thread's above what the
  excerpt left out, and the pull request conversation's, each comment quoted by the prompt or owed to nobody
  (`engine/drift_delivery._quoted_back`) -- read back into a record the carry alone is handed, so an omission still
  holds the reply boundary and the cursor below it, a comment written since the prompt was read stays for the next
  scan, and a surface that will not read -- the read-back, or the carry's own read of both ahead of the report -- holds
  the capture with nothing written (`in_review/captured_drift`). `resolving_conflict`'s publishes through the road the
  body edit and the report-owed reply share, leased against the head the run's caller
  proved, which its road froze as the head the run began on -- and froze no code-publication receipt, so the capture
  is admitted only while the pull request stands on that lease or on the commit reported on -- a pushed round counted
  once and handed to `validating`, a report alone settled on the head the pull request carries
  (`conflicts/captured_drift`). A rewritten head's report refresh's owner is the validating stage's
  (`validating/captured_refresh.recovers`), asked ahead of the report hold that would ask the developer for that
  report again. Its admission already held the debt to the pinned pull request and the run's branch, naming as its
  rewritten head the commit the run reported on, the pull request and the checkout to that very commit, the
  requirements to the baseline the run was handed, and the records its launch froze -- the pull request, the debt, all
  three members of the code-publication receipt, and the settled report pair, and for a refresh entered over a proved
  approval squash or final docs pass the evidence records the squash's carry is kept in and the pass's completion --
  to their frozen spellings, a debt paid, gone, or carried, a receipt naming another publication, a push, a reset
  checkout, an edit, or a lineage record taken off retiring it, and any of them spelled as nothing its reader takes,
  or a checkout, pull request, or tree nobody can read, holding it. A refresh entered over a proved lineage is asked
  that lineage again first, as the report hold asked it before the launch: the proof taken again
  (`report_docs_lineage.refresh_verdict` -- the docs pass's descent where the head the debt replaced is a completion's
  docs commit, the squash's carry and both trees otherwise) and the approved report re-read where it settled as the
  reviewer road reads it (`review_report._settled_report`), and behind those reads the issue, the checkout, and the
  pull request's head read again (`completion_effect.admitted_again`): a refuted lineage or a report removed, edited,
  untrusted, or out of step with its handoff retires the capture -- that retirement going out inside
  `captured_rereads.rereads`, so a control or a move landing behind its own reads holds it instead -- and a tree,
  descent, or location nobody could read, or a move behind the reads, holds it with nothing written. It settles the
  session from the capture alone,
  as above, and leaves any park the comment carries as it stands, since the refresh answered none; then it disposes
  the run through the refresh's own disposition (`report_refresh_outcomes._disposes_the_refresh`) on a rebuilt
  result, inside `captured_rereads.rereads`: the checkout proved clean on the head the capture names, the pull
  request's head and the requirements read again, the report handed to the delivery through the capture's transfer
  under the frozen baseline with no round or watermarks riding it, then bound to the receipt's publication and
  settled. No developer or reviewer is launched, no run charged, no round spent, and no verification, approval, docs
  pass, or readiness inferred; the debt stays recorded until the next tick's report hold finds the settled report
  about the head the pull request stands on and drops it. A late developer revision's owner is the decomposition
  stage's (`decomposition/captured_revision.recovers`), asked on the adjudication's own road ahead of the late
  coordinator, so neither a second revision over the same guidance, an adjudicator, nor a bare continue's re-read of
  the checkout -- which would re-measure it with the report lost -- runs first. Its admission already held the live
  adjudication, the cycle, generation, frozen pair, phase, late comment watermark, replies owed a whole quote, route
  bookkeeping a hold on the pair owes (`late_spends`), publication group, pull request, code-publication receipt, and
  the split's children and ledgers to their frozen spellings -- an advanced generation, a reply an operator made owed
  that the run was never quoted, a handoff recorded since, or an obligation the split took on retiring it as a frozen
  move -- the requirements to the ones the guidance was read off, so guidance written since retires it, the checkout
  to the commit reported on, and the pull request to the run's branch, open, and standing on a head the run started
  on, reported on, the receipt names, or -- for a generation entered past publication -- the head that publication
  pushed, which the pull request it names stands on until a later one pushes the revised candidate. It asks again what
  the revision's own tick asked: the owner's close latch, which cancels the cycle with nothing of the run finished; the
  reading the run was handed, taken again off the thread cut at the newest trusted comment it counted and held to the
  requirements it hashed to, a thread that will not read or a cut that does not holding the capture with nothing
  written; and the obligations a split already acted on
  (`late_revision_obligations`), which park as before the launch. It then settles the session from the capture
  alone, as above, takes the park the guidance answered down, consumes that reading on every baseline it moves, and
  reconciles the checkout as the revision's own tick does
  (`late_revision_reconciliation._reconcile_revised_candidate`) on a rebuilt result, inside
  `captured_rereads.rereads`: a clean tree proved, the commit it stands on re-frozen -- an unchanged one vouched for by
  the captured report -- and measured again, and a re-measured candidate's generation advanced, guidance consumed,
  owed replies repaid, park answered, and operator authorization withdrawn in the very commit that hands the report to
  the delivery (`late_revision_landing.lands_the_revision`), each member the re-measurement dropped carried as a
  removal, so an unconfirmed write leaves all of it or none. That commit is decided on every record the handoff froze --
  the split's `late_split_children`, `late_resources`, and `late_consumers` among them -- so an obligation recorded
  since the launch refuses it and the next dispatch retires the capture. A head read again as anything but the commit
  the capture froze is reconciled not at all, the state withheld, on the revision's own tick as much as here. A transfer
  the comment has no room for writes none of that: the capture stays pending, the guidance unread and the generation
  where it stood, and every later dispatch asks again until a human frees room; only a refusal of the report itself -- a
  verification this orchestrator cannot hold against its own repository -- withdraws it and writes the reconciliation
  alone. A reconciliation that parks over a clean commit it only could not measure lands that park in the same kind of
  commit, the report handed to the delivery beside it, since the bare continue that answers the park re-measures that
  very commit with no developer run. Any other park writes the park, the consumed guidance, and the owed read with the
  capture still pending and
  withdraws the capture right behind them, so a process lost between the two leaves the capture for this recovery
  to finish again, never a retired capture beside guidance nobody recorded as read. While the capture is pending,
  the reconciliation writes only through strict edits -- the transfer, the withdrawal, and the park, landed through
  a guarded commit (`late_revision_landing.lands_the_park`) rather than the direct whole-state write, which walks to
  the comment on its own and asks nothing. The park, like the transfer, is decided on every record the handoff was
  frozen over, so a generation, pair, phase, or watermark moved while the recovery reads refuses it, the guidance left
  unread for the candidate it now names and the capture for the next dispatch to retire. Each is held to the close
  latch and the admission read again behind its own walk to the comment (`captured_rereads.rereads`, `every_edit`,
  `also`), each reading taken behind the requests of the one before it: the admission, then the comment once more --
  one moved while the admission's requests were out holds the edit -- then the admission again, so a control, relabel,
  or close made while the comment was read holds it too, and last whether the issue was closed for the cycle, which
  makes no request: latched so by a poll, or read so by any fetch of the issue the recovery made, from the
  dispatcher's admission on (`captured_revision_closes.seeing`). So a control, relabel, close latched or made, edit, or
  move landing behind any reading the recovery took, or behind that walk, writes no park and consumes nothing; a close
  latched or read there asks for the cycle's cancellation in the same dispatch, over the comment read again, however the
  recovery returns (`captured_revision_closes.rereading`), and once that lands, reopening the issue revives nothing of
  the capture. Where that comment would not read again, or read as one admission refuses or as another record, or the
  write raised, the close stays latched for that cycle in the process's close latch (`engine/observations.py`), which
  every later barrier and dispatch asks and the cleanup pass it routes the issue to settles. A write the pinned writer
  declines without raising goes unnoticed, and latches nothing. Behind a capture no longer pending, every whole-state
  write the owner read makes --
  its claim, its settlement, the persists behind its notices -- lands as a guarded commit decided on what the handoff
  froze, its strict edit asking the issue's controls and label again: an obligation recorded since refuses it, and a
  control or relabel holds it. The owner read also asks of the issue it fetches, and a control or relabel on an open
  issue there writes and says nothing more -- the owner read left claimed, the park's notice owed, the re-measured
  candidate's notice unsaid -- for the tick after the control comes off to take that read. A closed issue outranks
  any hold: the close asks for the cancellation on its own road, over the comment read again where a hold kept the
  recovery's own write out, and once that lands, reopening the issue resumes nothing of the cycle. Each comment the
  settlement says -- the staged park's notice, the unreadable owner's park, the re-measured candidate's notice -- goes
  out only behind that settlement's own write, the unreadable owner's park written with its notice owed before
  anything is said, and reads the owner once more right before it goes out (`late_owner._may_post`), so a control,
  relabel, or close landing as that write returned keeps it unsaid and owed on the record, the close asking for the
  cancellation there too. The re-measured candidate is the late gate's on the next tick, answered small and handed to
  implementing or adjudicated again. No developer or adjudicator is launched, no run charged, no verdict recorded, no
  child created, no label moved, and nothing published. This recovery publishes nothing of its own and infers no review,
  verification, approval, or docs pass.
- **Retires** a capture a reading proved stale -- an auto rebase of its branch begun and not recovered, its anchor
  reading as a commit, the issue closed (save a late revision's, whose close asks for its cycle's cancellation instead,
  below) or labelled `done` or `rejected`, moved onto any other road than the one it reported on, a record its handoff
  froze moved to a spelling its reader takes, the pull request, debt, or adjudication
  its road answers gone -- a debt another pull request's or branch's or of another head than the one a refresh reported
  on, a replacement pull request on the same head included -- the requirements edited, the record pinning another
  branch, the checkout moved off the commit the report is about, the pull request merged, closed, replaced, or pushed
  over (save a plan the implementing road reads as one) -- through `completion_checkpoint.retire` as `invalidated`: a
  guarded commit owning the capture alone and keeping its invocation, so nothing of it is published and a later capture
  of it writes nothing. It is decided on the reading the proof was taken over: a comment that no longer reads as that
  reading -- a human's repair of the very record that proved it stale among them -- refuses it, and the commit itself is
  held to that whole reading (`completion_evidence.DecidedOn`), so a field the reading lacked and somebody restored or
  added meanwhile refuses it too. The issue's controls and label are fetched once more right before the retirement, as
  before a handoff, and a fetch that fails, a `paused` or `backlog` applied, or a label moved while the readings were
  taken holds the capture with nothing written. The reading that proved it stale, where the comment cannot carry it --
  the issue closed or its requirements moved, the checkout moved, the pull request ended or moved -- is taken again
  behind that fetch (`completion_effect.py`), and one answering otherwise -- the issue reopened or edited back, the
  checkout reset onto the commit reported on, the pull request reopened or put back on the run's head -- holds the
  capture the same way, for the next dispatch to decide afresh. A landed retirement ends the tick: the dispatch's
  snapshot of the issue predates the readings that proved the capture stale, so the stage runs on the next tick, over
  the issue as it then reads, as it would without one.
  A retirement refused or never confirmed holds the tick too, and a later one decides afresh or reads what landed.
- **Holds**, with nothing written, a capture nothing proves stale: a comment, issue, thread, or pull request that would
  not read, controls or a label that moved during the dispatch, an issue, checkout, or pull request that moved between a
  decision's readings and its effect, a record naming no branch live work may use, a pinned pull request number, a
  report debt its road answers, or a record its handoff froze, claimed in a shape nobody can read, a frozen record no
  reader is registered for moved, a late revision beside a late record claiming a measurement the comment cannot
  produce, or whose guidance will not read again as the reading its run was handed, an auto-rebase anchor that reads as
  no commit -- any spelling but null, `false` and an empty string included, a checkout missing, unreadable, at another
  path, not proven the issue's own, or on a head that is no commit the store holds -- nothing here adopts, resets,
  recreates, or deletes one -- a run captured with its usage unaccounted whose receipt has not read back, since an
  accounting checkpoint that neither landed nor read back permits that run's accounting alone, and every damaged claim:
  a capture or cycle identity nobody can read, or a capture of another comment or of a cycle the record has left, which
  only a human's repair or removal of the field ends. A cancelled cycle never reaches here, and a restart's projection
  drops the capture.
- **Asks for the cycle's cancellation** where a late developer revision's admission read its issue closed at any of its
  fetches, in place of whatever that admission decided -- a retirement, or a hold where the issue reads open again
  behind it: the admission is decided over a client that keeps any close a fetch of the issue reads
  (`completion_closes.py`), and a close kept there goes to the road's close owner
  (`stages/decomposition/captured_revision_closes.py`), which asks for that cancellation over the comment read again, or
  latches the close for that cycle where the comment would not read again as that record or the write raised, with
  nothing of the capture finished, retired, or handed on. A write the pinned writer declines without raising goes
  unnoticed here too, and latches nothing. With the cancellation landed, or the close latched in this process, a
  reopening the next dispatch reads revives none of it. The same client rides on
  into a late revision's admitted handoff, so a close the recovery's own fetches read is kept alike; every other road
  reads a close as above.
- **Waits through** a dependency hold (`workflow:blocked`), the `ready` decision that answers one, and an issue a
  human took the workflow label off: each runs as it would with no capture, and nothing releases, re-baselines,
  hands on, or retires it there -- beside an auto-rebase anchor too. None of those labels is one the base refresh
  drives, so the anchor's own hold answers the anchor there by a clear or a stranded park, neither of which moves
  the checkout, and holds the stage for that tick; the refresh keeps the branch for the waiting capture throughout,
  and the stage runs once the anchor is gone.
- **Charges nothing**: the spent run ledger's hold is asked ahead of this, so a run-limit park holds the capture with
  it; nothing here reserves a launch, clears a park, grants a run, or accounts the run again -- the capture keeps no
  usage to account, so its accounting stands or falls with the run's own usage checkpoint, and a capture whose
  checkpoint never read back stays held.
- **Why it sits here**: behind the anchor readings, the late reconciliation, and the report and evidence
  transactions, so a push, report, or evidence the issue already owes settles first and the capture is decided on
  the world they leave; ahead of the reuse guard and the handler, whose unreported-checkout recovery, drift resume,
  launch, or review resume would lose or repeat the captured work. The base refresh ahead of every dispatch keeps
  the capture's checkout where the run left it until this decides
  ([Base refresh](labels-and-state.md#base-refresh)), beside an auto-rebase anchor too: that anchor's recovery resets
  or replaces the checkout whenever it cannot prove its attempt, so the capture is decided first, ahead of the
  anchor's hold, and on its own road retired -- no road hands a report on over a rewrite no recovery finished -- and
  the next refresh recovers the anchor; a capture waiting through a dependency hold is left captured, its anchor
  answered by that hold; a capture nobody can read, or an anchor that reads as no commit, keeps both where they
  stand.

## The seed hold (every dispatch, ahead of the reuse guard)
- **Trigger**: `_pinned_state_refuses` (`workflow/engine/dispatch_guards.py`) on any issue this orchestrator opened
  whose body carries an ordinary split's child receipt, under any label but `done` and `rejected` — the unlabeled
  pickup included — directly behind the agent-run-limit hold and ahead of the step aside a live adjudication takes
  on `workflow:decomposing`, so a child adjudicating an oversized candidate of its own is held too. The owner is
  `stages/decomposition/split_seeds.py`; the receipt and the seed it is held to are described under
  [pinned state](labels-and-state.md#pinned-state). It is read off the body and the pinned comment the dispatcher
  already holds, so it costs no request, and an issue a human opened, or one with no receipt, passes through.
- **Holds**: a child whose seed is not what the last whole receipt in its body owes it. It parks
  `replacement_lineage_unproved` once and returns before the handler; a park already standing holds it silently, and a
  reply is no seed. A pinned comment that will not parse never reaches this question: the dispatch stops at its
  admission, with nothing written.
- **Runs**: a child whose seed is whole — written by the split or by its parent's recovery, either of which clears
  `awaiting_human` in the same write, or by hand — and one whose pointer its own reuse guard dropped, ref and commit
  together, after its ref was released. The drift baseline a split's seed also records is no part of what this holds
  a child to, so one its recovery — or a late split's resumed walk — seeded without a baseline runs too. A restart an
  operator authorizes on the child's own cancelled cycle keeps the link and the lineage this holds it to, so the
  restarted child runs on its next dispatch.
- **Why it sits here**: a hand relabel or an edit's reroute reaches the child's own handler without its parent's walk,
  and every road that could run it — its own decomposition, its adjudication of a candidate of its own, `ready`,
  `implementing`, pickup — would read the record as an issue no split made, or one at another depth, and mint
  whatever it starts there. Ahead of the reconciliations and the reuse guard, since a seed the reuse guard would
  otherwise ask the remote about is refused before it is believed; behind the restart, the cancellation ending, and
  the agent-run-limit hold, which owe nothing to a lineage nobody proved.

## The reuse guard (every dispatch, ahead of every handler)
- **Trigger**: `_route_issue_to_handler` on any issue whose pinned ancestry still names a snapshot ref. It shares its
  pinned read with the live-adjudication guard beside it, so it costs no extra comment walk. Both step aside for
  `workflow:decomposing`, but only once that read PROVES the adjudication is the issue's own
  ([`../workflow/roles.md`](../workflow/roles.md#what-a-cleared-split-actually-does)): waving a consumer closed
  mid-decomposition through on the label alone would spawn the decomposer against the reuse instructions in its body
  naming a reclaimed ref.
- **Why here and not in a stage**: the issue this is about is one no handler would touch. A consumer that ended wears
  `done` or `rejected`; reopening leaves the label exactly where it was, and both are terminal no-ops below. Asking
  before the table also means a relabel straight to another stage cannot route around it.
- **Why the child decides**: the owner that reclaimed the ref cannot make this safe from its side, for the reason
  above. Evaluated on the child's own dispatch there is nobody to race: whatever a concurrent writer did to the
  record, the child reads it again and decides again.
- **What it asks, in order**: first the **receipt** — the comment the reclamation posted on this child, marked with
  the owner, cycle, and generation its ancestry names, and authored by the orchestrator's own account. That is the
  authoritative answer, because it records what *happened* rather than what a later reading suggests: a local mirror
  nobody got round to dropping, or a ref somebody pushed again at the same commit, would both make the world look
  untouched while the guarantee the child was given — that its candidate provably came from one adjudication — is
  gone. It costs one walk of the child's own thread per dispatch, paid only by issues a split created. A thread that
  could not be **read** is not a thread with no receipt on it, and the two may not be collapsed: everything asked
  after this can look untouched while the answer that outranks it sits unseen, so an unreadable thread **holds** the
  dispatch there and then.
- **And when no receipt landed** (a crash, a thread it could not post to): this host's own mirror, which costs
  nothing on the wire. That shortcut is bought by the order a reclamation runs in rather than assumed of it — the
  mirror is dropped *before* the remote ref is touched at all, and a mirror that cannot be proved gone refuses the
  reclamation instead of being logged past, so a mirror still present says nothing has been reclaimed (a ref deleted
  by hand is the one exception, and a child can still read the candidate out of the copy it left). "Still present" is
  read as an identity, not an existence: the copy is a ref in the object store every agent's worktree shares, so it
  is resolved and compared against the exact commit the ancestry records. A copy standing at anything else is
  somebody's write — it says nothing about the ref on the remote and is not a candidate to work from — and goes to
  the ask like an absent one.
- **The shortcut is conditioned on the pointer, not assumed of the world.** It is taken only where the ancestry
  carries `late_ancestry_mirror_first`, the stamp a split writes onto every pointer it seeds. A pointer written
  before that ordering existed belongs to a world where the remote ref went first and the mirror came down
  best-effort afterwards — so a surviving mirror there is as likely to be the residue of a finished reclamation as
  proof one never started, and the child pays the read-only ask instead of trusting it. Nothing migrates: the stamp
  is written by the binary that would do the reclaiming, so its absence is the whole question answered.
- **What the ask decides.** A mirror that is gone (or a pointer with no stamp) is worth one read-only `ls-remote`
  for the exact ref and commit the ancestry records, and the three answers are three different verdicts. `absent` is
  the reclamation this child was not told about, and it parks. `mismatch` is the ref carrying somebody else's commit
  — not the candidate this child was promised, and not something to start work against either — so it parks too,
  under its own reason (`late_snapshot_repointed`) and its own comment; nothing here re-points or deletes that ref,
  exactly as the reclamation refuses one for a human. `unreadable` is an outage, which is evidence of nothing: the
  dispatch is **held** — no park, no comment, no write, and the same question on the next dispatch — because
  parking every late-born child through a rate-limit window would be a self-inflicted stop, while continuing would
  start an agent against a ref nobody could vouch for.
- **A child with no recorded ancestry at all** is not automatically an issue of no lineage. The split records a child
  on the parent's ledger *before* it seeds that child's ancestry — a child on GitHub the parent does not record is a
  child nothing would come back to — so a seed that failed leaves an issue whose **body** carries the split's own
  marker and whose pinned comment carries nothing, while the reclamation still counts it as a consumer and still
  leaves its receipt. The body is what decides whether to look, and it costs nothing: the dispatcher already has the
  issue, and a body with no parseable marker stops there without a request. A parseable marker is looked into whether
  a split wrote it or not.
- **A body marker is corroborated, never believed.** It is the one lineage claim in this workflow that comes out of a
  field the world can write, while everything it competes with is authenticated — a pinned comment only the
  orchestrator writes, a receipt checked against its author. So the **owner's own generation is read fresh** and has
  to vouch for the claim: the same `late_cycle_id` and generation counter, and this issue's number among
  `late_consumers`. A claim it does not vouch for is a claim about nothing and the guard steps aside — parking an
  issue, comment and HITL mention and all, on the strength of a sentence somebody typed into its body is the
  denial of service this check refuses, and it is also the honest answer for the *other* crash window (a child
  created before its number was recorded), since an owner may not reclaim a ref while its own ledger can be short one
  child. A record that could not be read, one whose consumer list this binary cannot type, and one naming no
  candidate are a different answer: the claim may be true and this tick cannot tell, so the dispatch is **held**.
- **What a vouched claim buys** is the whole pointer the failed seed never wrote — the ref the identity mints, and
  the commit the owner recorded preserving — so the ask is the same ask the recorded shape makes: is *this* candidate
  still obtainable. It has to be asked, because the receipt cannot cover the window it is posted after: a ref is
  deleted first, so a silent thread is what that window looks like, and so is a thread this tick could not read. The
  verdicts are the recorded shape's four, re-pointed included. The park writes back the lineage the body claims —
  never the pointer, which was assembled out of the owner's record rather than out of anything this issue holds —
  which both repairs what the failed seed owed and is what stops the question being asked again.
- **What a refusal does**: drops `late_ancestry_snapshot_ref` / `late_ancestry_snapshot_sha`, parks the issue
  (`awaiting_human`, reason `late_snapshot_reclaimed`, or `late_snapshot_repointed` where the ref survived and its
  commit did not) with a comment naming the ref and the owner, and
  returns before the label's handler is reached. Dropping the pointer is what makes the guard cost nothing on every
  dispatch after — and both writes are taken on the issue's own dispatch, so no second writer can lose them.
- **Anything not `reconciled` holds the terminal**, ref and branch alike — a `retained` ref included — and keeping the
  label *is* the retry ([`../workflow/roles.md`](../workflow/roles.md#what-a-cleared-split-actually-does)). An opaque
  *resource* ledger blocks outright, and so does any ledger entry on a record whose cycle identity
  is damaged, a bare `late_consumers` list included; an umbrella with no recorded generation and no ledger owes
  nothing and answers without a write, and one whose record a retirement left (`late_retired_cycle_id`) is held only
  on a ledger this binary cannot read or an entry its ledgers still owe. An
  opaque *consumer* ledger is refused separately, because the two are preserved and written separately: it is what a
  snapshot's proof would be taken from, so the ref stays — while the superseded branch, which owes no consumer
  anything, is deleted and retried as usual.
- **Output**: terminal `done`, OR a sibling unblocked, OR a HITL park, OR a held terminal (something still owed), OR
  a no-op.
- **Two checks take priority on the same read.** First look for a
  [restart](labels-and-state.md#late-generation-state) authorized by the operator removing `rejected`. A restart can
  crash after applying the target label but before retiring its marker. Checking cancellation first would put
  `rejected` back on the issue and undo the restart. If a close ended the current cycle and cleanup is unfinished,
  run the [closed-owner sweep](#closed-owner-cleanup-sweep-no-label-of-its-own) before any handler, even on an
  unlabeled issue.
- They come first because they are the ones that have to *run* rather than merely answer, and the two above can
  refuse indefinitely — the reuse guard *holds* a dispatch, writing nothing, for as
  long as an ancestor's ref cannot be asked about, and an owner of its own cancelled cycle nested under one would
  spend that whole outage never reconciling its own held PR, branch, or ref. Nothing is lost by the order: neither a
  cancelled cycle nor a restart mid-transaction starts any work, so neither question above is about anything either
  is going to do, and both are asked again on the tick after the ending or the fresh cycle is written.

## Closed-owner cleanup sweep (no label of its own)
- **Trigger**: an issue that is **closed** while still carrying one of the four cleanup-routed labels —
  `workflow:decomposing` or `workflow:umbrella`, where an adjudication runs, and `workflow:ready` or
  `workflow:blocked`, where an interrupted ending can be *left*. The second pair is the close/agent race made
  recoverable: a decomposition outcome writes one of them, a run spawned before its owner was observed closed lands
  after that observation, and the latch that would route the ending dies with the process — so without the query a
  restart before any cleanup pass loses the ending for good, receipt on the thread or not. The [sweep
  queries](labels-and-state.md#pollable-issues-and-finalization) cover closed issues only. Cleanup runs past the
  `backlog` / `paused` filter that parks everything else, because dropping one of these loses
  the close itself — an observed close ends the late cycle irreversibly, and this is the only pass that would ever
  record that, so an owner parked while closed would come back from a reopen and an unpause with a live generation
  and spawn against it. The control label defers what the pass would *do*, not whether the cycle ends: the sweep
  reads the same label and stops at the mark. The
  closed-issue sweep yields those four states beside its own recovery labels, on the same
  `CLOSED_ISSUE_SWEEP_EVERY_N_TICKS` cadence and through the same label cache, so it costs
  no request on a tick that sweep is skipping anyway (see
  [labels-and-state.md](labels-and-state.md#pollable-issues-and-finalization)).
- **An owner with no cycle left is asked one question before it is stepped over.** That question is the
  retirement's own correlation: a terminal, or a `blocked` parent's hand-back to its own work, that made its
  retirement durable and then died leaves a record naming which cycle it dropped, and a close observed inside that
  write leaves a receipt on the thread naming the same one.
  Where the two agree the cycle goes back cancelled and this pass ends it like any other, `rejected` included.
  Where they do not, what is left is an umbrella whose terminal is due and whose label never landed: that state is
  `umbrella` and closed — exactly what this sweep queries — and the record says which terminal it
  earned (`umbrella_resolved_at`), so `done` is written here. A write GitHub refuses keeps the label, which is the
  retry, so the pass after it writes what this one could not. Anything else with no cycle is left alone: an owner
  with no `umbrella_resolved_at` — an umbrella not yet resolved, or a hand-back, which writes none — has no terminal
  to finish.
- **A pinned record admission refuses is neither, and this pass does nothing over it.** It reads back empty, which is
  exactly what an owner no cycle touched reads as, so every answer here would be given for a record nobody read. The
  pass's one read is taken under the issue's writer claim, and a refused record stops it there: nothing is marked,
  adopted, finished, relabelled, or reclaimed, the issue and its pull request are left open or closed as they stand,
  and the one trace is a local line naming the repository, the issue, and the version found
  (`workflow/engine/record_admission.py`). The close observation around the pass answers that record the same way and
  writes nothing for it either — no receipt is posted or remembered, a contender ties the close to no cycle, and
  neither a retirement in flight nor a scope this process holds names one for it — but keeps the reading, as a read
  that established nothing keeps it, on every label and whether or not the issue is open again: the refused pass
  marked nothing, so a reopen leaves the dispatcher's guard no cancelled cycle to own and a swept label brings back
  only another refusal. The receipt asks admission of its first reading only where that reading names no cycle, or the
  one it already landed — where every refused first reading falls, since a refused record names none. A first reading
  naming a live cycle is not asked again, but its receipt is still posted only where a confirmation read names that same
  cycle, the close latched in this process ends it, and the thread does not already carry the receipt for it. A refused
  confirmation read names no cycle, so it scopes and posts nothing and says no admission line, though the client's
  pinned-state parser still logs its own warning about the comment it refused. The contender reads the record because
  the issue's writer claim was refused, so its reads decide only what this process latches ([the
  contender](labels-and-state.md#per-tick-flow-workflowengineticktick)). Kept, the reading is what ends the cycle once a
  record admission accepts is back on the issue — the cleanup it routes the next pass to marks that cycle, under the
  same proof that ties any unscoped close to the record's cycle — at the cost of a refused cleanup pass every tick until
  then, or until the process exits. A record that turns refused under the pass, a human editing the comment after the
  pass read it, stops the pass at the next checkpoint instead: the mark, the held pull request's outcome, each
  obligation's decision, and the retirement behind the terminal each have to land before the step behind them acts, and
  one the comment does not take raises, so the pull request is not closed, nothing is deleted or torn down, and no
  terminal is written behind it.
- **Why it is not the label's handler**: every one of the four names a stage handler that would resume the workflow
  the close ended — one spawns the decomposer, one walks the dependency graph and activates children, one hands the
  issue to a developer. The dispatcher
  therefore reads *closed* before it reads the label and routes to `late_sweep._handle_closed_owner_cleanup`
  instead, ahead of even the live-adjudication relabel guard. That classification then **binds**: the submit carries
  a `cleanup_only` route the worker cannot re-derive, so a human who reopens the issue between the poll and the
  refetch cannot turn a cap-exempt submit into an agent-spawning stage handler; a closed reading on any other label
  that finds the issue open again runs no stage either, and waits for the next poll's admission.
- **Reaching this route at all is what says a close was observed**, and an observed close cancels the cycle it
  ended irreversibly. So the handler's own re-read decides how far the pass goes: an issue that is open again is
  marked cancelled all the same and stopped there — nothing external is done to an issue somebody has just reopened,
  and no terminal is written — and the mark is what hands it to the dispatcher's own guard, which owns a reopened
  cancelled owner and settles it from the next tick. The one exception is a record on a cycle the owed close cannot
  be tied to — one another poller, or this process, restarted after it (`late_sweep._settled_elsewhere`): nothing is
  marked, and the reading is settled out of the sweep.
- **A submission no pass settles is latched, not dropped.** The scheduler admits no second worker for an issue one
  is already running, and this is the only submission whose loss costs an *observation* rather than a turn: the poll
  saw the issue closed, and if a human reopens it before the next pass, no later poll sees that again. So the
  dispatcher latches the reading on `workflow/engine/observations.py` instead of discarding it, and the next tick
  reads it back and routes the issue to this sweep on the strength of it — ahead of the label, ahead of the close,
  and out of the family bucket, because the reading those come from is exactly what the reopen took away. What the
  sweep does with an owner that is open again is the bullet above: mark the cancellation and stop, unless the close
  cannot be tied to the cycle the record names.
- **A pass that RETURNED is not a pass that finished the ending, and the reading is kept where nothing else would
  come back.** A cleanup can run every step and leave the ending owed: a consumer that is live again keeps the ref,
  a remote that refuses a delete keeps the branch, and the `rejected` terminal is one more request GitHub can
  decline. What that decides is only whether this reading is the *last* route. An owner still wearing any of the
  four swept labels is one a later tick reaches on the `CLOSED_ISSUE_SWEEP_EVERY_N_TICKS` cadence an operator set — the
  label staying put *is* the retry — so the latch is handed back there rather than costing a cleanup pass per tick
  for as long as the ending is owed, which for a live consumer can be indefinitely. An owner that is *open* again
  hands it back too, because the sweep may not advance a reopened issue and the dispatcher's own guard owns it. What
  is kept is an owner that is closed, still owes something, and wears a label no query asks for; a read that could
  not answer, or a record admission refuses, is kept on any label and open or closed, since it established nothing.
- **What the ending owes outlives the process holding that reading, so the label is repaired too.** The sweep
  queries four labels, and an owner can be moved outside all of them — by a hand relabel, or by an operator putting
  a closed owner onto a terminal over a cycle that still owes something. Inside this process the held reading is
  what brings a tick back to such an owner; after a restart, nothing would. So a sweep that leaves an obligation
  owed puts the owner back under `decomposing` or `umbrella` (whichever the `umbrella` flag says the record
  reached), unguarded, as the repair of a move this workflow never made — and the reading is handed back once that
  repair landed, because the label is now the durable route. A repair GitHub refuses leaves the reading as the only one
  there is, and it is held and said out loud. An ending that finished is left exactly where it is: it wrote
  `rejected`, which is what takes an owner out of the sweep for good.
- **The latch is a barrier the run in flight is held to, not just a note for the next tick.** The worker that owns
  the issue asks it before every step the remote keeps, through the same owner read those barriers already take
  (`late_owner_reading._read_owner` consults the latch before it asks GitHub, since it holds
  [the one reading GitHub cannot give back](../workflow/roles.md#what-a-cleared-split-actually-does)). A latched close
  therefore ends the cycle where the run stands — the cancellation persisted by the worker that owns the pinned comment,
  and nothing further spawned, created, or activated.
- **Where those barriers are, and why each one is there.** Every one of them sits immediately before a step nothing
  takes back, and each covers a window of *remote work* the poll runs beside:
  - **the child loop**, before every child including the first, once more inside the create itself, once *behind* it,
    and once more between the read of the child's own pinned comment and the write that adds to it
    ([`../workflow/roles.md`](../workflow/roles.md#what-a-cleared-split-actually-does) says what stands in each window).
    What a close inside the create or that read leaves is a real GitHub issue, recorded either way (a child nothing
    names is the one state no pass can clean up) and written to never (a cancelled cycle owes its children nothing);
  - **each publication step** — the announcement, the supersession, and the retirement that hands the parent to
    `workflow:umbrella`;
  - **the activation walk** (`activation.py`), before *every* relabel rather than once for the walk, and on **both**
    sides of the publication licence a late split's children carry, which is a lookup of its own;
  - **the spawn** (`late_coordinator`), asked twice and the second time right against it — a worktree probe, a
    retry-budget write, a hold reconcile, and the write that records what this attempt IS all stand between a tick's
    own gates and the one step that puts an agent on somebody's repository. What the record then claims is an
    attempt nobody made, which the next tick reconciles for free; an agent that ran is what nothing takes back. Both
    are asked with the retry accounting handed back, since the cancellation a latch takes is itself a write and a
    run nobody started may not cost the issue a counted attempt — or the one a continuation bought;
  - **the developer revision** (`late_revision`), three times: as the tick is entered, again right against the
    resume — the revising notice it posts in between is a request the poll runs beside — and once more when the run
    comes back, which stops the remeasure that would write a fresh candidate over a cycle a close already ended.
    The poisoned-session retry inside the shared resume is guarded with them, since that is a *second* agent and an
    issue somebody closed is owed neither;
  - **an authorized settlement's publication** (`late_settlement`, and `late_handback` behind it) — the road a
    human's `/orchestrator authorize-oversized <commit>` licenses, since an adjudicator's own `single` parks and
    publishes nothing — asked between *each* of its own steps — the reconciliations, the exemption write (which
    carries the identity of the accepted contribution beside it, since the retirement below takes the frozen pair it
    was read over off the record), the handoff label, and the accepted notice — because these are the barriers
    protecting the *record* rather than an effect: the last write drops the generation entirely, and both the sweep
    and a receipt adopted from the thread read that generation to decide there is anything to end. Past that write a
    refusal is too late, so the answer there is a **reinstatement**: the generation is still in the call's own memory,
    and it is written back and cancelled from there. What was published stays published — the exemption, the notice,
    and the handoff label are none of them this owner's to take back;
  - **the reclamation paths** (through `late_cleanup_state._observed_close`), between every obligation it
    settles, between every two of the receipts a reclaimed ref owes its children — each is a comment on
    somebody *else's* issue, so a close observed after the first is one the second may not be written over —
    between the fresh consumer proof and the ref delete it authorizes — a ref that is gone while the record
    still reads live is a reclamation nothing afterwards can attribute to the cancellation that earned it —
    and again between that delete and the receipts behind it — and once more inside each of THOSE, since
    proving a child untold is a thread walk of its own and the comment it authorizes stands behind it — each
    is a request, and the receipts are the one cleanup effect that writes to somebody *else's* issue. The mark
    does not buy a shortcut through the reclamation rules; what it changes is what the settling owes anybody,
    since a cancelled cycle tells its consumers nothing;
  - **the umbrella walk** (`umbrella.py`), past the child scan, behind the settlement its terminal waits on, and once
    more ahead of the write that records the resolution, with only the question whether the superseded pull request was
    undone between the two — the scan is a request per child, and so is the settlement. `done` is the write that cannot
    be recovered from, because it takes the issue off every label
    the closed-owner sweep queries, so what makes it safe is the write *ahead* of it: one pinned write that stamps
    the resolution and **retires the cycle** together, carrying the two ledgers across the way the `single`
    publication's own retirement does. A close observed before that write stops the terminal outright and leaves the
    owner on `umbrella` with the mark down, where the ending retires it to `rejected` from a label the sweep still
    queries. One arriving after it is a human closing an issue this orchestrator had already finished — every child
    resolved, every obligation reclaimed, the cycle over — which is not a cancellation, and leaves no live cycle
    under the terminal for anything to have to find. That write is itself a request, so the latch is asked once
    more *behind* it, off the same `retiring_cycles.retiring` window the `single` retirement holds: there the
    answer is a **reinstatement** rather than a refusal — the generation is still in the call's own memory, so it
    goes back cancelled, no terminal is written, and the owner keeps `umbrella` where the ending reaches it. That
    barrier is this process's, so the write records `late_retired_cycle_id` exactly as the `single` retirement does:
    a process that dies before reaching it leaves a record naming the cycle it dropped and a receipt on the thread
    naming the same one, and the sweep adopts the two together rather than finishing a terminal over a close.
    Every window a crash can land in is one the next pass repairs:
    before that write the owner is on `umbrella` with a live cycle, which the sweep and the umbrella poll both
    already own, and after it the owner is on `umbrella` with the resolution recorded and no cycle at all — which
    the sweep finishes by writing the label the record already earned, retrying for as long as GitHub refuses it,
    because the owner keeps the label the sweep asks for until one lands. The closing notice is gated on the same
    stamp, so a terminal resumed after a crash says it once;
  - **the activation's own answer, carried out**. The walk holds the children it has not reached, which is the whole
    of what a shared dep-graph walk may decide; the split transaction asks again behind it and ends the cycle on the
    answer, because reporting settled would send it on to reclaim the superseded branch with no mark saying why.

  The barriers past a claim-bearing read take the latch alone: a claim names `owner_check`, and writing it over
  whatever boundary the tick actually reached is the rewind the record refuses.
- **It is latched where the close is READ**, which is the enumeration that classified the issue — not where the
  reading is later carried. Between the two stands the rest of that enumeration (a label read per issue in the
  repository) and the submit decision itself, and a worker already holding the issue asks the latch before every
  irreversible step it takes for the whole of that window: a reading installed only once the scheduler had refused
  would leave that worker free to spawn, create a child, or activate one against an issue the poll had already seen
  ended. It is taken for every closed issue the enumeration yields and every owed one, a closed issue whose label
  could not be read included: that one falls back to the family bucket, its reading bound to the drain's pass, so a
  refused bucket leaves the reading owed.
- **A close the enumeration never saw is taken at the REFETCH.** An issue open when it was listed carries no
  reading at all — nothing was latched, because there was nothing to latch — and the refetch every route takes on
  its way to a handler can be where that stops being true. From there the reading exists in one place only, and
  everything behind it can fail: the pinned read the guard is built on answers a refusal of its own, and the write
  that marks the cancellation is a request like any other. So both refetching paths take the observation against the
  object they just got back — the sequential loop, which has no hand-off to hold one for it, and the worker, whose
  hand-off carries the poll's *older* reading instead — and hold it across the pass, so a pass that could not mark
  anything leaves the reading for the next tick rather than losing it to a reopen.
- **The durable half is written there too.** A latch is memory, so an accepted submit whose task never starts — a
  scheduler shutdown, a process that dies before the worker takes it — would otherwise leave the observation with
  nothing on the remote saying it happened, and a human who reopens the issue before the next process polls it takes
  the reading away for good. So the receipt goes on the thread while the record can still name the cycle it belongs
  to: one pinned read per closed fan-out issue, off the object the enumeration listed, and an issue read and a second
  pinned read behind it confirming the close where the record names a cycle it would end. The first pinned read
  answers whether the reading is owed at all — an issue whose record says there is nothing to end has its latch
  dropped again right there, so the machinery is carried only by the owners that need it (and the admitted pass skips
  its own end-of-pass probe, since the poll already asked that record). A record admission refuses says no such thing:
  its reading stays latched, and nothing goes on the thread.
- **That drop is POSTPONED while a worker holds the issue.** "Nothing to end" is read off the late cycle, which is the
  right answer for the protocol this record was built for and the wrong one for the barriers standing immediately before
  a push: those ask the same latch, and every publication they guard carries no cycle — a first push has none yet, and
  an approved or recovered one retires its own before pushing. So a hold is taken per issue, and a settle arriving under
  it is recorded rather than taken. Nothing is refused and nothing is held for good: the same decision is made again as
  the last hold goes, one moment later, where it can no longer be made out from under the reader it was for — so an
  issue somebody reopens inherits no latch a later poll would never clear. Both production drops are covered, the
  enumeration's and a closed pass's on its way out. A postponed latch keeps its scope but not its read moment, and a
  *fresh* close latched before the last hold goes withdraws the postponed drop, while an owed one handed back leaves it
  to land: the scheduler's hold is given back only after its worker has let go of the issue's writer claim, so another
  poller on the host can restart the cycle in between and this process, refused the claim, read a close of the fresh
  cycle — a reading the drop was never about, left for the next pass under the claim to reconcile.
- **The hold starts at the CLAIM**, which is the scheduler admitting the submit — not where the worker first reads
  anything. The queue, the worker's own refetch and its label checks all sit between the two, and the refused submit
  is refused *because* a worker has the issue, so a reading dropped in that gap is one no barrier ever sees. Holds
  are counted rather than flagged: the dispatch takes one of its own over the handler it runs, which nests inside
  the claim's and is the only one the sequential path has.
- **It is process-wide rather than per-scheduler** because the readers are stage handlers deep inside a worker, and
  the alternative is threading a scheduler through thirteen handler signatures that have nothing to do with it. It
  is dropped by the pass that RAN (`settle_close` from the worker, once its pass returned), never by the submit that
  was accepted: an accepted submit is not a cancellation persisted — the worker refetches the issue first, and that
  read can be the thing that fails — so a pass that raises anywhere latches the reading again. A task that never
  runs at all — a scheduler shutdown, or a process that dies between the submit and the worker taking it — leaves the
  latch standing, which is the point: the next tick routes the issue to the sweep on the strength of it.
- **The cycle a retirement drops is recorded outside the group that write clears.** The window above is memory and the
  barrier behind the write is this process's, so a process that dies between them leaves a receipt naming a cycle and
  a record that no longer names one — and the guard below returns on a record with no cycle, so nothing would ever
  look at that receipt. Like `late_exempt_sha`, `late_retired_cycle_id` sits outside `LATE_STATE_KEYS`. Unless this
  process already holds a close for that cycle, it checks the owner's thread once per retired cycle and again after
  another poller has held the issue. A matching receipt restores the cycle as cancelled with its surviving ledgers,
  so cleanup can finish. [Late generation state](labels-and-state.md#late-generation-state) lists the retirements
  that write the stamp and when a new identity supersedes it.
- **A retirement in flight is a record that answers for a cycle it no longer names.** A settlement that published the
  accepted candidate drops its generation and then asks the latch, and between those two the record carries no cycle
  identity at all — which is the one thing every reader of a close consults. A poll reading it there would answer
  "nothing to end", drop the observation, and leave the barrier behind the write asking a latch nobody is holding any
  more. So the worker holds `retiring_cycles.retiring(...).held()` across its own write and that barrier: inside the
  window the
  record's silence proves nothing, the reading is kept, and the receipt the poll leaves on the thread is scoped to the
  cycle the window names — which is the only place that cycle can still be read, and what makes the durable half
  survive the retirement at all. Outside the window the same reading IS dropped, and correctly: the publication
  completed, and the ordinary terminal arc the issue's label names owns the closed issue from there.
- **The probe and the receipt are one read.** Whether the reading is still owed and what the receipt should say are
  the same question about the same record, and two reads of a record a worker is writing can disagree — one seeing a
  cycle and keeping the observation while the other sees the retirement behind it and leaves the thread saying
  nothing, which leaves the reading in memory alone for a restart to take. So the owner writes the receipt from the
  read that decides it and answers the dispatcher with what that read established; a read that failed keeps the
  reading, which is the only answer a request that established nothing is entitled to.
- **The durable half is a marked comment on the issue thread.** A latch dies with the process holding it, so the
  first pass to latch a close also posts one cycle-scoped receipt
  (`<!--orchestrator-late-close-observed:issue=N:cycle=C-->`). A *comment* rather than a pinned write for the reason
  the latch exists at all: the pinned comment is written whole, so a second writer racing the worker that owns the
  issue would drop whatever that worker recorded in between, while a comment is added and races nothing. Posting is
  best effort — a receipt GitHub refuses costs durability, not the reading, which is still latched and still ends
  the cycle on the next barrier the run reaches.
- **A refused receipt is retried, not lost.** The post is attempted by every pass that latches a close and settled
  by the first that lands one: the memo suppressing further attempts (`observation_receipts.receipt_written`) is
  written by
  the attempt that succeeded, so a comment GitHub declines is tried again on the next poll. Without that, an
  observation with no durable half would be one a restart takes away entirely — the latch alone does not survive the
  process.
- **The attempt is claimed, and the memo is counted against the reading it was claimed for.** Asking whether the thread
  already carries a receipt and getting one onto it are two operations, and the other two parties are inside that gap: a
  second poll owing the same observation (a worker's failed pass and the following tick's enumeration meet there), and
  the worker running the pass that settles the reading. So `observation_receipts.claim_receipt_post` hands out the sole
  right to attempt the post — one poll walks the receipt-less thread, not two — and it carries the per-owner
  **generation** that reading was taken at. Every settlement (one a publication hold postponed, as the last hold goes)
  drops the memo and moves that generation. So a receipt recorded ahead of a settlement leaves a memo that settlement
  removes, and one recorded behind it, over a claim taken ahead of it, leaves none. Without both the memo would stand
  for a reading nobody holds, and the *next* close — a fresh cycle an operator authorized by removing
  `rejected` — would be suppressed into having no durable half, which a restart before its worker reaches a barrier
  takes away entirely. The claim is handed back either way, by the write that recorded the memo or by the failure that
  recorded nothing; a claim left standing would suppress every later poll's receipt for good. The memo names the cycle
  its receipt was for, and suppresses a post only while the record still names that cycle: another poller on the host
  can settle that cycle and an operator restart it while this reading is still held, and a close of the fresh cycle is
  owed a receipt of its own — without one, a restart of this process after the issue is reopened would lose that close.
  The close is confirmed by an issue read between two record reads naming the same cycle — a record this process's own
  writer moved in between binds no scope, receipt, or memo — a post is made only for a cycle the held close ends, and a
  post skipped for either reason records no memo.
- **The receipt is read back once per owner and cycle.** After a restart the fresh process finds an issue a human
  reopened, a record still saying the cycle is live, and nothing in memory; the dispatcher's own cancelled-cycle guard
  therefore scans the thread for a receipt scoped to the cycle the record names, adopts it, marks the cancellation, and
  runs the ending from the mark. The scan is claimed through `observation_receipts.scanning_receipt`, so a thread
  carrying no receipt is walked on the first tick that sees the owner on that cycle and not again while nothing else
  writes the issue — what it recovers is an observation a *dead* process was holding, and every observation this one
  makes is in the latch, which costs no request. Another poller on the host is something else that writes it: it posts
  its receipts under the issue's writer claim and can die before marking what it observed, so once a claim this process
  takes finds that poller held the issue after the walk began, the walk is owed again. A walk for one cycle says nothing
  about another's receipt, and owes that cycle a walk of its own. The claim is held for the length of the walk and
  handed back where the walk established nothing — a listing that raises leaves `observation_receipts.scanning_receipt`
  by exception and the claim goes with it — because a claim standing over a read that established nothing would send
  every later tick straight past the receipt and on to the live stage handler. It is handed back again whenever a
  receipt this process posts is recorded, which one landing behind a settlement is not: a claim taken when the thread
  carried nothing proved nothing about one posted since, and every later pass would read straight past it. The mark an
  adoption writes is made inside the claim too, so a mark GitHub refuses hands the claim back and the next tick walks
  again. Cycle scoping is what keeps an old close from ending the fresh cycle an operator authorized by removing
  `rejected`. A retirement's correlation is adopted from the latch as well as from the thread, where this process holds
  a close scoped to the very cycle the record says was retired — one it read while another poller on the host was
  retiring that cycle and had noted so on the issue's writer claim.
- **Every path that runs a cleanup holds its observation the same way.** The scheduler's fan-out submit and the
  sequential stream a direct call runs both wrap the pass in
  `cleanup_observation._cleanup_observation`, with the refetch *inside* the wrapper — that read is the first
  thing a cleanup spends and the likeliest to fail, and a pass that raised may have marked nothing. Without the wrapper
  the exception is merely logged and a reopen before the next tick resumes the uncancelled cycle.
- **A closed owner whose label names an ordinary terminal is still cancelled.** The cleanup route takes a closed
  owner on either label an adjudication runs under; what reaches the dispatcher's own guard closed is the one window
  no label covers — an authorized settlement hands its issue to `workflow:implementing` a moment before it retires
  the cycle. Nothing else would end that cycle: the terminal arc that label names drains a merged pull request or a
  human close and writes the late record off nowhere, and the relabel guard beside it merely puts `decomposing`
  back, which a reopen before the next tick takes away again. So the guard marks it from the reading it already has
  — the closed issue it was handed and the record it already read — and the ending runs from the mark.
  The dispatcher covers the same window on both sides of the submit. An **admitted** task carries the poll's closed
  reading with it (`_PollReading`) and applies it on the worker thread before the guard reads the refetched object —
  a human who reopens between the poll and the refetch would otherwise leave the fresh reading saying open with a
  live cycle under it (the reading is tied to the record's cycle first, and one it cannot be tied to on an issue open
  again marks nothing and stops the tick for the cleanup pass its latch routes the issue to) — and it holds that
  reading across the pass, latching it again on the way out unless the pass actually spent it. Spending it is not the
  same as finishing: the pinned read the guard is built on answers a refusal of its own, so a tick that could not read
  the record refuses the issue and marks nothing. A **refused** submit leaves the reading as the enumeration left it,
  which latched it **first** and dropped it again only where the record positively says there is nothing to end. Both
  tick paths do this. The order is the whole of it — the probe is a request, and a request can fail or can land
  after the very retirement it was asking about, so a reading conditioned on it would be lost to either. A latch held
  over an issue with no cycle costs the next tick one cleanup pass that settles it; a reading dropped costs the close
  itself. It is taken on the refusal rather than ahead of admission, because an admitted submit runs the label's own
  handler and settles nothing.
- **A cancelled cycle is refused under every label, and the terminal lands where the graph allows.** Every workflow
  label names a handler that ACTS on the issue rather than settling it, so a cancelled cycle wearing any of them is
  refused whatever it says — a human who relabels such an owner is asking for work on a cycle a close already ended.
  Where `rejected` is *written* is the transition graph's answer for every label a workflow wrote: each state a late
  cycle can be interrupted on declares that edge, and `question` — applied by an operator who wants the issue discussed
  rather than ended — does not, so an owner there is refused and said out loud rather than relabelled out from under
  whoever put it there. `ready` and `blocked` are the exception, and they are not a human's placement: a decomposer
  spawned before the close writes one of them as its ordinary outcome and lands *after* the close, so an ending refused
  there is one refused on every visit the sweep makes, forever — neither label declares the edge, and the sweep is what
  brings a tick back. The terminal is therefore written from both, unguarded, as the repair of a move this workflow
  never made. The **unlabeled** state is refused with every other one, and the RECORD rather than the label decides
  whether the terminal may be written from it: an operator who removed `rejected` to authorize a restart leaves the
  issue wearing nothing, and so does a human who stripped a workflow label mid-cleanup and an ending whose terminal
  write GitHub refused. Where this cycle's terminal is proved applied, re-applying it would undo the one
  authorization a restart has, so it is not written; where the proof is missing, the terminal is still owed and is
  written once the obligations settle. Falling through is what does not happen either way — the pickup path behind
  the guard would greet a cancelled cycle as new.
- **A control label defers everything past the mark, and nothing before it.** `backlog` / `paused` park an issue
  outside the state machine, and the ending is external work — a held pull request closed, a branch deleted, a ref
  reclaimed — so none of it runs while the label is on. The cancellation itself is still persisted, because the pass the
  park would drop is the only one that would ever record the close, and that reading also survives the partition filter,
  so a parked *closed* issue is bucketed rather than discarded.

  The waiver is exactly that wide, and it is re-applied behind the mark. A record with no late cycle marks nothing
  at all, and the cancelled-cycle guard answers "not mine" for one — so without a second ask a parked issue would
  reach the stage handler its label names, which is the one reaction an operator applied `paused` to prevent. The
  same is true after a reopen between the poll and the worker: the reading is still the poll's, the record still
  owes nothing, and the park is still the answer.
- **A held observation outranks every filter above the partition.** It is not a reading of the current tick's, so
  what that tick can see about the issue has already been overtaken. A `backlog` / `paused` park no longer drops it
  — the sweep it routes to defers every external step anyway, which is exactly what the park asks for, and never the
  mark. And an issue the enumeration does not yield at all, because a human moved its label off the four the closed
  sweep queries, is added by NUMBER on the strength of the observation alone; the worker's own refetch decides the
  rest. Both tick paths do this: the partition for the scheduler, and the sequential stream a direct call runs sweeps
  whatever its enumeration never reached.
- **Why it fans out rather than joining the family bucket**: that bucket's cap exemption is all-or-nothing
  ([what that would cost a closed owner](labels-and-state.md#pollable-issues-and-finalization)). Partitioned as fan-out,
  the owner carries its own `cap_exempt=True` submit, for the same reason every other closed issue does: nothing on this
  path spawns an agent or touches a worktree it did not already own.
- **What it does**: it ends the cycle, and nothing about the workflow the close ended. It never spawns, never
  adjudicates, never creates or activates a child, and never touches one that already exists. The ending is
  [`late_cancellation.py`](../../orchestrator/workflow/stages/decomposition/late_cancellation.py), and it runs in a
  fixed order, each step shaped for the reasons
  [`../workflow/roles.md`](../workflow/roles.md#what-a-close-mid-cycle-ends-and-what-it-still-settles) gives.
  1. **The cancellation is persisted first**, ahead of every external call, and the `late_cancellation` record
     rides that write — so there is one per cycle rather than one per cadence, and every gate below reads a record
     that already says the cycle is over. It carries the moment the obligation was taken on and the boundary it
     interrupted (`late_cancelled_phase`), because `late_phase` is about to name the cancellation itself and the
     boundary is what the whole-ledger rule reads. Both are kept from the *first* observation: a reopen and a
     second close re-mark the same cancellation and move neither.
  2. **A held pull request is released, told once, and closed.** This is the one obligation a cancellation owns that no
     other pass ever sees. The hold comes off
     first, so a pull request that ends up closed is not also left wearing one forever; a release that failed on a
     still-open pull request stops the close, since the preserved description is the only copy of what the hold
     replaced. The notice carries a cycle-scoped marker and is proved from the pull request's own thread, and the
     entry is recorded either way — `reconciled`, or `failed` with `pr_reconcile_failed` behind it. It is re-asked on
     **every** visit, including one whose entry already reads `reconciled`, since a human can reopen the pull request
     behind it, and a settled pull request adds no record per cadence.
  3. **The branch and the ref are `late_cleanup`'s, unchanged** — the same rules, the same `reclaiming` / release /
     `reconciled` order, the same records, and the same bound on them: what reaches the sinks and the pinned
     comment is a state that *moved*, so a remote that goes on refusing one delete costs a request per visit
     rather than a record and a write per visit, while the log goes on naming what is held. A cancellation buys no
     shortcut through any of it.
     Cancellation can leave fewer children than the manifest requires. The loop can mark the recorded list final
     with [`split_ledger_sealed`](labels-and-state.md#late-generation-state) once it has accounted for every create,
     including any interrupted attempt. Cleanup then waits only for those children to end.
  3b. **A branch a supersession left unrecorded is taken on here.** The transaction settles the held pull request
     and records the branch that PR carried in two writes — the second is the retirement, and retiring ahead of a
     supersession that might not land would let the children loose beside a change still carrying their work. A
     close landing in that window leaves a cycle whose candidate is preserved on the ref, whose held PR is closed,
     and whose branch nothing on the record names; settling around it would retire the owner over a branch the
     remote keeps for good. So a cancellation whose kept boundary is `superseding` resolves that branch and records
     it as owed — but off the **announcement's own receipt**, not off the phase. A park resumed at the supersession
     rewrites the phase to `snapshotting` and `splitting` while the receipt stays set, so the phase no longer says what
     was reached. Not before that receipt, since the snapshot
     is created *and proved* ahead of the first child and the branch stops being the only copy there. Only where
     the record names no branch already, in any state. And only once the held PR of step 2 is actually
     **settled** — the boundary is written before the supersession is attempted, so it says the attempt was reached
     and nothing about whether it landed, and inferring the branch while that pull request is still open would
     delete, out from under a change a human can still see, the branch that change is built on. Nothing is lost by
     waiting: the pull request is re-asked on every visit, and the visit that closes it takes the branch on.
  3c. **The held pull request is asked once more, immediately before the terminal.** Step 2 settled it at the
     top of the pass; what stands between that ask and the write below is a branch delete, a ref delete, and a
     fresh read of every recorded consumer — long enough for a human to reopen the change inside them, which leaves
     the record saying `reconciled` and the remote saying open. `rejected` takes the owner off both swept labels,
     so a terminal taken on the record would leave that pull request standing under a cancelled cycle with nothing
     coming back for it. The re-ask is the same idempotent one: a pull request still where the earlier ask left it
     costs a fetch and a comment listing and moves nothing, while one that is open again is closed again and one
     that will not close goes back to `failed` and holds the terminal for the next visit. It is taken only where
     nothing else is owed, since that is the only visit whose terminal is actually due — an owner still holding a
     branch the remote refuses is one the sweep is bringing back anyway, and the ask at the top of that pass is the
     same ask.
  4. **`rejected` last, and only once nothing is owed** — branch, ref, and *every* unreconciled `plan_pr` entry on
     the ledger, which is a wider reading than what the pass acts on: acting takes the hold's own record, since
     releasing one means knowing which pull request this cycle marked, while being owed takes the ledger, because
     an entry left under a number a later write cleared is still an obligation and a `rejected` owner is one
     nothing revisits. It is what a restart counts too, so retiring over one would refuse the fresh cycle that
     terminal is meant to authorize. A recorded `late_plan_pr_number` with no preserved description beside it is
     owed as
     well, and is the one entry no pass can settle: the description that hold displaced is the only copy there
     was, so nothing may put it back or close over it, and the terminal is held until a human repairs the record.
     An opaque resource ledger blocks outright beside all of them.
  4b. **The child receipts are discharged in the same breath.** Each child is recorded `pending` when it is
     created, and nothing has ever moved one: the reclamation does not look at child entries, rightly, because a
     child is a live issue rather than an object to reclaim. But `rejected` authorizes a restart, and a restart
     projects its fresh cycle only over a ledger with nothing unreconciled on it — child entries included,
     correctly, since the projection drops the ledger and may not discharge an obligation by forgetting it. So the
     ending records what is already true: the children exist, this cycle is over, nothing further about them is
     owed. Not one of them is touched on GitHub.

     That label is the one write this path ever makes, and it is what takes the issue out of the sweep for good; a
     refusal keeps the label, keeps the issue swept, and says on every visit what is still holding it.
- **Consumer state is re-read, never latched**: this pass fetches every recorded consumer fresh, and a consumer
  reopened before the delete lands has a live claim again, so the ref stays. A consumer whose read *fails* also
  keeps its ref, while the branch half — which owes no consumer anything — is still settled on that same visit. So
  does a consumer another poller holds, or whose pinned record, read under its claim ahead of the delete, admission
  refuses — closed on `done` or not, tracked or orphaned
  ([the claimed reading](#_handle_umbrella-label-workflowumbrella)), and nothing is written to it.
  The scan is taken only where a ref is actually held, so an owner with nothing but a branch left costs no
  per-consumer request.
- **An issue with no recorded generation is left entirely alone**, which is every umbrella the initial decomposer
  ever made: they wear one of the same two swept labels and own no cycle, so there is nothing to cancel and no
  terminal to rewrite.
- **A reopen does not resume the cycle, and does not skip its ending either.** Cancellation is irreversible within
  its cycle, so a human who reopens the issue does not get that cycle back — and every label the issue could be
  wearing names a handler that would act on it rather than settle it. The reopened owner is caught by the
  dispatcher's own pinned-state guard ([above](#the-reuse-guard-every-dispatch-ahead-of-every-handler) shares that
  read), which runs exactly the reconciliation above, reaches no handler, and writes the same `rejected` a closed
  owner earns. It runs the cleanup rather than merely refusing because this sweep visits *closed* issues only: a
  refusal with nothing behind it would freeze the issue until somebody closed it again. `rejected` is what the
  **cycle** earns rather than what a closed issue earns, and it is what an operator removes to authorize a restart,
  so reaching it is the only way back into ordinary work that does not silently resume a cycle a close already
  ended. The issue is left open; closing one a human just reopened is not this pass's to do.
- **The label decides where the ending is written, not whether it is refused.** A cancelled cycle is refused under
  every label, and the terminal is written from the ones the transition graph declares the edge from, plus `ready`
  and `blocked` — the two the cycle's own decomposer writes as its ordinary outcome, which no query would ever come
  back to. Under a label that is neither (`question`), the refusal stands on its own and the cycle stays cancelled
  where it is. Unlabeled is refused too, and there the record decides what the label cannot: an issue an operator has
  taken `rejected` off, one whose workflow label a human stripped mid-cleanup, and one whose terminal write GitHub
  refused all wear the same nothing. A cycle whose terminal is proved applied is not handed it back — that would undo
  the one authorization a restart has — and one carrying no such proof is owed the write. The restart itself is
  answered one guard earlier ([labels-and-state.md](labels-and-state.md#late-generation-state)); what never happens
  is stepping aside, since the pickup path below would greet a cancelled cycle as new.
- **Output**: the cycle cancelled once, obligations settled or retried (with the same `late_cleanup` /
  `late_failure` records the terminal emits, bounded the same way), no consumer written to or commented on, the
  owner moved to `rejected` once nothing is owed, OR a no-op.

## `_handle_implementing` (label `workflow:implementing`)
- **Trigger**: each tick while the label is `workflow:implementing`.
- **Input**: issue + comments + pinned state.
- **Internal flow**: a `retry_cap` park whose sentence was never said is replayed at entry, ahead of every step below
  (`_replay_owed_notice` — see [the retry budget](labels-and-state.md#the-retry-budget)); it says what the park is
  for and writes, and the tick carries on.
  0. **External-merge / closed-PR / closed-issue short-circuit.** `_pr_terminal_stops_the_tick` decides both
     pull-request endings off ONE guarded reading: a merged PR flips to `done` (`merge_method="external"`), and one
     somebody closed *without* merging flips to `rejected`, emitting `pr_closed_without_merge` and cleaning up the
     branch. `_finalize_if_issue_closed` behind it flips a closed issue to `rejected` and emits the same event +
     cleans up the branch only when the linked PR is also closed (an open PR with a manually-closed issue is left
     alone for operator salvage). The closed-PR ending is the arc `in_review` and `fixing` have always had inline,
     lifted out for the stages that carry none — `implementing`, `validating` and `documenting`: a closed PR leaves
     the ISSUE open, so nothing else here sees it, and the size gate below would measure the committed candidate
     again and push it, opening a second pull request since the first is gone, while the other two would spawn a
     reviewer or a docs agent over work a human has rejected. Both come off one fetch rather than a helper each
     because two fetches are two moments: a merge landing between them reads open to the first and merged to the
     second — which a close arc is right to ignore, while the stage runs anyway. `_finalize_if_pr_merged` keeps its
     own single-ending form for the umbrella / blocked aggregation, where a failed fetch reads as no merge and the
     parent parks over the closed child. For the stages, a fetch that FAILS writes nothing and falls *through* — the
     tick carries on to the stage — because nothing about a failed read says which ending, if any, it was hiding, and
     answered as one every issue whose remote blinked would stop advancing; the closed-issue terminal behind it is the
     one that defers the whole tick on its own failed read, so a transient failure cannot label a merged-PR issue
     `rejected`. On `implementing` the PR terminals are reached only past the plan question, which two records answer —
     and on that stage the one reading serves both, because what tells a plan from a delivery is the PR's **head** while
     what the terminals decide on is its **state**. Taken from two fetches those are two moments, and a head a human
     moved in between has one snapshot classified and another ended. A live `discussion_plan_path` says the recorded PR
     is the `discussion` stage's plan whatever its head is now, and it is asked *ahead* of the reading and costs nothing
     — the handoff below retires that record durably before anything spawns, so nothing here has pushed yet and a head
     that moved is the humans editing the design they are agreeing to (a corrected plan, a base merged into the
     branch), not work having landed. Past the handoff `discussion_plan_sha` answers, off the same reading the
     terminals use: it is the head that PR was on when the handoff took it — snapshotted there in the path record's
     place, so an amendment the humans made is not read as an implementation by the tick after. A recorded PR still
     on that commit is the plan, and one whose head has moved is this stage's own push. Neither may finalize as work
     having landed while it is still the plan. That read has three answers, not two — a PR that could not be read
     ends the tick where it happened, unfinalized and unspawned, *where the record makes the head the answer*: with
     `discussion_plan_sha` standing there is no telling the plan from a delivery, and neither answer is one to
     guess at. Where no such record stands there is nothing for a head to settle, so a failed reading falls through
     exactly as it does on `validating` and `documenting`.
  1. Awaiting-human resume: on a new human comment past `last_action_comment_id`, resume the dev session via
     `run_agent(dev_agent, ...)`. A `retry_cap` park is the one awaiting-human state this road never sees: the
     spent-budget bullet below owns the tick before it, because a resume is not a fresh spawn and the daily spawn
     budget does not charge it — the lifetime ledger does, like every other process start — so any reply at all would
     take that park down and hand the issue an unbudgeted session. The full spec persisted
     in `dev_agent` is re-parsed via `_read_dev_session` and
     reused; flipping `DEV_AGENT` in env does not migrate in-flight issues. An issue with no `dev_agent` pinned has no
     session to resume: the reply opens a fresh conversation under the configured spec, which the resume pins before
     it runs (`session._pin_dev_command`), dropping a `dev_session_id` that stood with no command first. When parked on
     `agent_timeout` with **no** new reply (the `implementing/parked_replies.py` cut the resume delivers from, so our
     own recorded notice, a pasted marker, or an answered `add-agent-runs` does not count), first attempt
     `_try_recover_implementing_timeout_park`
     (the implementing counterpart to validating's transient-park recovery): on a clean worktree whose HEAD advanced
     past the persisted `pre_implement_sha` **and carries commits `<remote>/<base>` does not**, clear the park and
     hand the recovered commit to the shared committed-work seam — the same one a finished run publishes through, so
     it is measured by the size gate and only then reaches `_on_commits`; otherwise stay parked silently. Both readings
     are taken, because the watermark says the checkout MOVED and not what it moved to: the commonest shape of this park
     is a run killed before its first commit, whose branch carries nothing of its own, so any advance of the base
     fast-forwards the checkout straight onto the new tip and the difference appears with no developer having written a
     line. Published on that reading, the issue gets a branch and a pull request with no diff in them. The pre-tick
     refresh freezes a branch parked like this so the rewrite does not happen at all
     ([labels-and-state.md](labels-and-state.md#base-refresh)); the base reading is what answers for a rebase it did not
     perform — an operator's, another process's, or one from before that freeze — and it fails closed, as does a
     watermark that names no commit (the park writes `""` when the pre-agent head could not be read, and every readable
     head differs from that).
     A recovered commit is not exempt from the gate: nobody read the run that made it, and publishing around the
     measurement is exactly how an oversized candidate would reach a branch and a pull request unadjudicated. This
     recovers a clean
     commit a descendant the timeout cleanup raced finishes *after* the park is recorded (the observed `#77` shape:
     commit timestamp landed after the timeout event) without needing a human "push it" comment. A real human comment
     takes precedence and drives the normal resume.
     - **A spent spawn budget** (`implementing/retry_cap.py`'s `_park_owns_the_tick`, the question
       `_handle_parked_continue_command` opens with — so ahead of the classifier below it, and ahead of the drift
       check and the resume, but BEHIND every step of the preflight above: the terminals still finalize a merged
       pull request or a closed issue over a parked one, and a `paused` / `backlog` issue never reaches a handler at
       all). Once the tick does reach it with `awaiting_human` + `park_reason=retry_cap`
       standing, this park owns it: nothing under this stage can pay for a spawn, so the tick returns having
       written nothing and said nothing (the sentence was said when the park was taken, and is replayed at stage
       entry until the thread carries it), reporting the refusal as one `retry_cap` audit record with
       `phase=standing`. Neither the clock reaching the end of the 24h window, nor a comment from outside
       `ALLOWED_ISSUE_AUTHORS`, nor words that ask for nothing lifts it — the first two answer nobody and the third
       is guidance for a developer this issue can no longer pay to run. The one reply that does is a **trusted
       `/orchestrator continue`**, looked for anywhere in the unread batch and taken with whatever else its comment
       carries: a decision that arrives with an explanation is still the decision, the explanation reaches the fresh
       spawn through the implement prompt's own comment context, and a refused tick consumes nothing — so a rule
       wanting the command alone would let one "on it, give me an hour" sit unread above the watermark refusing
       every command written after it. A park that still owes its notice is held ahead of all of that
       (`retry_hold._park_is_explained`): a delivery whose post came back with an id moves the response boundary past
       everything written under the old sentence, and while the notice is owed a command on the thread may predate the
       question, so buying an attempt with it could also clear the notice the human was owed. What the command buys is
       what `_grant_continuation` grants: one attempt (`retry_cap_continued`), a window reopened at that moment, and
       the park cleared with its stage and notice. The batch it was read out of is consumed in the same durable write
       that lifts the park — read again next tick it would buy a second attempt nobody asked for — up to the last
       TRUSTED comment, so an untrusted one above it stays unread for the next tick to filter out again. The
       tick then carries on to the fresh spawn below, which spends exactly that attempt. While the grant is unspent
       that spawn is the ONLY agent run this stage will make: the body-edit resume stands down for it (see the drift
       routing above), since a resume passes no gate and would leave the attempt on the issue with a run already
       made against it — and the grant is durable, so a process that dies before the spawn comes back owing the same
       one. The same write retires the pinned dev session (`_drop_poisoned_dev_session`, keeping `dev_agent`), because
       a fresh attempt is what was bought and nothing downstream can be relied on to make it one: `_spawn_implementer`
       replaces `dev_session_id` only when the run hands an id back, so a run that returns none would leave the
       transcript the cap stopped pinned for the next human reply to resume. The gate asks the same question again
       for **every** spawn a grant pays for (`spawn._charge_fresh_spawn`), because that write is not always the one
       this spawn follows: a process that dies before it comes back to an unparked issue still owing the attempt,
       and the budget is shared, so an issue can reach this spawn carrying a grant taken out on a `decomposing` park
       with a `dev_session_id` from an earlier cycle still on it. Nothing on either road touches the
       candidate, the pull request, or the late generation. `workflow:decomposing` holds the same park the same way,
       against the three roads it has instead of these
       ([its handler section](#_handle_decomposing-label-workflowdecomposing)). See
       [the retry budget](labels-and-state.md#the-retry-budget).
     - **`/orchestrator continue` operator command** (`_handle_parked_continue_command`, run BEFORE the drift check so
       the bare command is never mis-read as requirement drift). On a retryable session-failure park (`park_reason` in
       `_CONTINUE_PARK_REASONS` = `agent_silent` / `agent_timeout` / `agent_execution_failed`) a content-free continue
       retries the dev intentionally (`_retry_parked_dev_session`): the command watermark is consumed, the session is
       resumed on a
       neutral retry prompt — NOT the bare command text, so the dev is grounded on its transcript (or, once
       `_resume_dev_with_text` rotates it, a fresh respawn preamble quoting the classifier's frozen conversation less
       the commands) rather than the nudge — and the result disposes
       through the normal commit / timeout / question paths, with no "issue body changed" notice. If the failed run
       already committed work before parking — an unfinished-command run parked `agent_execution_failed`, or any run
       an account quota stopped, parked `agent_silent` — and that park kept its floor, on the terms
       `parks._mark_retryable_park` sets, its tip must be neither `pre_implement_sha` nor the tip the branch inherited;
       when an intentional retry returns a valid `REPORT: READY` outcome with no HEAD change, that clean ahead-of-base
       commit taken as the failed run's is published through the normal report, size, push, and PR gates, clearing
       `pre_implement_sha` and `park_reason`. A park needing a real
       answer (any other `park_reason`) consumes the command and posts a refusal (`_refuse_parked_continue`) once, then
       stays parked (no per-tick loop). The size gate's own `late_measurement_failed` park is answered one step
       AHEAD of that classifier by `implementing/late_candidate_recovery.py`'s
       `_try_recover_late_measurement_park`, reached through the ordered recovery dispatcher,
       because what failed there is a READING rather
       than a session: a content-free continue re-measures the recorded pair and re-publishes through the same seam,
       and no agent is spawned — the developer that produced the commit finished long ago. A worktree that is gone
       leaves the park exactly where it is rather than measuring something else, and guidance carrying real words
       falls through to the ordinary resume. A comment carrying the command *alongside* genuine guidance falls
       through to the
       normal drift/resume path so the guidance drives the dev (`_continue_command_action` returns `passthrough`). The
       classifier and parser live in `workflow/engine/messages.py` and the refusal in
       `workflow/engine/park_watermarks.py`, beside the bounded walk it ends on; `_handle_fixing` shares the parser and
       `_handle_documenting` the classifier and refusal. A bare continue is also dropped from
       `_compute_user_content_hash` (see above).
  1. **Every park the size gate takes** (`implementing/late_recovery.py`'s `_recovers_a_late_park`, asked ahead of
     the reconciliation below it, ahead of the continue classifier, and ahead of every spawn). Three parks come
     through this one owner and none of them is a park a human can talk their way out of: one owed another READING,
     which the bare continue below asks for; one owed another LOOK at the checkout, which is the handoff's own park
     and says nothing until the worktree is back on the approved commit; and one owed a DECISION nothing but
     `/orchestrator authorize-oversized <commit>` can be. On all three the work is committed already, which is why
     they are answered here rather than inside the spawn: the road below would buy a second developer run for an
     implementation the first one finished. Each hands its answer to the same committed-work seam a finished run
     publishes through, so a recovery reaches exactly the outcomes a fresh disposition does — published, held, or
     parked again with the reason it fails for now — and decides nothing the gate would have decided. None of them
     CREATES a park; the third one is taken by the reading itself, on an oversized candidate whose exemption has no
     operator authorization behind it.
     - The third is the one every poll reaches, and what a poll costs is what the thread says — the command is acted on,
       guidance falls through to the ordinary resume, and a thread nobody has written on is held where it stands.
     - A checkout the seam would REFUSE stops that road before the seam and holds silently, writing nothing: the
       seam parks under a reason of its own and its notice moves the watermark past whatever it finds, which here
       would take this park's reason off and consume the command still standing, so the operator who fixes the
       worktree would be asked to authorize the same commit a second time. So `late_authorization_recovery` asks the
       seam's own
       questions first — the worktree on this host, its tree provably carrying nothing loose, its head the commit
       the park is about — and the commit it proves travels ON the work handed over, so the gate holds its own head
       read to it rather than to whatever landed in the writable window between the two readings.
     - What the seam does anyway is held across the call on the RECORD rather than in the frame that made it
       (`implementing/late_rollback.py`, `late_held_authorization_park` with the park's reason and watermark, and
       `late_held_authorization_command` for how far the reading behind the command got). Both are written before
       the call and read back after it, and the one question asked is whether the PUBLICATION happened — the write
       that moves the label out of this stage is what spends them, so a record still carrying them is a call that
       never reached it, and a process that died inside the seam is put back by the poll after the crash.
     - The sentences that seam posts carry a **receipt** recorded before each goes out, so one a crash stranded on
       the thread is attributed to this stage rather than read back as somebody's guidance and answered with a
       developer run (`implementing/late_authorship.py`, repairing the ledger ahead of this routing and never
       moving the watermark). Full field-by-field semantics:
       [labels-and-state.md](labels-and-state.md#pinned-state).
  1. **A frozen candidate with no park beside it** (`_holds_unreconciled_candidate`, asked before anything
     spawns). A tick that recorded the `measuring` pair and died before counting or parking it leaves nothing on
     the issue saying the workflow is waiting. On the host that froze it the next tick simply measures again; on
     a rebuilt one the checkout comes back at base, the recorded commit is nowhere in it, and the ordinary flow
     would pay for a SECOND developer over work the first one already finished. So the record is reconciled
     first: the worktree has to be there, both ends of the pair readable in it, and the checkout actually ON the
     recorded candidate — a host without the checkout or without the candidate parks (`late_measurement_failed`)
     asking for the worktree rather than for another run, while a recorded BASE a fetch did not bring back spends one
     of the readings this pair is allowed to lose and stops the tick saying nothing until that bound runs out.
     The head is proved because no developer ran here: unlike a fresh disposition, where
     a head past the record IS a resumed developer's new commit, a moved checkout on this path is one somebody moved,
     and measuring it would answer the size question about a commit nobody froze while discarding the record naming
     the real one. Past all three the tick finishes what the crashed one started, over that exact pair.
  2. Otherwise ensure a per-issue worktree at `<WORKTREES_DIR>/<owner>__<name>/issue-<n>` on branch
     `orchestrator/<owner>__<name>/issue-<n>` (the slug-namespaced branch keeps two RepoSpecs sharing a `target_root`
     from colliding on the same `orchestrator/issue-<n>` ref). The branch is the one the live resolver answers, and a
     record naming no branch it may use stops the tick here with nothing created, charged, or run
     ([branch refusal](labels-and-state.md#branch-refusal)). A worktree already at the path is first proven the issue's
     own -- a worktree of the clone on that exact branch -- and refused whole otherwise, whatever it carries. The
     issue's own worktree with commits ahead of `<spec.remote_name>/<spec.base_branch>`, pushed or not, is reused (crash
     recovery). For one with none, or whose count failed, a forced removal is attempted and its result is not read; a
     malformed count ([`commit_counts._commit_count`](../../orchestrator/git/commit_counts.py)) raises with the
     worktree kept. The creation that follows takes the local branch as it stands, or a new one from
     `<spec.remote_name>/<spec.base_branch>` where the clone has none, on the short-name condition that step 6 of
     [`_handle_resolving_conflict`](#_handle_resolving_conflict-label-workflowresolving_conflict) gives.
  3. If the worktree already has commits (recovered), skip the agent and dispose them as a finished run would be —
     through the committed-work seam, so the size gate measures them before anything is pushed — unless those commits
     are the ones a read-only relabel just certified (`read_only_baseline_sha` still equal to HEAD), which is a branch
     the issue arrived carrying rather than a run to finish, so the implementer spawns normally. That is a comparison,
     so a HEAD that could not be read spends nothing
     ([what an unread head would otherwise republish](labels-and-state.md#pinned-state)): a baseline stands until
     something SHOWS the branch has moved off it. The road with no baseline is deliberately untouched: there the commits
     are taken as a previous run's whatever the probe says and whoever left them, since refusing them would buy a second
     developer over an implementation the first one may already have finished.
  4. Else gate the run on the per-issue retry budget (`MAX_RETRIES_PER_DAY`, default 3); a 24h window opens at the first
     counted spawn. Only fresh spawns count. An exhausted budget parks the issue durably as `retry_cap`, and that
     park is asked before the cap and the window both, so the notice that asked for a human is not answered by the
     clock or by a retuned cap. An issue a continuation has bought attempts for is answered from those attempts and
     from nothing else, so the spawn this step allows on that road is the one the human paid for — and the pinned
     dev session is retired here as it is charged (`_charge_fresh_spawn`), since what the human bought is a fresh
     conversation and this step runs on grants the tick before it did not take out. See
     [the retry budget](labels-and-state.md#the-retry-budget).
  5. Else build the implementer prompt (issue body + recent comments + "commit, do not push"), persist `dev_agent`
     BEFORE invoking `run_agent` (`session._pin_dev_command`, which first drops a `dev_session_id` standing with no
     command, so an ID-less run cannot leave it to be resumed under this one), then spawn through the bounded developer
     run coordinator (`_coordinate_developer_run`). A parent an ordinary split left no umbrella is handed that split's
     `split_rationale` too, read off its own pinned record and quoted in an attributed section between the body and
     the bounded thread excerpt, so the residual scope reaches the developer however far back the split summary sits
     — as it reaches any fresh session that later replaces this one (see
     [a split parent's own pass](../workflow/roles.md#session-lifecycles)). An initial AGY run that leaves an active
     command and no edits or commits is resumed in the same worktree with a command recovery prompt without a human
     reply. Only a recovery that completes its command may proceed to ordinary commit or publication disposition;
     repeated premature exits park retryably as
     `agent_execution_failed` rather than `agent_question`. The daily fresh-spawn gate is charged only once for the
     original fresh spawn, while every process consumes the lifetime agent-run ledger. Non-AGY backends (Codex,
     Claude) and completed runs are untouched. Pause, timeout, shutdown sweep kill, and run-limit refusals stop
     recovery, as does an attempt whose accounting stayed unresolved (`AgentResult.unaccounted`), and so do a run that
     names no conversation and one that hands back a conversation retired as failed (`dev_session_retirement`), whose
     id the post-run pin refuses too. So does an exhausted account quota, whatever
     unfinished steps sit beside it: every attempt the coordinator makes -- this spawn and its continuation alike --
     is asked as it returns (`quota_retirement`), and the conversation a quota stopped, or the one the attempt
     resumed where the failure names none, is retired through the record's guarded commit before the result reaches
     this step's post-run pin or any disposition below, a commit's publication included. A retirement that commit
     will not land holds the tick as the `paused` branch below does, its state withheld from the whole-state writer,
     and refuses every developer launch on the issue after it -- uncharged, as the run circuit refuses one -- until a
     later reading lands it. The spawn is refused the same way, before it runs, where the host will not arm the quota
     retirement record it would owe a stop from, or where that record names no retirement a poller can land
     ([the record](../state-machine.md#_handle_implementing-label-workflowimplementing)); the attempt that leaves an
     arming unsettled is never held by it, its disposition and publication going on.
     The first implementation, an awaiting-human resume, and an `/orchestrator continue` retry each freeze their road
     before the launch (`implementing/completion_roads.py`): the route, the requirements the run is handed, the input
     its prompt delivers -- the thread stretch the spawn quoted and an edit it answers, the reply batch, or the
     commands a retry consumes -- and the checkout, branch, and head it runs from. A retry hands its conversation no
     requirements, so its road freezes the baseline the issue records, which the run's report is stamped with
     uncaptured too: an edit beside the command stays owed to the drift resume, its report left owed rather than
     published as that edit's answer, and a held return beside it is retired on recovery as past the issue's
     requirements. The coordinator asks it of every attempt once that attempt's hold is decided, held or not -- its
     quota retirement, an accounting left unsettled, and the live-pause reading, each asked only where none before it
     held the tick: one that finished on its
     report is captured whole as the issue's pending `developer_completion`, owning that field alone, where the
     capture is not refused for that report or for room on the comment. Once it lands, a live hold,
     a lost write, or a restart cannot discard it. An incomplete Antigravity exit or a poisoned conversation's failure
     is accounted and never captured, while the continuation or fresh retry behind it is captured on the same road,
     with its own prompt and the command that ran it. A capture sent and never confirmed, or answered over a comment
     that moved, holds the tick as a pause does, and every developer launch is refused, uncharged, while a capture
     nothing has decided stands -- a handed-off one whose delivery a failed push left unbound excepted, which a later
     capture carries, superseding that delivery with its own report once handed on. The ordinary disposition hands
     the capture on: where the run's report is recorded, it is transferred into `developer_report_delivery`, with what
     the tick settled -- the session, the delivered input, the park it answered -- riding that very commit, so a lost
     process leaves both or neither and nothing is settled twice (`implementing/captured_report.py`).
     A transfer refused for the report itself withdraws the capture and records or parks the run as ever, and a park
     that hands the report to nobody -- a run that committed nothing past where it started, a tree no push may
     publish -- withdraws it first. While a report a capture handed off is owed, the size gate holds the head to the
     commit that capture reported on (`captured_report.captured_source`), as a constraint beside whatever candidate
     its caller names -- on the run's own tick, its recovery, the restart shortcut after either, and a recovery that
     re-measures a recorded candidate alike -- so a checkout something moved off it, or a record naming another
     commit, parks before anything is measured, pushed, or opened, rather than publishing a commit the binding would
     then refuse the report on. A reviewer's change request hands its fix through two resumes that freeze a road of
     this same shape -- the run its handoff launches
     ([`_handle_validating`](#_handle_validating-label-workflowvalidating) step 6) and the fixing stage's resume of
     that round on the validating route
     ([`_handle_fixing`](#_handle_fixing-label-workflowfixing)). So does the session resume a requirements edit buys,
     on this stage and on every review and conflict stage, on the drift road
     ([user-content drift](#user-content-drift-detection)); here its disposition (`implementing/drift_disposition.py`)
     withdraws the capture before an `ACK:` or a question hands the report to nobody. Documentation passes, conflict
     resolutions, and every other resume freeze no road.
  6. Branch on result:
     - `interrupted` (shutdown sweep killed the run mid-flight) → ignore the partial result and return WITHOUT writing
       pinned state, so durable GitHub state stays exactly as the prior tick left it and the next process retries.
       Precedes every branch below and applies to both the awaiting-human and user-content-change resumes. Never posts a
       HITL question, consumes `awaiting_human`, or advances a watermark. An Antigravity cancellation with no signal
       behind it whose failure record names the exhausted quota is not one: the CLI stopped itself, so it reaches the
       branches below and parks as a session limit rather than leaving the issue unparked for another run.
     - `paused` / `backlog` applied mid-run → same short-circuit as `interrupted`: return WITHOUT writing pinned state,
       so no PR opens, no relabel, no park, no watermark bump -- the writes already made being the retirement of a
       conversation an account quota stopped, landed alone as the run returned, and the capture of a report it
       finished on (step 5); a retirement or a capture that would not land holds the tick through this same branch.
       `_paused_during_agent_run` re-reads a FRESHLY fetched issue (`gh.get_issue`) because the dispatch-time skip only
       saw the pre-run labels, and that first reading is the answer whatever a later fetch sees. Applies to the fresh
       spawn, the awaiting-human resume (including the pre-disposition `_resume_dev_with_text` poisoned-session retry),
       the `/orchestrator continue` retry, and the user-content-change resume. The committed work stays on the branch:
       under a captured report the dispatcher's recovery takes it up once the label is removed, with no developer run
       ([the captured-completion recovery](#the-captured-completion-recovery-every-dispatch)), and a run that reported
       nothing republishes through step 3's recovered-worktree path, held there for its report. An attempt whose
       accounting stayed unresolved
       (`AgentResult.unaccounted`) takes this same branch: the coordinator answers it `paused`, with no poisoned-session
       retry or command-recovery continuation behind it, so every developer resume on a later stage holds on it as it
       does on a live pause.
     - `timed_out` → dispose on whether the head moved onto committed work, which requires command completion
       (`not unfinished_steps`) and two readings (`_timeout_left_commits`): HEAD advanced past the pre-agent SHA
       snapshot **and** the branch carries commits `<remote>/<base>` does not. A clean advance that passes both
       goes through the same committed-work seam — the size gate, and `_on_commits` past it — exactly as a normal
       completion (a clean commit produced just before/around the kill is **not** stranded behind `awaiting_human`);
       an unfinished command or a run leaving nothing parks (`agent_timeout`) with `pre_implement_sha` persisted for
       step 1's next-tick recovery, and a commit over a tree not provably clean takes the tree parks below — unless an
       account quota stopped it (`_is_session_limit`), which takes `_on_question`'s session-limit park instead whatever
       the clock said, as the user-content-change resume's timeout does too. Neither reading answers alone. The
       pre-agent SHA (`prepared.before_sha`) is what tells a head that moved during the run from commits already on the
       branch, which `_has_new_commits` cannot (it only compares to `<remote>/<base>`, which a branch can arrive at
       this stage already ahead of); `pre_implement_sha` keeps it for step 1. And
       `_has_new_commits` is what says the head moved onto WORK rather than onto the base — an agent that rebases or
       resets mid-run, its own `git pull`, or another process across an hour-long run moves the checkout with nothing
       written, and read as a difference alone that publishes the base branch as an empty PR. Step 1's recovery asks
       exactly the same pair, over the base a rebase between two ticks left.
       Both readings are COMPARISONS, so both ends have to have been read at all, and either missing parks
       (`_attributable_run`, shared with the clean half). `_head_sha` reports its own failure as `""` — the one value
       that cannot be a commit — so an unread end differs from every commit there is, and on a branch that was
       already ahead of base (one a read-only relabel certified, one a size-gate park left a candidate on, one a
       human's guidance resumed a developer over) that difference publishes work the run never made.
       (`_on_commits` clears the spent watermark + stale reason on publish, `agent_silent` included.) Pairs with the
       hardened `process_groups.terminate_process_group` (SIGKILLs surviving descendants after the leader exits) so a
       build grandchild cannot keep committing into the worktree after the timeout is recorded.
     - new commits + clean tree → the **late size gate** first (`implementing/late_gate.py` and the
       `late_records` / `late_freeze` / `late_evidence` / `late_verdict` / `late_parks` owners under it, plus
       `late_authority` for whether an adjudicated commit has a human behind it and `late_consent` / `late_command`
       for the `late_unauthorized_exemption` park an oversized one without one takes,
       whose standing form the recovery above routes on every poll), the
       one seam
       all three committed dispositions publish through — a run that finished, a timeout that had committed, and a
       branch a crash stranded. With `DECOMPOSE=on` the candidate is proved to be a commit this host holds, the base
       is frozen from what the *remote* says the branch is at, and both are persisted with `late_phase=measuring`
       BEFORE the diff is counted, so a tick that dies over the count comes back to the same pair rather than to one
       re-derived from a branch that has moved. Strictly more than `MAX_ADDED_LINES`
       ([`../configuration.md`](../configuration.md#cadence-and-budgets)) added lines routes the issue to
       `workflow:decomposing` with nothing pushed and no pull request opened; at or below it publishes as below and
       the generation is dropped, leaving `late_retired_cycle_id` so the next candidate cannot answer to the same
       cycle number. Four commits skip the measurement because this workflow already decided about them, each
       named exactly and only by its own record: the one an authorized settlement accepted (`late_exempt_sha`,
       which an adjudicator's own `single` never writes -- that parks for the decision) *and* an operator
       authorized (the `late_override_*` group, whose recorded pair is fingerprinted again here and held to the
       digest it carries — an exemption alone is half a bypass and goes to the ordinary reading), the one the
       gate approved and has still to push (`late_approved_sha`, only where its `late_approved_basis` reads as one
       of the gate's own -- `reading` or `unmeasured`; a debt resting on an operator's gesture, or on no basis this
       build can read, absent and `null` included, is measured unless that exemption and its authorization prove
       out), the one this stage already pushed
       (`implementing_published_sha`), and
       the one an open pull request this call froze is already standing on, where the push would move nothing and
       only the bookkeeping behind a publication that has happened is owed. None of the four crosses between issues:
       a child of a split is a separate issue whose pinned comment carries its `late_ancestry_*` group and no record
       that skips a reading, so the slice it commits is measured here like any other candidate — the frozen base
       against the commit being published, across implementation, tests and documentation alike, over however many
       commits the slice took — and the addition budget stated on its body is not something this gate reads at all.
       So does every candidate while `DECOMPOSE=off` — except
       one this issue has a recorded generation for *that same commit*, one it owes a push for, and
       one **answering a reading the gate itself recorded**. A generation naming some OTHER candidate is one a
       resumed developer's fresh commit has moved past, and the fresh commit is new work: published untouched with
       the switch off, named against the checkout like every other switched-off push, and the superseded record
       retired rather than left over a commit nothing will publish. The approval holds the switch back for the
       commit it *names* and no other, so the
       switch is asked twice: once at the door, and once past the proof, where a head that is not the approved commit
       is a resumed developer's new work and bypasses as new work does. The publication drops the stale approval on
       its way past, since a debt recorded for a commit nothing will push freezes the branch and parks every later
       tick asking for it back. A tick answering a reading a previous one recorded (a park a human answered, a
       frozen pair a crash stranded) is never new work, whatever the record says, and reading one as new work is the
       switch failing *open*, publishing the very head whose reading somebody asked for. The switch decides what
       ENTERS the gate; it does not answer a question the gate already asked, nor anything already in it.
       That exemption is *narrower* than "no developer ran": a base rebase, a conflict resolution, a divergence
       publish, and a recovery push are each taken with no agent behind them and are each a commit nothing on the
       record asked for, so with the switch off they publish unmeasured like every other fresh candidate. Reading the
       wider fact as the exemption is the switch failing *closed*, measuring the work an install that turned the gate
       off asked to be left alone and routing a pull request nobody grew into an adjudication it never opted into. A
       recorded candidate
       is proved before anything else, and the current head is never a substitute for it: a host that cannot peel
       that object parks under either switch setting, and a recorded base is retried by asking for that exact object
       rather than by re-reading a remote whose branch has moved on. A reconciliation stays bound to that pair for
       the whole tick — it proves the head against the record before it starts and the gate reads the head again, so
       one that differs on the second reading is a checkout something moved mid-tick rather than a run's output, and
       it is refused under either switch setting instead of being measured or pushed — refused before it is asked
       whether it is readable, since a head that moved onto an object this host cannot peel still names one, and a
       name handed on is what the park downstream would record in the recorded pair's place. A reading that could
       not be taken is never a small candidate: it emits `late_failure` carrying `measurement_failed` — for every
       refusal, under a minted identity where no generation exists yet or where the recorded one is not one a sink
       may carry (a damaged identity would otherwise emit nothing, and one naming another issue would file this
       issue's failure over there) — parks `late_measurement_failed`, and keeps the pair it froze for the retry.
       The record names the step as well as the family: a refusal that WAS a reading carries the
       `MeasurementFailure` it stopped at and the line that step wrote, while one that reached no reading — a pinned
       record too damaged to act on, a debt no push can pay, a receipt group that does not read back whole, a
       receipt whose own publication could not be shown — carries the family alone, since those say what they
       are in their own words rather than in the measurement vocabulary.
       The two steps that name the TRANSPORT rather than the work are the exception, and only for as long as the
       bound allows: a base the remote would not answer for (`base_unreadable`) and one a fetch did not bring back
       (`base_absent`) clear themselves, so the first three consecutive misses on one pair write the pair and the
       incremented `late_measurement_miss_count`, emit the same typed `late_failure`, log at WARNING and stop —
       leaving no `awaiting_human`, no `park_reason`, no comment and no recorded step, so the next tick re-enters
       that exact pair with nothing spawned — and only the fourth parks and mentions a human, recording in the same
       write the `MeasurementFailure` that mention names. Every mention this gate makes is made ONCE PER THING THERE IS
       TO SAY, whatever the cause: a reading the post-publication reconciliation retakes over a park already standing on
       that pair is held silently where it stops at the step `late_measurement_failure` already names, and is announced
       once, taking that field's place, where it stops at a DIFFERENT member
       ([late generation state](labels-and-state.md#late-generation-state)). No miss is counted for either; the bound is
       spent. Every
       notice a refused reading makes, on either road, names the member and explains it in a line written for the
       operator — which of a remote, a token, a throttled request, a checkout, or a planted attribute file they are
       looking at, and, for the remote read, the fetch and the two diff steps, the `orchestrator.git_plumbing`
       channel their invocation is logged under — with whatever the failing step wrote for itself, scrubbed, carried
       up beside it.
       The hold is keyed on a human still WAITING — the latch, since a resume consumes it and leaves the reason
       standing — and on the pair the park was taken over. A park failing either test is spent: a fresh candidate,
       which is what answering the park with guidance produces, retires it and starts its own bound, in the same
       durable write that records that candidate: nothing says which commit a park was taken over, so a park left
       behind by one would be read as the fresh pair's own by every tick after it. A base that IS reached
       ends the run of misses in the write that records the pair — the count and only it, since reaching the base is
       not the last step a reading can stop at and the member beside the count says what the thread was told. That
       member is dropped, with the count, by the verdict a reading that HAPPENED settles. The park is retired by that
       same verdict rather than on the way into the gate, since entering it is not answering the
       question the park was taken for and a retirement there would leave an issue durably unparked whose next
       reading can miss again. Every other member parks on its FIRST miss, because a second reading of a candidate
       this host does not hold, or of a diff nothing here can pin, comes back with the same answer — and a reading
       retaken past that park is held silently by the same guard, since the answer it comes back with is the one the
       notice already named. Which readings there are to hold is decided by the road the pair was frozen on, and
       this seam is the one that retakes none by itself: a park taken here owns every tick until a trusted bare
       `/orchestrator continue` arrives, and that command clears the latch and the reason before the pair is
       re-measured, so its own miss is answering a human rather than repeating a sentence and is said out loud.
       The silent hold is the post-publication road's, where the reconciliation ahead of every handler re-enters the
       pair once a poll with nobody asked.
       Which is a pair whenever one can be established at all: a revision that resolved and would not peel comes
       back carrying the id it resolved to, and that id is recorded with the park, so the retry asks for that exact
       object and the reconciliation ahead of the next spawn proves it. A revision that would not resolve names
       nothing, and there the park itself is the record — its bare continue is refused rather than answered, since
       what a retry would take is a *first* reading of whatever the checkout points at by then and nothing ties that
       head to this issue; the way on is guidance, which resumes the developer. Either way the park holds the branch
       out of the pre-tick base refresh until it is answered, or a rebase under it would leave both the exact-pair
       retry and the refusal with nothing to be answered from.
       A count already on the record is acted on only once its identity is whole too: the domain's record gate has
       to accept the cycle, generation, and root, and `late_current_issue` has to name this issue, since a reading
       taken over there is not this issue's answer.
     - past the verdict, the same rule covers the publication the gate licensed. The write that approves a candidate
       records it as `late_approved_sha`, and the checkout is proved to be ON that commit before any later tick
       spawns or republishes — the object alone outlives the branch, so a checkout reset on the very host that made
       the commit still holds it — which is what stops a rebuilt or reset one being published, or being handed to a
       second developer because it reads as a branch with nothing on it. It is a floor as well as a proof: a run
       resumed on top of it is judged against `before_sha` too, so an agent that answered with a question rather
       than an implementation parks that question instead of having the commit it was asked about published. And it
       is spent durably BEFORE the relabel to `validating`, because past that label implementing never sees the
       issue again and a stranded approval would freeze the branch for the rest of its life. Ahead of that write, the
       moment the pull request is known — before one this tick opened is announced, and before the report is bound — a
       durable write records which commit the push carried (`implementing_published_sha`), the head it replaced
       (`implementing_published_lease`, empty for an initial publication, which froze none) and the pull request it
       went onto (`implementing_published_pr`, which is the only write that can name one here, since `pr_number` is the
       relabel's), for the effects that can fail on their own: an announcement, a report or a relabel GitHub would not
       take or never answered, or a process dying in any of them, leaves the issue implementing with its branch pushed
       and its pull request open, and the record is what has the next tick hold to that pull request and land the label
       rather than re-decide a published branch or open a second one. The head rides along because the receipt is never
       cleared and so cannot date itself — read alone it vouches for any pull request somebody later rewound onto the
       commit it names. That commit is decided once, ahead of the push, and is what the push is named against —
       where the gate proved one it is that, and where it did not the checkout names it — so the push, the receipt,
       and the proof taken once the pull request is open are all about the same commit. A checkout that cannot name
       one at all publishes nothing and parks (`late_candidate_moved`): a push named against nothing sends whatever
       the branch has become by the time git runs it, records no receipt, and leaves both proofs around it with no
       commit to hold the checkout to, so every guarantee here is off at once. The pre-push half is durable
       as `late_approved_sha`, and the proof past the pull request is the second half of the moved-checkout refusal:
       the worktree is writable while those requests run, and one that moved is parked rather than handed to review,
       with the publication left standing. Both boundaries ask about the TREE as well as the head, because loose work
       can appear with `HEAD` never moving — so every proof about the commit passes over it, while the checkout the
       handoff passes on, which the reviewer reads, is no longer the thing that was measured. A tree
       that is dirty, or that `git status` could not report on, is parked as `late_candidate_moved` exactly as a
       moved head is: before the push nothing is published, after it the branch and its pull request stand and only
       the label is withheld. See
       [`../workflow/roles.md`](../workflow/roles.md#the-size-gate-a-committed-candidate-passes).
     - new commits + clean tree, past the gate → `_on_commits`: push branch, open PR (or reuse an existing open
       one), comment
       `:sparkles: PR opened: #N`, publish the developer report onto that PR, then set label `workflow:validating`
       (the docs pass runs only as the final-docs handoff after approval). A new PR's body is `Resolves #N`, the pinned
       dev session, plus the supplied result's message, if any, wherever no report of the issue's is owed or settled,
       since that report is then the authority. A reused PR is only known to be open on the branch — most sharply, an
       issue relabeled out of `discussion` arrives with its plan PR open on the very branch these commits went to —
       and its description is **never rewritten**: GitHub offers no write that cannot overwrite an edit saved a moment
       earlier. It is read again by number before the report is bound and again before the handoff
       (`implementing/pr_description.py`); one that closes this issue (a keyword reference outside literal code,
       bare or qualified with this repository) and carries the attribution line stands exactly as it is, legacy
       `_Last agent message:_` tails and human annotations included; any other parks under `report_undeliverable`
       with the two lines to add quoted in the notice. A failed re-read parks nothing itself: before the binding it
       leaves an owed report unbound, which holds the label, and holds nothing where none is owed; before the handoff
       it withholds the relabel. Persists `pr_number` /
       `branch` and resets `review_round=0` and `retry_count=0` via `handoff._reset_implementing_counters`.
       The checkout is proven the issue's own on entry and again behind the head's read, immediately before the intent
       is written -- so a tree switched onto another branch while that read ran leaves its commit unrecorded -- again
       last before the push, behind the
       lease's own reading (`implementing/publication._pushes`, which reads the remote tip itself and hands it to the
       transport, an absent branch as the empty lease and an unanswered read as the failed push), again behind the pull
       request's lookup before one is reused and immediately before one is opened, behind the title's read of the
       branch's history (`implementing/dev_pr._reuse_or_open_pr`), ahead of the handoff's
       moved- and dirty-checkout guards and again before its write (`implementing/report_handoff._hands_on`) -- so a
       foreign tree carrying a commit or an edit of its own is held silently rather than parked as this issue's moved
       checkout, save one switched while those guards themselves read, which the guard that sees it parks first --
       and between that write and the relabel
       (`implementing/handoff._advance_to_validating`), since a tree switched onto the flat branch at the published
       commit passes every reading of that commit and tree ([branch refusal](labels-and-state.md#branch-refusal)).
       Refused before the push or the open, nothing is pushed or opened and the intent stands for the retry over the
       restored checkout; refused at the handoff, the receipt stands, the label stays, and the handoff is recorded as
       owed.
     - **the report the run wrote** is what the publication owes beside the code (records under [pinned
       state](labels-and-state.md#pinned-state)). It is recorded between the tree reading and the size gate, and BOUND
       to the publication and posted once the pull request is known (`implementing/report_handoff.py`). The requirements
       are proved afresh before the post and again before the settlement, so an edit landing during the run or either
       request leaves it owed for the drift resume. Neither an [incomplete
       run](labels-and-state.md#late-generation-state) nor a recovery with `invoked=False` supplies a new report.
       Both the record and the binding are guarded commits over the comment as it stands
       (`engine/report_commits.py`). A comment that will not read, was
       replaced, or moved under the report records the decision was taken on ends the tick with nothing pushed or posted
       and nothing parked -- and nothing written, since every whole-state write the handler takes behind the refusal is
       withheld -- and room is measured on the very candidate sent, so room another road spent since the tick read the
       comment is refused as the record's or the binding's own room, and room it gave back is used. A record or binding
       GitHub took and never confirmed ends the tick before the push or the post with nothing written behind it; the
       next tick republishes with no developer run, binding that very record or publishing that very transaction at the
       run's own revision. A binding that did not land either way withholds the handoff before any of the last readings
       below, saying nothing: a park one of them took behind it -- over an older transaction the delivery supersedes,
       say -- would be a notice no write could record, posted again on every tick. The settlement behind the post is a
       guarded commit too (`engine/report_settling.py`), prepared before the post and committed behind it: one that did
       not land over the comment the tick read, or landed unconfirmed, withholds the handoff the same silent way, and
       the reconciliation ahead of the next handler settles the posted report by its receipt, or finds nothing owed.
       So does a post or re-read that leaves the report owed while another road wrote the comment meanwhile: the
       comment is asked once more behind it, and the tick's state is withheld rather than written back over that road.
     - **a report still owed refuses the handoff**, exactly as a moved checkout does. A bind with no room, a thread read
       or post GitHub refused, a lost response, and a failed requirements re-read leave the branch pushed, the pull
       request open, the receipt and `late_approved_sha` recorded, and the debt standing, with nothing parked; the next
       tick republishes onto the same pull request with no developer run and finishes, the post scoped by its receipt. A
       debt no retry can pay parks under `report_undeliverable` instead: no record left to publish (a resumed session
       that committed and timed out), or a report a human edited, removed, or wrote untrusted. With nothing owed, the
       last readings before the handoff go in the order that leaves each after the requests that could change it: the
       requirements afresh, then the report settled for this commit re-read where it settled — after a recovery's push
       too — then the checkout, which is local, and the description last. A report edited or removed since, or one
       answering moved requirements, parks the same way; a checkout moved or dirtied during those requests parks as
       `late_candidate_moved`. A publication no report covers — the commit a run that never COMPLETED left — has its
       requirements read afresh all the same, put to the drift check against the revision pinned state records: moved,
       or unread, the handoff is held unparked, and the drift check the next tick opens with resumes the session
       against the edit before the owed handoff is republished.
     - **a report this build cannot deliver parks the issue** under `report_undeliverable`. Before the size gate, with
       nothing published: a report that cannot be RECORDED; a run that COMPLETED with no usable report; and every
       recovery — the restart shortcut and each road republishing a candidate a gate record named — finding committed
       work no recorded report describes: no delivery, no transaction, no `developer_report_owed` debt,
       and no settled pair about that commit and branch
       on the pull request its receipt names. A pair that DOES match is re-read first with the requirements; an
       unreadable reading holds, and a report edited, deleted or re-headed, or requirements moved, parks. A commit a
       run that never COMPLETED left, or a timeout park's recovery republishes, is recorded as
       `implementing_incomplete_run_sha` and owed no report — unless a delivery or transaction an earlier run recorded
       is still unsettled: it describes the branch before that commit and is never bound to it, so the commit parks,
       the record kept, until a completed run's report retires the waiver. After the push, with only the handoff
       withheld: an unreadable delivery, a verification on another pull request, a verification on the DESCRIPTION
       this publication needs while it closes nothing — the collision — and a description that does not name the
       implementation. Nothing is discarded, no park is announced twice, and `developer_report_owed` is the debt where
       no record exists, outliving any later park. A resumed run that comes back with a report and moved no head
       publishes the commits already on the branch, so an ordinary question is still a question; the handoff spends
       the reason once the report has reached the pull request. A report that cannot be RECORDED leaves every report
       record as it was, and its notice is worded by `workflow/engine/report_refusal_notices.py`: what it says of the
       writer's refusal, a quoted receipt marker, and an over-long report, and which records are asked for a rewrite or
       for freed room, is laid out in [the report
       contract](../workflow/conversations.md#the-developer-report-contract-in-developer-prompts). A pinned comment with
       no room names the write measured (the record, the
       transaction it becomes, or that transaction's settlement), its size against the ceiling, and what frees the room.
       Any other invalid record is worded with no claim about size and points at the pinned comment and the log.
     - new commits + dirty files → `_on_dirty_worktree`: park; refuse to publish a partial branch. A run an account
       quota stopped takes the session-limit park over such a tree instead, timed out or not, the work left in the
       checkout: its commit publishes only over a tree provably clean.
     - new commits + a tree `git status` could not report on → `_on_unreadable_worktree`: park under
       `unreadable_worktree`. An unreadable tree is not a clean one: the list form of that read maps its own failure
       to "no paths", which is the answer a clean tree gives, so the seam that publishes asks the status form and
       refuses on either half of "not provably clean". An index entry marked `assume-unchanged` / `skip-worktree`
       comes back as a path AND withholds the reading, so it takes the dirty park and is named there.
     - no new commits → `_on_question`, which parks on the agent result and whose words the last message is. A
       quota stop (`_is_session_limit`) is classified first, from either channel it arrives on: the account-quota
       verdict of the failure record Antigravity attaches to a failed run (`AgentResult.terminal_failure`), read
       without the final message, which such a run leaves empty, and ahead of any unfinished tool step beside it;
       or a Claude session-, usage-, weekly-, or five-hour-limit notice matched as a prefix of the final message. It
       parks retryably as `agent_silent` and reports `agent_session_limit`. The Claude notice is quoted as it is; the
       Antigravity notice explains that the account quota is exhausted, names the reset interval the failure gave
       as a countdown from when the run stopped (or that it named none), and, where stderr is not blank, quotes the last
       1,024 characters of it redacted, which carry the CLI's diagnostics and the terminal error, above a line that
       tells the subprocess's own exit code apart from the orchestrator's normalized failure code, or says none was
       captured where the timeout killed the run, since the runner reports a `-1` sentinel for a process it killed. Both
       tell the operator to reply `/orchestrator continue` once the quota resets. A quota stop may follow commits the
       run made first -- beside an unfinished tool step, or over a tree it left unclean -- so the quota park keeps the
       run's `pre_implement_sha` floor as the execution-failure park does, on the terms `_mark_retryable_park` sets,
       and over it the retry can still publish them. Past the quota stop, a run carrying unfinished command diagnostics
       (`unfinished_steps`) parks retryably as
       `agent_execution_failed` with an execution-failure notice explaining that cancelled or partial command output was
       not accepted and the operator told to reply `/orchestrator continue`. A transient provider refusal
       (`agents/provider_failures.py`'s `is_transient_provider_failure` — `API Error: 529 Overloaded` and its 5xx
       siblings) is the CLI's rather than the agent's, so it parks retryably as `agent_silent` with the operator told to
       reply `/orchestrator continue`; any other non-empty message is posted as a real HITL question
       (`park_reason=None`); an empty one is the silent-failure park (`agent_silent`). The silent and execution-failure
       notices append the same stderr block, again only where stderr is not blank, with both exit codes where the run
       carries a failure record and the plain exit code where it does not.
- **Output**: one of four. A pushed branch + open PR + the report on it + label moved to `workflow:validating`; a
  pushed branch + open PR whose report is still owed, unparked and still on `workflow:implementing` for the next tick
  to finish; an **unpublished** committed candidate held under `workflow:decomposing` for size adjudication, with no
  branch pushed and no pull request opened; or a HITL park — the ordinary question / dirty-tree / unreadable-tree /
  timeout ones, `report_undeliverable` for a report or description the publication could not deliver (before the
  push, where nothing is published, and after it, where the code stands and only the handoff is withheld), plus the
  size gate's own
  `late_measurement_failed` (a reading nobody could take, a record too damaged to act on — a missing base where one
  was recorded, a missing ceiling or boundary either way, an identity the late domain's record gate refuses, or a
  `late_current_issue` naming another issue — or a recorded commit this host cannot show; a base the transport could
  not reach reaches it only once the pair has lost the readings the bounded quiet retry allows it) and
  `late_candidate_moved` (the checkout is not the one the gate
  approved — a head somewhere else, a commit not on this host at all, or a tree carrying work no push would
  publish — so nothing was published and nothing was spawned rather than hand review a checkout the gate never saw
  or buy a second developer run for an implementation that is already written; the approved commit is on the record
  as `late_approved_sha` from the write that approved it, and `implementing/checkout_recovery` clears the park
  itself on the tick the checkout is back on that commit with a provably clean tree, publishing with no agent). The
  retirement that precedes a publication is held inside the observations owner's retirement window, so a close
  arriving as the record stops naming its cycle ends the cycle rather than being dropped: nothing is pushed, no pull
  request is opened, and the issue is not relabelled.

## `_handle_documenting` (label `workflow:documenting`)
- **Trigger**: each tick while the label is `workflow:documenting`. Set only by the **final-docs handoff** in
  `_handle_validating`'s approval branch (after verify + squash); the docs pass runs exactly once per
  reviewer-approval handoff, between approval and `in_review`, and is the last automated delivery stage: whether it
  publishes a docs commit or replies `DOCS: NO_CHANGE`, it completes straight into `in_review`, launching no reviewer
  or report refresh and spending no review round. A PR may visit `workflow:documenting` more than once:
  if PR feedback bounces the issue to `workflow:fixing` and the dev pushes a fix, the next approval triggers another
  final-docs pass. Also runs on closed-`workflow:documenting` issues so an externally-merged PR finalizes to `done`.
- **Input**: pinned `pr_number`, `branch`, `dev_agent` / `dev_session_id` (the docs pass reuses the locked dev spec —
  there is no separate `documenting_agent`), plus `docs_checked_sha` / `docs_verdict` / `silent_park_count`, and the
  `docs_launched_sha` an Antigravity launch lands ahead of its run (step 7).
- **Internal flow**:
  0. **A finished pass's owed completion is finished first** (`owed_completion._finishes_an_owed_completion`), asked
     once steps 1–3 below have let the tick through and ahead of everything else here, with no agent run. Where
     `docs_settled_sha` names a commit the code-publication receipt names as published onto the pinned pull request, no
     park stands, and this host's checkout (ensured from `<remote>/<branch>`) stands on that commit, the pass is
     verified and completed as step 12's **Landed** describes -- a lease that does not read holds it there. Where no
     receipt stands but the completion a landed write recorded does -- `docs_final_provenance` read whole, still
     following the approval the comment records, naming the stamped `docs_checked_sha` as its final head with the
     `docs_verdict` that head earns (`no_change` for an unchanged head, `updated` for a docs commit), no park beside it
     -- the write landed and its relabel did not, so the issue is relabelled to `in_review` and nothing else is written
     or announced (`owed_completion._established`). A later approval retires the verdict
     (`review_subjects.record_approved`) and every pass drops it as it begins (step 9), so neither is ever taken for the
     pass that approval bought; that approval retires an earlier pass's unfinished `docs_settled_sha` and its lease too,
     so a receipt never outlives the approval whose pass left it. The approval the pass followed is no question for
     either road: a run of the docs commit is evidence the approval's own claim was never given, and asked first it
     would send the issue back to review over its own verification. A parked issue, a checkout standing elsewhere, and a
     receipt that proves no publication are left to step 8.
     Then **what `validating` still owes goes back to it** (`_hands_back_what_validating_owes`), with nothing written --
     asked once steps 1–3 below have let the tick through, so a merged or closed pull request finalizes whatever the
     approval's reading would say, and ahead of step 4's drift block and the docs pass. The approval that moved the
     label here retires its own `review_returned_verdict` ahead
     of that move and drops its own `late_collapse_handoff_sha` in a write BEHIND it, so a readable verdict or
     handoff record still on the comment when this stage runs is that write having failed, that approval leaving
     its own record standing over a report, `pr_number`, or evidence record that moved while the relabel ran, or
     another road's record put down then — a later verdict, or a squash handoff in place of the one being finished —
     and nothing here can tell which. Neither is this stage's to act on or to end, so the label goes back to
     `workflow:validating` with both left standing: the recovery ahead of the reviewer moves the label here again
     only while the approval still covers the report, requirements, and head a handoff names, ending the record
     behind that move, and otherwise drops it for the review; a waiting verdict holds the label there for the road
     that finishes it. That also keeps this stage from ever running with a record standing, which a later return to
     `validating` — step 4's drift unwind among them — would otherwise answer by relabelling the unchanged head
     straight back here. No handoff record stands over what moves once that record is ended behind the relabel —
     nor does a report edited or removed in place, which moves no record at all — so the approval
     itself is asked beside the records (`review_coverage._approval_stands`): one that no longer covers the
     `developer_report_current` the comment records (`review_approved_subject`), or that report as it reads at its
     location now, or whose `review_approved_evidence` no longer stands — the records and the artifact re-read as
     below — or over evidence its squash carried onto the head whose review subject no longer stands
     (`verification_current.carry_answers`), or that no claim names, goes back the same way, for the reviewer —
     `validating` invalidating the carry ahead of any round — and a report or evidence nobody could read holds the
     tick without moving the label. A relabel that fails raises; the records are still there for the next tick. An
     ordinary tick carries neither record and an approval of what the comment carries, and costs one reading of the
     report at its location — and of the evidence its claim names, an approval beside none going back — and one of
     the pinned comment behind them (`_approval_still_stands`): those readings are requests long enough for another
     road to settle a
     later report, persist a verdict, record a later verification revision, or replace or remove a review subject or
     the approval's evidence claim, so where the report, `pr_number`, verdict, evidence, or approval records moved
     the issue goes back too, and whatever else moved is carried onto the state the docs pass writes, rather than
     written back over.
  1. **External-merge / closed-issue short-circuit** (identical to `_handle_implementing`).
  2. **`pr_number` missing → park** with `missing_pr_number`. Documenting only runs against an existing PR worktree.
  3. **`/orchestrator continue` refusal** — Before checking drift, `_refuse_parked_continue_command` consumes a bare
     command if the park requires an answer. `_refuse_parked_continue` explains the refusal once and leaves the park
     in place. A retryable session-failure park (`agent_silent` / `agent_timeout` / `agent_execution_failed`),
     a docs commit its own verification run did not pass on (step 12, `final_completion._reruns_the_pass`), and a
     command carrying genuine guidance all fall through: because a bare continue does not shift
     `user_content_hash`, the drift block below stays silent (no spurious `routing back to validating`) and the retry
     reruns the FULL docs pass through the awaiting-human resume (step 10). The parser + classifier are shared with
     `_handle_implementing` / `_handle_fixing`; documenting has no preserved feedback batch, so only the refusal needs
     interception here.

     The batch that classification reads is cut from what the park ASKED (`parks._asked_since`) rather than from
     the reply boundary, and on a half-finished drift unwind those can be different comments: step 4's failure road
     holds the boundary back under input nobody delivered and records the mark its park left as
     [`docs_drift_unwind_asked_at`](labels-and-state.md#pinned-state).
     Cut from the boundary instead, the instruction that triggered the unwind would sit in the batch beside the
     command and demote it to "continue plus guidance" — so the operator's bare nudge would fall through and re-run
     the reconcile rather than earning the refusal this step exists for. The refusal delivers nothing either, so on
     that road it moves the unwind's boundary past what it refused and leaves the reply boundary where the park
     left it, both in one write.
  4. **User-content drift → relabel back to `workflow:validating`** without spawning the docs agent. A title/body edit
     (or fresh human comment) during the final-docs hop invalidates the prior approval, so the reviewer must
     re-evaluate before any docs work can land. Housekeeping: post a `:pencil2: routing back to validating` notice,
     refresh `user_content_hash`, clear park flags, reset `review_round=0`. No feedback watermark moves: no agent
     runs on this road, so the comment that moved the hash was delivered to nobody and stays unread for the reviewer
     the relabel hands the issue to. The refreshed hash is not about that comment — it says this stage has already
     rerouted for the edit, which is what keeps the next poll from announcing it again.
     Reconcile the PR worktree (fetch, then probe ahead/behind; on `ahead > 0`, `behind > 0`, or dirty files run `git
     reset --hard <remote>/<branch>` + `git clean -fd`), dropping the unpushed docs commits and tracked edits made
     against the pre-drift requirements and the untracked paths that command takes, an ignored one and a nested Git
     repository not among them; with no checkout at the path there is nothing to reset. On retry the
     [`docs_drift_unwind_pending` marker](labels-and-state.md#pinned-state) brings the handler back to cleanup before it
     can launch a docs pass. Completing the unwind stages both the marker and `docs_drift_unwind_asked_at` cleared,
     relabels to `workflow:validating`, and writes pinned state last, so a failure between the relabel and that write
     leaves on the record whichever of the two it held. The reset and the clean discard work, so the checkout at the
     issue's path is proven the issue's own (`creation._retained_checkout`) before the notice, again before the reset,
     behind its fetch and probe, once more before the clean behind that reset, and last before the unwind is completed
     -- a tree already in sync and clean takes no reset, so that last
     proof is what keeps one switched at the same commit during the fetch from being handed back
     (`creation._proven_checkout`): one on any other branch, the flat `orchestrator/issue-<n>` among them, refuses
     (`naming.BranchRefused`) with nothing posted, recorded, reset, cleaned, or relabelled past that point.
     `docs_drift_unwind_pending` is on the record only where a park of an earlier unwind tick wrote it: an edit refused
     behind its own notice has recorded nothing, so the tick that finds the checkout restored detects and announces it
     again.
  5. Awaiting-human + no new comment → early return BEFORE the fetch so a transient `fetch_failed` / `diverged_branch`
     doesn't re-post its park every tick.
  6. Ensure the PR worktree (`_ensure_pr_worktree`, under the restoration rules in step 6 of
     [`_handle_resolving_conflict`](#_handle_resolving_conflict-label-workflowresolving_conflict)), then refresh via
     `_authed_fetch`. A refresh that fails parks with `fetch_failed`.
  7. Divergence reading vs. the just-fetched `<remote>/<branch>`. The ref is resolved once and HEAD is counted
     against that immutable commit, so the counts and the head they were taken against name the same tip — read
     twice, a ref something moves in between leaves the branch proved against one head and the push pinned to
     another, and where the pull request has moved to the second that lease is satisfied and the force-push lands on
     top of it.
     - **unreadable** → park with `unreadable_divergence`, before the spawn and before any push. A ref nothing could
       resolve, a comparison git refused, and a count in a shape nothing can parse all answer `(0, 0)`, which is what
       an in-sync branch answers — collapsed into that, a stale checkout is spawned over and force-pushed, and the
       head that push is pinned to is empty, which has the size gate adopt whatever the pull request has moved to.
     - `behind > 0` → park with `diverged_branch` to protect changes on the PR that the docs checkout lacks.
     - `ahead > 0` recovered commits, with no park standing (a parked issue's reply is resumed first, step 10) →
       synthesize an `AgentResult` and skip the agent; the unified branch below pushes the recovered docs commit,
       where the checkout's `HEAD` reads and its tree shows no edit,
       pinned to the tip this count was taken against rather than to whatever the pull request is standing on by then.
       Not, whatever the counts, where `docs_launched_sha` still stands: an Antigravity launch (steps 10–11) whose
       outcome nothing recorded — a live pause or the shutdown sweep stopped it, a quota retirement the comment would
       not take or an unresolved accounting withheld its tick, or the
       poller died with it out. That takes the park
       the pass earned instead (`failed_pass._unfinished_pass_owed`, `_park_documenting_unvouched`, `agent_silent`
       pinned and reported), dropping the record in its write, with nothing launched or pushed, for the
       `/orchestrator continue` that reruns the pass — in a fresh conversation where one is owed (step 10); only a
       pass that succeeds publishes what it left. The pre-tick base refresh holds the branch still while the record
       stands (`workflow/auto_rebase/frozen`), so a base that advanced meanwhile is not rebased under the pass's commit
       and pushed — nor, with no commit, pushed and the issue handed back to review — ahead of that park.
     - `(0, 0)` → fall through.
  8. **A pass whose commit the pull request already carries** (`_finished_settled_docs`), asked between the reading
     above and the run below. A `docs_settled_sha` receipt is left by any tick that published and did not finish. The
     size gate in step 12 **held** an oversized docs commit off the pull request and handed the issue to the late
     coordinator, where an adjudicator's `single` parks for a human's decision and an authorized settlement publishes
     that commit from there and hands the label back here with only the handoff owed. Or the gate **allowed** the
     push, it landed, and the tick died before this stage could record it, or the completion that would have
     recorded it (step 12) was refused or never landed — the receipt rides the gate's own write either way, which is
     ahead of everything this stage does with a landed push, and it is the write RECORDING the pass that drops it, so
     a receipt read here is one no handoff has been made for. So the receipt is read back, and where the branch is in
     sync AND the checkout is standing on that exact commit this tick hands that commit to the completion step 12's
     landed push takes, which verifies it, announces it, and completes the pass into `in_review`, with no agent run
     and no push -- the head the pass was entered on read off the docs receipt's lease.
     Without that receipt the tick would read a branch in sync with its remote as an issue no docs pass has run for
     and spawn a second agent over work that is already published. Ahead of the remote the receipt stands and the
     `ahead > 0` road republishes it through the gate, which is the one road that measures it again; a receipt that is
     not a whole object id, or a head this host cannot peel, likewise leaves it for a tick that can prove it — in sync
     is not the same claim as CARRYING it, since a replacement host rebuilt from a pull request that has moved on
     reads level with its remote too. A receipt whose publication the code-publication receipt proves reaches this
     step only behind a park, or a checkout step 0 found standing elsewhere, since step 0 completes an unparked one
     first; a park the reply answers is ended by the completion that answers it. While the receipt stands the pre-tick
     base refresh holds the branch still (`workflow/auto_rebase/frozen`): rebased first, the docs commit the pass
     completed on would be rewritten before anything verified it.
  9. Whichever shape runs below, the `docs_verdict` an EARLIER pass left is dropped as this one begins. Every shape
     re-anchors `docs_checked_sha` to the head it is about — the resumed dev that adds nothing to a commit already
     waiting anchors on that very head — so a stale verdict beside it would say a pass has FINISHED for the head this
     one is only starting on — which the in_review merge gate reads as a head this orchestrator has documented, and
     pings as ready for a human to merge, from the moment this pass spawns until it finishes.
  10. Awaiting-human resume: rebuild the FULL docs prompt via `_build_documentation_prompt` (this may be the first time
     the session sees the docs-stage instructions, and one that never saw them could answer with a stray
     `DOCS: NO_CHANGE` and hand the issue on with no docs pass run), stage `docs_checked_sha=before_sha`, then
     `_resume_dev_with_text`. The `/orchestrator continue` that answers a failed pass's park comes through here, and
     the conversation it runs in is the shared resume's to pick: one an Antigravity quota retired is never resumed,
     so the prompt goes to a fresh conversation over the same worktree, under the pinned `dev_agent` command whatever
     `DEV_AGENT` says by then, and charged to the issue's one lifetime run ledger — a ledger the stopped pass spent
     refuses it (`agent_run_limit`). A tick with no trusted reply launches nothing (step 5). The commit the failed
     pass left is still ahead of the remote, so a `DOCS: NO_CHANGE` from the rerun publishes it through the
     `ahead > 0` push below rather than advancing past it.
  11. Fresh spawn: snapshot `before_sha`, stage `docs_checked_sha=before_sha` and `dev_agent` ahead of the run (the
      latter through the same `session._pin_dev_command`, so a `dev_session_id` standing with no command is dropped
      rather than resumed under the configured one), build the prompt (issue body + recent comments + `DOCS: NO_CHANGE`
      marker contract), then run. Under a pinned Antigravity command both spawning shapes first land `docs_launched_sha`
      (the head they launch on) alone through the guarded commit (`failed_pass._armed`); a record that did not land
      holds the launch, and the tick returns writing nothing. Every branch below that writes drops it in that write.
  12. Branch on result. Every success exit ends in one completion (`handoff._completes`) into `in_review` -- a pass
      that published nothing (`final_completion._completes_unchanged`, through `_hand_off_to_in_review`), or a published
      docs commit (`final_completion._completes_published`, under **Landed** below) -- recording the head the pass
      completed on as its final-documentation completion (`docs_final_provenance`) beside the approval rather than in
      it, which ratchets `pr_last_comment_id` to where the in-review walk stops, unless the recorded one is past that.
      The walk gets past an issue-thread reply the resume consumed only where nothing stops it sooner — the
      reply is dropped by
      in_review's own delivery-cursor read either way, so what the ratchet buys is a watermark that does not leave the
      next stage re-reading that span. The order is the crash contract: **stamp, prepare, announce, land, relabel** —
      one durable write, and the relabel behind it. That write is a checkpoint. The tick holds the issue writer claim
      from its first reading through its last write, so it lands through the tick-state guarded commit
      (`report_commits.ReportCommit`) over the reading the tick last confirmed — the one taken once the claim was held,
      or what its own last write landed — owning the stamp, the notice's ledger entry, the ratcheted watermark, and
      whatever the tick staged since, each kept beside any other move by its own rule, and decided on the stamp's own
      fields (`docs_checked_sha`, `docs_verdict`, `silent_park_count`, `awaiting_human`, `park_reason`,
      `docs_settled_sha`, `docs_settled_lease`, `docs_launched_sha`), on the publication it is about (`pr_number`,
      `branch`, the `implementing_published_*` receipt) and the debt of a push not yet landed (`late_approved_sha`,
      `late_approved_lease`), and on the returned verdict, the squash handoff, and every report, evidence, and approval
      record step 0 read the approval over -- and, where it records a completion, owning that record and a run's
      transaction too and decided on every record the evidence is bound through (`final_verification.VERIFIED`). One
      that reads otherwise was moved by no write of this tick's — a hand edit of the comment — and refuses the write,
      with nothing put back, adopted, or repaired. The write is prepared over the fresh comment before the notice, with
      the notice's ledger entry and the watermark reserved at their widest, so a comment that would not take it —
      unreadable, replaced, moved, or with no room left — is announced nothing. The notice comes before the write
      because posting one RECORDS it: the comment id lands in `orchestrator_comment_ids`, which is what has a published
      pass's watermark walk seed past it and the in_review feedback scan drop it rather than resume a dev over an
      informational post of ours, and there is nothing behind the write to carry it. A pass that published nothing takes
      its walk ahead of the evidence proof below instead, so no request of the pull request comes between that proof and
      the writes it licenses, and its watermark stops short of its own notice. The write comes before the relabel, and
      only a write GitHub confirmed licenses it, because `in_review` repairs nothing it is handed (the final-docs
      handoff keys under [pinned state](labels-and-state.md#pinned-state)). Anything else stops the handoff where it
      stands,
      logged, with the tick's state withheld from every whole-state write behind it, and the next tick reads what
      landed. That same write drops `docs_settled_sha`, and it has to ([pinned state](labels-and-state.md#pinned-state)
      says what a receipt held past it would cost). Two windows are left and both fail toward doing the work again: a
      write that did
      not land — a tick that died over it, or one refused or never confirmed behind the notice — leaves the receipt over
      a published pass, and step 8 finishes the handoff from it, announcing it a second time; a write that landed —
      unconfirmed, or ahead of a relabel that did not land — leaves the completion it recorded, which tells it from the
      record a same-head re-entry leaves, so step 0 relabels from it with nothing run. A pass handed on with its stamp
      alone (below) recorded none, so its next tick runs the pass again whichever way the write went. Branches:

      - `interrupted` → A shutdown kill takes precedence over the outcomes below. Discard the partial result and the
        staged `docs_checked_sha` and watermark changes. The next process decides what follows, a commit the run left
        included, in the order the `paused` branch below says. The recovered `ahead > 0` path synthesizes a
        non-interrupted result, so it is unaffected. A run carrying an Antigravity failure record is ignored here only
        where an OS signal killed its process (`_ignores_the_run`): a `CANCELED` or `INTERRUPTED` terminal the CLI
        ended its own run on, which the shared guard can take for the sweep's kill
        (`is_shutdown_sweep_interrupted` says when), goes on to the branches below as a failed run, which they park only
        where the `paused` one does not end the tick first. A run this branch ignores has
        its disposition withheld, so `docs_launched_sha` stands for step 7 to park on; only a
        launch never made drops it alone (`failed_pass._settle`), having run nothing.
      - `paused` / `backlog` applied mid-run → same short-circuit as `interrupted`: `_paused_during_agent_run`
        re-reads a FRESHLY fetched issue after the initial-docs and awaiting-human resumes, and on a hit the handler
        withholds the disposition: nothing is pushed, no docs notice posted, no label or watermark advanced, and nothing
        the tick staged written. The writes a hold still permits, independent of that disposition, are
        [C-10](../contracts.md#c-10-pauses-and-parks)'s. The committed docs work stays on the branch. Once the label is
        removed, an issue that was parked still is, with the reply this run was resumed on still unread: the resume on
        it (step 10) comes ahead of the recovered path, and what that run comes to decides what is published. With no
        park standing, the commit republishes through the `ahead > 0` recovered path (which itself runs no agent, so the
        result it synthesizes carries no live pause; one is still asked for behind a push that lands, under **Landed**
        below) — save under a pinned Antigravity command, whose `docs_launched_sha` the
        withheld disposition leaves standing whatever the pass did: step 7 takes the park that pass earned on the next
        tick, and a continue reruns it. An accounting left unresolved, or a quota retirement the comment would not
        take, holds the tick the same way, so the record stands for step 7 too, with the commit ahead of the remote or
        not.
      - `timed_out` → park (`agent_timeout`); where an account quota stopped the run, the shared question park's
        session-limit branch instead (`agent_silent` pinned, `agent_session_limit` reported). Nothing is published
        either way.
      - dirty worktree → `_on_dirty_worktree`: park — save a run an account quota stopped, which parks as the
        session limit over any tree not proved clean instead (a status nobody could take included, which names no
        paths), the edits left on disk for the developer a bare continue resumes, since the dirty-tree park pins no
        retryable reason and would refuse that command.
      - a run that fell short of success on a clean tree (`failed_pass._fell_short`): an unfinished tool step, an
        Antigravity failure record — an error, cancelled, interrupted, or missing terminal result — or, under a
        pinned Antigravity command, a process that exited nonzero behind a terminal that said it succeeded, which
        keeps the response as its final message and no failure record → `_on_question`, handed no final message as
        Antigravity hands back every run it failed, so a response is not parked as a question: park,
        whatever the run committed, whatever tool calls it completed, and whatever `DOCS: NO_CHANGE` it wrote ahead
        of the failure, since none of them is a pass that finished. Nothing is pushed and no `docs_verdict` is
        stamped; the shared classifier parks it retryable — a quota pinned `agent_silent` and reported
        `agent_session_limit`, an unfinished step pinned and reported `agent_execution_failed`, and an empty final
        message pinned and reported `agent_silent`. A commit the run made stays on the branch, ahead of the remote,
        for the rerun step 10 buys.
        The recovered `ahead > 0` result carries no failure record, so that road publishes as the branch below.
      - new commit on a clean tree → **its subject normalized to one pull-request reference**, then the **size gate**
        of the shared publication seam (`implementing/late_push._publishes`, reached from
        `documenting/publication._push_docs_and_advance`). Under `PR_REF_IN_SUBJECT` (default on)
        `documenting/subject` hands the subject of the commit this pass read to the shared
        `git/publication/pr_references` normalization — with this issue's number as well as the pull request's, so a
        subject the agent left ending in the tracked issue's reference, alone or beside one an earlier publication
        appended, comes back ending in ` (#N)` for the request alone — and replaces that commit through
        `git/publication/commits`, under the same hardened envelope the approval squash is made with (detached
        global and system config; hooks, fsmonitor, and signing off; `AGENT_GIT_*` as the committer). The
        replacement is bound to that commit by id,
        never to HEAD: `git commit-tree` rebuilds it from the commit's own tree, parents, and author, so only the
        subject and the committer differ and no landing commit is added, and `git update-ref` moves HEAD onto it only
        if HEAD is still that commit. A checkout something committed on after the pass read its head refuses the move
        instead of having the newer commit rewritten and handed to a gate that would accept it for being named, and
        the move is made only once the checkout is proven the issue's own again (`creation._proven_checkout`), since
        it rewrites whatever branch HEAD names and the agent's run, the commit's reads, and the replacement's
        construction all came after the pass's own proof -- asked once the replacement exists, immediately before HEAD
        moves: a tree switched onto the flat branch at that commit refuses with nothing amended or parked and every
        branch where it was. HEAD
        is then read back before the gate is entered, and the replacement's id — the one git created, not the one
        HEAD reads — is handed on only where HEAD is standing on it. The message is read and written back as the
        bytes git stored, so a CR LF body or a lone carriage return survives the rebuild, and only the subject's own
        text changes, its line ending kept. That replacement is what every id past it
        names: the candidate measured, the `docs_settled_sha` a hold leaves, the approval and receipt a push leaves,
        and the pushed revision. `docs_checked_sha` is re-anchored on the published commit before the gate is
        entered, so a routed hold, a failed push, and a receipt each go down beside the commit the rest of the record
        names rather than beside a head the pass merely began at — taken whenever the switch is on rather than only
        where the id moved, since the recovered road anchors no head of its own and would otherwise leave a stale one
        there. A hold the gate REFUSED rather than routed measures, records, and publishes nothing, so that anchor
        goes back to the head the pass began at. A subject the normalization hands back as written — one
        already ending in this request's reference and carrying none to the tracked issue, which is a commit an
        earlier tick amended and never pushed, or the retry of a failed push — is published by the id already read,
        with nothing amended, and the gate still proves the checkout against it; `off` reads
        no message and publishes the commit as made; and `SQUASH_ON_APPROVAL=off` does not reach it, since this is
        the orchestrator's publication either way. A message that cannot be read, a replacement git will not create,
        a moved checkout, or a HEAD that does not read back as the replacement parks `subject_amend_failed` before
        the gate, with nothing measured or pushed. The drift
        unwind (step 4) amends nothing, because the commit it resets away is never published. What the gate counts
        is what the pull request comes to WITH the docs commit in it, against
        `MAX_ADDED_LINES`; the push it
        licenses is named to the commit this pass made and pinned to the head the pass was entered on — the tip the
        step 7 fetch read — so a pull request somebody pushed to while the agent was out refuses the push instead of
        being adopted as its lease. What comes back is `held`, `landed`, or neither, and `held` is **not** one
        outcome — it means only "this tick is finished, publish nothing and hand the issue on to nothing", and the
        three ways to earn it differ in everything else:
        - **oversized** → the adjudication hold. Nothing is pushed, no docs verdict is stamped, no `in_review`
          handoff is made, the issue is relabelled `workflow:decomposing`, and the head the pass produced goes down
          as `docs_settled_sha` inside the gate's own routed write, ahead of that relabel (step 8 reads it back),
          with the head the pass was entered on beside it as `docs_settled_lease`.
        - **a reading the gate could not take** → a park, not a relabel. A tree that is not provably clean, a pull
          request nothing could read or one that is closed or merged, a caller-named head that is no whole object id
          or that disagrees with the head the gate reads, a head that moved off what a live record froze, a count
          that never happened, or an approval whose lease cannot be read: each parks `late_measurement_failed` with
          nothing pushed, no label moved, and no `docs_settled_sha` written.
        - **the push landed and the checkout stopped being what went out** → the publication stands and only the
          HANDOFF stops. The branch and its pull request carry the commit, the receipt and the debt are settled, and
          the issue parks (`late_candidate_moved` for a head that moved, `dirty_worktree` for a tree dirtied under
          the push) so the reconciliation ahead of the next handler restores the checkout rather than handing a
          reviewer one nobody read.

        **Landed**: the pass is over, and it is completed straight into `in_review`
        (`final_completion._completes_published`) -- no review of the docs commit is asked for, so no report debt is
        recorded, no evidence retired, no approval cleared, and no review round spent: `review_approved_subject`,
        `review_approved_evidence`, `developer_report_current` and the commit it was written about, and `review_round`
        stay exactly as the approval left them. What the commit needs is verification of its own, taken here
        (`final_verification.verifies_final_head`) over the head the pass was entered on -- the docs receipt's
        `docs_settled_lease`, the approved commit or the head its squash published -- and the commit that went out, the
        amended one where the subject was amended. Under a configured `VERIFY_COMMANDS` the commands run on exactly that
        commit, and a passing run is minted as an orchestrator-executed transaction answering for the approved review at
        that head (`EXECUTED`), recorded beside the completion naming it and published and settled by the next tick's
        [verification reconciliation](#the-verification-evidence-transaction-every-dispatch); under an empty one nothing
        runs and the completion records that nothing verified the head (`UNCONFIGURED`). A `paused` or `backlog` label
        applied while the run was out is honored before its result is acted on (`guards._paused_during_agent_run`):
        nothing is written, announced, or relabelled, and the receipt stands for the tick after the label comes off.
        Then stamp `docs_checked_sha` as that commit with `docs_verdict="updated"`, reset `silent_park_count=0`, end a
        park the pass answered, and drop `docs_settled_sha` and `docs_settled_lease`; record the completion
        (`docs_final_provenance`) -- the approved subject, both heads, the verification, and the evidence it rests on --
        prepare, post `:books: documenting pass: pushed docs commit.` with the verification said beneath it, land, and
        relabel to `in_review` -- once, behind a write that landed. The ready ping there proves that completion whole
        before it announces the head ([the readiness proof](#the-readiness-proof-at-the-ping)). A run that did not pass
        on the docs commit parks with the approval gate's own wording and reason (`verify_failed`, `verify_timeout`,
        ...), naming the failing command and its output -- and a run that passed and binds no evidence, an output no
        verification artifact can carry, parks `verify_unrecorded`, since a completion without it would leave the ping
        nothing to prove -- with the receipt and its lease left standing: nothing is offered for merge, and the base
        refresh holds the branch still. A bare `/orchestrator continue` answers that park (step 3 retries it): step 8
        leaves the commit to the docs pass the continue resumes (step 10), with the failure on the thread it is handed,
        and what that pass leaves is verified again -- a fix it commits pushed over the docs commit but recorded as
        entered on the receipt's lease, the head the pass was first entered on, and a `DOCS: NO_CHANGE` completing the
        docs commit already published. A run of another head or configuration, or a completion the comment has no room
        for, holds: what the tick staged lands alone and the receipt stands for the next tick.

        The gate writes `docs_settled_sha` and `docs_settled_lease` together. If the receipt has no readable lease,
        completion and the base refresh wait for an operator to repair or remove the receipt in
        [pinned state](labels-and-state.md#pinned-state).

        A pass with nothing a completion could follow or rest on -- no approval recorded in the current format,
        no settled report to bind a run to -- is handed on with its stamp alone, so the ping in `in_review` rests
        on the ordinary readiness proof, which never passes over evidence of another head.

        **Neither** (allowed, and the push itself failed): park
        (`push_failed`), with the commit that is owed a publication and the head to pin it against left on the record
        for the retry.

      - no commit + `DOCS: NO_CHANGE` verdict: when `ahead > 0` the recovered commit goes through that same amendment
        and gate and earns the same answers — the verdict certifies the local tree and says nothing about what the
        remote carries or what its subject names — and, being a publication, never takes the evidence proof below.
        Otherwise a head `docs_settled_sha` names is a docs commit this approval's pass already published -- a continue
        over its failed verification resumes on one -- and is completed as **Landed** describes, with no evidence
        proof. Over any other head, before anything is stamped, the
        verification evidence the approval rests on is proved whole again (`documenting/retention._retains`, through
        `verification_proof.current_evidence_verdict` over the issue read afresh): still the latest revision, its
        handoff describing it, its artifact re-read and still the one that settled, the pull request open on its
        branch and standing on its head, the branch fetched and level with it, the tested commit and that head reading
        as the tested tree, the configured context, the applicable review subject — for an equivalent-tree squash's
        carry, the approved review of the tested commit — the settled report re-read at its location, and the
        requirements. Current is not passing, so the artifact re-read on that pull request is then held to what an
        approval may rest on (`validating/approved_evidence._artifact_refusal`): every command exiting 0, each
        configured `VERIFY_COMMANDS` command among them. The last word, behind every one of those requests, is the
        check every road about to move an approval on takes (`validating/review_coverage._approval_holds`): the
        approval's evidence and report, the requirements over the issue read afresh, and the pull request read afresh
        standing on the head -- so an issue edited or a push made while the proof was reading refuses it, and a
        reading nobody could take holds it -- and behind that the terminals' own reading of the pull request
        (`engine/terminal_reading._linked_pull_request`), the last request: a merge or close leaves the head where it
        was and holds, and a head other than the checked one -- a push behind the check before it -- refuses. The
        completion's watermark walk requests the pull request and its threads too, so it is taken ahead of the whole
        proof, and nothing asks the pull request anything once that last reading has answered. The
        pass committed nothing, so that head is the one it found needing no docs.
        - **proved**: complete with `docs_verdict="no_change"` through the same checkpoint, recording the completion of
          the unchanged head with the evidence just proved named as the one it rests on, as it stands (`RETAINED`), and
          decided as well on every record that proof read (the evidence's bound records with the report debt, the
          approval's claim, `user_content_hash`, the `validating_reviewer_owes_a_round` and
          `validating_reviewer_round_requirements` that stand in for that baseline where a reply bought the round, and
          the `orchestrator_comment_ids` ledger the requirements are read without), posting
          `:books: documenting pass: no docs changes required.`, and advance without pushing. A hand edit of any of them
          while the pass is out refuses the completion with nothing announced, and the next tick answers what the
          comment then carries. Nothing about the evidence is written: a carry keeps the tested commit it ran on and its
          artifact, and the report keeps the source it was written about, so the docs agent is the one launch this road
          makes.
        - **refused** — a push, the tree, the context, the requirements, the report at its location, the artifact
          deleted or edited, a review subject no longer recorded, a failed or uncovering run, no evidence recorded at
          all, or a current record that will not read, none of which ever counts as passing: no verdict, no notice, no
          `in_review`. The evidence is invalidated into history and the approval it answers for written null
          (`validating/squash_evidence._invalidates`), in a checkpoint over the reading the tick last confirmed, and the
          label goes back to `workflow:validating`, for a fresh reviewer, only behind a write GitHub confirmed; a write
          refused or never confirmed relabels nothing, and the next tick's step 0 hands back the approval that no longer
          stands.
        - **unreadable** — the pull request, its thread, the threads the completion's watermark walk reads, the
          branch, the report's location, the issue, the lookup of a commit id, or the tree of a commit the
          repository holds, any of them raising rather than answering included (a git that cannot be started among
          them) — or a pull request found merged or closed, by the proof or by the terminals' own reading
          of it taken last: nothing announced, stamped, retired, or relabelled, and the evidence and approval left as
          they were. What the tick staged — the run's session, the dropped `docs_launched_sha` — lands
          alone through the same checkpoint, and the next tick answers a terminal first and otherwise runs the pass
          again rather than parking a launch whose outcome nothing recorded.
      - no commit, or a `HEAD` that will not read, + unknown verdict → `_on_question`: park.
- **Output**: label moved to `in_review` (a published docs commit verified and completed, or a pass that published
  nothing over evidence still proved current, or a completion whose relabel an earlier tick lost), OR
  `workflow:validating` (the drift unwind, or evidence a no-change pass found no longer answering for its head), OR
  `workflow:decomposing` (a docs commit the size gate held), OR terminal `done` / `rejected` (short-circuit), OR a
  HITL park (a docs commit whose configured verification did not pass among them).

The docs pass is deliberately a thin dev-session rerun on the existing PR worktree rather than a separate role: there is
no `documenting_agent` pin and no separate retry budget. The dev session resumes on its locked `(backend, args)` spec,
so `DEV_AGENT` flips made mid-flight do not retarget the docs pass either — nor the fresh conversation a continue opens
where an Antigravity quota retired the old one, which runs under that same pinned command.

## The size gate on a published pull request (every push onto an open PR)

Every push onto a pull request the remote already carries, save the three named below that push outside it, goes through
the same late size gate (`implementing/late_push._publishes`, over the `late_overflow` entry, the `late_publication`
answer, and the `late_gate` owners that answer for the implementing seam too). The checkout it pushes from is proven the
issue's own on entry, again last before the push, and again before the handoff ([branch
refusal](labels-and-state.md#branch-refusal)): the gate's and a transport's readings run between the first proof and the
push, and a tree switched onto the flat branch at the measured commit passes every reading of that commit and tree, so
the push refuses with nothing sent, and a switch while the push runs holds the handoff with the claim the push owes
recorded and nothing parked. The handoff's proof is asked whether or not the push could name its commit, again behind
the post-push head and tree readings -- so a retry with nothing left to settle records the claim too -- and once more
behind the write that carries the receipt: a switch during that write holds the handoff too, its claim put back in a
write of its own beside the receipt. The one refusal past the push that parks is a switch during those head and tree
readings themselves, onto a branch carrying a commit or edits of its own: that reading parks it as a moved or dirty
checkout, with its comment, before ownership is asked again, and the handoff is held with the claim recorded all the
same. A push the gate froze no head for reads its lease itself ahead of that last proof and hands it to the transport,
rather than leaving the reading to the push. Ahead of all of it — the entry proof included — the seam holds every caller
while the pinned state it handed in carries `developer_report_unreported_work`, commits a run made and no report
describes: it answers `held` with nothing proved, measured, pushed, charged, or written, reading that state and nothing
else, no label included, so the caller's held road keeps whatever debt and park it already carries. Only a report
written over the branch as it stands retires the flag, and every road that records one does so ahead of this seam, so a
silent retry, or a stage a human relabelled the issue onto, publishes nothing and spends no round until that report
exists; this seam writes an approval or freezes a pair only after that check has passed. The hold promises nothing
about a leased approval or a frozen pair that already stands beside the flag. Three pushes onto an
open pull request do not go through this seam and are not held by the flag: the authorized size settlement
(`late_accepted`), the implementing stage's own publication (`implementing/publication`), which pushes onto an open pull
request when an issue that has one is relabelled to `workflow:implementing`, and the discussion stage's plan publication
(`discussion/publication`), which pushes onto the plan pull request it reuses. The pushes through it include:

- the shared dev-fix publication `validating/dev_fix._publish_dev_fix` (the reviewer's `CHANGES_REQUESTED` loop, the
  awaiting-human resume, and the body-edit drift resume an open PR takes). It proves the checkout's tree for itself
  before the push, in both halves — paths git named and a `git status` that established nothing — and parks through
  `implementing/checkout_parks._on_unpublishable_tree` on either. The gate's own tree proof rides the entry it
  freezes, which `DECOMPOSE=off` never takes, so the unreadable half would otherwise reach the remote on exactly the
  installs that measure nothing and be answered by the post-push proof, which holds the handoff over a commit the
  pull request already has;
- the fixing handler's no-feedback bounce `fixing/handler._publish_stranded_fix`;
- the two `validating/recovery.py` retries that finish a deferred push or a commit a timeout killed the disposition
  before it saw, both through `_publish_recovered_fix`;
- the conflict resolution `conflicts/outcomes._finalize_conflict_resolution`;
- the recovered-commit publication `conflicts/divergence._push_recovered_commits`, which ships a resolution an
  earlier tick committed and never pushed;
- the clean-rebase publication `conflicts/publication._publish_clean_rebase` — the last of these is also the only
  seam outside the squash that hands the gate a rewrite's before-state, since it is the only one that ran the
  replay it is publishing — those three, plus the body-edit resume
  through the shared dev-fix seam, are what
  [`workflow:resolving_conflict`'s content updates](#content-updates-onto-the-pull-request-this-stage-already-has)
  are made of;
- the base-sync auto rebase `workflow/engine/rewrite_publication.publishes`, its crash recovery's retry of a
  replay nothing published `workflow/engine/rewrite_retry.retries`, and that recovery's settlement of a push that
  already landed `workflow/engine/rewrite_landed.recovers`, the callers that hand the gate a transport of
  their own -- one and the same (`rewrite_publication.CandidatePush`, an `implementing/late_transport.Transport`): the
  git owner reads the checkout and the remote again
  (`git/base_sync/rewrite_transport._refused_before_the_push`), refusing where the checkout, the base, or the remote
  moved since the candidate was read, and then pushes exactly that candidate leased to the head it replaced
  (`_pushes_the_candidate`) -- or, for a remote already standing on it, proves that with a push of the candidate
  leased to itself (`_proves_the_landing`). The gate asks its ending barrier between that reading and the push,
  whatever the reading answered, so a close or merge landing while the remote is read holds the tick even where the
  reading refused the push, and the proof and settlement after the push are this gate's as for every other caller.
  Of the auto rebase's own crash recovery, the retry of a push that never went out and the leased no-op that receipts
  one that did are both the workflow's, and enter the gate as the ordinary publication does -- the no-op as the proof
  of a remote already standing on the candidate, which sends nothing. The
  recovery is the one caller that can enter `permit_only`, and it does so for the replay of an
  adjudicated commit: it is finishing a publication rather than deciding one, so the cumulative reading is the wrong
  answer twice over and `late_gate`'s `_permitted_only` asks the permit and nothing else. `late_freeze` keeps such a
  caller inside the gate whatever `DECOMPOSE` says, since the permit is asked over the entry only the gate freezes. A
  refusal is handed back as `refused` rather than parked or routed — nothing was measured, nothing was decided — and
  the recovery parks: the reissued push resets onto its anchor first, and the no-op keeps HEAD where the remote
  already carries it. The one replay the retry does not enter that way is one its attempt's record names, with no
  grant made before the crash, whose re-derived evidence the permit refuses: that is a contribution the base advance
  changed, and the retry enters it with that evidence as the ordinary publication would have, so it is measured --
  adjudicated afresh past the ceiling -- rather than reset away. Either caller whose hold handed the replay to an
  adjudication hands the attempt over with it (`workflow/engine/rewrite_takeover.py`), the reply its road was released
  by recorded read where it only asked for the retry, and a park the gate took leaves the attempt for its recovery (see
  [Base refresh](labels-and-state.md#base-refresh));
- and the final documentation pass `documenting/publication._push_docs_and_advance`.

One more seam pushes without measuring, and it skips the reading for a reason and nothing else beside it.
`decomposition/late_verdict_push`, through `implementing/late_accepted._publishes_approved`, ships a commit a
human's adjudication already accepted:
the checkout is re-proved — proven the issue's own last before the push, again before the handoff, and once more
immediately before the label, behind the report debt a taken-over replay writes, since one switched onto the flat
branch at the accepted commit stands on it cleanly — the push is named and leased from the record, and the debt is
spent exactly as it is here.
`validating/squash_publication` sends both fresh and recovered squashes through the whole gate via
`implementing/late_rewrite`. The candidate is the commit the squash produced. The gate proves that commit,
freezes the current remote base, counts the contribution, and either pushes the commit or holds it.
The count it earns is ordinarily the one the last gated push already answered, because the tree is
the same tree; ordinarily is not always, since the BASE moves, and this is the last push before a human is asked to
merge. A **routed** candidate is deliberately not rolled back: the squashed commit is what a settled verdict
publishes from the branch, so restoring the pre-squash head would leave the record naming a commit this host no
longer has — and the approval handoff stops without parking, since the gate owns the issue from there.

One squash is not counted at all, and it is the one the exemption would otherwise punish. Where the head being
rewritten is the exact commit an authorized settlement accepted, the squash hands the gate its own before-state — the
head it replaced, the merge base both sides are read over, and the publication it was entered on — and `late_transfer`
may carry the exemption onto the object it produced. Only over the whole of the evidence: a semantic record whose
exempt commit is the one being rewritten and which proves itself when re-fingerprinted over its own recorded pair, no
authorization this build cannot read already standing for that exemption, a publication this call itself froze and the
issue still records, a provably clean checkout on the squash, an issue re-read open, unpaused and still on the stage
the rewrite was entered from, and a rewritten contribution that fingerprints to the same digest. The PERMISSION is
durable before the push, in ONE write that also records the debt that push is owed — split in two, a crash between
them leaves a one-commit branch the next squash reports success on without pushing. The exemption does not move there:
that rotation belongs to the receipt of the landed push, which `late_rotation` stages into the push tail's own
settlement, so a verdict is never left on a commit no remote carries — and only where the permit itself proved out on
that tick, since a refusal sends the rewrite to the ordinary gate, which publishes it whenever the count is under the
ceiling. What that receipt leaves on both observability streams is one bounded `late_transfer` record,
`late_transfer_telemetry`'s rather than the rotation's, which names which reading proved the publication — the leased
force-push that moved it, or the leased no-op a recovery finds it already standing on
([`../workflow/roles.md`](../workflow/roles.md#the-size-gate-a-committed-candidate-passes) has its other members and
when it is reported). A digest the standing permission already recorded is held to the reading the permit
just took, since a grant that carried on would write its own answer over evidence nobody checked. Refused, nothing
changes and the squash is measured exactly as above. And the permission is droppable in exactly one window — a
force-push the remote refuses
resets the branch back onto the commit the exemption never left, so the rollback takes the permission back and nothing
else, while past the receipt the pull request carries the rewritten commit and there is nothing to take back. The squash
is not the only rewrite decided on those terms: the per-tick base refresh publishes a clean rebase of the same branch
once this stage has handed the issue on, and it hands the same gate the same evidence
([`labels-and-state.md#base-refresh`](labels-and-state.md#base-refresh)).

The conflict stage's clean rebase is the third rewrite an exemption may ride, and it reaches it from the other end.
That refresh does not drive `workflow:resolving_conflict`, so the replay a branch which has stopped merging cleanly
needs is this stage's own — and so is the account of what it replaced. So
`conflicts/publication._publish_clean_rebase` reads the pre-rebase head and the fork point that head's contribution
was read over BEFORE the replay destroys both, and hands them to the gate through `conflicts/evidence`, which builds
the record and decides nothing. That head is also the head the force-push is leased against, which is where this
differs from the squash: there the collapsed head and the lease are two facts. The two contributions are read over
two DIFFERENT fork points, because moving the base is the whole of what a rebase does, and `late_transfer` grants
the permit only over everything above — including that the two fingerprint alike, and that the fork point the replay
landed on is a commit the remote's own base branch reaches. That second one is what a fork point cannot say for
itself: it is taken against `refs/remotes/<remote>/<base>`, which lives in the object store the issue's agent writes
to, and a replay onto a base carrying work no remote has fingerprints as exactly the adjudicated change while the
commit it produced carries that work as well.

The replay also writes itself DOWN, because the tick that runs one is not always the tick that publishes it. The
head it is about to replace, that head's fork point, and the pull request it is being made against go onto the
pinned comment before the rebase runs, where all three were read and that head is the one the issue exempts
(`replay_records._records_the_replay`) — the `conflict_replay_*` group in
[`labels-and-state.md`](labels-and-state.md#pinned-state) — and the commit it produced is stamped on before the size
gate is entered. That record is what a crash between the replay and the gate leaves behind, and the tick that finds
it reads it twice. A replay moves the branch off the head it replayed, so the checkout comes back ahead of the pull
request AND behind it — the shape `_guard_diverged_worktree` parks, since a stale branch carrying somebody else's
commit reads the same. The record matching that head, that commit and that pull request is what lets it past, leasing
the force-push to the pre-rebase head; then `conflicts/divergence._push_recovered_commits` reads it again for the
evidence it hands the gate. The [pinned replay record](labels-and-state.md#pinned-state) must match the PR, the head
covered by the lease and the checkout commit. Matching the head alone would let a repointed `pr_number` transfer the
permission to another PR.

Nothing else this stage publishes presents evidence, and nor does a replay with an end nothing could read
(`evidence._rewritten`), so a push without it says nothing of who made its commit. No reading off the branch tells a
replay from a resolution an agent authored over conflicted files, the unpushed FIX commits the `fixing` dead-lock
reroute sends over, or a commit made on top of a replay. Being on base tells them apart least of all: that
reroute fires on an on-base unpushed commit as readily as on a stale-base one, which is exactly why the record
rather than a probe is what the recovery turns on. Past the grant the permission takes over: `late_transfer` falls
back to it when a caller presents nothing and re-asks the whole permit over it. The dev-fix publications, the
reviewer's fix loop, and the documentation pass are the same rule one stage over. All of them go through the
ordinary cumulative gate — and a replay that changed a single covered byte joins them, since it fingerprints to a
different contribution and earns the fresh late adjudication any oversized candidate is owed. So does a descendant of
the exempt commit, and so does a rewrite judged alike on anything short of the fingerprint: an addition count, a commit
subject, a similarity score, and a `git patch-id` can each agree over a different change
([`labels-and-state.md#exemption-identity-and-rotation`](labels-and-state.md#exemption-identity-and-rotation)).

A candidate whose count never came back keeps the rewrite too, and for the same reason read one step earlier: the
freeze is durable and the diff is not, so a reading that fails leaves a live generation naming the **squash** with no
number on it — and the reconciliation ahead of the next handler answers that pair by measuring the checkout it was
frozen on. Restored, the record names a commit the branch no longer has and every later tick refuses it as a
candidate that moved, so the measurement is never retried. The rule the two share is one: the branch may go back only
where nothing durable is left pointing at what is on it.

A **refused** one is that, and is told apart before anything is restored. The entry read that runs before
the reset cannot cover the window the reset and the commit sit in: a human closing the pull request, or somebody
pushing to it, is visible only to the gate's own second reading — and closing one does not move its branch, so no
lease and nothing local would notice. There nothing was measured, nothing was pushed, and nothing was recorded — an
entry that could not prove itself deliberately persists no generation — and leaving the commit on the branch is a
fail-open: a one-commit branch takes the nothing-to-squash road on the next
tick and reports **success** without measuring or publishing anything, so reviewer-approved work reaches the merge
button neither counted nor on the remote. So the branch goes back to the commits the reviewer approved and the retry
squashes, measures, and publishes them afresh. It still reports `held` — the gate has already parked with the notice
its own reading earned, and a squash-failed park on top of that would describe a failure that did not happen. Two
other holds keep the rewrite for the same reason the recorded ones do: a push that LANDED and only held the handoff
(the receipt names the squash, so the remote carries it), and a checkout something committed over (a reset would
destroy work nobody here can account for). The debt counts as a record too, and it has to: a transfer whose grant
landed and whose push the remote took leaves the **approval** naming the squash while the receipt still names the
head that squash was pushed over. A reset there would take the checkout off an object the remote already carries.

The transfer's own write is handled where it happens rather than allowed out: a refused grant puts its staged
payload back and falls through to the ordinary reading, so a lost write costs the permit and not the tick.

The squashed commit is checked on **both sides** of that gate. The gate proves the checkout for itself, and a first
generation has no record to prove it against, so something committing over the worktree between the squash and the
freeze would be measured and published in its place while the caller went on to record the id it made. Refused
before, nothing is measured and nothing goes out; refused after, it is asked of the commit the gate actually decided
about, which is the only reading no window sits inside. Neither rolls back — whatever moved the checkout made a
commit nobody here can account for. A push that was allowed and then FAILED does roll back, and drops the approval
it abandons in the same breath: the gate records the squashed commit as one still owed a publication before the
push, and the reset leaves that commit only in the reflog, so a debt naming it would stop every later tick for a
publication that is never coming.

Every one of those resets takes the **ref and the index and leaves the working tree alone**, which is the difference
between restoring a branch and destroying work. A squash is a collapse rather than an edit — the commit it makes has
the same tree as the head it replaces — so on a checkout nobody touched, taking the working tree too would land in
exactly the same place. The two part where somebody wrote to the worktree between the squash and the reading that
refused it, which is the gate's first refusal: a tree that is not *provably* clean. Taking the working tree there
would throw that edit away to undo a squash it had nothing to do with, and it is the one repair a human cannot get
back. Left where it is, it survives the restore as the uncommitted change it was, and the retry refuses on the same
tree — the planning probes stop on a dirty worktree — rather than collapsing it into a squash nobody asked to carry
it.

The soft reset that makes the squash, the commit behind it, and each reset that puts a refused one back, are made only
once the checkout is proven the issue's own again (`creation._proven_checkout`), last of all behind the record's write,
the reset itself, and the gate's readings ([branch refusal](labels-and-state.md#branch-refusal)). A tree switched onto
the flat branch at the planned head, or at the squash, passes both the tree and the head proofs, and the reset would
collapse or put back that branch instead -- and one switched while the soft reset ran would have the staged collapse
committed onto it; each is refused (`naming.BranchRefused`) with nothing rewritten, committed, or put back, the switched
tree keeping its branch and its index, and the collapse record stands exactly as a process dying at the same point
leaves it, for the recovery that finds the checkout restored.

The entry is asked twice, and the first time is not redundant. One refusal there is a hole no lease covers:
**closing a pull request does not move its branch**, so a `--force-with-lease` succeeds against a publication nobody
can merge. Asked before the reset that rewrites the branch locally, a closed, merged, or unreadable pull request, a
dirty tree, or a head that moved costs a refusal with the reviewer-approved commits exactly where they were — and
the approval handoff parks and stays in `validating`, which is what it already does for every other squash
failure.

A rebase may not happen inside that window either. `late_collapse_*` freezes the branch out of the pre-tick base
refresh on the same terms the size gate's own records do, and on the strictest reading of the three — the key being
on the comment at all, `null` included — because that is exactly what the squash's own reader counts as a claim it
must refuse. A rebase there replaces the collapse with a commit carrying the base advance too, so the tree proof
below stops answering and the pull request is left on the history the record says was collapsed with the rebase
already force-pushed over it. The freeze ends when the record does.

A squash says what it is about to do before it does it, and that is what closes the window neither reading covers:
the process itself dying. The head being replaced, the base it is rewritten over, and how many commits go in are
written to the pinned comment between the entry and the reset (`late_collapse_head`, `late_collapse_base_sha`,
`late_collapse_count` — see
[`labels-and-state.md`](labels-and-state.md)), because past the reset none of the three can be read
back off anything: the head is off the branch, the base is not derivable from the object that replaced it, and the
count is gone with the commits it counted. That count is **walked** rather than taken from the commit subjects
beside it: `git commit --allow-empty-message` makes a commit that contributes no subject and one commit, so a count
derived from the subjects is short by however many of those a branch carries — which would record three commits as
two and have the recovery refuse a collapse it really made as miscounted, and read a branch of two as the single
commit that takes the nothing-to-rewrite road. The record covers the **one-commit subject rewrite** on identical
terms and records `late_collapse_count=1` for it: that branch carries one commit before the reset and one after, so
it is the shape whose interruption the branch itself cannot show at all. A write GitHub refuses stops the squash
rather than running it unrecorded — the approved commits stay where they are and the next tick tries again.

That write is a **request**, so the head and the tree are proved once more when it comes back. The worktree is
writable for the whole of it, and the reset behind it is `--soft`: the commit that follows takes the INDEX, so a
change staged in that window would be collapsed into the squash and force-pushed onto the pull request as work a
reviewer approved. Both halves refuse, the record of a rewrite that never happened goes with the refusal, and the
notice says which of the two moved — a tree that went dirty leaves the approved commits exactly where a human will
look for them, a head that moved has not been shown to.

The tick that comes back reads that record before it reads what is on the branch, and the order is the whole point:
a rewritten branch and a branch with nothing left to rewrite both carry one commit, under a subject of the same
shape. It also proves the record before it compares it to anything, the road that DROPS the record included — a head
edited onto the commit a finished collapse left reads as a reset that never landed, so a shortcut taken for one
would drop the record and hand on a branch of one commit, which is the nothing-to-rewrite road reporting success
over a remote still carrying the history the record names. What that road still owes is read rather than skipped:
the branch a record is dropped over is entered on its publication before it is handed on, so a remote that moved off
what the record named refuses there. Past that proof, exactly one branch may be dropped over: the one the record
still describes exactly, standing on the head it names over the commits it counted, which is the tick that died
before the reset ever ran. That drop is safe because the branch is the one the record was written over — the ordinary
squash collapses exactly the commits an approval was given for, and it cannot report success without pushing them,
since it goes through the entry, the rewrite, and the push and refuses if any of them will not have it.

Every other shape refuses. A head that matches over a different number of commits is a branch something rewrote
while the record went on naming its old tip. A branch carrying **nothing** over its base is the shape the ordinary
squash could not be trusted with: there is no rewrite left to finish and no history left to rewrite, while the
remote still carries every commit the record names. And a branch that MOVED off the recorded head is refused
whichever way it went, because nothing here can say who moved it — this recovery owns the tick from the moment a
record goes down, ahead of every route that could resume a developer, so work on top of the recorded head is work
nobody in this workflow made and squashing afresh would force-push it onto the pull request as history a reviewer
approved. The two ways it moved are still told apart in the notice, since what an operator does next differs: a
recorded head still reachable from the branch has the approved commits under whatever was committed over them, and
one the branch replaced has them only in the reflog.

The rest are **resumed** through the same leased publication the squash itself would have made — entered on the head
the record names, handed the pair the record holds as the transfer evidence no plan is left to supply, and finished
with the count only the record still has. A collapse that landed locally is measured and pushed; one the gate
already approved publishes on that approval; one an outstanding transfer permission licensed is re-asked in full and
publishes unmeasured; one a receipt says this issue's own push already put on the pull request is entered on the
*rewritten* commit instead, so it is the leased no-op that settles the receipt, the debt, and the exemption rather
than a second reading of work a human already ruled on; and a settled receipt whose handoff never finished is that
same state one step on, finished with the notice and the relabel it was owed.

No road above is taken over a tree this host cannot **prove** clean, the one that hands the branch back to the
ordinary squash included. The planning probes refuse on what git *named*, so a status that established nothing reads
to them as a clean tree; an install with `DECOMPOSE=off` freezes no entry, so nothing behind the rewrite proves
a tree either — and the terminal-safety barrier that *does* read the recorded pull request on every install reads
only whether it has ended, which is no tree proof. Between those two there is nothing else standing between an
unreadable worktree and a force-push, which is why the proof is owed before anything is classified rather than only
before the road that publishes.

None of it runs on the record's **shape** either, and neither does any road above it. A whole-looking record is one
somebody could have written, not one this repository ever produced, so four things it claims are proved against the
objects before any of them are compared to the branch: both recorded ends peel
to commits this host really holds, the recorded base really is a commit the recorded head was built on — a walk
between two histories that never met reports a number like any other, so the count is no ancestry proof — the history
between them really is the number of commits the record counts, and the commit on the branch carries both the tree
the recorded head left *and* that base as its one parent, which is what a squash produces exactly and by
construction. The parent is not decoration: the same tree re-parented onto a base that has since advanced is a commit
that *reverts* whatever that base added, and a tree comparison alone would push it onto the pull request under an
exemption a human granted a different change. A record that fails any of them
leaves the branch untouched and refuses, because every other refusal here knows what the branch is standing on and
can put it back while this one is the answer to not knowing. Anything else refuses on the terms every squash refuses
on — a pull request a human closed, a remote somebody moved off both heads the collapse accounts for, a tree that
stopped being provably clean — and the branch goes back only where nothing durable names what is on it. A record
this build cannot read **whole** refuses outright rather than being waved past, since the branch behind such a claim
is exactly the one commit that reads as nothing to squash.

A resumed publication that does not go out is rolled back like any other, with one exception: where the pull request
already carries the commit, that push sends nothing, so a request that fails is a transport failure over work the
remote has. Reset there, the checkout would come off a commit the pull request carries, the count the notice is still
owed would go with the record, and the next tick would find a remote that moved for reasons nothing on the comment
explains. Two readings say the remote is there and the **entry** is the stronger, since it is a reading of that pull
request taken this tick: a tip it froze equal to the commit about to be pushed, which it admits only where a durable
record accounts for it — so it covers the crash between a push and its receipt, where the receipt is precisely what
is missing. The receipt dated to this attempt is asked beside it for the road that read no remote at all. Neither can
fire on a fresh squash, whose entry was frozen before the commit existed; and the approval the gate writes before a
push, and the permission a transfer holds, are records a reset is *supposed* to drop, so neither is asked.

The record outlives the push, and the **handoff** is what ends it. The count on it is what the
`:package: squashed N commits to 1` notice is worded from and nothing else on the issue has one, and the notice is
owed only where history was actually replaced by less of it — a recorded count of one is the subject rewrite, which
collapsed nothing and announces nothing. A notice that was owed and did not post leaves the record standing and the
label where it is — the next tick republishes the
commit the remote already carries as the leased no-op it is and words the notice again. The write that ends it
lands **before** the relabel, because past the label the issue belongs to `documenting`, a stage that never runs
this recovery: a tick dying between the two would strand a claim nothing there could answer and lose the watermarks
the same write carries.

That write does not leave the boundary empty, though, because the relabel is a second call and can fail on its own,
and the write itself can land with its response lost. What it ends is the **claim**; what it leaves in its place is
`late_collapse_handoff_sha`, the commit the move is owed over — left by an approval that collapsed nothing too, over
the head it was given. An issue left on `validating` with nothing on the comment is one the next tick runs a second
reviewer on, over a branch already approved, squashed, and published — so the recovery route reads that record ahead
of the reviewer and moves the label instead, then drops it in a guarded commit of its own behind the label. Every
write of this tail is such a commit (`squash_writes.py`): decided on the report, `pr_number`, verdict, evidence,
review-subject, claim, report-debt, park, collapse, and handoff records as the reading behind it spells them, owning
only what it declares beside what the tick staged, and refused with nothing written, nothing relabeled, and the tick's
state withheld where any moved under it — what the tail posted then recorded, and its verdict retired where a record
the approval was proved over moved, a report owed among them — while one GitHub never confirmed moves nothing that
tick and is settled by the next from the record it may have left, with no second reviewer, squash, notice, or charge.
The readings ahead of those writes, and the one behind the verify gate, hold the tail to the same records as it last
read or wrote them, so a park or a collapse record another road puts down during any request is never cleared or
ended by the tail: nothing but what it posted is written over either, and the verdict waits. It is spent only while
the pull request is still standing on the commit it names: anything that moved the publication on — a docs pass that
pushed, a fix round, a rebase — has moved the work past the round the record was about, so it is dropped and the
tick goes to the reviewer rather than sending unread work to `documenting`. Being no claim of an outstanding
rewrite, it freezes nothing and refuses nothing — and it is held to the shape every other recorded end is, a whole
object id, because what it is spent on is a comparison against the head the pull request stands on and an issue
with no pull request to read has nothing else between such a value and a label moved past the reviewer.

A squash failure names which of **four** places it left the branch, so the park notice does not send an operator
looking at HEAD for approved commits that are only in the reflog — or to a reflog entry for commits that never left
the branch. The reading is exact rather than a default: an outstanding record read whole whose head is the head the
checkout is on is the rewrite that did not happen, and the approved commits are where a human squashing by hand
will look. A branch that moved off a recorded head this host really holds is two shapes, and the *ancestry* tells
them apart — a recorded head still reachable from HEAD is BURIED, with nothing rewritten and the approved commits
under whatever was committed on top of them, and one the branch replaced, or whose ancestry git would not read, is the
collapse, whose reflog entry the notice names. Anything else — a record this build cannot read whole, a recorded head no
object here answers to, a checkout that would not report its own head, or the record-write race, which drops the record
as it refuses — is UNKNOWN, and the notice says so rather than claiming any place at all.

What the gate measures is what the pull request would **come to**: the count is
three-dot from the base the *remote* names to the candidate commit, exactly as it is before the first publication, so
it is the whole pull request rather than the diff this one push adds. Without it a branch could be grown past
`MAX_ADDED_LINES` one small fix at a time, which is the outcome the gate exists to prevent.

**The commit the caller named is the commit the gate decides about.** Every seam that reads a head for itself names
it, whether a developer ran for it or not — the docs pass, the squash, both conflict resolutions, the crash-recovered
conflict push, the auto rebase, the base-sync crash recovery behind it, the shared fix disposition, the no-feedback
bounce naming the commit its branch reading counted and froze, and the timed-out recovery naming the commit it
publishes as the killed round's — and the gate proves the checkout again, because a caller's word is not a proof.
Between those two reads the worktree is writable, so a commit landing there is a *different candidate*: measured,
pushed, and recorded by the gate while the caller goes on to stamp the id IT read as what it published — in the notice
it posts, the audit event it emits, and the round it records. So the caller names it, and a checkout standing anywhere
else parks `late_measurement_failed` — before anything is persisted and before anything is pushed, since a refusal
after the freeze leaves a record about the wrong commit and one after the push leaves the wrong commit on the pull
request.

The approval a crash left owed a push names its commit too, off the record rather than off a read: a debt is a claim
about ONE commit, and the checkout is proved to be standing on it before the gate is entered. Read once and named, that
proof and the gate's own reading are about the same approval — a commit landing between them is refused rather than
published under a decision taken about another one, with the debt dropped as paid. Empty only for the seams that
genuinely read no commit (the reconciliation answering a recorded pair), where the head this gate proves is the whole of
the answer. A seam that publishes a checkout it did not just write is not one of those: nothing in that checkout is its
own output, so the commit its reading placed is exactly the one a head moving under it would be measured and pushed in
place of.

**The head a round began at is named too, and it is the PUBLICATION's rather than the checkout's.** A fix or docs
round opens with the branch in sync with its pull request — the reviewer just read that head — so the head the run
started on is the head the publication was standing on, and it is what the round hands the gate. Left for the gate to
read afterwards instead, a push somebody else landed while the agent was out becomes the lease: the candidate was
built on the head the branch used to be on, so the force-push puts it there and takes the other push with it. Named up
front, the two readings of that one fact disagree and nothing is measured or pushed at all. The timed-out recovery
and the seams publishing a commit an earlier tick stranded all
name the remote tip their own proof was taken against — the probe fetches the branch and compares HEAD to that tip, so
the tip is what their push replaces, and a head somebody landed between the probe and the push disagrees with it
rather than being adopted as the lease and force-overwritten by work proved against the head it used to be on. A tip
nothing could read is no head either, and refuses there rather than publishing against one.

**A dev fix PROVES that head rather than assuming it.** The in-sync reading holds only while nothing an earlier tick
left is still sitting on the branch. A resume that parked with a commit unpublished, and one a shutdown killed before
anything was recorded, each leave the checkout one commit above the pull request; a retry that commits again leaves it
two above, and the head that retry began at is the stranded commit, which the pull request has never carried. So the
shared fix disposition takes the stranded probe's reading for a run that COMMITTED as well as for one that did not, and
hands the gate the remote tip that reading was compared against. Read off the head the run began at instead, the entry
names a publication the pull request cannot be matched to and parks `late_measurement_failed` — and every retry behind
it parks the same way, so the accumulated code and the report describing it never leave the checkout. Where the probe
refuses about the REMOTE — a failed fetch, a divergence git would not count, a remote that moved, a checkout that
moved under the count itself — a run that committed falls back to the head it began at, where that one read:
it is the in-sync reading and the one the gate then refuses on
if the pull request has moved at all: none of those is evidence against the commit in hand, and the push they produce
is leased to a head a remote that really moved rejects rather than overwrites. A tree that is not provably clean is
the refusal that is not about the remote at all, and the disposition stops the publication on it before the push
rather than pinning one — that proof is the shared dev-fix publication's own, which is why it holds whatever
`DECOMPOSE` is set to.

**What the gate hands back is spent on the push.** Not merely its permission: the commit it measured, and the head the
entry froze. The push is named against the first, so a checkout another tick, an operator, or a stray descendant moved
between the reading and the push publishes the measured commit rather than whatever it became. It is leased against
the second (`--force-with-lease=refs/heads/<branch>:<sha>`), so a pull request somebody pushed to inside that same
window rejects the push instead of being adopted as the lease and silently overwritten by work measured against the
head it used to be on.

Two of the three frozen facts are the **caller's** where it has them, and both because a fact this gate would
re-read is a fact that can have moved since the caller acted on it. The *head* is the caller's: the conflict and
base-sync publications each read the remote themselves and pin their push to what they read, so freezing anything
else would leave the immediate push refusing a head that moved while a settled adjudication — which re-pins from
the record — pinned to the head that moved and overwrote it. It is **checked** against the head this gate reads
rather than substituted for it: the two are readings of one fact, the tip of the branch the push is going onto, so a
disagreement is somebody else's push landing mid-tick and refuses. Preferring either would freeze a head that is not
what the branch would be pushed onto — and an oversized candidate would then be persisted and routed to the
adjudication on evidence already overtaken. A caller-named head that is not a whole object id refuses for the same
reason one step earlier, rather than falling back to the read: a caller that established a head made its own
decision on it, and a fallback would pin the push to a fact that decision was never taken over.

The *stage* is the caller's on the one route that relabels remotely and then publishes in the same tick (the reviewer's
`CHANGES_REQUESTED`, which flips to `fixing` before the dev spawn): read off an issue object that flip did not go
through, the label would freeze the state the issue has left and a settled verdict would continue there. Whatever the
caller names is still checked, and against the five states that publish onto a pull request the remote already carries
rather than against the transition graph. Where the switch kept the candidate out of the gate no entry was frozen, so
this owner read no pull request and has no head of its own — but the push is not unleased, and goes out unnamed only
where the checkout cannot name its own head. The COMMIT is named off the checkout, because the switch keeps candidates
out of the measurement and not out of a push that knows what it is publishing; a checkout
`late_publication._checkout_head` cannot prove standing on a commit pushes the branch as it stands. The LEASE is
whatever the CALLER established: the conflict and base-sync publications each read the remote for themselves, and
dropping that would make `DECOMPOSE=off` the setting that turns a force-with-lease into a blind force-push. Where the
caller established none, the seam reads the remote's tip itself and pushes under that lease, once the checkout is proven
the issue's own behind the read. Both steps behind the push are
claims about that one object id: the receipt that records what reached the remote, and the proof that the checkout is
still standing on it. An unnamed push gives them no id, so the receipt is not recorded and the proof asks only whose
checkout it is: compared against an empty name, a checkout that never moved would read as one that did, so a landed push
would record an empty receipt and then park the issue for a head sitting exactly where it was left.

**What the caller established is applied before the switch is asked, not after.** *Answering a recorded reading* is
one of the states `DECOMPOSE=off` has nothing left to say about, so such a call is entered, named, and leased
whatever the switch says. Asked over a subject the caller's terms have not been applied to, the switch would read one
as new work and hand back a push with no commit to name and no head to pin — the two races the naming and the lease
exist to close. That is the shape a retry lands in: an entry that refused persists no generation, deliberately, so a
tick taken after the switch was turned off has nothing on the pinned comment to tell it from new work and only the
caller's own terms say which it is.

That claim is carried separately from *no developer ran*, which is the wider fact beside it and decides something
else: whether a head that is not the recorded candidate is a resumed developer's fresh output or a checkout something
moved. Every seam that answers a recorded reading also has no agent behind it, and several that have no agent behind
them answer nothing — a base rebase, a conflict resolution, a divergence publish, a recovery push — so collapsing
the two makes the switch measure exactly the fresh work it exists to leave alone.

**The lease outlives the record that froze it.** The write that approves a candidate retires the generation, and the
head it froze goes with it — while the push that approval licenses has not run yet. So the head is carried on the
approval as `late_approved_lease`, and it is what every later push for that commit is pinned to: the retry after a
failed push, which skips the measurement because the commit is already approved, and the ordinary implementing
publication an authorized settlement hands the candidate back to. Without it both would read the pull request's
CURRENT head and adopt it as the lease, force-overwriting whoever pushed in between with work measured against the
head it used to be on. It is dropped by the same write that drops the approval — the push that lands, an approval
superseded, or a hold that routes the issue to adjudication instead.

**An authorized settlement publishes, then continues at the stage it came from.** The checkout is re-proved first
— provably clean, and standing on the accepted commit — because an adjudication is a human reading a diff over hours
with the worktree writable the whole time, and a verdict settled from a recorded answer has no run behind it for the
read-only proof to run against. Naming the accepted id would put the right commit on the remote either way, and that
is the danger: every stage past this one works from the checkout, so one left on an unmeasured descendant reaches
review, a squash, and a merge with nobody having read it.

It is proved **again** on the road out, and on both roads: a push is a request, and the worktree stays writable
across it, across the pull-request read behind it, and across the whole stretch a retry finishing an interrupted
settlement has left it unwatched. So the reading that decides whether the accepted commit may be handed on is taken
last, after the push — including the leased no-op a pull request already carrying the commit still makes. Failed,
the publication stands and the handoff stops: the branch has the accepted commit either way, the generation stays
live, the label stays on the adjudication (`late_pr_unreconciled`), and a tick taken once the worktree is back on
that commit finds the pull request already standing on it and finishes from there — nothing sent a second time,
no agent re-run. That retry writes the code-publication receipt its push may have died before, as the push would
have: the accepted commit, the head the verdict was measured over, and the pull request it was frozen on. The stage
it continues at reads that receipt -- a conflict round records its rewritten head's report debt off it.

The push belongs to the
settlement because the settlement is the last tick holding the evidence: the verdict was taken against one pull
request standing on one head, the reconciliation a moment earlier proved both are still what they were, and the
retirement behind it takes the record that said so away. So the branch is put where the verdict said it may go —
named against the accepted commit and leased against the frozen head — and only then is the label handed on, to
`late_source_stage` rather than to `workflow:implementing`. That stage is the only owner of the completion the
candidate still owes (the docs watermark and its `in_review` handoff, a conflict round, another reviewer look), and
two of the five have no publication seam a resumed tick would even reach. The one candidate it does not own is an
auto-rebase replay the generation took over: a head this orchestrator rebased, owed a report and a review that only
`workflow:validating` pays and runs -- and `workflow:documenting` and `in_review` hold their handlers while that report
is owed -- so it is handed to `workflow:validating`, where the rewrite finish sends every rebase it routes, with
every record of the stage it came from left standing for the road back through it. A push that does not land parks
with the label still on the adjudication: the exemption and the approval are already durable, so the retry asks for
the same commit against the same head.

The window between that push and the label is the one the record alone cannot answer, and it has its own
recognition. A tick that dies in it comes back to a live generation whose pull request is standing on the **accepted
candidate** rather than on the frozen head — which is this settlement's own push, not somebody else's movement. Read
as movement it would refuse the very publication this verdict made, forever, and park the issue
`late_pr_unreconciled`; recognized, the retry finishes the label and the retirement it never reached, records no debt
for a push that already happened, and pushes nothing a second time.

What qualifies that head is a **durable record of the push**, not the commit on its own: `late_approved_sha`, written
with the exemption in the write immediately ahead of the push, or `implementing_published_sha` read with
`implementing_published_lease` and `implementing_published_pr`, the group the push itself writes in the same write
that drops the approval. One of the two is on the comment for every crash past that write.
On a **fresh** pass neither is, and nothing of this workflow's has touched the remote yet — so a pull request that
has left the frozen head for the accepted candidate got there because something else put it there, an agent that
pushed its own commit being the plain case, and it refuses with every other moved head. Taking the commit alone as
proof would hand a stage a publication nobody proved and release a candidate the adjudication never pushed. The
receipt is read with its head for the same reason it is at the gate: it is never cleared, so an accepted candidate
published in an earlier round is one it goes on naming, and a pull request rewound onto that commit would otherwise
read as this settlement's push having landed. The head it replaced has to be the head this verdict was measured
over, and the pull request it names has to be the one the verdict was frozen on: a branch pushed from that head onto
a publication since closed and *replaced* by another on the same ref agrees with both of the others.

**An authorized settlement says what it accepted, then retires the cycle.** Past the handoff label, on either road —
a candidate nothing had published, or one measured onto a pull request the remote already carries — one comment goes
on the issue immediately before the write that drops the generation (`late_handback.py`), so a crash between them
costs at most a repeated comment. It names the accepted commit, the additions measured and the ceiling recorded on
the generation, the human operator whose `/orchestrator authorize-oversized <commit>` is the only road here, and the
exemption's scope: that commit only, with anything committed on top of it measured again. Beneath that, under
`Decomposer rationale:`, it quotes `late_result_rationale` exactly as the record kept it — never a reply, so the
authorization's own tick and a fresh process finishing the settlement after a crash quote the same text, a rationale
cut at `MAX_RATIONALE` still ending in its truncation marker, and neither spawns an agent — through the rendering a
park notice quotes an explanation with (`late_notice.py`): blocked off so a fence line or HTML-comment opener in it is
shown rather than obeyed, with the whole body inside one comment. Where the record holds no rationale a reader can use
— a result written before the key existed, or a blank, non-string, or over-bound value — the comment says
`Decomposer rationale was not recorded.` instead. That sentence is display only: nothing writes it, or anything
derived from the explanation or the verdict category, into the pinned state, and the settlement proceeds exactly as it
would with a rationale. None of this moves the contracts around it — a `single` still parks `late_single_decision`
until that authorization, the barriers and step order above stand, and the label handed on is still
`late_source_stage` -- `workflow:validating` for a taken-over auto-rebase replay -- or `workflow:implementing` for a
candidate nothing had published. The rationale remains issue prose, outside the closed late-event and analytics schemas;
its storage contract is in [`labels-and-state.md`](labels-and-state.md#the-late-run).

**An authorized settlement proves its publication before it hands the candidate back.** A pre-publication verdict
searches for the pull request its commit is on and drops a recorded pointer that turns out settled, because losing it
costs nothing: the publication finds or opens the pull request the work needs. A post-publication verdict knows
which pull request the reading was about, so it checks rather than searches, and a check that fails **parks**
(`late_pr_unreconciled`) instead of dropping what it could not confirm. Dropping the number there would push onto a
branch whose pull request a human settled and open a second one for a change that was adjudicated against the first;
publishing over a head that moved would publish on a reading the branch has already overtaken.

Five checks, in the order their costs run. The **receipt group** comes first and asks the remote nothing: this road
reaches the transport without the size gate's own door, so the push it makes writes a fresh group over whatever the
comment carries — and a group that does not read back whole is the one record that write destroys rather than
corrects. Then the reading itself, which has to have come back and to say the pull request is still **open**. Then
the **repository** its head lives in, because a fork carries this repository's ref names over its commits and would
otherwise agree on everything below. Then the **branch**, compared against the one this settlement resolves for
itself and pushes, since the number and the branch are separate fields on one pinned comment and a pull request open
anywhere else is one the push would never touch. And last the **head**, which has to be the one the entry froze.
Every refusal leaves the verdict, the exemption, the approval and the record exactly as they stand.

**An authorized settlement of a taken-over auto-rebase replay records the report debt its push leaves.** A generation
whose `late_auto_rebase_replay_sha` names its own candidate took that candidate over from the auto rebase that made it
(`workflow/engine/rewrite_takeover.py`, see [labels-and-state.md](labels-and-state.md#late-generation-state)), and
the ownership licenses nothing on its own: the replay is published only on this road, under the operator's
authorization of that exact commit, through the same five checks and the same push leased to `late_published_sha`,
so a pull request somebody pushed to refuses it here or at the lease and records nothing. What the ownership adds is
the report the replay leaves owed, since no developer report is about a head this orchestrator rebased: once the push
lands, or a retry finds it landed, `late_replay_debt.py` records `developer_report_rewrite_debt` from the frozen pull
request, the branch pushed, `late_published_sha` as the head that push replaced, and the replay -- carried onto a
standing debt as any later rewrite is, and proved by the
code-publication receipt naming exactly that push, in a write of its own before the label hands the head to
`workflow:validating`, where the claim is held and paid as every orchestrator rewrite's is (see
[the rewritten-head report debt](#the-rewritten-head-report-debt-every-dispatch)). The same write puts a spent
`review_round` back to zero, as the rewrite finish does for every rebase it announces: the reviewer is handed a head no
round of its own produced, and a cap the earlier rounds reached would otherwise park the issue on a review that never
ran.
The ownership stays on the generation until the retirement drops it, so a retry after a landed push records the same
claim without pushing again; a proved claim with no room on the pinned comment parks `late_pr_unreconciled` with the
push kept and the generation live, and the next tick records it once room is made. That park is measured first -- its
flags, and the ledger entry and watermark its notice adds, at the widest id -- since it grows the same full comment;
where it does not fit either, nothing is posted or written, and the comment as it stands, the receipt and the
generation's ownership on it, is what the next tick asks again from.

The entry is what a call taken past publication has and one taken before it does not, and all three of its facts are
frozen before any effect because a later tick could re-derive none of them: the **stage** the gate is taking the issue
out of (gone the moment `workflow:decomposing` replaces it), the **pull request** the work already has (which is what
the cycle-marked hold then goes on, recorded under `late_plan_pr_number` beside its own head and the description it
displaced), and the **head** that pull request is standing on (which the next push to the branch moves). They are
written as `late_post_publication`, `late_source_stage`, `late_published_pr_number`, and `late_published_sha` beside
the frozen pair, so a record on the pinned comment says which side of publication it
was entered on and an analysis groups on the field rather than on its absence
([`labels-and-state.md`](labels-and-state.md#late-generation-state)). The stage is checked against the five that publish
onto a pull request the remote already carries rather than against "has an edge to `workflow:decomposing`", for the
reason that entry gives: the record refuses to be entered on any other stage, and one hand-edited onto the comment reads
back as no publication context at all.

- **At or below the ceiling** → the ordinary push onto the branch, unchanged. The generation is dropped ahead of it,
  and the `late_approved_sha` the retirement recorded is spent by the push that pays it — a debt left standing would
  freeze this branch out of the pre-tick base refresh with nothing coming back to drop it.
- **Unmeasured but published** → the same debt, for the same window. A candidate an adjudication exempted, or one a
  fresh commit superseded with the switch off, froze no generation of its own, so between the gate letting it through
  and the push that carries it there is committed work on the branch and nothing on the issue naming it. So
  `late_approved_sha`, its lease, its `unmeasured` basis, and `late_spends` go down before the push, and the
  reconciliation ahead of every handler pays them: without that a tick dying in the window comes back to an issue that
  has published nothing, resumes a developer over the head the pull request already carries, and hands the gate a
  candidate whose two readings of that publication no longer agree. Recorded only where the push will MOVE the
  publication — one that finds the pull request already standing on the commit has nothing to receive, and a debt
  written there would be paid by a republication closing a round the tick that really published it already closed —
  and never over a debt the issue already carries for that commit, whose lease was frozen by the tick that granted it.
  The head it is recorded against is the one the push is pinned to, which is the entry's where there is one and the
  CALLER's where the switch kept the candidate out of the gate: nothing froze a publication there, but the push still
  moves one, so the window is the same and `DECOMPOSE=off` decides the measurement rather than the account of what a
  push put where.
- **Strictly past it** → nothing is pushed. The pull request stays on the head it was standing on, the measurement and
  the entry are made durable, a notice naming the pull request and that head goes on the issue, and the label moves to
  `workflow:decomposing` — from whichever of `workflow:validating` / `in_review` / `workflow:fixing` /
  `workflow:resolving_conflict` the fix loop was reached under, which is why each owns that edge.
- **Seven refusals**, each a push the gate would otherwise wave through on evidence nobody took, or a stage run over
  a candidate nobody read. A frozen pair whose **checkout is not on this host** stops the tick outright rather than
  letting the stage carry on: the commit is on a host this one is not, so the refusal owes a human — announced once,
  since a checkout that stays gone must not put a fresh notice on the thread every poll. The next five are a tree
  that is not
  *provably* clean (a `git status` that established nothing names no paths, which is what a clean tree names too — a
  dirty one still parks naming its paths one step earlier), a pull request nothing could read, one that is closed or
  merged (nowhere for the push to land), a head the caller named that is not a whole object id or that disagrees with
  the head this gate reads (the two are readings of one fact, so a disagreement is somebody else's push landing
  mid-tick), and a head that has moved off what a live record froze (the frozen pair no longer says what the pull
  request would come to; the record is left naming the head it froze rather than re-entered over the one that
  landed). The disagreement has one carve-out and it takes a **durable record of a push**, never a matching commit: a
  tip named by `late_approved_sha`, by a live generation's candidate, or by `implementing_published_sha` read
  *together with* `implementing_published_lease` — the head that receipt replaced — and `implementing_published_pr`,
  the publication it went onto, is this issue's own push having landed and is finished rather than refused. The
  caller's candidate on its own is not evidence: on a fresh attempt
  no push of this workflow's has run, so a tip that merely happens to BE that commit says an agent pushed it, and
  forgiven there the gate would measure and route the very candidate it is holding back. Nor is the receipt on its
  own, which is never cleared and would read a pull request rewound onto a commit published rounds ago as this tick's
  push arriving — and where the checkout is standing on that same commit, every local fact agrees and none of them is
  about this round. The head the push was PINNED to is what dates the receipt, and a rewind cannot supply the one a
  caller froze; the number it names is what says which publication received it, and a branch pushed from that head
  onto a pull request since closed and replaced satisfies the other two without it. Each parks
  `late_measurement_failed` with nothing
  pushed and no label moved, and the typed failure reaches both sinks under the stage the reading was taken in. The
  seventh is an approval whose **lease cannot be read** — absent, or not a whole object id. The lease is the whole of
  what keeps the push it licenses off a pull request somebody moved, and the one fallback available here is the head
  read NOW, which is exactly the move it exists to catch. So it parks with the rest rather than pinning to the
  present.
- **A reading the gate did take and could not finish is answered one step earlier, and on two of its steps a human is
  not asked at all.** Those seven refuse a record or an entry; this is the diff itself failing, and it goes through
  the same `late_parks` owner the implementing seam's readings do, so what a thread, a stream, and a base refresh see
  here is what they see there: the reason is `late_measurement_failed`, the record is one `late_failure` carrying
  `measurement_failed` with the `MeasurementFailure` step and the line that step wrote beside it, and a notice is an
  ordinary comment carrying the same hidden `<!--orchestrator-comment-->` marker every park's does — so a tick held
  silently posts nothing, leaves no marker, and moves no comment watermark, while an announced one is read back as
  this orchestrator's own exactly as every other notice is. `base_unreadable` and `base_absent` name the TRANSPORT
  between this host and the base rather than the work, so they are bounded as
  [the implementing seam](#_handle_implementing-label-workflowimplementing) bounds them — three consecutive misses on
  one pair counted with nobody mentioned, the fourth parking and mentioning a human — and every other member parks on
  its first miss.
- **A park here bounds the mentions rather than the readings.** The frozen-pair reading below runs ahead of every
  handler on all five of these stages and is not gated on the park, so a parked pair is re-measured once a poll — the
  recorded base asked for as that exact object where one was named, and the remote asked again only where the failure
  left none — and a transport that comes back settles the park with nothing said on the thread. What that costs the
  issue is bounded to one sentence per thing there is to say: a reading stopping at the step `late_measurement_failure`
  already names repeats a sentence the human cannot answer any faster, so the tick is held silently — the typed
  `late_failure` still reaching both sinks, since those polls exist nowhere else, and a base id the remote finally
  names still recorded, since it is what the next retry asks for — while one stopping at a *different* member is a
  different next move nothing else would report, so it is announced once and takes that field's place. No miss is
  counted for either: the bound is spent. The refusals on this page that announce once are keyed on the standing park
  and nothing else — a missing checkout, a reading stranded on another stage, and a record nothing can parse are each
  a wall this process cannot walk back from, so any tick finding the reason already there is held. Only the reading's
  own guard asks more, because a reading is the one of them that can come back: the latch as well as the reason, the
  pair the park was taken over, and the step its notice named. A base that IS reached puts the count back to zero and
  leaves the member alone, since reaching the base is not the last step a reading can stop at; the verdict a reading
  that HAPPENED settles clears both, and retires the park with them.
- **A hold closes the caller's own bookkeeping.** The gate holding a candidate is not a park — the commit is on the
  branch and an authorized settlement publishes it from there — so what the caller's tick was in the middle of is
  finished even though its tail never ran, and no later tick of that stage can do it: a settled adjudication
  publishes before handing the issue back, so the resumed stage finds nothing left to push. Each caller therefore
  says up front what its hold owes, as pinned fields written inside the routed hold's own durable write, *ahead* of
  the relabel; applied afterwards they would be lost to any crash in exactly the window the relabel opens. The fix
  loop spends the reviewer round the rejected head superseded. The docs pass leaves `docs_settled_sha`, the head it
  produced, because the pass itself is over and only the `in_review` handoff is still owed. A conflict resolution
  leaves `conflict_settled_outcome` / `conflict_settled_sha`, because the resumed tick reads a published resolution as a
  branch already standing on its base — the no-op flip, which emits `base_up_to_date`, resolves nothing, and stamps no
  `last_conflict_resolved_at`. Each receipt is read back only when the branch is in sync with its remote AND standing
  on the commit the receipt names, since a verdict that parked or a label a human moved leaves the same receipt over
  a commit still on disk; ahead of the remote it stands and the ordinary recovered-commit road carries the commit
  back through the gate. In sync is not the same claim as CARRYING it — a replacement host rebuilds the checkout from
  a pull request that has moved on and gets a branch level with its remote and standing on somebody else's head — so
  the head is proved against the checkout rather than inferred from the counters, and that proof carries the remote
  with it: the caller fetched the branch before counting and refuses a checkout behind it. A receipt that is not a
  whole object id, or a head this host cannot peel, leaves the receipt exactly where it is for a tick that can prove
  it. Spending is asked
  of the measurement rather than of the label, because a reading nobody could take also stops the tick with a
  generation on the pinned comment — and that one IS a park, with the developer's work still pending and nothing of
  its caller's spent.
- **What a hold owes is durable, because the tick that owes it may not be.** The freeze is durable and the count that
  follows it is not, so the same crash the reconciliation exists for lands between them — and that tick has no run
  behind it to re-derive a reviewer round, a cleared fix batch, or a stage tail from. So `late_spends` goes down in
  the same write as the pair, as `[[field, value], ...]`, and the reading ahead of the next handler restores it
  before it re-enters the gate. Written only while the pair still awaits its count, which is exactly the window it
  pays for: a record carrying a number was answered by a routed hold that spent this on the way past, and rewriting
  it there would leave a spent claim for a later reader to apply twice. It sits inside the generation's own key
  group, with the one exception the approval makes: the write that approves a small candidate retires the pair
  before the push it licenses runs, and puts these back inside it, so a push that misses leaves the next tick both
  the commit to publish and what publishing it closes. Restored, an oversized retry routes having closed exactly
  what its caller would have; a landed push closes them in the write that carries its **receipt**.
- **Every landed push closes what its route owed, in the receipt's own write.** Not only the reconciliation's. Past
  that write the approval is gone and so is the generation it was granted under, while the caller still has a relabel
  and a write of its own to make — so a process dying in that window would come back to a published commit, a label
  already moved on, and a round frozen at what the tick before the push had, with nothing left on the comment saying
  one was owed. The routes hand in the value they computed BEFORE the push and re-apply that same frozen pair once
  the call returns, which is a no-op where the gate already wrote it and the count where a push nothing could NAME
  never reached that write. Re-reading a counter there instead would count one round twice, which is why the value is
  read once per route and carried. And the write is skipped where the pinned comment already says all of it — a
  retry over a publication the remote is already standing on, whose round the tick that landed it closed in this
  very write. A push that MOVED the publication is not that retry, and there the receipt alone proves nothing: it is
  never cleared, so a pull request somebody rewound and this tick pushes BACK to a commit published rounds ago
  arrives with the receipt naming it and no debt beside it while the round behind this push is still uncounted and
  its fix batch still pending — and the only write carrying any of that would be the caller's own a tick's work
  later. So a moved publication settles whenever a pair the route owes is not already the value on the comment, and
  a push that had nothing to send does not: the routes that read their owed value off the counter would compute a
  higher one here and count the same round twice.
- **`DECOMPOSE=off`** is asked ahead of all of it, so an install running that way neither reads the pull request for
  the *measurement* nor parks over one. The terminal-safety barrier immediately before the push reads it regardless,
  on every install: what the switch decides is what enters the reading, not whether a pull request somebody merged may
  be force-moved. As at the implementing seam the switch decides only what ENTERS the gate: a record naming the commit
  in hand, or a commit an approval owes a push for, enters it either way — the ordinary approval then publishes on its
  record without a reading — while a record naming some other candidate is one this commit supersedes, so it is
  retired and the fresh commit publishes unmeasured. The squash asks
  it for itself, ahead of the pull-request read the switch exists to save, over a subject whose `answering` is false
  — the flag the switch is asked against, and one a squash never sets: the commit it publishes is one it makes
  itself. Nor does the switch reach the naming. A caller that named its candidate is still proved against
  the checkout, because the proof is local and what it buys is the one comparison the naming exists for — the switch
  keeps candidates out of the measurement, not out of a push that knows which commit it is sending.

**The freeze is a resumable step, not a window.** The pair goes down with `late_phase=measuring` before the diff is
counted, so a tick that dies in between leaves a record naming both commits with no number on it — and nothing on the
stage it was entered on would go back for that by itself. So the dispatcher asks for it, in `_pinned_state_refuses`
beside its other late-domain guards and ahead of every handler: a generation carrying a whole publication group, no
count, and a `late_source_stage` equal to the label the issue is wearing — and one of the five that publish onto an
existing pull request, since a group naming any other state is no context to measure from — is measured *first*. Small
retires the record and PUBLISHES it -- named against the commit that was measured and pinned to the head the pair
froze -- and the handler runs behind that push; past the ceiling routes the issue to the adjudication and the handler
does not run; a refusal parks and attempts the write of its flags itself, its answer not checked, since nothing runs
behind it to write them, and so does a push that was allowed and did not land. The publication is the reconciliation's
own because nothing goes back for it: the reading is settled and the record is gone, so a handler run behind an
unpublished candidate spawns a reviewer over a pull request that never received it — and an approval past that finds
one commit on the branch, squashes nothing, and hands an unpushed head to the docs pass, which reads it as recovered
work and skips the pass it was relabelled for.

**An approval with no generation behind it is the same window one step on.** The write that approves a candidate
retires its generation in the same breath, deliberately and before the push, so a tick that dies past that write
leaves nothing for the frozen-pair reading to answer — only `late_approved_sha` naming a commit the pull request never
received. So the dispatcher pays it too, ahead of every handler, under the id the gate decided about and the
`late_approved_lease` it decided against: both live only on the approval by then. The **lease** is what says the
approval was taken on the published side at all, so an implementing-seam one — which froze no publication head —
is left to the publication that owns it and chooses its push's lease, and an issue under
`workflow:decomposing` is left to the settlement that is still reconciling it. The same approval also stands
after a push that landed over a checkout it could not prove (below), naming the landed commit on both halves, so
paying it is a no-op push and the
proof again. It is paid only from a checkout still standing on that commit, because an approval is a claim about ONE
commit — and a checkout that is absent, unreadable, or standing elsewhere **parks** rather than standing down. The
debt says a commit was allowed to join the pull request — measured or not, as its basis records — with its push or its
checkout proof still owed, so a handler run behind any of those works from a publication or checkout nobody showed the
approved work is on: the reviewer votes on a head nobody adjudicated, the merge gate offers a human that head, and the
docs pass commits on top of it. Announced once, since an operator has to put the checkout back before anything
changes.

A branch some owner deliberately moved OFF the approved commit never reaches that refusal, because an approval whose
commit was abandoned is superseded and the owner doing the abandoning drops it: the auto rebase's reset — which puts
the branch back on the pre-rebase SHA when its own push is refused, leaving the approved commit only in the reflog —
clears the approval with the whole record of the attempt. Both drops are held to that reset LANDING. A reset git
refused abandoned nothing, so the approval still names a commit the checkout may be standing on and the record beside
it is the only account of which attempt put it there; dropped there, the next tick would have no anchor to bring the
recovery back with and no id to ask for the candidate by (see
[`labels-and-state.md`](labels-and-state.md#pinned-state)).

The same answer is asked at the no-feedback bounce, which reaches a missing checkout on its own: a publication that
finds no worktree has always simply not published, and with a pair frozen and never counted that is not enough. No
developer ran on that tick, so it is taken as a **reconciliation** — a head that is not the recorded candidate is a
checkout something moved rather than a run's output, and it is refused rather than measured.

**A record that CLAIMS a reading it cannot produce stops the tick too, ahead of both.** Every field in this domain
is read fail-closed, and for the readings the gate itself takes that is the whole answer: a value it cannot use is a
value it does not have. Ahead of the HANDLER it is only half of one — a publication group missing its stage, its
pull request, or its head parses as no group, and an approval missing the lease it is spent with parses as no
approval, so both of the questions above answer "nothing owed" and the stage runs. So the raw fields are read first,
on the five stages that publish onto a pull request the remote already carries: a marked group that cannot name all
three, an approval that cannot produce its pair, or a settled transfer's `late_rewrite_proof` standing over a
permission, a phase, or a reading nothing can report from, parks `late_measurement_failed` with nothing pushed and
nothing discarded. None of the pieces is recoverable from anywhere else, so the refusal owes a human — announced
once, since a fresh notice every poll is a mention nobody can answer any faster. Those five are named off the
transition graph's
own set rather than derived from it: `workflow:implementing` has an edge to the adjudication too and is **not** one
of them, because its approval carries no pull-request head by design — the implementing seam freezes no publication
head — so a crash between the two leaves exactly the shape this would otherwise call damaged and park instead of
finishing. `workflow:decomposing` is asked only the publication group and the transfer proof, because the settlement
there holds the reading and the approval half-decided, while a group or a proof it did not write is one it cannot
repair.

**Both of those roads end in a push, so what is over is asked ahead of either.** The terminal that drains finished
work runs inside the stage handler, which is *behind* this owner — so without a barrier the crash window the whole
reconciliation exists for becomes the way work reaches a pull request nobody can merge. Two facts are read and both
hand the tick straight back: the issue OBJECT, and the PULL REQUEST the record names, which the issue's own flag
cannot show — a merge leaves the issue open until a terminal reads it, and a merged or closed pull request is nowhere
for this push to land, so without this the road ends in `late_measurement_failed` and parks a human over a
publication that is finished. The pull request is read fail-*open*, so a remote that would not answer falls through
to the road that takes its own reading and parks with the reason it fails for — and it is read *behind* the three
record questions rather than at the owner's door, since it is a request and the only ticks its answer can change are
the ones with something left to reconcile. Behind either, the handler's own terminal marks the issue `done` or
`rejected` with the generation, the receipt, the branch and the debt left exactly as they are.

Everything spent past that point — the stage check, the checkout probe, the remote read, the diff — is time a poll on
another worker can find the world changing in, so the gated publication carries a barrier of its own immediately
before the push and nowhere else in it. Two things can have ended there. The *pull request* is asked first and is the
one nothing above catches: the gate refuses to **enter** a call on one that is already over, so the only way one
reaches the push is by merging or closing in the window behind that reading — and its branch is still at the head
this tick froze, so the lease succeeds and the force-push moves a merged pull request's branch back onto the commits
it merged. That reading is fail-*closed*, the opposite of the same one at the door, since there falling through costs
a poll and here a branch nothing can put back; and it is taken for every push onto a pull request the record names,
`DECOMPOSE=off` included — that switch decides what enters the *measurement*, not whether a merged pull request may
be force-moved. A record that cannot **name** one refuses ahead of that reading, with no absence carved out: every
road reaching this barrier publishes onto a pull request the remote already carries, so a field that is gone and one
the comment carries and no reader will type are the same refusal. Reading the second as "nothing to check" is how the
barrier fails open — every identity here is read fail-closed, so an unusable one comes back as no identity, no
request is spent, and the force-push lands on whatever the branch's pull request has become. The process-wide close
latch is asked **last**, because the reading above it is a request and a close
landing while that request is in flight is one only an answer taken after it can still give. Refused, nothing is
pushed, relabelled or announced, and the record is left for the cleanup it is owed.

The *initial* publication on `workflow:implementing` carries a barrier of its own, which
`implementing/push_barrier.py` owns. Its two endings are the latch and the pull request its push would **join** — the
one the gate proved, or else the one the record names — since the reuse behind that push is a lookup by branch, so one
that ended in the window answers nothing to it and a second pull request is opened with `pr_number` overwritten. There
the two are told apart rather than refused together: an **absent** `pr_number` is an issue that has published nothing
— the first push of all is what opens a pull request, and the window before the relabel leaves the same shape — while
a field that is there and will not type is the record disagreeing with itself and refuses. A `discussion` plan the
humans have **settled** is exempt, on the same grounds the stage's own terminals exempt one: a merged plan is an
agreement rather than a delivery, so the implementation it licenses gets a pull request of its own rather than being
held back for it. *Settled* is the load-bearing word: it is a thing only a reading establishes, so a request that
failed is refused ahead of the exemption and the record does not save it — what the comment says is which pull request
is the design, never what anybody has done with it. Refusing costs the poll that asks again, where a readable plan
gets the exemption it is owed. The latch half covers the window the gate's own cancellation cannot — that one ends a
cycle, and the write that approves a candidate retires the cycle before the push, so an approval whose push failed
comes back with nothing left to cancel. And so does the push a settled adjudication makes from `workflow:decomposing`,
which reaches the transport directly rather than through the gated call: its window is the widest of any, since the
pull request was last read by the settlement's own reconciliation and the exemption, the identity, the debt, the park
persist and both checkout proofs all run between that reading and the push. A refusal there leaves the verdict and its
approval durable for the retry.

**A record read off its own stage stops the tick.** The reading was taken under one publication and one stage, and
both are terms of it, so a pair frozen on `fixing` and read while the issue wears `workflow:validating` may not
simply be re-entered here — it would be measured against a publication it was never taken on. Waving the handler
through instead is worse: the reading is unresolved and the commit it named is unpushed, so `validating` would hand a
reviewer a head the pull request never received, and the roads that publish would push a candidate nobody read. The
label was moved by something outside the gate and only a human can say whether it goes back or the record is dropped,
so the tick stops with nothing pushed, nothing discarded, and one notice on the thread rather than one per poll.

**A settled split's retained publication group is not an outstanding reading.** A candidate the adjudication turned
into children owes no count, and the record says so by carrying none: the split's retirement drops the measurement
on purpose — one still answering "oversized" pins `workflow:decomposing` and would put the umbrella label back on
every dispatch — and keeps the publication group, because the umbrella re-asks it in front of every child it releases
and every branch it deletes. Read as a pair somebody froze, that record is the shape above with the label already
moved: the group names the stage the gate was entered from and the issue is on `workflow:umbrella` by design, so the
stranded-reading refusal would hold every dispatch in front of the walk that releases the children — the one way a
split can leave its own children permanently unreleased. So the reading is asked of the record's own settlement first
(`LateGeneration.split_has_settled`): a `late_phase` of `splitting`, `superseding`, or `cleaning_up`, or a non-empty
`late_split_children` register, and the tick goes to the label's own handler. `snapshotting` is not one of them —
that boundary cuts the ref and creates no child, and a record standing there still carries the reading that sent it
to the adjudication. Neither is the measurement re-added to the settled record: `_adjudication_is_live` and the
`workflow:decomposing` relabel guard are keyed on it. A `late_measurement_failed` park an earlier tick left on such a
record is retired in the same pass, since nothing about it is a human's to answer and the reason is what holds the
branch out of the pre-tick base refresh.

**A push that landed leaves a receipt where it landed.** `implementing_published_sha` is written in the same durable
write that drops the approval, at the moment the push returns, on every seam this gate stands in front of. The window
after it is a whole tick's worth of relabels and comments, any of which can fail — and a tick coming back into it
finds a live branch, a pull request already carrying the work, and a label that still says the stage never finished.
Without the receipt the candidate is measured again against a base that has moved, and an answer past the ceiling
would route a pull request that ALREADY has the work to the adjudication, which is the one outcome this gate exists
to prevent. Recognized, the commit is not re-*measured* and the tick finishes what it was in the middle of. It is
still pushed, and deliberately: the push is a leased **no-op** — named against that commit and pinned to it — so git
has nothing to send and rejects outright if somebody moved the branch between the proof and here. That request reads the
remote once more, on the push's own connection, behind every reading the tick proved the publication by; skipping it
would settle the receipt against a remote nothing re-read.

**But the receipt is a local note, and the REMOTE is what it is evidence about.** It records what this stage last
pushed and nothing about where it went or whether it is still there, and it is never cleared — so a branch published
rounds ago carries one for the rest of the issue's life. It is therefore only honoured while the publication it names
is still standing, and what that proof costs differs by seam. A call taken PAST a publication froze the head the pull
request is on, and the two are compared: a receipt naming `C` beside a pull request somebody has since moved to `F`
records a publication that is over, so `C` goes back through the ordinary road, measured against the base as it is now
and pushed leased against what was frozen. The pull request it froze is compared with that head and on the same terms:
a head says the work is *there* and nothing about how it got there, so a receipt naming some other publication vouches
for nothing and the candidate goes back through the reading too. The implementing seam froze neither, whether its
push opens a pull request or joins an open one, so there the same question goes to the **remote**, and anything
short of an open pull request of this repository's, on the branch that seam would push, standing on this exact
commit, over a receipt recording no LEASE, **parks** rather than
falling back to the reading: measured and found small the commit would simply be published, which force-pushes a
branch nothing could confirm and opens a second pull request over work the first may already carry.

**The lease scopes the receipt to the call that wrote it.** A lease names the head a push REPLACED, and it is written
only where the call that made that push froze one. The implementing seam froze none, so the only receipt its window
is about is the one an initial publication left — which records no lease at all. A receipt carrying one was written
by some other call entirely, and its commit happening to match the candidate is a coincidence the proof may not
spend: waved through, the candidate skips the reading and the fresh receipt behind the push *clears* the lease, which
is the one field saying which attempt the record was really about.

**Which pull request the receipt is about is the receipt's OWN, written with it.** `implementing_published_pr` goes
down in the same write as the commit and the head it replaced, because `pr_number` is the relabel's write and the
relabel is exactly what this window is missing. It is never searched for: a lookup by branch answers with whatever is
open on that ref, so a REPLACEMENT somebody opened after closing the original would be taken for the publication this
stage made, and the relabel, the debt and the receipt would all be spent against it. So a group that cannot produce a
readable one is *damage* rather than a question the proof can answer, and it is refused one step earlier, at the size
gate's own DOOR — of the record and of no candidate, since every road out of a gate call ends in the write that puts
a fresh group down and the road an install with `DECOMPOSE=off` takes never reaches the candidate question at all.
Told apart from a group that claims nothing at all, since every late field reads fail-closed and published over, the
push would write a fresh group across the damage. The accepted settlement has no gate door of its own,
reaching the transport directly, so its reconciliation refuses the same record on the same terms. Three shapes are
damage: a member whose KEY is gone while its siblings are there — the write puts all three down, `null` included, so a
missing one is a hand edit rather than the empty lease an initial publication records — a member carrying a value
nothing can read, named so the park says which field to repair, and a group that names no PUBLICATION, which is a
commit with no readable number beside it or a lease or number with no readable commit. That last pair is what a
commit-only check walks straight past: where the receipt names some other object id, the road that compares it against
the candidate is never taken and the next push completes the partial group instead of leaving it. Nothing is outside
that hold: an exemption or an approval naming the same commit says the candidate needs no fresh *reading* and nothing
about where the work went. The park writes nothing else — the receipt, the recorded number, the approval and any debt
beside them stand exactly as they are, for the terminal that drains finished work or for the retry once a human has
reconciled the record with the remote.

**Proved, the number is carried rather than looked up again.** The push behind it is leased against the very commit
the proof was about, so a branch somebody moved in the window rejects it instead of being force-overwritten; the
terminal barrier immediately before that push is handed the same number; and the bookkeeping behind it resolves that
number a second time rather than searching the branch — one somebody closed between the proof and here holds the
tick instead of earning a second pull request over work the first already carries. That last reading re-takes the
WHOLE identity rather than the open state, off one fetch and against the object it hands on: what it is about to
write is a receipt naming this commit and a relabel handing a reviewer this pull request, so open, in this
repository, on the branch the push named, and standing on the commit it sent all have to hold together still. A pull
request somebody merely MOVED in that window is open and is not the publication the proof was about.

**The head the pull request is standing on settles a debt no write got to.** The receipt and the approval it replaces
are one write, and a process can die on it: the branch is on the remote and the pinned comment still says the commit
is owed, leased to a head the remote has moved off. Nothing measures that commit again — the approval is exactly what
keeps it out of the gate — so nothing else would ever drop it, and `late_approved_sha` would freeze this branch out
of the pre-tick base refresh for the rest of the issue's life. What answers it is the entry this call already froze:
a pull request standing ON the candidate says the push it licenses was made, whatever any record says. So there is
nothing to push, the debt is settled, the receipt is written, and the tick carries on. Asked ahead of the lease
requirement, because a push nobody is making needs no head to pin — a lease that died with the write that should
have spent it must not park an issue for a publication that already happened.

**The checkout is proved again on the far side of the push.** The pre-push proof is a fact about a moment that has
passed by the time git returns: the push is a request, the worktree is writable while it runs, and a descendant an
agent or a cleanup left — or an unstaged edit beside it — is enough. What went out is the commit that was named, so
the branch and its pull request are right; what is wrong is the CHECKOUT, and the checkout is what every stage behind
this gate reads. A reviewer treats a head ahead of the pushed branch as unpushed work, the squash rewrites what is on
it, the docs pass commits on top. So the publication stands and the HANDOFF stops: the caller is told the tick is
finished and relabels nothing, announces nothing, and spends no round, while the issue parks `late_candidate_moved`.
It is the same pair of questions the initial publication asks past its own push, and both go through
`implementing/checkout_guards` rather than being worded twice.

**And it is asked AHEAD of the settlement, so its answer rides the receipt's own write.** What a failed proof records
is a whole approval, both halves the commit that just landed — that being the head the pull request stands on now —
and it goes down with the receipt rather than one write behind it. Settled the other way round, a process dying
between the two comes back to a published branch, a paid debt, and nothing on the record owing the checkout a proof:
the stage below reads a dirty worktree as no stranded work and relabels to `workflow:validating`, handing a reviewer a
checkout nobody read. The window that remains is the one BEFORE that write, and it is recoverable rather than silent
wherever the push that moves its publication recorded the debt for it beforehand: a crash there leaves an approval the
reconciliation ahead of the next handler pays as a leased no-op and then re-proves. A gated push onto a published pull
request records its approval against the head the gate froze itself, whether or not its caller named one; only a push
the switch keeps out of the gate, handed no lease by its caller and leased on a head git reads just before it, records
no such debt.

## `_handle_validating` (label `workflow:validating`)
- **Trigger**: each tick while label is `workflow:validating`. Set by `_handle_implementing` after `_on_commits` opens
  the PR, by `_handle_documenting`'s drift unwind and an unchanged pass whose evidence no longer answers, and by
  `_handle_fixing` / `_handle_in_review` / `_handle_resolving_conflict` on their pushed exits.
- **Input**: PR #, branch, `dev_agent` / `dev_session_id`, `review_round`.
- **Internal flow**:
  0. **External-merge / closed-issue short-circuit** (same chain as implementing / documenting). The reviewer is not
     spawned on either short-circuit. Ahead of even these, a `conflict_handed_sha` that `_handle_resolving_conflict`'s
     lost write behind its relabel left standing is dropped in a write of its own
     (`workflow/auto_rebase/handed_claim.py`): the move it claims is owed has been made by the time this handler runs,
     and left standing it would read to the next conflict episode over the same head as that move still owed (see
     [_handle_resolving_conflict](#_handle_resolving_conflict-label-workflowresolving_conflict)).
  1. A squash this issue began and did not finish (`late_collapse_*` on the pinned comment) is answered here,
     ahead of every route that could point an agent at the branch — the drift resume, the awaiting-human path, and
     the reviewer spawn (`_recovers_a_recorded_collapse`) — over the same tail the approval road runs. Asked only
     from that road it would be asked on no tick whose reviewer times out, crashes, or votes `CHANGES_REQUESTED`:
     an already-landed collapse would never get its notice, its watermarks, or its relabel, a record nothing can
     read would reach `workflow:fixing` without the park it owes, and a body edit would resume the dev on a branch
     standing on a commit nobody accounted for. It owns the park it takes, too. Its own refusals park under a
     durable `park_reason="squash_failed"`, and it retries them on every tick without saying anything again: what
     the notice asks for — the branch reconciled, or the pinned comment repaired — is proved by the recovery
     getting further, and the park's own writer stays quiet while that reason stands. A park the **size gate**
     worded behind it is held rather than re-entered, since the gate posts a fresh notice for every reading it
     cannot take; the human's reply then clears that park and is spent on the recovery rather than on a dev resumed
     over a branch mid-rewrite. Whatever publishes the squash publishes it only under the approval it was begun under,
     which every squash records beside its collapse: `review_approved_subject` read whole and naming the head the
     collapse was planned over, the evidence `review_approved_evidence` names still standing
     (`approved_evidence.stands`), the report it covered still current and reading at its location as it settled, and
     the issue, read afresh, still carrying the requirements it was given -- every reading a road moving an approval on
     takes, short of where the pull request stands. That proves nothing about what a resumed push would publish -- its
     lease is taken from a reading of its own -- so it waives nothing. Work that has ended is the stage terminal's,
     asked first. A landing this issue's own publication receipt proves -- the receipt dating a push of exactly the
     commit the checkout stands on to this collapse and its pull request, with no late approval or uncounted generation
     owing a push of its own (`late_squash_proof._receipted_landing`) -- needs no approval. The recovery is bound to
     that very commit (`late_gate_models._Gate.no_op_of`): a checkout that has moved off it since, or a record that no
     longer reads, refuses before anything publishes, and the push is entered and leased on that commit, so it publishes
     nothing new; the record ends and the move past `validating` is held for a fresh review. Otherwise, a collapse
     record that will not read whole included, nothing is pushed or squashed afresh, every record is kept, and the issue
     parks under the same `squash_failed` reason, once (`squash_approval.allowance`); evidence, a report, or an issue
     nobody could read holds the tick instead. The dispatcher asks the same ahead of the publication reconciliation, on
     every label that reconciliation publishes from, since the debt or frozen pair the squash's size gate recorded
     before its push is that push (`squash_approval.holds_the_dispatch`). A recovery that finishes clears the park it
     found, so nothing carries an `awaiting_human` into `documenting` — and it moves the label there only while the
     approval it finishes under still covers the evidence it was proved over (`review_approved_evidence` still naming
     the current, passing evidence — an approval beside none rests on nothing — with no revision past it recorded and
     the verification context unchanged), the
     report the pull request carries, the requirements the issue carries, and the
     commit the rewrite published, each read afresh again once it is published (`review_coverage._approval_holds`):
     one that moved while the push was being made, and a landing finished as a no-op with no approval behind it,
     leave the rewrite finished, since no branch may be left standing mid-rewrite, but the move is held and the
     handoff it leaves is dropped on the next tick — for a fresh reviewer, or for the drift check to answer the
     edit. An issue with nothing recorded is answered off
     the pinned collapse record, settled handoff, and `verification_evidence_current`: evidence an approval's squash
     carried onto a head it did not run on, whose review subject no longer stands (`verification_current.carry_answers`)
     or that the approval no longer rests on (`squash_evidence._rests_on`: `review_approved_evidence` does not name it,
     a later revision was spent, or its handoff does not describe it), is invalidated there
     (`squash_evidence.carry_unanswered`), and the approval it was carried for with it (`review_approved_subject`
     written `null`; one another road recorded in its place, of another subject, stands), in a
     guarded commit of its own staged on the comment read afresh and held to the bound evidence records, to
     `review_approved_evidence`, and to the report debt the carry's review subject stands only without
     (`developer_report_owed`, an undeliverable `park_reason`, and the report records) -- a claim, an approval, a review
     subject, or a debt another road moved meanwhile, before that reading or under the commit, holds the tick with
     nothing written, and every field the invalidation does not own is kept -- the tick spent on it, ahead of
     any round it could be handed to, save where the comment has no room to retire the evidence: that then stands, the
     approval it was carried for goes all the same, and the tick carries on —
     the issue the documenting stage or `in_review` hands back over such a carry arrives here; one carrying only
     the `late_collapse_handoff_sha` a finished handoff left moves the label that handoff
     never got to move (and drops the record behind it), or drops it unspent where the pull request has since moved off
     the commit it names — or where the developer report recorded as current is not the one the approval covered
     (`review_approved_subject`), or where the evidence the approval was proved over is outranked by a later
     revision -- settled or still owed -- retired, no longer passing, or minted under a verification context no longer
     configured (`review_approved_evidence`), or where that report no longer reads at its location as it settled,
     since a report settled on that same
     commit since, or edited or removed in place, is work no reviewer has read and the round below reviews it, or
     where the issue read afresh no longer carries both the `requirements` the approval was given and the
     `user_content_hash` baseline — a baseline that moved on to an edit since the approval says nothing about what
     the reviewer read — which the drift check or the reviewer round below then answers; a location, an issue, or a
     pull request nobody could read holds the tick. Both roads hold the move to the evidence the approval rests on
     answering for the commit it is owed over, under the carry-forward rule step 6's approval arc takes behind its
     squash (`squash_evidence`): a carry the recovery records is published by the next tick's reconciliation, which
     runs ahead of this handler, so the handoff finds that evidence current -- and proves it whole again before the
     label moves over it (`current_evidence_verdict`: the tested commit and the head still reading as the tested
     tree, the applicable review subject still recorded and approved, the context, the publication, the report, and
     the requirements) -- and moves the label with no reviewer, or, refused, invalidates it and drops the record in
     a write of its own, for the round below on the next tick; a tree read that answers nothing for a commit the
     repository holds refuses nothing and holds the move for the next tick. A carry that reconciliation refused is
     abandoned with the approval it was recorded for (`review_approved_subject` written `null`), which leaves
     `review_approved_evidence` naming a transaction that never settled, so the handoff is dropped and a fresh
     reviewer validates the head, as for any evidence that no longer stands. A carry it only stood down on for want of
     room on the pinned comment -- ahead of the post or behind it -- is not refused: it stays owed for an approval
     that still stands, and the handoff HOLDS over it with the record kept (`squash_evidence.carried_onto`), so a
     later tick can retry the settlement and, past it, the move, each standing only once it lands. A handoff
     whose carry was never decided -- the pull request or the artifact unread when the squash tail asked -- decides
     it here, over the same proofs, in a guarded commit of its own owning only what that decision writes (recorded,
     or refused with the evidence invalidated and the record dropped), and leaves the move to the next tick; an
     unread reading again, or a commit that does not land, holds the tick. On the recovery
     that evidence is asked FIRST, ahead of the coverage above, since its proof is requests long enough for a push:
     every refusal of it invalidates it whatever else moved beside it -- a context changed before the retry included,
     and a carry onto the handoff's commit that `review_approved_evidence` no longer names (removed, `null`, or
     pointed elsewhere), which is never taken for an approval older than evidence claims -- and the coverage's read of
     the pull request is the last request ahead of the move; where that coverage drops
     the handoff, a settled carry onto its commit goes into history with it, since that evidence answers for the
     commit only on the approval's word. Either road reads the pinned comment once more
     right before the move (`approval._hands_to_documenting`), since the reads ahead of it are time another road can
     settle a later report or evidence revision, repoint the issue, or persist a later verdict in: where it no longer
     carries the report, `pr_number`, `review_returned_verdict`, and `verification_evidence_*` records in hand -- or
     the `review_subject`, `review_returned_subject`, and `review_approved_subject` the comment carried when the tail
     last read or wrote it, which every proof since was taken over -- the label stays and nothing it holds is
     written, and the next tick answers what moved. Neither road holds a returned
     verdict — no reviewer ran behind them — so a `review_returned_verdict` waiting beside the handoff, a later round's
     or this approval's own where its tick died before ending it, is left for the road that finishes it and holds the
     move, while the handoff record ends.
  2. Awaiting-human path: resume on the dev's locked spec; on a successful pushed fix, bump `review_round` and stay on
     `workflow:validating`. A park standing over an unanswered requirements edit is the one claim that changes what the
     resume's answer MEANS, since a reply to a park is no drift and this is the road that delivers it. Two parks carry
     it: one this stage took over a report it owes, whose notice asked for a report in so many words, and one a drift
     resume ended on without answering the edit at all — a question, a timeout, a tree nobody could publish — which
     the handler identifies by reading [`requirements_drift_open`](labels-and-state.md#pinned-state) before
     resuming. Either reply follows the drift rules — a report with no commit publishes onto the head the
     pull request carries instead of parking as a question, a commit is held to the same contract before the gate sees
     it, and the report is stamped with the revision that batch delivered, which its own settlement records as the
     baseline. What that publication SPENDS is the round `rounds.py` says it does: nothing where the debt came back
     from `in_review`, whose hand-back already reset `review_round` for the very edit this publication answers —
     counted again, an edit answered a tick late would leave its reviewer one round short of the same edit answered
     at once — and the ordinary next round for a debt this stage's own roads left, where nothing was published when
     the resume parked and the head the reply lands is one no reviewer has read. That reply is launched on the drift
     road over its batch, so a return a live hold kept from this disposition is captured with its report and finished
     by the [recovery](#the-captured-completion-recovery-every-dispatch) on that same round, read off the records its
     road froze, with no developer run.
     A transient park (`_VALIDATING_TRANSIENT_PARK_REASONS`) with NO new comment goes to
     `_try_recover_validating_transient_park` instead, which retries silently and, on `cleared` / `pushed`, posts the
     **Recovery follow-up** described below before clearing the park. An `agent_timeout` park is answered by the
     BRANCH rather than by the run, whether that run committed or not, and on every road rather than on the
     requirements-drift one alone.
     `pre_dev_fix_sha` decides ONE thing: whether the run is taken to have committed. It is the head that run began
     at, recorded empty where nobody could read it, and the run is taken to have committed only where the checkout's own
     head reads now and is another -- so an empty record beside a head that reads counts as a commit, and a head that
     will not read as none. It is where the round found the checkout and not where the pull request is — a resume can
     commit and be interrupted before anything is written, so the round behind it opens on a commit the publication has
     never carried. Read as the publication, a clear taken over it hands the next reviewer a checkout the pull
     request is short of, and a push pinned to it names a head the pull request never had and is refused unmeasured,
     parking a human over work the branch is holding. So the reading decides —
     `validating/stranded._stranded_evidence` again. Level with its publication clears. A commit the pull request has
     not got is work to publish rather than a reason to wait, and goes out through the gate below named by the commit
     that reading froze and leased to the remote tip it counted that commit against, so a pull request somebody moved
     is the moved remote the reading refuses on rather than a lease this push would overwrite. On the drift road that
     commit is also work no report describes, and it reaches the pull request only with a report that does. Where the
     KILLED run made it, the retry records the debt — `developer_report_owed` beside
     `developer_report_unreported_work` — and the push it hands the commit to holds on that debt before anything is
     measured, pushed, or counted (the
     [size gate](#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr) below), so it answers `held`:
     the write behind the hold records the debt, the pull request head and `review_round` stay where the timeout left
     them, and the park stands through every later quiet poll, whichever of `workflow:validating` and
     `workflow:fixing` runs it. The human the timeout notice already mentioned answers it: the reply resumes the
     developer as the rest of the drift resume (above), the report that run writes is recorded ahead of the gate and
     retires the debt, and the commit goes out with it, leaving the park fields as the same reply leaves them over a
     timeout that committed nothing. Read on `workflow:validating`, the publication is charged what `rounds.py`
     charges a publication a drift park owes: one round, or none where an `in_review` hand-back already reset the
     budget for it — so after that reset the same successful reply leaves `review_round` at 0 whether the timed-out
     run committed or made no commit. Read on `workflow:fixing` after that reset, the same reply spends fixing's own
     round, from 0 to 1.
     One an earlier resume stranded leaves the park standing too — clearing there would drop the edit's obligation,
     and the same reply is what answers it. Every refusal holds the same way, because a clear
     taken on a reading nobody could take sends the next reviewer to a checkout with no receipt and no gate debt
     behind it. Those two holds answer `unsettled` rather than `stuck`, and that word is what keeps them out of the
     worktree-drift reroute below: what stands there is the reading of the branch, so a relabel taken over one would
     clear the park and hand the checkout to `workflow:resolving_conflict`, which publishes it with nothing staged
     for a commit no report describes.
     Its git-touching retries — the deferred push, the commit a timeout killed the disposition before it saw, and
     the commit an earlier interrupted resume stranded under one that committed nothing — publish through the same
     [size gate](#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr) the shared dev-fix publication
     passes. Where the park came off that road the commit a timeout left is work no report describes — the run was
     killed before it could report — so that gate holds it with the debt recorded and nothing published, as above,
     and the reply's report is what publishes it. Such a push spends the round `rounds.py`
     decides for it, which is none where the park was delaying a publication an `in_review` hand-back had already
     reset the budget for, since that push — the retry's, or the human reply's for a commit the killed run left —
     lands that very publication. A retry that resolves also drops that budget
     record with the park it clears — the publication it was for has happened, or the branch turned out to carry
     none, so a record left standing would spend nothing for the next unrelated publication this stage owes. A retry
     held over work no report describes resolves nothing, so the record stands beside the park until the reply's
     report lands that publication on this stage. That is also why the retry has a fourth
     answer: `held`, meaning the publication seam held the candidate, which ends the recovery tick, and the retry has
     already written the pinned state that hold left. The caller then posts no follow-up, clears no park, and moves no
     label — among others the seam parked on a reading nobody could take, handed the issue to
     `workflow:decomposing`, held the handoff behind a push that landed, or held work no report describes under the
     park already standing, whose debt the retry's own write records and whose pull request head it leaves where it
     was — so a follow-up would announce a recovery that did not happen and a relabel would move the issue off the
     state the tick ended on.
     Exception: on a `review_cap` park the human reply does NOT wake the dev — the operator must post
     `/orchestrator add-review-rounds N` on its own line (honored only from an author `ALLOWED_ISSUE_AUTHORS` lists
     — an outsider's command is filtered out before the parse), which resets
     `review_round` to `max(0, MAX_REVIEW_ROUNDS - N)`, clears the park, and falls through to spawn the reviewer this
     same tick. Values at or above the configured maximum grant one full review budget rather than extending the
     budget past it. Nor does a reply to a reviewer-side park — a reviewer timeout or crash, or a returned verdict's
     `reviewer_unverified` / `reviewer_unrecorded` park — which clears the park into a fresh reviewer round instead
     (`_reviewer_retry_awaiting_action`): a bare `/orchestrator continue` hands that round the thread through it, while
     a reply with words in it is requirements the report never saw, so the round is held for the developer to answer
     them first. The two verdict parks never retry themselves, so that reply is the only thing that ends them.
     A `reviewer_usage_limit` park — a Codex reviewer whose last turn failed on the account's usage limit, parked by
     step 6 below ahead of any verdict parse — is narrower still: another poll is no evidence the quota reset, so it
     is no transient park and never retries itself, and only a batch carrying the `/orchestrator continue` line
     (honored only from an author `ALLOWED_ISSUE_AUTHORS` lists) answers it. Short of that, the same road holds the
     tick ahead of the developer resume — a quiet tick, an
     outsider's command the trust filter took out, or a reply without the command — running, posting, consuming, and
     writing nothing, so the round, the pull request, the worktree, and the developer session stand as the park left
     them. With it, the park clears into a fresh reviewer round exactly as a reply to any reviewer-side park does: no
     developer is resumed, and the command is recorded as read only by a round that ran — a reviewer the shutdown
     sweep kills leaves the park and the command for the next tick, and a launch the run circuit refuses leaves the
     command unread for the round its grant buys — while a reviewer that then times out or crashes parks under
     `reviewer_timeout` / `reviewer_failed` with their usual meaning, and one that stops on the limit again parks
     anew over the command it read. A `reviewer_cyber_policy` park — a Codex reviewer whose last turn the
     provider's cybersecurity filter stopped, parked by step 6 below as well — is held the same way and answered
     by the same command, since another poll would hand a fresh reviewer the very subject that was flagged: each trusted
     `/orchestrator continue` buys one fresh reviewer, and one flagged again parks anew. Two things set it apart. The
     command has to be written after the comment the park's floor names (`reviewer_cyber_policy_floor_comment_id`): the
     park's own notice, or the command whose reviewer a run charge already started, which that start records — so one
     written while the stopped reviewer ran, one an earlier round's excerpt cut short and so left unread, one whose
     reviewer the shutdown sweep killed or whose park edit never landed, one whose start write landed unconfirmed with
     nothing invoked, and an older one a deleted newer command leaves newest are held rather than honored, while a
     launch the run circuit turns away before that write spends nothing, and a tick that holds the round the command
     bought — a pull request or report nobody could read as its subject was resolved, a thread that moved past what its
     reviewer was due to be handed, or a developer report still owed — puts the park back as the comment holds it for
     the next tick to answer again. While the park still owes its notice
     (`reviewer_cyber_policy_notice_owed`) nothing answers it: the tick reads its frozen thread for that notice and
     records it, or says it again. And words in the batch beside the command are no requirements the developer owes
     first: the round is handed the thread through them, and its reviewer reads them. A further exception: a bare
     `/orchestrator continue` on a session-failure dev park (`agent_silent` / `agent_timeout` /
     `agent_execution_failed`) is intercepted (`_continue_command_action`) and retries the dev on
     the neutral `_DEVELOPER_CONTINUE_RETRY_PROMPT` — NOT the literal command, which the dev has no context for — while
     `_handle_dev_fix_result` still publishes any stranded commit; a bare continue on a park needing a real answer
     refuses (`_refuse_parked_continue`) and stays parked. A command carrying real guidance, or a normal reply,
     resumes the dev on that text, with the commit-subject and developer report contracts restated beside it
     (`_build_human_reply_followup`), as they are on the retry prompt above — either resume can rotate into a fresh
     session, which carries no transcript to have read them in. (The classification is shared with `implementing` /
     `documenting` / `resolving_conflict`, the retry prompt is not: `documenting` reruns its docs prompt and
     `resolving_conflict` retries on the plain `_CONTINUE_RETRY_PROMPT` — its agent finishes a rebase and authors no
     subject, so no subject contract rides with it; see the drift-detection section for the bare-continue hash
     exclusion.)
  3. **Report hold.** A developer report this issue recorded and has not seen confirmed on the pull request — a
     `developer_report_delivery` no publication has been bound to, or a `developer_report_pending` the
     reconciliation has not settled — holds the reviewer (`report_hold._report_holds_the_review`). It is asked behind
     the drift resume, which is what supersedes a report written against old requirements, and ahead of the round
     cap and the spawn. A delivery is bound first wherever the code-publication receipt names this pull request and
     the checkout, resolved as the reviewer resolves it, stands on the commit that receipt names — which is what a
     recovered failed push and a settled adjudication leave — and settled through the
     [reconciliation](#the-developer-report-transaction-every-dispatch) on the same tick, so the reviewer can run
     behind it. What no retry settles parks once under `report_undeliverable`: a record written against a
     requirements revision other than the pinned baseline (the drift check has just refreshed it, so the mismatch is
     an edit no resume answered, such as an `ACK:` to a later edit), a receipt naming no publication of this pull
     request, a checkout on a commit the pull request never received, a checkout that has picked up loose work since
     or moved off the commit a bound transaction is about — the reading the reconciliation's own evidence takes,
     which stands DOWN on a mismatch so the routes behind it keep running, and on this stage the only route behind
     it is the reviewer the hold is stopping — a report the THREAD has moved out of reach — our comment under this
     receipt no longer rendering as the report,
     or a verified location gone, changed, or written by an author this deployment does not trust
     (`report_evidence.refuses_for_good`, the reading the implementing handoff takes) — and a debt no record
     describes at all, a run that committed and wrote no report whose park a reply answered without writing one
     either — read as a record of THIS work rather than of any: a delivery or transaction an earlier run left is an
     account of the branch before the commits a later run made, so the undescribed-work flag those commits leave
     outranks it and the report that retires it is one written over the branch as it stands. The loose checkout, the
     checkout a bound transaction can no longer be proved against, and the report the thread moved are each things
     the reconciliation deliberately stands down on rather than holding, so nothing else would ever say so and the
     reviewer would be suppressed for the life of the issue in silence. The binding itself is
     `report_settlement`'s, over the pull request, its description, and the issue read again. A reply resumes the
     session through the drift route, whose report supersedes the undelivered one. Anything else still owed — a
     reading nobody could take, or a pull request somebody moved under the report — holds silently, since the next
     tick is as likely to settle it. So does a binding this tick's settlement sent, or the settlement's own preparation
     or commit, that did not land over the comment it read — refused over a comment another road moved since, or never
     confirmed — and a post or re-read that left the report owed while another road wrote the comment: the tick's state
     is withheld, so a park behind it would be a notice no write could record, and the hold says nothing at all until a
     later tick binds or settles afresh, finding a posted report by its receipt, or finds nothing owed. A park the
     awaiting-human branch cleared into this round is written when the hold stops it, in the one guarded commit step 4
     captures over the comment read afresh
     (`review_resume.settles_a_bought_round`), so its reply is not answered twice.
     Once no report is owed -- on arrival, or once this tick settled it -- a claimed `developer_report_rewrite_debt` is
     asked last (`report_refresh._rewrite_holds_the_review`), against the pull request's head read the way the
     reviewer's subject reads it; a head nobody could read holds for the next tick. With no claim standing, a
     completed final docs pass's docs commit, still the head over the approved report it covers, is staged as its
     claim first (`report_docs_lineage.documented_rewrite`, written before anything is asked of it), so an issue
     handed back over that commit has its report refreshed rather than refused. A claim that is to be paid or
     refreshed first waits for requirements the drift check stood down for -- an edit behind an owed reviewer round,
     or a reply with words that bought one: nothing is paid over a report that never saw them and nothing is asked
     under a baseline the issue has left, so the tick holds, drops `validating_reviewer_owes_a_round`, and the next
     tick's drift resume answers the change, whose own report of the head pays the debt, or, after an `ACK:`, the
     next refresh asks under the new baseline.
     - **Paid.** A settled report pays the debt where it is about that head on the pinned pull request, was PUBLISHED
       -- a report verified where it already stood pays nothing, since the one standing when the head was rewritten is
       the account of the head before it, and a settlement recorded before its mode was is held the same way -- and
       was written against the `user_content_hash` baseline (`report_rewrite_debt.pays_the_debt`). It is re-read at
       its location as the reviewer road reads it before the key is written `null`, and the reviewer runs on that tick.
       A location nobody could read holds; a report out of step with its handoff, removed, edited, or untrusted pays
       nothing and holds nothing, so step 5 parks for it with the claim still standing.
     - **Refreshed.** A readable claim naming the pinned pull request and the head it stands on, on the branch the
       issue pins (`_resolve_branch_name`) -- the one the resume checks out and binds its report to -- whose settled
       report is of the head the rewrite replaced or of the rewritten head itself without paying
       (`RewriteDebt.owes_a_refresh`), holds the reviewer while the developer is asked for a fresh report of that
       head (`workflow/stages/validating/report_refresh.py`). So does a settled report of neither head, on the
       claim's pull request and branch and written against the current baseline, once the
       [approval-squash lineage](#the-rewritten-head-report-debt-every-dispatch) proves it the approved commit this
       orchestrator's squash collapsed into the claim's `previous_head` and, behind the drift wait, it re-reads intact
       at its location as the reviewer road reads it: that report keeps the commit it is about, and the prompt names
       the approved commit beside the squash. A lineage nothing proves and a report out of reach are left to step 5's
       refusal, and a tree or location nobody could read holds with nobody run. The world is frozen first, before
       any agent runs: a
       code-publication receipt group with a member this build cannot read (`late_receipt_damage._damaged_receipt`,
       the damage the reconciliation would only hold on, with nobody told), one that does not name the rewritten
       head, or a checkout not standing on it clean parks under `report_undeliverable`, naming what to repair; a
       reading nobody could take holds. The checkout is the one the resume runs in, read where it stands and
       recreated only where it is gone (`implementing/worktree._ensure_resume_worktree`), since `_ensure_worktree`
       reclaims an existing directory whose branch carries nothing past the base, loose work included. The
       locked session is then resumed on `_build_report_refresh_prompt` with the live-pause guard, on the
       `report_refresh` road (`refresh_road.road`): the frozen baseline, the rewritten head as the head the run
       begins on, and a handoff frozen over the pull request, the claim, the whole code-publication receipt, and the
       settled report pair -- and, behind a proved squash or docs lineage, the evidence records the squash's carry is
       kept in and the docs pass's completion -- as the comment spells them. A return that finished on a fresh
       `REPORT: READY` is captured as it comes back, but only where no account quota stopped it and it left the
       checkout clean on the rewritten head, read as it returns (`RefreshRoad.source`), and the live disposition
       answers on that same reading (`RefreshRoad.returned_over`), so a cleanup or a reset during a hold, or between
       the return and the disposition, never makes such a return a refresh; a `REPORT: VERIFIED`, a timeout, an
       unfinished command, a
       quota stop whatever its message closed on, a commit, loose work, a checkout nobody could read, and every other
       return the road refuses earn none, their accounting alone kept. A launch the run circuit refused and
       a shutdown kill leave the refresh to be asked again; a live pause, or a capture never confirmed, writes
       nothing past what the run's own owners landed, such as its accounting and its capture, which the
       [captured-completion recovery](#the-captured-completion-recovery-every-dispatch) finishes once the hold is
       gone, with no developer run. What the run left is read by `report_refresh_outcomes.py`, the checkout's HEAD
       the one the capture names, read as the run returned: a `REPORT: READY` over a checkout still clean on the
       head, with the pull request's head and the requirements read again unchanged, is recorded by handing the
       capture to the delivery (`implementing/captured_report.recording_stops_the_tick`), or by the delivery's own
       recording where no capture stands, under the frozen baseline with no round or watermarks riding it, then
       bound to the receipt's publication and settled through the reconciliation, all on this tick -- so a refused
       post, a lost response, a crash before the binding, or one on the settlement write is finished by the
       reconciliation or the next tick's hold, found by its receipt, with no second developer run and no second
       comment. The per-tick base refresh rebases nothing while that report is captured and not yet handed on, or
       recorded and unsettled ([base refresh](labels-and-state.md#base-refresh)), so it settles about the head it
       was written for, and a base that moved meanwhile is rebased onto behind it, leaving a debt of its own. A head
       somebody pushed or an edit made while the agent was out records nothing and parks nothing, the capture
       withdrawn: the reviewer road refuses a head the claim no longer explains, and the drift resume answers the
       edit. A checkout tree, pull request, or requirements reading that does not return records nothing either, and
       keeps the capture with nothing written, for the recovery to take the reading again. A run an account quota
       stopped is read
       ahead of every refusal below, whether or not its clock ran out and whatever its checkout reads as: it takes
       the session limit `_on_question` classifies (route `report_refresh`), whose bare continue the
       `report_undeliverable` park would refuse, with a commit it left off the head still recorded as
       `developer_report_unreported_work` and loose work left in the checkout. Otherwise a run
       that committed (recorded `developer_report_unreported_work`) or left loose work, one that timed out, one
       that ended on `REPORT: VERIFIED` instead of writing a report, and one whose `REPORT: READY` cannot be recorded
       -- its notice naming the refusal, as the implementing seam's does -- park once under `report_undeliverable`;
       every
       other finished run with no report -- a question, a silent exit, a provider refusal, an unfinished
       command -- takes the agent-failure park `_on_question` classifies (route `report_refresh`). A park that hands a
       captured report to nobody -- loose work the tree carries only by the time the disposition reads it again --
       withdraws the capture first, so the reply answering it is captured afresh. A run that ended
       with a tool step still active, which is what the AGY recovery behind the resume hands back once its one retry
       is spent, is read as that unfinished command ahead of its message, so a `REPORT: READY` block it wrote parks
       `agent_execution_failed` rather than being published. Each park sets
       `developer_report_owed`, so the reply resumes the developer on the requirements-drift reading and the report
       it writes -- a report alone, with no commit -- is published once exactly as written, settles, and pays the
       debt, and the reviewer is handed it, with no later tick posting it again or repeating its settlement; until
       then the tick holds with nothing run. Every refresh tick ends
       there, a settled one included; what a later tick runs is asked then.
     - **Held for nothing.** Anything else -- a claim nobody can read, another pull request or branch than the issue
       pins or the settled report is on, a head somebody pushed over the rewrite, a settled report of neither head
       that no
       [approval-squash lineage](#the-rewritten-head-report-debt-every-dispatch) proof reaches -- holds nothing, so
       the subject resolution in step 5 refuses the stale report as it would with no claim.
  4. A reviewer verdict an earlier tick persisted and never disposed of (`review_returned_verdict`) is finished ahead of
     the cap and the spawn (`review_resume.resumes_a_returned_verdict`), running no reviewer, counting no usage, and
     spending no round: one not yet handed through a run rebuilt of its round over the subject resolved again, in a
     checkout restored only behind that reading, one handed whose relabel never landed by that relabel and the launch of
     its one owed developer, its checkout restored only behind the relabel. A change request is finished from its
     record as persisted -- round, subject, evidence claim and its receipt, and anchor.
     A subject that moved and a handed verdict
     whose developer may have run, its subject resolved again, drop the verdict, restoring no checkout, so one that will
     not restore holds nothing up, in a guarded commit over the comment read afresh -- only while it still carries that
     verdict, nothing of the tick's own beside it, and the latter, its subject still standing, only while that reading's
     run ledger still shows the launch not owed, decided on that ledger too, so a start written away with its charge
     left unstarted drops nothing and the next tick launches the developer owed, while a moved subject's drop is decided
     on the records the verdict stands on alone (`review_writes.DROP`) -- and end the tick, for the next tick's round,
     save that a handed
     verdict whose branch -- read once for that drop, a reading that did not return holding it with nothing written --
     that reading finds carrying a commit the pull request has not got is retired only in the `report_undeliverable`
     park recording the
     report that work owes (`engine/report_delivery.parks_the_unreported_work`), nobody launched; a verdict another road
     put in place of a handed one while its cleared anchor is written back, or a park another road recorded --
     before the guarded commit writing it back or under it -- ends the tick with nothing written or handed over; a
     tick a reply cleared a park into, where the report hold stops that round or a verdict waits, ends in one guarded
     commit captured over the comment read afresh against the tick's own reading and decided on the verdict and the
     park's flags -- the cleared park kept, save a park another road recorded there, its flags moved, which stands as it
     wrote it, what another road wrote meanwhile carried, and the verdict the park outlived dropped only where the
     comment still carries it -- the round running next tick (`review_resume.settles_a_bought_round`); a verdict or park
     another road moves after that reading
     refuses it,
     and the next tick answers the reply again. Each of those commits that landed and GitHub never confirmed is found
     landed by the next tick, and finished from there with no second reviewer, post, or developer, and no
     review round but the one the confirmed commit itself leads to -- the round a reply bought, or a fresh one a
     dropped verdict leaves its subject for. A park recorded again for the same reason moves no flag and shows only in
     its notice; how a comment another road posted meanwhile is read for one, and the hold a reading nobody could take
     earns, are under [pinned state](labels-and-state.md#pinned-state). Otherwise, if `review_round >=
     MAX_REVIEW_ROUNDS` (default 3), park (`review_cap`). The park comment surfaces the `/orchestrator add-review-rounds
     N` escape hatch.
  5. Otherwise resolve what the reviewer is handed (`review_report._resolves_the_subject`): the pull request's head, and
     the developer report `developer_report_current` records, re-read from the exact location it settled at and held to
     its digest. A settled record that will not read, one about another pull request, one its own handoff does not
     describe, and a location that reads ABSENT or CHANGED — removed, edited, cut short, or written by an author this
     deployment does not trust — each park under `report_undeliverable` with `developer_report_owed` set, and so does a
     report that reads intact and is STALE: about another commit than the head the pull request stands on, or written
     against requirements the drift baseline has moved past (the rule the hold above holds an owed report to, an `ACK:`
     of an edit included; the baseline rather than the reviewer's own read, which carries the reply that bought a
     retried or granted round). So no reviewer runs and the reply resumes the developer, whose report is then published
     and reviewed; a head or location nobody could read holds the tick silently. The reviewer's own read has to be the
     revision the round was due to hand over — the baseline the drift check measured, or, on a round a control-only
     reply bought — a bare cap grant or `/orchestrator continue` — the thread through that reply
     (`validating_reviewer_round_requirements`), since that reply is the reviewer's to read; a reply carrying words is
     itself a requirements change and moves nothing forward: a thread that moved on past it — a criterion landing after
     the check or after the reply — is held the same way, the owed round stood down, and the next tick's drift check
     resumes the developer on it before any reviewer is handed the report. Every hold writes what the tick staged, so a
     cleared park and a cap grant with its notice are not answered again. A pull request with no settled report on
     record is refused the same way — parked under `report_undeliverable` with the debt set, so the reply resumes the
     developer for one — since a reviewer handed none would be judging work nobody has described. Before any of that
     is decided or written, the pinned comment is read once more (`review_comment._resolved_over`) and has to carry
     the report records and the `review_returned_verdict` the state in hand carries, and point the issue at the same
     `pr_number`: the subject was resolved from the state the tick read when it began, and a later report settled
     since — on the very head, by another road — is there and nowhere in hand, as is the issue pointed at another
     pull request, or a verdict another road persisted, which a later tick finishes. Where it does not,
     or will not read or parse, no reviewer is handed anything and the tick ends WITHOUT writing, since any write would
     put the replaced report or pointer back; the next tick resolves the later one. The reading that agreed is laid
     over the state the tick holds, measured from the comment as the tick read it
     (`review_comment._ResolvedSubject.lays_over`): a run another road charged and accounted, the thread it read
     through, or a notice it posted while the subject was resolved is there and nowhere in hand, and every later
     reading of the
     round is measured from it, so left out here it would be written back over. Then persist
     `config.REVIEW_AGENT_SPEC` to `review_agent` (traceability only — the reviewer is spawned fresh each round with no
     resume) and the resolved subject to `review_subject` (`review_records`), in a guarded commit ahead of the spawn
     over the comment as that reading found it (`review_writes.lands_the_launch`) — the launch charge writes only its
     own fields, and the state the tick holds carries what only the round's own write may land, a cap grant's round
     reset among them, which a launch the run circuit refuses has to discard. The commit is decided on the report
     records, `pr_number`, `review_returned_verdict`, and its own `review_agent` and `review_subject` as that reading
     spells them -- a launch repeated over a subject already recorded stages those two unchanged: one another road
     moves behind
     it, a comment that will not read or was replaced, or an edit GitHub never confirms spawns no reviewer and ends
     the tick with nothing written — a launch recorded and never confirmed is committed again, with nothing sent, by
     the next tick's round, which charges and runs one reviewer. What else the commit landed over is laid over the
     state in hand, measured from that reading, as the binding was. The charge that launch then takes on the comment
     is the round's own write too, so
     it is taken into the reading every later write of the round is measured against
     (`review_comment._ResolvedSubject.carrying`): a run another road charges while the reviewer runs is then a change
     on the comment to keep, not this round's count to write back over it. Behind that write the workflow
     verification evidence current for exactly the subject is asked (`review_evidence`), since evidence is held to the
     subject the launch records. Run the reviewer with the read-only prompt, which quotes that report whole between the
     issue and the inspection commands, then quotes the evidence under its revision or says none covers the subject,
     names the configured `VERIFY_COMMANDS` or says none are configured, and teaches the RUN or REUSED declaration
     (see [the reviewer verification contract](../workflow/conversations.md#the-reviewer-verification-contract)); it
     must end with `VERDICT: APPROVED` or `VERDICT: CHANGES_REQUESTED`. The reviewer's usage is accounted as it
     returns, at the tracked spawn, whatever becomes of its verdict, and owned by no write of the round. A return whose
     accounting is unresolved, and then a mid-run `paused` / `backlog` re-check (`_paused_during_agent_run`) right
     after the reviewer returns, short-circuit BEFORE the session record, verdict parse, verify gate, squash, or
     relabel, so the next tick re-spawns a fresh reviewer from durable state, and so does a run the shutdown sweep
     interrupted. A reviewer that returns has the subject it was handed staged again as
     `review_returned_subject` beside its session and return time -- by the park a timeout, a usage-limit
     stop, or a missing verdict takes, in its own guarded commit prepared before its notice
     (`review_writes.parks_the_return`), so a comment with no room for that park beside the run's records posts
     nothing, or by the disposition over its own last reading: the launch's
     `review_subject` went down before the run budget was asked, so only this one says a reviewer really read the
     report.
     Before the timeout park, the usage-limit park, the no-verdict park, or anything a verdict earns is written, the
     pinned comment is read again against the reading the subject was bound to (`review_comment._records_stand`), and
     everything it changed since is carried onto the state in hand, whether or not the report records stand — a run
     another road charged or accounted, the thread it read through, a round a reply bought — so every write the run
     makes from that state keeps it rather than putting back what the tick read. What a later road does is its own:
     a change request's developer run, below, runs long after this reading and writes the state in hand behind it
     with no reading of its own, so a watermark or a comment id another road wrote during that run is lost; the usage
     totals are not, since that run's own accounting lands over the comment as it stands and lays the comment's totals
     onto the state. A report record it moved — a later report settled on the same head by another road — is carried
     the same way, so no write puts back the report the reviewer was handed, and the verdict is not acted on; a comment
     that will not read or parse carries nothing, and the tick ends with nothing written. When both writers change a
     field, the [returned-verdict merge rules](labels-and-state.md#pinned-state) preserve advances to watermarks,
     the pinned usage totals and receipts, and the bounded union of comment ids. For other fields the round's value
     wins while the report records stand and the other writer's wins if they moved. That reading watches `pr_number`
     beside the report records, so a verdict about a pull request the issue no longer points at is not acted on
     either, and `review_returned_verdict`, so a verdict another round persisted while the reviewer ran stays for
     that round's road -- this run is recorded, and its verdict neither persisted over that one nor acted on, since
     the disposition measures the run from this reading on. The round is measured from then on against the comment as
     each reading found it, so every later reading keeps each of those moves once. Every write the run makes from
     there is a guarded commit captured over the last such reading (`review_writes.py`): a field another road writes
     after it is kept beside the run's own -- its watermarks and comment ids joined as above, the usage totals the
     comment's -- while a report
     record, `pr_number`, or `review_returned_verdict` it moves, a `review_returned_subject` it replaces, the
     `awaiting_human` / `park_reason` flags a park is taken over -- which a round a reply bought over a parked reading
     stages as that reading already spelled them -- a comment that will not read or was replaced, or one filled past
     room for the write refuses the write with nothing written, and a park refused behind its notice leaves that
     notice with no park recorded, for the next tick's reviewer.
  6. Two kinds of run park before any verdict is read, in this order, and none emits `review_verdict`. A reviewer
     that timed out parks `reviewer_timeout`, which the next quiet tick retries. A Codex reviewer its provider
     stopped parks through `provider_stops.parks_a_provider_stop`: one whose last turn failed on the account's usage
     limit (`provider_failures.codex_usage_limit_failure`) parks `reviewer_usage_limit` instead of reading as the
     crash its empty final message beside a non-zero exit would otherwise be. The stop is read off the
     `codex exec --json` stream on stdout, which that turn leaves beside an empty `-o` file. A review that completed
     and only quoted the provider's words is no stop. The park lands in the run's own guarded commit
     (`review_writes.parks_the_return`) with the correlation fields the timeout park carries, and the run stays the
     one launch the circuit charged for the round. Its bounded notice names the exhausted Codex usage limit, the
     reset the provider gave (as the CLI phrased it, in the orchestrator host's local time) or that it gave none, and
     says a trusted `/orchestrator continue` retries the reviewer after the reset. It quotes the provider's message
     under its own budget, redacted before it is cut, with the reset read off that redacted text
     (`agent_diagnostics._format_usage_limit_diagnostics`). The round, the pull request, the worktree, and the
     developer session are left as they stand. The park never retries itself, and only that command answers it
     (see the awaiting-human branch above). One whose last turn the provider's cybersecurity filter stopped
     (`provider_failures.codex_cyber_policy_failure`: the `cyber_policy` code where the stream carries one, the
     message opening "This content was flagged for possible cybersecurity risk" beside a non-zero exit where it
     does not) parks `reviewer_cyber_policy` the same way, through the same commit and correlation fields -- landed
     ahead of its notice as well, carrying the notice it owes, so a notice that never posted or an edit refused
     behind one that did still leaves the park standing for the next tick to say or record; a notice that tick says
     again emits a park event carrying `agent_role` alone of those fields, since it holds no run -- and is
     logged as a WARNING with the failure's code and the provider's message, redacted and bounded, since the run's
     stderr tail names neither. Its notice says the stop, that no later poll respawns a reviewer over the flagged
     subject, that a trusted `/orchestrator continue` retries it, and that the park leaves the round, pull request,
     and worktree as they stand and changes no verdict or verification evidence, and quotes the provider's message
     redacted and then bounded (`agent_diagnostics._format_cyber_policy_diagnostics`). This park keeps the drift
     baseline (`user_content_hash`) the comment held as the run returned rather than the one the round settled, since
     the flagged reviewer reviewed nothing: words a continue handed it beside the command stay out of the baseline
     the developer report was held to, and the reviewer a later continue buys is not refused that report as stale. A
     `reviewer_usage_limit` park records the baseline its round settled, as it always did. A Codex reviewer's launch
     is recorded only where the comment has room beside it for the run charge behind it and this park, each at its
     widest (`review_records.beside_a_park`), so a reviewer spec configured after the report settled launches no
     reviewer whose park nothing could record (another backend's launch is measured as it always was); a park with no
     room for the notice it owes lands without it, and still posts it. The usage accounting the reviewer's own run
     adds is reserved by neither. Where it takes the last of the room no park or notice is recorded: the next launch,
     measured over it, is refused, but one a shorter spec makes room for runs the flagged reviewer again without a
     continue.
     Otherwise parse the last `VERDICT:` marker (`_parse_review_verdict`):
     - **approved** → handed, with the run, to the returned-verdict disposition (below), which persists it with the
       evidence its declaration earned and publishes that evidence before acting on it. Unless the records moved above,
       the issue has to point at the pull request the subject names, and the whole subject is resolved again
       (`review_coverage._subject_still_stands`), over the issue read afresh, and has to record as the one the reviewer
       was handed — pull request, head, requirements, and the report's revision and digest, its words read again at its
       location, where an edit or a removal refuses the reading itself — and then the pinned comment is read once more
       behind those requests (`review_coverage._verdict_still_stands`), since they are long enough for the issue to be
       pointed at another pull request or a later report to settle. A repoint, a push, an issue edit, or a report edited
       or removed while the reviewer ran or while the subject was resolved again, or a reading nobody could take, means
       the approval is not acted on: the run is recorded over what moved and the next tick resolves the subject as it
       stands. The approval reaches what follows only through its proof, over settled evidence that passed and covers
       every configured `VERIFY_COMMANDS` command, and parks under `reviewer_unverified` otherwise. Then, in order: (1)
       run the local verify gate
       (`verify._runs_the_gate`: `_run_verify_commands(wt, config.VERIFY_COMMANDS, config.VERIFY_TIMEOUT)`), then --
       whatever it said --
       resolve the subject again and read the pinned comment again behind that, watching `review_returned_verdict`
       beside the report records and the pull request pointer, before anything below is written — a comment that will
       not read ends the tick with nothing written, what the comment changed since the last reading is carried first,
       and a `verification_evidence_*` record moved there is a move as surely as a later report, since the approval
       would rest on evidence no longer current -- and so are a review subject or `review_approved_evidence` moved,
       and a `developer_report_owed` recorded, a debt the subject stands only without; a park or a `late_collapse_*`
       record another road put down there ends the tick with nothing written and the verdict kept, since a human or
       the squash recovery answers it and no write behind may clear or end it; an empty command tuple returns
       `not_run`, which advances without
       being evidence that anything passed, and any other non-ok result parks — only where the subject and those
       records stood: a result about a subject that moved while it ran is recorded, not parked on — through the
       funnel a returned verdict's parks take (`review_parks.parks_over_the_subject`, worded by
       `verify_failure_notices._verify_failure_park`), which holds it to the subject once more behind its own notice
       and lands it only behind a notice that was identified, with a typed `park_reason`
       (`verify_failed` / `verify_timeout` / `verify_dirty` / `verify_head_changed` / `verify_tree_changed`) and the
       approval / squash / handoff do NOT fire (see
       [`configuration.md#local-verification-gate`](../configuration.md#local-verification-gate)); otherwise, where
       the subject and the records stood, (2) post `:white_check_mark: codex review approved.`, then resolve the
       subject once more, prove the round's checkout still stands on the head that subject names with nothing left
       uncommitted (`handoff._Held.checkout_stands` — the gate proves the checkout only while its commands run and
       reads nothing where none are configured, the squash is taken from this checkout, and with
       `SQUASH_ON_APPROVAL=off` a checkout ahead of the pull request is one `documenting` would publish as its own
       recovered docs work; a moved or dirty checkout records no approval and squashes nothing, and one nobody could
       read holds), and read the pinned comment behind that comment — held to the report records, `pr_number`,
       `review_returned_verdict`, and the `verification_evidence_*` records in hand, and to the review subjects,
       `review_approved_evidence`, `developer_report_owed`, the park, and the `late_collapse_*` records as the comment
       carried them when the arc last read it, and laid over the comment as read, so a round spent or a run charged
       meanwhile is kept (`handoff._holds_its_records`): a push, an issue edit, a later report or evidence revision, a
       report recorded owed, a verdict put in place, or a park or collapse record another road put down meanwhile
       squashes nothing and records no approval -- the approval's verdict kept waiting behind a park or a collapse
       record, and retired behind anything else the approval was proved over -- and the approval comment stays on the
       ledger wherever the comment reads. The evidence the held
       verdict was proved over is proved again behind the comment as it is behind the gate
       (`handoff._Held.evidence_stands`), since its artifact can be deleted or edited on the pull request where no
       record shows it: evidence that no longer proves retires the verdict and squashes nothing, and evidence nobody
       could read keeps it for a later tick. Only then stage the subject as `review_approved_subject` and the claim
       beside it as `review_approved_evidence`, retiring the `docs_verdict`, `ready_ping_sha`, and `ready_ping_pending`
       an earlier approval left, since each is keyed on a head this approval may share. The approval the arc holds is
       the `review_returned_verdict` of its own run's round and subject, where one waits, and whichever write the arc
       makes sets it to `null` -- the park, the write recording a moved subject, or the squash tail's -- save where the
       subject would not read, which keeps it for a later tick; a verdict another road put in its place stays; (3) when
       `SQUASH_ON_APPROVAL` is on (default), call
       `_squash_and_force_push` (subject reuses the first commit when it carries a reusable `<prefix>:` form —
       Conventional **or** repo-local such as `event:`/`career:` — otherwise `<inferred-prefix>: <issue title>`, where
       the prefix is inferred from recent base-branch history via `_infer_subject_prefix` and falls back to
       `fix:`/`feat:` only when no repo-local prefix dominates; with `PR_REF_IN_SUBJECT` on (default) either subject
       is then normalized by `_subject_with_pr_reference`, handed the tracked issue's number as well as the pull
       request's: the line ends in exactly one ` (#N)` naming the request, one already reading that way is left
       alone, and the issue's own reference is dropped — whether a developer copied it out of recent history or an
       earlier publication left it standing ahead of its own, so `<subject> (#issue) (#PR)` lands as
       `<subject> (#PR)`. `N` is the reviewer run's `pr_number` here, and the pinned one when
       `_recovers_a_recorded_collapse` rewrites the branch afresh, while `off` keeps the selected subject exactly,
       appending nothing and stripping nothing; pushed with
       `--force-with-lease`). A branch of **one** commit is put through that same path for its subject alone whenever
       `PR_REF_IN_SUBJECT` is on and that normalization would write the subject differently — a line missing the
       reference, and one still carrying the tracked issue's beside it: same `reset --soft`, same
       hardened commit, same gate, same leased push, `squashed_count=1`, and no `:package:` notice, since nothing was
       collapsed. With the switch off, or with a subject that already reads as the normalization writes it, or with
       no commits over the base at all, the call is the `squashed_count=0` no-op it has always been and HEAD is
       untouched. That call
       answers
       a squash an earlier tick did not finish first, from the record that squash wrote before it ran, so a
       collapsed-but-unpublished branch is resumed rather than reported as having nothing to squash — and it does
       so whatever `SQUASH_ON_APPROVAL` says, since the switch decides whether a NEW collapse is made and one
       already on the branch has to be finished either way. A branch the recovery hands BACK after dropping a
       record is entered on the publication before it is handed on, since no rewrite follows that drop to read the
       pull request — and that reading is taken whatever `DECOMPOSE` says too, because with no push behind it
       there is no lease to answer a remote somebody moved. The checkout is proved again once the reading comes
       back, since the read is a request and a commit landing in that window is work no reviewer saw on a branch
       this road reports as standing where it planned. On squash / force-push failure, park awaiting human
       under a durable
       `park_reason="squash_failed"` and stay on `workflow:validating`, through
       `review_parks.parks_the_failed_squash`: prepared before its notice as the guarded commit it lands as, beside
       any verdict it does not retire, and landing only behind a notice that was identified, over the records in hand
       read again behind it and — on the approval road — the approved subject resolved again there; a push or an edit
       there drops the approval's verdict and parks nobody, a subject nobody could read or a notice that left no id
       writes what the squash left with the verdict kept and no park, a comment with no room for the park posts and
       writes nothing, and a park whose commit lands unconfirmed reports no human wait and is found standing, and
       mentions nobody again, by the next tick. The
       notice names which of four places
       that left the branch: the approved
       commits are still on it — the ordinary failure, which aborted before anything destructive or restored what it
       rewound, including a record whose reset never ran — or a collapse this tick could not finish is standing
       there instead, with the approved history reachable only from the head the record names, or the branch grew
       PAST that head and the approved commits are under the work on top of them, or none of it has been shown.
       The record, the checkout's own head, the recorded head as an OBJECT, and the ancestry between the two are
       all read, since an outstanding record is not proof the rewrite happened, a recorded head this host does not
       hold is a reflog entry nobody could look in, and one still reachable from HEAD was never rewritten at all.
       Once the squash returns, before that park and before anything below — the write a held squash makes included —
       the pinned comment is read again and has to carry the report records, `pr_number`, `review_returned_verdict`,
       and the `verification_evidence_*` records the state in hand carries, and the review subjects,
       `review_approved_evidence`, `developer_report_owed`, the park, and the `late_collapse_*` records as the tail
       last read or wrote them (`handoff._holds_its_records`): the rewrite and its force-push are time another road
       can settle a later report or evidence revision, record a report owed, repoint the issue, replace the verdict,
       park the issue, or record a squash in. Where it moved them, nothing more is posted and the label stays: the
       one write is the comment as read with the ledger entries of what the tail posted -- and the approval's own
       verdict set to `null`, save behind a park or a collapse record another road put down, which keeps it waiting
       for the human or the recovery that answers it -- and the collapse the squash recorded is the next tick's
       recovery to finish, over what the comment carries then; one that will not read writes nothing. The squash's
       own writes — the collapse record ahead of its rewrite, the size gate's — carry the state in hand whole, and its
       reply does not say whether it made any, so its gate is handed a client that guards and follows them
       (`squash_writes`). Each is held first to the same records,
       laid over the comment as read then, and landed as a guarded commit, exactly as the tail's own writes are, and
       one whose records moved or whose commit did not land is
       refused the way a write GitHub refuses is: the record ahead of the rewrite is not made and nothing is
       rewritten, and past the rewrite the collapse it recorded is left for the next tick's recovery. A refused write
       puts back with the state what the reading ahead of it took in -- the reading the state is synced with and the
       tail's last reading -- so a field another road wrote is kept by whatever lands behind it, a park included,
       rather than read as one the tick deleted. The reading
       behind the squash is measured from the last write it made, or from the reading before it where it made none,
       so a field another road wrote while it ran — a round a reply spent — is kept, and a field the squash's own
       write carried is not taken for the tick's; the push goes to the pull request the tail was handed. Every
       write behind that reading — the handoff's, the park's, the one a refused notice leaves — is held to the same
       records again, the report debt, the park, and the collapse record among them, laid over the comment as read
       just ahead of it, and landed as a guarded commit decided on them (`handoff.HELD_ON`), so what another road wrote
       behind the notice is kept, and one that moves them under the commit refuses it with nothing posted, written, or
       relabeled behind it. A record of the collapse whose commit lands with its response lost is taken by the squash
       as refused, so nothing is rewritten, announced, or parked; it carried the approval staged beside it, so the
       tail's reading behind the squash records what it posted and retires the approval's verdict, and the next
       tick's recovery finishes that collapse under the approval recorded, with no second reviewer. (4) On success,
       if `squashed_count > 1` post `:package: squashed N commits to 1` — a count of 0 or 1 replaced no history and
       posts nothing — seed the in_review watermarks (the pull request and both threads read inside one try, so a
       snapshot any of them refuses leaves every watermark as persisted, an unset one included, for `in_review` to
       initialize; the walk advances only through the orchestrator's own comments, the issue-thread comments the
       delivered stretch covers, and bare run-grant controls — the pickup's age vouches for
       nothing, nor anything numbered above the bound the two reads give — and stops at the first unseen
       human comment on EITHER surface, so a PR-conversation comment
       numbered below a consumed reply holds the seed back rather than being swallowed by it — the scan that
       follows drops the consumed reply on its own), then end the collapse record and persist —
       leaving `late_collapse_handoff_sha` in its place, the approved head for an approval that collapsed nothing —
       and only then, once that commit has landed, relabel to `workflow:documenting`, dropping that record in a
       guarded commit of its own behind the label. A rewrite leaves the evidence the approval rests on
       answering for the head the reviewer was handed, so that write also carries it onto the head the rewrite
       published -- a collapse, a one-commit subject rewrite, or the recovery's finish alike -- under the carry-forward
       decision described under
       [the verification-evidence transaction](#the-verification-evidence-transaction-every-dispatch), taken ahead of
       the comment that write is laid over (`squash_evidence`): only where both the tested commit and
       the published head read, in this repository, as the tested tree, the verification context is unchanged, the
       recorded review subject is still exactly the one the approval covers (its report revision and digest and its
       requirements with it -- a review recorded about the published head since is a later round, and refuses the
       carry), the pull request stands on the published head, and the evidence's artifact is still the one that
       settled. What is carried is the run step (1)'s verify gate
       made on the approved head where it passed whole and binds (`verification_local_runs`): what this orchestrator
       observed, carried as orchestrator-executed evidence naming that head as the commit tested, with its own
       transcript, over the same proofs save an artifact it never had. Where it binds nothing -- an empty
       `VERIFY_COMMANDS`, which runs nothing -- and on the recovery's finish, which runs no gate, the reviewer's
       evidence the approval was proved over is carried instead. The carry is recorded as a new
       `verification_evidence_pending` transaction -- the tested commit and tree unchanged, the published head its
       target, the carried run's transcript -- and `review_approved_evidence` is pointed at it, its digest and flags
       those that transcript earns, only where the very candidate that write's guarded commit sends -- another road's
       writes since included -- has room for the carry's record, its settlement, and the invalidation behind it; one
       without that room is invalidated in its place instead, in a commit of its own carrying no transaction
       (`handoff._Held.settles`), rather than left owed and unpublishable or unrecorded with its handoff, whose
       collapse the next tick would announce again. The relabel is held this tick, and the next tick's reconciliation
       proves the binding whole (the report and requirements included) -- and, for the reviewer's evidence, that the
       artifact its transcript was copied from is still current and says what was copied, ahead of the post and again
       at the settlement, so an edit or a deletion of it refuses the carry -- publishes an artifact naming the commit
       that ran and the new head as an equivalent-tree target, and settles it, so step 1's handoff moves the label over
       evidence answering for that head -- without a second reviewer, however many ticks the publication or the
       relabel take; a carry still owed for its approval, the comment having had no room to settle it, holds that
       handoff until a later tick settles it. A refused carry -- another or an unreadable tree, a context moved
       before or while the squash ran, a review subject replaced, a pull request moved off the head or ended, an
       artifact gone or edited, or a comment with no room for the carry and the approval's claim rebound to it --
       invalidates the current
       evidence into history, retires the approval it answers for with it (`review_approved_subject` written `null`,
       which no reader takes for an approval; one another road recorded in its place, of another subject, stands),
       and drops the handoff in that same write, so the next tick hands the head to a fresh
       review rather than a relabel; a pull request or artifact nobody could read records nothing and leaves the
       handoff for step 1 to decide again. Nothing is carried where the evidence already answers for the head (the
       squash rewrote nothing), save that a context moved meanwhile invalidates it all the same; nor where the
       approval rests on no evidence or on evidence the records no longer carry as the latest, which the coverage
       check below refuses on its own; the gate's run is evidence nowhere else. The relabel is held, with the rewrite
       already finished,
       unless the approval still covers the report as it reads at its location, the requirements over the issue read
       afresh (the approval's own revision and the baseline both), and the head over the pull request read afresh —
       the commit the rewrite published, or the head the approval was given where it rewrote nothing
       (`review_coverage._approval_holds`); an edit or a push during the squash is work nobody reviewed — and unless
       the pinned comment, read last, still carries the report, `pr_number`, `review_returned_verdict`, and
       `verification_evidence_*` records in hand, and the three review subjects as it carried them when the tail last
       read or wrote it; the next tick answers whatever moved, through step 1's handoff reading. The label is not moved
       past a `review_returned_verdict` still waiting there, a later review's or this approval's own, and the handoff
       record ends all the same. That record is ended over the
       comment read again once the label has moved, and only where it still names the commit this handoff
       finished beside the report, `pr_number`, `review_returned_verdict`, and `verification_evidence_*` records the
       move was taken over, and beside the three review subjects as the comment carried them just ahead of the move,
       so what another road wrote during the relabel stands. A verdict or squash handoff another road puts down
       during the relabel is past every reading here, so the move lands over it, and a later report or evidence
       revision settled, or a review subject replaced or removed, then leaves this handoff's record standing; either
       way the next `documenting` tick hands the issue straight back (its step 0), where step 1 answers the handoff —
       dropping it for the reviewer where the approval no longer covers the report, and invalidating a carried
       evidence whose review subject went — and the verdict holds the label.
       A relabel that does not land is not raised
       past the handoff: everything it owed is durable, and step 1 moves the label on the next tick instead of a
       second reviewer being run over a branch already published.
     - **unknown** (no marker) → park, split by whose failure it was
       (`_reviewer_no_verdict_park`). A usage-limit stop never gets here. An empty last message with a non-zero exit
       (a crash), or a message opening with
       a transient provider refusal (`is_transient_provider_failure` — `API Error: 529 Overloaded` and its 5xx
       siblings), is tagged `reviewer_failed` so the next tick's transient-recovery branch re-spawns the reviewer;
       real reviewer text that merely omitted the marker stays `reviewer_no_verdict` for human adjudication.
     - **changes_requested** → handed to the returned-verdict disposition (below) the same way, held to the same
       whole-subject check first, the comment read behind it, since a change request of words the pull request no longer
       carries would pay a developer to answer a review of work that is not there; it is not acted on, and the run is
       recorded, wherever the subject moved while the reviewer ran or while it was resolved again. Otherwise it is
       persisted, the evidence its declaration earned -- a failed run included -- is published, and its handoff
       (`validating/review_handoffs.py`), its guarded commit prepared first so a comment with no room for it posts
       nothing, posts the feedback to the PR -- the reviewer's findings with its verification
       declaration set aside once that is read, each check they keep as its diagnostic, and the very words
       the fix prompt quotes (`engine/review_findings.py`) -- then flips the label to `workflow:fixing` BEFORE spawning
       the dev so the active job is observably "fixing reviewer-requested changes". Resume the dev with the fix
       prompt (routed via `implementing/developer_run.py`'s bounded coordinator to recover premature AGY command exits
       before disposition), and read what it hands back through `validating/fix_reports.py`, which holds the round to
       the developer report contract as the requirements-drift disposition holds a body-edit resume to it: on a new
       commit + clean tree the report is recorded as `developer_report_delivery` BEFORE the
       [size gate on a published pull request](#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr)
       reads the candidate, and on a push, bump `review_round`, clear the reviewer anchor, flip back to
       `workflow:validating`, and only then bind the report to that publication and settle it through the
       [reconciliation](#the-developer-report-transaction-every-dispatch) (`validating/report_settlement.py`). A
       no-commit run that finds a stranded unpushed fix on a clean HEAD (see `_handle_fixing` step 9) publishes it the
       same way; the report contract is the RUN's only where that run committed or reported, since the commit an
       earlier round stranded owed its report to that round and the debt it left is what holds the reviewer off the
       head this lands on.
       A no-commit run that ends on a **report outcome** is the one handover with no code in it: the fix prompt asks a
       reviewer item naming report content and no repository change to be answered in the report, so the report is
       recorded for the head the pull request is PROVED to be standing on and routed exactly as a pushed fix is,
       because the next reviewer reads the report as well as the diff. That proof is affirmative on both halves
       (`validating/fix_report_evidence.py`): the branch standing exactly where its remote is — a clean tree, a local
       HEAD, a fetched tip, a divergence git counted as zero both ways, and HEAD equal to that tip — AND the
       code-publication receipt naming that same commit on this pull request. Nothing is inferred from an absence,
       because "this run committed nothing publishable" is the same answer the disposition gives a checkout nobody
       could read, a fetch that failed, a divergence git refused and a remote that moved — each of which may be a
       branch carrying a commit the pull request has not got, which a report published over would describe a head no
       reviewer will ever see. Short of all of it the round parks under `report_undeliverable` with the debt recorded
       and the report NOT written, and the commit under it reaches the pull request through the ordinary gate once the
       reading that refused can be taken. A **verified** outcome names a report already on the pull
       request: it is re-read at that exact location, held to the digest and the author trust the developer named, and
       settled with nothing posted a second time. The round and the reviewer anchor are frozen once, and WHEN they are
       written is what tells the two handovers apart. A pushed fix spent its round on a commit the pull request now
       carries, so the size gate's own write beside its receipt is where they are durable and this route only
       re-applies the same pair for the one push that write could not carry. A report with no code in it has bought
       nothing until it is on the pull request, so NOTHING of the handover is written before it lands: the pair rides
       the record and is applied by the write that settles the report, confirmed or replayed — a post GitHub refused, a
       re-read that failed, a requirements edit landing mid-run, or a crash leaves the round unspent and the replay
       anchor intact for the round to be finished again. The label moves before the binding either way, and it is the
       only road to confirmation: the review hold on `workflow:validating` is what binds a delivery and settles it, and
       it refuses every reviewer while the report is owed — so a replayed publication or handoff counts no second
       round and no reviewer reads unconfirmed work. The record freezes the `fixing_round_settled` mark beside that
       pair, as `_handle_fixing`'s own rounds do. Settled under `workflow:validating` it is a mark no correlation
       places, and the next fixing tick retires it unspent; but a relabel that never lands — a process dying on it, a
       label write GitHub refused — leaves the delivery unbound on `workflow:fixing`, where `_handle_fixing` step 4
       binds it and hands the round back on that mark, rather than letting its scan read whatever arrived since
       under a route the settlement has just closed. The dev spawn records `stage="fixing"` for analytics.
       On any park (timeout -- or the session limit, where an account quota caused it --, premature execution
       exit, no-commit, dirty, push-fail) the label STAYS
       `workflow:fixing` with `awaiting_human=True` and `_handle_fixing` owns the awaiting-human cycle thereafter.
       The [fixing handler](#_handle_fixing-label-workflowfixing) describes the same AGY recovery used here. One
       immediate continuation in the same session can finish pending tool steps. If any remain, the fix parks as
       `agent_execution_failed` without publishing or clearing the reviewer anchor, watermarks or local edits. When
       a fix is committed and published, feedback watermarks are settled and `pre_implement_sha` is
       cleared on return to `workflow:validating`. A run that
       COMMITTED and handed over no usable report — including an unfinished one no timeout stopped, exempt from
       the contract because the roads that exemption serves publish
       nothing either way — parks under `report_undeliverable` with nothing pushed, the commit in the worktree and
       the round unspent, in this road's own words rather than the engine's; a run an account quota stopped, there
       or over a report an earlier round still owes, leaves the same debt under the session limit instead, which a
       bare continue retries. Every park a reporting round earns carries
       the input its prompt delivered into the park's OWN write rather than a caller's afterwards: durable over
       feedback that still reads as unanswered, the park is one the next tick reads as fresh and resumes the developer
       over again, with nobody having replied and another agent run spent. An `interrupted` dev resume is ignored:
       the handler returns WITHOUT writing
       the post-spawn state (no resume-budget charge, no watermark, no park), so the pre-spawn `workflow:fixing` flip
       stands and the next tick re-runs the cycle; any commit the killed run left is republished later via the
       stranded-fix tail, not this run.
     - **the returned-verdict disposition** (`validating/review_disposition.py`), which every verdict a live round
       returns is handed to, prepares an approval or change request of a standing subject and then acts on it or parks
       it (`disposes_of_the_verdict`). A run that does not name, as a whole number, the pull request its subject is on
       is refused before anything is minted, written, or published. Otherwise the preparation takes the transaction its
       declared commands are minted as, then the subject held to what stands and the comment read again behind that
       resolution -- a `verification_evidence_*` record moved since refusing it as surely as a report -- then the run's
       own records staged, its usage left as its own accounting landed it, and the verdict persisted as
       `review_returned_verdict` with that transaction in ONE guarded commit before anything is published
       (`review_writes.lands_the_verdict`), decided on the report, pull-request, verdict, and evidence records as that
       reading spells them: one another road moves after it, or a comment that will not read or was replaced, refuses
       the commit with nothing written or published, and an edit never confirmed publishes and acts on nothing, the
       next tick's reconciliation and recovery publishing and finishing the verdict and transaction it may have left
       with no second reviewer, artifact, count, charge, or round. A subject that moved by then records the run with no
       verdict, and one nobody could read writes nothing; a verdict whose record would not read back as written, or
       that the comment has no room for beside its transaction -- measured again over the very candidate the commit
       sends -- is written and published nowhere, and parks under `reviewer_unrecorded` (below), saying which. The
       transaction is published through the
       [evidence reconciliation](#the-verification-evidence-transaction-every-dispatch), and the verdict is ready to act
       on only while the comment still carries it as persisted, its subject -- held to it once more, the comment read
       again last -- still stands, and its claim, judged over that last reading, has settled, or it declared none: a
       settlement of the very evidence it claims readies it, and a push, a later report, or a later revision
       superseding that evidence drops it. A later tick asks the same of a waiting verdict from the pinned comment alone
       (`waiting_verdict_ready`), holding the standing subject to the one the record names, and finishes a ready one
       (`finishes_the_verdict`) only beside a run its caller rebuilt of the verdict's own round and subject, naming the
       pull request that subject is on, each read as the record spells it: through any other -- of another round,
       subject, or pull request, naming none, or of a round `False` for `0` or a report revision `True` for `1` -- it
       acts on nothing and writes nothing. What an owed transaction, a lost claim, or a `pr_number` moved to another
       pull request does to a waiting verdict, and what every write of the disposition keeps of another road's, are the
       returned-verdict record's rules under [pinned state](labels-and-state.md#pinned-state). The two parks a verdict
       takes instead of being acted on are filed in
       `validating/review_parks.py`: an approval relying on no valid evidence under `reviewer_unverified`, and a verdict
       that could not be persisted under `reviewer_unrecorded`, with nothing published or acted on -- its notice asking
       for room on the pinned comment only where room is what refused the verdict, and not where it would not read back
       as written. The returned-verdict record also says how each park is measured before its notice, what a move found
       behind the notice does to it, and what only a park that lands writes. Neither park retries itself: a bare
       `/orchestrator continue` buys a fresh reviewer, and a reply with words in it is requirements the developer
       answers first. An approval reaches the approval arc above only through its proof
       (`validating/unverified_approvals.py`), over a gate built on its run's checkout: the evidence its claim names has
       to be `verification_evidence_current` exactly, prove current again, show `passed` on its artifact re-read at the
       comment it settled as, and cover every configured `VERIFY_COMMANDS` command exactly, exiting 0 -- the claim's own
       flags refusing it early but never standing in for the artifact -- and the pinned comment, read last behind the
       proof, has to carry the report, pull-request, verdict, and evidence records the proof was taken over. A refusal
       comes back in the words the `reviewer_unverified` park carries, and the disposition parks it only once it has
       held the approval to its subject and claim again, measured from the comment its readiness was proved over: a
       refusal over a push, a later report, or a later revision is a fresh reviewer's to answer, so the verdict is
       dropped instead. An approval whose declaration earned no evidence parks with no proof asked, in the words its
       returning tick has for why; a later tick's record keeps no copy of them, so its refusal names what is true of
       every such declaration. A proof nobody could read holds the verdict, untouched, for a later tick; and a proved
       approval is handed to the arc measured from that last reading. A ready change request reaches its developer
       through its handoff (`validating/review_handoffs.py`): only the decision the request was persisted from -- its
       round, verdict, subject, and feedback -- is handed over in the tick its reviewer returned, and a later tick,
       holding no decision, hands the request over from the record alone, in the checkout the issue's developer resumes
       in -- restored only behind the relabel, once the launch is held to its subject, so a moved subject drops the
       verdict with no checkout restored. Nothing is posted, written, relabelled, or launched while the state in hand
       shows a park standing -- another road's, which the reading that proved the request ready carried onto it -- and
       the request waits for the reply that clears it. The handoff's guarded commit is prepared over the comment read
       afresh before anything is posted -- the verdict at its widest handoff, the developer's charge beside it -- so a
       comment another road filled, moved, parked, or replaced posts nothing; then the feedback is posted on that
       subject's pull request -- or, on a later tick, the post an earlier one made for this very request is found there
       -- in the words it posts, the line naming the review held to the request's round alone whichever reviewer and
       round cap it names, and the hidden receipt below them naming the request's round, subject, evidence claim,
       verdict, and feedback, so another request's receipted post in the same findings is never taken -- this
       orchestrator's own and no copy another author wrote, read off the
       whole thread so findings quoting the pinned state's marker are found too, and taken instead
       (`validating/feedback_posts.py`) -- and a post that failed, left no positive whole id, or had no such pull
       request to go on holds the verdict unhanded with nothing written; the subject -- with the pull request the issue
       points at and the evidence the request claims -- is held again behind that post; the verdict is committed as
       `handed`, with the id of that post as its `anchor`, beside the `pending_fix_reviewer_comment_id` anchor BEFORE
       the relabel to `workflow:fixing`, decided on the report,
       pull-request, verdict, and evidence records, the anchor, the run ledger, and `awaiting_human` and `park_reason`
       as that reading spells them, and held to the room its preparation was -- another road moving one after it, or
       filling the comment past that room, refuses the commit with nothing relabelled or launched, and an edit never
       confirmed is resumed by the next tick from the comment, or handed again behind the post it finds; and the
       launch -- subject, evidence, run ledger, anchor, and no park standing, over the comment read again, and at the
       run circuit's charge and start the park's flags where the last reading had them -- is held to what stands
       before that relabel and once more before the developer launch, so the issue is never relabelled for a launch
       another write behind the handed one already ruled out, and a park another road recorded meanwhile is kept for
       its reply with nobody launched under it, a move behind any of those requests dropping the verdict and the
       anchor naming its post over the newer records -- unless the reading that proved the move records
       `agent_run_owed_started` at `handed`: that developer's own push moved it, and the verdict is retired as launched
       (below), its anchor kept for that developer's replay. Each such drop, and the retirement below, is a guarded
       commit decided on the verdict and `agent_run_owed_started` as the comment spells them -- a drop on the records
       and the anchor besides -- so another road's verdict in this one's place, or a start moved, refuses it with
       nothing written; a drop clears the anchor
       only where the verdict it dropped was this road's. A verdict already `handed`
       posts nothing again, and relabels and launches that developer
       — or, where `agent_run_owed_started` records that developer's start at `handed`, drops the verdict in a guarded
       commit over the comment as it stands, keeping what another road wrote since, the developer already launched
       (another road's run
       charged meanwhile under an `agent_run_fingerprint` of its own, a reviewer's say, records no such start, and a
       charge still standing as an unstarted `agent_run_reservation` under the launch's own fingerprint recorded none:
       the launch stays owed, honoring that reservation; a charge whose record no reader takes -- its fingerprint gone
       or unreadable, an unstarted reservation included, its phase unreadable under that fingerprint, or a run count
       below `handed` -- may be that very launch, and holds it), which is asked again right before every launch so a
       developer another road launched behind the relabel is not launched twice -- and once more by the run circuit, on
       the readings it charges and starts the launch from, which refuse it with nothing started or written over them
       where another road started that developer, charged a run over its reservation, started a run of that launch's
       very identity with no owed count, or left a charge whose record no reader takes -- a continuation of the launch's
       own start excepted -- after the handoff's last reading, pinned another comment in its place, or where the
       verdict, the anchor, the report records, the pull request the issue points at, or the claimed evidence moved
       there, the whole subject resolved again right behind the charge (`validating/review_launch_hold.py`;
       [The agent-run circuit](labels-and-state.md#the-agent-run-circuit)). What else another road wrote on a reading
       the launch stands on is carried onto the state the developer's run is written back from, and the developer's run
       retires the verdict only in a guarded commit decided on it, the pull request the issue points at, the start of
       its launch, the anchor, and the park's flags (`review_writes.ANSWERED`): the commit recording its report, which
       writes the retirement itself (`report_records.HandedRun.retires`) -- the transfer of the capture the launch
       took of that report, where it took one (below) -- the commit landing a park the round takes
       instead -- a timeout's, a question's, or one over a tree or a push it could not publish -- or, where no report
       was recorded first, the hand-back behind the relabel. It is prepared over the comment read afresh right behind
       the run (`HandedLaunch.retires`), and every write recording or holding the report is decided on the same records
       (`HandedRun.decided_on`), so a verdict another road put in this one's place, a repoint, a start written away, the
       anchor repointed, or a park recorded -- behind the run or right ahead of the record -- writes, posts, pushes,
       relabels, and spends nothing of that result, and a hand-back refused over what another road wrote while the label
       moved settles nothing and keeps it; a park recorded over a repointed anchor would have a failed run's
       `/orchestrator continue` replay another comment, or none. The verdict stays until that write lands with it, so a
       commit never confirmed leaves both or neither and the ticks behind answer it as they would a confirmed one --
       never a retired verdict with nothing recorded, handed back for a review nobody asked for; a run paused, killed by
       the shutdown sweep, or refused at the circuit retires nothing. The parks the report domain takes over a report
       the run still owes -- none written, one it cannot record, an unfinished round, or an unproved head -- are that
       domain's guarded commit too (`report_delivery.parks_the_debt`), retiring the verdict in the park's own commit
       (`ReportWrite.behind`), so a lost park response leaves both or neither as well. Before either launch, the
       [pinned feedback anchor](labels-and-state.md#pinned-state) must identify the exact post to replay. Missing,
       malformed or conflicting ids block both the relabel and the launch.
       The launch carries the request's road (`validating/fix_road.py`), frozen over the comment as it then reads: the
       change request's route under `workflow:fixing`, the requirements baseline the report is stamped with, the round
       settlement it rides -- `review_round` one past the reviewer's, the anchor cleared, the settled-round mark -- and
       a digest of the request as handed, the pull request the issue points at, and the feedback anchor. A return that
       finished on its report is captured as `developer_completion` as it comes back, live hold or not, beside the run's
       accounting and nothing else, so the request stays handed beside it. The round's report is recorded by handing
       that capture to the delivery (`implementing/captured_report.py`), decided on the frozen records and on
       everything `HandedRun.decided_on` names, with the request's retirement and what the tick settled around the run
       riding the same commit: the request's retirement and the durable ownership of its answer land together or not
       at all. A report alone parked over loose work, or a head the branch or the receipt refused, is recorded nowhere,
       so its capture is withdrawn ahead of the park, and the reply that answers it is captured afresh; one whose head
       proof met a reading that did not return -- a status, a fetch, a divergence count, a checkout read moving -- keeps
       the capture and the request, holding the tick with nothing written, and the recovery takes that reading again
       with no developer run. The recovery finishes a held round only over its reviewed subject read again save the
       head the run was asked to move (`validating/captured_fix.py`): the settled report read beside the handoff its
       settlement wrote and re-read at its location as the revision the request was reviewed over, and the evidence it
       claims still settled beside the handoff its settlement wrote. A report settled since, one refused for good, or
       superseded evidence retires the capture by a guarded invalidation, leaving the request for the fixing stage's
       road to drop; a report nobody could read, a settled pair that disagrees -- either record without the other, or
       the two naming another revision, pull request, or commit, judged ahead of the revision reviewed -- evidence
       still owed, or evidence damaged -- current evidence beside no handoff that describes it included -- holds it.
       The round's report is recorded decided on that subject as the recovery read it, as on what the request's
       retirement is decided on (`review_writes.VERDICT_STANDS_ON`, `HandedRun.decided_on`), and the transfer holds
       those records to the reading the recovery decided on before it reads the comment afresh: a record moved or
       damaged while the subject was read refuses it, and the capture waits with nothing written.
  7. `paused` / `backlog` applied mid-run → each of the three dev resumes (the drift resume, the awaiting-human
     resume, and the CHANGES_REQUESTED fix resume) re-checks a FRESHLY fetched issue via `_paused_during_agent_run`.
     On a hit the handler returns WITHOUT running its result handler (`_post_user_content_change_result` /
     `_post_requested_fix_result` / `_handle_dev_fix_result`), so no comment posts, no push, no `review_round` bump,
     no relabel, and no pinned-state write but those the run's own owners land, such as its charge -- and, on the third
     resume, the capture of a report the run finished on. The committed work stays on the branch, and the
     CHANGES_REQUESTED path leaves the pre-spawn `workflow:fixing` flip standing, its request still handed. Once the
     label is removed, a capture is finished by the
     [captured-completion recovery](#the-captured-completion-recovery-every-dispatch) ahead of `_handle_fixing`, with
     no developer launched; a run that finished on no report captured nothing, and `_handle_fixing` owns the issue --
     where the recovery's branch reading (`validating/stranded._stranded_evidence`) finds the discarded run's commit
     missing from the pull request, the
     handed-request recovery retires the request whose developer ran only in the `report_undeliverable` park
     recording the report that commit owes, so the next tick runs, pushes, and relabels nothing and spends no review
     round over that commit.
- **Output**: label moved to `workflow:documenting` (approval after verify + squash) OR `workflow:fixing`
  (CHANGES_REQUESTED, then back to `workflow:validating` with `review_round` bumped on the round's handover — a
  pushed fix or a report delivered with no commit) OR `workflow:decomposing` (the size gate held a fix or a
  transient-park recovery push) OR no
  label change with `review_round` bumped (awaiting-human resume, drift, transient-park recovery push — except where
  an `in_review` hand-back already reset the budget for exactly that publication, that round is already counted, or
  an owed report's record carries it) OR no label
  change and no reviewer (a developer report still owed) OR a HITL park.

## `_handle_in_review` (label `in_review`)
- **Trigger**: each tick while label is `in_review`. Set by `_handle_documenting` on the final-docs hop of every pass
  that finished, a published docs commit verified and completed or a pass that published nothing. Also runs on
  closed-`in_review` issues for external-merge finalization.
- **Input**: pinned `pr_number`, `branch`, `dev_agent` / `dev_session_id`, and three watermarks (`pr_last_comment_id`,
  `pr_last_review_comment_id`, `pr_last_review_summary_id`) — one per id namespace GitHub uses for PR feedback. Mixing
  any two namespaces under one watermark would silently drop or replay one side. The stretch of the issue thread
  developer prompts were handed — above `delivered_after_comment_id`, through `delivered_through_comment_id` — is read
  beside them but is not a fourth watermark: it is the issue thread's own delivery record, apart from the reply
  boundary `last_action_comment_id` a park waits above (see [`labels-and-state.md`](labels-and-state.md),
  **In-review watermarks**), so the thread is scanned past `pr_last_comment_id` with everything that stretch covers
  dropped — never a comment a bounded first prompt cut, which sits at or below the floor, nor one a park's stamp or a
  pickup's boundary stood over unread — and the PR conversation is scanned past `pr_last_comment_id` alone. A comment
  on the pull request numbered below a reply an implementing or validating resume already answered is unread, not
  delivered.
- **Internal flow**:
  1. If `pr_number` is missing → park awaiting human.
  2. Read the PR via `gh.get_pr` and delegate the terminal arcs to the shared `_drain_review_pr_terminals` helper (also
     called by `_handle_fixing` and `_handle_resolving_conflict`). The orchestrator never merges from here, so any
     `merged` state observed was produced externally. Branch on `gh.pr_state(pr)`:
     - `merged` → stamp `merged_at`, set label `done`, write pinned state, emit `pr_merged`
       (`merge_method="external"`), close the issue, `_cleanup_terminal_branch` — the checkout where it is proven the
       issue's own, and the branch on both hosts only where the one the record pins, read raw rather than through the
       resolver, is the issue's current-layout name; a flat or foreign branch, and a tree standing on one, are kept.
     - `closed` → stamp `closed_without_merge_at`, set label `rejected`, emit `pr_closed_without_merge`, close,
       cleanup.
     - `open` BUT the issue was closed manually → set label `rejected` WITHOUT branch cleanup so the operator can
       salvage the still-open PR.
     - `open` with an open issue → fall through.
  3. **A stale approval → relabel back to `workflow:validating`.** Asked right behind the terminals and ahead of
     everything below (`_hands_a_stale_approval_back`), on any of three readings. A report a requirements-drift
     resume recorded and this issue still owes its pull request — a delivery its push never carried, a transaction
     not yet settled, or the debt of a run that committed with no report. Or `in_review_handoff_pending`, the marker
     a hand-back leaves until its own relabel has landed, which is what an outcome recording NO report needs: an
     `ACK:` whose relabel failed leaves no debt, no drift to re-detect, and nothing else to say the move is owed, and
     a resume that PARKED — a question, a timeout — leaves the same silence over an edit it answered with nothing.
     Or a `review_approved_subject` recorded against another developer report than the one
     `developer_report_current` records now — another revision, other words, or a report where the approval saw
     none — or of that very report since edited or removed at its location, which the stage re-reads there every
     tick an approval of a report stands, or of one its `developer_report_handoff` no longer describes, the pair a
     reviewer spawn refuses too (`review_coverage._approval_stands`); the head can be the very one
     the approval, its docs verdict, and its ping were about, and nothing keyed on the commit alone would notice. A
     docs commit a final docs pass published, which `docs_final_provenance` records apart from the approval, is none
     of these readings: the approved report stays about the commit the reviewer was handed and stays the current
     one, and only the report itself moving — edited in place, or a later revision settled — hands it back. Or
     one over evidence its squash carried onto the head whose review subject no longer stands
     (`verification_current.carry_answers`), which the same reading asks and `validating` then invalidates. Or
     one given other requirements than `user_content_hash` holds the issue to now
     (`state.approval_covers_requirements`) — requirements somebody was handed since, a developer resumed on an edit
     or a reply spent on a park, that no reviewer was. A
     location nobody could read holds the whole tick, since every route below would act on an approval nothing could
     vouch for. An approval with no record at all names no subject, and is handed back on this reading whether or
     not a report is recorded — nothing says what it was of — as one whose record names no requirements is by the
     baseline's. So is one beside no `review_approved_evidence` claim read whole, absent or `null`
     (`state.approval_claims_evidence`): it rests on no evidence, whatever evidence is current; whether the evidence a
     whole claim names still proves is the readiness proof's, which holds the ping instead. Each way the issue stands
     on an
     approval earned against requirements or a report that no longer stand. Left here the report is never bound, since
     the hold that binds it is `validating`'s, and the ready ping below could invite a merge on the stale approval. So
     `review_round` resets to 0 and the marker goes down in a write taken
     BEFORE the label moves — the two cannot be one operation, and only this order is recoverable: a label moved
     first and a write then lost would put the issue under a reviewer with the budget the stale approval was earned
     under, while a relabel that does not land leaves both durable on an issue this same step moves on the next
     tick. The marker comes off in a write of its own behind the move; lost, it costs one spurious hand-back — a
     re-review rather than a ping on an approval that is over — and that tick clears it. The label then moves with
     any park standing beside it: `validating` retries a failed push, binds and
     settles what a publication carried — a candidate an adjudication published included — and holds its reviewer
     until the pull request carries the report. This is what a failed drift push, a held candidate, and a process
     that died between the record and the relabel all come back through.
  4. **Fresh PR feedback (including any human CI-fix request) → route to `workflow:fixing`.** Read four sources
     independently: issue thread, PR conversation (shares the IssueComment id space but not its delivery record —
     each is read against its own cursors and merged only afterwards), inline review comments, PR review summaries
     (filtered to non-empty `CHANGES_REQUESTED` / `COMMENTED`). A standing auto-rebase park
     (`_AUTO_REBASE_PARK_REASONS`) stays silent whatever they show, its reply left to the [base
     refresh](labels-and-state.md#base-refresh). Otherwise, if the scan keeps a comment on any of them
     (`feedback._scan_fresh_pr_feedback` owns its filters, the author trust filter among them), flip to
     `workflow:fixing` and, behind the relabel, write `pending_fix_at` + per-namespace `pending_fix_*_max_id` bookmarks
     (and the full `pending_fix_*_ids` batch lists), any standing park cleared, and `user_content_hash` refreshed over
     the title, the body, and the issue thread's comments as the drift check filters them — the PR conversation, the
     inline comments, and the review summaries of the batch never enter it. Left stale, it would let a drift check that
     ran before `fixing` answered the batch, after a human moved the label on, resume the dev on the batch's thread
     comments as an edit. The handler does NOT honor `IN_REVIEW_DEBOUNCE_SECONDS` here or spawn the dev — `fixing` owns
     debouncing, the dev resume, and the DIRECT bounce back to `workflow:validating`. Watermarks are NOT advanced on
     this route so `fixing` can re-discover the triggering comments.

     Ahead of the scan, every watermark the issue carries unset is initialized, and recorded before the scan reads
     past it (`watermarks._initialize_unset_watermarks`). Two current roads leave one unset: a human relabeling the
     issue into `in_review` from a stage that never seeds them, and an approval whose snapshot of the pull request
     or its threads would not answer, which hands the issue on with every watermark as persisted.
     `pr_last_comment_id` gets validating's own approval-handoff walk (`_latest_pr_comment_ids`), so the two writers
     of that field cannot disagree: past the orchestrator's own comments, the issue-thread comments the delivered
     stretch covers, and bare run-grant controls, stopping at the first comment on
     EITHER surface that nothing vouches for, and never above the bound its two reads give (the thread is read
     first, so a reply landing on it before the pull request's read is in neither), and 0 where it crosses nothing —
     a record missing either end of the delivered stretch proves only our own posts. `pr_last_review_comment_id` and
     `pr_last_review_summary_id` are initialized at 0 outright: the orchestrator posts on neither surface and nothing
     unset records a developer reading either, so there is nothing a walk could advance past that is not somebody's
     review — a PR carrying review feedback no
     developer was ever shown routes it to `workflow:fixing` rather than losing it. 0 is persisted rather than left
     unset so the surface reads as initialized; a watermark already set is left as it is, and a thread that will not
     answer holds the tick with nothing written, scanned, or pinged.
  5. **User-content drift → relabel back to `workflow:validating`.** Reached when no fresh PR-side ID surfaced a
     comment but `_detect_user_content_change` still reports a hash change (a title/body edit, or an edit to an
     existing issue-thread comment whose id is already below the watermark). Capture unread PR-conversation comments
     past `pr_last_comment_id` BEFORE posting the notice — the prompt below quotes those its delivery record admits
     (`engine/drift_delivery._delivered_pr_conversation`; an untrusted author's stays on the record as refused), and
     that same record is what lets the watermark carry cross them rather than leaving it stopped under the lowest.
     Before resuming, stage [`in_review_handoff_pending`](labels-and-state.md#pinned-state) alongside the updated
     `user_content_hash`. A crash then leaves either an edit to detect or a pending move to finish, even after an
     `ACK:` or a park without a report. A run that commits and exits nonzero publishes nothing and records
     `developer_report_unreported_work` alongside the debt. Resume
     the locked dev session with `_build_user_content_change_prompt` (quoting issue body + recent comments + the
     admitted PR-conversation comments). The carry over that list is taken TWICE, once before the disposition and
     once after: the disposition writes durably — the report ahead of the size gate, the receipt the push leaves, a
     park's own state — and a process dying past one of those writes with the carry still to come leaves a report
     and a push standing over feedback marked unread, which buys a `fixing` round next time the issue is in review
     for words the prompt already quoted. The early pass crosses what the prompt delivered so the first durable
     write carries it; the late one crosses the notices the disposition posts, which do not exist yet. Both stop at
     the first comment nothing vouches for, so the early pass can only ever cross less.
     All three successful outcomes — a pushed fix, an `ACK: <reason>` no-commit
     reply, and a no-commit reply ending on a report outcome (`"reported"`) — reset `review_round=0` and bounce
     directly back to `workflow:validating` — the reset and the handoff marker persisted before the relabel, for the
     reason step 3 carries, so an `ACK:` whose relabel does not land is still handed back by step 3 next tick.
     The session's report is recorded before the push and bound only after the relabel, so no tick finds a settled
     report beside a label still claiming the stale approval; `validating`
     holds its reviewer until the report is confirmed. A no-commit response without the `ACK:` marker or a report
     outcome parks via `_on_question`, and a push that fails parks here for that tick — step 3 hands it on after, on
     the handoff marker every parked outcome writes: the edit is unanswered, so the approval is stale and only
     `validating` reads the reply as the rest of that resume, ahead of the feedback scan that would otherwise route
     it to `workflow:fixing`. A launch the run circuit refused and a resume the interruption guard takes
     (`is_shutdown_sweep_interrupted` says which) short-circuit via `_ignore_if_never_invoked` and
     `_ignore_if_interrupted` BEFORE `_post_user_content_change_result` and the watermark bump: the disposition is
     withheld, so the drift stays unconsumed for the next process to retry. A mid-run `paused` / `backlog`
     (`_paused_during_agent_run`) short-circuits the same way, right after the interrupted check, the writes a hold
     still permits being [C-10](../contracts.md#c-10-pauses-and-parks)'s. The resume runs on the drift road, frozen over
     the issue thread's half of that reading and the stretch the prompt covered on each surface, so a held return's
     report, where it was captured, can be answered by the
     [recovery](#the-captured-completion-recovery-every-dispatch) through this very disposition. That section says when
     the capture is admitted, held, or retired, and which comments its carry crosses.
  6. **Manual-merge HITL path** (only reached with no owed report, no fresh PR feedback, AND no drift):
     - `pr_is_mergeable` is `None` → try next tick.
     - `False` → park with `unmergeable`; HITL ping mentioning every `HITL_HANDLE`, then carry the issue-side
       watermark over the park comment — unless the pinned comment, read again first, will not read or parse, no longer
       carries the report, verification evidence, or approval records (the review subjects and
       `review_approved_evidence`) or the `docs_final_provenance` completion in hand or points the issue elsewhere
       (`review_comment._records_in_hand`),
       since the request is time for a report to settle, a revision to be recorded, a pointer to move, or a maintainer
       to edit a completion the next readiness proof would trust; nothing is posted or written then, and the next tick
       decides on the records it reads. Its notice and the carry are
       requests of their own, so the park then lands as a guarded commit decided on those same records
       (`merge_gate._PARKING`) rather than as the state in hand written whole: one moved while the notice is posted
       refuses it, the notice the only thing said and the edit left standing. The park is a **bounded** one
       (`bounded=True`): the feedback scan that let the tick reach here ran several GitHub round-trips ago, so a
       reply written since is numbered below this
       notice, and stamping `last_action_comment_id` at the notice id would put that reply below the boundary the park
       waits above, where it could never answer the park. The feedback scan reads the delivered stretch instead of
       that boundary, and the walk carries the stretch only where it already reaches the boundary, so neither a stamp
       nor the walk records the reply as delivered.
     - `True` → check `gh.pr_has_changes_requested(pr, head_sha=head_sha)` (a standing human CHANGES_REQUESTED on the
       current head vetoes the ping). The head is qualified by a `docs_final_provenance` completion read whole whose
       `final_head` is `pr.head.sha` (`completion.qualifies`), by `docs_checked_sha == pr.head.sha` with
       `docs_verdict` set, OR by `gh.pr_is_approved(pr, head_sha=pr.head.sha)` (a human/bot APPROVED review on the
       current head). Each route only qualifies the head: none says it was verified, and every one has to pass [the
       readiness proof](#the-readiness-proof-at-the-ping) before anything is posted — over a recorded completion,
       that completion's own. When the gate passes, post a one-shot
       `:bell:` ping de-duplicated by `ready_ping_sha` — which a fresh approval retires, so a report re-reviewed on an
       unchanged head is pinged again. A ping an earlier tick armed over the head and never recorded is looked for on
       the thread first, and settled where it landed rather than posted again ([the ready-ping publication
       contract](#the-ready-ping-publication-contract)). Any new post — a first attempt, or an armed one the thread
       reads without — waits on the readiness proof (`merge_gate._still_ready`), taken ahead of the arming and once
       more behind the arming and the settlement's preparation, with the pinned comment and then the pull request read
       afresh behind it immediately ahead of the post; and the ping's own writes — the arming ahead of the post and
       the settlement behind it — are guarded commits that land only while the pinned comment still carries the
       report, report-debt, verification evidence, approval, and completion records the proof was read over and
       points the issue at the same pull request. The mergeability, review, report, and evidence requests
       ahead of the ping, and the checkpoints themselves, are time in which a human can edit the report, the issue, or
       the evidence's artifact, a push can move the head, or the pull request can be merged or closed; any of those
       the proof finds, or a reading nobody could take, pings nobody and writes nothing past an arming already
       landed, and the next tick hands the issue back, resumes the developer on the edit, weighs the new head,
       finishes the terminal, or reads it again. A later report or verification revision settles between ticks,
       never inside one: the writer claim excludes a second orchestrator writer, and the next tick's hand-back or
       proof answers it. The ping is NOT a park: `awaiting_human` stays false so subsequent ticks still react to new
       comments / an external merge.
       Unlike park branches, the ready ping does NOT call `_bump_in_review_watermarks`. It posts an issue comment
       like a park does, but it is not a park and owes the thread no "everything below here is read" claim: the ping
       is recorded in `orchestrator_comment_ids`, and carries the hidden orchestrator marker whether or not that
       record lands, so the next tick's filter drops it with no mark having to move.
  7. Every park inside this handler carries `pr_last_comment_id` over the orchestrator's own park comment, so the next
     tick does not see it as fresh PR feedback. The carry is a walk, never a jump to the newest comment: it starts at
     the mark already persisted and advances only through comments it can vouch for — ours by the id ledger or the
     hidden marker, quoted into this tick's own prompt, inside the delivered stretch of the issue thread (issue
     thread only), or a bare `/orchestrator add-agent-runs` — and stops at the first it cannot. Both IssueComment
     surfaces
     share one id space, so a human PR comment written while the tick was deciding is numbered BELOW the notice
     posted after it; a mark carried to the newest comment would take that PR comment with it and no later poll could
     go back for it. If the thread cannot be read again, record the park without advancing the watermark ([park
     watermarks](labels-and-state.md#pinned-state)).
- **Output**: label moved to `done` / `rejected` (terminal), OR `workflow:fixing` (fresh PR feedback), OR
  `workflow:validating` (drift — a pushed fix, an ACK no-commit reply, or a report with no commit — or a stale
  approval: a developer report still owed, or a handoff marker whose relabel did not land; each resets
  `review_round=0`), OR a HITL park (unmergeable, missing pr_number, drift-resume
  failure), OR a HITL ping over evidence the readiness proof found current and passing, or over a final docs pass's
  completion it proved whole (no relabel), OR a no-op tick — a ping the proof withholds or holds among them.

**Recovery follow-up.** Both callers of `_try_recover_validating_transient_park` — the `workflow:validating`
awaiting-human branch and the `workflow:fixing` parked branch — post one short issue comment on a `cleared` / `pushed`
outcome, before the pinned write that clears the park, so the HITL mention that filed the park is not the thread's
last word after the system has healed itself. The wording is chosen by `_recovery_followup_comment(gh, issue, state,
park_reason, outcome)` from the (reason, outcome) pair: the failed push retried, a commit the branch was carrying
unpublished pushed, the branch proving it carries nothing the pull request has not got, or the reviewer being
re-spawned. Both timeout clauses are about the BRANCH rather than about the run, because one outcome covers two
histories — the killed run committed before it died, or it committed nothing and stood on a commit an earlier
interrupted resume left — and only the branch is left to say which. It carries no @mention (closing the loop must not
notify a second time), and it is skipped entirely when pinned state carries no `last_action_comment_id` — nothing then
says a mention was posted (the pickup anchors one on every issue it starts, so only a legacy issue can lack it) — or
when the pair has no wording. The outcomes that healed nothing — `stuck`, `unsettled`, and `held`, the
`_RECOVERY_HOLDS_THE_PARK` set — post nothing at all, so a still-failing retry stays silent poll after poll.

What keeps a second one off a park episode is the thread rather than pinned state. The post and
the write that clears the park are two operations, so a process that dies between them leaves GitHub holding a
comment no local record names — any receipt written beside the clear would die with it. So every follow-up carries
`_RECOVERY_FOLLOWUP_MARKER` (`<!--orchestrator-recovery-followup-->`), and `_episode_already_announced` looks for it
among the comments `comments_after` returns past `last_action_comment_id`, none of them quoting the pinned-state marker,
before wording a new one. That watermark is the park's own mention id where the bounded walk every such park takes
reached that mention — nothing unread sat under it — and there the search is scoped to this episode, an older follow-up
sitting below it. A walk that could not re-read the thread leaves the mark where it was
(`engine/park_watermarks._read_this_far`), so an earlier episode's follow-up can sit above it and this recovery posts
none. Nothing asks who wrote the marker either, so an episode with a forged one among them gets no follow-up.

The late size gate's `late_owner_unreadable` park heals the same way and by the same rules, from its own owner
(`late_owner_settlement.py`) and under its own marker (`<!--orchestrator-late-owner-recovery-->`), so a follow-up
from one mode's episode cannot silence the other's. One thing differs. Its retry hangs off a durable
`late_owner_check_pending` on the generation rather than off the park, since the routes it has to survive skip the
park entirely. Its follow-up is posted *before* the write that clears the park, as theirs is, so the crash
window loses the write instead of the sentence — which the thread-marker check then makes free to repeat. A park
whose own notice GitHub refused (`late_park_notice` still owed) heals silently: it told nobody anything, so there is
no alarming last word to retire and a follow-up would be the first thing the episode said. What that park is and why
its retry re-reads rather than re-running anything is in
[`../workflow/roles.md`](../workflow/roles.md#the-owner-read-a-finished-run-has-to-pass).

The same failure window is why the batch `_AwaitingValidation.build` freezes drops the orchestrator's own comments
— by recorded id AND by `_ORCH_COMMENT_MARKER`, the pair `_rescan_fixing_feedback` already uses. Every
awaiting-human decision helper reads a non-empty batch as "a human replied", and a follow-up whose id-recording write
never landed is still ours; the marker is what says so when the id ledger cannot. The dev resume those decisions fall
through to is handed that same frozen batch rather than reading the thread again, and `consume_comments` settles it
through the batch, which advances the issue watermark alone.

What that settlement waits for is the RUN. `_resume_developer_on_human_reply` records the batch as consumed after
`_resume_dev_with_text` returns, and only for an outcome that counts the input as delivered: a launch the run circuit
refused (`invoked=False`), a shutdown-killed run (`interrupted`), and a live pause consume nothing, while a timeout, an
empty result, and a question park all do. Delivery is not resolution: the park's reason and the question it poses are
written by the disposition behind the resume and are untouched by the settlement, which is
`engine/delivery_settlement.py`'s ordinary pinned ratchet (the report transaction a run may record carries no consumed
watermarks). A batch the authorization or the measurement park reserves is neither resumed on nor consumed. An explicit
`/orchestrator continue` retry keeps its own semantics — it consumes the command and re-issues the orchestrator's
continue prompt — and where its session is missing or retired it is re-grounded off the conversation the SAME freeze
took less the commands it consumes (`_ReplyBatch.retrying`), so a comment written after the classification is neither
quoted nor crossed. A launch the lifetime agent-run circuit refuses keeps the batch unread end to end: its notice is
bounded, the repair of its lost write walks rather than ratchets, and the `/orchestrator add-agent-runs` grant puts back
the park the refusal displaced, so the tick that next reaches the stage, the grant's own where no guard stops it, runs
that resume on the same reply. The REFUSAL that answers a bare continue on a park needing real guidance is handed the
batch its caller classified and consumes that, then walks through its own note with `park_watermarks`, rather than
reading the thread's tip.

Each stage takes that batch ONCE per parked tick and hands it on: `workflow:implementing`'s handler freezes it before
`_handle_parked_continue_command`, whose passthrough hands the same batch to the drift check and the resume, and
`workflow:validating`'s handler builds `_AwaitingValidation` before its drift check. A command or reply landing after
that read is not in the batch; an implementing `retry_cap` park reads the thread for itself. The drift check hashes the
live thread, and sets a change it finds there aside where what the park had already read — the frozen comments at or
below its watermark (`_ReplyBatch.answered`) — still matches the recorded baseline: replies to the park are then the
batch's to deliver rather than an edit that takes the drift road, which would quote those replies inside a
whole-thread excerpt (control commands included) as the body edit they are not, and settle THAT read once its run is
back — the reply crossed under a prompt cut at 4000 characters where the batch it belongs to is deliberately
uncapped so each nonempty reply it may deliver reaches the followup whole. Any other change is
[drift](#user-content-drift-detection), whenever it landed. The batch's delivery record names the
requirements revision it answers — the fingerprint of the frozen read through the last reply it delivers — and the
settlement records it as `user_content_hash`, so a delivered reply never comes back as an edit, on this stage or the one
a handoff reaches. Every classifier on the thread — the parked-continue classifier, the measurement park's
`_answers_the_measurement_park`, the quiet timeout recovery's no-reply gate, and the reservation inside the freeze —
reads the batch a developer would be HANDED, cut by `implementing/parked_replies.py`: `prompt_delivery.human_replies`
less a bare `/orchestrator add-agent-runs`. A park notice lands ABOVE a command written while the agent was out, and a
forged `<!--orchestrator-comment-->` can be pasted over one; counted as somebody's words, either makes the batch look
mixed, and the resume then delivers the bare command to a developer as prose. A grant's command the grant left unread is
cut out the same way on every road. The authorization park reads the last reply the id ledger leaves, less an answered
grant, and the freeze asks it the same; while that park stands its command is in no developer prompt, even where a later
reply demoted it.

`_park_awaiting_human` posts on the issue (not the PR) so the HITL ping appears alongside the rest of orchestrator
state. The PR comment that triggers a route to `workflow:fixing` is the human signal; awaiting-human is reserved for
*unrecoverable* states (unmergeable / missing pr_number).

### The readiness proof at the ping

The `:bell:` ping tells a human the pull request is ready for review and merge, so it is posted only over the
issue's current verification evidence proved whole at the ping itself (`merge_gate._still_ready`), whichever route
qualified the head — the final-docs stamp or a GitHub approval — or, over a final docs pass's recorded completion,
only over that completion proved whole
([C-09](../contracts.md#c-09-reports-review-subjects-and-verification)). A first attempt and a recovered one — an
arming the thread reads without its comment — take the same proof, and take it twice: once ahead of the arming, so
nothing is written over a head that is not ready, and once more behind the arming and the settlement's preparation,
since those checkpoints guard the pinned comment alone and a push, an edit, or a deleted artifact landing while they
are written is nothing they would see. That proof reads the pinned records the tick holds, so behind it the comment
is read afresh, and a hand edit of the approval, the report records, or a completion while the proof reads pings
nobody; and behind that the pull request is read once more, its state and head the last thing asked before the post
([the publication contract](#the-ready-ping-publication-contract)), so a push, merge, or close landing while the
comment is read pings nobody either. A comment already found on the thread is a record of what was said, and is
settled without it.

- **Current**: the proof every reader about to rely on current evidence takes
  (`verification_proof.current_evidence_verdict`), with the issue read afresh. The record is still the latest
  revision this issue has spent, its handoff describes it, and its artifact, re-read on the pull request, is still the
  one that settled. The pull request is open in the configured repository, built from it, on the recorded branch,
  and standing on the head the evidence answers for; the branch is fetched and level with that head, and this host's
  checkout stands there; the tested commit and that head both read as the tested full tree. The verification context
  is the one configured now, the review subject is the applicable recorded one, the settled developer report reads
  intact at its location under a trusted author, and the issue's requirements are the revision the evidence was
  bound to. The head the evidence answers for has to be the head the ping names.
- **Passing**: current is not passing. The artifact, re-read on the pull request the proof read, carries at least one
  command, every one exiting 0, with every configured `VERIFY_COMMANDS` command among them exactly as configured
  (`approved_evidence._artifact_refusal`). An artifact recording that nothing ran is never passing evidence, under an
  empty configuration too, and neither is an issue recording no current evidence at all.
- **Last word**: behind every one of those requests the subject the approval covered is read once more
  (`review_coverage._approval_holds`): the evidence claim the approval records, the report it covers, the
  requirements over the issue read afresh, and the pull request read afresh standing on the head the ping names.
  Behind that, the pull request is read once more by the terminals' own reading
  (`terminal_reading._linked_pull_request`), its state and head together: a merge or close leaves the head where it
  was, so only that state sees one landing during the proof's requests.
- **Completed docs pass**: a pinned comment carrying `docs_final_provenance` at all is held to it, whatever route
  qualified the head (`stages/in_review/completion.py`). The ordinary proof would refuse its head — the current
  evidence answers for another head, or the approval's claim names evidence a run of the docs commit superseded —
  so the final-documentation proof (`final_docs_proof.final_docs_verdict`) is taken in its place, each link apart:
  the approval read whole and the settled report it covers, about the approved commit; the evidence the
  approval's claim names, with its context, its standing, and its artifact; the verification of the head the pass
  completed on — the approval's own evidence retained on the unchanged head, a run of exactly the docs commit
  current and passing as an approval's must, or nothing under a `VERIFY_COMMANDS` still empty — with the pull
  request, branch, checkout, report, and requirements proved at that head; and the lineage from the approved
  commit, through any approval squash, to it. A record that will not read, or names another head than the one the
  ping would, refuses, so a damaged completion or a push past it pings nobody; and a docs stamp on a docs commit
  no completion names reaches only the ordinary proof, which refuses it. The last word is the same, save that the
  evidence the completion rests on — its records, and every artifact re-read once more — is asked in place of the
  approval's own claim (`review_coverage._approval_holds`). The approval, its claim, and its report are left as
  they were; nothing says the reviewer saw the docs commit.
- **Refused**: a refusal the proof demonstrates — a push, a moved branch or tree, another repository or a fork's
  head, a changed configuration, edited requirements, an edited or replaced report, a review subject no longer
  recorded, superseded evidence, a handoff that no longer describes the record, an edited or deleted artifact, or
  evidence that is missing, failed, incomplete, or records that nothing ran — withholds the ping and writes nothing
  of its own: refused ahead of the arming, nothing is written at all; refused behind it, the arming stands for the
  next tick to read and the prepared settlement is written nowhere. The next tick's existing routes answer what they
  own: the stale-approval hand-back a changed report, the drift
  resume an edit, a new head's own review a push. A refusal none of them answers leaves the issue in review with no
  ping until a human acts on it.
- **Held**: a reading nobody could take — the pull request, its thread, the issue, the branch comparison, a tree
  read, or a request or git invocation that raises — and a pull request found merged or closed hold the ping the same
  way, with nothing posted and no write of their own; the next tick asks again, and its terminals answer an ended pull
  request. Neither is ever read as readiness, and neither hands anything back.

### The ready-ping publication contract

The `:bell:` ping step 6 posts (`workflow/stages/in_review/ready_ping.py`) is an effect with bookkeeping behind it,
and the two cannot be one operation: a post GitHub took whose answer was lost names no comment id, the write
recording it can be refused or never confirmed, and a poller can die between them. This is the order that makes each
of those recoverable without telling a human twice
([C-06](../contracts.md#c-06-guarded-writes-and-recoverable-effects)).

- **Owner**: the issue writer claim the in_review tick holds from its first reading to its last write
  ([C-05](../contracts.md#c-05-writer-claims-and-artifact-maintenance)). Each write of the ping is decided over the
  reading taken once the claim was held, or over what the tick's own last confirmed write landed
  (`PinnedState.synced`), and adopts, reconciles, or repairs nothing another orchestrator writer wrote. A record
  that reads otherwise was moved by an external change -- a maintainer's hand edit -- and refuses the write.
- **Order**: arm, prepare, prove, re-read, post, settle. The arming lands `ready_ping_pending` -- the head and a
  receipt minted for this ping -- as a checkpoint of its own, and only a write GitHub confirmed licenses the post. The
  settlement -- `ready_ping_sha` stamped on the head, `ready_ping_pending` dropped, and the comment's id entered in
  `orchestrator_comment_ids` -- is prepared over a fresh reading before the post, with that ledger entry reserved at
  its widest, and landed behind the post. Both are guarded commits (`report_commits.ReportCommit`) decided on the
  report, pull-request, verification evidence, and approval records the readiness proof was read over
  (`review_comment._IN_HAND_RECORDS`), every record a report debt is read from (`report_delivery.REPORT_DEBT`: a
  delivered or pending report, `developer_report_owed`, and the `park_reason` an undeliverable report leaves), which
  the proof reads through the subject guard and a completion's refusal of a report owed, the `docs_final_provenance`
  completion, the `docs_checked_sha` and `docs_verdict` that qualified the head, and the two ping fields themselves:
  a completion a maintainer edits, or a report debt recorded by hand, while the gate decides refuses the arming, and
  nothing is posted over it. Between the preparation and the post
  [the readiness proof](#the-readiness-proof-at-the-ping) is taken once more: refused or unread, nothing is posted,
  the arming stands, and the preparation is written nowhere. Its requests are time for a hand edit of the comment it
  never reads, so behind it the settlement is prepared again over the comment read afresh: a record it is decided on
  that reads otherwise -- a completion cut short while the proof read included -- refuses it the same way. That
  reading is a request too, and the ping names an open pull request's head, so the pull request is read last, its
  state and head together by the terminals' own reading: pushed past the head it refuses, and merged, closed, or
  unread it holds, nothing posted either way. The request asked last is the one window no reading closes: a hand edit
  of the comment landing during that final reading of the pull request is seen only by the settlement, whose guarded
  commit then records nothing over it.
- **Identity**: the comment carries the receipt in `<!--orchestrator-ready-ping:receipt=<receipt>-->`, and only a
  comment this orchestrator authored carries it: a copy anybody pastes is never taken for the ping. A fresh
  approval retires `ready_ping_pending` with `ready_ping_sha` (`review_subjects.record_approved`), so the ping it earns
  on the very head an earlier one named is armed under a new receipt, and the earlier comment -- recorded or not --
  is never taken for it.
- **Recovery**: a tick whose gates in front of the ping pass over the head `ready_ping_pending` names reads the issue
  thread before it takes the readiness proof at the ping. A comment carrying the receipt is that ping, settled with no
  second post; it records what was already said, so it needs no eligibility. A thread nobody could read proves
  neither the post nor its absence and holds the ping, with nothing posted or written. A thread read without it is a
  ping still owed: it is a new post, so it waits on [the readiness proof](#the-readiness-proof-at-the-ping) at the
  ping (`merge_gate._still_ready`) behind gates this tick asked afresh, and again behind its preparation, and only
  then is posted, under the same receipt; evidence that no longer proves leaves the arming standing and posts
  nothing. A post that raises is looked for on the thread at once, and settled where it landed.
- **Supported interruptions**: an arming or preparation refused -- an unreadable, replaced, moved, or full comment --
  or an arming never confirmed posts nothing. A post whose answer was lost, a settlement refused or never confirmed,
  and a poller killed between the post and the settlement each leave one comment on the thread, which the same tick
  or a later one settles. Every stop withholds the tick's state from every whole-state write behind it, and a quiet
  tick over a head already recorded as pinged posts and writes nothing.
- **What it leaves alone**: no watermark moves for the ping -- it is no park, and its ledger entry and hidden
  orchestrator marker keep a later feedback scan, over a ping whose record never landed too, from reading it as a
  human's, so a reply written beside it is still unread feedback. Pause, mergeability, a human's standing
  CHANGES_REQUESTED, and GitHub approval routing gate it exactly as before, none of them standing in for the
  readiness proof, and the orchestrator never merges.

## `_handle_fixing` (label `workflow:fixing`)
- **Trigger**: each tick while label is `workflow:fixing`. Two routes set this label:
  - [`_handle_in_review`](#_handle_in_review-label-in_review) hands off unread feedback from any of its four
    sources, including human CI-fix requests. The batch bookmarks accompany `pending_fix_at`.
  - `_handle_validating` on a `CHANGES_REQUESTED` verdict, flipped BEFORE the dev spawn. This route does NOT set
    `pending_fix_at`; it records `pending_fix_reviewer_comment_id` (the id of the reviewer-feedback PR comment) as its
    lone replay anchor. The dev runs inline and on a pushed fix validating flips the label back itself (clearing the
    anchor). Only the parked outcomes leave the fixing handler to own the awaiting-human cycle.

  The [closed-issue sweep](labels-and-state.md#pollable-issues-and-finalization) also dispatches this handler to
  mark an external merge `done`.
- **Input**: pinned `pr_number`, `branch`, `dev_agent` / `dev_session_id`, `pending_fix_at` + per-namespace bookmarks
  (in_review route only), the three in_review watermarks (left behind so the rescan can re-discover the triggering
  feedback), `IN_REVIEW_DEBOUNCE_SECONDS`.
- **Internal flow**:
  1. PR-state terminals mirror `_handle_in_review` (shared `_drain_review_pr_terminals`). `_handle_fixing` catches its
     own `gh.get_pr` exceptions and hands `pr=None` to the helper, which is a no-op.
  2. Closed issue with no resolvable PR → no-op.
  3. Open issue with no `pr_number` (manual relabel) → park (`missing_pr_number`).
  4. **Everything this issue's report obligation owes**, ahead of the scan below
     (`stages/fixing/report_recovery.py`). The position is the whole point: what a dead tick consumed rides the same
     record, so the scan reads that feedback as unread until the record is finished.

     Three questions, in the order they can be asked. A round whose **hand-back was written and whose relabel never
     landed** is relabelled to `workflow:validating` and nothing more: the hand-back's own write already retired the
     mark, took down the parks a publication answers, and stamped `fixing_round_handed_back`, so the move is all it
     still owes -- and scanned past instead, feedback that landed meanwhile would resume a developer ahead of the
     reviewer that round's report is owed. That comment reads the same after a relabel that DID land and an
     anchorless move back onto this label, so what decides is `review_returned_subject`: a round whose report no
     reviewer has returned over is still owed that review, while one a reviewer read is not, and a deliberate move back
     after the review is answered as usual (`round_marks.py`). `review_subject` would not do, since a launch the run
     budget refused writes it too. A round whose report **SETTLED** while nobody was looking is
     finished and handed back: that settlement closed this route's bookkeeping -- `pending_fix_at`, the bookmarks and
     `review_round` -- while the issue stayed on `workflow:fixing`, so a scan running on past it would answer an
     in_review batch as a validating one. What licenses the hand-back is the `fixing_round_settled` MARK that
     settlement raised and nothing weaker: the settled report and the code-publication receipt both outlive the
     transaction that made them, and a delivery is claimed by one key whoever wrote it, so the record settling there
     can be an implementing candidate's or a drift resume's -- closing THAT route's bookkeeping and raising no mark of
     this stage's. The reviewer-requested round `_handle_validating` runs inline under this label freezes the mark on
     its record too, so the delivery it leaves unbound here when its relabel back to `workflow:validating` never
     lands is handed back by the binding below exactly as one of this stage's own rounds would be. The mark is placed
     through `round_marks.py` before it is acted on and CONSUMED either way, since a mark this stage may not place is
     the mark of a round that is over regardless and only the relabel is withheld.

     A record a crash left **UNBOUND** is answered next. Whether the code went out is RE-PROVED against the checkout
     rather than remembered off the persistent receipt -- a tree provably clean and a head it could name -- while where
     that head stands is the binding's to ask, over a pull request it reads AFRESH (`report_publication.py`), because
     the only one this tick holds was fetched before it began. A binding that settles ends the tick through the
     hand-back above; one whose post did not land relabels nothing, since the transaction is the
     [reconciliation](#the-developer-report-transaction-every-dispatch)'s to finish and the bookmarks it replays from
     have to outlive this tick. A binding whose guarded write did not land over the comment this tick read -- refused
     over a comment another road moved since, or sent and never confirmed -- ends the tick saying and writing nothing,
     since the tick's state is withheld and a notice behind it could never be recorded; the next tick binds afresh, or
     the reconciliation publishes the transaction where the binding landed after all. A settlement whose guarded
     commit or its preparation did not land ends the tick the same silent way: the reconciliation ahead of the next
     handler finds the posted report by its receipt and settles it, or finds nothing owed where the commit landed after
     all, and the mark that settlement raised hands the round back once. A post or re-read that leaves the report owed
     -- its answer lost, the requirements edited under it -- while another road wrote the comment ends it the same way,
     since the comment is asked again behind it and the tick's state is withheld rather than written back over that
     road's evidence, verdict or newer record. A record nobody can READ parks
     under `report_undeliverable` with the record untouched, since the debt is claimed by the key alone and reading it
     as an absence lets the scan through. The two refusals a human answers -- a worktree GONE, and a tree this host
     proved DIRTY -- announce once and RELEASE the record as they park, with the pairs it froze applied in that
     same write: left there, restoring or cleaning the checkout would publish the report and send the issue to review,
     which is the decision the notice exists to put in front of a human. That write is the park's own guarded commit
     (`engine/report_delivery.parks_the_debt`), owning the delivery and the transaction it superseded beside the park
     and decided on every report record this tick read: what another road wrote meanwhile survives, a newer record it
     wrote is never released with the one this tick found -- no notice is posted and nothing is dropped -- and a
     release that did not land, or landed unconfirmed, ends the tick silently. If the required reading fails, the
     next poll retries with the report still held and no notice posted.

     A reviewer's change request handed over to this label (`review_returned_verdict` with `handed`) is answered right
     behind that, still ahead of the scan (`validating/review_resume.finishes_a_handed_request`): its feedback is a
     comment this orchestrator posted, which the scan filters out, so the no-feedback bounce would pay a second reviewer
     for a round already reviewed. It stands down while a park stands, whose own dispatch answers first -- the run
     circuit's `agent_run_limit` over a launch it refused, say -- and holds the tick with nothing written beside a
     captured completion nothing has decided, which may be that very developer's report. A developer launch still owed
     is made once (`validating/review_handoffs.HandedLaunch.owed`), with no relabel: the issue is on this label
     already, and writing it again would emit a `stage_enter` nothing made, and its checkout is restored only once
     the launch is held to its subject, so a moved subject drops the verdict with no checkout restored; one that may
     have started -- a run ledger
     whose record of that launch no reader takes included -- is never made again, save as the fresh developer a
     confirmed stale or overflowed session's drop owes (`agent_run_owed_replacement`,
     `HandedLaunch.may_have_run`), charged and started as a launch of its own. The owed launch resumes its developer
     on the record's feedback as persisted (`validating/feedback_posts.py`). One
     that may have started is held to the subject resolved again, the evidence its request claims, and the branch: a
     commit the pull request has not got -- one its developer may have left, which no report describes, found by the
     one branch reading that drop takes -- retires the verdict only in the `report_undeliverable` park recording the
     report that commit owes, as on `workflow:validating`, nobody launched and nothing published; a move, loose work in
     the checkout,
     or a remote that moved past it (`validating/review_launch_park.has_moved_on`) drops the verdict in a guarded commit
     over the comment read afresh -- only while it still carries that verdict -- and the next tick's bounce holds over
     that work, or hands the pull request back, while a subject or branch nobody could read -- a fetch, a status, or a
     count that did not return -- holds the tick with the verdict kept. That replacement is held the same way, to the
     subject resolved again and the branch read alone, and is launched only where the branch reads clean under a
     standing subject. Anything else parks under
     `agent_execution_failed`
     (`validating/review_launch_park.parks`) in one guarded commit, prepared before its notice as the verdict parks are,
     and held to the subject and the comment's
     report, pull-request, verdict, and evidence records, and to the branch, once more behind its notice, the comment
     read behind the branch so a verdict another road put in place there is kept -- a commit that reached it there
     dropping the verdict for the bounce, a branch that would not read holding it, and a park another road recorded
     there kept as it wrote it -- and to the feedback anchor `/orchestrator continue` replays: one cleared, before the
     notice or behind it, is written back from the record in the park's own commit, and one naming another comment
     holds the launch with no park. A run ledger that reads behind the notice as the launch owed again -- its start
     written away, its charge standing unstarted under the launch's own fingerprint -- lands no park either, and the
     request waits handed for the next tick to launch, honoring that charge. That commit is decided on those records,
     the anchor, the park's flags, and the run ledger as the reading behind the notice spells them, so a move after it
     refuses the park with nothing written or reported, and one that landed and GitHub never confirmed is found
     standing by the next tick, which posts no second notice.
     A cleared anchor an owed launch needs is written back ahead of it in a guarded commit of its own, decided on the
     park's flags too and never made over a reading that shows a park standing, and every write here refused withholds
     the tick's state where `ReportCommit.withholds` says so.
  5. Rescan unread feedback across all four surfaces, each past the reader or readers it answers to, reading the two
     IssueComment-space surfaces through the same per-surface cursors `_handle_in_review` uses — the issue thread
     past `pr_last_comment_id` with everything the delivered stretch covers dropped, the PR conversation past
     `pr_last_comment_id` alone. That is what a manual relabel straight into `workflow:fixing` depends on: no
     handoff seeded a PR-side watermark, so reading the pull request past the issue-thread cursor would hide every PR
     comment numbered below the last reply a developer answered. Orchestrator comments are filtered by
     recorded id AND the hidden `<!--orchestrator-comment-->` body marker, and the pinned record itself is dropped by
     IDENTITY beside them — it carries a marker of its own and nothing writes its id into the ledger, so an issue
     whose cursors sit below it would otherwise quote this stage's own bookkeeping to a developer, which the
     settlement then refuses as the pinned comment and records for nobody. The batch (`_FixingFeedback`) keeps each
     surface as its own list and derives the merged issue-space and prompt orders from them, because the settlement in
     step 10 owes a different reader for each surface.

     The two REVIEW surfaces are read through the delivery owner's own classifier
     (`prompt_delivery.classify_review_trust`) rather than through the trust gate beside it, because that classifier
     classifies them again when their record is built: an item the scan admitted and that build refused is quoted to a
     developer and recorded for nobody — a refused entry is neither delivered nor blocking, so unless a later delivered
     one carries the surface's watermark past it, the next tick hands the identical comment to a second developer. That
     classifier carries no forged-marker rule, and its absence is deliberate: the orchestrator posts no review and no
     inline comment, so a body quoting `<!--orchestrator-comment-->` there is a reviewer quoting it and nothing else. On
     the two IssueComment surfaces, where the orchestrator does post and the id ledger evicts, the marker rule stands.
  6. If `awaiting_human`, first handle the **`/orchestrator continue` operator command** (`_handle_continue_command`).
     It is matched as an EXACT LINE (`^[ \t]*/orchestrator[ \t]+continue[ \t]*$`), so a comment carrying the command
     line AND real guidance still counts as the command; the command is handled on BOTH routes so a session-limit /
     session-failure park (`agent_silent` / `agent_timeout` / `agent_execution_failed`) is never resumed on the bare
     command text. Unfinished command executions are parked `agent_execution_failed` by `_on_question`, and two kinds of
     stop are parked `agent_silent` rather than as a real `park_reason=None` question, because neither is the agent's
     own words: a quota stop (`_is_session_limit`) — a recognized Claude session-, usage-, weekly-, or five-hour-limit
     notice, matched as a prefix of the final message so an answer that merely mentions a limit stays an answer, or the
     account-quota verdict of an Antigravity failure record, which only failure diagnostics settle, so a successful
     answer about a quota stays an answer too — and a transient provider refusal such as `API Error: 529 Overloaded`
     (`agents/provider_failures.py`'s `is_transient_provider_failure`,
     which prefers the terminal result event's `is_error` flag and otherwise requires a non-zero exit beside the prefix,
     so a successful answer that merely quotes the error stays an answer). A quota reset, a provider that came back,
     and a retryable command failure are therefore retried here rather than refused as needing human guidance.
     The helper returns one of three
     actions: **replay** — an eligible session-failure park **with a reconstructable batch** (the in_review route's
     `pending_fix_*` bookmarks, or the validating route's `pending_fix_reviewer_comment_id` anchor): drop the poisoned
     dev session (`_drop_poisoned_dev_session` — so the retry re-grounds a fresh session on the committed branch), clear
     the park, and **replay the preserved feedback batch** (`_reconstruct_pending_fix_batch`) — the validating route's
     anchor quoted as posted — carrying the fresh
     feedback that says something (`_carried_fresh_feedback`) — any guidance posted with or beside the command,
     verbatim — less the bare commands in it (one the batch rebuilds stays): a replay renders both as PR feedback, so
     the command line would read as work to do. The rebuilt issue-thread half is cut from the SCAN's own read of that
     surface rather than a second one, for the reason step 9 takes everything else off it: a bookmarked comment
     edited or deleted in between would reach the developer in the prompt while the requirements fingerprint beside
     it never saw it. Dropping the bare command strands nothing, because what the resume settles is the
     replayed batch JOINED with the whole fresh rescan, each item against the reader of the surface it was posted on —
     so the command is handed to the settlement on the surface it was typed into (step 10 bounds its reach). Resume
     the fresh dev on that batch, skipping the debounce; **refuse** — a content-free continue (every fresh comment is
     a bare command) on a park it cannot retry (an unsafe park needing real human guidance, both `park_reason=None`;
     or an eligible reason with **no reconstructable batch**, e.g. a validating-route park whose reviewer anchor was
     never recorded or has since been deleted): the command comment is handed to the settlement the same way (so where
     the cursor reaches it, no refusal re-fires and a later route reads it as answered) and a note is posted, and
     the issue stays parked; **passthrough** — the command arrived alongside genuine guidance on a park with no
     replayable batch. That one is RESOLVED here rather than left to fall through: the park comes down and the resume
     below is handed the fresh reading minus the bare command itself, skipping the debounce exactly as a replay does.
     The command line is dropped because the prompt renders whatever it is given as pull request feedback to
     implement, and the operator wrote it to the orchestrator; dropping it strands nothing, since the resume settles
     what it was handed joined with the whole fresh rescan. Falling through instead would put the guidance behind
     the stay-parked default below, which refuses an operator's retry as "nothing new" for as long as an owed
     report's own pairs cover the rescan.

     What counts as "nothing new" is the reading the readers cannot give on their own. While a report is OWED they
     are held back until its publication lands, so the batch that report was written over still reads as unread: the
     record's own frozen pairs are what say so, and a rescan with nothing above them clears no park. An accepted
     `/orchestrator continue` is therefore resolved above rather than falling through — the stay-parked default would
     refuse the operator's retry as "nothing new" — and a comment that landed ABOVE those pairs runs as usual.

     Otherwise branch on `park_reason` AND the route discriminator `pending_fix_at`:
     - **Transient reason** (`push_failed` / `agent_timeout` / `reviewer_timeout` / `reviewer_failed` — the
       `_VALIDATING_TRANSIENT_PARK_REASONS` set) **and a park this road may answer** → call
       `_try_recover_validating_transient_park`. The validating route (`pending_fix_at` unset) always is, and so is
       one shape of the in_review route: a `push_failed` park with a report still OWED, where a report this route
       recorded carries the readers and the round on its own record and the default would otherwise hold the issue on a
       park nothing clears. On `cleared` or `pushed`, post the recovery follow-up (see the
       **Recovery follow-up** note above) and clear the park. With no report owed, clear `pending_fix_*` and flip back
       to `workflow:validating`; a round the retry's push spends, if any, rides that push's own write
       (`recovery._publish_recovered_fix`). With one owed, the park's clear goes down with the next write — the
       report's binding, where one lands — and not with the hand-back. No bookmark is cleared here, and no round
       counted where the report's record carries it: behind a retry that answered `pushed` the report is bound to the
       commit the publication receipt then names, where the pull request, read again, stands on it, and its settlement
       and the hand-back behind it write as step 11 says. On `stuck`, fall through to the worktree-drift check
       below. On `unsettled` — the reading of the BRANCH is what withheld the clear, either because nothing could
       place the checkout against its pull request or because a drift park stands over a commit the pull request has
       not got — the tick stops with the park exactly as it was filed and nothing announced: the reroute below may
       not re-read that park as a base advance, since reconciling it can publish the checkout with no report debt
       staged for whatever it carries. On `held` — the publication seam held the candidate the retry was about, which
       ends the recovery tick, and the retry has already written the pinned state that hold left — the tick stops
       outright: no follow-up, no clear, no drift reroute, and no relabel, since among others the seam parked the
       issue, moved it to `workflow:decomposing`, held the handoff behind a push that landed, or held work no report
       describes under the park standing, whose debt the retry's write records.
     - **Any other awaiting-human shape** (transient reason on the in_review route, non-transient reason like a real
       agent question, dirty-worktree park, or silent-crash park) → return silently and keep waiting for a human
       reply. We cannot distinguish "agent has a real question" from "agent reported nothing to change" by inspection
       (both surface through `_on_question` with `park_reason=None`), so auto-routing either would silently bypass the
       HITL contract.

     **Worktree-drift dead-lock breaker** (`_reconcile_parked_fixing`). Reached only from the
     transient-reason branch above — an `unsettled` answer stops in the dispatch instead — so the
     park that arrives is one whose self-recovery could not clear the condition, and whose
     underlying cause may be a base advance that landed mid-park (under a park a stage left, as these are, the
     per-tick base sync starts no rebase — `auto_rebase/eligibility._auto_rebase_retry_decision` — so nobody else brings
     this worktree onto it). On a worktree listing no loose path the breaker routes to `workflow:resolving_conflict` —
     seeding `conflict_round` when absent, clearing the park, posting a PR notice, emitting `conflict_round`
     `action="entered"` (`stage="fixing"`) — in either of two shapes, both handed to the conflict handler, which owns
     rebasing AND publishing a PR branch:
       - **behind `<remote>/<base>`** (a local `rev-list HEAD..<remote>/<base>`) → needs a rebase;
       - **already on base but local HEAD ≠ the live `pr.head.sha`** → only the two SHAs are compared, so an unpushed
         rebase, an unpushed fix, and a moved remote read the same; whether anything is published over that head or the
         divergence parks is `conflicts/divergence.py`'s to decide (see `_handle_resolving_conflict` below).

     The routing decision is cheap — no extra fetch, since `pr` was already fetched this tick. With no drift read (the
     behind count could not be read, or it is zero and the two heads agree or one could not be read), or a loose path
     listed, the park is left intact and the issue keeps
     awaiting a human. An operator who wants to freeze this reconciliation applies `paused`, which hard-skips the
     issue at dispatch so the breaker never runs. The `pending_fix_*` bookmarks and in_review watermarks are left
     untouched so the eventual in_review re-entry still re-discovers the feedback.
  7. If there is nothing this tick may act on — the watermarks already cover the bookmarks, or a report the issue
     OWES has already answered every item the rescan found (its record's frozen pairs again; an explicit
     `/orchestrator continue` still replays) — publish any **stranded fix** first —
     `validating/stranded._stranded_evidence` against the worktree the issue already has on disk, i.e. a commit
     an earlier run left unpushed (a dev run whose outcome the live-pause guard discarded, a run killed before its
     push; a discarded reviewer-requested fix that captured no report, its request still handed, whose commit the
     handed-request recovery's own branch reading finds missing from the pull request, is held before any
     publication, parked ahead of this step by that recovery for the report it owes) — through the same
     [size gate](#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr)
     the shared dev-fix publication passes, through the same shared publication seam
     (`implementing/late_push._publishes`), since a bounce that pushed unmeasured would be the way past a ceiling
     that seam holds its callers to. The gate is named
     BOTH ends that reading placed the branch between: the remote tip as the lease, and the local commit the count
     was taken over as the candidate. That commit is frozen BEFORE the count and re-proved after it, since `HEAD`
     is re-resolved by every command that reads it — and the checkout's cleanliness is re-proved beside it,
     since the fetch and the count are time enough for a tree to pick up loose work without its head moving
     at all. No developer ran on this tick, so nothing in the checkout is
     this route's output — and left unfrozen or unnamed, a commit landing between the count and the gate's own
     proof is what gets measured, pushed and receipted as the stranded work, with nothing here having read it. On a
     successful push adjust `review_round` per the same route discriminator the pushed-fix exit uses (`pending_fix_at`
     read BEFORE the clear: in_review route resets to 0, validating route bumps by 1). Then clear `pending_fix_*` and
     bounce back to `workflow:validating`. While a report is OWED none of that happens: the gate is handed nothing to
     close, the push is still made unless the gate holds it — as it holds every candidate while the pinned comment
     records `developer_report_unreported_work` — since this bounce is the one tick left that republishes such a
     commit, and a recorded report that push is the publication for is BOUND to it, off the receipt this attempt
     wrote. Where that binding settles a
     round of this route's, the write which took it already applied the pairs the record froze and the hand-back goes
     out through the same mark correlation every other settlement-driven relabel does; where it settles some other
     route's record it closes nothing here, and the bounce carries on to spend the round its own push earned. Where
     the branch PROVED it is carrying nothing to publish and the report is still owed, the relabel is held and the
     wait nothing left can end is announced once under `report_undeliverable` rather than kept in silence. That park
     is taken after a failed push and over a checkout not on disk too, but never over a reading that REFUSED, which is
     answered by the retryable hold below it instead, since the
     report is owed a publication and the refusal is the whole reason there is none -- held as a report no road can
     move, the retry never happens and a reading that comes back a poll later ends nothing.
     Nor does it replace a park already standing: a quiet retry of that hold whose push
     fails keeps `stranded_unproved`, and is retried again.

     With no report owed and no frozen pair left uncounted, a worktree that is not on disk and a failed push bounce
     without pushing and without touching the round — the
     commit stays on the branch for a later push to carry. A probe REFUSAL does not bounce: a tree nobody could read,
     a tree holding loose work, a fetch that failed, a divergence git would not count, a remote that moved, and a
     checkout whose own HEAD read as something other than the tip the counts were taken against are
     each a branch that may be carrying the commit this exit is the last tick to publish, and every one of them reads
     identically to an empty branch. So the relabel is held with nothing spent, nothing cleared and no watermark
     moved, and the hold is announced once under `stranded_unproved` with the notice naming which reading refused.
     That park waits on a READING rather than on a person, so step 6's parked dispatch sends every later quiet poll
     straight back to this exit with the flags untouched: the branch is placed again, whatever the reading places is
     published, and the hand-back retires the park in the write that relabels — a refusal that comes back the same
     holds again in silence, and a human reply still takes the ordinary resume road. A report owed over such a
     branch rides that same park and that same retry: the record is untouched, so the poll that publishes the commit
     binds the report to it and hands the round back in one go. No refused reading
     lets the relabel through. A candidate the gate HELD stops
     the bounce outright. Held for the adjudication, the issue is on `workflow:decomposing` by then, and relabeling
     over it would publish the very question the gate just opened. Held over work no report describes, the label and
     `review_round` stay where they were, and the debt stands until a report retires it.
     This exit is the validating route's LAST chance at that commit: the
     reviewer feedback that started the round is orchestrator-authored, so the step-5 rescan filters it out and no
     later tick re-runs the dev on it.
  8. **Quiet window**: compute the newest `created_at` (or `submitted_at` for review summaries); if younger than
     `IN_REVIEW_DEBOUNCE_SECONDS`, return.
  9. **Resume**: build a `_build_pr_comment_followup` prompt over ALL unread surfaces, resume the locked dev via
     `_resume_dev_with_text`, which reads the issue again for a mid-run `paused` / `backlog` as the run returns, and
     fingerprint the requirements that prompt was handed. Everything
     this stage derives from the issue thread comes off the SCAN's one read of it — the batch the prompt quotes, the
     watermarks that batch settles, the fingerprint, and the conversation a retired session's fresh spawn is
     re-grounded on — because a read taken later in the tick is newer: a comment landing in between enters whichever
     answers were taken late and none taken early, which is a comment an agent is shown and no watermark records, or
     one recorded as requirements nobody answered. That one fingerprint is written to `user_content_hash` (so an
     issue-thread comment just fed to the dev doesn't re-fire validating's drift check) and is the revision a report
     this round writes is STAMPED with: read back after the run, the settlement comparing its own fresh read against
     the record would find them equal, publish, and hand the reviewer a head over feedback no session ever saw.

     Three outcomes are ignored entirely BEFORE the ACK
     fast path, the stranded-fix check, and the settlement below, and each returns WITHOUT writing pinned state past
     what the run's own owners landed -- its charge and accounting, a quota-stopped conversation's retirement, a failed
     one's drop, a capture, or the `agent_run_limit` park that sets `awaiting_human` -- so nothing settles and a later
     tick re-discovers the same feedback: an `interrupted` resume a shutdown killed, a launch the run circuit never
     invoked (`guards._ignore_if_never_invoked`), and a mid-run `paused` / `backlog` -- on the validating route a report
     the held run finished on captured beside its accounting, the launch having carried the change request's road
     (`stages/fixing/roads.py`: the route, the fingerprint below, the pairs the batch settles, the round
     settlement, and a digest of `pending_fix_at`, the reviewer anchor, the pull request the issue points at, the
     code-publication receipt, and the settled report and every evidence record the request was reviewed over), and on
     the in_review route the pull request feedback road (`stages/fixing/roads.py`: the `pr_feedback` route,
     the same fingerprint, the pairs the batch settles -- each surface to the newest id quoted on it, the shared cursor
     no further than the bound the scan's reads give -- the reset round with the cleared bookmarks, and a digest
     of `pending_fix_at`, the `pending_fix_*_ids` lists, the pull request, the code-publication receipt, and the pull
     request's three readers), for the
     [captured-completion recovery](#the-captured-completion-recovery-every-dispatch) to finish once the hold comes
     off. An `ACK:`, a question, a timeout, or a failure finishes on no report and is captured on neither route, so a
     held one leaves its batch unsettled, for a later tick to answer afresh. Past them the prompt reached an
     agent, so
     the batch it quoted is delivered and is **settled** right there (`_settle_consumed_feedback`), ahead of every
     disposition below, because the size gate's own durable write and a park's both land inside that disposition and a
     settlement taken afterwards would be lost to a crash in the window a hold's relabel opens. A run that left steps
     unfinished settles nothing, and neither does one that finished on a **report outcome**
     (`report_outcomes._finished_on_a_report`): a
     `REPORT: READY` / `REPORT: VERIFIED` reply owes a publication this tick cannot promise, and feedback recorded as
     answered for a report no reviewer has is the reading that fork refuses. Then the two replies this round may act
     on no half of, held for a human ahead of every road below (`stages/fixing/reporting.py`): a message that reached
     for the report contract and MISSED, and a round that COMMITTED with no report of its own over a debt already
     standing, whose record, if any, describes the branch before it. Either parks as the session limit where an account
     quota stopped the run. The head is read on every finished run for that second one, a
     timed-out one included: a timeout is a way to commit like any other, and the park it earns has a recovery that
     PUSHES what the run left -- read as a run that committed nothing, that work can reach the pull request under a
     report written before it existed, since the road that publishes it reads only the debt the earlier report still
     satisfies. A run nobody heard the end of is held to nothing else here: its own park answers it, and the recovery
     behind that park is what a missing-report park would take away.

     Then the report contract itself — the report of a commit this
     run made is recorded ahead of the size gate, and a run held to it that committed with none parks, an unfinished one
     in this road's own words since the engine exempts it and this road publishes. Every report this round records,
     on either route, is decided on the park the resume answers as the tick read it
     (`stages/fixing/reporting._PARK_FLAGS`), since the write that hands the report on takes that park down: a park
     recorded meanwhile -- a spent run ledger's among them -- refuses the record and stands, rather than coming down
     behind it. Resumed developer runs execute through
     `implementing/developer_run.py`'s bounded coordinator, recovering premature AGY command exits with unfinished
     steps in the existing worktree before inspecting commits or reports; runs that exit with unfinished steps across
     the continuation do not count as valid reports and park under retryable `agent_execution_failed` while
     preserving reviewer context, feedback watermarks, and uncommitted edits until a completed fix is published.
     Then the disposition: a no-commit reply first checks for a **stranded fix**
     (`_stranded_evidence`): when the worktree is clean and HEAD
     is strictly ahead of the fetched remote PR branch (a fix committed by an earlier parked run whose publish was
     blocked — e.g. a dirty-park whose stray files were cleaned up afterwards), the handler publishes it through the
     normal push tail and treats the run as a pushed fix — this outranks the ACK fast path on both routes, so an acked
     stranded fix is published rather than relabeled. **ACK fast path** (in_review route only, a branch PROVED to be
     carrying nothing unpublished, and no
     report outcome, and no report OWED — a debt read off the RECORD rather than off this run, since a round standing
     on a report an earlier tick could not deliver would otherwise present the pull request as needing nothing while
     that report sits on the pinned comment): if the
     dev makes no commit this tick could READ but ends its message with the `ACK: <reason>` marker (the prompt
     instructs it to emit this when
     the comments name no actionable change — a vague "continue" / "ok" — and neither the branch nor its report has to
     change), clear `pending_fix_*`, post the ack as an
     FYI, and relabel straight to **`in_review`** without parking. Every probe refusal stands the fast path down with
     the stranded reading itself, because the ack vouches for the FEEDBACK and this road makes a claim about the
     branch: an unreadable or loose tree, a failed fetch, an unreadable divergence, a remote that moved, and a
     checkout that moved between the ahead/behind count and the read of its own HEAD each leave
     a pull request that may be short of a commit, so the reply falls through to the disposition and parks on the
     question instead of answering it. A run that ended on a report outcome is excluded
     by that same debt reading: the contract step just recorded its report, so the issue owes one from that line
     onwards — a report is a handover the next reviewer has to read, and it takes the publication road below rather
     than re-arming a ready ping on the approval it supersedes. A run that REACHED for the report contract and
     missed — a report block with an `ACK:` line beside it, text after the outcome, a marker that may render as code,
     which `report_outcomes._reached_for_a_report` is the reading for — never reaches this path at all: it is one
     broken contract rather than two answers, so it is held for a human AHEAD of everything here, under the misread
     park. Taken as the acknowledgement instead it would clear the bookmarks and hand the pull request back to
     `in_review` over work whose report nothing carries. Only a reply that never used the contract at all, on an
     issue owing no report, is the ordinary non-actionable `ACK:` that keeps the road it always had.

     Otherwise `stages/fixing/reporting.py` disposes the round: a report with no commit in it is published onto the
     head a FRESH reading proved the pull request to be standing on -- that reading's three HOLDS (a pull request
     this poll could not fetch, a head the
     checkout would not name, a tree status that established nothing) leave everything where it stands rather than
     parking, and a tree this host PROVED dirty ends a reported round -- committed or not -- on the terminal park
     its report owns, with the record released and the batch it delivered applied in that same write; a commit goes
     out through the gate, which is handed NOTHING to close while a report is owed;
     and the report the push is the publication for is bound and settled behind it, with the round, the bookmarks and
     the readers applied by that one write and the relabel held until it lands. Any other unmarked no-commit reply
     falls through to
     `_on_question` and
     parks awaiting human — a no-ACK reply may be a real dev question, and we cannot tell by inspection (a dirty tree,
     failed fetch, or a remote that moved past the local view also falls back to this park rather than pushing blind).
  10. **Delivery settlement** (`_settle_consumed_feedback`, applied in step 9 ahead of the disposition, for the runs it
      names): each reader advances at MOST to the max id consumed on the surface that reader owns, ratcheted forward
      — tighter than a broad bump so a concurrent human comment that landed mid-handler survives to the next tick.
      Issue-thread items settle `last_action_comment_id` and the delivered stretch's upper end
      `delivered_through_comment_id` beside `pr_last_comment_id`, so moving the issue between `workflow:fixing`,
      `workflow:validating` and drift handling does not spawn a second developer merely to deliver a reply this round
      already quoted; PR-conversation items settle `pr_last_comment_id` alone, and the inline-review and
      review-summary items settle only their own watermarks, since nothing that advances the issue-action boundary has
      read the pull request. `pr_last_comment_id` spans two surfaces the rescan reads one after the other, the thread
      first, so it moves no further than the bound those reads give (`thread_delivery.known_through_both`): an issue
      reply landing between them is in neither read while a PR comment numbered above it can be in the batch. Where the
      pull request carries a comment above what the thread's read and the records prove, the thread is read once more
      for that bound alone, so a delivered PR comment is not handed back round after round, and the cursor stays below
      the first reply that read finds, for the next scan to read. That read leaves out comments quoting the pinned-state
      marker, so the cursor can cross such a reply. The pairs are derived through
      `workflow/engine/delivery_settlement.py`, the same producer a durable report transaction's recorded watermarks
      come from, and carry that bound either way. A round that finished on a **report outcome** settles nothing here,
      because the report it owes is a publication this tick cannot promise and feedback recorded as answered for a
      report no reviewer has is the reading that fork refuses: those same pairs are frozen onto the report's own record
      instead — beside the round and the bookmarks — so the readers move in the one write that settles the report, and a
      reporting round whose report could NOT be recorded at all (a report over a tree carrying loose work, one this
      build cannot write down) settles the batch on its park, since nothing else would.
      The `pending_fix_*` bookmarks are NOT touched here:
      an explicit `/orchestrator continue` retry rebuilds its batch from them after these readers have moved past it,
      and what such a retry settles is the batch it REPLAYED joined with the fresh rescan — so the bare
      `/orchestrator continue` the fresh feedback drops is still recorded as answered, on the surface it was
      posted on.
  11. **On a published report**: the write that completes the publication applies the pair the record froze — the
       bookmarks the consumed batch clears, and `review_round` per the route discriminator (in_review route resets to
       0, since the previous approval was for the prior head; validating route bumps by 1, same review cycle) — and
       raises the `fixing_round_settled` mark, the one thing that write cannot do for itself being to move a label.
       The hand-back behind it retires that mark in a write of its own, takes down the park that publication is the
       answer to — `push_failed` or `stranded_unproved`, no other, since an `agent_timeout` park belongs to the round
       that left it and a LATER round can leave one over feedback this report does not answer — and only then flips to
       `workflow:validating`: a tick dying between the two has to leave a round nothing can mistake for one that just
       settled. What such a tick does leave -- the mark down, the round stamped handed back, the label unmoved -- is
       the first thing step 4 asks about on the next poll, which takes the relabel again while no reviewer has
       returned over that round's report. On a round that PUSHED and owes no report, the round and the bookmarks are
       closed by the size gate's own receipt write wherever it makes one, and this exit applies the identical frozen
       pair, so nothing is counted twice. Re-applying is what makes a replayed publication or
       handoff safe. Docs do not run on this exit.
- **Output**: terminal `done` / `rejected`, OR label flipped to `workflow:validating` (a published report, a pushed
  fix owing none, the hand-back a round whose report settled earns -- its own, the recovery's (step 4), or the retry
  that landed a failed push -- the relabel a written hand-back never landed (step 4), OR no-new-feedback bounce),
  OR label flipped to `workflow:resolving_conflict` (a transient park the self-recovery could not clear while the
  worktree is behind base, or level with it on another head than the PR's), OR label flipped to `workflow:decomposing`
  (the size gate held a fix, a stranded-fix bounce, a transient-park recovery push, or a candidate that recovery
  published), OR label flipped to
  `in_review` (in_review route, ACK fast path on this tick only), OR a HITL park (`report_undeliverable` for a record
  nobody can read, a checkout that refuses for good, a reply that missed the report contract, a run that committed
  and reached the report recorder unfinished, a commit with no report over a standing debt, or a report no road left
  on this issue can move; the session limit where a quota stopped such a run; and
  `stranded_unproved` where the bounce could not place the branch against its pull request, which is the one park
  here waiting on a READING rather than on a person), OR a no-op
  (quiet-window wait, missing-PR park already set, or a reading this poll could not take).

## `_handle_resolving_conflict` (label `workflow:resolving_conflict`)
- **Trigger**: each tick while label is `workflow:resolving_conflict` (set by an operator relabel, by
  `_refresh_base_and_worktrees` when the auto rebase actually left conflicted files — a merely-behind-base PR rebase +
  push lands directly on `workflow:validating` — or by `_handle_fixing`'s worktree-drift dead-lock breaker when a
  transient `workflow:fixing` park whose self-recovery returned `"stuck"` is found behind base or on
  another head than the PR's). Also runs on closed-`workflow:resolving_conflict` issues for terminal handling.
- **Input**: pinned `pr_number`, `branch`, `dev_agent` / `dev_session_id`, `conflict_round`. `MAX_CONFLICT_ROUNDS` from
  config.
- **Internal flow**:
  1. If `pr_number` is missing → park.
  2. Read the PR and hand it to the shared `_drain_review_pr_terminals` helper. `resolving_conflict` rebases the PR
     branch onto `<remote>/<base>` — it never merges, so any `merged` state was produced externally. Branch on
     `pr_state`: `merged` → `done` + close + cleanup; `closed` → `rejected` + close + cleanup; `open` → fall
     through.
  3. A manual issue close leaves an open PR available to the operator. Mark the issue `rejected` and keep the
     branch. If the PR closes later, the operator cleans up the branch and worktree because the closed-issue sweep
     skips `rejected`.
  4. **The two dev resumes** — a body edit mid-rebase, and a human reply on a park — are decided *inside* the
     reconciliation below (step 8), not in front of it. Both start an agent whose commit this stage force-pushes, so
     neither may run over a checkout nobody has placed against the remote. On a branch the remote has moved **past**,
     the push drops the commits that moved it and **no lease catches that** — the tip it is pinned to is the tip the
     resume itself read, so git has nothing to refuse. On a branch **ahead** of its remote, the head the round began
     at is a local commit the remote has never seen; leased against it, the resume's own commit is refused by the size
     gate as somebody else's movement, with the edit that prompted it already consumed. So an ahead branch ships its
     recovered commits first (step 8) and the human waits a tick. Every road out of this stage therefore runs behind
     one reading of the branch. What an *ahead* branch costs differs by resume, though, and only the **body edit**
     defers: it leases against the head the round began at, read off this checkout, while the reply's publication
     freezes the pull request's own head before the agent runs — so an unpublished commit under it changes nothing
     and the resolution goes out carrying it. Deferring the reply too would push a commit the reply was never fed to
     as finished work, which is exactly what an `agent_timeout` park over a clean commit leaves. And the edit *falls
     through* to the reply rather than ending the tick, because the drift hash covers the thread as well as the body:
     **every reply moves it**, so on a parked issue a reply arrives looking like an edit, and ending the tick there
     would drop it into the recovered push with the pre-reply commit shipped and the reply neither fed to anybody nor
     consumed. On an ordinary parked conflict, a reply that resumes the existing session while the edit is deferred
     keeps that session's pinned requirements revision, and a fresh session in its place is handed the frozen issue and
     stamped with its revision.
     The one thing that does stop a reply on an ahead branch is a settled round still owed, since the
     recovered push is what pays it and they share the one receipt slot. The body edit is asked first, because it
     changes what
     "resolved" means and the reply may answer a question the edit has already overtaken; a pushed answer hands back
     to `workflow:validating`, and a bare acknowledgement — or a report with no commit — stays here without parking
     so a harmless clarification does not stall the rebase. The body edit's resume is held to the developer report
     contract (see *A body edit's report reaches the pull request with it* below). The reply
     path uses the same `_post_conflict_resolution_result` helper as the fresh path — except over a park that left
     a report owed, which it answers as the rest of the body edit's road — and a bare `/orchestrator
     continue` on it is intercepted like `validating`'s: a session-failure park (`agent_silent` / `agent_timeout` /
     `agent_execution_failed`) retries the dev on the neutral `_CONTINUE_RETRY_PROMPT` instead of the literal command
     -- and a retry that becomes a fresh spawn, as every retry after an account quota retired the conversation does,
     is re-grounded on the thread less the commands it consumed, and an edit to one of them remains detectable as
     drift --
     a park needing a real answer refuses, and on an auto-rebase park, whose retry is the refresh's own, the command is
     handed to the dev as any other reply is
     (`_continue_command_action` / `_refuse_parked_continue`). A park left by a *reading* rather than a question is
     not answered here at all — see the transient-park note below.
  5. Ensure the PR worktree, refresh the refs, and read the divergence (steps 6–8 below). The **cap check** comes
     after all of it, immediately in front of the rebase in step 10 and behind the settlement of a report this issue
     still owes: what `MAX_CONFLICT_ROUNDS` refuses is another *attempt*, and everything step 8 does is work already
     done that this stage still owes an effect for — a round a settlement published, commits an earlier tick never
     pushed, a report a resume saved, a human whose edit or reply is waiting. Refused with the attempts, none of
     those ends the loop; they strand, since nothing else pays a receipt, publishes a stranded commit, settles a
     saved report, or answers a person. Once step 8 is through and `conflict_round >= MAX_CONFLICT_ROUNDS`, park.
     Escape: (a) operator relabels off `workflow:resolving_conflict`, or (b) a new issue comment unparks via the
     resume branch, which step 8 reaches before the cap.
  6. Resolve the issue's branch, whether or not the checkout is still on disk, and work in a checkout still at the
     issue's path only once it is proven the issue's own (`creation._retained_checkout`) — detached mid-rebase of
     exactly that branch included, which is what a `rebase_in_progress` park leaves. A record naming no branch live
     work may use, and any other tree, refuse the tick with every file in place
     ([branch refusal](labels-and-state.md#branch-refusal)). Where none is found there,
     ensure the PR worktree via `_ensure_pr_worktree`. It hands git the short names `<branch>`, `<remote>/<branch>`, and
     `<remote>/<base>`, so the rest of this step holds only where no other ref shares one of them.
     It takes the local branch as it stands. Where the clone has none,
     it restores the branch from `<remote>/<branch>` when THIS tick's fetch of it succeeded and its tracking ref
     resolves, NOT from base, where `_ensure_worktree` would start it without the PR's commits — and never from a
     `<remote>/<branch>` a failed fetch left behind, which resolves perfectly well while naming whatever was last seen.
     Otherwise the remote is asked: `<remote>/<base>` is used only when it says the branch is gone, as it does for a
     merged PR whose branch GitHub deleted, since naming a ref nobody has would fail the `worktree add` on this tick and
     every one after it. That answer does not say whether what the branch carried reached the base, and a base whose own
     fetch failed is used as this clone last saw it. A remote that still
     has the branch, or could not be asked, raises for the next tick to retry.
  7. Refresh `<remote>/<branch>` over `_authed_fetch` so a stale local ref doesn't mis-classify a "remote moved"
     situation as in-sync.
  8. Compare HEAD to the freshly-fetched `<remote>/<branch>`, through the one reading that resolves that ref once
     and counts against the commit it named. A reading that did not happen parks (`unreadable_divergence`) rather
     than answering `(0, 0)`: no rebase runs, no agent is spawned, and nothing is pushed over a branch nothing
     compared.
     - `behind > 0` (worktree diverged) → normally park (`diverged_branch`) since force-pushing could clobber the real
       PR head. **Exception — already-rebased-but-unpushed:** when the worktree is also `ahead > 0` AND already sits
       on top of base (`_already_rebased_onto_base` re-fetches base and checks `HEAD..<remote>/<base>` is empty) AND the
       stale remote head is the one this issue recorded (`_pr_head_orchestrator_produced`:
       `pr.head.sha == docs_checked_sha` — the only recorded head this exception reads, staged by
       `_handle_documenting` before a developer runs, by its success exits, and, under `PR_REF_IN_SUBJECT`, by a
       publishing pass that re-anchors it on the commit it hands the size gate; what counts here is the equality with
       the pull request's own head, not where the key was written), the "behind" commits are taken to be superseded
       pre-rebase ones, so fall through to the `ahead > 0` push and force-publish, leased to that recorded head, instead
       of parking. The equality says the pull request still stands where the record left it, and proves nothing about
       who wrote the commits there. It is all `_pr_head_orchestrator_produced` asks: a PR head pinned
       state records only elsewhere (the code-publication receipt, a settled developer report) does not pass it. If
       either guard fails (not on base, or a head other than `docs_checked_sha`, which might carry a direct push), keep
       the `diverged_branch` park. Two RECORDS license the same force-push without either guard: this stage's own replay
       record (see the `conflict_replay_*` group), and the publication a body edit's resume recorded beside the report
       it returned (`conflict_resume_*`, `conflicts/resume_records.py`) while the issue still owes that report. Each
       is matched on the head it replaced, the commit it produced, and the pull request; where all three name something,
       a remote still standing on that head and a checkout on that commit is a branch whose dropped commits are the
       ones that rewrite replaced. So
       a developer's own rebase, cut short by a crash before its push or parked for the report it left out, is
       published without a final-docs pass having vouched for the head.
     - `ahead > 0` (recovered unpushed commits, or the already-rebased fall-through above) → dirty-tree check, then
       push the recovered work and flip to `workflow:validating` with `review_round=0`, `conflict_round += 1`. The
       push is **pinned to the tip this comparison was taken against**, read from the same `<remote>/<branch>` ref the
       fetch a step earlier put there and carried on the sync record beside the counts. "Ahead and not behind" is a
       claim about that one commit and it is the whole of what licenses the force-push: left unnamed, the gate reads
       the pull request for itself and a foreign push landing in between becomes both the head it freezes and the
       lease — so commits an interrupted tick left would be measured, published over somebody else's work, and handed
       to the reviewer as a resolved round. A lease the divergence guard above returned outranks that tip: the pull
       request head it matched on `docs_checked_sha`, the replay record, or the resume record. Where NEITHER names a
       head the push refuses (`unpinnable_recovery`) rather than letting git take its own reading at push time.
       The commit the recovered push leaves the branch on is read *before* the push and **named** to the gate on
       every road, and a reading that failed parks `unreadable_head`. Naming it is what makes the push and the record
       of it one decision: the gate proves the checkout independently and the worktree is writable in between, so an
       unnamed push publishes whatever landed in that window — under a lease proved against the head the branch used
       to be on — while nothing on this road ever read it. Where the push also leaves the branch **on its base** it
       finishes a round of its own, and the same id is what that round is recorded under, in the audit event and in
       the `conflict_settled_outcome` / `conflict_settled_sha` receipt a size-gate hold leaves behind. That receipt
       goes down in the push's own durable write, so with the id left out a crash before the tail would come back to
       `("recovered_push", "")` — a pair no later tick can prove, on a branch that is in sync by then, so the round a
       push really landed would read as the no-op flip instead. Only what the push *owes* turns on the behind-base
       reading: still behind, or by a count git could not give, it records no round and the rebase behind it owns the
       round. The report debt is not the
       round's, though: a recovered push that landed records the debt of the head it published either way, since the
       rebase behind a still-behind push may end the tick without a tail of its own -- and a still-behind push hands
       the gate that head as `conflict_preamble_sha`, so the debt survives a crash before its own write and a hold the
       adjudication publishes later.
     - `(0, 0)` → fall through.

     Behind the body edit's resume, and ahead of the reply wait, the recovered push, and the cap, a developer report
     a resume saved about the head the pull request carries is settled (`rebase._settles_the_saved_report`,
     through the hold of step 10) over a checkout not ahead of its remote. A report-only result whose binding a
     crash cut short is owed whatever this stage waits on next: behind the cap it would park `conflict_cap` over it,
     and behind a human's park it would wait on a reply nobody was asked for, with the base refresh frozen on its
     records. It waits for an edit, though: once the requirements move past it the reconciliation defers it for
     good, and held in front of the edit it would hold the resume whose report replaces it. That resume leaves it
     where it is until the replacement is recorded over it, so a question or an `ACK:` leaves it to the hold, which
     parks it for the requirements it no longer answers. A report the issue is parked `report_undeliverable` for is
     left to the reply that replaces it, and one whose `conflict_resume_*` record names a commit the pull request
     does not carry is left to the roads that refuse it, so neither turns a standing park into the report's.
  9. Read the **pre-rebase HEAD**, and park `unreadable_head` when nothing could. It is not bookkeeping: it is the
     head both exits of this round lease their force-push against, and the size gate reads "no head" as a caller that
     established none — pinning the push to whatever the pull request is standing on when *it* looks, which is after
     the rebase or after an agent that was out for minutes. A commit somebody else landed in that window would become
     the lease and be force-overwritten by work never proved against it. Refused here nothing is rebased and no dev
     session is resumed, so the checkout is left exactly as it was found. The body-edit resume reads the same head
     for the same reason, and refuses *before* it refreshes `user_content_hash` or marks the drift comments consumed,
     so the edit is still there for the next tick to detect.
  10. Refresh `<remote>/<base>` and run `git rebase <remote>/<base>` under `_git_hardened` (drops global / system
      config, disables hooks / fsmonitor / credential helpers / commit signing / autostash — the agent owns the
      worktree and could otherwise plant a hook to execute attacker code mid-rebase). A developer report this issue
      recorded and has not settled is settled FIRST (`resume_reports._holds_the_rewrite`, through the same hold
      `workflow:validating` takes ahead of its reviewer): a report binds to whatever the code-publication receipt
      names when it settles, so one left for after the rebase would be bound to the head the rebase left and handed
      to a reviewer as that head's account. While it cannot settle nothing is rebased; where it never can, the hold
      parks for a human under `report_undeliverable`. The cap is asked behind it (`rebase._capped`), so a counter
      that has spent every round settles what it owes before it parks. The checkout step 6 proved is proven the
      issue's own again last before the rebase (`creation._proven_checkout`), behind that settlement and the replay
      record's write: a tree switched onto the flat branch in between refuses (`naming.BranchRefused`) with its
      branch unreplayed and nothing posted or relabelled.
  11. **Clean rebase succeeded**: a PROVED clean tree first — a status read that established nothing names no
      paths, exactly as a tree with nothing in it does, so only a reading that happened AND named nothing gets past
      it, a dirty tree parking `dirty_worktree` and an unread one `unreadable_worktree`. Then the post-rebase HEAD,
      proved rather than assumed: one that
      would not resolve parks `unreadable_head` rather than reading as "already up-to-date", which would hand the
      round back with nothing having established whether the rebase left a rewritten commit the PR never received.
      If HEAD did not move (already up-to-date), skip the push and flip to `workflow:validating` (`review_round=0`,
      `conflict_round += 1`). Counting no-ops against the cap surfaces a perpetually-unmergeable-due-to-branch-
      protection PR within `MAX_CONFLICT_ROUNDS` ticks; nothing was rewritten, so it records no report debt and leaves
      a standing one as it is. If HEAD moved, force-with-lease push, record the report debt the rewritten head owes
      (see *A rewrite owes its report* below), and flip to `workflow:validating`. Every flip a counted round makes, and
      the owed one a later tick makes from the claim its count write left, is made only once the checkout is proven the
      issue's own again, immediately before the label (`conflicts/handoff`): one switched onto the flat branch during
      the report-debt or count write refuses (`naming.BranchRefused`) with the label, the receipt, and the claim
      standing for the tick that finds the checkout restored. The no-op flip, which writes its count only behind the
      label, proves the checkout behind the head's read and again behind the round's audit event, immediately before the
      label: one switched during either refuses with nothing counted, and the tick that finds the checkout restored
      counts the round, and reports it, again.
  12. **Conflicted rebase**: build a conflict-resolution prompt via `_build_conflict_resolution_prompt`, resume the dev
      with it, reading the issue again for a mid-run `paused` / `backlog` as the run returns, then run
      `_post_conflict_resolution_result`.
  13. `_post_conflict_resolution_result`: `interrupted` (shutdown sweep killed the run mid-flight) → ignore the
      partial result and return WITHOUT writing pinned state, leaving durable state retryable (this is the one branch
      that does not write; it precedes all others); timeout / unfinished rebase / no commit / dirty / push fail →
      park, a timeout, an unfinished rebase, or a resolution over a tree not proved clean an account quota caused
      parking as the session limit (`agent_silent`, which a bare continue retries) rather than `agent_timeout`,
      `rebase_in_progress`, or the tree's park; success → force-with-lease push, record the report debt the
      resolved head owes, increment `conflict_round`, reset `review_round=0`, flip to `workflow:validating`.
      Fresh-rebase pushes pin the lease to
      the pre-rebase PR head; awaiting-human resume
      pushes pin it to the head the pull request was standing on when the tick fetched it, which is read BEFORE the
      session resumes — the local `before_sha` may be an intermediate SHA on a worktree that is mid-rebase or already
      ahead of its publication, and a head left for the size gate to read after the agent returns is whatever landed
      while it was out, so the force-push would adopt a concurrent update as its own lease. On BOTH
      resume paths (fresh conflict and awaiting-human), a mid-run `paused` / `backlog` returns in the handler BEFORE
      `_post_conflict_resolution_result` runs, so the resolved commit stays on the branch and no push / relabel /
      write happens until the label is removed.
- **Output**: label moved to `workflow:validating` (any pushed resolution OR no-op rebase), OR
  `workflow:decomposing` (a content update the size gate held), OR no label change (drift
  ACK / drift report with no commit / `_on_question` park: rebase still unfinished), OR `done` / `rejected`
  (terminal), OR a HITL park.

The rebase path deliberately rewrites the PR branch to keep history linear after other issue PRs land. Every pushed
rebase resets `review_round`, so the reviewer must re-approve the rewritten head before the in_review ready-ping gate
can fire, and any report debt it leaves holds that reviewer until a report of the rewritten head settles.

### Content updates onto the pull request this stage already has

Every commit this stage publishes joins a pull request the remote already carries, so all four of its changed-head
publications pass the [size gate on a published pull
request](#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr) before anything reaches the remote —
`conflicts/publication._publish_clean_rebase` for a rebase that produced a new head,
`conflicts/outcomes._finalize_conflict_resolution` for a resolution an agent wrote (both the fresh conflict and the
awaiting-human resume behind it), `conflicts/divergence._push_recovered_commits` for commits a crashed tick never
pushed, and the body-edit resume in `conflicts/resume.py` through the shared dev-fix publication. Two of the four also
hand the gate evidence of a rewrite where every end of it reads, built by `conflicts/evidence`: the rebase, and a
recovered push finishing a replay this stage recorded, are history this stage replayed itself, so an adjudicated
change may be recognized in the object that replaced it rather than measured past the same ceiling twice. The other two
name the commit they publish and the head they lease against as those do, and hand in no rewrite evidence.
What the gate counts is what the pull request would **come to** — three-dot from the base the *remote* names to the
candidate — so the ceiling is cumulative and a two-line resolution onto an already-large branch is held exactly as a
large one is. Growing a branch past `MAX_ADDED_LINES` one small conflict round at a time is the outcome that
measurement exists to prevent.

- **The lease stays this stage's.** Each of the four reads a head for itself and pins its force-push to it — the
  pre-rebase head for the fresh rebase and the resolution behind it, the tip the pull request was fetched at for the
  awaiting-human resume, and for the recovered push the pull request head the divergence guard matched or, where it
  named none, the tip the ahead/behind comparison was taken against — and the gate
  *checks* that head against the one it reads rather than substituting for it. Two readings of one fact that disagree
  are a pull request somebody moved mid-tick, and the call refuses instead of freezing a tip the branch would not be
  pushed onto. `DECOMPOSE=off` turns the measurement off and neither the naming nor the lease with it. A push
  of this issue's own already on record as landed is the one difference the gate finishes instead, leased to that head.
- **A round is counted only after a push.** `conflict_round`, the `last_conflict_resolved_at` stamp, and the
  `conflict_round` audit event all live on the pushed-round tail (`_hand_resolved_round_to_validating`), so a held
  candidate and a failed push each leave the counter alone — spending one for a push that never happened brings
  `MAX_CONFLICT_ROUNDS` forward by a round nobody ran. The single exception is the no-op flip, which counts a round
  *because* nothing was published; see below. The count is durable BEFORE the label moves (`conflicts/handoff.py`):
  the tail writes it with `conflict_handed_sha`, the head it hands on, then emits the `conflict_round` event, then
  relabels, then drops that claim in a write of its own. The event follows the write, so a count write that never
  landed has reported nothing and the tick that counts the round again behind the push's receipt emits it once; a
  process ending between the write and the event loses the event rather than duplicating it. Moved first, a write
  lost behind the relabel would leave `workflow:validating` holding the head
  with the round uncounted and the old `review_round` -- and nothing there reads a conflict receipt. Written first, a
  relabel that never landed leaves the claim on `workflow:resolving_conflict`, and the next tick, finding the branch
  in sync and standing on that head, makes the move ahead of every receipt, resume, and rebase without counting
  again; a claim about any other head is dropped, and a head nothing could prove holds the tick with the claim kept
  — read as no claim, the branch would be resolved again, counting the round a second time through the no-op flip or
  parking it at the `MAX_CONFLICT_ROUNDS` that round reached. A drop lost behind a landed relabel leaves the claim on
  `workflow:validating`, whose handler retires it in a write of its own before anything else: the move has been made
  by then. Left standing, it would outlive the review, the approval, and the docs pass, and the next conflict episode
  over that same head would read it as the move still owed and hand the head back to review with nothing rebased.
  The base refresh that routes an issue into a new episode drops it in the same write, for an issue it routes there
  before `workflow:validating` ever ran.
- **A rewrite owes its report.** A clean rebase, a resolution the dev finished one with, and a recovered push each
  leave the pull request on a head no developer report is about -- the conflict prompt asks for none, and nothing on
  the recovery road can say whether the commits it finds ever had one -- so each records
  `developer_report_rewrite_debt` (`conflicts/report_debt.py`) before the hand to `workflow:validating`, whose report
  hold then asks the developer for a fresh report of that head with no human reply. What names the rewrite is the
  code-publication receipt the size gate's write left, and nothing the caller read for itself:
  `implementing_published_sha` has to be the round's head, `implementing_published_pr` the pinned pull request, and
  `implementing_published_lease` -- the head the push was leased against -- becomes `previous_head`. A receipt short of
  any of those proves no rewrite of this stage's and records none, so the reviewer road holds the report it finds to
  the head as it would with no claim. A standing claim goes through `report_rewrite_debt.records_rewrite`: a rewrite of
  the head it names retargets it, so repeated rounds leave one debt naming the latest head, and a claim about a head
  somebody else pushed, or one nobody can read, is left as it stands.
  The debt goes down in a write of its own **ahead of the relabel**, since the label is what hands the head on, and a
  round whose push landed and whose tail a crash cut short -- before that write or before the relabel -- comes back
  through `_finished_settled_round`, which reads the same receipt the push's own write left beside the settled round;
  a debt already naming the head is left unwritten. A crash after the push and before that write of the gate's leaves
  the approval the gate took ahead of the push -- the commit, the head it was leased against, and the route's spends
  in `late_spends` -- and the reconciliation ahead of the next handler republishes that same commit under a lease,
  writing the receipt against the original head with the spends beside it, so the stage behind it records the debt
  the same way. An adjudication's accepted push cut short the same way is finished by the settlement's own retry,
  which finds the pull request already on the accepted commit and writes the receipt that push never got to, against
  the head the verdict was measured over. A proved debt the pinned comment has no room for is neither of the
  refusals above: it parks `unrecorded_report_debt` with nothing counted or relabelled. A later tick that finds the
  branch where the push left it tries the write again, through the settled round, or the preamble head, the push's own
  write left. That comes behind the branch's fetch, a readable divergence, and a handoff still owed its label, any of
  which can end the tick first, and ahead of every resume and rebase; the round is handed on once the debt fits. A
  recovered push that lands still *behind* base records its debt
  at once rather than at a tail, since the rebase behind it may end the tick without one -- a no-op flip, a conflict
  the dev cannot finish, a failed push -- and a rebase that does move the head retargets it. That push finishes no
  round, so no settled receipt brings a later tick back for it; what does is `conflict_preamble_sha`, the head it
  hands the gate as its spend, written in the gate's write that carries the receipt on landing and in the one a
  hold makes ahead of its relabel. `_finished_settled_round` reads it in that same place: once the receipt names that
  head, the debt it proves is recorded where the pull request was just fetched standing on it, and the field is dropped
  unless that debt had no room -- after a crash before the debt's own write, or once an adjudication has published the
  held push.
  A pull request somebody has moved off it owes that head nothing. The no-op flip, a held candidate, and a push that
  failed record nothing, since no head of this stage's reached the pull request; a held one's debt is recorded by
  the settled round, or the preamble head, the tick after its publication reads. A body edit's round
  (`drift_resolved`) records none either: its commit is the developer's own answer to the edit, not a rewrite of the
  head, and the report describing it is the one its resume returned (below).
- **A body edit's report reaches the pull request with it.** The body-edit resume names what it was `handed` —
  `workflow:resolving_conflict` as the route and the requirements revision its frozen record fingerprints — so the
  shared drift disposition holds it to the report contract the review stages' drift resumes are held to
  (`conflicts/resume_reports.py`). A rebase the session ran itself, a change the edit asked for, or both: the report
  it returned is recorded as `developer_report_delivery` before the size gate reads the candidate, and once the push
  lands the round is counted and relabelled through the shared tail, and only then is the report bound to the head
  the code-publication receipt names and settled through the
  [reconciliation](#the-developer-report-transaction-every-dispatch). So the reviewer `workflow:validating` spawns
  next is handed that report, settled for the rewritten head: no `report_undeliverable` park over a report about the
  head the rebase replaced, no human reply, and no developer run to write the report again. A run that commits
  nothing and reports with nothing stranded is `"reported"` — the report goes onto the head the PR stands on, which a
  rebase already published, nothing is pushed, no round is spent, and the issue stays here as on an `ACK:` until
  the next tick's no-op flip or rebase hands it on. A finished run that committed with no usable report, a report no
  record can carry, and a commit an incomplete run left all publish nothing and park under `report_undeliverable`,
  as on the review stages -- save a commit an account quota's stop left, which keeps the same debt under the
  session limit. The reply that answers such a park — or a `push_failed` park behind a recorded report —
  is the rest of the same road rather than a conflict resolution: `_resume_awaiting_human` asks whether the issue
  owes a report before the run, and where it does the reply's run goes through the same disposition and publishes
  the commit the first run left under the report the reply wrote -- unless the run left the rebase mid-flight, which
  parks `rebase_in_progress` as the resolution funnel does, recording no report and pushing nothing, as the body
  edit's own resume does too. A timeout reads ahead of that, as in the funnel: the run parks `agent_timeout`, which
  `/orchestrator continue` retries rather than refusing -- and a run an account quota stopped, mid-rebase or past
  its timeout, parks as the session limit, which the same command retries. The reply's publication is leased against
  the head the pull request stood on before the run, which the divergence guard ahead of the resume admitted, so a
  rebase past that head goes out even where the reply commits nothing more: the shared stranded-commit proof reads
  such a branch as a remote that moved, so a lease its caller names is never asked of that proof
  (`validating/dev_fix._replaced_head`). The body edit's resume names the head it began at the same way. A head
  somebody pushes while either run is out is therefore not adopted as the one this push replaces, even where the
  candidate still descends from it: git rejects the push on that lease, unless the gate refuses it first or
  finds the candidate itself already landed (see
  [the size gate](#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr)). A run that reports
  with the checkout on that leased head — the body edit's or a reply's — writes it as both ends of the
  `conflict_resume_*` record in the write that saves its report, over the record of an earlier candidate. The
  record holds whatever report is unbound to its head, and nothing retires it while one is — not the settlement of
  an older transaction beside a newer report of the same head — so a crash before its binding leaves the
  report to settle on that head, and a checkout that gains a commit meanwhile parks `report_undeliverable` as any
  head the record does not name does, with nothing pushed or bound, for the reply that reports the branch as it
  stands. A crash after the binding and before the post leaves a transaction held to the head it was bound to, and
  a recovered push of a commit gained since would leave it a head it can never settle on, so that push waits for
  the transaction to settle through the review hold's settling half, which parks `report_undeliverable` where the
  checkout has moved off that head. A run that reports over a head nothing could read records nothing at all: no
  record could hold that report to a commit, so the issue parks `report_undeliverable` with the run's work marked
  undescribed, the recovered push refuses to carry out whatever the checkout holds by the next tick, and the reply's
  report is the one published -- save where the run's own capture still holds that report: the road answers on the
  commit the capture names, and a checkout whose status will not read keeps the capture and holds the tick. A
  report written with a tool step still running is no finished run either: it parks
  `agent_execution_failed`, as the question road parks such a run that reports nothing, and nothing is recorded,
  pushed, or published, over the head the run began on or a commit it left. An `ACK:` saves no report and leaves the
  record, and the earlier report parked. The reply's run is
  resumed on the frozen drift prompt, as the edit's own resume was: the issue and its conversation -- the reply among
  it, and a body changed while the branch was ahead -- quoted off one read whose record stamps the report and is
  settled once the run is back, so no later drift check reads the reply or that body as an edit nobody answered.
  That read keeps every reply past the watermark whole, the excerpt bounding only the context ahead of them, and the
  replies are marked read by its settlement rather than ahead of the read: a reply the bound cut would otherwise be
  marked read without ever reaching the developer. A
  rotated or poisoned session's fresh spawn is re-grounded on that same frozen text, so the stamp is what the run was
  given however it was launched. A bare `/orchestrator continue` that retries such a run's session failure — a
  timeout behind the reply, the report still owed — keeps the retry it is on every other park: the commands it
  consumes come out of that one read by id, out of the conversation it quotes, its record, and the re-grounding text
  alike, and `_CONTINUE_RETRY_PROMPT` leads the drift prompt in their place, so the developer is never handed the
  command as the last thing a human said. The bare command never moved the requirements fingerprint, so the stamp is
  the same with it gone. This orchestrator's own notices are no reply: a bounded park cannot carry the
  watermark over a human comment that landed ahead of it, so its notice can stand above the watermark, and the
  reply road drops it by the id ledger rather than resuming a developer nobody asked for. The resolution funnel reads no
  report, so taken down it the commit would go out undescribed and the report would be parked as a question. A reply
  that only acknowledges the edit answers the park without writing the report, so the debt stands with the flags
  down: the recovered push then refuses the commit it would carry out undescribed and parks `report_undeliverable`
  again, so nothing reaches the pull request, and no round is counted, until a usable report exists.
  A park that owes no report — a question, a timeout —
  keeps the resolution road and writes no `requirements_drift_open`, since nothing on this stage reads that claim.
  Both runs -- the body edit's resume and the reply over a report-owed park -- are launched on the drift road, frozen
  as starting on the head their publication is leased against, so a return a live hold kept from this disposition can be
  captured with its report and finished by the
  [recovery](#the-captured-completion-recovery-every-dispatch) through this same road on that exact lease: admitted
  only while the pull request still stands there or on the commit reported on, a push meanwhile retiring it, a round
  it pushed counted once on the way to `workflow:validating`, and a rebase left mid-flight parking as the funnel
  parks it, its capture withdrawn first. The ordinary resolution freezes no road, so nothing of it is replayed.
  The crash windows between the record and the settlement are recovered as follows. Past the record and before the
  push, the commit is ahead of the remote or, rebased, diverged from it, and the recorded report is durable beside
  the settled baseline and the `conflict_resume_*` publication: the next tick's recovered push publishes it -- over
  a divergence, under the lease that record licenses, and never a head other than the commit it names: a checkout
  that moved on, or was put back on the head the push would have replaced, parks `report_undeliverable` with nothing
  pushed or bound and the record kept, for the reply that reports the branch as it stands -- and records the
  rewrite's report debt under the
  `recovered_push` outcome, and `workflow:validating`'s report hold binds the saved report to that head and settles
  it, which pays the debt, before any reviewer runs. Where the base moved again in the meantime the recovered push
  lands still behind it, and the rebase behind that push waits for the saved report to settle about the recovered
  commit (step 10): the head the rebase or the resolution behind it leaves is then owed a fresh report, which
  `workflow:validating` asks the developer for with nobody involved. Past the count and before the binding, the issue
  is on `workflow:validating` with the report recorded and unbound, and the per-tick base refresh runs ahead of the
  hold that binds it: the refresh leaves the branch where it is while `developer_report_delivery` or
  `developer_report_pending` stands, so the hold binds the report to the head it describes, and the refresh rebases
  on a later tick, leaving that head's own debt for `workflow:validating` to refresh. Where the relabel itself was
  lost, the round is counted and the issue is still here with the report unbound: the counting tail leaves the
  `conflict_resume_*` record standing while that report is unbound, so a commit the checkout gains meanwhile is
  refused as any head the record does not name is — `report_undeliverable`, nothing pushed, bound, or counted
  again — rather than recovered and handed the report. Past the push, the gate's own
  write left the
  `drift_resolved`
  settled round: the next tick finishes it through `_finished_settled_round`, and the hold, or the transaction's own
  reconciliation where the binding had landed, settles the report off its receipt. Past the count, see *A round is
  counted only after a push* above. In none of these does a later tick post the report twice, launch another
  developer, charge another run, or count the round again; a window the gate's own pre-push approval covers is the
  publication reconciliation's, ahead of the handler.
- **A hold ends the tick here.** The commit stays on the branch, the issue is on `workflow:decomposing`, and neither
  the hand back to `workflow:validating` nor the rebase behind a held recovered push is this tick's to make. What the
  round would have been is written inside the gate's own durable write, ahead of the relabel, as
  `conflict_settled_outcome` / `conflict_settled_sha` — `base_rebased_clean`, `agent_resolved`, `recovered_push`, or
  `drift_resolved`, with the head it produced. The resumed tick cannot re-derive either: an authorized settlement
  publishes the accepted commit, so the branch the label comes back to already carries its base, which is the no-op
  flip's own reading. A recovered push that leaves the branch still *behind* base records no round — it is the
  preamble to a rebase that owns the round — only the head it would publish, as
  `conflict_preamble_sha`, for the report debt that head is owed once the adjudication publishes it.
- **One receipt slot, so one outstanding round.** `conflict_settled_outcome` / `conflict_settled_sha` is a single
  pair, and every content update that can be held writes into it — so a tick that starts a *new* resume while a
  receipt is still standing would record its own outcome over the round a settlement already published, and the
  earlier one would never be counted. Ordering is what keeps them apart, all of it inside
  `_reconciled_before_the_rebase`: `_finished_settled_round` is asked before either dev resume, and a checkout that is
  *ahead* of its remote — the one shape where the receipt cannot be paid on the spot — defers both resumes to the
  recovered push below, which pays it. Either way the edit or the reply is left unconsumed for a tick that can act on
  it. Nothing is lost by waiting: a standing receipt says this stage's last resolution is already on the pull request,
  so there is no in-flight resolution for the dev to reconsider. A receipt that cannot name both ends is no receipt —
  `_settled_round_owed` declines it, and the ordinary road clears it by reaching a tail of its own.
- **The cap guards the rebase, and nothing above it.** `MAX_CONFLICT_ROUNDS` refuses another *attempt* — the rebase and
  the dev run behind it — so it is asked once the reconciliation is done, inside `_rebase_and_dispose` behind the
  settlement of a saved report and immediately in front of the rebase. Everything the reconciliation does is work
  already done that this stage still owes an effect for, and refusing those does not end the loop, it strands them:
  nothing else pays a receipt, publishes a commit an earlier tick made, settles a saved report, or answers a person. A
  body edit on a spent counter is still resolved, so a hold there records a receipt at the ceiling; and where that
  receipt sits on an *ahead* branch, the recovered push is the only road that pays it. Counting it takes
  `conflict_round` one past the ceiling, which is correct: the round was spent on a push that really landed, and the cap
  fires on the next attempt. Whichever tail finally pays a round also clears the park it ran under, so
  `workflow:validating` is never handed an issue that reads as waiting on somebody.
- **A tree nobody read is not a clean one.** A `git status` that established nothing names no paths, and so does a
  tree with nothing in it — so every probe reporting the paths alone answers the same for both, and taken as clean a
  checkout carrying uncommitted edits is published as a commit that silently omits them. The size gate proves the
  tree for itself, but only as part of freezing an entry, which an install running `DECOMPOSE=off` never does: there
  the push goes out and a proof taken afterwards can park without taking the remote update back. So this stage takes
  the reading itself, ahead of the effect, on both roads that end in a publication from the checkout — the recovered
  push requires a *provably clean* tree, and either dev resume requires one that at least **read**. A merely dirty
  tree is not this: that is the park a reply exists to unstick, and the dev is resumed over it to clean it up.
- **A park is not always a person.** The refusals this stage takes over a reading that *did not happen* —
  `fetch_failed`, `unreadable_divergence`, `unreadable_head`, `unreadable_worktree`, `unpinnable_recovery` — and over
  a write that did not, `unrecorded_report_debt`, name nothing a reply could answer: what clears them is the same
  reading or write taken again. Their reason is recorded durably as `park_reason`, and a tick that finds one standing
  carries on with its ordinary work rather than consuming itself as an awaiting-human resume — which is what would
  otherwise leave a repaired checkout parked for good, with the thing the notice asked for already done. Since polls may
  meet the refusal again, each is announced **once** — both fetches included, the base ref's as much as the pull request
  branch's — and "once" means once per *reason*: an issue already parked for an agent question that then becomes
  externally diverged is told about the divergence, since that is new and it is what now blocks the reply it was waiting
  to give.
  Diverged is not transient, though, and a transient refusal taken over a park somebody **owes an answer to** leaves no
  notice or reason: the standing one is what the next tick reads, so a fetch that failed for one poll while an
  agent's question waited would otherwise hand the tick behind it a branch that reads as nobody waiting, and it would
  rebase, push, count the round, and hand `workflow:validating` work the human was asked about — with the reply
  swallowed too, since re-parking ratchets the consumed-comment watermark past everything on the thread.
  `_park_conflict` and the awaiting-human resume ask one predicate for "is this park a person's", so the two
  cannot drift apart.
- **What it refuses is a handoff, not a round.** The settlement is asked over a branch **in sync** with its remote and
  standing on the head the receipt names. Behind the remote it declines and the divergence guard behind it parks
  `diverged_branch` — and there the round is not what fails. A remote standing on a *descendant* of the settled commit
  still carries it, so the round did land; what cannot be handed on is this **checkout**. The tail hands
  `workflow:validating` the worktree as it stands, and `_ensure_worktree` behind the reviewer *reuses* a checkout
  rather than fast-forwarding it to the tip — so waving it through counts the round correctly and then shows a human
  a verdict taken over the commit the pull request has already moved past. The receipt keeps standing instead, the
  park asks for the branch to be reconciled, and the same reading settles the round on the tick after that. Ahead of
  the remote it declines too, and there the recovered-commit push carries the commit back through the gate.
- **`single` and `split` settle through the shared protocols, and they do not settle alike.** Nothing about the
  adjudication is this stage's: the hold, the verdict, and what each earns belong to `workflow:decomposing`. A
  **`single`** parks there for a human's decision, and an authorized settlement publishes the accepted
  commit and settles at the stage the record names, which puts
  `workflow:resolving_conflict` back — and `_finished_settled_round` is the whole of what this stage then does with
  the answer. Asked before the rebase, over a branch in sync with its remote AND standing on the head the receipt
  names, it runs the tail its own tick never reached and drops the receipt. Ahead of the remote the receipt stands
  and the recovered-commit push carries the commit back through the gate, which is the one road that measures it
  again. A **`split`** never comes back here: it snapshots the candidate on an immutable ref, supersedes and closes
  the pull request the conflict round was being fought over, and retires the generation in the write that hands the
  parent to `workflow:umbrella` with its children released — so the receipt is left standing on an issue this stage
  will not run again, and the round it names is one no `conflict_round` ever counts.
- **A reading nobody could take parks, and the retry costs no agent.** A failed count leaves the pair frozen with its
  publication group and no number on it; the reconciliation ahead of the next handler
  (`implementing/late_reconcile._reconciles_published_work`) re-measures *that recorded pair* — asked for by id, not
  re-derived from a branch the base refresh has moved under — and publishes, routes, or parks it without rebasing and
  without resuming the developer who already finished. A publication that MOVED under a live record (somebody pushed
  to the pull request, or the issue was repointed at another one) is refused with the record left exactly as it
  stands, since re-entering it would stamp this tick's reading over the evidence the count was actually taken on.
- **Neither no-publish exit enters the gate.** A rebase that left HEAD where it found it has nothing to push, so
  nothing is read, frozen, or counted — and it still bumps `conflict_round`, which is what surfaces a pull request
  blocked by branch protection rather than by content within `MAX_CONFLICT_ROUNDS` ticks. A body edit the dev answers
  with `ACK:` and no commit is the same: no measurement, no round, and no park.
