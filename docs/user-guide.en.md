# Using T2AG (0.3.4 User Guide)

> **What lives here**: The complete learner-facing guide to T2AG — covering onboarding, cold/warm session recovery, handout-guided and stepwise-Q&A classroom modes, exercises and mistake retests, automatic stopping-point refresh on close, cross-device continuity, and passive token accounting.
> **Who writes & reads**: Maintained alongside each runtime release (and rendered into an offline HTML guide via `build-guide`); read by learners to understand their rights, classroom gates, and file locations.
> **When to come here**: Come here when starting a new course, checking why the teacher pauses at each gate, locating your handouts and answer records, or reviewing safe upgrade and backup rules.

[中文使用指南](user-guide.zh.md) · [Flow Atlas](t2ag-flow.en.md) · [Structure](structure.en.md) · [Instance layout](instance-layout.en.md) · [Token estimates & host usage](token-estimation.en.md) · [Synthetic walkthrough](english-walkthrough.md)

T2AG connects source material, direct explanations, worked examples, practice, authentic feedback, and long-term study plans inside an auditable local space. A teacher may explain directly or guide step by step through questions as the material and your preferences require. It records what was actually taught, answered, and confirmed — a single correct answer is evidence for that episode, never automatic proof of permanent mastery.

## Getting to know you

Begin naturally with what you want to learn and how you prefer to study. Share any textbooks, background, schedule constraints, or personal expression taboos (such as avoiding vague metaphors) whenever convenient; there is no mandatory questionnaire to complete upfront. Unstated facts remain `not_provided` or explicitly labeled plan assumptions. After choosing English or Chinese, you review a complete, editable reference plan before any course is created. Every new space includes one default teacher (`T001`) and one shared overlay carrying non-overridable anti-spoiler and emotional-safety red lines; you may revise any parameter, switch to another registered teacher, or decline the plan altogether.

```text
Your goals, source materials, and preferences
↓
Complete editable courses, default teacher T001, and schedule
↓
Your confirmation of the actual plan (revise or decline freely)
↓
Create courses (e.g. MATH101) & group (e.g. G01), render the nine domains, and begin Activity 1
```

English and Chinese share the exact same runtime code and `rules6` journal contract. Supported read and export commands accept a temporary `--language en` or `--language zh` display override; otherwise output follows `student/current.language` (falling back to Chinese on legacy profiles without it, while unbound static workflow help defaults to English). Display overrides **never** translate source textbooks, saved lesson bodies, or your original answers, nor do they rename an existing reading layout on disk. New English instances create `10_student` through `90_governance_records`; existing Chinese instances keep `10_学生` through `90_治理记录`.

Course types match how work is verified: `Mastery` supports textbook, goal, and project modes; `Project` uses reproducible external milestones; `Praxis` preserves real-world actions, external feedback, and explicit uncertainty. A `schedule` group organizes study cadence without inventing artificial milestones. Low-governance AR reading can span multiple books under one inquiry before you ever decide to promote it into a course, and neither AR reading nor R flexible bindings consume group time budgets automatically.

## Resume learning and cross-session orientation

Open your instance's root `README.md`, with `memory.md` beside it showing current stopping points, active courses, and open follow-ups. Nine numbered domains organize your profile (including AR reading and EG practice), teachers, learning plans, courses, skills and rules (expanding summaries for all 14 built-in skills), compounding methods, resources, external interfaces, and governance records. Same-repo Markdown links retain clean UTF-8 titles without `%E6` percent-encoding noise. See the [structure guide](structure.en.md) and [instance layout guide](instance-layout.en.md) for full directory maps. Because these pages are generated from committed journal state, editing a Markdown view never alters learning progress, and manual edits are protected by `VIEW_CONFLICT` pre-checks before any refresh writes to disk.

Tell your teacher which course to continue (for example, "Continue `MATH101`"; if you say only "Class", the teacher asks first whether to continue from the saved stop or review). The `resume` packet (targeting `< 8.5 KB` on the standard synthetic benchmark while scaling naturally on live courses) keeps essential classroom context pinned at the top:

- **Non-truncatable teaching floor (`teaching_floor`)**: extracts the effective teacher's core clauses, **pins your personal expression taboos at the top**, and gives a crisp one-line rule for the active delivery mode;
- **Inline frozen rubric (`current_criterion`)**: embeds the active block's frozen grading rubric directly so cross-session grading never misses criteria;
- **Cross-session continuation orientation (`continuation_orientation`)**: when resuming an already-opened, unfinished lesson in a new conversation, prompts the teacher to open with a warm 2–3 sentence orientation (last stop, position in the lesson tree, and why any class-start retest triggered) rather than dropping a bare question out of nowhere;
- **Historical pacing reference (`pacing_reference`)**: surfaces completed-lesson block counts and body sizes from the same course so new block slicing stays balanced.

Every cold conversation on a textbook lesson must actually read appropriate evidence for each page in the active `LessonScope`. Layout-critical or unflagged pages require full-page rendered images (PNG), while pages confirmed plain-text-safe after viewing the full page may use `verified_text`. **Source-slicing safeguard**: whenever migrated `verified_text` and original textbook scan PNGs coexist, the teacher must inspect the PNG page layout to verify section headings, worked-example numbers, and theorem order before slicing blocks so no example or theorem is silently skipped.

## Classroom flow: dual modes, three-line cards, and three gates

```text
Original textbook pages & layout verification (consumed in this session)
↓
Lesson overview + ASCII knowledge tree & route feeling check (session.opening)
↓
Per-block frozen criterion + one-shot permission ticket (at most one new block per round)
↓
Handout-guided delivery (handout_guided)  OR  Stepwise dialogue (stepwise_qa)
```

Each textbook Mastery lesson maintains one stable handout at `exports/<course>/<lesson>/teaching_log.md`, while keeping your original answers, judgments, feelings, and stopping points in a separate `learning_record.md`:

- **Handout-guided delivery (`handout_guided` + `log_first`)**: the teacher stores the complete explanation, derivation, or worked-example statement in `block.body`, obtains permission for that block, and runs `classroom-reply <reply.json>` to append it safely into `teaching_log.md` (preserving existing bytes and manual notes; page turns first announce previous-page coverage, the new PDF/in-book page numbers, and the new classroom tree in chat; other handout modes or spent-ticket receipt recovery continue using `lesson-stage <ticket>`). **Chat then sends only the fixed "Three-Line Pointer Card"**: (1) a standalone clickable line link `teaching_log.md#L<body_line>`; (2) a one-sentence structural signpost (**never pasting the handout prose or full proof into chat**); and (3) one concise confirmation question (showing only the problem statement first on worked examples, and walking one logical branch at a time on long proofs). After sharing the link, the teacher commits `block.present` and runs `lesson-export`.
- **Stepwise dialogue (`stepwise_qa` + `direct_chat`)**: freezes the core trunk and rubric and obtains permission upfront without exposing a full handout first, walking through micro-questions interactively in chat and recording presentation and assessment once the core trunk is covered (an early stop records only the real stopping point).
- **"Let me think" quiet-thinking safeguard**: whenever you say "Let me think" ("我思考一下") on an example, proof, or check question, the teacher stops immediately — **zero derivation, zero hints, zero extra prompts, and no premature ledger batching** — waiting quietly until you speak next.

Answering, Q&A sync, and advancing follow explicit gates (see the [Flow Atlas](t2ag-flow.en.md) for full character diagrams):

```text
Your actual answer + frozen criterion → prompt mathematical feedback (asking for working if only a bare answer was given)
Answer + judgment + stopping point    → single act or atomic same-stream act --batch → say "saved" only after receipt
Comprehension confirmed               → [1] Closure statement → [2] Feeling/question gate → [3] Single next-block consent
```

- **Same-source Q&A sync (`sync_to_handout`)**: when a doubt answered via `question.answer` has lasting study value, passing `sync_to_handout=true` automatically renders that Q&A into the managed clarification section of `teaching_log.md` and returns its exact line number.
- **Clarification vs. new block**: `block.supplement.record` keeps brief clarifications on the current block; if a supplement grows into a long multi-step proof or missing textbook example, the planner advises splitting it into a proper block via `lesson.prepare_next` inside the same session and unchanged Scope.
- **Right to defer**: use `block.defer` anytime a block feels too heavy right now (carrying open doubts visibly at start and close) and return to it later via `revisit`.

## Practice, exams, and mistake retests

Exercises keep textbook order distinct from teaching order and preserve every attempt, handwritten photo, frozen rubric (supporting per-subpart grading via `criterion.subparts`), and review. With the Exercise Hint Gate enabled, conceptual questions explain only the concept asked without bridging back to solve the current problem; directional hints, named references, and full solutions require separate level- and problem-bound consent. Instructor over-assistance affects independence metadata without counting as your mistake. Extra practice problems are strictly opt-in and labeled as teacher-generated supplements. For physics and non-lab sciences, routine concepts use lightweight dimensional/limiting/dual-path checks, while milestone inquiries run `lab-export <spec>` through three hard gates (attributed blind prediction → invariant residual tolerance → zero-external-URL offline dual-pane Fold Atlas HTML).

When a course has active or aged mistakes, the class-start check gate runs before the session's first new-block ticket (configurable per session or when due, or explicitly skipped via `retest.skip`). Retests always use variant problems (with `variant.create` guarding valid string IDs and duplicate formal probes, and `criterion.create` checking active slot coverage) and separate classroom check execution from formal mistake-cycle credit: independent success advances the cycle, assisted success retains evidence without faking independent transfer, and spoiled prompts mark contamination. `read progress <course>` separates physical PDF position, adopted activity coverage, and learner-confirmed whole-course progress; `read comprehension-depth <course>` and `comprehension-atlas <course>` project four uncollapsed understanding axes and flag unprobed-boundary blind spots; `knowledge verification <course> <anchor>` inspects longitudinal evidence for an anchor without inventing a global mastery score.

## Continue between phone and computer

Controlling a session on the same computer from your phone shares the exact same instance, sources, and stopping point with no mirror upload. After a brief disconnect, check whether the last request committed before continuing so time and answers are never counted twice.

Explicit cloud exchange is needed only for an independent remote conversation that cannot reach the local instance: `retain_only` preserves raw text without changing stops or timers; `evidence_only` logs reported duration and candidate evidence; adopting progress keeps unfinished local confirmation gates intact pending local mapping.

## Save, close, and automatic incremental refresh

Saving at any moment (via single `act` or atomic same-stream `act --batch`) never pauses or closes your lesson.

When you say naturally, "Let's end here for today and save the rest for next time," the teacher runs read-only `close-prepare` (optionally delegating read-only coverage/score checks to subagents in parallel), saves the complete closing review, and shows **at most 8 lines** of key points in chat for your confirmation. Once `session.close` commits actual study time and learner-timezone study days, the runtime **automatically runs `refresh_on_session_close`**: updating only root `README.md`, `memory.md`, and the closed course's `README.md` while merging their fingerprints into `.notebook-manifest.json` (leaving all other hundreds of managed pages untouched, and reporting `VIEW_CONFLICT` without rolling back the committed journal if a target page was manually edited). Post-close exploratory questions are recorded as neutral `dialogue` without altering the closed lesson.

## Plans, compounding governance, and passive token accounting

Revise course titles, goals, or future Mastery modes with `course.definition.revise`, and adjust group budgets, cadence, or closing thresholds with `group.plan.revise` (taking effect on the next natural cycle/assessment while preserving historical evaluations). Learner thoughts keep your exact wording; candidate methods record actual `method_use` and calibrate against subsequent evidence. Instance custom rules write to `governance.jsonl`; after logging `maintenance-complete`, start a clean conversation before resuming class.

To inspect real token costs without asking classroom agents to self-report live usage, run the passive collector anytime after study:

```console
# Read-only preview by default (0 bytes changed in the instance; includes Codex rate-limit preview)
python -m t2ag_next --instance ./my-instance host-usage --host all

# Idempotently append exact spans to _store/telemetry.jsonl and read role-split efficiency
python -m t2ag_next --instance ./my-instance host-usage --host all --apply
python -m t2ag_next --instance ./my-instance read token-efficiency
```

See [Token estimates and actual usage](token-estimation.en.md) for full details.

## Migration, three-stream storage, and safe upgrades

This runtime reads ordered `v1–v4` journal chains (preserving `v1–v3` historical prefixes byte-for-byte) and writes every new transaction in `Journal v4 / checker 2 / rules6`, physically separated under `_store/` into `transactions.jsonl` (learning), `governance.jsonl` (custom rules & maintenance), and `telemetry.jsonl` (token spans), alongside read-only SHA-256 `blobs/`.

- `0.3.4`, `0.3.3`, and `0.3.2` share the exact same journal format and `rules6` action set, requiring zero ledger migration (`host-usage` covers Codex, Antigravity, and Claude Code; `doctor --semantics` exposes the 4-question semantic registry across all 34 checks; `ar-annotation` safely manages long-form `AR-NNNN.annotation.md` sidecars preserved by `notebook`).
- Upgrading from older single-stream runtimes (`0.3.1` or `0.3.0`) requires an authorized stopped-class maintenance window and paired program + instance backups; once multi-stream or newer rules records are written, older runtimes refuse to open the upgraded instance to protect data integrity — never downgrade by swapping the runtime directory alone. Existing `anki-decks.json` preferences are preserved automatically (`T2AG Inbox` and `T2AG Roots` on brand-new instances).
- Public distributions ship only the generic runtime, bilingual guides, and protocol chapters — never personal instances, books, or host logs.
