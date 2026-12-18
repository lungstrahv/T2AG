# Using T2AG (0.3.4 User Guide)

> **What lives here**: Your learner-facing manual for T2AG—covering setup, resuming across chats, classroom modes, practice and mistake retests, clean session closing, and token tracking.
> **Who writes & reads**: Maintained with each runtime release (and exportable as an offline HTML guide via `guide`); written for learners who want to know how sessions work and where their records live.
> **When to come here**: Open this guide when starting a new course, checking why the teacher pauses before moving on, finding your handouts and answers, or preparing a safe upgrade.

[中文使用指南](user-guide.zh.md) · [Flow Atlas](t2ag-flow.en.md) · [Structure](structure.en.md) · [Instance layout](instance-layout.en.md) · [Token estimates & host usage](token-estimation.en.md) · [Synthetic walkthrough](english-walkthrough.md)

T2AG brings your textbooks, explanations, worked examples, practice, honest feedback, and long-term plans together in one local folder you own. Depending on the material and your preferences, the teacher can explain directly or guide you step by step with questions. Every lesson records what was actually taught, answered, and confirmed—getting one question right counts as evidence for that moment, never as automatic proof of permanent mastery.

---

## 1. Getting started

Begin with a normal conversation about what you want to learn and how you like to study. There is no upfront questionnaire to fill out. Whenever convenient, share your textbooks, background, schedule limits, or styles you want the teacher to avoid (such as unexplained metaphors). Anything you do not mention stays blank (`not_provided`) or clearly marked as an editable assumption.

Before any course is created, T2AG shows you a complete, editable study plan. Every new space starts with one default teacher (`T001`) and a shared overlay carrying non-overridable anti-spoiler and emotional-safety guardrails. You can revise any part of the plan, pick a different teacher, or turn the plan down altogether.

```text
Your goals, books, and study preferences
  ↓
A complete editable plan (courses, default teacher T001, and schedule)
  ↓
Your confirmation (revise freely or decline)
  ↓
Courses (e.g., MATH101) & group (e.g., G01) created → notebook built → Lesson 1 ready
```

### Course types and flexible side tracks

Different goals verify progress in different ways:

- **`Mastery`**: Standard textbook, goal-led, or project-mode study grounded in comprehension checks and practice.
- **`Project`**: Verified through concrete, reproducible external milestones.
- **`Praxis`**: Built for real-world action, preserving external feedback and honest uncertainty.
- **Course groups (`schedule`)**: Coordinate your weekly study rhythm across courses without inventing artificial milestones.
- **Lightweight reading (`AR`) & flexible bindings (`R`)**: Follow a reading question across several books before ever turning it into a formal course. Neither `AR` reading nor flexible `R` bindings consume your course-group time budget automatically.

### Language settings

English and Chinese run on the exact same codebase and `rules6` ledger format:

- Commands that read or export views accept `--language en` or `--language zh` for a temporary display override. Without it, T2AG follows `student/current.language` (falling back to Chinese on older profiles without that field, while unbound static workflow help defaults to English).
- Display overrides **never** translate your textbooks, saved handouts, or original answers, and never rename folders already on disk.
- New English instances create `10_student` through `90_governance_records`; existing Chinese instances keep their Chinese-edition folders (`10_学生` through `90_治理记录`).

---

## 2. Picking up where you left off

Open your study folder's root `README.md` for the big picture, and `memory.md` beside it for your current stopping points, active courses, and open follow-ups. Nine numbered folders organize everything—your profile, teachers, plans, courses, built-in skills, distilled methods, resources, external links, and governance records. Markdown links keep clean UTF-8 names without ugly percent-encoded text. For the full folder map, see the [structure guide](structure.en.md) and [instance layout guide](instance-layout.en.md).

Editing a notebook page leaves your saved progress unchanged. When a refresh would overwrite edits to a page tracked in `.notebook-manifest.json`, T2AG reports `VIEW_CONFLICT` and keeps the edited file. Save your notes separately before resolving the conflict.

**Keep personal notes out of `memory/host-profile.md`.** A full `notebook` refresh replaces this read-only summary, including any text you added. To change a preference, ask the teacher to save it in your profile.

### Resuming a course in a fresh chat

Tell your teacher which course to continue (for example, *"Continue `MATH101`"*). If you simply say *"Class"*, the teacher asks first whether you want to pick up from your saved stop or review.

Running `resume <course>` loads a compact recovery packet (targeted under 8.5 KB on the standard benchmark, scaling naturally with live course history) with four essentials pinned up front:

- **Teaching floor (`teaching_floor`)**: Keeps your teacher's core rules, your personal communication boundaries (`personal_taboos`), and a one-line delivery rule visible on every session start.
- **Active rubric (`current_criterion`)**: Includes the current block's frozen grading criteria so feedback stays consistent across chats.
- **Warm handoff (`continuation_orientation`)**: When you return to an unfinished lesson in a new conversation, the teacher opens with 2–3 grounding sentences—where you stopped, where you sit in the lesson map, and why any class-start retest is coming up—instead of dropping a cold question out of nowhere.
- **Pacing reference (`pacing_reference`)**: Shows how previous lessons in the same course were sized so new blocks stay comfortable and consistent.

### Reading the real textbook each session

Every new conversation on a textbook lesson must actually inspect the pages in the active `LessonScope` before teaching. Pages with formulas, diagrams, or sensitive layouts require full-page rendered images (PNG); pages confirmed safe as plain text may use `verified_text`.

Whenever both `verified_text` and scanned page PNGs exist, the teacher runs `source-edition-check` against the PNG layout first to confirm section headings, worked-example numbers, and theorem order—so nothing gets skipped or misnumbered.

---

## 3. How a classroom session works

```text
Inspect current textbook pages (fresh in this conversation)
  ↓
Lesson overview + ASCII knowledge tree & route check (session.opening)
  ↓
Freeze this block's rubric + issue one-shot permission (at most one new block per round)
  ↓
Handout-guided study (handout_guided)   OR   Stepwise Q&A (stepwise_qa)
```

Each textbook lesson keeps one stable handout at `exports/<course>/<lesson>/teaching_log.md`, while your original answers, teacher feedback, feelings, and stopping points stay cleanly separated in `learning_record.md`.

### Two study rhythms

- **Handout-guided (`handout_guided` + `log_first`)**:
  Best for dense textbook sections, definitions, and theorems. The teacher writes the full explanation into `block.body`, gets permission for that block, and stages it into `teaching_log.md` (`classroom-reply <reply.json>` in `log_first` mode; `lesson-stage <ticket>` for other handout modes or recovering receipts on spent tickets).
  In chat, the teacher sends only a **three-line pointer card**—never pasting the whole handout or proof into chat:
  1. A standalone clickable line link (`teaching_log.md#L<line>`).
  2. One sentence orienting you to the block.
  3. One concise check question (showing only the problem statement first on worked examples, and taking long proofs one branch at a time).
  When moving to a new textbook page, the teacher first notes what the previous page covered, announces the new PDF and printed page numbers, and shows the updated lesson tree. Once the link is shared in chat, the teacher records `block.present` and refreshes the files via `lesson-export`.
- **Stepwise dialogue (`stepwise_qa` + `direct_chat`)**:
  Best for problem sets, working out proofs interactively, and oral checks. The teacher freezes the core goal and rubric upfront, walks through small questions turn by turn in chat, and records presentation and assessment once the core idea is covered (stopping early saves only your actual stopping point).

### Pausing to think, asking questions, and moving on

- **"Let me think" really pauses**: Whenever you say *"Let me think"* on an example, proof, or check question, the teacher stops immediately—no derivation, no hints, no extra questions, and no rushing ahead in the ledger.
- **Checking understanding and advancing**:
  ```text
  Your answer + frozen rubric   → concrete feedback (asking for steps if only a bare answer was given)
  Answer + judgment + stop      → saved via act / act --batch ("saved" is announced only after receipt)
  Latest answer judged correct  → [1] Explain what you got right → [2] Ask how it felt and whether questions remain
                                → [3] Once this gate closes, name the next block and get your one-time consent for it
  ```
- **Syncing useful Q&A into your handout**: When a classroom question answered via `question.answer` is worth keeping, setting `sync_to_handout=true` adds it into the managed Q&A section of `teaching_log.md` and returns its exact line link.
- **Quick note vs. new block**: Short clarifications stay attached to the current block via `block.supplement.record`. If an explanation grows into a full multi-step proof or a missing textbook example, the teacher splits it cleanly into a new block with `lesson.prepare_next` inside the same session.
- **Deferring a heavy block**: If a section feels too dense right now, use `block.defer` to set it aside (any open questions stay visible at class start and close) and come back later with `revisit`.

For full step-by-step diagrams of every gate, see the [Flow Atlas](t2ag-flow.en.md).

---

## 4. Practice, interactive labs, and mistake retests

### Exercises and the Hint Gate

Exercise sets keep textbook problem order separate from your teacher's sequence. Every attempt, handwritten photo, frozen rubric, and review is preserved verbatim. Multi-part problems can also freeze per-part rubrics (`criterion.subparts`) for granular feedback.

When the **Exercise Hint Gate** is active:

- Asking about a general concept gets a clean explanation of that concept—without quietly bridging back to solve your active problem.
- Directional hints, named references, and full solutions each require separate consent tied to that specific problem and tier.
- If the teacher accidentally gives too much away, that shows up in the assistance record without counting as your mistake.
- Extra practice problems are never pushed unasked; they are strictly opt-in and clearly labeled as teacher-generated supplements.

### Verifying science and math explorations

For physics and non-lab sciences, routine derivations use quick dimensional, limiting-case, or dual-path checks. For milestone or counterintuitive topics, `lab-export <spec>` builds a self-contained offline dual-pane Fold Atlas HTML lab—only after clearing three checks:

1. Your own written blind prediction is recorded first.
2. Mark at least one branch as `valid: true`. On **every** such branch, the absolute residual at **each** sample must be within tolerance.
3. The exported HTML contains zero external URLs and respects existing files on disk.

### Mistake retests and 4D comprehension maps

When a course has active or aged mistakes, a class-start check runs before the first new block of the session (you choose whether checks run every class or when due, and you can skip any session transparently via `retest.skip`).

Retests always use fresh variant problems rather than repeating exact old wording. T2AG keeps classroom execution separate from formal mistake-cycle credit:

- **Unassisted correct**: advances the mistake cycle cleanly.
- **Assisted correct**: preserved as helpful practice without faking independent mastery.
- **Spoiled prompt**: flagged as contaminated so you get a clean retest later.

Several read-only views help you see progress honestly without collapsing everything into one vague number:

- `read progress <course>` — separates PDF page position, covered activities, and your confirmed whole-course progress.
- `read comprehension-depth <course>` and `comprehension-atlas <course>` — track four independent dimensions (unpacking premises, boundary counterexamples, refuting specious arguments, and delayed retention) and highlight fluent-sounding blind spots whose boundaries have not been tested yet.
- `knowledge verification <course> <anchor>` — shows longitudinal evidence for a concept without inventing an artificial mastery score.

---

## 5. Switching between phone and computer

If you control a session on your computer from your phone, both devices share the exact same local instance, textbooks, and stopping point—no mirroring or cloud upload is needed. After a brief disconnect, check whether the last command committed before retrying so study time and answers are never counted twice.

Explicit cloud exchange is only for an isolated remote chat that cannot reach your local files:

- `retain_only` preserves the raw note without changing stopping points or study timers.
- `evidence_only` logs reported study duration and candidate observations.
- Adopting progress always keeps unfinished local confirmation gates intact until mapped locally.

---

## 6. Saving, closing, and automatic refresh

Saving mid-lesson (with `act` or an atomic same-stream `act --batch`) never pauses or closes your class.

Ending only this session preserves your activity and stopping point. To close the activity, the teacher follows these steps.

1. The teacher runs read-only `close-prepare` (and may run coverage or score checks in parallel when your host supports subagents).
2. The teacher saves the full review and shows **at most 8 lines** of highlights, remaining work and the proposed outcome. The proposal stays pending until you decide. Closing the activity requires your explicit agreement to that version and outcome.
3. When you end the session, `session.close` separately records your real study duration and learner-timezone study day in the ledger.
4. T2AG then runs `refresh_on_session_close`. It refreshes the top-level `README.md` and `memory.md`. When the session belongs to a course, it also refreshes the course index (`40_courses/README.md` in an English layout) and that course's own `README.md`. It updates their fingerprints in `.notebook-manifest.json`.

If any of these pages has conflicting edits, `readable_pages` reports `VIEW_CONFLICT`. The refresh stops and your closing record stays saved.

Exploratory questions asked after class closes are recorded as neutral `dialogue` and never alter the closed lesson.

---

## 7. Updating plans, building methods, and checking token usage

You can revise course titles, goals, or future Mastery modes anytime with `course.definition.revise`, and adjust group budgets, schedules, or closing thresholds with `group.plan.revise`. Changes take effect on the next natural cycle while leaving past evaluations intact.

Thoughts preserve your exact wording. Candidate methods track real `method_use` and calibrate against later results so helpful habits compound instead of drifting. Custom study rules live separately on `governance.jsonl`; after logging `maintenance-complete`, open a fresh conversation before returning to class.

### Passive token tracking (`host-usage`)

Rather than asking classroom agents to guess token usage mid-lesson, scan local session logs passively from Codex, Antigravity, and Claude Code anytime after class:

```console
# Read-only preview by default (0 bytes changed; includes Codex rate-limit snapshot)
python -m t2ag_next --instance ./my-instance host-usage --host all

# Idempotently append exact spans to _store/telemetry.jsonl and inspect efficiency by role
python -m t2ag_next --instance ./my-instance host-usage --host all --apply
python -m t2ag_next --instance ./my-instance read token-efficiency
```

See [Token estimates and actual usage](token-estimation.en.md) for the full breakdown.

---

## 8. Storage, upgrades, and privacy boundaries

Under `_store/`, T2AG reads ordered `v1–v4` journal histories (keeping older `v1–v3` prefixes intact byte for byte) and writes every new entry in `Journal v4 / checker 2 / rules6` across three separate plain-text streams plus read-only `blobs/`:

- `transactions.jsonl` — lessons, blocks, original answers, judgments, retests, plans, and methods.
- `governance.jsonl` — issues, custom rules, and maintenance records.
- `telemetry.jsonl` — optional token usage spans.
- `blobs/` — immutable SHA-256 copies of textbooks, rendered pages, and handwritten answer photos.

### Compatibility and safe upgrades

- **`0.3.2`, `0.3.3`, and `0.3.4` are directly compatible**: they share the exact same journal format and `rules6` action set, so upgrading needs zero ledger migration. Release `0.3.4` adds Claude Code support in `host-usage`, the 4-question semantic registry for all 34 `doctor` checks (`doctor --semantics`), offline Fold Atlas labs (`lab-export`), 4D comprehension maps (`comprehension-atlas`), and protected long-form reading sidecars (`ar-annotation` for `AR-NNNN.annotation.md`).
- **By default, your study folder stays in the original runtime** under `instance/`. An upgrade points the new runtime to the same folder. Check `instance_path` in the new `installation.json` and keep the old directory in place while it holds the active instance.
- **Older single-stream installations** (including `0.3.1` and `0.3.2a1`) need an offline split before new writes. End your session and back up both the runtime and the whole study folder. Follow the single-stream procedure in section 5 of `INSTALL.en.md` in the new release source. Keep the original pair and any later study records. Older runtimes cannot read a split instance.
- **Anki deck settings preserved**: existing `anki-decks.json` preferences carry over automatically on upgrade (new instances default to `T2AG Inbox` and `T2AG Roots`).
- **Clean public packages**: public distributions include only the generic runtime, bilingual guides, and protocol chapters—never personal instances, books, or host logs.
