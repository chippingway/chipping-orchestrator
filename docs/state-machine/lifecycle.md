# Label lifecycle diagram

The compact reference for every arc the state machine can take, node by node. It is a summary of the handlers rather
than a second source of truth: where the two disagree, the handler pages are authoritative —
[`delivery-stages.md`](delivery-stages.md) for pickup through the PR loop,
[`conversation-stages.md`](conversation-stages.md) for `question` and `discussion`, and
[`labels-and-state.md`](labels-and-state.md) for the label vocabulary the nodes are spelled in.

```
   Legend: a node is the workflow label the issue carries. `in_review`,
   `question`, `discussion`, `done`, and `rejected` are unprefixed; every
   state the orchestrator drives itself is namespaced `workflow:<tag>`. Route,
   handler, and manifest names below are the bare tag, not a label.
   A park sets awaiting_human=true and keeps the label, with its park_reason
   in parentheses where the stage names one; a hold ends the tick with no
   relabel, and a later tick asks again.

   Forward (single-task happy path):
     (none) ──► workflow:decomposing ──► workflow:ready
            ──► workflow:implementing ──► workflow:validating
            ──► workflow:documenting (final-docs handoff)
            ──► in_review ──► done | rejected

   Every dispatched issue, under its writer claim and ahead of the label's handler (guards in the order asked):
     pinned record admission refuses          ─► hold on every tick, nothing run or written, until a human disposes of
                                                 the record; a human's edit behind the gate's reading abandons the
                                                 handler where it meets the refused record
     a closed owner's late cycle settled, its ─► restart on a fresh cycle: workflow:decomposing (DECOMPOSE=on) or
       `rejected` proved applied, and an         workflow:implementing (off); backlog | paused defer it
       operator has reopened the issue and
       taken the label off
     late cycle a close ended, not cleaned up ─► the closed-owner sweep's ending below, from wherever the owner was left
     awaiting_human +                         ─► hold: every agent run MAX_AGENT_RUNS_PER_ISSUE allows is spent. Work
       park_reason=agent_run_limit, issue        that has ended passes to its terminal; a trusted, bounded /orchestrator
       open                                      add-agent-runs N lifts the park and lets the tick go on to the
                                                 guards and stage behind it, and any other request keeps it
     a split's child whose seed is not what   ─► park (replacement_lineage_unproved) until the split or its recovery
       its receipt owes (the seed hold; not      seeds it; an unparsed pinned comment ─► hold
       asked of done | rejected)
     a live late adjudication under any label ─► the label put back on workflow:decomposing, said once, and nothing
       but workflow:decomposing (a hand          dispatched this tick, whatever stage the new label named; a label
       relabel, or the label taken off)          write that cannot land still stops the dispatch
     developer_report_pending                 ─► the owed report published and settled; a read nobody could
                                                 take ─► hold; what a stage can fix ─► stood down, still owed; PR merged
                                                 or closed ─► retired; a record this build may not act on ─► park
                                                 (report_record_damaged), said once, unless another route's park
                                                 already stands: then it stands down for the handler that answers
                                                 that park, and the damage is announced only once it clears; ended
                                                 work untouched
     verification_evidence_pending            ─► the owed artifact posted and settled; a read nobody could take ─► hold;
                                                 otherwise stood down or retired, never parked
     developer_report_rewrite_debt on         ─► hold; every other label runs, and workflow:validating pays the debt
       workflow:documenting | in_review
     developer_completion pending             ─► applicable ─► finished by the stage its road names, with no developer
                                                 run; proved stale ─► retired, and the handler runs next tick; unproved,
                                                 or a road nothing owns ─► hold; a late revision whose issue
                                                 closed ─► its cycle cancelled; workflow:blocked, workflow:ready, and
                                                 unlabelled issues run as usual
     ancestry names a snapshot ref, or the    ─► ref reclaimed ─► park (late_snapshot_reclaimed); ref under another
       body carries a split's child marker       commit ─► park (late_snapshot_repointed); unreadable ─► hold. Asked of
       its owner vouches for (the reuse          a reopened done | rejected child too, and not of a workflow:decomposing
       guard)                                    issue with a live generation

   Pickup (open issue, no workflow label):
     no pinned comment, author in             ─► workflow:decomposing (DECOMPOSE=on) or workflow:implementing (off)
       ALLOWED_ISSUE_AUTHORS
     no pinned comment, any other author      ─► skipped silently (log only): nothing greeted, pinned, or relabelled
     a pinned comment already on the issue,   ─► stay unlabelled, nothing greeted again; a workflow label applied by
       no restart authorized                     hand drives it, except under a live late adjudication, which the
                                                 guard above puts back on workflow:decomposing

   workflow:decomposing (the initial decomposition; the late adjudication under the same label is entered from the size
   gates below):
     decision='single'                        ─► workflow:ready (the parent itself implements)
     decision='split'                         ─► parent=workflow:blocked (workflow:umbrella when manifest
                                                 umbrella=true); child[i]=workflow:ready if no deps (the dependency
                                                 walk, same tick), else workflow:blocked
     ... over a late lineage it cannot prove or one at its bound, an unsettled snapshot, or a stray ref in a slice
                                              ─► park (replacement_lineage_unproved), nothing created or marked
     split markers, no flip (a crash          ─► recovery adopts, records, and seeds the children, then finalizes as
       mid-split)                                above; what it cannot vouch for ─► park; a child another poller holds,
                                                 or whose record admission refuses ─► hold
     manifest invalid (completed run)         ─► one correction in the same session ─► single / split; anything
                                                 else ─► park HITL
     question / timeout / no session          ─► park HITL

   workflow:ready (every entry, on the issue fetched afresh, before any pickup, consumption, or launch):
     requirements unchanged                   ─► workflow:implementing
     requirements changed, an edit any comparison on the way shows, or a split's child with no baseline
                                              ─► workflow:decomposing, its notice said once
     guarded write refused or unconfirmed, the record edited behind it, or a first pin another pin shadows
                                              ─► hold: nothing announced, relabelled, consumed, or launched
     paused / backlog applied meanwhile, or a ─► stops ahead of the next effect
       relabel back to workflow:blocked

   workflow:blocked (each due dependency poll, open issues only; DEPENDENCY_POLL_EVERY_N_TICKS):
     an edit while waiting, parent or child   ─► nothing hashed, recorded, announced, or rerouted, and the rows below
                                                 still run over it; the release into workflow:ready compares the edit
     a child that waits on its siblings       ─► no-op, nothing written
     all children = done                      ─► parent=workflow:ready; stay while the parent carries paused | backlog,
                                                 while a late split's ledger on it is unsettled, or on a latched close
     any child = rejected                     ─► park HITL on parent
     any child closed without done | rejected ─► the PR-merge finalize retried: merged ─► child=done, otherwise park
       | in_review                               HITL on parent; a child held elsewhere, or whose record admission
                                                 refuses ─► not counted
     dep_graph walk: any workflow:blocked     ─► child=workflow:ready, a paused | backlog child held; a lineage check
       child with all deps = done                that refuses ─► none released, park on parent
                                                 (replacement_lineage_unproved); a child record refused or
                                                 unreadable ─► none released, no park

   workflow:umbrella (each due dependency poll, open issues only; DEPENDENCY_POLL_EVERY_N_TICKS):
     an edit to the umbrella                  ─► workflow:decomposing (the drift reroute, ahead of the walk), the
                                                 children it tracked orphaned by name
     all children = done                      ─► what a late split still owes the remote settled first -- its branch,
                                                 and its snapshot ref once every recorded consumer has ended -- then
                                                 parent=done, issue closed (no implementation); an obligation not
                                                 `reconciled` ─► stay, retried each due poll
     any child = rejected | closed without a  ─► park HITL on parent, the same ledger settled on the way; the issue
       terminal label                            stays open
     dep_graph walk                           ─► as under workflow:blocked

   closed on workflow:decomposing | workflow:umbrella | workflow:ready | workflow:blocked (the closed-owner cleanup
   sweep, on the CLOSED_ISSUE_SWEEP_EVERY_N_TICKS cadence; routed by being closed, not by the label):
     pinned record admission refuses          ─► hold, the observed close kept until a supported record is back
     any late generation                      ─► cycle marked cancelled once; its held pull request released and closed;
                                                 branch and snapshot ref settled by the umbrella terminal's rules; an
                                                 opaque ledger ─► hold with a warning
     nothing left owed                        ─► rejected, the one label the sweep writes; it never spawns or activates
                                                 a child

   workflow:implementing (every clean committed candidate goes through the late size gate before it is published):
     tree not provably clean                  ─► never reaches the gate: a dirty tree parks naming its paths, and one
                                                 `git status` could not report on parks (unreadable_worktree)
     a report that will not record, a completed run that reported nothing, a recovery whose commits no record describes,
       or an unfinished run over an earlier report
                                              ─► park (report_undeliverable), nothing measured, pushed, or opened
     additions <= MAX_ADDED_LINES             ─► push, PR, report ──► workflow:validating; hold while the report is
                                                 still owed; a PR description that does not close the issue and name the
                                                 session ─► park (report_undeliverable)
     additions >  MAX_ADDED_LINES             ─► nothing pushed, no PR opened ──► workflow:decomposing, where the late
                                                 adjudication owns every later tick: its `single` parks the candidate
                                                 for a human's decision, which one trusted /orchestrator
                                                 authorize-oversized <commit> settles; its `split` closes any PR and
                                                 hands the issue to workflow:umbrella with its children
     DECOMPOSE=off with no generation, or a candidate that is late_approved_sha, the published sha, late_exempt_sha
       under an operator's late_override_* for the same commit, or an authorized rewrite of it by the owner that ran it
       (a squash on approval, the base refresh's clean rebase, resolving_conflict's clean replay), fingerprint unchanged
                                              ─► publish unmeasured; any other commit is measured
     a receipt naming this candidate, at this ─► published unmeasured only where the remote agrees: the PR the receipt
       seam (it freezes no PR)                   names, open in this repository, on this branch and that commit, the
                                                 receipt recording no lease; anything short of it ─► park
                                                 (late_measurement_failed), an approved or exempt commit included
     late_exempt_sha nothing authorized, past ─► park (late_unauthorized_exemption), ended by the same
       the ceiling                               authorize-oversized command
     no reading at all                        ─► park (late_measurement_failed), the frozen pair kept and the branch out
                                                 of base sync; a trusted bare /orchestrator continue re-measures that
                                                 pair. An unreachable base ─► hold for three misses in a row, then the
                                                 park
     no commit ever named                     ─► the same park; its bare continue is refused, and guidance resumes the
                                                 dev
     no commit nameable with DECOMPOSE=off, late_approved_sha recorded and the checkout not standing on it, the checkout
       moved after the push, or the tree dirtied around either boundary
                                              ─► park (late_candidate_moved)

   Late size gate on an open pull request (every push from workflow:validating, workflow:documenting, in_review,
   workflow:fixing, or workflow:resolving_conflict; the same questions, counted over what the whole PR would come to):
     additions <= MAX_ADDED_LINES             ─► push onto the branch, leased against the head the entry froze; the
                                                 stage's own arc follows
     additions >  MAX_ADDED_LINES             ─► nothing pushed, the PR left on its head ──► workflow:decomposing (the
                                                 late adjudication, as above); an exemption nothing authorized naming
                                                 the candidate ─► park (late_unauthorized_exemption) instead
     DECOMPOSE=off with no generation         ─► push unmeasured
     a receipt naming this candidate          ─► published without a reading where it names the PR the entry froze and
                                                 that PR stands on the commit; one naming another PR, or a PR standing
                                                 on another head, vouches for nothing ─► the ordinary questions above,
                                                 as for any other candidate
     a receipt group nothing can read whole   ─► park at the gate's own door
     no checkout on this host, tree not provably clean, or the PR unreadable, closed, merged, open on another branch,
       with its head in a fork, or moved off the frozen head
                                              ─► park (late_measurement_failed)
     a pair frozen and never counted          ─► measured ahead of the handler on the next tick; a candidate the
                                                 adjudication split into children owes nothing, and workflow:umbrella's
                                                 handler runs
     work that ended before the gate's reconciliation opened (the issue, or the PR the record names)
                                              ─► the stage terminal: done / rejected
     the PR merged or closed after it, or a   ─► push refused: hold, nothing pushed, relabelled, or announced. A settled
       pr_number unreadable or absent            `discussion` plan PR the record still names is not an ending

   workflow:validating (the review loop):
     CHANGES_REQUESTED                        ─► workflow:fixing, flipped before the spawn (the dev runs with
                                                 stage="fixing"), then:
         ──► pushed fix, or a report alone for a head proved published ──► workflow:validating (++review_round)
         ──► a report whose head nothing could prove, a commit with no usable report, or a checkout it cannot publish
              from ─► park (report_undeliverable) on workflow:fixing
         ──► a crash past the report's write ─► the next fixing tick finishes that round ──► workflow:validating
         ──► timeout / no commit / dirty / push fail ─► park on workflow:fixing, which owns the awaiting-human cycle
     awaiting-human resume, drift, or         ─► stay (++review_round; no round where an in_review hand-back already
       transient-recovery push                   reset the budget, for a drift report with no commit, or where a
                                                 recovered push's is already counted or on its report's record)
     a developer report still owed            ─► hold review until the report settles. Bind it when the receipt
                                                 and checkout prove publication. Retry temporary failures silently
                                                 on a later tick. Park (report_undeliverable) only when no retry
                                                 can settle the report
     developer_report_rewrite_debt (a head an ─► paid by a published report of that head, and the reviewer runs; else
       orchestrator rewrite published)           the developer resumed for that report alone; a run that brings
                                                 none ─► park under the reason its own ending earns (a question,
                                                 a silent exit, an unfinished command), with the flag
                                                 developer_report_owed set beside that reason, never as one; a
                                                 REPORT: VERIFIED in answer ─► park (report_undeliverable)
     the settled report unusable as the       ─► no reviewer, park (report_undeliverable); a thread that moved past the
       review subject                            handover ─► hold, and the next tick's drift check resumes the developer
     APPROVED of the subject still standing,  ─► workflow:documenting (final docs); a report or issue edited, or the
       verify ok, squash ok                      head pushed, while the squash runs ─► hold for a fresh reviewer or the
                                                 drift check
     squash failure                           ─► park HITL, no relabel
     MAX_REVIEW_ROUNDS exhausted              ─► park HITL

   workflow:documenting (the final docs pass):
     DOCS: NO_CHANGE with nothing published   ─► the approval's evidence proved current ──► in_review; refused ─► that
                                                 evidence retired ──► workflow:validating for a fresh reviewer; a
                                                 reading nobody could take, or a PR found merged or closed ─► hold
     a docs commit published                  ─► run VERIFY_COMMANDS on that commit. Record executed with passing
                                                 evidence, or unconfigured if VERIFY_COMMANDS is empty (no checks
                                                 or new evidence) ──► in_review, no reviewer or report refresh.
                                                 A failed run or a run that binds no evidence ─► park
                                                 (verify_failed / verify_unrecorded). A run on another head,
                                                 no room, or no readable lease ─► hold
     a completion that landed with its        ─► in_review, nothing run or written
       relabel lost

   workflow:implementing / workflow:validating / workflow:documenting (the PR-state terminals, asked at entry, ahead of
   every gate, push, and spawn; workflow:implementing asks its two behind the plan-PR question):
     on workflow:implementing, the recorded   ─► neither PR terminal, merged or closed: the tick carries on to the
       PR still the `discussion` plan            stage, so merging an agreed design does not finish the issue
       (discussion_plan_path standing, or
       its head still discussion_plan_sha)
     pr merged externally                     ─► done (external merge)
     pr closed unmerged                       ─► rejected
     issue closed, PR also closed             ─► rejected (+ branch cleanup)
     a PR fetch that failed                   ─► the tick carries on to the stage; workflow:implementing with
                                                 discussion_plan_sha recorded ─► hold

   in_review (orchestrator never merges; merged arc always external):
     pr merged externally                     ─► done (close + cleanup)
     pr closed unmerged                       ─► rejected (close + cleanup)
     issue closed manually, PR open           ─► rejected (no branch cleanup; operator may salvage)
     fresh PR feedback on any of the four     ─► workflow:fixing (no debounce wait, no dev spawn here)
       comment surfaces
     a stale approval: a report owed, a current report the approval did not cover, the approved one edited or removed,
       or the handoff marker an ACK left
                                              ─► workflow:validating (review_round=0); a location nobody could
                                                 read ─► hold, no ping
     user-content drift (pushed, ACK, or a    ─► workflow:validating (review_round=0; no docs hop)
       report with no commit)
     mergeable, final docs complete or GitHub-approved current head, no human CHANGES_REQUESTED, head SHA not yet
       pinged, and current passing evidence of the head (or the docs completion naming it) proved at the ping
                                              ─► HITL ping (no relabel, awaiting_human stays false); refused or
                                                 unread ─► no ping
     unmergeable                              ─► park (unmergeable); a subsequent human comment ──► workflow:fixing

   workflow:fixing (set by in_review on PR feedback, which records pending_fix_at, or by validating on
   CHANGES_REQUESTED; terminals mirror in_review):
     pr merged externally / closed unmerged   ─► done / rejected
     new feedback on any of the four          ─► the dev resumed on the batch: a pushed fix, or its report once
       surfaces, past                            published ──► workflow:validating (review_round=0 on the in_review
       IN_REVIEW_DEBOUNCE_SECONDS                route, +1 on the validating route; no docs pass); a non-actionable ACK
                                                 on the in_review route ──► in_review; a launch nothing invoked, a
                                                 shutdown kill, or a live pause ─► hold, the same batch re-fed
     nothing left to act on                   ─► any commit stranded on disk pushed, its report bound if it lands,
                                                 then ──► workflow:validating; a report still owed ─► hold, then park
                                                 (report_undeliverable) once nothing left can end the wait; a branch the
                                                 probe could not place ─► park (stranded_unproved), asked again each
                                                 quiet poll
     a push above that the late size gate     ─► an oversized candidate handed to the adjudication is already on
       stops                                     workflow:decomposing; any other answer of that gate (a park or a
                                                 hold, as under the late size gate above) stops the bounce and
                                                 relabels nothing: the issue stays on workflow:fixing
     a transient park whose retry answered    ─► workflow:resolving_conflict; a retry that answered unsettled ─► the
       stuck, over a worktree listing no loose   park stands
       path and behind base, or level with it on another head than the PR's
     any other awaiting-human park with no    ─► stay parked; a push_failed park with a report still owed is retried
       new feedback                              silently

   workflow:resolving_conflict (entered by an operator relabel, by the base-sync flow on actual rebase conflicts, or by
   the fixing worktree-drift breaker above; capped by MAX_CONFLICT_ROUNDS):
     clean rebase with HEAD moved, conflicts the resumed dev resolves, an ahead-of-remote branch recovered, an
       awaiting-human resume, or a drift fix
                                              ─► push ──► workflow:validating (++conflict_round)
     base up-to-date no-op                    ─► workflow:validating (++conflict_round, no push)
     already on base, ahead of and behind     ─► the recorded head ─► force-publish ──► workflow:validating
       the PR branch                             (++conflict_round)
     any other branch behind the PR branch    ─► park (diverged_branch), save one a record this stage left accounts for
     any pushed content update above, past    ─► nothing pushed, no round counted ──► workflow:decomposing; the
       MAX_ADDED_LINES                           settlement handed back ──► workflow:validating for the recorded round
                                                 (++conflict_round)
     drift ACK / drift question park          ─► stay: the rebase is unfinished, and the next tick re-enters the label
     conflict_round >= MAX_CONFLICT_ROUNDS    ─► park awaiting human
     pr merged externally / closed unmerged   ─► done / rejected (terminal)

   question (operator-applied; no automatic in/out transitions; base sync skipped while the label stands):
     fresh spawn                              ─► DECOMPOSE_AGENT runs read-only in the issue-N worktree and posts its
                                                 answer; park (question_answer)
     human reply                              ─► locked session resumed, follow-up posted, park again
     commits / dirty / timeout                ─► park (question_commits / question_dirty / question_timeout), worktree
                                                 kept
     agent silent                             ─► park (question_silent), worktree torn down
     issue closed                             ─► done, cleanup (terminal)
     relabel to workflow:implementing         ─► implementing's guard: clean worktree and branch ─► question park
                                                 dropped, dev resumed; dirty, or the branch has commits ─► park
                                                 (question_unsafe_relabel)

   discussion (operator-applied; nothing routes in, and the only automatic ways out are the terminals: the verdict on
   the plan PR, and a close of the issue before one exists):
     first tick                               ─► the decomposer agent opens the design discussion in the issue-N
                                                 worktree; park (discussion_response), worktree preserved
     agent commits the agreed plan alone      ─► pushed, the plan PR found or opened; park (discussion_plan_published),
                                                 label kept
     agent commits anything else, a deleted plan or an unreadable worktree included
                                              ─► park (discussion_plan_invalid)
     push fails                               ─► park (discussion_push_failed); a reply retries the publication
     plan committed by a round that recorded  ─► park (discussion_plan_unattributed)
       no session
     agent timeout / dirty tree after the run ─► park (discussion_timeout / discussion_dirty / discussion_silent)
       / agent silent
     paused mid-run                           ─► nothing published; the next tick classifies by the pre-spawn round SHA
     on entry, HEAD moved off the recorded    ─► judged without spawning: the agreed plan taken to the ended round's own
       round SHA, that round still open          publication and its parks, anything else ─► park
                                                 (discussion_plan_invalid)
     on entry, a dirty / unreadable tree      ─► no spawn; park (discussion_stranded / discussion_unreadable_worktree)
     plan-shaped commit under a park, with no ─► park (discussion_commits)
       round open and no recorded tip
     recorded tip the branch has moved off,   ─► park (discussion_stale_publication), once; a branch back at the round's
       with no decided or amended PR for it      anchor, once the remote is not found carrying that commit ─► the marker's
                                                 removal staged, saved only if the tick goes on to write, and the
                                                 ordinary reply gate below asked
     a resumed round paused or cut short      ─► taken up by the next tick that finds a trusted reply unread, as the
       after committing the plan, with no        one that opened the round still is, and HEAD off a recorded round SHA,
       recorded tip                              with no new round; a round SHA recorded empty, HEAD having been
                                                 unreadable as the round opened, shows no move ─► another round
     a recorded tip under a park other than   ─► taken up by the next tick with no reply; no new round where that ends
       discussion_push_failed                    the tick, which the reset above does not
     parked by discussion, no reply           ─► hold: no agent, no comment, no write
     parked by any other stage                ─► the first round opens anyway
     plan PR recorded and still open, or not  ─► hold: the label stays, which keeps a closed issue in the closed-issue
       fetchable                                 sweep until the PR resolves
     plan PR merged                           ─► done, issue closed, cleanup
     plan PR closed without merging           ─► rejected, issue closed, cleanup
     the plan's own PR found already decided  ─► its number recorded with no push and no park; the terminal above
       at publication                            finishes the issue next tick
     issue closed with no plan PR recorded    ─► the plan's PR looked up: decided ─► finalized as above; open ─► hold;
                                                 none ─► rejected, no teardown
     relabel to workflow:implementing         ─► implementing's guard: clean worktree and a branch still at the round's
                                                 recorded SHA ─► discussion park dropped, dev resumed; dirty, or a moved
                                                 or uncertified branch ─► park (discussion_unsafe_relabel)
     human relabel                            ─► done | rejected

   any stage ──► [park: awaiting_human=true]
                       (timeout, dirty tree, question, push fail, unknown verdict, max rounds, retry budget
                        exhausted, failed checks, conflict-rounds exhausted, invalid manifest)
                 wait for new human comment ──► resume locked session (backend + args)
                 except a spent spawn budget under decomposing or implementing (three holds: the initial
                 decomposition, the late adjudication under the same label, and implementing):
                   no reply resumes it ──► held, keeping the manifest, children, session, commits, and PR,
                                           until a trusted /orchestrator continue renews the budget for
                                           one fresh spawn (a fresh conversation)
```
