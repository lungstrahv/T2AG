# T2AG 0.5.0 English Guide

> Back to Overview: [`../README.md`](../README.md) · Install & Upgrade: [`../INSTALL.en.md`](../INSTALL.en.md) · 中文导览: [`../zh/README.md`](../zh/README.md)
> Flow Maps: [`../docs/t2ag-flow.en.md`](../docs/t2ag-flow.en.md) · Complete User Manual: [`../docs/user-guide.en.md`](../docs/user-guide.en.md)

**Return to the book you put down or the problem you left half solved.** T2AG keeps your place, original answers and hints in a local study folder. Give a new AI agent access to the same folder to continue in a fresh chat.

Say you started listing the possible outcomes of two dice in a table yesterday. Ask the agent to bring back what you wrote and give you time to finish it. If you're unsure whether you missed a case, ask it to check just one row. On a different problem, you can pull up the method you saved and decide for yourself whether a table fits.

- **While reading**, follow a handout section by section or switch to a dialogue. Keep a separate bookmark for each book you read on your own.
- **When submitting work**, send a correction and an answer to a new question together. Each response stays tied to its original question and requirements.
- **During everyday review**, choosing a method, recalling a condition without help and applying the method can be assessed separately. Formal exams follow their own rules for reference materials.

Start with the [installation guide](../INSTALL.en.md). Before upgrading, back up the old program and the complete study folder. Records and backups can contain plain text. Keep them outside public repositories.

---

## 1. Where your study records live

By default, `install` puts your study folder inside the runtime at `t2ag-runtime/instance/`. An upgrade creates a new runtime and points it to that same folder. Check `instance_path` in the new `installation.json`. **Keep the old runtime in place if your active study folder is inside it.**

You can also [bind a separate study folder](../INSTALL.en.md#bind-instance), as in this example.

```text
<your-workspace>/
├─ t2ag-release-source/       [1. Release Source] This repository; used to package and install
├─ t2ag-runtime/              [2. Installed Runtime] Created by `install`; easy to upgrade side by side
│  ├─ AGENTS.md               Startup guide read by your AI agent
│  ├─ installation.json       Records your chosen language (`en`) and personal instance path
│  ├─ docs/                   User manuals, flow maps, teaching protocols & default teacher template
│  └─ t2ag_next/              Pure Python standard-library runtime (no required third-party packages)
└─ my-learning-instance/      [3. Personal Study Folder] Owned by you; holds ledgers, assets & notebooks
   ├─ _store/                 Append-only plain-text journals (learning, governance, token usage)
   ├─ exports/                Per-course handouts, learning records, offline labs & comprehension atlas
   ├─ README.md & memory.md   Human-readable home page and recent study memory
   └─ 10_student .. 90_.../   Nine organized Markdown notebook directories
```

- For an existing study folder, check its language and `instance_id` before binding it to a runtime.
- **Explicit language choice**: Pass `--language en` (or `--language zh`) during `install` or `init` so the folder names and interface match your preference rather than guessing from OS settings.

---

## 2. What Lives Inside Your Notebook (`10_student` to `90_governance_records`)

Running `notebook` builds a readable Markdown directory tree from your underlying ledgers, ready to open in any text editor or note app:

| Folder | What You Will Find There |
|---|---|
| `10_student/` | Your learner profile, preferences, personal study boundaries, books in progress (`reading/`), and ongoing practices (`engagements_EG/`) |
| `20_teachers/` | Built-in instructor template (`T001`), your personal customizations (`overlays/`), and course-to-teacher assignments |
| `30_learning_plans/` | Your study conditions, curricula, draft proposals, and confirmed plans over time |
| `40_courses/` | Per-course homepages (`README.md`), ASCII knowledge graphs, lesson handout links, exercises, and mistake retests |
| `50_skills_and_rules/` | Quick summaries of the 14 built-in study workflows plus any custom rules you have added |
| `60_methods/` | Cross-course thoughts, reflections, methods, keystones, and notes on what worked |
| `70_resources/` | Imported textbook metadata, page mappings, and shared reference indices |
| `80_interfaces/` | Read-only external checks and cross-project exchange notes |
| `90_governance_records/` | Logged issues (`problemlog`), maintenance records, and `changelog` |

> **When you finish a session**, T2AG saves your stopping point and study time first. It refreshes `README.md` and `memory.md`, plus the course index and the course homepage when a course is linked. Conflicting edits to these pages stop the refresh and leave your session saved.
>
> Keep personal notes in a separate file. Running `notebook` replaces the read-only summary in `memory/host-profile.md`, including any edits you made there.

---

## 3. Two Study Rhythms and Everyday Habits

Different material calls for a different pace. Under the same ledger, each course or block can move in whichever rhythm fits best:

1. **Handout-Guided (`handout_guided`)**
   Works well for reading dense textbook sections and breaking down theorems. The agent writes the current block's handout into `exports/<course>/<lesson>/teaching_log.md` and keeps the chat clean with three short lines: a direct link to the exact line in the handout, a one-sentence signpost, and one question to think through. Helpful follow-up Q&A during class can also be synced back into the same handout.
2. **Stepwise Q&A (`stepwise_qa`)**
   Works well for problem sets, working out proofs step by step, and oral retests in shorter back-and-forth turns.

A few practical habits are built into daily sessions so the agent stays helpful without getting in your way:

- **Your preferences travel with `resume`**: Every `resume <course>` loads your personal study preferences, teacher defaults, and the current block's rubric up front, so you do not have to repeat them in every new chat.
- **Smooth pick-up across chats**: When continuing an unfinished lesson in a fresh conversation, the agent reviews what was already covered and briefly reminds you where you stopped (and why an opening retest is coming up) before asking the next question.
- **Edition check before slicing pages**: When a textbook page has both verified text and a scanned image, `source-edition-check` compares section titles, example numbers, and theorem order across both before drafting blocks so nothing gets skipped or misnumbered.
- **"Let me think" means pause**: When you ask for time to think, the agent actually stops—no hints, no extra questions, and no rushing ahead in the ledger.

Outside class, ask your agent to record reading, long-term practice, actual attempts, and reflections. Use your notebook to revisit methods and their recorded outcomes, then decide whether they fit today's task. Once a method feels natural, ask for fewer reminders and leave the next attempt to yourself. If you decide to retire the method, ask your agent to do so. You can still revisit its earlier records.

---

## 4. Plain-Text Ledgers Under the Hood

Inside `_store/`, T2AG keeps three separate append-only JSONL files so day-to-day studying, rule adjustments, and token tracking stay cleanly separated:

- **`transactions.jsonl` (Learning log)**: Profiles, plans, lesson prep, presented blocks, your original answers, mistake retests, and session boundaries. Corrections or follow-ups are appended as new entries rather than erasing what you originally wrote.
- **`governance.jsonl` (Rules & maintenance)**: Issues you notice while using the system, custom study rules, and maintenance records. You can inspect idle custom rules anytime with `skill --category custom_rule` (retiring a rule is always your call), and `doctor` flags recurring issues when they keep showing up.
- **`telemetry.jsonl` (Token usage)**: Optional token usage spans recorded alongside your sessions, never slowing down or blocking normal study saves.

---

## 5. Tools for Long-Term Self-Study

Alongside daily textbook study and spaced retests, T2AG has offered a few practical tools for long-term self-learners:

- **Passive token tracking (`host-usage`)**: Instead of estimating usage by hand, scan local transcripts from Codex, Antigravity, and Claude Code in read-only mode to see how many tokens each lesson or block actually used. Preview first, then add `--apply` whenever you want to save the summary to `telemetry.jsonl`.
- **Offline interactive labs (`lab-export`)**: For milestone explorations where hands-on experimentation helps, record your own prediction first, check conservation/invariant residuals, and export a self-contained offline dual-pane HTML lab you can explore in any browser.
- **Four-dimensional comprehension map (`comprehension-atlas`)**: Rather than collapsing understanding into a single score, track four separate lenses—unpacking premises, giving boundary counterexamples, refuting specious arguments, and delayed retention—so you can spot topics that feel fluent on the surface before their edges have been tested.
- **Long-form reading annotations & readable diagnostics**: Use `ar-annotation` to keep sidecar reading notes (`AR-NNNN.annotation.md`) that survive notebook rebuilds, and run `doctor --semantics` whenever you want a plain explanation of what each health check looks for and how to resolve it.

---

## 6. Everyday Commands

From inside your installed runtime directory (which reads `installation.json` automatically, or pass `--instance <path>` explicitly):

```console
# 1. Check your instance overview, first-plan workflow, or built-in skills
python -B -m t2ag_next home --language en
python -B -m t2ag_next workflow first-plan --language en
python -B -m t2ag_next skill --language en

# 2. Resume a course (and check text/PNG textbook alignment when both exist)
python -B -m t2ag_next resume <course_id>
python -B -m t2ag_next source-edition-check <receipt.json>

# 3. Stage handouts and record classroom actions (typically run by your agent)
python -B -m t2ag_next classroom-reply <reply.json>
python -B -m t2ag_next lesson-stage <ticket_id>
python -B -m t2ag_next act <request.json>

# 4. Prepare session close, refresh Markdown notebooks, build comprehension map & run Doctor
python -B -m t2ag_next close-prepare <activity_id>
python -B -m t2ag_next notebook --language en
python -B -m t2ag_next comprehension-atlas <course_id>
python -B -m t2ag_next state --write
python -B -m t2ag_next doctor --full
python -B -m t2ag_next doctor --semantics --language en

# 5. Preview local token attribution across hosts, or inspect custom rule usage
python -B -m t2ag_next host-usage --host all
python -B -m t2ag_next skill --category custom_rule --as-of 2026-11-15
```

---

## 7. Further Reading

- **For learners**: [English User Manual](../docs/user-guide.en.md) · [End-to-End Flow Map](../docs/t2ag-flow.en.md) · [Runtime Structure](../docs/structure.en.md) · [Instance Layout](../docs/instance-layout.en.md) · [Synthetic Walkthrough](../docs/english-walkthrough.md) · [Action Request Guide](../docs/action-guide.md) · [Token Estimates & Actual Usage](../docs/token-estimation.en.md)
- **For agents & maintainers**: [Startup Entry `AGENTS.md`](../AGENTS.md) · [Saving `entry-save.md`](../docs/entry-save.md) · [Teaching & Closure `entry-teaching.md`](../docs/entry-teaching.md) · [Checks & Maintenance `entry-checks.md`](../docs/entry-checks.md) · [External & Upgrades `entry-external.md`](../docs/entry-external.md)
- **Source package guides**: [`core`](../t2ag_next/core/README.md) · [`domains`](../t2ag_next/domains/README.md) · [`service`](../t2ag_next/service/README.md) · [`projections`](../t2ag_next/projections/README.md) · [`guides`](../t2ag_next/guides/README.md)
