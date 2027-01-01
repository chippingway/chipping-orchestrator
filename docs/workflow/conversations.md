# Conversation stages and prompt contracts

`question` and `discussion` are the two operator-applied workflow labels: nothing routes an issue into either, and
neither has an agent role of its own — both reuse the decomposer's configured backend, because a question is the
decomposer answering without implementing and a discussion is the decomposer reasoning about a design before anything
is decomposed. Each conversation pins its own agent + session keys, so its backend, args, and session id are locked
independently of any other conversation on the same issue (see
[`roles.md#session-lifecycles`](roles.md#session-lifecycles) and
[`command-specs.md#in-flight-session-lock`](command-specs.md#in-flight-session-lock)).

Label transitions, park reasons, the checks a round's branch is read by, publication and crash recovery, and terminal
cleanup are the state machine's — [`_handle_question`][question-handler] and
[`_handle_discussion`][discussion-handler]. What follows is what each prompt
grants and forbids, where the agent is invoked, and how its session is continued.

## Question stage

`_handle_question` runs the configured `DECOMPOSE_AGENT` backend in the issue's per-issue worktree with a read-only
prompt that forbids modifying, committing, or pushing files. The agent's answer (or its own clarifying follow-up
question) is posted as a comment pinging `HITL_HANDLE`; no PR is ever opened and no branch is ever pushed. Subsequent
human replies resume the locked session (`_build_question_followup_prompt`), and a multi-turn Q&A keeps the same backend
and args. Where no session id was recorded, or a reply is too long to quote, the agent gets the full prompt instead, as
steps 2 and 3 of [`_handle_question`][question-handler] describe.

Violating that contract — commits, a dirty tree, a run that timed out — ends the round awaiting a human with the
worktree kept for inspection rather than torn down. Closing the issue is the terminal signal. The park reason each
outcome writes, and the guard a relabel to `workflow:implementing` has to pass, are in
[`../state-machine/conversation-stages.md#_handle_question-label-question`][question-handler].

## Discussion stage

`_handle_discussion` runs the decomposer once per round in the issue's per-issue worktree (`issue-N`, on the issue's
own branch) with a prompt that tells it to research the repository itself, explore the design as a tree rather than a
single answer, raise architecture decisions, unconventional alternatives, and worthwhile research rather than
implementation trivia, and close with a NUMBERED list of the questions answerable right now — each with the agent's
own recommended answer — so a human can agree or overrule by number. Nothing is written, and nothing is implemented,
until a human states on the thread that they and the agent understand the design the same way.

Where the two stages part is what a round may leave behind. `question` is read-only for its whole life — a commit or a
dirty tree is a violation — it opens no PR, and it tears its worktree down on every safe exit. A discussion is
read-only only up to the confirmation: after it the agent may commit exactly one file, the orchestrator publishes that
file as a pull request, and the `issue-N` checkout is preserved on every round exit instead, since the conversation
keeps running on it. The verdict the humans leave on that pull request is what ends the issue.

Answering by number resumes the pinned session for another round. Only issue comments past the consumed
`last_action_comment_id` that are neither from an untrusted author nor the orchestrator's own count as an answer, so
an empty or all-untrusted batch is a no-op that writes nothing and leaves the reply for the tick after the allowlist
changes. The resume quotes those replies to the live session (`_build_discussion_followup_prompt`) and asks for the
tree redrawn around what they settled and the frontier recomputed. A round with no `discussion_session_id` to resume
gets the full prompt instead, since it reaches a fresh agent that would otherwise arrive with no design to fold an
answer into; that rebuilt context keeps the orchestrator's own posted analyses even when `ALLOWED_ISSUE_AUTHORS` does
not list the bot's account, so the fresh agent reads the human's answers together with the numbered questions they
answer.

`discussion_agent` is written before the spawn, so the conversation's identity survives a CLI that hands back nothing
and a replayed round stays on the backend that opened it rather than on whatever `DECOMPOSE_AGENT` says now; the run
itself is recorded under `agent_role="decomposer"` with `stage="discussion"`. The `issue-N` worktree is reused rather
than rebuilt across the whole conversation, once each round proves it a worktree of the clone on the issue's own branch
(and the plan's publication proves it again before its push, behind the plan pull request's lookup, and before it
adopts a pull request already carrying the plan;
[branch refusal](../state-machine/labels-and-state.md#branch-refusal)), the clean response is posted as a comment
pinging `HITL_HANDLE`, and the
issue then waits for a human — a round on the thread is the humans' turn, and costs one comment read per tick until
somebody answers. No developer or reviewer is ever spawned by this stage.

### The plan file the confirmation earns

Both prompts also carry the one write the confirmation unlocks: `plans/issue-<number>.md`, holding the resolved
decisions, the evidence and research behind them, the alternatives and why they lost, the risks, and the
implementation plan — committed alone, with no push and no PR of the agent's own. The path is spelled by the stage's
own key owner and handed to the prompt builders, so what the agent is told and what the check looks for cannot drift.

Publishing it is the orchestrator's job, not the agent's, and it is not taken on trust: no orchestrator can verify
that a human agreed to anything, so a round that moved HEAD has its branch read and has to prove that what it commits
is the plan file and nothing else before the stage pushes it and opens the pull request. Which probes read that
branch, what each failure parks as, and how a tick that died mid-publication recovers are in
[`../state-machine/conversation-stages.md#_handle_discussion-label-discussion`][discussion-handler].

The plan is an artifact, not a specification anything downstream reads. Nothing in the workflow parses it: the relabel
to `workflow:implementing` spawns the developer with the ordinary `_build_implement_prompt` built from the issue body
and the trusted thread, on the branch the plan PR is open against, and the final-docs pass that follows is told not to
inspect or modify the `plans/` tree at all. So the plan file rides along on the branch and lands with the
implementation as the human-readable record of what was agreed — the issue is still what the developer is briefed from
and judged against.

## Tracked-repository awareness in working-agent prompts

When the orchestrator drives more than one repo (`REPOS`) and `EXPOSE_TRACKED_REPOS` is on (the default), the
reasoning-prompt builders prepend a compact, read-only awareness block naming the *other* repos this process tracks.
It lets an agent implementing an issue in one repo know that a sibling repo is also monitored and where its source is
checked out locally. The block is built once, as the close of the issue-context preamble
`_issue_context(spec, issue, comments_text, specs)` in `workflow/engine/prompt_context.py`, from
`config.default_repo_specs()` — no GitHub round-trip, no pinned state, no new config surface. The same preamble
carries the issue body and the conversation above it, with the shared `(no body)` and `(no prior comments)`
placeholders from `prompt_notes.py` when either is empty.

Shape of the block:

- One line per *other* repo (`- owner/name — source at <target_root> (base <base>)`), excluding the current repo, below
  a framing paragraph that ends on `Your task is on owner/name.` The list is capped at 20 entries with an `… and N more`
  overflow line so a host driving dozens of repos cannot blow the prompt.
- Only the durable `target_root` checkout is exposed — never the ephemeral per-issue `issue-N` worktrees. No tokens,
  no remote URLs — see [`../security.md`](../security.md#cross-repo-awareness-disclosure-expose_tracked_repos) for the
  full disclosure analysis.
- The framing is deliberately **stage-neutral**: it says only that the sibling checkouts are read-only references and
  explicitly defers the question of whether the agent may write in its *own* working directory to the surrounding
  stage prompt. So the same block is safe in the write-granting prompts (implementer / documentation), in the
  read-only ones (reviewer / decomposer / question), and in the discussion prompts, whose single write a human's
  confirmation unlocks — none of them widens what the surrounding prompt granted.

Delivery builders live in `workflow/engine/prompts.py`, the reviewer's in `workflow/engine/review_prompts.py`,
question/discussion, PR-follow-up, and human-reply resume builders in `workflow/engine/conversation_prompts.py`,
the decomposition builder in `workflow/engine/decomposition_prompts.py`, and the late adjudication's in
`workflow/stages/decomposition/late_prompt.py`. Their use of the awareness block is:

- **Embedded**, through the preamble, in `_build_implement_prompt`, `_build_documentation_prompt`,
  `_build_review_prompt`, `_build_decompose_prompt`, `_build_late_decompose_prompt`, `_build_question_prompt`,
  `_build_discussion_prompt`, and `_build_fresh_respawn_preamble`. The implement prompt and the fresh-respawn preamble
  fill the preamble's one inserted slot, between the body and the conversation, with a split parent's recorded
  rationale. The fresh-respawn preamble matters because a transcript-less respawn (proactive
  `DEV_SESSION_MAX_RESUMES` rotation, the consecutive-silent-park fallback, poisoned-session recovery, or an operator
  `/orchestrator continue` command that drops a session-failure park's poisoned dev session before replaying the
  preserved PR-feedback batch) never saw the original spawn's block, so the re-grounding text must re-feed it
  alongside the issue body and conversation.
- **Omitted** from the bare resume / followup builders (`_build_fix_prompt`, `_build_conflict_resolution_prompt`,
  `_build_pr_comment_followup`, `_build_human_reply_followup`, `_build_question_followup_prompt`,
  `_build_discussion_followup_prompt`): those text
  payloads resume a live session that already received the block at spawn time, so repeating it would only burn
  tokens.

The default single-repo deployment (or any host with `EXPOSE_TRACKED_REPOS=off`) gets no block: the preamble ends on
the conversation — **zero added prompt tokens and zero behavior change**. See
[`../configuration.md#agent-roles`](../configuration.md#agent-roles) for the env var.

## What a prompt's conversation excerpt records

Every prompt above quotes the issue thread through the trust filter in `workflow/engine/prompt_context.py`. A prompt
that quotes the WHOLE thread is bounded to the last 4000 characters; the one that quotes a slice of it is not — the
human-reply followup carries exactly the replies past a park's watermark, and `resume_batch._UNBOUNDED_EXCERPT` keeps
that batch uncapped so each nonempty reply it may deliver reaches the followup whole — as does the initial decomposer's
(`decomposition/replies.py`), whose followup and fresh-spawn conversation both quote the replies past the boundary
whole. Two readers render the bounded text and they differ in one thing — whether anything is going to be recorded
about it:

- `_recent_comments_text` reads the thread for a decomposition that has yet to freeze its thread. Discussion and
  the full question prompt render their own thread read with `_thread_text`, since each moves its watermark off
  that same read. A fresh documentation pass uses the conversation from its captured `IssueRequirements`.
  A parked decomposition's tick, and one spending an attempt a `retry_cap` continuation bought, quotes its own frozen
  read instead (`DecomposerReplies.conversation`, built on `_thread_delivery`): the part the park had read under the
  same bound, the replies past it whole, and the record its run settles.
- `_delivered_thread` takes the read itself and hands back an `IssuePromptDelivery` snapshot: the same text, plus the
  record of which comments it is made of, which ones the bound left out, and the requirements revision that read
  fingerprints to. The implementing fresh spawn, every requirements-drift resume and the validating reviewer round
  build their prompts from it. The drift resumes always settle it afterwards; the fresh spawn settles it only where
  a pre-session edit was handed to that spawn to answer, since an ordinary spawn's thread is the pickup's to have
  recorded and nothing on that tick is owed an answer; and the reviewer round settles it only where a reply bought
  the round — a park's retry or an operator's grant — since an ordinary round reads the thread like any other
  reader and answers nobody.

The developer prompt carries its requirements fingerprint from construction through the agent's return. The
issue number, title, body, comment text, and author metadata are captured before rendering. Editing a comment
during the run therefore leaves both the prompt and its fingerprint at the revision the developer saw.
A bare retry of an existing session inherits its requirements. A replacement session gets its own prompt and
fingerprint, using the stage's selected batch when it has one. Otherwise it uses the issue fetched by the
failed attempt's pause check, then reads the comments.
The old session pin is cleared durably before the replacement is prepared. If the requirements cannot be
read, the parked input is still pending, and a later tick can start fresh. For a handed change request, clearing the
failed session also records that its reviewer feedback still needs a fresh developer. A later tick resolves the
review subject and then reads the branch, a moved subject included. A reading that did not return holds the request.
One that proves a commit the pull request has not got retires the request in the same write that parks it as
`report_undeliverable` and records the report that commit owes. Loose work in the checkout, a remote that moved past
it, or a moved subject drops the request, as for a developer that may have run. Only a branch proved clean under a
standing subject gets the fresh developer. The coordinator checks the
poll's close latch again after preparing the replacement, before charging or launching it. A command continuation in the
same conversation keeps that conversation's fingerprint.

The residual scope a split left its parent is read from neither. The first implementation spawn and the
fresh-respawn preamble quote it off the issue's pinned `split_rationale` in a section of their own, ahead of the
bounded text, so it reaches the developer however far back the split summary sits and records nothing about the
thread (see [a split parent's own pass](roles.md#session-lifecycles)).

One prompt reads a second surface below the first. The `in_review` drift resume quotes the pull request's unread
conversation under its own heading beneath the bounded thread, and `drift_delivery._pr_drift_resume_prompt` freezes the
two into ONE record through `_delivered_pr_conversation`, the second half uncapped and an outsider's comment kept as a
refused entry ([user-content drift detection](../state-machine/delivery-stages.md#user-content-drift-detection)).

What that record may be SETTLED from is narrower than what it names, and the reason is that the two surfaces are
read a moment apart. `pr_last_comment_id` spans both, so advancing it claims every id below it on either is
delivered or owed to nobody — and a comment landing on the surface read first, after that read, is in neither half
while an id above it on the other surface is in one. No record built from two readings can answer that. So the
settlement writes the issue thread's own cursor and the requirements revision, and the shared one is derived by the
`in_review` park carry, which re-reads both surfaces at one moment, crosses exactly the ids the record names, and
stops at the first it does not.

The rule the second shape exists for is that a prompt and the mark taken for it have to be one read. Three
consequences hold wherever a prompt is settled, and they are the same on every road that does it — the frozen reply
batch a parked resume delivers, the drift resume, and the fresh spawn a pre-session edit falls through to:

- a comment a bounded prompt's excerpt dropped reaches no agent, so nothing records it as read; the issue-thread
  watermark stops below it and the scan that owns that surface still delivers it. The uncapped reply batch drops
  none, which is why it is uncapped. The implementer's first prompt is the one bounded excerpt that quotes a thread
  sitting BELOW the reply boundary — the pickup, the `ready` handoff, a disabled decomposition's handoff, and the
  read-only relabel stand that boundary past the thread they hand on, since none of it is a reply, and record no
  delivery. Its spawn records the stretch it read, above the newest comment the excerpt cut
  (`delivered_after_comment_id`) through the newest it quoted or that is nobody's input, such as the pickup
  (`delivered_through_comment_id`), so what it left out stays outside the stretch the PR-feedback readers count as
  delivered, and reaches the developer through `workflow:fixing` once the issue is in review
  (`workflow/engine/thread_delivery.py`);
- a comment written after the read — during the minutes an agent is out — is quoted to nobody and crossed by nothing,
  so it is still unread input on the next tick. A park that ends the run stamps the reply boundary at its own notice,
  over such a comment, but the boundary records no delivery: the delivered stretch stays below the comment, and
  neither a resume nor a settlement carries the stretch past the boundary unless nothing between them is anybody's
  input. The `documenting` resume, which re-quotes the whole thread under the same bound, records what that prompt
  quoted and nothing its excerpt cut;
- the record is settled only once the run is back, and only for an outcome that counts the input as delivered: a
  shutdown kill, a live pause, and a launch the run circuit refused leave it entirely unread -- an implementing report
  a live hold kept is settled later, from its capture, by its recovery -- while a timeout, an empty reply, an `ACK:`,
  and a question park all consume it. Delivery is not resolution — what an agent was handed is a separate question
  from whether it answered;
- a settlement writes only a cursor ONE reading can vouch for. A cursor spanning two surfaces read a moment apart is
  derived by a merged re-read instead, never by the record;
- a route that invokes NO developer at all — the `documenting` drift unwind, which changes a label and resets a
  worktree — settles no watermark whatever, since a relabel delivers nobody's words to anybody. Where a git step
  there parks, the shared HITL park's own mark is put back and kept as that unwind's retry boundary rather than left
  standing as the reply boundary.

## The commit-subject contract in commit-producing prompts

Every prompt whose agent may author a commit subject carries one subject contract, `_COMMIT_STYLE_NOTE` in
`workflow/engine/prompt_notes.py`. It enumerates no prefix vocabulary of its own, because the orchestrator drives
arbitrary configured repos and a closed list would teach the wrong style everywhere but the one it was written for:
the agent reads `git log --oneline -20` and mirrors whatever subject/prefix convention that repository's own recent
history uses, as a single short imperative line with no body, no trailer, and one `-m`.

What the note carves out of that history is the reference suffix. Under `PR_REF_IN_SUBJECT` — the default — every
commit the orchestrator publishes onto a pull request ends in ` (#N)` naming that pull request
([`../configuration.md`](../configuration.md#cadence-and-budgets)); with the switch off nothing is suffixed at all, and
the history stays whatever the developers wrote. So on a repo this orchestrator has already published to with the
default on, "mirror recent history" reads as an instruction to write a numeric suffix — and the only number the agent
has is the issue it is implementing, which would land a subject naming the issue and the pull request both. So the
note says what those suffixes are: publication metadata rather than style. The agent writes the descriptive subject
alone, adds no numeric suffix of its own, never copies the tracked issue's number into one, and leaves the pull
request reference to the orchestrator that appends it when configured to. Issue linkage is the pull request body's to
carry, not the subject's. The note is unconditional, because the prompt is built with no reading of that switch and a
repo whose history carries references from an earlier setting reads the same either way.

The note is not the only guard, and the code enforces the same rule at each of the three places an agent-written
subject is read back out. PR-title selection (`git/publication/titles.py`) takes the tracked issue's own trailing
reference off whichever line it reuses — the branch's first commit subject, or the issue title — so a commit written
before this contract, one a human wrote by hand, and an issue title with that reference typed onto the end each still
yield a title without it. Nothing is appended in its place: a title is picked before the pull request has a number.
The two publishers decide the whole of it instead, because each has a pull request to name: the approval squash
reads that same first commit subject for the commit it collapses or rewrites to, and the documenting pass reads the
`docs:` commit's own. On both, the tracked issue's reference goes and the pull request's is kept exactly once, so a
subject a developer ended in the issue's number — and the `<subject> (#issue) (#PR)` a developer commit and an
earlier publication each wrote half of — land alike as `<subject> (#PR)`. A reference to any other number is
somebody else's link and survives on every road.

Where the contract is carried:

- **Whole** in the initial `_build_implement_prompt`, the automated-review `_build_fix_prompt`, the final pass's
  `_build_documentation_prompt`, the requirements-drift `_build_user_content_change_prompt`, the PR-feedback
  `_build_pr_comment_followup`, both discussion builders (`_build_discussion_prompt` and
  `_build_discussion_followup_prompt` — whichever round the confirmation lands on commits the plan file, and that
  subject becomes the plan pull request's title), and the late revision's `_revision_prompt`
  (`decomposition/late_revision.py`).
- **Whole** in the bare developer resume payloads too — `_build_human_reply_followup` and
  `_DEVELOPER_CONTINUE_RETRY_PROMPT` — which ask for commits while resuming a transcript that may predate the contract
  or hold another stage's prompt. They carry it for one more reason than the report contract they restate beside it: a
  developer resume can rotate into a **fresh** session (`DEV_SESSION_MAX_RESUMES`, the consecutive-silent-park
  fallback, or poisoned-session recovery), and the only text ahead of the payload there is
  `_build_fresh_respawn_preamble`, which teaches no subject contract of its own. Without it a brand-new agent would be
  told to commit with nothing said about what its subject may carry.
- **Absent** from `_build_conflict_resolution_prompt` and from the conflict stage's own bare continue, which stays on
  the plain `_CONTINUE_RETRY_PROMPT`: that agent finishes an in-progress rebase with `git rebase --continue` and
  authors no subject at all.

`tests/workflow/engine/test_prompts.py` sweeps the prompts listed above for both halves of the note, so removing one
from a prompt already in the sweep fails the suite. A newly written commit-producing prompt has to be added to that
sweep by hand — nothing enumerates the builders automatically.

## The developer report contract in developer prompts

Every prompt a developer can finish work on teaches one report contract, `_DEVELOPER_REPORT_NOTE` in
`workflow/engine/prompt_notes.py`. Its marker spellings come from `workflow/engine/report_outcome_models.py`, the
vocabulary `workflow/engine/developer_reply.py` reads, so what a developer is told to write and what the reader accepts
cannot drift apart.

The contract settles who owns the report. The developer writes it: a concise, complete, current report for the issue.
The prompt asks the developer to keep its body at or below 4,000 characters. Complete means self-contained about the
final branch state, not exhaustive about the journey: it covers the final change, its rationale, and the unresolved
risks or decisions a reviewer must weigh, without repeating the issue body, preserving prior report or review-round
history, enumerating every touched file, or listing every individual test. Verification stays out of it — no
verification or testing section, no inventory of the commands run, no summary of their results — since the reviewer
verifies the head it reviews and the orchestrator publishes that evidence itself ([the reviewer verification
contract](#the-reviewer-verification-contract)). That scope, `_REPORT_SCOPE_NOTE` in the same module, narrows what the
report says and nothing the developer runs: the prompt still asks for every check the task or the repository requires,
and a check that still fails or could not run is named as an unresolved risk. The parser and publication path enforce
neither the writing budget nor the scope. Publication preserves the developer's public report text verbatim.
It is written whole rather than as the latest delta because it supersedes every earlier report. Publishing it on the
pull request is routine orchestrator work, so the developer neither posts nor edits it and never asks a human whether
or how to publish it. A report that needs no repository change is delivered with no commit at all: an empty commit, or
any change made only to carry a report, is never asked for. Finished work ends on exactly one of two outcomes, outside
any code fence and with nothing after it:

- **Report ready for publication** — the complete report between a `REPORT: READY` line and a `REPORT: END` line.
- **Report already on the pull request** — a single `REPORT: VERIFIED <location> <revision>` line, for a complete,
  current report the developer read on the issue's pull request during the run, such as one a human posted or edited.
  `<location>` is `https://github.com/<owner>/<repo>/pull/<number>` for the description, or that URL followed by
  `#issuecomment-<id>` for a comment on it, and `<revision>` is `sha256:` followed by the 64 lowercase hex digits of
  that text as GitHub returns it.

Each report marker occupies a whole line. In a reply the workflow withholds a task snapshot from, LF, CRLF, and a
lone carriage return each end a line, as Markdown reads them. Withheld finding-assessments lines before the final
marker change nothing about how a reply is read, and any agent's reply nothing is withheld from is read, published,
quoted, acknowledged, and settled exactly as before.
No other line may open on `REPORT:`, and an outcome never shares a message with an `ACK:` line, which stays the one
finished reply without a report on the prompts that offer it. A question, a disagreement, or work that could not
finish ends on the question with neither outcome.

The implementing stage asks for a task snapshot. The first implementation's prompt and its ordinary continuations — a
human reply's resume, an `/orchestrator continue` retry, the fresh-session retry that replaces a lost conversation on
either, and the Antigravity command recovery behind any of them — end with a request for one or two sentences, up to
300 characters, describing the task on a single `ANALYTICS: task-snapshot v1` line above the report outcome, outside
any code fence or quote. The request says the orchestrator takes that line out of the reply it posts. No other prompt
asks, though any developer can supply a snapshot unprompted. Write the attachment on its own line above the outcome,
for example `ANALYTICS: task-snapshot v1 {"description": "Add a retry limit."}`. The workflow sets aside
an unfenced `task-snapshot v1` or `finding-assessments v1` line with zero to three leading spaces and a space or tab
after the version, including a malformed or misplaced payload. Ordinary `ANALYTICS:` prose and every other kind and
version remain public.
To publish a literal example, enclose it in a code fence or indent its line by four spaces or a tab. A closing run
can have zero to three spaces of indentation from the left margin or, inside a list item, from its content column.
A snapshot line dedented out of that item is outside its fence. Notices quote the public reply, and the published
report and its SHA-256 digest use the same public body. Fenced and indented examples keep their whitespace, and their
original line endings except in a Codex reply, whose public text reads each line break as an LF, as Codex's other
readers do. A snapshot after the closing marker invalidates the outcome.
The developer question park, the unreported-work park, the fixing stage's misread- or undescribed-report park, and
the late-revision reconciliation park explain that the snapshot belongs above the first report marker; other parks,
such as a dirty checkout's, withhold it without that note. These rules apply with analytics collection enabled or
disabled.

A prompt quoting a reviewer's change request — the direct fix, its replacement session, the `/orchestrator continue`
replay of its post, and their ordinary continuations — ends asking for a 1-to-5 score of each of that request's
numbered items alone, on the rubric `workflow/engine/prompt_notes.py` spells, on one `ANALYTICS: finding-assessments v1`
line above the outcome; a request numbering no item asks for that line with an empty object `{}`, which scores
nothing. A continuation that carries the request forward, such as the Antigravity recovery of a
stopped command, asks again. Human pull-request feedback, a report-only refresh, a drift resume, and other stages ask
nothing; so does the resume that carries only a human's answer to the developer's question, which delivers no findings
even while the review anchor waits, so scores supplied there are recorded as `unrequested` and none is awarded. The
line is withheld, placed, and noted as a snapshot is, except that in a reply only such lines are withheld from it is
placed by the marker lines `report_markers` takes in the public text, and a malformed one changes nothing else
([records](../observability/event-streams.md#finding-assessment-records)).

The report may not contain the literal text `<!--orchestrator-` anywhere, not even inside inline code, a fenced code
block, or a quotation; the prompt asks a developer who needs to discuss a receipt or marker to describe its format in
prose instead. That text is `RECEIPT_MARKER_PREFIX` in `github/comments.py`, which opens every hidden receipt this
orchestrator writes, and the note spells it from that constant. Receipts are found by searching raw comment text, so
`carries_reserved_marker` refuses the prefix wherever it sits and Markdown that renders a copied receipt inert does not
make it publishable: a report carrying one is refused and nothing is published. The restriction rides in
`_DEVELOPER_REPORT_NOTE` and in `_RESPAWN_REPORT_NOTE`, so a fresh session is taught it whatever task follows the
preamble.

A report the orchestrator refuses to record parks the issue under `report_undeliverable` with the existing report
records untouched, and the notice and the log line name the refusal the record's writer gave
(`workflow/engine/report_refusal_notices.py`) rather than guessing at one. A receipt marker is described in prose,
never quoted back, and the reply is asked for the report again with every receipt it discusses described that way. A
report past `MAX_REPORT_TEXT` is told its length and that ceiling. A pinned comment with no room names the write that
measured too large: the record, the publication transaction it becomes, or that transaction's settlement. It gives the
size against the ceiling and what frees the room. A rewrite helps only a `REPORT: READY` report whose record or
transaction overflowed, since those two writes carry its text. The notice then counts the saving in the comment's own
characters, not the report's: it gives the report's length beside what its text takes once escaped for JSON (two to
twelve characters for a line break, a quote, or anything outside ASCII) and asks for escaped text at least the overflow
smaller. A `REPORT: VERIFIED` record carries a location and digest, and the settlement carries where the report landed,
so neither is asked for a rewrite: the notice asks for room freed on the pinned comment before the reply. Any other
invalid record is worded with no claim about size and points at the pinned comment and the log. Size words appear only
where a size was measured and failed. Each recovery is the same resume: the reply's session writes the corrected report
with no new commit, and that report is the one published.

Where the contract is carried:

- **Whole** in the initial `_build_implement_prompt`, the automated-review `_build_fix_prompt`, the requirements-drift
  `_build_user_content_change_prompt`, the PR-feedback `_build_pr_comment_followup`, the human-reply resume
  `_build_human_reply_followup` (`_resume_developer_on_human_reply`, over the replies
  `implementing/resume_batch.py` froze and recorded as delivered), the late revision's `_revision_prompt`
  (`decomposition/late_revision.py`), which resumes the developer against a human's guidance on an oversized
  candidate, `_DEVELOPER_CONTINUE_RETRY_PROMPT`, the retry a bare `/orchestrator continue` on a session-failure
  park resumes the developer on (`implementing/continue_command.py`, `validating/awaiting.py`), and
  `_DEVELOPER_AGY_RECOVERY_PROMPT`, the command recovery an initial AGY run that ended on an active command is resumed
  on (`implementing/developer_run.py`). The resumes carry it whole because the transcript they continue may predate the
  contract or hold another stage's prompt. The fix and PR-feedback prompts have an item that asks only for report
  content answered in the report, with no commit for it — in the fix prompt, a missing explanation, rationale, or risk;
  the PR-feedback prompt sends a developer whose comments say a human published or updated the report to read it
  there and, when it is complete and current, end on `REPORT: VERIFIED`; and the drift, late-revision, and
  PR-feedback prompts keep `ACK:` for a reply after which neither the branch nor the report has to change. The
  report-refresh `_build_report_refresh_prompt` carries it whole too, then asks for the `REPORT: READY` block alone and
  refuses `REPORT: VERIFIED` by name, since the report already on the pull request is about the head a rewrite replaced
  -- or about the approved commit an approval squash collapsed, or a final docs pass documented, into it, which the
  prompt then names beside that head; it offers no `ACK:`.
- **Deferred** in `_build_fresh_respawn_preamble`, which carries `_RESPAWN_REPORT_NOTE` instead: the concise report
  covers the final state of the whole branch, the previous session's commits included; the report's scope, ownership,
  publication, and the receipt restriction are restated; and the outcome is the one the task below the preamble
  describes — that preamble also precedes tasks that close on markers of their own. Its conversation block is the
  caller's FROZEN, classified thread read wherever the caller holds one — the awaiting-human resumes and the explicit
  `/orchestrator continue` retries (less the commands they consume) take it from `implementing/resume_batch.py`, and
  the conflict stage's reply to a park that owes a report takes the frozen drift read its prompt is cut from, less a
  retry's commands too and with every reply past the watermark kept whole, its replies marked read by that read's
  record rather than ahead of it — so the preamble and the record of what the prompt delivered come off one reading
  and one filter. A caller with no frozen read gets the read `_build_dev_spawn_prompt` takes for itself.
- **Absent** from the documentation, review, and conflict-resolution prompts, which close on markers of their own, and
  from the conflict stage's own reply resume and bare-continue retry, which stays on the plain
  `_CONTINUE_RETRY_PROMPT` — except over a park that left a report owed, where the reply resumes on the drift prompt
  whole and a retry puts `_CONTINUE_RETRY_PROMPT` ahead of it.

`report_outcomes._report_outcome_of_run` reads an outcome only out of a run that completed. Every tracked developer
return is framed once (`report_outcomes.public_run`), a failed one included, so its notices quote the public text; a
run never invoked, interrupted, timed out, refused by its provider, or exited nonzero then answers with that refusal,
which takes precedence over whatever its message parses as. That one framing of the original lines determines both
what is withheld and the attachment spans the recorder is handed, in either collection setting.
On a completed run's message, `_parse_report_outcome`
answers `NO_MARKER` for a reply that never used the contract — a
question, a disagreement, an `ACK:`, no-change prose — and `MALFORMED` for one that reached for it and missed: an
unclosed or empty block, text after the outcome, a location or revision out of shape, a stray or second marker line,
an `ACK:` beside it, or a marker line that may render as code. That last reading is made without a Markdown parser, and
errs towards code: a marker line four columns in or behind a tab, or on a line `workflow/engine/report_fences.py` finds
a code fence may enclose, whether that fence opened at the top level or in a list item. A reply nothing is
withheld from is read by `workflow/engine/report_markers.py`, where a possible fence closes only at its opening
column. In a reply a snapshot is withheld from, top-level fences can close at a different indentation from their
opener, and when an indented opener might belong to a list item, the reader still requires a closing run at the
opening column before it accepts a marker; a marker the reply's Markdown reading puts in a fence reads as code too.
An `ACK:` line is read in the text the stage receives.
A `REPORT: VERIFIED` location and revision are parsed for shape only; completing on one is owed a fresh read of
that location whose text still hashes to the revision.

The Markdown reading that locates attachments in a reply is held to these rules. For attachments, a matching bare run
closes a fence zero to three spaces past its container's margin. In a list item the margin is the item's content column.
A nonblank line dedented out of the item ends its fence before that line. An item holding nothing past its marker has
its content column one past the marker and ends at a blank line set left of it. A block quote whose line holds a
heading, thematic break, or nothing leaves no paragraph, nor does quoted indented code, nor any line from a quoted
fence's opening through its closing run set behind as many quote markers -- a line behind fewer ends the fence -- nor
any line from a quoted raw HTML block's opening, such as a comment, through its end condition set behind as many, nor a
Setext underline in the same container as the paragraph above it, nor a GFM table's delimiter row or rows, so a numbered
line below any of them opens a list item, as does an unquoted one below a quoted paragraph, which it ends with the
quote. A link reference definition is paragraph text, and so is an underline below definitions alone, however many lines
they span. An underline outside the quote continues a quoted paragraph lazily. Runs inside raw HTML blocks are literal.
An unfenced snapshot following the block is withheld in either collection setting. A report marker occupies its whole
line, on the last one up to the spaces, tabs, and line breaks that end the reply. A v1 payload runs on to its LF or
CRLF, keeping any lone carriage return inside it, and is withheld through that break, no line inside it read for a fence
or a marker, nor its header for locating the attachments after it. A withheld finding-assessments header is not read for
a possible fence or the markers after it either, nor is the empty line whose line feed its removal pairs with a lone
carriage return before it, so one before the final marker leaves the outcome the reply without it has. After a withheld
snapshot header, alone or with finding-assessments headers right behind it, that empty line is left out only where the
attachments after it are located. Past a withheld snapshot header, that reading for attachments reads the lines it holds
only once a later attachment header asks where it stands, so such a line is read twice only where one follows it, even
in a fenced example, and a report no such header follows is read once. An attachment after the final marker still
invalidates the outcome. A READY block containing only v1 attachments is empty.

The **initial implementation delivery** is the road that acts on an outcome: `workflow/engine/report_delivery.py`
reads one out of the run the disposition is publishing and records it before the size gate and the push, and
`report_binding.py` binds it to the pull request the code reaches and publishes it there
([`_handle_implementing`](../state-machine/delivery-stages.md#_handle_implementing-label-workflowimplementing)).
There a no-commit reply ending on a report outcome publishes the commits already on the branch where the issue still
owes a report it could not deliver, as does an `/orchestrator continue` retry's `REPORT: READY` over the commit of the
failed run it retries, and is read as any other no-commit reply everywhere else.

The **requirements-drift resume on an open pull request** acts on one too, on `workflow:validating`, `in_review` and
`workflow:resolving_conflict`
([user-content drift](../state-machine/delivery-stages.md#user-content-drift-detection)). A commit the resume made
— a rebase the session ran included — has its report recorded before the size gate, under the requirements revision
its own route handed it — on all three the one the prompt-delivery record fingerprints, which is the read that prompt
was built from
and the baseline its settlement writes — and
bound and settled once the push lands and the stage's own bookkeeping is written; one with no usable report parks
rather than being pushed, and stays unpublished until a reply brings the report. A no-commit reply ending on a report
outcome is published onto the head the pull request already carries — over a tree proved clean, or parked on the
tree with nothing recorded — and routed as an `ACK:` is, and the reviewer waits until the report is confirmed on the
pull request. `ACK:` and a question keep their own roads. Each of those resumes, and the reply `workflow:validating`
or `workflow:resolving_conflict` answers as its continuation, is captured on the drift road as it returns, where
the road takes the report it finished on and the capture lands, so a
report a live hold, a lost write, or a restart kept can be recorded later, where the recovery still admits its
capture, through the same disposition
and on the same round, under the revision its own frozen read fingerprints -- never one an edit since has moved the
issue to.

The **reviewer-requested fix round** acts on one on the same pull request, under the `workflow:fixing` label it runs
under. The initial `CHANGES_REQUESTED` run reads its result through `workflow/stages/validating/fix_reports.py`
([`_handle_validating`](../state-machine/delivery-stages.md#_handle_validating-label-workflowvalidating)'s
`changes_requested` arc); every round behind it is the fixing stage's own
(`workflow/stages/fixing/reporting.py`, from
[`_handle_fixing`](../state-machine/delivery-stages.md#_handle_fixing-label-workflowfixing)), holding the round to
the same contract and publishing the report itself rather than handing the delivery on.
A commit has its report recorded before the size gate and bound once the push lands; one with no usable report parks
rather than being pushed. A no-commit reply ending on a report outcome is the handover a reviewer item naming report
content earns: published onto the head the branch and the code-publication receipt are PROVED to agree on — every
reading affirmative, since a reading that did not happen may be a branch carrying a commit the pull request has not
got — and routed as a pushed fix is, back on `workflow:validating` for a fresh review of the report and requirements
being handed on. What that handover costs is the SETTLEMENT's to write: the round and the automated-fix bookmarks
ride the record and are closed by the write that confirms the report, so a refused post or a crash leaves the round
unspent and the round to be finished again. A commit an earlier round
left unpublished still passes the gate on its way there, since its own report was that round's to record. The ordinary
non-actionable `ACK:` and a question keep their own roads, and on the human-feedback route the `ACK:` still returns
the pull request to `in_review` — but only a reply that never used the report contract at all is that: one that
reached for the markers and missed, an `ACK:` line beside a report block included, is a broken contract and parks.

The **rewritten-head report refresh** acts on one on `workflow:validating`, where a recorded
`developer_report_rewrite_debt` says this orchestrator's own push moved the pull request onto a head no settled report
is about -- a rebase, a conflict resolution, or commits an earlier tick left unpushed, and an auto-rebase replay the
authorized settlement of a late adjudication published after the generation took it over
([`_handle_validating`](../state-machine/delivery-stages.md#_handle_validating-label-workflowvalidating) step 3,
`workflow/stages/validating/report_refresh.py`). The docs commit a final-docs pass publishes is none of these: the
pass completes it straight into `in_review`, recording no claim, so no report refresh is ever asked for documentation
alone ([`_handle_documenting`](../state-machine/delivery-stages.md#_handle_documenting-label-workflowdocumenting)
step 12). Where the issue comes back here for a review over that docs commit all the same -- requirements moved past
the approval, a stale approval handed back -- the report hold stages the claim it leaves, from the head the pass was
entered on onto it, and the refresh runs for it as for any other rewrite. After a base rebase of an approval's squash,
the report the pull request carries is usually of the approved commit that squash collapsed, which the squash's carry,
kept in evidence history, proves; after a base rebase of a
completed docs commit, it is of the approved commit that pass documented, which the pass's completion record proves
(`workflow/engine/report_docs_lineage.py`). A published report of that
head that already settled, still intact
and written against the current requirements, pays the claim and the reviewer runs. Otherwise, before any reviewer
runs, and with no human reply, the locked session is resumed for a report alone of that exact head, over
requirements, a whole code-publication receipt, and a clean checkout proved to stand where the debt says, and read
again once the run is back. Only a `REPORT: READY` from a run
that left no command unfinished pays: it is recorded under the requirements revision frozen before the run, with no
round or feedback riding it, bound to the receipt's publication, and settled through the reconciliation on the same
tick, and the next tick drops the debt once that report still reads intact. A `REPORT: VERIFIED` pointing at the report
already there is refused, since that report describes the head before the rewrite and verifying it again carries it
forward on nobody's proof. A run that commits, leaves loose work, times out, or verifies instead parks under
`report_undeliverable`, and so does a `REPORT: READY` the orchestrator refuses to record, its notice naming the refusal
as above; a question or other agent failure takes its usual park; each records `developer_report_owed`, so the reply is
read as the report it owes. That reply's resume commits nothing and needs nothing more than the report: it is
published once, exactly as written, the debt is paid, and the reviewer is handed it, with no later tick posting it again
or repeating its settlement. A head moved or an issue edited while the agent was out records nothing, leaving the
reviewer road or the drift resume to answer it. The run is launched on the `report_refresh` road
(`workflow/stages/validating/refresh_road.py`), so the fresh `REPORT: READY` it finishes on is captured as it returns
-- but only where no account quota stopped it and it left the checkout clean on the rewritten head, read as it
returns, and its own disposition answers on that same reading, so a cleanup during a hold, or before that
disposition, never makes such a return a refresh; a verification, a timeout, an unfinished
command, a quota stop, a commit, loose work, and every other return that road refuses are not captured --
and a park that hands a captured report to nobody withdraws the capture first. A report a live hold, a lost write, or
a restart kept is recorded, bound, and settled by the dispatcher's recovery through the refresh's own disposition
(`workflow/stages/validating/captured_refresh.py`), with no developer or reviewer run, no round spent, and no
verification, approval, docs pass, or readiness inferred, once the debt, the receipt, the head, the checkout, the
requirements, and the settled report still read as its launch read them, and -- for a refresh entered over a proved
squash or docs lineage -- once that lineage proves again and the approved report re-reads intact where it settled: one
moved or refuted retires the capture, and one nobody can read holds it.

Every other developer road is still routed by its commits, its `ACK:` line, and the question parks the
[delivery stages][delivery-stages] describe, and a no-commit reply that ends on a report outcome is read there the way
its stage reads any other no-commit reply without `ACK:`.
The awaiting-human resumes settle the input they delivered straight into pinned state: the report transaction a
run may record carries no consumed watermarks to freeze it onto. The settlement records delivery and nothing more, so
the question the run came back with is still the disposition's to answer.

The **PR-feedback fix round** on `workflow:fixing` records the same thing through the same producer
(`workflow/engine/delivery_settlement.py`): a pushed fix, an `ACK:`, a timeout, a dirty-tree park, and a question park
all delivered the prompt, so all of them record what it carried, while a run the circuit never invoked, one a shutdown
killed, and one an operator paused mid-run record nothing. Each surface of that batch settles the reader that owns it,
so the issue-thread half moves `last_action_comment_id` and the delivered stretch and the pull-request halves do not —
`pr_last_comment_id` moving no further than the bound the round's thread and pull-request reads give — and an accepted
`/orchestrator continue` settles the batch it replayed joined with the fresh rescan — including the bare command the
prompt deliberately never hands the developer, on the surface that command was typed into. That replay is rebuilt per
surface from the id list the `in_review` route recorded and from nothing else: a surface whose list is missing or
damaged replays nothing, since no other field names the batch's members, so a fresh developer is never handed part of a
round as the whole of it, and a park left with nothing to replay refuses the bare command.

That round can also end on a report outcome, since its prompt teaches the contract like every other developer prompt
and asks by name for an item wanting report content only to be answered in the report with no commit for it. Such a
round settles nothing on the tick ([pinned state](../state-machine/labels-and-state.md#pinned-state)). What carries
the batch instead is the report's own record, beside the round and the `pending_fix_*` bookmarks, and the write that
completes the publication applies all of them.

Those pairs are frozen before the launch, not after the run. A round answering a pull request's human feedback
launches its developer on the `pr_feedback` road (`workflow/stages/fixing/roads.py`), which freezes the
batch's pairs -- each surface to the newest id its prompt quoted, `pr_last_comment_id` no further than the bound the
scan's two reads give, the delivered stretch carried only where it already reached `last_action_comment_id` -- the
requirements fingerprint off the scan's read, the reset round with the bookmarks cleared, and a digest of the route's
stamp, its id lists, the pull request, the code-publication receipt, and the pull request's three readers. A run that
finishes on a report is captured with them as it returns, so a live hold, a lost write, or a restart that keeps the
tick from recording it leaves the batch unconsumed and the capture for the dispatcher's recovery, which records the
report from those pairs alone and never from a rescan: a comment posted after the scan -- while the developer was
out, while the capture waited, or as the recovery published -- stays unread for the next `in_review` scan, a
delivered stretch left short of the reply boundary is never carried over the comments beneath it no prompt was
handed, and an issue-thread reply landing meanwhile is a requirements move that retires the capture rather than a
revision its report is restamped with. An `ACK:`, a
question, a timeout, or a failure is no report, so it is captured for nothing: a held one is accounted and the batch
is answered afresh by the next tick.

While that publication is outstanding the readers therefore say less than they usually do, and the record's frozen
pairs are what the stage asks instead: a rescan with nothing above them is the prompt the outstanding report answers,
so no scan resumes a second developer over it and no park clears on it. A comment that landed ABOVE those pairs is
genuinely unanswered and runs as usual, and so does an accepted `/orchestrator continue`. An `ACK:` is refused for
the same reason on an issue that owes a report at all: returning the pull request to `in_review` as needing nothing
would present it while the report it owes is still on the pinned comment and nothing has gone out.

Everything a fix round derives from the issue thread comes off ONE read of it — the batch the prompt quotes, the
replay an accepted `/orchestrator continue` rebuilds from pinned ids, the watermarks both settle, the
requirements fingerprint its report is stamped with, and the conversation a retired session's fresh spawn is
re-grounded on — which keeps this orchestrator's own posts by RECORDED id however the author allowlist is
set, since a thread it is half of re-grounds nobody when only the answers survive.

A fixing resume gives an existing session the frozen title and body alongside the PR feedback. Issue comments
already quoted as feedback appear once. Earlier human guidance accompanies them when its revision differs from
the settled report's. The prompt includes the last 4000 characters of this historical guidance and quotes the
fresh feedback in full. A replacement session also excludes the issue replies in that batch from its conversation
excerpt, leaving room for earlier questions and corrections. On an issue with no settled report, an approved
revision and the developer's recorded delivery range together identify guidance the developer already received.

A second read is newer, so a comment landing between them enters
whichever of those answers was taken late and none taken early: an agent shown a comment no watermark records, or
requirements recorded as answered by a session that never saw them.

Delivery is still not completion: an `ACK:` may settle a round whose comments named no actionable change, and it does
not answer the automated `CHANGES_REQUESTED` review that asked for a concrete one — that route has no ACK fast path
and parks for a human with its `pending_fix_*` replay anchor intact.

Publication is recoverable because the records outlive the process. The additive `developer_report_delivery` /
`developer_report_pending` / `developer_report_current` / `developer_report_handoff` group
([`../state-machine/labels-and-state.md#pinned-state`](../state-machine/labels-and-state.md#pinned-state)) is what
carries one report from the run that wrote it across a process that dies mid-way — the complete report text included,
since a transaction recovered from a text nobody kept would have to ask an agent to write it again, and a second run is
not the same report. The publication that records one also tries to complete it on the tick it pushes; where that
did not happen, [the developer-report transaction][report-transaction] finishes a `developer_report_pending`
transaction ahead of every handler. Whichever of the two makes it, the settlement is one write: the report recorded
as current, the receipt saying THIS transaction finished, the readers the run consumed, the round and
bookmarks its route closes, and the debt the record left. The receipt also records the issue's workflow label, read
ahead of that write off an issue fetched again rather than off the copy the run began under.
Both publish through the developer-report comment owners
(`github/developer_reports.py`, `github/pull_request_reports.py`, and `workflow/engine/report_publishing.py`'s
`_publish_developer_report`). The reconciliation never reads an agent's message: what it acts on is the record a stage
wrote, and on an issue carrying none it costs one pinned read that has already happened. No reconciliation acts on a
`developer_report_delivery`: binding one to a publication is a stage's step — the implementing publication's, and on
an open pull request the review stages' own, which is also what binds a delivery a later push carried — exchanging
the delivery for its transaction in one write before anything is posted, and taken again on every tick that
republishes the same commit onto the same pull request until it lands. Recording a delivery, binding it, and settling
the transaction are guarded commits over the comment as it stands (`workflow/engine/report_commits.py`), the
settlement prepared before the report is posted and committed behind the post: one GitHub took and never confirmed stops
the tick, and the next tick finds that same record, transaction or settlement and carries it on with no second run, no
second revision, and no second report.

### The developer report lifecycle

Read end to end rather than road by road, one report passes the same stations whichever road produced it, and the
division of labour between the developer and the orchestrator never changes.

- **Who owns what.** The developer writes the report, and the outcome it ends on is the whole of its part: it never
  posts, edits, or asks permission to publish one. The orchestrator records the report, proves the world it describes,
  publishes or re-reads it, recovers it after an interruption, and hands it to the next reviewer. A human may publish
  or edit a report on the pull request themselves, and the developer's part is then to read it and verify it.
- **What identifies a report.** A report is recorded with a *receipt* naming its publication transaction
  (`issue-<n>-report-<revision>`), a *report revision* minted one past every recorded report that reads, and the
  *requirements revision* the run's handoff carried; a fresh retry handed an edited issue keeps that stamp (see the
  reviewer verification contract). The *source commit* it describes joins them when the
  delivery is bound to the publication carrying the code. The *content revision* — the SHA-256 of the report's exact
  text — depends on the outcome: a `REPORT: READY` delivery and its pending transaction carry the text itself, its
  digest is written into the published comment's header, and the settled `developer_report_current` records it
  beside the exact location; a `REPORT: VERIFIED` outcome carries the location and the content revision it asserts
  from the start. One developer result is one revision, so several reports can stand on one commit, while a retry
  under the same receipt looks for what an earlier attempt landed before it posts. The requirements revision is
  the handoff's and never the one current when publication finally lands, so a delayed report is not
  stamped as answering an edit it never saw.
- **Where it lives.** A published report is a comment of its own on the pull request, rendered under a header naming
  that identity and ending on the orchestrator's comment marker; the pull-request description is never rewritten to
  carry one. Its comment id is offered to `orchestrator_comment_ids`, which keeps the newest — including a post whose
  response was lost, once the retry finds it — so that no feedback reader takes a listed one for a human's, while a
  human commenting from the same account is still read. A verified report may sit in the description or in any
  comment on the pull request.
  `developer_report_current` records the exact location either one settled at, and every later reader re-reads it
  there.
- **Ready versus verified.** `REPORT: READY` hands the orchestrator a report to publish. `REPORT: VERIFIED` names one
  already on the pull request, which is re-read at that location, held to a trusted author and to the digest the
  developer named, and settled with nothing posted; a location that changed, went missing, or could not be read is
  not the verified revision. Neither is read out of a run that did not complete, and neither is an `ACK:`, a question,
  or no-change prose, each of which keeps its own road.
- **Evidence before anything goes out.** The report is recorded before the size gate and the push, and published
  only over proof: a readable, clean worktree standing on the recorded commit; the pull request the record names,
  open on the recorded branch of this repository and standing on that commit; a fetched branch with nothing
  unpushed and a remote that has not moved; a code-publication receipt naming that commit and that pull request; and
  requirements that still hash to the revision the run was handed. Nothing completes on an absence, and committed
  work nobody published still passes the size gate whatever the latest run ended on.
- **Recovery.** `developer_report_delivery` holds what the run wrote until a publication is bound to it,
  `developer_report_pending` holds that transaction until it lands, and one write then settles the report, its
  handoff receipt, the readers the run consumed, and the round its route owes. Each window an interruption can leave
  is finished with no second developer run, no second report, and no round spent twice:
  - a post GitHub refused or never confirmed, and one it accepted while the response was lost, by the
    [developer-report transaction][report-transaction] ahead of every handler, which finds an accepted post by its
    receipt rather than posting again — and the same for a settlement refused because another road wrote the
    comment while the report was out, or accepted with its answer lost, which leaves nothing owed where it landed;
  - a report recorded and never bound — the process dying before the gate or before the binding, or the
    reviewer-requested round's relabel to `workflow:validating`, which it takes before the binding, never landing —
    by the stage that binds it: `workflow:validating`'s review hold, or `workflow:fixing`'s recovery, which hands the
    round back on the `fixing_round_settled` mark the record carries — the report a rewritten head's refresh recorded
    included, which that hold binds before it asks about the debt again;
  - a round settled on `workflow:fixing` and never handed back, on that same mark; and one whose hand-back was
    written and whose relabel never landed, by taking the relabel again while no reviewer has returned over that
    round's report — `review_returned_subject`, which only a reviewer that ran writes, rather than the launch's
    `review_subject`, which a launch the run budget refused writes too.

  None of them reads feedback past the pairs the record froze, so a comment arriving in any of those windows is left
  for the road that ordinarily answers it.
- **A captured return.** A finished return a live hold or a lost tick could discard is kept whole as one
  `developer_completion` capture — its invocation, road and frozen handoff, the command and prompt revision it ran
  under, its checkout and source commit, the session it returned, and the READY text or VERIFIED reference it ended
  on — and is the report's only owner until one commit records it as `developer_report_delivery` and rewrites the
  capture as handed off. The stations above then begin from that delivery as from a run's own recording, under the
  route, requirements, input, and round the road froze, and its binding is held to the captured source commit, which
  the handed-off capture keeps until the report settles -- or a later capture carries, while that delivery still
  waits unbound, until its own transfer supersedes it -- and it is bound and settled only where the comment carries
  it with every terminator escaped; a pending capture is retired only by a guarded
  invalidation ([pinned state](../state-machine/labels-and-state.md#pinned-state)). The first implementation and an
  implementing resume -- a human reply's or an `/orchestrator continue` retry's -- capture every return that finished
  on a report, an unpaused one included, and their disposition hands the capture to the delivery where it records the
  report, with the tick's own settlement of what the run was handed riding that very commit. So does the fix a
  reviewer's `CHANGES_REQUESTED` hands its developer, on the `requested_changes` road: the run the request's handoff
  launches, whose report's transfer retires the request it answers in the same commit, and the resume a reply or a
  continue buys on the far side of a park that round took, whose report carries the reply or command it consumed;
  either spends the round once, by the publication or by the report's settlement, a report alone replacing the one
  the pull request carried on the same head for a fresh review. So does the fixing stage's resume answering a pull
  request's human feedback, on the `pr_feedback` road, whose report carries the batch its prompt quoted and the
  route's reset round and cleared bookmarks, a report alone superseding the one its approval covered. So does a
  requirements-drift resume on any stage it runs on, and the reply `workflow:validating` or
  `workflow:resolving_conflict` answers as its continuation, on the `requirements_drift` road: its report carries none
  of the frozen reading it was handed, which its stage settles for itself as ever -- in the transfer's own commit on a
  live tick, and from the capture on a recovery -- and its round is the one that stage's drift disposition spends,
  resets, or hands on. A reply or continue to an implementing drift park is an implementing resume, captured and
  finished as one. So does the resume a rewritten head's report refresh asks for, on the `report_refresh` road, but
  only for a fresh `REPORT: READY` its run returned with no quota stopping it and the checkout left clean on the
  rewritten head: its report carries no round or watermarks, a recovery re-proves the lineage it was entered over and
  re-reads the approved report before handing it on, and the transaction it becomes settles it about that head, the
  debt paid only on the tick behind that settlement. So does the developer revision a human's guidance buys under a
  late adjudication, on the `late_revision` road under `workflow:decomposing`: its report carries none of the
  guidance it was handed, which the revision's reconciliation consumes for itself, and is recorded as the delivery in
  the very commit that re-measures the candidate it describes -- a report-only revision over the unchanged commit
  included, re-measured on the strength of that report, and a clean one nobody could measure in the commit parking it
  for the bare continue that re-measures it -- so the publication that candidate later earns, handed back
  to `workflow:implementing` or past an accepted verdict, binds this report rather than the one the oversized
  candidate was recorded with; a report the comment had no room to capture is recorded by the delivery's own recording
  in that commit instead, or parked as undeliverable with the report owed, never dropped. No other road captures one
  yet. A return a live hold kept is left captured, with nothing it was handed consumed -- a change request stays handed,
  its round unspent, a feedback batch unread, a drift resume's edit unanswered, its baseline unmoved, and a late
  revision's guidance unread, its generation unadvanced -- and its recovery is
  asked ahead of every stage handler, before an unreported checkout, a drift resume, a launch, a review resume, a
  feedback rescan, or a late revision or adjudication could lose or repeat the captured work: it settles exactly
  the excerpt, reply batch, retry commands, feedback batch, frozen drift reading, or late guidance the run was handed
  and the session it ran, launches no developer, and supplies no verdict, verification, approval, or docs pass of its
  own
  ([captured-completion recovery](../state-machine/delivery-stages.md#the-captured-completion-recovery-every-dispatch)).
- **Review-subject freshness.** No reviewer spawns while a report is owed. Each is handed the report the pull request
  carries, re-read where it settled and quoted whole, and what it reviewed — pull request, head, requirements, and
  the report's revision and digest — is recorded as `review_subject` at the launch and as `review_returned_subject`
  once it returns, an approval's as `review_approved_subject`. A new
  report on an unchanged head is a new subject, so it reaches a fresh reviewer rather than riding an earlier
  approval, and the verify gate and final-docs pass still follow that approval in their usual order. An approval
  with no `review_approved_subject` read whole, or beside no `review_approved_evidence` claim, covers nothing and is
  handed back to a fresh reviewer, whether or not a report has settled.
- **Fix-round accounting.** What a handover spends depends on the road that earned it, and a replay applies the pair
  the record froze rather than counting again:
  - a requirements-drift resume on `workflow:validating` spends one round for a commit and nothing for a report
    alone;
  - a requirements-drift resume on `in_review` resets the review budget, since the approval was of requirements that
    are gone, and its publication spends nothing of the fresh one;
  - a requirements-drift resume on `workflow:resolving_conflict` counts one `conflict_round` and resets the review
    budget for a commit, as every pushed round of that stage does, and spends nothing for a report alone;
  - the automated `CHANGES_REQUESTED` round, direct or resumed after a park, spends one round — at the push's
    receipt for a commit, at the settlement for a report alone — and has no `ACK:` completion: an `ACK:` there parks
    for a human with the replay anchor intact;
  - human feedback routed from `in_review` (`pending_fix_at` set) resets `review_round` to 0 on its handover, since
    the approval was of the prior head, and its `ACK:` returns the pull request to `in_review`;
  - a rewritten head's report refresh spends nothing: the push that rewrote it already reset `review_round` for the
    head it published, and the report answers no feedback;
  - a final-docs pass spends nothing, whether it published a docs commit or not: it buys no review, and completes
    into `in_review` with the round count the approval left.

  Agent runs are counted where they are spawned and nowhere else: each launch is charged once to `agent_runs_used`
  and its usage accounted once on the per-issue totals as it returns, at the tracked spawn -- a held, killed, or
  refused one's included, which buys its result no replay -- and a recovery that finishes a result spawns nobody. Review
  caps, `/orchestrator add-review-rounds`, and `/orchestrator add-agent-runs` bound the same counters on every road.

`tests/workflow/test_report_lifecycle.py` walks this whole sequence through the dispatcher — a requirements edit, a
drift commit whose report publication is interrupted, a reviewer asking for the report, a report-only round on the
same commit interrupted on its own accepted post, on its relabel, or on that relabel and the recovery's hand-back
relabel both, with a human commenting while it runs, and the fresh review, docs pass, and `in_review` round behind
it — and holds every combination to the same end state.

## The reviewer verification contract

The developer report in the reviewer prompt carries a task reference of the form `<repo>#<issue>@<revision>`, where
`<revision>` is the requirements revision stamped on the report. A task snapshot recorded for the run names the same
issue number and stamped revision in its `task_ref`, though its `<repo>` is the invocation's spelling where the prompt's
is the configured slug, so the two can differ in letter case. The snapshot's `requirements_revision` names what the
attempt received, which can differ from the stamp when a fresh retry was handed an edited issue. If the issue has
moved on, the prompt also identifies the issue body and discussion as the current requirements.

The reviewer prompt (`workflow/engine/review_prompts.py`, with its verification block in
`workflow/engine/review_evidence_prompts.py`) hands every reviewer, beside the complete current developer report:

- **The current evidence for its subject, or the note that there is none.** Only evidence recorded as current and bound
  to exactly the pull request, head, requirements, and report the reviewer is handed is quoted, and only once it
  proves current again — still the latest revision, its handoff and artifact standing, the whole binding proved
  (`stages/validating/review_evidence.py`). The artifact is re-read at its comment, held once more to the settled
  record, and quoted whole under the `sha256:` revision a reuse names: its summary, then every command with its exit
  status and complete output. The comment itself shows only the summary, so those commands are the ones the re-read
  decoded from its hidden payload, and a reviewer handed evidence after a restart reads exactly what one handed it
  before would. A comment without that payload — one an earlier build published with its commands in view included —
  re-reads as no artifact, so nothing it shows is quoted or offered for reuse, and the reviewer runs the verification
  itself. Evidence about an earlier report, another head, or requirements the issue has moved past is never handed
  over.
- **What the repository configures.** The configured `VERIFY_COMMANDS` are listed in order, and an approval's evidence
  has to include each of them exactly as written; a reviewer may declare further commands beside them, which refuse an
  approval only where one did not exit 0. An empty `VERIFY_COMMANDS` is stated as such: it requires no particular
  command and is not evidence that any check passed, so the reviewer runs the checks the repository's own documentation
  requires, and an approval still needs evidence of at least one command, every one exiting 0.
- **The declaration it closes with**, above its `VERDICT:` line, every marker alone on its line and outside any code
  block, spelled from `workflow/engine/review_verification_models.py`, the vocabulary
  `workflow/engine/review_verification.py` reads: a `VERIFICATION: RUN <head>` … `VERIFICATION: END` block naming the
  head it is handed and listing each `COMMAND:` it ran with the `EXIT:` status it returned and any output as plain
  lines. Each `COMMAND:` names the command itself, without the logging or status-capture plumbing the reviewer wrapped
  around it; a configured command stays exactly as written, including any redirection. Each `EXIT:` reports the
  command's own exit status, not that of logging or output processing the reviewer added. Only where evidence was
  handed may the reviewer instead close with `VERIFICATION: REUSED sha256:<revision>` naming that exact revision.
- **What is no change to request.** The orchestrator publishes what the reviewer declares on the pull request itself,
  as a verification artifact (`github/verification_artifacts.py`) whose visible summary says whether the recorded
  checks passed, failed, or never ran, and names the artifact and evidence revisions, the witness, the tested commit,
  and the target head — an equivalent-tree carry where the checks never ran on it — while every command, exit status,
  and output stays exact in its hidden payload. So a reviewer holding valid evidence for the commit it reviews does
  not ask a developer or a human to copy a commit SHA, a test count, or a command into the description or the report.
  A failed check, verification the change still needs, a report claiming what did not happen, and evidence about
  another commit or subject remain changes to request.
- **How it lists a change request.** Its items go above the verdict line as a numbered list, numbered from 1, each
  number at the very start of its line; an approval gives a one-line justification instead. A live reviewer's numbered
  items are also recorded for analytics, each named by its feedback post's receipt and its number
  ([review batch records](../observability/event-streams.md#review-batch-records)), so the post, its recovered handoff,
  and a replay name the same findings; no workflow decision reads them.
- **How it reports a failure.** Every failure a change request rests on — a test that failed, a check that failed with
  no test to name, or a probe of the reviewer's own that showed a defect — gets an entry of its own under the numbered
  item it supports, each label on a line of its own: `Failure:` naming it, `Error:` with the relevant error or
  assertion, `Expected:` and `Observed:` where the error alone does not explain it, `Reproduce:`, and `Unavailable:` for
  each diagnostic the reviewer could not obtain and why. A failing test is named by its exact test ID as the runner
  reported it, parameters included, and reproduced by a command that runs that test alone. An ad hoc probe is named by a
  descriptive scenario name and reproduced by a self-contained snippet in a code block with the command that runs it,
  since a command reading unnamed code from stdin, such as `.venv/bin/python -`, reproduces nothing by itself; distinct
  scenarios are distinct entries, each with its own name, error, and reproduction, even where one command ran them all.
  A failure no test ID names — a collection or import error before any test ran, a linter's finding, a crashed command —
  is named by the check that failed and reported with its actual error, never by an invented test ID, and a diagnostic
  that could not be obtained is disclosed rather than guessed, the failure still reported. The entries are findings,
  outside the declaration, and no line of an entry or snippet opens on `VERIFICATION:`, `COMMAND:`, or `EXIT:`, which
  the labels never do: the declaration still lists each command exactly as it ran — a stdin probe as
  `.venv/bin/python -`, once per run — with its own exit status and output, and the published evidence, its provenance,
  and the approval rules read nothing from an entry.

The round (`stages/validating/reviewer.py`) hands every returned verdict to the disposition service
(`stages/validating/review_disposition.py`). What the run declared is read only out of a run that completed, and never
in place of its verdict: commands it ran become a reviewer-reported transaction bound to the subject it was handed and
the full tree of the reviewed head, and a reuse a claim on the evidence it named (`stages/validating/review_claims.py`).
The verdict is persisted as `review_returned_verdict` with that claim and transaction in one guarded commit
(`stages/validating/review_writes.py`) — over the subject resolved again and the pinned comment read behind it, a
verdict of a subject that moved while the reviewer ran being recorded and acted on by nobody, and a report,
pull-request, verdict, or evidence record another road moves after that reading refusing the commit with nothing
written or published — and the transaction is published through the dispatcher's own evidence reconciliation before
either verdict is acted on. A publication that holds or stands down ends the tick with the verdict waiting, as does a
commit GitHub never confirmed; a later tick publishes it and finishes the verdict from the record
(`stages/validating/review_resume.py`) with no second reviewer, usage count, run charge, or round. Evidence that can
never settle — retired, superseded, or bound to a verification context that has since moved — drops the verdict for a
fresh reviewer, and so does a subject that moves while it waits. One the pinned comment has no room to persist, with
the transaction its commands were minted as, is acted on not at all and parks under `reviewer_unrecorded`.

The feedback a change request is persisted with, posted as on the pull request, and handed to its developer's fix prompt
is one text: the reviewer's findings as `workflow/engine/review_findings.py` shows them, formatted only once the
declaration has been read off the run's own message, which nothing rewrites. Every `VERIFICATION:` marker, `COMMAND:`
and `EXIT:` line, the output of each check shown to pass, and a check quoting neither an exit status nor output are set
aside; any other check stays as a sentence naming its command and how it ended, over the output the reviewer quoted,
which is the diagnostic the developer acts on.
The failure entries the reviewer writes beside the declaration are findings, shown as written, snippets included, save
what an entry leaves out (`workflow/engine/review_findings_entries.py`): a `Failure:` line naming nothing, and an error
or a reproduction no label of the entry gives, are said where the entry stands — in place on a blank label, otherwise on
a line added in the entry's own indentation, the error below its name and the reproduction below all its last label
gives — a code block there that nothing closes closed first, so the line added stands outside the reviewer's block. An
entry's labels run to the next `Failure:` line or the next finding — a list item or a heading set out no further than
the entry, or a paragraph set out less — so a later finding's label is never its own, and what it leaves out is said
above that finding, while a label written below the declaration stays the entry's. A label goes on over the lines below
it up to a check's sentence, never past it; and a run of label lines right above that sentence is the lead the
formatting wrote only where it runs as a lead runs over a sentence closing as that one does — over a period, the check
quoting no output, naming nothing and saying no error was recorded; over a colon, giving an error only for a failure
pytest's output reports, named in a code span or as the check's run itself — a label giving nothing never, so an entry
standing there is shown with what it leaves out said too.

Each check shown leads with what failed (`workflow/engine/review_findings_failures.py`), in the entries' own labels, its
command and exit status following as supporting details. Its output is read without the colors a terminal shows it in,
as `--color=yes` prints them, and quoted with them. Every failure pytest's short summary reports there leads, however
many, with the error its summary line gives: a test by its node ID, parameters included, and a subtest pytest
reports as `SUBFAILED` by its test's node ID and pytest's description of it. A parameter may hold the dash that parts an
ID from its message, so the ID is the one a section of the line's run showing that message's exception names — the first
no line took yet, in pytest's order, so tests whose IDs overlap each keep their own — else one pytest titled a section
of that run by, or an entry names whole; otherwise it ends past the first file's name repeated after a `::` with a dash
or the line's end behind it, as a text file's doctest is named, even where that stands in a message, which the ID then
takes in up to there; and with no such name, where a message of pytest's shape may first begin, an `Unavailable:`
line saying where the ID ends is uncertain when a later split could end it too.
A path pytest could not collect leads as that collection, never under a test ID nobody reported, and an `ERROR`
node ID as the setup or teardown whose section its line takes, as a collection where its run says pytest failed
collecting it or its path or was interrupted collecting, or else as an error in its collection, setup, or teardown;
words of a check's own `ERROR` line naming no Python file are no collection unless pytest says so. A collection, setup,
or teardown a section says failed, a test's own section no summary line took — as with `-rN`, or `-rE`, which leaves
failures out — save one a summary line reporting a test that took no section pairs with, as a doctest's does, and a
conftest or a plugin pytest could not load before running any test lead by that section, saying no summary line gives a
test ID; a run pytest refused before running any test — a path it could not find, an argument it could not read — leads
as the check's run itself, with the error pytest printed, unless an entry's error matches that line by the rule below:
a probe may print `ERROR:` and a message too, so that line then leads nothing. Where a summary line carries no error —
pytest
drops it from a line too long for the terminal — the exception the section pytest printed for that failure shows gives
one, each section going to one summary line of its own run, else the error of the entry naming the failure, else a line
saying the summary gave none. pytest's output is read as `workflow/engine/review_findings_pytest.py` and the run
structure under it, `review_findings_pytest_runs.py` and `review_findings_pytest_regions.py`, read it: what pytest
captured from a test, or reported under a heading for what did not fail, leads as no failure of its own, except below
a line there that a test printed and that reads by its shape as pytest's own ending it, as a section title as wide as
pytest's last heading does below a rule titling captured output. Each of
several runs in one check's output leads with its own failures. Otherwise the check leads with each distinct name given
by the entries whose error its output shows whole — ending a line of it, no word running on into its start, so an error
opening another's, `stale` beside `stale report`, backs no run showing only the longer — matched by that error alone,
never by the command or by which scenario printed it, so two runs of `.venv/bin/python -` each lead with the names their
own output matches, the same names where both match the same entries — or with a line
saying no test ID or scenario name was recorded for it. What is found missing is said as such: a check that quoted
no output says no error was recorded, and one whose command is taken to read its code from stdin — by the guess
`review_findings_failures._reads_stdin` makes from the command's words, whatever names its
failures — says, of each entry its output backs that gives no snippet as a code block holding code below its
`Reproduce:` line, that none was recorded for it, whatever the entry names as its command, one entry's snippet being no
other's, and, where no entry backs it, that none was recorded. A lead by entries gives each distinct name one
`Failure:` line and an entry naming nothing none; where no entry its output backs gives a name, the line saying no test
ID or scenario name was recorded stands instead. No lead line opens on a declaration
keyword, and what a lead says is read from the text alone: the evidence, statuses, and
provenance stay those the declaration recorded.

Findings that are a declaration and nothing else read as a sentence saying the reviewer stated none, never as the raw
message they sit in. The transaction keeps every command, exit status, and output exactly, and the formatting decides
nothing: a missing, malformed, stale, failing, or incomplete declaration is disposed of exactly as it would be
unformatted, and no approval rests on what the findings show.

A change request stands without evidence: its failed run is published before its feedback, and it is handed to the one
developer it owes behind that feedback posted and anchored (`stages/validating/review_handoffs.py`), keeping its
record through the relabel to `workflow:fixing` so a tick that stops between the relabel and the launch launches
exactly that developer later rather than paying a second reviewer. The handoff is a guarded commit prepared before the
feedback is posted, so a pinned comment with no room for it posts nothing, and committed behind the post over the
records it was decided on, so another road's write behind that post relabels and launches nobody; a park another road
records -- before the post, behind it, or at the run circuit's charge and start -- is kept for its human, with
nothing posted, relabelled, or launched under it; a later tick takes
a post an earlier one made in the same words, this orchestrator's own, rather than posting the feedback twice -- its
opening line held to the request's round alone, whichever reviewer and round cap it names. An
approval reaches the verify gate, the approval
record, and the squash only on evidence that passed and is current — its own declared run with every command exiting
0, once that transaction has settled on the pull request, or the exact current evidence it reused — either way proved
current again, and either way including every configured `VERIFY_COMMANDS` command exactly as configured
(`stages/validating/unverified_approvals.py`). A missing, malformed, or stale declaration, any declared command that
did not exit 0, a configured command the evidence leaves out or spells otherwise than as configured, or a reuse the
evidence no longer vouches for parks under `reviewer_unverified` instead -- a further command that exited 0 beside
every configured one does not, and under an empty `VERIFY_COMMANDS` any declared run of at least one command, every one
exiting 0, covers the configuration; a bare `/orchestrator continue` buys a fresh reviewer, since the reviewer owes the
evidence. The review caps,
configured-author filtering, report freshness, and the approved versus changes-requested routing are those of every
other round. `tests/workflow/stages/validating/test_evidence_aware_rounds.py` drives each of these through whole ticks.

The final-docs pass behind an approval is the last automated delivery stage, and it verifies the head it completes on
itself rather than buying another review. Where it replies `DOCS: NO_CHANGE` with nothing
to publish, over a head its `docs_settled_sha` receipt does not name, the evidence the approval rests on is
kept only once it proves current again behind the pass (`stages/documenting/retention.py`, through the proof a
reviewer's hand-off takes): the repository and pull request, the published head and the branch, the tested and target
trees, the configured context, the requirements, the settled developer report re-read at its location, and the
applicable review subject, with the artifact re-read on the pull request -- and it has to pass as an approval's must,
every command exiting 0 and every configured `VERIFY_COMMANDS` command among them. An equivalent-tree squash's carry is
kept exactly as it settled -- the commit the checks ran on, the transcript, and the report's own source commit -- so the
pull request never shows a run as one on the squashed head. Evidence that no longer proves is invalidated into history
with the approval it answers for, and the issue goes back to a fresh reviewer rather than on to `in_review`; a reading
nobody could take holds the pass. Evidence that is missing, malformed, edited, or otherwise unproven never counts as
passing: it takes that same road back. A reply over recovered commits publishes them, and is never this shortcut. A
pass that publishes a docs commit -- fresh, recovered, or finished from its `docs_settled_sha` receipt -- is verified
on that commit as the exception below describes and completes into `in_review` with the approval, its evidence, and
its report untouched; a configured run that does not pass on it parks, with nothing offered for merge
(`tests/workflow/stages/validating/test_changed_docs_journey.py`).

The final-documentation exception is the one place evidence answers for a review subject that is not about its own
head, and it is recorded apart from that review
([the completion record](../state-machine/labels-and-state.md#pinned-state)): the approved subject, the settled
report and its source commit, and the evidence the approval rests on stay exactly as they were, and a completion of
the docs pass names the head it was entered on and the head it completed on beside them. That final head is verified
on its own terms (`stages/documenting/final_verification.py`). Unchanged, it is verified by the evidence the
approval rests on, retained with its own provenance -- an equivalent-tree squash's carry still naming the approved
commit as the one tested. Changed, it is verified by a run of the configured `VERIFY_COMMANDS` on exactly that head,
which this orchestrator executes and records as evidence of its own, published by the same reconciliation as every
other transaction as an artifact naming the docs commit as the commit tested and the approved commit as the reviewed
head -- never as a review of the docs commit, and never as a run of any other commit; a run that failed, tested
another commit or configuration, or binds nothing records nothing. Changed under an empty `VERIFY_COMMANDS`, nothing
is required and nothing runs: the completion records that no evidence verifies the final head, which is never read as
a check that passed, and proves only while the configuration stays empty. A completion proves its final head only
while each link proves apart (`workflow/engine/final_docs_proof.py`): the approval, read whole, and its report; the
approval's evidence claim, naming exactly the evidence it was given over the entry head, on the settled report's
publication, branch included, still recorded under the configuration now and its artifact still on the pull request
as it settled, and its review subject still the one the evidence proof's subject guard accepts -- under an empty
`VERIFY_COMMANDS` still the latest evidence with its handoff describing it, since only the run of the final head is
waived, and behind a run of the final head superseded by that run alone; the requirements, the configuration, the
publication, the named evidence as current, bound to the settled report's publication at the final head, and passing
as an approval's must, and the lineage from the approved commit, through any approval squash of the approved review,
to the final head. Its artifact re-reads are asked ahead of the readings an edit or a push would move -- the issue
read afresh for its requirements, then the branch, the report, and the thread -- so one landing while an artifact is
re-read is read too, and an issue that would not read again holds the completion. A completion missing or malformed,
any of those moved or damaged, or a run owed or failed authorizes nothing.

The ready ping `in_review` posts once the head is approved rests on that evidence too, and on nothing less: a docs
stamp on the head and a GitHub approval of it each only qualify the head, and either way the ping waits on the
current evidence proved whole again at the ping itself -- the same binding the docs pass proves, the head it answers
for being the head the ping names -- and on its artifact passing as an approval's must, at least one command, every
one exiting 0, and every configured `VERIFY_COMMANDS` command among them
([the readiness proof](../state-machine/delivery-stages.md#the-readiness-proof-at-the-ping)), taken once more
behind the ping's own checkpoints, with the pinned comment and then the pull request read afresh behind it, the pull
request's state and head the last thing asked before the post. An armed ping the thread never received
takes the same proof before it is posted. Evidence that is missing, failed, incomplete, or
records that nothing ran, under any configuration, never announces readiness, and neither does evidence a push, a
configuration change, an edit of the issue, the report, or the artifact, or a later revision has moved past: the
ping is withheld with nothing posted and nothing written past an arming already landed, and the stage's own
hand-back and drift routes answer what they own. A reading nobody could take, or a pull request merged or closed
while the proof reads, holds the ping the same way.

A final docs pass's completion is the one route that announces a head no review is about. Read whole, it qualifies
exactly the head the pass completed on, and the ping over a comment recording one waits on that completion proved at
the ping instead of the current evidence alone: the approval and the implementation report it covers, which stays
the current report on the docs commit and is never read as stale for it; the evidence the approval's claim names;
the final head's own verification -- the retained evidence, a run of exactly that head current and passing, or
nothing while `VERIFY_COMMANDS` stays empty; and the lineage between them. Its last word asks the evidence the
completion rests on rather than the approval's claim, which a run of the docs commit has superseded, and the ping's
writes are decided on the completion. A docs stamp on a docs commit no completion names, a damaged completion, or
any link of it that moved, a failed or owed run among them, pings nobody.

## Foreground execution and asynchronous command guidance

Every developer and commit-producing prompt — initial implementation, automated reviewer fixes, requirements drift,
PR-feedback follow-up, human-reply resumes, conflict resolution, the documentation pass, both discussion builders, and
the retry prompts — carries one shared foreground-execution note, `_FOREGROUND_ONLY_NOTE` in
`workflow/engine/prompt_notes.py`. Read-only prompts (reviewer, question, and decomposition) do not carry it.

The orchestrator operates under a stateless, one-shot process execution model: an agent session terminates the moment
it finishes responding, nothing continues running between turns, and any subsequent resume launches a fresh CLI
invocation. A background job started during a turn (such as a long-running build, test suite, Miri, or dev server) dies
when the session exits, so its result is never observed.

For agent backends that support asynchronous tool execution — such as Antigravity (`agy`), where commands run
asynchronously when they exceed synchronous execution limits — the note instructs the agent to handle asynchronous
execution explicitly within the same turn:

- Agents must use supported wait/status tools such as `manage_task` to inspect and wait for command completion within
  the current response.
- A `RUNNING` status requires continued polling or waiting within the active turn.
- Ending the response to await an external wakeup notification terminates the AGY session process and cancels the
  running command.

Because `_FOREGROUND_ONLY_NOTE` is defined once in `workflow/engine/prompt_notes.py` and reused across initial
implementation, fix prompts, follow-ups, resumes, and retries, the foreground and asynchronous execution contract
stays authoritative in one place without duplicating instructions across prompt builders.

[question-handler]: ../state-machine/conversation-stages.md#_handle_question-label-question
[discussion-handler]: ../state-machine/conversation-stages.md#_handle_discussion-label-discussion
[delivery-stages]: ../state-machine/delivery-stages.md
[report-transaction]: ../state-machine/delivery-stages.md#the-developer-report-transaction-every-dispatch
