# T2AG 0.3.4 English Public Guide

> Back to Overview: [`../README.md`](../README.md) · Install & Upgrade: [`../INSTALL.md`](../INSTALL.md) · 中文导览: [`../zh/README.md`](../zh/README.md)
> End-to-End Flowcharts: [`../docs/t2ag-flow.en.md`](../docs/t2ag-flow.en.md) · English User Manual: [`../docs/user-guide.en.md`](../docs/user-guide.en.md)

Welcome to the English entry for **T2AG (Talk to AI and Grow) 0.3.4**. This guide explains how T2AG separates stateless program code from your personal learning records, how the nine readable instance domains are organized, how dual classroom modes and passive token attribution work under the hood, and which CLI commands power daily study.

---

## 1. Three-Layer Physical Separation (Release Source / `runtime` / `instance`)

T2AG strictly separates **release source**, **installed runtime**, and **personal learning instance** so program upgrades never overwrite or endanger a learner's history:

```text
<workspace>/
├─ t2ag-release-source/       [Layer 1: Read-Only Release Source] Cloned/extracted repo; builds .zip packages
├─ t2ag-runtime/              [Layer 2: Installed Runtime] Created by `install`; stateless & side-by-side upgradable
│  ├─ AGENTS.md               Agent startup protocol (byte-identical to docs/runtime-entry.md)
│  ├─ installation.json       Explicitly binds edition (`en`) and `instance_path` / `instance_id`
│  ├─ docs/                   Operating chapters (`entry-*.md`), flow maps & built-in teacher templates
│  └─ t2ag_next/              Pure-stdlib Python package (`core`, `domains`, `service`, `projections`, `guides`)
└─ my-learning-instance/      [Layer 3: Personal Instance] Owned by the learner; holds journals, assets & notebooks
   ├─ _store/                 Authoritative append-only ledgers (1 main + 2 side chains + content-addressed blobs)
   ├─ exports/                Per-course, per-lesson student handouts and separate learning records
   ├─ README.md & memory.md   Human-readable root navigation and recent learning memory summary
   └─ 10_student .. 90_.../   Nine readable instance domains (deterministically derived from `_store/`)
```

- **Co-located or standalone instance**: A fresh `install <package.zip> <path-to-runtime> --language en` initializes `<path-to-runtime>/instance`; during an `upgrade`, a brand-new runtime directory is created and pointed at your existing `instance/` while retaining the previous installation intact for recovery.
- **No default language**: Every installation or initialization requires an explicit `--language en` or `--language zh`. T2AG never guesses language from OS locale or environment variables.

---

## 2. Nine Readable Instance Domains (`10_student` to `90_governance_records`)

Running `notebook` deterministically projects the authoritative `_store/` ledgers into nine clean English Markdown directories with zero untranslated residue and safe GFM link escaping (`%20`, `%25`, `%28`, `%29` while preserving readable UTF-8 names):

| Instance Directory | Contents & Human Reading Purpose |
|---|---|
| `10_student/` | Learner profile, preferences, personal expression taboos, `reading/` books & `engagements_EG/` |
| `20_teachers/` | Built-in instructor template (`T001`), shared customization `overlays/`, and `course-teacher-map.md` |
| `30_learning_plans/` | Recorded learning conditions, curricula, draft proposals & confirmed plan history |
| `40_courses/` | Per-course homepages (`README.md`), ASCII knowledge graphs, lesson handout links, exercises & mistake retests |
| `50_skills_and_rules/` | **Readable summaries of all 14 built-in skills** (titles, triggers & one-line purposes) plus active custom rules |
| `60_methods/` | Cross-course `thoughts/`, `reflections/`, `methods/`, `keystones/`, actual `uses/` & `feedback/` |
| `70_resources/` | Imported source metadata, page mappings & shared reference indices |
| `80_interfaces/` | External source availability checks, cloud baseline instructions & cross-project exchange views |
| `90_governance_records/` | Instance-scoped issue tracking (`problemlog`), maintenance receipts & `changelog` |

> **One-way derivation rule**: Readable Markdown pages are derived views, never a second writable state store. On `session.close`, T2AG commits the stopping point and study time to the ledger first, then refreshes the instance home `README.md` and `memory.md` in place (plus the course catalog and course `README.md` when the course is known), reporting refresh status in `readable_pages` while preserving all untouched pages in `.notebook-manifest.json`—and reporting `VIEW_CONFLICT` rather than overwriting or rolling back the close if you hand-edited a target page.

---

## 3. Dual Classroom Modes & Anti-Wall-of-Text Delivery Floor

Under the unified `rules6` action contract, courses and teaching blocks support two complementary classroom modes:

1. **`handout_guided` (Structured Handout-Guided Mode)**
   Designed for textbook concepts, theorem breakdowns, and structured exposition. Under `log_first` delivery, `classroom-reply <reply.json>` safely stages the authorized block into `exports/<course>/<lesson>/teaching_log.md` and builds the **`log_first` 3-line pointer card** with its real line link (the host shows that link to the learner in chat before recording `block.present`; other handout delivery modes or historical receipt recovery on spent tickets continue to use `lesson-stage <ticket>`):
   - Line 1: A standalone clickable link to the staged block location in `teaching_log.md`;
   - Line 2: One concise sentence orienting what this block covers (**never re-pasting the handout body or full proof in chat**);
   - Line 3: One focused check question for the current gate (for worked examples, the first block states the problem only and pauses for your approach; long proofs advance one branch at a time).
2. **`stepwise_qa` (Socratic Stepwise Q&A Mode)**
   Designed for problem-solving drills, proof exploration, and oral retests, supporting `direct_chat` micro-stepped turns.

### Built-In Classroom Safeguards
- **Inlined Teaching Floor (`teaching_floor`)**: `resume <course>` directly inlines the active teacher's core rules, top-pinned student personal taboos, active `body_delivery` guidance, and the current block's frozen rubric (`current_criterion`).
- **Cross-Session Continuation Orientation (`continuation_orientation`)**: When resuming an open lesson in a fresh conversation, `resume` supplies completed block titles and current tree position so the teacher briefly recaps where you stopped (and why any opening retest is triggered) before asking a question.
- **Dual Text/PNG Edition Check (`source-edition-check`)**: Whenever a textbook page carries both verified text and a full-page rendered PNG, `source-edition-check <receipt.json>` verifies that separately recorded text and image headings, example markers, and theorem order agree before blocks are drafted (enforced on new `preparation.create`; unchanged same-Scope work reuses saved receipts).
- **Same-Source Q&A Handout Sync (`sync_to_handout`)**: Passing `"sync_to_handout": true` on `question.answer` deterministically renders the Q&A clarification into the managed section of `teaching_log.md` and returns its exact line number.
- **"Let Me Think" Zero-Spoiler Discipline**: Whenever the learner asks for time to think, the agent stops immediately—zero hints, zero extra sub-questions, and zero premature ledger writes (`classroom-reply` also returns a quiet one-line acknowledgment for explicit `pause` requests or recognized pause phrases before opening any instance, sent by the host).

---

## 4. Three-Chain Append-Only Ledger & Governance (`1 Main + 2 Side Chains`)

Each instance's `_store/` runs on **`Journal v4 / checker 2 / CURRENT = 6 (rules6)`** across three physically separated JSONL streams:

- **`transactions.jsonl` (Learning Main Chain)**: Learner profile, plans, course preparation, tickets, presentations, answers, mistake retests, and session lifecycle—protected by SHA-256 hash chaining and checkpoint acceleration;
- **`governance.jsonl` (Governance Side Chain)**: Instance issues (`gov.issue.*`), custom rules, and maintenance receipts (`gov.maintenance.complete`), keeping maintenance writes at zero disturbance to learning revisions—paired with read-only 14/40-day custom-rule idle observation (`skill --category custom_rule --as-of YYYY-MM-DD`, never auto-retiring rules) and two-strikes-out `doctor` diagnostics (`issue.machine_landing_due` once an issue's root cause recurs twice);
- **`telemetry.jsonl` (Telemetry Side Chain)**: Best-effort append-only token usage spans that never block or roll back classroom commits.

---

## 5. Passive Tri-Host Token Attribution (`host-usage`) & 0.3.4 Verifiable Capabilities

Instead of manually estimating token costs during class, `host-usage` passively parses local host transcripts in read-only mode and attributes token spans to sessions and blocks via **`time_slice_v1`**:

- **Supported hosts**: `--host codex`, `--host antigravity`, `--host claude` (parsing `~/.claude/projects` JSONL with `message.id` deduplication), or `--host all`;
- **Strict instance matching**: Only attributes conversation trees (including subagent branches) that explicitly reference your `--instance` path or carry committed `request_id` receipts from your ledger;
- **Preview before write**: Runs read-only by default; pass `--apply` to idempotently append new spans into `telemetry.jsonl`.

`0.3.4` also adds verifiable learning depth, offline lab visualizations, sidecar protection, and auditable diagnostics:
- **Offline Fold Atlas Labs (`lab-export`)**: Enforces attributed student prediction (`PREDICTION_REQUIRED`), conservation residual tolerance (`INVARIANT_CHECK_FAILED`), and zero external URLs (`EXTERNAL_ASSET_FORBIDDEN`) before emitting self-contained dual-pane HTML;
- **4D Comprehension Granularity Ruler (`comprehension-atlas` / `read comprehension-depth`)**: Tracks four independent axes without collapsing to a single scalar score and flags fluent-terse unprobed-boundary blind spots;
- **Protected AR Sidecars & Doctor Semantics**: `ar-annotation` writes validated `AR-NNNN.annotation.md` sidecars preserved across `notebook` rebuilds; `doctor --semantics` exposes the 4-question semantic registry across all 34 retained checks.

---

## 6. Quick Setup & Daily Classroom Commands

Assuming you installed T2AG at `<path-to-runtime>` following [`../INSTALL.md`](../INSTALL.md) (running inside `<path-to-runtime>` uses `installation.json` automatically, or pass `--instance <path-to-instance>` explicitly):

```console
# 1. Inspect instance overview and first-run status
python -B -m t2ag_next --instance <path-to-instance> home --language en

# 2. Read first-plan workflow, built-in skills catalog & custom-rule idle observation (read-only)
python -B -m t2ag_next workflow first-plan --language en
python -B -m t2ag_next skill --language en
python -B -m t2ag_next --instance <path-to-instance> skill --category custom_rule --as-of 2026-11-15

# 3. Resume a course & verify dual text/PNG textbook page editions before slicing blocks
python -B -m t2ag_next --instance <path-to-instance> resume <course_id>
python -B -m t2ag_next --instance <path-to-instance> source-edition-check <receipt.json>

# 4. Stage handout body (3-line pointer card) & commit an attributed action request
python -B -m t2ag_next --instance <path-to-instance> classroom-reply <reply.json>
python -B -m t2ag_next --instance <path-to-instance> lesson-stage <ticket_id>
python -B -m t2ag_next --instance <path-to-instance> act <request.json>

# 5. Prepare session close, rebuild notebook & comprehension atlas, and run Doctor
python -B -m t2ag_next --instance <path-to-instance> close-prepare <activity_id>
python -B -m t2ag_next --instance <path-to-instance> notebook --language en
python -B -m t2ag_next --instance <path-to-instance> comprehension-atlas <course_id>
python -B -m t2ag_next --instance <path-to-instance> doctor --full
python -B -m t2ag_next doctor --semantics --language en

# 6. Preview passive token attribution across Codex, Antigravity, and Claude Code
python -B -m t2ag_next --instance <path-to-instance> host-usage --host all
```

---

## 7. Further Reading & Whitebox Documentation Map

- **User & Architecture Guides**: [English User Guide](../docs/user-guide.en.md) · [End-to-End Flow Map](../docs/t2ag-flow.en.md) · [Runtime Structure](../docs/structure.en.md) · [Instance Layout](../docs/instance-layout.en.md) · [Synthetic Walkthrough](../docs/english-walkthrough.md) · [Action Request Guide](../docs/action-guide.md) · [Token Estimation Guide](../docs/token-estimation.en.md)
- **Agent Operating Protocol**: [Startup Entry `AGENTS.md`](../AGENTS.md) · [Saving `entry-save.md`](../docs/entry-save.md) · [Teaching & Closure `entry-teaching.md`](../docs/entry-teaching.md) · [Checks & Maintenance `entry-checks.md`](../docs/entry-checks.md) · [External & Upgrades `entry-external.md`](../docs/entry-external.md)
- **Five Whitebox Package Guides**: [`core`](../t2ag_next/core/README.md) · [`domains`](../t2ag_next/domains/README.md) · [`service`](../t2ag_next/service/README.md) · [`projections`](../t2ag_next/projections/README.md) · [`guides`](../t2ag_next/guides/README.md)
