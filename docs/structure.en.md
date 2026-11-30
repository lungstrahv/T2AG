# T2AG: Capabilities, Records, and Execution Structure (0.3.4)

> **What lives here**: The architectural map of how T2AG's domain records (courses, groups, AR reading, EG practice, dual compounding loops, three-stream journals, and external bridges) connect, alongside the three-tier layout of source, runtime, and personal instance.
> **Who writes & reads**: Maintained alongside the runtime architecture; read by learners and developers who want a structural view of how the five Python subpackages map onto the nine instance domains.
> **When to come here**: Come here after reading the user guide when you want to inspect entity boundaries, compounding feedback loops, three-stream storage ownership, or external contract boundaries.

[中文结构图](structure.md) · [User guide](user-guide.en.md) · [Flow Atlas](t2ag-flow.en.md) · [Instance layout](instance-layout.en.md) · [Runtime entry](runtime-entry.md)

---

## 1. How Domain Records Connect

```text
● Learner goals, source materials, and authentic feedback
│
▼ Editable plan ──learner confirmation──► Group (30_learning_plans: portfolio, calendar, thresholds)
                                                │                         │
                                                ▼                         ▼
                                      Mastery / Project / Praxis   R flexible binding (zero weight)
                                                │                         │
                                                ▼                         └──observations──┐
                                         lesson / exercise                                 │
                                                │                                          │
  Source blobs -> current-session Scope -> teacher blocks & rubric -> teaching/practice    │
                                                                          │                │
                                                           Original answer, judgment & feel│
                                                                          │                │
  AR reading (cross-book inquiry without creating a course) ──────────────┤                │
  EG practice (sustained real-world actions & vocabulary workflows) ──────┤                │
                                                                          └──any action────┘
                                                                                   │
                                                                                   ▼
                                          Atomic commit (act / act --batch) & durable receipt
                                          ├─ _store/transactions.jsonl (learning stream)
                                          ├─ _store/governance.jsonl   (rules, issues & maintenance)
                                          └─ _store/telemetry.jsonl    (passive host-usage spans)
                                                                                   │
                                                                                   ▼
                                          Derived views (teaching_log / memory.md / 9-domain pages)
                                                                                   │
                                                                                   └──► Exact later resume
```

- **Course vs. Group**: A **course** (such as `MATH101`) owns its own learning progress, stopping point, and evidence. A **group** (such as `G01`) allocates portfolio membership, time budgets, cadence, and group-closing thresholds without owning course progress.
- **AR, EG, and R bindings**: **AR** (Activity Record) implements the reading subtype (`reading` entities and `reading.*` / `read reading <id>` remain stable), letting one inquiry span multiple books without becoming a course; it is distinct from course `activity` objects (`lesson` / `exercise`). **EG** represents sustained real-world practice with its own governance boundary. A flexible **R binding** links one group and one `Project`/`Praxis` course across `idle`, `active`, `paused`, and `closed` states with zero budget weight.

---

## 2. Dual Compounding Loops & Three-Tier Skills

```text
[Learning Method Compounding Loop]
● Answer / thought / action ─► reflection & candidate method ─► evidence-backed pattern
                                                                      │
                                                                      ▼ discover in global / course / reading scope
                                                                 actual classroom/reading use (method_use)
                                                                      │
                                                                      ▼ subsequent evidence (supported / contradicted / uncertain)
                                                                 calibrate method ──► resurface on later resume

[System Governance Compounding Loop]
● Observed system failure ─► issue record ─► fix & verification ─► custom rule / built-in skill improvement
        ▲                                                                 │
        └──────── recurrence ◄─────── actual consumer & use evidence ◄────┘
```

`skill` lists built-in procedures (`builtin`), instance custom rules (`custom_rule`), and retained legacy references (`legacy_reference`). Inside `50_skills_and_rules/`, items are organized by three protection tiers and expand readable summaries for all 14 built-in skills directly on the directory index (see [Reusable Task Loops](task-loops.md)):

| Protection Tier | Meaning |
|---|---|
| `00_meta/` (`00_元治理/`) | Lifecycle governance, issue tracking, and safe journal repair (`repair-tail`). |
| `10_core/` (`10_核心流程/`) | Core loops: onboarding, source recovery, single-step classroom, hints, retests, exams, and closeout. |
| `20_ordinary/` (`20_常规流程/`) | Routine AR cross-book reading and EG practice workflows. |

Unclassified historical navigation stays in `unclassified/` without inventing a fourth protection tier. Issues, evolutions, decisions, and suggestions live at top-level `90_governance_records/`. Source (`builtin`, `custom`, `legacy`) and active status stay distinct from protection tier.

---

## 3. Source Subpackages & Nine Instance Domains

```text
Workspace Separation (source, installed runtime, and learner instance stay separate)
├─ development/                     Product source & public distribution root (see ../README.md)
│  ├─ t2ag_next/                    Five white-box subpackages:
│  │  ├─ core/                      Three-stream Journal, locks, read-only blobs/ & layout (../t2ag_next/core/README.md)
│  │  ├─ domains/                   Pure planners & rules6 gates for 235 public actions (../t2ag_next/domains/README.md)
│  │  ├─ service/                   Dispatch, --batch, recovery slices, 34-check semantics & tri-host usage (../t2ag_next/service/README.md)
│  │  ├─ projections/               Nine-domain views, close refresh, handouts, Fold Atlas, 4D ruler & AR sidecars (../t2ag_next/projections/README.md)
│  │  └─ guides/                    14 built-in skills, action catalog & offline estimator (../t2ag_next/guides/README.md)
│  ├─ docs/                         Bilingual guides, Flow Atlases (t2ag-flow.*.md) & protocol chapters
│  └─ tests/                        Synthetic verification suite (excluded from runtime packages)
├─ runtime/                         Active installed runtime (AGENTS.md + installation.json)
└─ instance/                        Personal learning space (never included in public packages)
   ├─ README.md / memory.md         Entrance & current stops (auto-refreshed incrementally on session.close)
   ├─ 10_student/                   Profile, preferences, activity_records_AR/reading, engagements_EG
   ├─ 20_teachers/                  Teacher templates (including T001) and overlays
   ├─ 30_learning_plans/            Accepted plans, course_groups, and bindings
   ├─ 40_courses/                   Per-course directories (e.g. MATH101): README, teaching_bodies, classroom_records
   ├─ 50_skills_and_rules/          00_meta / 10_core / 20_ordinary (with 14 built-in skill summaries)
   ├─ 60_methods/                   Thoughts, methods, keystones, and scoped application feedback
   ├─ 70_resources/                 Named textbook sources by ownership and student_illustrations
   ├─ 80_interfaces/                External T1 references, Reading Bridge contracts, and exchanges
   ├─ 90_governance_records/        changelog.md, problemlog.md, and governance records by kind
   ├─ _legacy_archive/              Conditional provenance map when legacy material was imported
   ├─ exports/                      Lesson handouts (teaching_log.md / learning_record.md), Fold Atlas labs & comprehension_atlas.html
   ├─ derived/                      Regenerable caches (e.g. page-cache/)
   ├─ memory/host-profile.md        Read-only bounded cross-host profile mirror (<= 2,500 B; regenerated on full notebook)
   ├─ instance.json                 Layout marker pointing machine storage at _store
   ├─ .notebook-manifest.json       Managed view fingerprints (guards manual edits via VIEW_CONFLICT)
   ├─ .writer.lock                  Cross-process instance writer lock
   └─ _store/                       Managed internal storage:
      ├─ transactions.jsonl         Primary learning chain (+ state.json checkpoint)
      ├─ governance.jsonl           Auxiliary governance chain (+ governance.state.json checkpoint)
      ├─ telemetry.jsonl            Append-only token telemetry chain (read via token-efficiency)
      ├─ streams.json               Physical stream routing descriptor
      ├─ blobs/                     Read-only SHA-256 originals (PDFs, rendered pages, answer photos)
      └─ migration.json / etc.      Present only on migrated or split-history instances
```

Direct snapshot reads never require rebuilding the full notebook first:

```console
python -m t2ag_next --instance ./demo-instance resume MATH101
python -m t2ag_next --instance ./demo-instance read memory
python -m t2ag_next --instance ./demo-instance read course MATH101
python -m t2ag_next --instance ./demo-instance read classroom MATH101/lesson01
python -m t2ag_next --instance ./demo-instance read progress MATH101
python -m t2ag_next --instance ./demo-instance read comprehension-depth MATH101
python -m t2ag_next --instance ./demo-instance read doctor-semantics
python -m t2ag_next --instance ./demo-instance read token-efficiency
```

---

## 4. External Systems & Legacy Provenance

- Explicit contracts separate received candidates, local consumption, prepared receipts, and acknowledged transport. External systems retain authority over their own domain facts; a passing local contract check never grants cross-repository write permission.
- Imported legacy originals retain exact bytes in `blobs/` and provenance links in `_legacy_archive/`, while historical tickets, scans, and judgments stay historical and never authorize advancing a new session.
