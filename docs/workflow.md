---
description: >-
  The agent role each stage spawns, what its prompt grants and forbids, and how the DEV_AGENT, REVIEW_AGENT, and
  DECOMPOSE_AGENT specs are parsed and pinned.
---
# Agents — roles and command specs

Read [Contracts and invariants](contracts.md) for the project-wide agent, review, and human-control rules.

This area documents who runs an issue: which stage invokes which agent role, what that role's prompt grants and
forbids, how the role command specs (`DEV_AGENT` / `REVIEW_AGENT` / `DECOMPOSE_AGENT`) are parsed, and how the spec an
in-flight issue runs under is pinned for the life of its session. Label semantics, transitions, and per-handler
behavior belong to [`state-machine.md`](state-machine.md).

## The pages in this area

- [`workflow/roles.md`](workflow/roles.md) — the three roles and the stages that spawn each one, where a handler and
  its spawn live, and the session-reuse rules per role; the lifetime agent-run ledger every role spends from and the
  counters that reset without returning a run; the size gate every clean committed candidate passes before it is
  published, with the exemption an authorized settlement earns; the late adjudication of an oversized committed
  candidate, from what it is asked and may answer to the order a cleared `split` runs in and what a human's edit
  changes while the candidate is frozen; and the local verify gate that is a stage step rather than a role.
- [`workflow/conversations.md`](workflow/conversations.md) — the two operator-applied conversation labels: what the
  `question` and `discussion` prompts grant and forbid, what a round may leave behind, the plan PR a confirmed design
  earns, the tracked-repository awareness block the working-agent prompts carry, the report contract every
  developer prompt teaches with the reader of its outcomes, the verification contract every reviewer prompt teaches
  with what its declaration earns and the entry each failure it reports takes, and the shared foreground execution
  guidance for asynchronous commands.
- [`workflow/command-specs.md`](workflow/command-specs.md) — the spec grammar, backend selection and `CODEX_BIN` /
  `CLAUDE_BIN` / `AGY_BIN`, worked examples, and what pinning a spec buys.

For the higher-level design (multi-repo dispatch, push hardening, agent subprocess shape), see
[`architecture.md`](architecture.md). For the audit event log and analytics sink, see
[`observability/event-streams.md`](observability/event-streams.md); for the usage parser over them, see
[`observability/usage.md`](observability/usage.md), and for the map over every observability surface,
[`observability.md`](observability.md). For env vars and the operator runbooks beside them, see
[`configuration.md`](configuration.md). For the user-facing summary, see [`../README.md`](../README.md).

Stage and label names are spelled apart across this area as they are in
[`state-machine/labels-and-state.md`][workflow-labels]: a bare tag names the **stage** — the handler, the subpackage
under `orchestrator/workflow/stages/` holding it, and the identifier a session's analytics row is attributed to —
while `workflow:<tag>` is the **wire label** the GitHub issue carries. `in_review`, `question`, `discussion`, and the
`done` / `rejected` terminals were never namespaced, so those read the same on both sides.

## Roles at a glance

- **Decomposer** — `DECOMPOSE_AGENT` (default `claude`), spawned by the decomposing, question, and discussion stages,
  each of which pins its own session per issue. A parked initial decomposition resumes that session on a trusted
  reply, measured against what the park had already read, and spawns fresh only on an edit to the title, the body,
  or a comment the park had read. A completed run's manifest the parser refuses resumes the session once, unasked,
  under its pinned command with the exact error, for one complete corrected manifest; that correction earns none of
  its own.
- **Implementer / dev** — `DEV_AGENT` (default `claude`), spawned by implementing and resumed by documenting,
  validating, fixing, and conflicts; locked per issue after the first spawn.
- **Reviewer** — `REVIEW_AGENT` (default `codex`), spawned fresh by validating every round, so the current config
  always wins, and handed the developer report the pull request carries, quoted whole in its prompt. It requests
  changes only for findings that block the issue, and lists the rest under a `Follow-ups:` heading that does not
  change the verdict.

The defaults (`claude` decomposes, `claude` implements, `codex` reviews) require those two CLIs; both need to be
authenticated on the host before the orchestrator starts. Per-role detail:
[`workflow/roles.md`](workflow/roles.md#the-three-roles).

## The size gate and the late adjudication

Every clean committed candidate the implementing stage publishes, and every one the shared publication pushes onto a
pull request the remote already carries, passes the size gate first; the authorized settlement and the discussion
stage's plan push go around it. A commit a record already decided about (an authorized exemption, the gate's own
approval, a publication its pull request already carries, or a workflow rewrite granted a permit to carry the exemption
over) publishes without a reading, and so does new work under `DECOMPOSE=off`. The crash recovery of a rewrite push its
permit still licenses asks that permit alone and hands a refusal back unmeasured; an approval left beside an outstanding
permission re-asks the permit, and a refusal there falls through to measurement. Any other candidate is measured: a
count already recorded for it is acted on against the threshold recorded beside it, a pair already frozen and not yet
counted is counted against its recorded threshold, and otherwise a fresh pair is frozen and its added lines counted
against `MAX_ADDED_LINES` as read then. One strictly past the ceiling is held unpublished and routed to
`workflow:decomposing`, where a read-only decomposer adjudicates it: a `split` cuts children from a snapshot of the
candidate and supersedes its pull request, a `single` parks for a human, and a `question` asks one. An adjudicated
candidate that stays oversized publishes unsplit only on an operator's `/orchestrator authorize-oversized <commit>`,
under an exemption naming that commit alone, and an oversized commit an exemption names with no authorization behind it
is parked for that command rather than adjudicated again. What the gate measures, what an adjudication is asked and may
answer, the owner read a finished run passes, what each verdict earns, the order a cleared split runs in, and what a
human can still change while the candidate is frozen:
[`workflow/roles.md`](workflow/roles.md#the-size-gate-a-committed-candidate-passes).

## Question stage — read-only Q&A on the `question` label

The `question` workflow label is operator-applied: there are no automatic transitions in or out. `_handle_question`
runs the configured `DECOMPOSE_AGENT` backend in the issue's per-issue worktree with a read-only prompt that forbids
modifying, committing, or pushing files, posts the answer as a comment pinging `HITL_HANDLE`, opens no PR, and answers
human replies under the pinned `question_agent`, resuming `question_session_id` where one is recorded. A read-only
violation parks awaiting human and preserves the worktree; closing the issue flips it to `done`. Full contract:
[`workflow/conversations.md#question-stage`](workflow/conversations.md#question-stage). Per-`park_reason` semantics:
[`state-machine/conversation-stages.md#_handle_question-label-question`][question-handler].

## Discussion stage — architecture discussion on the `discussion` label

The `discussion` label is operator-applied like `question` and reuses the decomposer's backend to explore a design as
a tree, closing each round with numbered questions a human can answer or overrule by number. It is read-only in the
same way up to one point: once a human confirms on the thread that they and the agent understand the design the same
way, the agent may commit `plans/issue-<number>.md` alone, and the stage publishes that file as a plan pull request
whose verdict is the issue's ending — merged is `done`, closed unmerged is `rejected`. Full contract:
[`workflow/conversations.md#discussion-stage`](workflow/conversations.md#discussion-stage). Publication, recovery, and
park semantics:
[`state-machine/conversation-stages.md#_handle_discussion-label-discussion`][discussion-handler].

## Tracked-repos awareness in working-agent prompts

When the orchestrator drives more than one repo (`REPOS`) and `EXPOSE_TRACKED_REPOS` is on (the default), the
reasoning-prompt builders prepend a compact, read-only awareness block naming the *other* repos this process tracks
and where their durable checkouts are. The framing is stage-neutral, so it never widens what the surrounding prompt
granted, and a single-repo host gets no block and zero added tokens. Which builders embed it and what the block
contains:
[`workflow/conversations.md#tracked-repository-awareness-in-working-agent-prompts`][tracked-repos]. Disclosure
analysis: [`security.md#cross-repo-awareness-disclosure-expose_tracked_repos`][disclosure].

## Commit-subject contract in commit-producing prompts

Every prompt whose agent may author a commit subject — the initial implementation, an automated-review fix, the final
docs pass, a requirements-drift resume, PR feedback, both discussion rounds, a late revision, the human-reply resume,
and the bare-continue retry — teaches one subject contract: read `git log --oneline -20` and mirror whatever style
that repository's own recent history uses, as a single short imperative line with no body and no trailer. The
` (#N)` suffixes in that history are publication metadata rather than style, so the agent writes the descriptive
subject alone, never copies the tracked issue's number into one, and leaves the pull request reference to the
orchestrator, which under `PR_REF_IN_SUBJECT` (default on) ends every subject it publishes in that reference and
takes the tracked issue's own back off the line. The conflict-resolution prompt and the
conflict stage's bare continue carry no subject contract at all: that agent finishes an in-progress rebase and
authors no subject. Where each prompt carries it, and why the bare developer resumes restate it:
[`workflow/conversations.md#the-commit-subject-contract-in-commit-producing-prompts`][commit-subject].

## Developer report contract in developer prompts

Every prompt a developer can finish work on — the initial implementation, an automated-review fix, a requirements-drift
resume, PR feedback, a human-reply resume, a late revision against a human's guidance, a rewritten head's report
refresh, the bare-continue retry, and the AGY command recovery — teaches one report contract: the developer writes the
complete, current report, and the orchestrator publishes it as routine work that needs no permission. The report covers
the final change, its rationale, and unresolved risks, and leaves out verification sections, command inventories, and
run-result summaries; the prompt asks the developer to keep it at or below 4,000 characters. That budget and scope are
prompt guidance, and publication preserves the public report body verbatim. A report that needs no repository change
needs no commit, and finished work ends on exactly one outcome — either the report between `REPORT: READY` and
`REPORT: END` lines or a `REPORT: VERIFIED <location> <revision>` line naming a report already on the pull request.
The report may not contain this orchestrator's receipt prefix anywhere, and a report the orchestrator refuses to record
publishes nothing and parks with a notice naming which refusal it was; the reply's resume brings the corrected report
with no new commit ([the report contract][report-contract]).

An outcome is read only out of a run that completed. The initial implementation delivery records it before the size
gate and the push (`workflow/engine/report_delivery.py`), binds it to the pull request and commit the code reaches, and
publishes it there before the issue may move to `workflow:validating`. Every road of the fix loop on an open pull
request acts on one as well — a requirements-drift resume, a reviewer-requested round, and the human-feedback round
`in_review` routes to `workflow:fixing` — and the reviewer waits until the pull request carries the report. So does the
report refresh `workflow:validating` runs, before any reviewer, for a head this orchestrator's own push rewrote (a
claimed `developer_report_rewrite_debt`), with one exception to the two outcomes: that prompt asks for a fresh
`REPORT: READY` block alone and refuses `REPORT: VERIFIED`, since the report already on the pull request is about the
head the rewrite replaced, so a developer answering with one is parked. The docs commit a final-docs pass publishes
owes no report on its own.

Each reviewer is handed the report re-read where it settled, and what it approves is recorded as
`review_approved_subject`, so a report that changes on an unchanged head goes back to a fresh reviewer rather than
riding an earlier approval; an approval missing that record or the `review_approved_evidence` claim beside it covers
nothing ([`state-machine/labels-and-state.md`](state-machine/labels-and-state.md#pinned-state)). The additive
`developer_report_*` pinned records carry the report and the publication transaction it is bound into across a process
that dies mid-way: [the developer-report transaction][report-transaction] (`workflow/engine/report_transaction.py`)
reconciles an outstanding transaction ahead of every stage handler, and a finished return kept whole as one
`developer_completion` capture is decided ahead of every stage handler too
([captured-completion recovery][captured-completion]), so a live hold or a lost write cannot discard the report. Full
contract:
[`workflow/conversations.md#the-developer-report-contract-in-developer-prompts`](workflow/conversations.md#the-developer-report-contract-in-developer-prompts);
the whole lifecycle in one place — ownership, identity and location, ready versus verified, the evidence, recovery,
review-subject freshness, and the round each road spends:
[`workflow/conversations.md#the-developer-report-lifecycle`](workflow/conversations.md#the-developer-report-lifecycle).

## Reviewer verification contract in reviewer prompts

Every reviewer is handed, beside the complete current developer report, the workflow verification evidence current for
exactly its subject — quoted whole under the revision a reuse names, and never evidence about another head, report, or
requirements revision — with the configured `VERIFY_COMMANDS` or the plain statement that none are configured. It
closes on a declaration above its verdict: the commands it ran on the reviewed head, or the exact evidence revision it
reused. The orchestrator publishes that evidence itself, so a reviewer with valid evidence for the current tree does
not ask for a SHA, count, or command to be copied into the pull request; failed checks, missing verification,
inaccurate claims, and evidence about another subject stay actionable. Every failure a change request rests on gets an
entry of its own under the finding it supports, opening on its name and giving the error and a reproduction, and the
feedback the request is posted as leads each failed check with what failed, or says nothing names it.

The verdict is persisted before its evidence is published or the verdict acted on, so a retry reruns no reviewer, and
an approval without settled, passing evidence covering every configured command parks under `reviewer_unverified`
rather than reaching the approval arc. The ready ping that tells a human the pull request is ready rests on that
evidence as well: on either ordinary route to it, a docs stamp or a GitHub approval, the current evidence is proved
whole again at the ping and has to pass with every configured command covered, a record that nothing ran never
counting. A final docs pass's recorded completion is the one exception: it qualifies exactly the head the pass
completed on, and the ping over it waits on that completion proved whole instead. Full contract:
[`workflow/conversations.md#the-reviewer-verification-contract`][reviewer-verification].

## Foreground execution and asynchronous command guidance

Every developer and commit-producing prompt carries one shared foreground-execution note (`_FOREGROUND_ONLY_NOTE` in
`workflow/engine/prompt_notes.py`); read-only prompts (reviewer, question, decomposition) do not carry it. Under the
orchestrator's stateless, one-shot process execution model, an agent session terminates immediately upon responding, so
background jobs die with the session and are never observed. For agent backends that support asynchronous tool execution
such as Antigravity (`agy`), the note instructs the agent to use supported wait/status tools such as `manage_task` to
wait within the current response, treat a `RUNNING` status as requiring continued polling or waiting, and avoid ending
the response to await a notification, which terminates AGY and cancels the command. Contract details:
[`workflow/conversations.md#foreground-execution-and-asynchronous-command-guidance`][foreground-guidance].

## Examples

Any of the lines below is a valid value for any of the three role env vars; the full set, including the codex quoting
rules, is in [`workflow/command-specs.md#examples`](workflow/command-specs.md#examples).

```dotenv
DEV_AGENT=claude --model claude-opus-4-7 --effort high
REVIEW_AGENT=codex -m gpt-5.5-codex -c 'model_reasoning_effort="high"'
DECOMPOSE_AGENT=claude
```

## In-flight session lock — pinned full spec until the session ends

The parsed spec is persisted to pinned state as the durable identity of a **session**, and the pin is the full spec —
backend AND args — so a mid-flight resume cannot lose the model / reasoning-effort the session was started with. The
lock is per pin, not per issue: `dev_agent` is written before the first dev-side run and read by every later dev-side
resume for the life of the issue, while `decomposer_agent`, `question_agent`, and `discussion_agent` are each seeded
from `DECOMPOSE_AGENT` on their own first spawn. So a flip reaches any spawn that has no pin to read yet and never a
session that has already pinned one. A dev conversation retired as failed (`dev_session_retirement`) keeps that pin
too: the fresh conversation replacing it runs the same `dev_agent` command
([session lifecycles](workflow/roles.md#session-lifecycles)). The reviewer is spawned fresh every round, so
`REVIEW_AGENT` takes effect on the next validating tick. Per-role keys, the resume path, and the plain backend specs
that pin no arguments: [`workflow/command-specs.md#in-flight-session-lock`][session-lock].

[commit-subject]: workflow/conversations.md#the-commit-subject-contract-in-commit-producing-prompts
[tracked-repos]: workflow/conversations.md#tracked-repository-awareness-in-working-agent-prompts
[disclosure]: security.md#cross-repo-awareness-disclosure-expose_tracked_repos
[session-lock]: workflow/command-specs.md#in-flight-session-lock
[workflow-labels]: state-machine/labels-and-state.md#workflow-labels
[question-handler]: state-machine/conversation-stages.md#_handle_question-label-question
[discussion-handler]: state-machine/conversation-stages.md#_handle_discussion-label-discussion
[foreground-guidance]: workflow/conversations.md#foreground-execution-and-asynchronous-command-guidance
[reviewer-verification]: workflow/conversations.md#the-reviewer-verification-contract
[report-contract]: workflow/conversations.md#the-developer-report-contract-in-developer-prompts
[report-transaction]: state-machine/delivery-stages.md#the-developer-report-transaction-every-dispatch
[captured-completion]: state-machine/delivery-stages.md#the-captured-completion-recovery-every-dispatch
