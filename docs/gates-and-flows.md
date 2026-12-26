# Business gates and flows

Use the relevant section while following the binding [teaching](entry-teaching.md), [saving](entry-save.md), [checks](entry-checks.md) and [external work](entry-external.md) chapters. Each row describes a learning transition. The operator checks the executable evidence and the teacher interprets actual teaching and conversation. An attributed statement or delivery record preserves what was claimed. It cannot authenticate who spoke, establish what a person saw, or judge the meaning of an answer.

This table describes 0.5.2 with Journal v4, checker 2 and rules 11. The runtime can read historical rules 1–5 records from before the stream split and rules 6–10 records from later versions. It preserves original facts and unknowns. Rules 6 belongs to the historical 0.3.2–0.3.4 releases. Inherited clauses below retain that provenance. Before the first rules 11 journal write, including a governance registration, the shared instance lock protects publication of the `t2ag.instance-layout.v3` marker. This marker excludes pre-v3 writers. A rules 10 reader cannot consume a stream after its first rules 11 append. Direct rollback requires no new records on either side and a still-compatible original program and instance. After any new records, preserve the latest complete instance and recover with a rules 11 and v3 compatible program. Never overwrite later records with an old backup or remove the protection marker. See [instance layout](instance-layout.en.md) for private plaintext backup management. Synthetic examples illustrate requests and confer no permission for real writes. Use stable gate and clause IDs for navigation.

| Gate | Input and transition | Who decides and what is checked | Failure and return point |
|---|---|---|---|
| [G.resume](#g-resume) | Saved course, active activity, cursor, session and evidence → recover the actual stop. | Teacher interprets uncertainty and validates the recovered route. Resume provides one snapshot and separates historical evidence from current readiness. | On route conflict or a pending cloud mapping, keep the old stop and clarify or map it before normal continuation. |
| [G.source](#g-source) | Current source version, physical pages, layout basis and live Scope → consume the whole required source in this session. | Teacher reads actual pages. Learner authorizes a larger Scope or confirmed text-only layout. Runtime checks page identity, coverage, delivery and session. | For `SCAN_SCOPE_MISMATCH`, `SCAN_SESSION_MISMATCH` or `SOURCE_SCAN_REQUIRED`, read and record the correct live Scope. |
| [G.opening](#g-opening) | Lesson goal, route tree and phase outline → actual opening before the first block. | Teacher displays and asks how the route feels. The runtime requires an opening record or a previously confirmed opening. Phase introductions are teacher responsibilities. | On `OPENING_REQUIRED`, give the missing opening, record it and address the omission with the actual issue evidence. |
| [G.criterion](#g-criterion) | Planned block or identified problems and an applicable rubric → freeze the evaluation basis before the relevant presentation or attempt. | Teacher sets and applies the standard. The runtime verifies matching target and prior criterion. | On `BLOCK_CRITERION_REQUIRED` or `CRITERION_TOO_LATE`, prepare the proper current criterion or use the narrow retrospective repair when eligible. |
| [G.retest_entry](#g-retest-entry) | Actual class, learning day, learner policy and outstanding mistakes → satisfy the required class-start check or establish why none is required. | Learner chooses policy and any pause or skip. The runtime binds the plan and check to the actual class and gates the first new-block ticket as applicable. | On `RETEST_CHECK_FIRST` or `RETEST_CLASS_ALREADY_PLANNED`, resolve or reuse the existing class check. |
| [G.block_permission](#g-block-permission) | Active session, ready planned block, exact body hash and predecessor status → issue one current next-block ticket. | Learner makes the actual decision. The runtime checks the block, body, prior gate, held questions and existing ticket. | On `PREVIOUS_GATE_OPEN`, `QUESTIONS_OPEN` or `TICKET_ALREADY_ISSUED`, address the actual predecessor or existing ticket before asking again. |
| [G.presentation](#g-presentation) | Matching unused ticket, current criterion, saved exact body and page-turn facts if applicable → present once. | Teacher exposes the authorized body. The runtime checks ticket, session, target, body and staging/presentation prerequisites. | On `TICKET_SCOPE`, `TICKET_SPENT` or `BODY_CHANGED`, inspect the original ticket and actual delivery. Recover a matching receipt when appropriate. |
| [G.page_turn](#g-page-turn) | Actual new-page announcement, route tree and recorded prior-page coverage → move across a physical page boundary. | Teacher gives the announcement and reconciles coverage. Staging and presentation apply the same structural checks. | On `PAGE_TURN_IDENTITY`, `PAGE_COVERAGE_OPEN` or `PAGE_COVERAGE_MISMATCH`, reconcile the departed pages before recording presentation. |
| [G.block_confirmation](#g-block-confirmation) | Current block's latest answer, judgment, feeling and questions → settle the one confirmation gate or defer. | Correct judgment of the latest answer is the only hard requirement for proceeding. The teacher always asks feeling and questions. The learner alone chooses defer or revisit. | On `PROCEED_COMPREHENSION`, stay with the question or honor a pause. On `PROCEED_QUESTION_UNRECORDED`, save the actual question before moving on. |
| [G.help](#g-help) | Current problem and session, requested help level and any permission → record actual scoped help. | Learner authorizes direction, reference or solution for this problem and level. Teacher judges whether concept or reasoning feedback stays in scope. | On `HINT_PERMISSION`, `HINT_SCOPE` or `EXAM_ISOLATION`, return to the applicable permission or exam boundary without revealing material. |
| [G.exercise_evidence](#g-exercise-evidence) | Actual original problem, answer, applicable criterion, timing and help facts → preserve attempt and judged result. | Learner gives the answer, teacher judges the actual working. The runtime checks source/criteria and learner's optional per-problem gate. | On `EXAM_REVIEW_ROUTE`, use exam grading. For missing evidence or unresolved gated questions, return to the specific evidence or learner decision. |
| [G.retest_credit](#g-retest-credit) | Safety-checked variant, original attempt and review, actual time and slot attribution → record supported formal credit. | Teacher verifies originality, evidence and attribution. Learner decides proposed changes. Runtime rechecks selected variant and record dependencies. | Keep original answer and judgment on any registration failure. Report pending slot and counting exception separately and verify the source or time basis. |
| [G.close](#g-close) | Current review snapshot, coverage, results, open work and time → present and request a specific close decision. | Learner decides the actual outcome of the displayed proposal. Runtime checks versions, outcome and completion conditions. | On `STALE_VERSION` or a changed review body, refresh and reconcile the affected evidence. For open work, keep it open or close incomplete if the learner chooses. |
| [G.exam](#g-exam) | Recorded exam trigger and scope, isolated bank, official criterion and actual submission → select, open, grade and settle. | Learner makes the opening decision and gives actual answers. Teacher checks official scoring and evidence. Runtime checks trigger, exposure, scope, criterion and submission. | On `EXAM_CALENDAR_PENDING`, `EXAM_SCOPE_CHANGED` or `EXAM_BANK_SHORTAGE`, return to actual calendar evidence, reselect or replenish. |
| [G.group_start](#g-group-start) | Declared cross-course prerequisites and the actual group completion records → start a course or milestone. | The runtime checks group-local completion. The learner alone can waive missing prerequisites with their attributed statement. | On `GROUP_START_PREREQUISITES`, complete the listed keystones or explain the gap and retain the learner's actual informed choice. |

<a id="g-resume"></a>
## Resume and map the current stop

Use one compact `resume` and, when needed, one `read continuation <course>` for the current contract and exact dependencies. Historical bodies have named read pointers. This changes output size, not source-reading duties or permission. An ongoing Project or Praxis course without a classroom activity returns its domain work entry without inventing a lesson. Delegate a named target with `read slice <kind/id>`; for an exercise problem use `read slice problem/<exercise-id> --sub-ref <problem-id>`.

Use the same session and its unchanged source, evidence and dependency versions when continuity is real. A cold conversation closes an earlier active session, starts a new one and establishes fresh current-Scope reading. A saved correct answer or historical ticket gives no new permission. If only asked for class, ask whether to continue or review. When a cloud anchor is pending, start the actual session and meet its source requirements, then use `cloud.anchor.resolve` with the exact target block or problem and mapping evidence. Preserve existing comprehension, feeling and question requests. Other activities and the foreground pointer are separate.

<a id="g-source"></a>
## Read and bind the actual source

Preserve source roles and ordering separately from teacher arrangement. For a real PDF, `blob <file>` yields measured bytes and SHA-256. Bind the measured physical page count, `content_sha256`, and `blob_sha256`. Use `read source-page <page-id>` for the preserved page and `evidence <sha256>` for verified blob bytes. A normal Scope is five to eight continuous pages. If the source has fewer than five pages, consume all of it. Before requesting `size_authorization` for a larger window, explain that each new session rereads the whole Scope. Current page heads and their actual delivery evidence matter. Metadata, summaries and old receipts do not establish current reading.

The page carries `layout_critical_source`, either `C5:ratio_<r>_thr_<t>` from `assets layout` or `C4:override:<reason>`. An absent layout flag requires whole-page delivery. `assets layout` reports `scanned_page` separately. Its raster ratio is a hint, since headings and equations can register as layout and a small figure can be missed. A page becomes text-only only by a C4 judgment with the learner's `layout_confirmation` after seeing the whole page. Teacher-generated supplementary exercises need opt-in and retain their origin.

<a id="prep-inputs"></a>
### Reuse material and draft a textbook lesson

Use these optional helpers only when their inputs are needed. A new conversation still reads the current Scope in full. The lead teacher decides what the learner needs, resolves disagreements and submits writes in order. Keep the original statements and separate teacher help from independent performance.

1. **Find existing work.** `read preparation-dependencies ACTIVITY` returns adopted blocks, their coverage, page references, associated versions and gaps from one snapshot. A replaced page keeps its old reference and points to the current page. Check the affected material before changing anything. A gap alone does not decide whether to teach again. Use `close-prepare` for the full review at closing.
2. **Correct a page when necessary.** `read page-revision-draft FILE` builds a batch for current pages of the same source. Supply a stable `request_id`, a teacher `actor` with the actual `role`, `source` and `text`, and a `pages` array. Each item supplies the old `page_id`, a distinct `new_page_id`, complete checked `verified_text`, `correction_reason`, and fresh `verification` with `status`, `reference` and `source_document_sha256`. A page may supply its own `actor`. Retain a suitable whole-page rendering. A text-only decision needs its own evidence. An optional `scope` is the explicit `scope.create` payload, with the intended page order and current page. Review and commit this batch before using those new identities.
3. **Check editions.** `source-edition-check FILE` accepts a single receipt as before. For a batch, submit an object containing only `receipts`, a nonempty list of distinct page receipts. Each entry needs `page_id`, a nonblank `reference`, `verified_text_sha256`, `source_document_sha256` and, for a rendered page, `edition_check`. Record observations of the actual text and image separately. See [edition evidence](entry-teaching.md). Use one batch per snapshot. Multiple simultaneous processes reading the same instance contend for its lock. A failed page makes the overall check fail. Keep valid observations and revisit the affected pages.
4. **Draft two or more independent blocks in parallel when useful.** Once editions agree, use `read preparation-draft FILE` for an existing textbook Scope. Provide `request_id`, teacher `actor`, `activity_id`, `scope_id`, `lessonmap_id`, `preparation_id`, ordered `blocks`, and the full Scope's `receipts`. Each block supplies the `block.create` content without `activity_id` and a `criterion` with `criterion_id` and `rubric`. Keep `source_facts` separate from `teaching_arrangement`. Give `sequence_rationale` when changing the order. A block or criterion can override the default teacher `actor` individually. Use `lessonmap_actor` for a distinct map attribution. Preserve actual page references and all required edition observations. Missing source and text hashes can be filled from the specified immutable page. Explicit conflicting values fail validation.

**Read each result.** `ok` reports whether the submitted checks passed. An entry with `checked: false` had no paired comparison. `all_checked` is true only when every submitted page passed a paired comparison. Match the returned page IDs with the intended Scope independently. A single valid receipt can pass even when the lesson needs five pages. Preparing the lesson still requires an exact receipt for every page.

**Preserve the decision.** The top-level teacher is responsible for the optional `scope`. Keep the Scope payload free of a second `actor`. A larger window or a text-only decision needs the student's actual role, words and source. When a saved size authorization includes a page count, that count must match this Scope. Confirm what the learner meant and which materials they saw. No field check can decide that for them.

For an exact citation, use the original `source_excerpt` with its `locator` if the position is uncertain. When a tool has measured an exact range, supply a half-open `source_span` in Unicode code points of that page's `verified_text` instead. For example, `{"page_id":"p1","source_span":[0,5]}` selects the first five code points. Read the expanded words alongside the original. An in-bounds range can still omit a negation, a sign or the first letter. Check the condition, question and criterion together before submission.

All three FILE commands accept UTF-8 JSON or `-` for stdin. Both drafts accept `basis_expected` with the specific object versions your decision relied on, such as `{"page_head/book/3":42}`. A conflicting version stops the draft. The query's full dependency list can include objects unrelated to a particular write. The draft adds the versions required for its own steps. Keep the original versions through review.

**Check the session before replacing a preparation.** The lesson draft requires a planned or ongoing activity with no active session. For a new block in the same active Scope use `lesson.prepare_next`. A change of Scope during class follows the regular authorized session transition. Preserve an atomic transition when required. Do not close a session just to use a draft. An ongoing activity that already has a preparation but no saved cursor still needs the regular flow. A new session after drafting invalidates a pending replacement.

**Review and save.** Read the exact `batch` in the response. Give only that object to `act --batch` after checking its scope, wording, actors and sources. If a dependency changed, reread the affected items and review the new draft. For an uncertain outcome look up the original ID first. Drafting neither commits nor starts a session. It cannot issue permission, attest a scan, show a card or change a grade. Use the normal session, reading and delivery steps.

<a id="g-opening"></a>
## Open the lesson and each phase

Keep the opening to a short single-screen card. State actual scope and the next decision without repeating unchanged rules.

Show the lesson goal, ASCII tree, trunk, branches, dependencies and actual Scope. Ask about the route before asking for the first block. At every review, class-start check, teaching phase, practice, examination and closing review, briefly state purpose, content, scope, planned count or steps and how it ends. A planned slot is not necessarily a prepared question. State unknown counts and announce a real scope change. Keep exercise introductions neutral. A phase introduction creates no new permission gate. A preparation or `session.opening` receipt does not prove that the learner saw it. If omitted, give the missing introduction and use existing issue evidence or register the observed omission. Issue resolution still uses the verification process.

<a id="g-criterion"></a>
## Freeze the applicable criterion

The block has its own matching criterion before its ticket, staging and presentation. Freeze the exercise criterion before the learner's first independent answer. If the current open block was already presented without a criterion and has no saved answer or judgment, use the narrow `comprehension.recover` path in [saving](entry-save.md) only with the learner's actual answer and its source. It retains the omission, actual attribution and recovery time. The result is retrospective and non-independent. Never backdate a criterion.

<a id="g-retest-entry"></a>
## Handle the actual class-start check

Due candidates are ordered by recorded counterevidence or recurrence, then unknown/assisted independence, then elapsed time. The score explains a suggestion; eligibility, the learner's skip right and formal credit rules are unchanged. Activity task percentage describes adopted coverage or reviewed problems, includes deferred work in its denominator, and never declares mastery.

For a daily course group, first check the current review, actual help and later evidence. Record a decision that changes follow-up with `retest.decide`. For targeted work use timing `opening`, `during`, `after` or `later`. Explicit opening agreements still apply. A plan with `course_id`, `group_id`, `plan_id`, `as_of` and `goals` can precede a new lesson. Each goal names its source (`checkpoint_id` or `mistake_id`), goal and max_score. Add objectives only when relevant. Start in the actual lesson or a dedicated exercise configured with `purpose=retest`. Use `retest.execution.start` for participation. Reuse the group on resumption. Check daily presentation and answer rules in [saving](entry-save.md). Keep a prior whole-group plan intact.

The learner chooses `retest.policy.set` during first planning when a Mastery course needs a setting. A course setting wins and `inherit` clears it. Unset Mastery courses default to `every_class`; Project and Praxis to `when_due`. With active or aged mistakes and `every_class`, use `retest.plan` for the actual class with the real `as_of`. Work through its due mistakes and coverage slots, split or pause it when appropriate, or record the learner's explicit skip with `retest.skip`. With `when_due`, suggest a check only when due. A pending plan, including one with partial results, does not satisfy the gate. Completion, the learner's actual pause or skip, or sourced historical handling does. A plan with no eligible slots can complete with no results. Do not fabricate questions or a skip to finish an empty plan.

`session.start.started_at` uses the actual offset and fixes the learning day. A check's `as_of` falls on that day in the learner's time zone. Without a recorded start, the first check fixes the day. Technical session or Scope changes preserve the same actual class only when supported by the learner's confirmation through `continues_session_id` or `session.class.bind`. Keep the actual current source requirement. The binding inherits the original class check. A new class starts without this binding. Do not create another class-start plan for an already handled or planned class. If necessary, use `retest.invalidate_duplicate` only for an unused pending duplicate and retain its slots, source and history. It is not a skip. Use `prior_check_handled` only for a genuinely handled prior check whose retained plan is incomplete. Record exact learner confirmation and source evidence. Preserve prior grades, slots and results.

<a id="g-block-permission"></a>
## Prepare and authorize the next block

For staged lessons include `route_items` in the preparation draft and lesson map. Each item binds item_id, title, source_refs, prerequisites and block_ids. Use an empty block_ids list for later material and mark a partially prepared topic with `preparation_complete: false`. Keep one actual first segment and its criterion. Adopt the route at `session.opening` after checking the full Scope in this session. For `lesson.prepare_next`, include route_item_id and, if more bodies are needed for that topic, `route_item_complete: false`. A changed route needs renewed adoption. When a corrected edition replaces a page used by an adopted body, keep the old body and criterion and close the prior technical session. Supply the reviewed route item’s `source_revisions` with previous_lessonmap_id, previous_item_sha256, replaced_block_ids, replacement_block_ids, source_refs, reason and review_reference. Recheck the whole new Scope before teaching. Resolve earlier feedback under its original criterion. The new body starts unpresented. Never remove a pending topic by leaving out its body. Recheck the coverage at closing.

For a clarification or worked detail about the current block, use `block.supplement.record`. It keeps the body and gate and refreshes the same lesson log after actual display. For a genuinely new block in the already read Scope, `lesson.prepare_next` takes the current session, new map/preparation IDs, preceding old-map block, reason and inline block/criterion. Use the exact action example and current dependencies. The action preserves previous blocks and order, creates the block, criterion and immutable successors atomically, and updates the activity and same session without changing the Scope, scan or cursor. It cannot replace changed sources or bypass separate supplementary-practice consent.

Bind the current session, activity, course, cursor when present, old-map blocks, current page heads and the actual source/page/Scope/scan/old map and preparation records read. Reuse known versions. An unused issued next-block ticket prevents `lesson.prepare_next`. Resolve its actual use without repurposing it, fabricating a rejection or assuming a revocation action. Preparation grants no presentation or permission. Ask for the learner's actual decision on the precise offered body only after the predecessor allows it.

<a id="g-presentation"></a>
## Stage, deliver and record

For log-first delivery, `lesson-stage <ticket-id>` checks normal prerequisites and safely appends only the authorized saved body to the fixed `teaching_log.md`, preserving old bytes, line endings and manual content. Actually show the returned `path` and `body_line` before `block.present`. If the host cannot show the link, leave presentation unrecorded. Staging neither consumes the ticket nor commits a Journal fact. An already staged valid repeat returns the existing body without duplication. A spent ticket can recover only a matching historical staging receipt. A body absent from the fixed log requires the normal supported rebuild/inspection route, not a claim that the old staging succeeded now.

Direct chat delivery can show the complete authorized body instead. After actual presentation, record `block.present`, then `lesson-export <activity>`. Link its `current_block.body_line`, which can differ from the managed section anchor. Export includes recorded presentations only. Use supported commands instead of a hand-written append or encoding rewrite. On `LESSON_STAGE_CONFLICT` or `LESSON_LOG_CONFLICT`, preserve the existing file and inspect the actual conflict. A file error does not require a session restart or justify claiming presentation.

For `stepwise_qa`, prepare only the core that the dialogue will actually cover in `block.body`, freeze its criterion and obtain the learner's ticket before any answer. Do not stage or expose the full body first. Natural intermediate exchanges need no CLI writes. Only after the dialogue actually covers that core, record `block.present` and assess the learner's real answer with its actual help attribution. Additional handout material belongs in `block.supplement.record` followed by `lesson-export`; exported material is not evidence that it was taught. If interrupted before the core is covered, use `activity.save` and leave presentation unrecorded. Rules6 records teaching_mode on the ticket; precedence is ticket, session, course, student declarations, then handout_guided. Same-stream actions may be saved atomically with act --batch after the actual interaction.

<a id="g-page-turn"></a>
## Turn a page and reconcile coverage

Announce the physical PDF and printed page numbers before asking permission to enter the block. Show the classroom tree and reconcile the actual prior-page coverage. Put `announced_page_id`, `classroom_tree` and `previous_page_coverage` in one observed page-turn object, pass it to `lesson-stage <ticket> --page-turn <file>` when staging, then put the same object in `block.present.payload.page_turn`. Same-page presentation needs no page-turn object. Do not manufacture an announcement from stored state. The coverage list and lesson tree each stay complete.

When entering a block that begins on the previous page and extends onto a new page, reconcile the other blocks on the previous page. Exclude the block being presented. When leaving a cross-page block onto its trailing page, check coverage of the departed page or pages. Later blocks still ahead on the trailing current page are outside that check. Each applicable block is covered, explicitly deferred or outside the active lesson boundary, and the reported coverage matches its saved state. Staging checks the same rule and cannot waive missing coverage on the departed page.

<a id="g-block-confirmation"></a>
## Judge the latest answer and handle questions

The merged `confirmation` gate asks for a correct judgment of the latest actual answer, a feeling stated after that judgment and no open question. The normal gate closes when all requests are met. Earlier feelings do not count. After a wrong answer, allow another answer. Older cursors at `comprehension`, `feeling` or `questions` represent the same open gate. Comprehension is the sole hard requirement for proceeding. After correct understanding, always ask feeling and questions. If the learner leaves a feeling or question request unanswered, the teacher judges whether it can be defaulted and uses `block.confirm` with `outcome: proceed` and a reason. Recovery's `confirmation_gate.requests` shows which requests are met. The record identifies defaulted requests and `proceed.carried_question_ids`. Preserve an actual question with `question.open` before moving. Carried questions remain open without holding later gates and appear in `student_rights.carried_questions`. Reopening or merging a new question into a carried or suspended one makes it count at the current gate again. Pauses recorded before 0.3.0.dev18 retain their old holding behavior. A question raised between gates is resolved before permission. Completed closure requires resolving still-open carried or suspended questions. Otherwise the learner can close incomplete and retain them.

`comprehension.assess` uses teacher actor, actual `payload.student` attribution, exact matching `payload.answer`, the frozen criterion, judgment and rationale. Feedback for a clarification after a correct answer does not overwrite that answer. Preserve a multipart explanation and judge the latest part with all relevant messages. Correct an erroneous latest judgment only while the gate is open, with the same criterion and preserved original judgment. An answer already cited by a formal mistake cannot be corrected through this path. State what actually demonstrated understanding and name the next block. Its entry still requires the actual permission.

Only the learner may defer. Ask a reason once, without pressing. If absent, keep any inferred state on the block and state the inference in the same reply. The deferred gate closes, questions stay open but are suspended, and a previously correct judgment retains covered status and `deferral.coverage_before`. Earlier deferral is `explicitly_deferred`. No mistake, retest or checkpoint is created. Recovery's `student_rights.deferred_blocks` includes suspended questions. Mention deferred blocks and their suspended questions once at every class start in that activity and once after the last block, before closing. Mention carried questions on the same schedule. The learner may keep these open without holding later gates. Use `block.supplement.record` to explain a deferred block again. Revisit on actual learner request with no current open gate. Revisit needs no ticket, resets the three requests and restores suspended questions to that gate. Settlement records `deferral.resolution` and returns to the saved route. Another pause retains prior history in `deferral_history`.

<a id="g-help"></a>
## Keep help within the actual permission

Concept and reasoning feedback stay within scope. Direction, reference and solution each require a matching, current-session permission for that level and exact problem. Record actual exposure separately from permission. During independent work keep candidate prompts and method bodies with the teacher. Outside help cannot enter an open examination of that question. Use the examination's own permitted reminder path.

<a id="g-exercise-evidence"></a>
## Preserve problem, answer, judgment and help

Use actual steps to analyze reasoning after a problem and ask whether anything is unclear, unless the learner just said there are no questions. If only an answer was given, request the working. Keep help, original answer, original source and scoring basis distinct. Record problem questions with `problem_id`. The default is the conversational protocol. Only the learner can set the learner-level `exercise.closure.set` to `hard` or `protocol`. `student.update` does not change it. An earlier open linked question then blocks a new attempt unless the learner explicitly skips it using `skip_problem_ids`; it stays open. A question without a problem does not count in the hard gate. Recovery lists it in `student_rights.unlinked_questions` for resolution or `question.problem.backfill` with the fixed mapping rule and learner-confirmed list. Missing working or help evidence must stay unknown.

Checker rules 5 record an attributed evidence vector for result, help, completion process, understanding, exposure and reliability. Each dimension uses its actual source or remains unknown. Later evidence can change the current interpretation while preserving the original answer and assessment. Historical rules 4 judgments remain readable with their original values. Missing historical evidence stays unknown for current eligibility. Independent work, formal retest credit and closure each require their own evidence and conditions.

<a id="g-retest-credit"></a>
## Record supported formal retest credit

Before displaying a formal variant, run `variant.create` with `formal_retest: true`. A repeated consecutive probe or previously used surface requires a replacement. `aged_review.create` and `mistake.retest` check current variant evidence as applicable. Retain the actual answer's `session_id` and offset-qualified `submitted_at`; `mistake.retest.happened_at` follows that timestamp. Preserve unknown attribution and correct it only from verifiable original evidence. When a result cannot be counted, report separately actual answers/judgments, planned questions left, formal retests actually counted, and unresolved exceptions including an unconsumed completed slot. Explain and obtain the actual learner decision before adding/replacing a question or changing a plan.

In rules 5, a running class-start check can accept old-material attempts and scoped help before the current new-lesson scan. Start the check with verified prior-source references. Bind `attempt.submit`, `hint.authorize` and `hint.record` to the running check with `retest_plan_id` and to its actual session and matching unfinished slot. Keep the applicable help-level permission and examination checks, and preserve the help that actually occurred. Ordinary help without that check binding, new-page coverage slots and entry to new teaching still require current source delivery.

Use `retest.execution.start`, `retest.execution.record` and `retest.execution.end` to record the actual check. Keep execution, observed answers and judgments, eligibility and formal credit separate. An assessed check can satisfy the class-start gate while a slot still needs formal consumption or an exception. Use `retest.execution.exception.resolve` for a factual disposition. Keep genuine observations even without a prebuilt plan.

<a id="targeted-retest"></a>
### Target evidence and assessment recovery

For a new formal mistake variant, first name the step that would demonstrate
the original error has been overcome. A teacher decides what the step means.
The program checks the plan, the problem, the retained evidence and timing.
For an opening check put each target under its problem ID in
`criterion.create.payload.retest_targets`. In a daily group use the single
`retest.problem.prepare.payload.retest_target`. A target has this form.

```json
{
  "plan_id": "plan-A",
  "slot_index": 0,
  "mistake_id": "mistake-A",
  "step": "Classify the two endpoints",
  "condition": "Include exactly the attainable endpoints",
  "independence_required": true
}
```

Use the actual IDs, zero-based slot and original rubric. Leave checkpoints,
ordinary assessments, exams and old rubrics on their own paths. For a new
opening-check answer retain `retest_plan_id`, `presentation_ref` and
`presented_at` with the actual session and submission time. Daily groups
retain the display through `retest.problem.present`. For an amendment use
`relation` and `prior_episode` and send only the actual new words.
For a direct submission on a targeted question the student actor's text
must match the submitted text. For mixed messages, use the saved fragment
and its original spans. Do not use a paraphrase from an assessment as
an original answer.
Preserve original timestamps, help events, contact with prior answers and
process evidence for each contribution. A replacement can retire a statement
without erasing earlier help.

For mixed submissions, the time of receipt matters even when a fragment
does not yet have a problem ID. Freeze the target before showing the
question. If a message predates its target or its order cannot be verified,
keep the original for feedback. Do not use a later attribution, supplement
or replacement to establish that this target was frozen before the answer.
Other problems in the same activity can still be prepared separately.

For a checkpoint in an opening check, identify the plan on the hint and
the answer. If neither specifies a help window, use the help retained for
the same question, session and plan. Preserve any explicit window and
the actual timing of the help.

For an aged mistake obtain authorization for the exact variant before
display. In an opening check obtain it before freezing the rubric or
before a documented execution start that precedes display. In a daily
group verify it at presentation. A later authorization cannot supply
missing evidence for an earlier answer.

In `review.record` keep the whole rating and attach `retest_result` to the
corresponding rating. Here the target was already met before a later prompt.
The whole proof may still be incomplete.

```json
{
  "verdict": "correct",
  "completed_by": "student",
  "answer_refs": [
    {"episode": {"kind": "attempt", "id": "answer-A", "problem_id": "q"},
     "excerpt": "(2,5]"}
  ],
  "help": [{"id": "h", "impact": "prompt"}],
  "rationale": "The first reply already got both endpoints right.",
  "new_gaps": ["The reverse inclusion still needs proof."]
}
```

Use an actual excerpt and the retained help IDs. For each relevant event
give its impact as `prompt`, `key`, `unrelated` or `unknown`. Distinguish a
prompt to explain from delivery of a key step. A supplied target step cannot earn
independent success. Later help cannot retroactively supply an earlier answer.
Unverified evidence stays unresolved. Check the target on the effective
review, then on registration and settlement. Keep the existing variant,
spacing, interference, duplicate-credit and aged-sheet checks.

To recover the current work under teaching permission, use
`read assessment-context FILE` with a teacher request such as
`{"audience":"teacher","course_id":"C","intent":"comprehension"}` or
`{"audience":"teacher","course_id":"C","intent":"retest","plan_id":"plan-A","slot_index":0}`.
Use `block_id` only for comprehension. Use `plan_id`, `slot_index`,
`problem_id` and `attempt_id` only for a retest. Clear the previous
selection when changing intent. Select among candidates before proceeding.
Pass the returned `basis_ref`
unchanged with `audience` set to `teacher`, a stable `request_id` and ordered
`steps` containing each action, actual actor and payload. Never disclose
the teacher's context to the learner. This read grants no rights and
saves no facts. Before committing an amendment, check the applicable
`results[].submission_preview` for its parent answer, first attempt,
merged draft and exposure. The preview cannot establish formal credit.
Resolve changed and unchecked items. Submit only a verified
`candidate_batch` with `act --batch`. Check `assessment_receipts` alongside
the committed effects. If interrupted, look up the original parent first.
Recover only the outstanding steps. Do not replay a saved assessment to
repair a missing export or to discover a dependency.

**Resume a handout answer.** For a new response, `comprehension.assess`
can submit and judge it together. If `comprehension.submit` already retained
one or more messages, use `comprehension.record` to judge the latest
response under its frozen criterion. Cite the earlier parts in the rationale.
After judgment follow `stop.next_action`. A request for the learner's
reaction needs no new grade. To change an erroneous verdict while the
gate still allows it, use `comprehension.correct` on the same answer.

**Finish a checkpoint.** A coverage question can expose a separate mistake.
When recovery is required, inspect `coverage_mistake_ids` for matches to
this review and problem, including recurrences. If none match, first
check for interference. When the evidence cannot support a mistake,
verify the facts or explicitly document and resolve a credit exception.
Otherwise use `mistake.record` or `mistake.recur` and read again.
The draft uses a unique `coverage_mistake_id` for `retest.result`.
For multiple matches, verify the evidence and supply the chosen
`mistake_id` on that step. This still consumes a checkpoint slot and
grants no formal mistake credit.

**Resume a daily group.** When a credit exception needs documentation
after a session change, use the current participating session with the
original slot and first answer for `retest.execution.record`. Check the
effective assessment of the scored draft before resolving the exception.
If you specify `score_episode`, it must match the actual scored draft.
Keep the first answer's original session. For a hint on a previously
answered question, check the returned slot and first answer. If only
the plan summary is available, recover the specific question before grading.

<a id="g-close"></a>
## Prepare, show, decide and save the close

Follow the [teacher’s review procedure](entry-teaching.md#cl-close-01) from the first read, including any temporary pause. Trace the learner's attempts before restoring the prompts and hints. Check the originals before using a match in `r5i.reconsider.cross`. Share only the evidence permitted for each assigned task.

Use `close-prepare <activity>` for coverage, problem grades, unresolved questions, deferred blocks, time and exact per-outcome dependency versions. Give drafting subagents only their assigned portions of the same snapshot. The teacher reconciles and saves the full review, presents at most eight lines of key points in chat, and retains the real `presentation_ref` for that presentation. The learner's decision must concern the actual outcome and remaining work. Fill the `activity.close.propose` template with the complete review and the proposed outcome (`completed` or `closed_incomplete`). For a standalone proposal, set the request's top-level `expected` to `expected_by_outcome[outcome]`. The snapshot's `source_revision` is informational. The proposal needs no `prepared_revision`. If a dependency changes, refresh the snapshot and reconcile the evidence before retrying. Submitting the proposal sets `pending_close`. If the review changes, show the revised version and submit it again for a fresh decision. If the learner chooses to continue studying, use `activity.close.withdraw` on the pending version before resuming. Use `activity.close.confirm` only for explicit agreement to the displayed version and outcome. A request to save, an ambiguous response or a negative response cannot close an activity. Session and course decisions and receipts are separate.

Record `session.close` with the actual start and duration, exact or estimated when supported, as one segment per learner-zone day for multi-day sessions. Keep truly unknown time unknown. These actual learning days drive retest, aged reviews and group observations. Keep saved facts and projection refresh results separate. A failed projection can be retried from saved facts. Optional elapsed-time samples in operator notes run from opening request/start to learner-ready, and from close decision to durable confirmation. Missing timings remain unknown. If available, distinguish student thinking, reads, preparation, tools, subagent wait and persistence, counting overlap once. These observations do not replace the learning time record.

<a id="g-exam"></a>
## Select, open, grade and settle an actual exam

Schedule mode with keystones uses those actually completed by opening date, at least one problem per keystone, and reconciles the sequence. Without keystones, use confirmed checkpoint identities and completed segments. A partly learned parent topic does not count in full. Progress-mode finals require every current keystone for the course. Do not use that requirement to block a schedule-based exam. Read the actual calendar and report due bank, quiz, final or shortage once per relevant class opening. Ask for missing mode, anchor or learning date the first time the pending notice appears, then list the pending status. Never guess an exam sitting, create a calendar anchor, or open an exam for the learner.

Retain official source questions and official scoring points before opening. Do not reveal unrequested help or reuse exposed papers. Grade the actual submission, including explicit blank answers. Recover actual question root causes before the exam settlement. For final or retake below the line, cite actual records for capacity shortfall, cycle break, missing review unit or bank shortfall, or record `process_causes_none` with a reason. Luck, difficulty and the model are not those causes. `exam.bank_inventory` warns below four unexamined assessment papers after the check cycle, the quiz following the second-to-last bank build. It applies only while building a bank. Exposed papers do not count and an empty bank passes this specific check. A retake needing a new bank may require a new assessment group. After final retake failure, the learner can use `course.retake.start`, even from incomplete closure, or choose incomplete closure. The retake resumes the course and its retained mistakes and needs a newly built assessment pool.

<a id="g-group-start"></a>
## Start courses and milestones across active groups

Checker rules 6 allow a long-term curriculum and a short-term course group to remain active together. Use the actual `group_id` for each group milestone, rhythm assessment and group-scoped exam. Shared courses retain their own progress. Completing a keystone in one group credits that group. An agreed keystone in another group needs its own recorded completion.

Use `group.keystones.configure` to agree on `start_prerequisites`. Each entry names a member `course_id`, an optional `milestone_id`, and `requires_keystone_ids` established for other member courses in that group. Configure the group and its prerequisites before starting unrestricted courses. A group with an agreed prerequisite target can activate while that target remains planned.

`course.activate` and `course.resume` check course-level rules in every applicable planned or active group. `project.verification.start` checks those rules and any rule for its named milestone. `group.keystone.enter` checks the rules for its explicit group and named keystone. Include the current versions of the applicable groups in `expected`. The existing start action returns `GROUP_START_PREREQUISITES` with the group and keystone IDs still due. Explain those missing prerequisites to the learner. If they explicitly choose to start anyway, submit the same action with student actor, the actual source, and a nonempty `student_waiver_quote` identical to `actor.text`. The same transaction retains the quote, decision and missing keystones in `start_waiver`.

Group rhythm gives the most recent completed cycle's frequency gaps, current dwell observations, overlapping groups and available starting points. These are read-only navigation suggestions. A frequency gap or an overlap leaves the actual start conditions and grades to their existing rules. Each list is bounded to 12 results, with `truncated` when more are available.

For Project, Praxis or Engagement work without a classroom activity, `time.record` can use `course_id` and may include an open `anchor` for the actual work. Activity-linked time follows the activity's course. Anchor-only time without an explicit course stays unattributed in group statistics. Overlapping groups may each report the same course evidence, so their totals cannot be added together as a measure of elapsed time. A `group.keystone.enter` request can use `activity_id`, the agreed `course_id` or an open `anchor`, with the real start time and evidence. An anchor-only entry uses the keystone's agreed course owner.

<a id="cl-guide-03"></a>
## Request identity and expected object versions

`inspect` returns `{revision, kind, id, version, data}`. Use the top-level object `version` under the key `kind/id` in `expected`; the global revision is not an object version. Bind every existing dependency read for the action and branch, including immutable records and applicable current page heads. New objects must be absent and do not belong in `expected`. Reuse current `resume.versions` and known evidence without rereading its unchanged contents. From a committed receipt, update the objects it actually changed to its `revision`; unrelated objects retain their versions. If a dependency changed or its version is absent, read only that named dependency and reconcile the actual change. `state` is a derived status view. Sample IDs and versions belong to the isolated fixture.

## Use the named examples and their branches

`action <name>` provides the current curated request and its named prerequisites. If no example exists, `covered: false` keeps that fact explicit. A synthetic statement supplies no authorization. Use the complete named dependency list for the branch you actually take. Examples are tested journeys with a specific setup. They do not describe all valid inputs or branches. Follow the current instance's operating entry and never initialize an existing learner instance just to see an example.

For first onboarding, keep missing facts unknown and write the nine editable sections of the proposed plan. Show the entire generated body and retain actual acceptance of the exact returned proposal hash before activation. Reuse real values from `inspect learning_plan <id>`; a changed language or body can change the hash. Then bind the real source, prepared Scope and planned activity before starting the session. The first-lesson examples use an isolated one-page text fixture. The optional question continuation keeps the learner's exact question, teacher's actual answer and learner's actual resolution separate. An unresolved question can remain saved. Closing a question does not issue another ticket.

`planning.reject` records a real rejection and keeps that proposal in history. A new proposal uses a new ID. Direct `course.create` needs its own specific learner decision. `teacher.overlay.revise` can revise presentation preferences or overrides while keeping fixed rules. These and the reading, engagement, governance and compounding examples are alternate paths. They add no prerequisites to an ordinary feedback/save turn.

For compounding examples, keep the actual reflection and actual method use, then retain the later original evidence before linking feedback. Bind the use, current method, owning activity/course or reading, and referenced evidence versions. A structured reference checks identity, scope and chronology. It cannot establish causation. Older free-text use evidence and requests without `source_refs` remain readable and supported. Later feedback can refer to a retired method's historical use without reactivating it.

`session.class.bind` reads the current, prior and actual root session versions. `retest.invalidate_duplicate` binds the target/original plans and their sessions. An actual confirmation, same class, unused pending target and reason are required.

### Imported recovery and retrospective classroom repair

Use `migration.*` recovery only for an imported object or stop with the named retained evidence. Keep the original facts and leave unverified mappings unresolved. For a recovered presentation or pending body, follow its actual evidence and current session requirements. A historical record cannot supply a new teaching permission or stand in for a current criterion. Read the action's caution before using a recovery example.

An actual classroom omission can be repaired even during the current class when the conditions of `comprehension.recover` above are met. When the block already has a retained answer and judgment, `comprehension.attribute_retrospective` can document a proven post-answer criterion even after class. Bind the original answer and presentation, actual criterion, presentation, evaluation and attribution times, and any known original answer time. Preserve the answer, criterion, verdict and cursor. These repairs record retrospective, non-independent evidence. Normal preparation, presentation, feeling, questions and next-block permission continue to apply.

## Read only the applicable procedure

`workflow` lists available task loops and `workflow <name> --language <zh|en>` opens one. The matching Python discovery/read interfaces are `list_workflows(language)` and `get_workflow(name, language)`. Listing and reading do not execute an action. `steps[].actions` lists possible actions and the step's conditions select its branch. `commands` identifies read or check entries. Use existing authorization for its actual purpose and reuse unchanged context. Wording, teaching style and tool-call count remain flexible. Use `keystone.record` and `keystone.confirm` for an applicable actual reasoning chain. Ordinary feedback needs no extra confirmation.

For feedback, use the actual answer and frozen criterion, give prompt judgment, save the answer/judgment/cursor, state the actual waiting condition and stop. Save only new facts. Use `session.close` for a break; formal activity completion uses its own closing path. For an uncertain commit use `lookup` on the original request before any identical retry. Resolve structural failures first. Return to the relevant step on a recoverable failure. If the same failure yields no new evidence, stop repeating the method and identify the actual blocker. Full validation belongs to migration, integrity investigation and release work.

## Six flows

### Restore the current stop

```text
resume → G.resume → active, same conversation and evidence unchanged → reuse
                  ├─ cold conversation → close old session / start actual session → G.source
                  └─ unclear route or pending cloud mapping → clarify / map → G.resume
G.source → current gate or G.opening
```

### Present and settle one block

```text
G.source + G.opening + G.criterion + applicable G.retest_entry + prior gate
→ G.block_permission → G.presentation (+ G.page_turn when needed)
→ G.block_confirmation ── correct and requests addressed ──→ state basis → next permission
                       ├─ wrong/uncertain → preserve latest answer → continue this block
                       └─ actual defer → retain open questions → possible later revisit
```

### Run a class-start check and formal retest

```text
G.retest_entry → verify scoped source → start actual check
→ record actual answer and judgment → end execution → actual class-check status
                   └─ G.retest_credit → formal result or preserved exception
actual check handled → G.source for new teaching → first new block
```

### Evaluate exercise evidence

```text
G.criterion → independent work or G.help → actual attempt → G.exercise_evidence
→ judged result and next question decision
→ rules 5 attributed vector with explicit unknowns → scoped review / eligible later use
```

### Close a learning activity

```text
G.close → read snapshot → save complete review / show ≤8 lines → actual learner decision
        ├─ completed or incomplete → commit actual outcome → report readable pages separately
        ├─ save or no clear decision → retain current work
        └─ stale review → prepare again → reconcile and show changed review
```

### Select and complete an examination

```text
G.exam → configured trigger → freeze scope and selected official criterion
       → actual open → G.exercise_evidence → actual submission → G.exam grading and settlement
       → follow-up retest, actual retake choice or incomplete close
       └─ missing trigger/coverage or exposed/short bank → verify or replenish → select again
```

## Clause references

Use these stable links from skill steps. Open only the rule relevant to the current action.

| Clause | Rule location |
|---|---|
| <a id="cl-entry-01"></a> `CL-ENTRY-01` | [runtime-entry](runtime-entry.md) |
| <a id="cl-entry-02"></a> `CL-ENTRY-02` | [runtime-entry.md#locate-the-installation-and-current-facts](runtime-entry.md#locate-the-installation-and-current-facts) |
| <a id="cl-entry-03"></a> `CL-ENTRY-03` | [g-resume](#g-resume) |
| <a id="cl-entry-04"></a> `CL-ENTRY-04` | [runtime-entry.md#locate-the-installation-and-current-facts](runtime-entry.md#locate-the-installation-and-current-facts) |
| <a id="cl-entry-05"></a> `CL-ENTRY-05` | [runtime-entry.md#protocol-chapters](runtime-entry.md#protocol-chapters) |
| <a id="cl-entry-06"></a> `CL-ENTRY-06` | [use-the-named-examples-and-their-branches](#use-the-named-examples-and-their-branches) |
| <a id="cl-block-01"></a> `CL-BLOCK-01` | [entry-teaching.md#cl-block-01](entry-teaching.md#cl-block-01) |
| <a id="cl-block-02"></a> `CL-BLOCK-02` | [entry-teaching.md#cl-block-02](entry-teaching.md#cl-block-02), [g-block-confirmation](#g-block-confirmation), [g-page-turn](#g-page-turn) |
| <a id="cl-block-03"></a> `CL-BLOCK-03` | [entry-teaching.md#cl-block-03](entry-teaching.md#cl-block-03) |
| <a id="cl-block-04"></a> `CL-BLOCK-04` | [entry-teaching.md#cl-block-04](entry-teaching.md#cl-block-04), [g-criterion](#g-criterion), [g-help](#g-help) |
| <a id="cl-block-05"></a> `CL-BLOCK-05` | [entry-teaching.md#cl-block-05](entry-teaching.md#cl-block-05) |
| <a id="cl-retest-01"></a> `CL-RETEST-01` | [g-retest-entry](#g-retest-entry) |
| <a id="cl-retest-02"></a> `CL-RETEST-02` | [g-retest-credit](#g-retest-credit) |
| <a id="cl-method-01"></a> `CL-METHOD-01` | [entry-teaching.md#cl-method-01](entry-teaching.md#cl-method-01), [use-the-named-examples-and-their-branches](#use-the-named-examples-and-their-branches) |
| <a id="cl-source-01"></a> `CL-SOURCE-01` | [g-source](#g-source) |
| <a id="cl-block-06"></a> `CL-BLOCK-06` | [entry-teaching.md#cl-block-06](entry-teaching.md#cl-block-06), [g-block-confirmation](#g-block-confirmation), [g-block-permission](#g-block-permission) |
| <a id="cl-practice-01"></a> `CL-PRACTICE-01` | [entry-teaching.md#cl-practice-01](entry-teaching.md#cl-practice-01) |
| <a id="cl-source-02"></a> `CL-SOURCE-02` | [g-resume](#g-resume) |
| <a id="cl-exam-01"></a> `CL-EXAM-01` | [g-exam](#g-exam), [entry-teaching.md#cl-exam-01](entry-teaching.md#cl-exam-01) |
| <a id="cl-close-01"></a> `CL-CLOSE-01` | [g-close](#g-close) |
| <a id="cl-close-02"></a> `CL-CLOSE-02` | [entry-teaching.md#cl-close-02](entry-teaching.md#cl-close-02), [g-close](#g-close) |
| <a id="cl-save-01"></a> `CL-SAVE-01` | [entry-save](entry-save.md), [cl-guide-03](#cl-guide-03) |
| <a id="cl-delivery-01"></a> `CL-DELIVERY-01` | [g-presentation](#g-presentation) |
| <a id="cl-delivery-02"></a> `CL-DELIVERY-02` | [g-block-permission](#g-block-permission) |
| <a id="cl-save-02"></a> `CL-SAVE-02` | [entry-save](entry-save.md) |
| <a id="cl-gov-01"></a> `CL-GOV-01` | [entry-checks](entry-checks.md) |
| <a id="cl-gov-02"></a> `CL-GOV-02` | [entry-checks](entry-checks.md) |
| <a id="cl-gov-03"></a> `CL-GOV-03` | [entry-checks](entry-checks.md) |
| <a id="cl-ext-01"></a> `CL-EXT-01` | [entry-external](entry-external.md) |
| <a id="cl-ext-02"></a> `CL-EXT-02` | [entry-external](entry-external.md) |
| <a id="cl-loop-01"></a> `CL-LOOP-01` | [read-only-the-applicable-procedure](#read-only-the-applicable-procedure) |
| <a id="cl-loop-02"></a> `CL-LOOP-02` | [read-only-the-applicable-procedure](#read-only-the-applicable-procedure) |
| <a id="cl-loop-03"></a> `CL-LOOP-03` | [read-only-the-applicable-procedure](#read-only-the-applicable-procedure) |
| <a id="cl-loop-04"></a> `CL-LOOP-04` | [read-only-the-applicable-procedure](#read-only-the-applicable-procedure), [entry-checks](entry-checks.md) |
| <a id="cl-guide-01"></a> `CL-GUIDE-01` | [use-the-named-examples-and-their-branches](#use-the-named-examples-and-their-branches) |
| <a id="cl-guide-02"></a> `CL-GUIDE-02` | [entry-save](entry-save.md) |
| `CL-GUIDE-03` | [cl-guide-03](#cl-guide-03) |
| <a id="cl-guide-04"></a> `CL-GUIDE-04` | [use-the-named-examples-and-their-branches](#use-the-named-examples-and-their-branches) |
| <a id="cl-guide-05"></a> `CL-GUIDE-05` | [use-the-named-examples-and-their-branches](#use-the-named-examples-and-their-branches), [g-source](#g-source), [g-opening](#g-opening), [g-block-confirmation](#g-block-confirmation) |
| <a id="cl-guide-06"></a> `CL-GUIDE-06` | [g-block-permission](#g-block-permission) |
| <a id="cl-guide-07"></a> `CL-GUIDE-07` | [g-presentation](#g-presentation), [g-page-turn](#g-page-turn) |
| <a id="cl-guide-08"></a> `CL-GUIDE-08` | [g-page-turn](#g-page-turn) |
| <a id="cl-guide-09"></a> `CL-GUIDE-09` | [g-presentation](#g-presentation) |
| <a id="cl-guide-10"></a> `CL-GUIDE-10` | [use-the-named-examples-and-their-branches](#use-the-named-examples-and-their-branches), [entry-external](entry-external.md), [entry-checks](entry-checks.md) |
| <a id="cl-guide-11"></a> `CL-GUIDE-11` | [use-the-named-examples-and-their-branches](#use-the-named-examples-and-their-branches), [g-retest-entry](#g-retest-entry), [entry-save](entry-save.md) |

<a id="rules6-operating-clauses"></a>

## Operating clauses inherited from rules6

These clauses originated with rules6 and remain applicable under rules 11 except where a current clause specifies newer behavior. The rules6 stream split remains a historical migration boundary.

<a id="cl-batch-01"></a>
**CL-BATCH-01**

`act --batch` accepts one request_id, initial expected map and ordered attributed steps. Every step uses its original planner and student gates in memory under one existing stream lock; one parent commit records all final effects and every actually referenced asset. Failure appends nothing. Retry and lookup use the parent ID and stream; child IDs are not receipts. Cross-stream batches are refused.

<a id="cl-learning-day-01"></a>
**CL-LEARNING-DAY-01**

`session.learning_day.record` records an actual learning day across midnight without closing the session or fabricating time. A new session can explicitly claim a previous pending retest plan, preserving original answers, results and execution history. No remaining slots means no retained remainder to claim; the new session's opening-check policy remains unchanged; `retest.plan.cancel` retains the learner’s actual cancellation statement.

<a id="cl-telemetry-01"></a>
**CL-TELEMETRY-01**

Telemetry is a pure append-only side stream with exact, estimated and unknown quality kept separate. Optional act telemetry is best effort after the main commit; a failure never rolls back learning. Open ScopeAnchor fields support all learning/practice domains. `read token-efficiency` reports cost and coverage, never mastery.

<a id="cl-dialogue-01"></a>
**CL-DIALOGUE-01**

Use `after_class.append` or `inquiry.append` after responding naturally. A dialogue has an open channel and optional anchor, no open/close gate, and advances_learning=false. It needs no classroom session. `lesson-export` links anchored after-class material; `inquiry-export` exports unanchored discussion.

<a id="cl-dialogue-02"></a>
**CL-DIALOGUE-02**

Preserve origin_channel and append promoted_to using `dialogue.bind`; subsequent discussion remains possible. A same-stream batch can record confirmed thought/supplement/link with source_discussion_ref and bind it. Discussion alone earns no learning credit.

<a id="cl-episode-01"></a>
**CL-EPISODE-01**

Project milestone evidence joins EpisodeVector and its existing consumers. Preserve original performance, real help and reliability. Unobserved dimensions stay unknown; open milestone, praxis, engagement and reading anchors do not require a classroom.

<a id="cl-praxis-01"></a>
**CL-PRAXIS-01**

`praxis.record` can save the actual action before feedback exists. `praxis.feedback.record` appends later real feedback. `completion.record` cannot use feedback-free praxis as completion evidence.

<a id="cl-subpart-01"></a>
**CL-SUBPART-01**

Use one optional layer of natural criterion subparts when the original question or explicit rubric needs it. Preserve whole-problem and historical grades; do not synthesize subparts or reinterpret old scores.

<a id="cl-group-01"></a>
**CL-GROUP-01**

Multiple active groups coexist, with explicit group_id separating plans and milestones. Time and progress accept classroom, course and open non-classroom anchors. Rhythm and overlapping courses are read-only navigation, never locks.

<a id="cl-group-02"></a>
**CL-GROUP-02**

Configured cross-course prerequisites guard actual course/milestone entry. A learner may knowingly waive them with a named student_waiver_quote in the original action; no separate approval action. Planning the constrained course remains possible.

<a id="cl-host-profile-01"></a>
**CL-HOST-PROFILE-01**

`read host-profile` renders the four-dimensional personal mirror from the main chain; full notebook refresh writes memory/host-profile.md, at most 2,500 UTF-8 bytes. It is regenerable, has no manual-edit hash lock, reads no host directories and never writes preferences back. Change preferences with student.update.

<a id="cl-stream-01"></a>
**CL-STREAM-01**

Growth and practice facts use transactions.jsonl, maintenance and rules use governance.jsonl, and observations use telemetry.jsonl. Journal remains a single-stream primitive; writes are routed by the static action table. Main replay needs only its own chain and original assets.

<a id="cl-stream-02"></a>
**CL-STREAM-02**

Offline splitting preserves the raw original chain, object data, original blob bytes and proof of local version remapping. The rules6 split contract refuses mixed-stream effects. The current runtime retains that boundary. Candidate rehearsal and verification do not authorize installation or migration of a live classroom.

<a id="cl-stream-03"></a>
**CL-STREAM-03**

Receipts and idempotency are scoped by (stream, request_id). Use lookup --stream governance for a governance result. A missing enabled stream is an error, not an empty successful fallback. Historical single-chain reads remain available; writes needing split storage require the explicit offline migration.

## Standalone reading

Use `read reading-resume [AR] [--book ID] [--document ID]` before any other business read. Select the only actively read book or present neutral choices. Read the stop, the arrangement specific to it and the book’s lasting preferences. A question about a paused book leaves it paused. An explicit restart of one paused book on a recording AR changes only that book. A paused AR needs its own restart decision. Upgraded and archived records remain historical.

If the reader bars looking ahead, add `--no-lookahead` on the first call and every relevant follow-up. Keep retrieval, display and reported progress separate. No fixed page window applies to an independent reading. For a permitted request use only as much original material as needed. Verify the specified local original with `--source FILE` before quoting or showing a section outline. A file fingerprint checks the edition but does not prove the text was read. Do not load the unfiltered profile, home, AR, full receipt, raw notes or prior summaries in the reading context. Keep course Scope checks unchanged.

Use `actions` and the named `action` for write capabilities. Reading fields require an explicit capability match, including location fields on a familiar action. Replace all example identities, words and versions. A stale or unsupported client stops before the affected write. Never repurpose a note or AR status for a reading position.

| Operation | Data and boundary |
|---|---|
| Register | Use `next_reading_id`. A main resource has role `book`, identity, title, edition, medium, locator and a list of documents with identity, title and locator. Store SHA-256 and physical PDF page count when verified. Use neutral identifiers and locators. A `reference` names its own edition and medium and links to book_id. To add a volume use `reading.resources.append` with a `document` resource and book_id. Never replace an existing document by matching title. |
| Locate | Use a positive PDF `page`, paper `printed_page`, chapter, section, paragraph or stable `position` code. Mark boundaries with `edge` (before_heading, after_heading, before, after, start or end). Keep free-text descriptions in the original attributed statement. |
| Save | `reading.progress.record` names the AR in id and the edition in book_id. A stop or actual ranges also require document_id. Store non-contiguous ranges as individual start/end pairs. A new stop clears an omitted next action. A status-only change or an added range preserves the stop. Use `reading.preferences.set` only for lasting mode or preview changes. Defaults are continue and off. |
| Record time | Supply actual seconds and a timezone-aware started_at on `time.record` with anchor_kind reading, anchor_id, book_id and document_id inside anchor. Use current reading and student versions. If the start is missing, retain the exact statement with the stop and report the pending time. Add time once when the missing fact arrives. Bad ownership rejects the entire batch. |
| Record a reaction | On `reading.note.record` keep reading_id, book_id, document_id, location, reaction, body, evidence and utterance. The utterance contains text, source and a zero-based half-open start/end span of Unicode code points. Preserve the selected words including punctuation in both body and student actor.text. Add a confirmed quotation to the same location in a new note using supplements and the original note version. Omit reaction on a supplement. OCR is a candidate. Use `--notes` with optional `--chapter` and `--section` only when requested. |
| Store an aid | With explicit permission append resource role material with identity, title, locator, book_id, document_id, kind (page_summary, navigation or section_guide), body, basis, source_sha256 and range (start/end). Separate original_sections, rationale and conflicts when regrouping. Use replaces to supersede a previous aid. Check the current file and verify permission for the entire extent before `--source FILE --material ID`. An aid never advances the main stop. |

For several facts from one utterance, use `act --batch` with the initial expected versions and one stable parent request ID. Give each step its own ID and actor. Pause the entire AR last. Check `verified` and the field names in `checks` for each step. After lost contact use `lookup` on the parent ID. Only repeat the identical request if needed. A compact receipt can confirm persistence while identifying missing fields. Do not issue a duplicate write. Full audit with `lookup --request` or `read reading <id>` may include unread text or other books and belongs in a separate, explicitly requested context.

