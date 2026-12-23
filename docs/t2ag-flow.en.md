# T2AG 0.5.0rc1 Functional & White-Box Flow Atlas

> **What lives here**: The complete end-to-end visual atlas of T2AG — mapping first-run onboarding, cold/warm session recovery, dual-mode single-step teaching, class-start mistake retests, incremental session-close refresh, three-stream tri-host passive token attribution, **multi-chain compounding loops with method supersession, the four-line gate graph with three-tier skill governance**, and **`0.3.4` verifiable science Fold Atlas labs, 4D comprehension ruler, protected AR sidecars, and 34-check Doctor semantics** in nine uniform character diagrams (a learner instance also renders its companion atlas at `50_skills_and_rules/flow-atlas.md` via `notebook`).
> **Who writes & reads**: Maintained alongside the runtime source; written primarily for learners who want full transparency over their own learning system, and used by developers and agents to trace what the program does under the hood.
> **When to come here**: Come here whenever you want to see the whole loop at a glance — how `handout_guided` differs from `stepwise_qa`, how decaying debt loops differ from calibrating accumulation loops, or how the four-line gate graph and three-tier skill protection work.

[中文全景流程图谱](t2ag-flow.zh.md) · [English User Guide](user-guide.en.md) · [Reusable Task Loops](task-loops.md) · [Structure Guide](structure.en.md) · [Instance Layout](instance-layout.en.md) · [Package Root](../README.md)

> This file is a derived white-box view of the operating protocol ([runtime-entry.md](runtime-entry.md) and `entry-*.md`) and the five runtime subpackages. It legislates nothing on its own; on any discrepancy, the executable gates and protocol chapters govern.

**All diagrams use plain-text character figures (` ```text ` fences).** Flow diagrams encode **intent, gate order, and authority boundaries**: character figures look identical in a terminal, code editor, Git diff, and offline HTML guide with zero rendering dependencies.

Character figure notation: `●` start · `▼` action · `◇` decision · `├─ └─` branch exit · `◉` end · text after `·` notes what the program does at that step.

---

## Diagram 1 · First-Run Onboarding & Plan Confirmation

<!-- FLOW:first_run -->
```text
● Point at a brand-new target instance directory (never re-run init on an existing learner instance)
│
▼ init --language en|zh       · Create three-stream genesis journal, _store layout, default teacher T001,
│                               non-overridable guardrail overlay, and default Anki deck config
▼ Check identity & home       · Confirm no active courses exist; enter first-run onboarding
│
◇ One natural conversation: goals + materials + preferences · Pause A: every field is optional
│  └─ Unanswered items ─→ record not_provided or label explicit plan assumptions; never pose defaults as facts
│
▼ Reflect captured facts & assumptions · Open no second questionnaire
▼ Present the complete editable reference plan · Explain Course Type (Mastery / Project / Praxis),
│                                                learning mode, default teacher T001, and schedule
│
◇ Confirm, revise, or decline the plan? · Pause B: decision belongs entirely to the learner
│  ├─ Revise  ─→ update parameters and present the complete revised plan
│  ├─ Decline ─→ record the declined plan in history; create no courses
│  └─ Confirm ─→ proceed to atomic setup (no third confirmation pause)
│
▼ Commit courses, opening activities & active group · e.g. course MATH101 + group G01 on transactions.jsonl
▼ Run notebook to render the nine domains           · root README.md, memory.md, and all nine domains (following the instance’s saved directory layout)
│
◇ Does doctor report 0 FAIL?
│  └─ No ─→ repair state first; open no new classroom content
│
◉ Show only the course, mode, and first step · Hide internal object versions and enter Diagram 2
```
<!-- /FLOW:first_run -->

**Under the hood**: `core/dualchain_migration.py` and `domains/student/teachers.py` initialize `transactions.jsonl`, `governance.jsonl`, and `telemetry.jsonl` atomically with `T001` and the 7 non-overridable anti-spoiler and emotional-safety rules. Preconditions run before any publication, so a failed setup never leaves half a course on disk.

---

## Diagram 2 · Cold/Warm Session Recovery & Source Gate (with Continuation Orientation)

<!-- FLOW:recovery_and_source -->
```text
● Learner opens a conversation (e.g. "Continue MATH101", or simply "Class")
│
◇ Did the learner say only "Class" without specifying intent?
│  └─ Yes ─→ ask briefly first: continue from the saved stop or review? Wait for their choice
│
▼ Parse runtime/installation.json → run resume <course> [--session <sid>]
▼ core/journal replays incrementally from checkpoint. projections/resume_floor assembles recovery context:
│  ├─ teaching_floor (non-truncatable): effective teacher core rules + top-pinned personal_taboos + body_delivery guide
│  ├─ current_criterion: inline frozen rubric for the active block so cross-session grading never misses criteria
│  └─ pacing_reference: historical completed-lesson block counts and body sizes for pacing calibration
│
◇ Warm same-session continuation or cold new-conversation recovery?
│
├─ [Branch A: Warm Same-Session Continuation (same_session == True)]
│  ├─ Reuse the already-read, unchanged textbook Scope within this continuous conversation
│  ├─ Keep long preference/presentation prose as on-demand pointers to save context budget
│  └─ Need a genuinely new block inside this unchanged Scope? ─→ call lesson.prepare_next without restarting session
│
└─ [Branch B: Cold Cross-Session Recovery (same_session == False)]
   ├─ Earlier tickets and scans never carry over across conversations
   ├─ If opening_confirmed == True and the lesson is still ongoing:
   │  └─ Read continuation_orientation (completed block titles + current position + handoff prompt)
   │     ─→ Teacher first gives a warm 2–3 sentence orientation (last stop, current tree position, and why any
   │        class-start retest triggered) instead of dropping a cold bare question
   └─ If the active activity is a textbook Lesson:
      ▼ Execute the in-session LessonScope page-evidence gate (prepared snapshot != current scan != taught coverage)
      ├─ Layout-critical or unflagged page ─→ must consume the full-page rendered image (PNG)
      ├─ Learner-confirmed plain-text page ─→ consume verified_text
      ├─ Missing block versions or coverage → read preparation-dependencies ACTIVITY → inspect changed pages
      └─ Source-slicing hard check: whenever verified_text and a full-page scan PNG coexist, run source-edition-check RECEIPT
         before drafting blocks to verify section headings, worked-example numbers, and theorem order (enforced on new preparation.create;
         unchanged same-Scope work reuses saved receipts)
         Check pages together → draft independent questions in parallel → teacher review → act --batch → update versions from receipt
│
◉ Classroom is learning-ready · Proceed to Diagram 3 (classroom loop) or Diagram 4 (class-start retest gate)
```
<!-- /FLOW:recovery_and_source -->

**Under the hood**: `projections/resume_floor.py` extracts the active teacher's core clauses and pins the learner's personal communication boundaries (`personal_taboos`) right at the top of `resume`, keeping core teaching guardrails front and center on every recovery (the `< 8,500 B` budget benchmark targets a standard synthetic history fixture; real classroom payloads scale naturally with course history and active recovery context).

---

## Diagram 3 · Dual Classroom Single-Step Loop, Three Transition Steps & Quiet-Thinking Branch

<!-- FLOW:classroom_dual_loop -->
```text
● Enter the active lesson's single-step loop (expand at most ONE new teaching block per round)
│
◇ First time opening this lesson, or opening_confirmed not yet recorded?
│  └─ Yes ─→ give whole-lesson overview + ASCII knowledge tree (goals, trunk, branches, dependencies)
│           ─→ ask how the learner feels about the route and whether to enter Block 1 ─→ record session.opening
│
◇ Does the class-start mistake retest gate apply (see Diagram 4)?
│  └─ Yes ─→ complete retest.plan or explicit learner retest.skip before issuing the first new-block ticket
│
▼ Freeze the block's criterion and issue a one-shot permission ticket (ticket.issue)
│
◇ Which classroom teaching_mode governs this block?
│
├─ [Mode A: handout_guided (paired with log_first delivery)]
│  ├─ 1. Save complete explanation / derivation / worked-example statement in block.body
│  ├─ 2. If turning a page: first announce the previous page's coverage checklist, "Page turn: PDF N / in-book M",
│  │     and the new page's classroom tree in chat, then include those exact facts in page_turn (or --page-turn for lesson-stage)
│  ├─ 3. Run classroom-reply FILE (with the issued ticket_id, one signpost, and one question): safely stage the block into
│  │     fixed exports/<course>/<lesson>/teaching_log.md (preserving existing bytes and manual notes) and generate the 3-line pointer card
│  │     (other handout delivery modes or spent-ticket historical receipt recovery still use lesson-stage <ticket>)
│  ├─ 4. Host sends the "Three-Line Pointer Card" to the learner in chat:
│  │     ├─ Line 1: standalone clickable link to the real staged line in teaching_log.md
│  │     ├─ Line 2: one-sentence structural signpost (NEVER paste the handout body or full proof into chat!)
│  │     └─ Line 3: one concise gate question (statement-only first for examples; one logical branch at a time for proofs)
│  └─ 5. After showing the link in chat, commit block.present and run lesson-export to refresh teaching_log.md
│        and the separate learning_record.md
│
└─ [Mode B: stepwise_qa (paired with direct_chat micro-stepping)]
   ├─ 1. Freeze the core trunk and criterion and obtain permission without dumping a full handout upfront
   ├─ 2. Walk through the derivation or concept interactively one micro-question at a time in chat
   └─ 3. Once the dialogue genuinely covers the core trunk, commit block.present and actual assessment evidence
│
◇ Learner response branch (including the "Let me think" quiet-thinking safeguard):
│
├─ Learner says "Let me think / Give me a moment / Let me work it out"
│  └─► Immediate quiet-thinking discipline (classroom-reply also returns a quiet one-line reply for pause requests or
│      recognized phrases without touching the instance, sent by the host): ZERO derivation, ZERO hints, ZERO follow-up prompts,
│      and NO premature ledger batching! Wait quietly at the current gate until the learner speaks next
│
├─ Learner raises a doubt or asks to defer the block
│  ├─ Doubt raised ─→ record question.open → clarify in place → commit question.answer
│  │                  (pass sync_to_handout=True when the Q&A belongs in the permanent handout: auto-renders into
│  │                   teaching_log.md's managed Q&A section and returns its line anchor; use block.supplement.record
│  │                   only for brief clarifications, and split long proofs or missing examples via lesson.prepare_next)
│  └─ Defer block  ─→ commit block.defer (or block.confirm outcome="deferred"); revisit later via outcome="revisit"
│
└─ Learner submits an answer to the confirmation check
   ▼ Judge against the frozen criterion (preserve exact original wording and initial judgment; ask for working if
   │ only a bare final value was given)
   ▼ Commit the original answer & judgment atomically with comprehension.assess (preserving student and teacher attribution;
   │ same-stream multi-action writes may use act --batch; say "saved" ONLY after a durable receipt)
   │
   ◇ Is comprehension confirmed (the sole hard requirement for proceeding)?
   ├─ No  ─→ guide on the specific gap or advance the hint ladder; stay on the current block
   └─ Yes ─→ One confirmation gate for this block, three steps in the transition
            ├─ ① State what the learner got right in the latest answer
            ├─ ② Always ask how the step felt and whether questions remain. The gate closes when all three requests are met
            │     ├─ Record questions with question.open. After answering, use question.close only when the learner confirms resolution
            │     └─ For unstated feedback or questions to carry forward, the teacher may give a reason and close this gate
            │        with block.confirm outcome="proceed". Carried questions stay open for review at activity close
            └─ ③ Once this gate closes, name the next block and obtain one-shot learner consent for it.
                  Use clear permission already given for that block this turn without asking again
│
◉ Loop to the next block while blocks remain; when all blocks close and the learner agrees, enter Diagram 5
```
<!-- /FLOW:classroom_dual_loop -->

---

## Diagram 4 · Class-Start Retest, Exercise Hint Gate & Formal Mistake Cycle

<!-- FLOW:retest_and_practice -->
```text
● Mistake & practice evidence entry points
│
├─ [Entry 1: Sibling Exercise Activity]
│  ├─ Keep textbook problem order distinct from teaching order; show only the problem statement first
│  ├─ When the Tiered Exercise Hint Gate is enabled:
│  │  ├─ Conceptual question ─→ answer only the concept asked; never auto-bridge to solve the active problem
│  │  └─ directional hint / named reference / full solution ─→ require explicit level- and problem-bound consent
│  └─ Record authentic submission (text or handwritten images stored read-only in blobs/) → grade per frozen rubric:
│     ├─ Independent correct ─→ retain full episode evidence
│     └─ Partial / incorrect ─→ register mistake + root cause; unresolved doubts enter the question bank
│
└─ [Entry 2: Class-Start Check & Formal Mistake-Cycle Retest]
   ▼ Before issuing the first new-block ticket of a session, domains/course/retests.py checks class_start_retest
   │
   ◇ Does the course hold active/aged mistakes requiring a check in this lesson?
   ├─ Learner explicitly skips ─→ commit retest.skip (logged transparently; mistakes remain due next time)
   └─ Run class-start check    ─→ commit retest.plan with a variant problem (never rote-recall the identical wording)
                                  │
                                  ▼ Learner answers the variant → record retest execution & episode dimensions
                                  │
                                  ◇ Keep "execution flow" strictly separate from "formal cycle credit":
                                  ├─ Unassisted correct (clean, unspoiled) ─→ advance formal mistake cycle / maintenance
                                  ├─ Assisted correct (after hints)        ─→ retain assisted evidence; no false independent credit
                                  └─ Spoiler / contaminated prompt         ─→ mark contaminated; keep mistake open for clean retest
                                  │
                                  ▼ Class-start check closes (any credit anomaly can be carried for follow-up without blocking class)
                                  ◉ Proceed to Diagram 3 for the new lesson block
```
<!-- /FLOW:retest_and_practice -->

---

## Diagram 5 · Session Close, Incremental Notebook Refresh & After-Class Dialogue

<!-- FLOW:close_and_partial_refresh -->
```text
● Learner says "Let's stop here for today" (or all planned blocks of the activity are complete)
│  (Note: ordinary mid-lesson saves never pause or close an activity; after gov.maintenance.complete, start a fresh
│   conversation before resuming class so maintenance context never crowds classroom attention)
│
◇ Ending only this session? Yes ─→ go straight to session.close below, preserving the activity and stopping point
▼ To close the activity, run read-only close-prepare <activity>
│  └─ Gather covered blocks, remaining items, assessment summary, carried open questions, and deferred blocks from one
│     snapshot (read-only subagents may verify coverage and draft the review in parallel when supported by the host)
│
▼ Save the complete closing review and show **at most 8 lines** of key points in chat (with a pointer to the full text)
│
▼ Show the proposed outcome (completed / closed_incomplete) and remaining work
│  └─ Resolve open questions before marking completed, or close incomplete and retain them
▼ activity.close.propose saves the review and outcome shown as a pending proposal (pending_close)
◇ What does the learner decide about this version?
├─ Keep studying ─→ use the learner's explicit decision to withdraw this version with activity.close.withdraw and resume
├─ Revise review ─→ reconcile the evidence, show the new version, submit it again and await the learner's decision
├─ No clear consent ─→ keep the proposal pending and stop here
└─ Explicit consent to this version and outcome ─→ confirm the activity close with activity.close.confirm
│
◇ End this session too? No ─→ keep the session open and stop here
▼ To end the session, use session.close separately (recording start time, duration, and learner-timezone day)
│
▼ Once the stop and study time are safely committed, projections/views.refresh_on_session_close refreshes key pages in place:
│  ├─ 1. Load existing .notebook-manifest.json and target ONLY the minimal subset:
│  │     instance home README.md + memory.md (plus the course index and current course home page when the course is known)
│  ├─ 2. Hand-edit conflict guard against manifest SHA-256 fingerprints (status recorded under readable_pages):
│  │     ├─ Target page was manually edited ─→ report VIEW_CONFLICT in readable_pages to protect your manual edits,
│  │     │                                      without ever rolling back the committed session.close transaction
│  │     └─ Clean match                     ─→ write updated stopping-point pages (clean UTF-8 links, no percent-encoded noise)
│  │                                            and merge updated hashes back into .notebook-manifest.json
│  └─ 3. Safety invariant: all other hundreds of untouched managed pages remain byte-identical and are NEVER deleted as stale!
│
◇ Learner asks an exploratory follow-up question after closing class?
│  └─ Yes ─→ record neutral dialogue (exportable via after-class page or inquiry-export) without mutating closed lesson state
│
◉ Session stop safely committed; key pages refreshed in place (or preserved with VIEW_CONFLICT in readable_pages if hand-edited)
```
<!-- /FLOW:close_and_partial_refresh -->

---

## Diagram 6 · Three-Stream Ledger Routing & Tri-Host Passive Token Attribution

<!-- FLOW:tri_stream_and_host_usage -->
```text
● T2AG internal storage (instance/_store/) and passive host-log telemetry pipeline
│
├─ [Upper Half: 1 Primary + 2 Auxiliary Streams (Journal v4 / checker 2 / rules10)]
│  │
│  ├─ Learning stream transactions.jsonl ◄── lessons, blocks, answers, judgments, retests, AR, EG, plans (atomic act --batch)
│  │     └─ Checkpoint state.json        ──► drives resume, teaching_log.md, learning_record.md, and nine-domain views
│  │
│  ├─ Governance stream governance.jsonl ◄── custom rules (gov.rule.*), issues, reconciliations, maintenance-complete
│  │     └─ Checkpoint governance.state.json ──► drives the governance records domain (changelog & problemlog); zero learning-rev noise
│  │
│  ├─ Read-only store blobs/<sha256>     ◄── textbook PDFs, rendered scans, handwritten answer photos, legacy originals
│  │
│  └─ Telemetry stream telemetry.jsonl   ◄── append-only token spans from --telemetry or passive host-usage --apply
│
└─ [Lower Half: Passive Tri-Host Token Collection & time_slice_v1 Attribution]
   │
   ● Run python -m t2ag_next --instance <abs> host-usage --host {codex,antigravity,claude,all} [--since <ISO>] [--apply]
   │
   ▼ 1. Extract committed instance timeline (service/host_usage.extract_instance_timeline)
   │  └─ Collect every committed request_id, session start/close window, and block.present timestamp
   │
   ▼ 2. Read local host logs via read-only adapters (zero host modification, zero live classroom self-reporting)
   │  ├─ Codex adapter (codex.v1)             ─→ exact cumulative-diff token counts across user, subagent, and
   │  │                                          guardian_review threads + read-only latest_rate_limits snapshot
   │  ├─ Antigravity adapter (antigravity.v1) ─→ exact step-level token counts linked across invoke_subagent & swarm_worker
   │  └─ Claude Code adapter (claude_code.v1) ─→ parses ~/.claude/projects/**/*.jsonl, deduplicating input/cache/output by
   │                                             message.id and linking subagent threads
   │
   ▼ 3. Two-tier passive matching + recursive parent-child tree inheritance
   │  ├─ Tier M1: CLI command explicitly passed --instance pointing to this logical instance root
   │  ├─ Tier M2: tool output contains a committed transaction request_id belonging to this instance
   │  └─ Inheritance: propagate instance match down the full parent_thread_id tree while preserving ext.thread_role
   │
   ▼ 4. Time-slice attribution (time_slice_v1)
   │  ├─ From session.start until first block.present ─→ opening anchor
   │  ├─ During a presented block's active window     ─→ block anchor (tagged with that block's teaching_mode)
   │  ├─ Post-close turns on a participating thread   ─→ after_close anchor
   │  └─ Unmatched threads or outside-session calls   ─→ counted under unattributed; never forced onto a lesson block
   │
   ◇ Was --apply supplied?
   ├─ No (default read-only preview) ─→ print candidate_spans, host/role/anchor subtotals, cross-check diffs, and
   │                                     Codex latest_rate_limits (0 bytes changed inside the instance)
   └─ Yes (idempotent batch append)  ─→ deduplicate by request_id and atomically append new exact spans to
                                         _store/telemetry.jsonl (latest_rate_limits is NEVER written to the instance)
   │
   ▼ Run read token-efficiency
   ◉ Inspect exact token efficiency grouped by anchor, teaching mode, by_thread_role, and session_coverage
```
<!-- /FLOW:tri_stream_and_host_usage -->

---

## Diagram 7 · Multi-Chain Compounding Loops & Method Supersession

<!-- FLOW:compounding_loops -->
```text
● New learning signals (flow) arise inside a Lesson, Exercise, cross-book AR reading, or sustained EG practice
│  (Umbrella law: what compounds is the STOCK, never one round's output; admission criterion = who holds the restoring force)
│
◇ Classify by restoring force & stock target (pure append-only histories like changelog never manufacture artificial exits):
│
├─ [Subtype 1: Error-correcting decay · Balancing Loop (6 elements: object / before-or-after timing / attribution layer / single consumer / exit / re-entry)]
│  ├─ Metaphor: paying off a debt — error stock tends to zero, check cadence falls, debt cleared -> exit, recurrence -> re-enter
│  ├─ Attribution-after instance: per-course mistake bank (e.g. MATH101 mistakes, domains/course/retests.py)
│  │  └─ Root cause lands on concept/rule/process layer (external excuses like luck or model glitches forbidden)
│  │     → single consumer = class-start variant check → 3 independent passes -> maintenance; 6 misses -> aged;
│  │     missed again during aged review -> re-enters active reinforcement
│  └─ Evidence-before instance: sustained EG discipline log (e.g. EG-101 self-discipline journal, domains/support.py)
│     └─ Record thesis/stop-loss before acting → periodic review updates decision rules → clean streak -> retired;
│        same tag recurs -> reopen counter increments and re-enters active review
│
├─ [Subtype 2: Accumulating reinforcement · Calibrating Loop (5 elements: per-round flow / single stock / human-system split / bounded settling / calibration signal)]
│  ├─ Metaphor: holding a compounding asset — precision has no ceiling on a non-stationary learner, so it NEVER exits;
│  │  #1 failure mode = accumulating without calibrating, so the stock goes on being CONFIDENTLY WRONG
│  ├─ Instances: reasoning patterns & keystones in the methods domain, plus sustained EG vocabulary/taste stocks (domains/compounding.py + domains/support.py)
│  ├─ Bounded settling: milestone distillation updates the single stock while raw entries retire with pointers (anti-append-only bloat)
│  ├─ Teacher describes the decision → find course evidence → check help and corrections → use or set aside
│  │  Learners can pause or give feedback at any time. Only approved feedback can inform later decisions.
│  └─ Mandatory calibration loop (method_use → method_feedback):
│     ▼ Record method.consume (method_use) ONLY after real application shapes teaching or problem solving (browsing != use)
│     ▼ Link later variant outcomes via method.feedback.record (method_feedback):
│       ├─ supported    ─→ calibration_state = observed_support (prediction held; precision rises)
│       ├─ contradicted ─→ calibration_state = review_needed (write explicit correction + next_probe; silent overwrite forbidden)
│       └─ uncertain    ─→ retain pending probe until observable transfer evidence arrives
│
└─ [Loop Component: Flow Ledger (NOT a third subtype — driver and stock live outside; "closing" = settlement, not decay)]
   ├─ Course question ledger: learner doubt opens → classroom answer settles to answered/closed; re-asking reopens for review
   │  └─ Cross-course question patterns feed the methods profile; any underlying knowledge error routes to the mistake decay loop
   └─ Governance problemlog / issue ledger: system/process cases settle into the skills-and-rules domain or machine checks; recurrence reopens
│
▼ Second-order accumulation track: Nine-Step Method Distillation & Four-State Takeover (builtin/methods · "compress fast, but defer commitment")
│  ├─ Admission threshold: ≥2 problems with the same path / learner-identified old path / high-transfer error / profile upgrade
│  │  (isolated arithmetic slips and merely saying "I understand" never qualify as a method)
│  ├─ Candidate-synthesis protection: form candidate syntheses fast, but never swallow original definition gaps, quantifier/scope shifts, or counterexamples
│  ├─ Nine-step distillation pipeline:
│  │  1.Capture old path in learner's words → 2.Classify failure source → 3.Contrast old/new fork → 4.Locate trigger cue (trigger)
│  │  → 5.Generate stop signal (stop_signal) → 6.Generate minimal replacement action (replacement_action) → 7.Build causal explanation
│  │  → 8.Stage hint withdrawal on variants (full reminder → trigger word only → unprompted) → 9.Update takeover state from real evidence
│  └─ Four-state takeover ladder (pattern existence state stays strictly separate from method takeover state; zero time-based auto-promotion):
│     ├─ candidate  ─→ evidence justifies trying the method, but zero independent variant transfer yet
│     ├─ reinforced ─→ invoked at least once on a variant (hints allowed when hint strength is honestly recorded)
│     ├─ automatic  ─→ across ≥ 1 day's interval on ≥ 2 surface-different problems, learner spots the trigger cue and executes
│     │                the minimal replacement action BEFORE any teacher prompt
│     └─ superseded ─→ replaced by a more general, more reliable, or lower-cost method (retaining origin and supersession link)
│
◉ Multi-loop compounding network closes: debts clear and exit, assets calibrate against counterevidence, and advice earns habit status
```
<!-- /FLOW:compounding_loops -->

**Under the hood**: [domains/compounding.py](../t2ag_next/domains/compounding.py), [domains/support.py](../t2ag_next/domains/support.py), and [domains/course/retests.py](../t2ag_next/domains/course/retests.py) turn T2AG's compounding-loop pattern into executable guardrails: active independent exercises and running retests automatically suppress spoiler method cues (`withheld_during_independent_work`), read-only catalog discovery never records consumption (`discovery_is_not_consumption`), and every `method_use` tracks `calibration_state` so a `contradicted` prediction immediately flags `review_needed` instead of letting an uncalibrated profile stay confidently wrong. The worked paradigm **"compress fast, but defer commitment"** captures the habit loop in miniature: when the immediate certainty of *"it is essentially just …"* fires (trigger cue), pause formal commitment (stop signal), mark the synthesis as a candidate, and write down at least one remaining difference or failing counterexample (minimal replacement action) before promoting it.

---

## Diagram 8 · Process Governance, Four-Line Gate Graph & Three-Tier Skill Protection

<!-- FLOW:process_and_skill_governance -->
```text
● Process object triad: Gates · Flows · Directed Graph
│  (Anti-drift law: gate indexes and flow graphs hold pointers only — never copy rule prose; changing a gate or flow updates the graph in the same batch)
│
├─ [Four-Line Gate Directed Graph: authority & verification across classroom, files, code, and boundaries]
│  │
│  ├─ Line A · Teaching Gates (how one classroom turn advances · owned by runtime-entry.md / entry-teaching.md)
│  │  ├─ ① Block confirmation gate ── comprehension requires a correct judgment of the latest answer under the frozen rubric
│  │  ├─ ② Always ask about feelings and questions within that gate. Record actual questions first.
│  │  │     See the proceed branch in Diagram 3 for unstated feedback and carrying open questions
│  │  ├─ ③ Next-block consent gate ── governs CONTROL: one block per turn, "continue" is one-shot and expires on use (delete ③ -> agent runs away)
│  │  ├─ ④ Exercise Hint Gate ─────── the sole LEARNER-TOGGLED gate: per-problem, per-tier ladder consent
│  │  └─ ⑤ Gate trace ─────────────── NOT a gate, but the append-only audit trail recorded in transactions.jsonl
│  │
│  ├─ Line B · Construction & Maintenance Gates (when files & rules may move · owned by entry-save.md / access-authority.md)
│  │  ├─ Every learner instance root is a live production root (direct_user) · content adjudication & gated work-order steps belong to the learner
│  │  ├─ Authorization never amplifies (approving step N never implies step N+1) · zero Git writes without explicit per-operation consent
│  │  └─ After gov.maintenance.complete commits on governance.jsonl, start a clean conversation before resuming classroom teaching
│  │
│  ├─ Line C · Machine Gates (never rely on anyone "remembering to check" · owned by entry-checks.md / domains/governance/rules.py)
│  │  ├─ Deterministic Doctor checks: only reproducible, locatable violations of explicit contracts produce FAIL; minimal sufficient check level prevents over-escalation
│  │  ├─ R-GATE rule admission & Q0 failure-visibility rejection line:
│  │  │  ├─ First question is NOT "does it sound virtuous?", but "does its failure produce an observable difference?"
│  │  │  ├─ Reject character slogans ("be honest / don't be lazy") with zero failure visibility — A FALSE GUARANTEE IS MORE TOXIC THAN NO GUARANTEE
│  │  │  └─ 0.3.3 machine contract (gov.rule.register): claiming check/tool (program enforcement) requires a registered
│  │  │     implementation_ref plus a negative test reference negative_test_ref (tests/<file>.py::<case>);
│  │  │     soft context/prose rules must declare accepted_risk and cannot pose as program enforcement (RULE_FALSE_PROGRAM)
│  │  └─ Two-strike escalation (STRIKE_LIMIT = 2): once an issue is logged and the same root cause recurs twice more, doctor flags
│  │     issue.machine_landing_due — soft prose reminders can no longer close it; closure requires an implemented check/tool, failure signal, and negative_test_ref
│  │
│  ├─ Line D · Cross-Boundary Gates (what leaves the instance & how external files enter · owned by entry-external.md / distribution.py)
│  │  ├─ Four-gate pre-write privacy barrier for public/shared output: whitelist isolation + 0 private-term/path hits + clean-room bilingual smoke + SHA-256 manifest
│  │  ├─ Untrusted cloud event quarantine (retain_only / evidence_only) until local review
│  │  └─ Cross-project T1 two-tier reference contract (domains/course/references.py): frozen (pinned SHA-256, blocks silent EXTERNAL_DRIFT)
│  │     vs copy_on_use (per-use hash verification + immutable snapshot retention)
│  │
│  └─ Cross-Cutting · ⑥ Evidence Discipline & the "Expert Learner × Thin Model Data" Danger Cell
│     ├─ Governs the act of ASSERTING itself across all four lines: every claim to the learner carries a verbatim quote, file pointer, or durable receipt,
│     │  paired with the cold-session LessonScope read gate to close the spatial "Unread Source" gap
│     └─ Why familiarity never relaxes verification: learner familiarity and model training-data density need NOT move together!
│        In niche or private domains (like T2AG itself), they hit the negative-correlation danger cell [expert learner × thin model data] —
│        human vigilance drops right where model hallucination risk peaks, so evidence discipline stays unconditional
│
└─ [Three-Tier Procedural Memory Governance: skills-and-rules domain (follow the saved layout)]
   ▼ Separate PROCEDURAL MEMORY (how to run a verified process) from facts & raw cases (kept in memory.md / problemlog.md)
   │
   ◇ Adding, revising, or reviewing a procedural skill or custom rule?
   ├─ 00_meta
   │  └─ Primary functional criterion (governs lifecycle of rules, issues, repairs & skills) + verifying regeneration corollary
   │     (if removed with no upstream canonical source, the system cannot regenerate it); diff-patch by default + migration closure
   │
   ├─ 10_core
   │  └─ Promoted by explicit long-term learner request / ≥3 major revisions with ≥12 key steps / >5 triggers within 13 days;
   │     protected from automatic archiving or casual merging; semantic boundary edits require diff-patch & migration closure
   │
   └─ 20_ordinary
      ├─ 8-point creation threshold: non-temporary · ≥6 key steps · ≥6 tool calls · ≥1 correction round · cross-course generalizable
      │  · >7-day shelf life · uncovered by existing skills · explicit trigger/IO/pitfalls
      ├─ Rule usage observation: run skill --category custom_rule --as-of YYYY-MM-DD (or skill rule/<id>) for read-only idle-day tracking on active ordinary custom rules —
      │  14 days since the latest dated use marks cold_watch, 40 days marks archive_candidate, and rules without a reliable use date report unknown; retirement stays a human decision
      └─ Safety invariant: NEVER auto-delete a sole copy (preview first, human decides); instance views separate
         builtin procedures / active_rule custom rules / legacy_reference archives (unclassified holds only untiered legacy nav, never a 4th tier)
│
◉ Quality gated by rubric, control gated by one-shot consent, rules gated by negative tests, skills tiered without data loss
```
<!-- /FLOW:process_and_skill_governance -->

**Under the hood**: T2AG's core process laws — *"deleting Gate ① lets wrong teaching pass; deleting Gate ③ lets the agent run away"* and *"a false guarantee is more toxic than no guarantee"* — map directly onto the runtime modules since `0.3.3`: Line A runs through `domains/course/learning.py`; Line C runs through [domains/governance/rules.py](../t2ag_next/domains/governance/rules.py) (`PROTECTION = {'ordinary', 'core', 'meta'}`, `STRIKE_LIMIT = 2`, `_negative_ref` enforcing `tests/...::...` on `check`/`tool` claims, and `RULE_FALSE_PROGRAM` blocking unverified prose claims); and Line D runs through [domains/course/references.py](../t2ag_next/domains/course/references.py) (`frozen` vs `copy_on_use`) and `distribution.py`.

---

## Diagram 9 · Verifiable Science Fold Atlas, 4D Comprehension Ruler, AR Sidecars & Doctor Semantics (`0.3.4`)

<!-- FLOW:verifiable_science_and_ruler -->
```text
● Science verification, deep-comprehension inspection, long-form reading notes, or auditable diagnostics (read-only projections / guarded sidecars)
│
├─ [Branch A: Tiered Verifiable Science & Offline Fold Atlas (projections/lab_atlas.py · lab-export <spec>)]
│  ├─ Routine problems ─→ lightweight dimensional checks, limiting cases, or dual-path verification
│  └─ Milestones & counterintuitive science ─→ lab-export <spec> enforces three hard gates:
│     ◇ Gate 1 · Bound to an attributed learner blind prediction (attempt/block/response record)?
│     │  └─ No ─→ reject (PREDICTION_REQUIRED); never show simulation before learner commits a prediction
│     ◇ Gate 2 · At least one valid branch, with every sample on every valid branch within residual tolerance?
│     │  └─ No ─→ reject (INVARIANT_CHECK_FAILED)
│     ◇ Gate 3 · Zero external URLs, full HTML escaping, and no hand-edit conflict?
│        └─ No ─→ reject (EXTERNAL_ASSET_FORBIDDEN / LAB_EXPORT_CONFLICT)
│     ▼ All three gates pass ─→ emit self-contained dual-pane offline HTML (solid valid vs dashed forbidden paths + prediction diff)
│
├─ [Branch B: 4D Comprehension Granularity Ruler & Course Atlas (projections/comprehension_ruler.py · comprehension-atlas <course>)]
│  ▼ Read-only scan of all committed answers, judgments & retest evidence (never collapsed into one scalar score)
│  ├─ Four independent axes: [unpack_premise · boundary_counterexample · refute_specious · delayed_retention]
│  ├─ Strict evidence standard: only unassisted passes (independent) mark verified; assisted solves stay distinct
│  └─ Blind-spot detector: independent correct answer with unprobed boundary/refutation ─→ flags fluent_terse_unprobed_boundary
│  ▼ Render matrix into the current course home page (follow the saved layout) and emit offline exports/<course>/comprehension_atlas.html
│
├─ [Branch C: Legal AR Long-Form Sidecar (projections/ar_sidecar.py · ar-annotation <reading_id> <file>)]
│  ▼ Verify registered reading/<AR-NNNN>, strict AR-NNNN.annotation.md naming, and zero symlinks/traversal
│  ├─ Protects existing files by default (AR_SIDECAR_EXISTS); preserved across full notebook rebuilds via catalog.is_preserved_user_sidecar
│  └─ Uncontracted names, cross-ID misplacements, or orphan sidecars ─→ flagged as AR_SIDECAR_INVALID
│
└─ [Branch D: 34-Check Doctor Semantics & Shared Host Profile (service/doctor_registry.py + projections/host_memory_bridge.py)]
   ├─ doctor --semantics [CODE] / read doctor-semantics ─→ 4-question registry across all 34 checks / 13 families (owner / guards / retirement / blindness if deleted)
   │  └─ Embedded as a collapsible <details> table in the governance records domain home page; guarded by unit tests against orphan checks
   └─ Full notebook regenerates bounded memory/host-profile.md (<= 2,500 B): read-only cross-host mirror that never writes back to _store
◉ Falsifiable science labs, uncollapsed 4D comprehension depth, safe reading sidecars, and auditable checks
```
<!-- /FLOW:verifiable_science_and_ruler -->

**Under the hood**: Without adding a single new `rules6` journal action, `0.3.4` turns four high-leverage learning safeguards into executable machinery: [projections/lab_atlas.py](../t2ag_next/projections/lab_atlas.py) blocks science visualization until an attributed blind prediction and numerical invariant check pass; [projections/comprehension_ruler.py](../t2ag_next/projections/comprehension_ruler.py) extracts four independent understanding axes and highlights the *expert learner × unprobed boundary* danger cell directly from existing ledger facts; [projections/ar_sidecar.py](../t2ag_next/projections/ar_sidecar.py) keeps long-form reading commentary safe across full `notebook` rebuilds; and [service/doctor_registry.py](../t2ag_next/service/doctor_registry.py) ensures every retained `doctor` check documents exactly what blindness deleting it would create.

---

## Further Reading & Code Owners

- Task-by-task short loops and CLI discovery: [Reusable Task Loops](task-loops.md) & [Action Request Guide](action-guide.md).
- Machine error codes and gate dispositions: [Gates and Flows](gates-and-flows.md).
- White-box subpackage READMEs: [core](../t2ag_next/core/README.md) · [domains](../t2ag_next/domains/README.md) · [service](../t2ag_next/service/README.md) · [projections](../t2ag_next/projections/README.md) · [guides](../t2ag_next/guides/README.md).
