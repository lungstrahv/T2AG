# The Personal Instance: Reading Space and Internal Storage (0.5.2)

Before the first rules 11 journal write, including a governance registration, the program publishes the `t2ag.instance-layout.v3` marker under the shared lock. The marker excludes pre-v3 writers on all streams. Rules 10 uses the same layout but cannot read a stream containing rules 11 records. Storage stays in place. The `personal` field distinguishes `enabled` from `unused`. Reads and replays leave existing markers alone. Return directly to the original pair only when neither side has new records and the old program still supports that instance. After a new write, keep the latest complete instance and recover with a program compatible with rules 11 and the v3 layout. Do not overwrite later records with an old backup or manually restore an older marker.

> **What lives here**: The complete layout reference for a learner's `instance/` directory — covering the nine numbered reading domains, `exports/` handouts, `_store/` three-stream machine storage, `.notebook-manifest.json` conflict protection, and incremental session-close refresh.
> **Who writes & reads**: Maintained in lockstep with `core/instance_layout.py` and `projections/views.py`; read by learners and maintainers to see what every directory holds, which views regenerate automatically, and which internal files must never be moved by hand.
> **When to come here**: Come here when browsing an English or Chinese instance, resolving a `VIEW_CONFLICT` notice, checking UTF-8 link escaping rules, or inspecting `_legacy_archive/` provenance maps.

[中文实例目录说明](instance-layout.md) · [Structure](structure.en.md) · [User guide](user-guide.en.md) · [Flow Atlas](t2ag-flow.en.md)

---

## 1. Directory Map of an English Instance

Open the logical instance's root `README.md` first, then `memory.md` for current stopping points and open follow-ups. An English instance initialized with `init --language en` generates nine clean English domains with zero untranslated Chinese strings:

```text
instance/                        Logical instance root (always pass THIS directory to --instance, never _store/)
├─ README.md                     Entrance to your learning space
├─ memory.md                     Current stopping points, active courses, due retests & open items (clean human prose)
├─ 10_student/
│  ├─ profile_and_preferences/   Learner profile, language, communication boundaries, and collaboration settings
│  ├─ activity_records_AR/
│  │  └─ reading/<ID_Title>/     Enabled AR reading subtype: README.md, monthly `records/*.md`, and optional legal sidecar `AR-NNNN.annotation.md`
│  └─ engagements_EG/<ID_Title>/ Sustained real-world practice (including vocabulary) with independent boundaries
├─ 20_teachers/
│  ├─ templates/                 Stable teacher templates (including built-in T001)
│  └─ overlays/                  Shared 7 non-overridable guardrail overlay (same source as resume_floor) & course-teacher-map.md
├─ 30_learning_plans/
│  ├─ curricula/                 Accepted degree/study plans and overarching trajectories
│  ├─ course_groups/             Group capacity, cadence, calendar windows, and closing evaluation rules
│  └─ bindings/                  Flexible R execution bindings and time-budget allocation
├─ 40_courses/                   Top-level overview table across all courses, stops, and due mistakes
│  └─ <CourseID_Title>/          e.g. MATH101_Calculus:
│     ├─ README.md               Three-question intro + real stop + lesson/exercise progress table + mistake decay & question ledger + contract
│     ├─ knowledge_network.md    Course graph linking blocks, concepts, thoughts, mistakes, questions & methods
│     ├─ teaching_bodies/        Archived single-block teaching copies
│     ├─ classroom_records/      Peer Lesson / Exercise summary table, explanations, problem order, answers, reviews & feelings
│     └─ classroom_history/      Preserved legacy lessons, attempts, reviews & ledgers (when migrated)
├─ 50_skills_and_rules/
│  ├─ README.md                  Three-question intro + expanded summaries of all 14 built-in skills + 3-tier governance & active custom rules
│  ├─ flow-atlas.md              Derived in-instance character flow atlas (onboarding, recovery, 3-gate loop, 3 streams, compounding, retests, tokens & refresh)
│  ├─ 00_meta/<topic>/           Functional + regeneration protected rule admission (R-GATE) & repair skills (builtin / active_rule / legacy_reference)
│  ├─ 10_core/<topic>/           Long-term protected (diff-patch) onboarding, source, classroom, hint, retest, exam, method & close procedures
│  ├─ 20_ordinary/<topic>/       8-threshold routine AR reading & EG practice procedures (14d/40d cold observation; sole copies never auto-deleted)
│  └─ unclassified/              Only historical navigation lacking a tier marker (not a fourth protection level)
├─ 60_methods/                   Calibrating accumulation hub (prevents uncalibrated profiles from going on "confidently wrong")
│  ├─ thoughts.md / methods.md / keystones.md   Lightweight indexes with candidate → reinforced → automatic → superseded states
│  └─ <course_*|reading_*|global|scope_unresolved>/ Full pages for thoughts, methods, method_use records & method_feedback calibration
├─ 70_resources/<course_*|shared_resources|unassigned_resources>/ Readable source tables (short SHA + detail page, OCR/PNG dual-source check) & student_illustrations
├─ 80_interfaces/                External T1 two-tier contracts (frozen pinned SHA-256 vs copy_on_use snapshot), Reading Bridge & exchange records
├─ 90_governance_records/        changelog.md, problemlog.md, collapsible 34-check Doctor semantics table, and status-grouped governance records
├─ _legacy_archive/              Generated ONLY when legacy migration data exists; local provenance, unnumbered
├─ exports/
│  ├─ <course>/comprehension_atlas.html  Offline 4D comprehension granularity course atlas (from comprehension-atlas)
│  └─ <course>/<lesson>/         Fixed lesson handout teaching_log.md (with synced Q&A), learning_record.md & offline labs/*.html
├─ derived/                      Regenerable caches at the logical root (such as page-cache/ rendered PDF pages)
├─ memory/host-profile.md        Small regenerable personal profile mirror written on full notebook refresh
├─ anki-decks.json               Local Anki deck preferences (T2AG Inbox / T2AG Roots defaults; preserved on upgrade)
├─ instance.json                 Layout marker declaring internal storage under _store
├─ .dialogue-auto-v1/            Optional automatic registration, consent records and local plaintext excerpts (private)
├─ .dialogue-v1/                 Separately authorized manual imports of local plaintext excerpts and their index (private)
├─ .notebook-manifest.json       Managed view paths, layout language, and SHA-256 content fingerprints
├─ .writer.lock                  Cross-process instance writer lock
└─ _store/                       Program-managed machine storage (never move or edit individual files by hand):
   ├─ transactions.jsonl         Primary learning chain (Journal v4 / checker 2 / rules11)
   ├─ state.json                 Rebuildable checkpoint for the primary learning chain
   ├─ governance.jsonl           Auxiliary governance chain (custom rules, issues & maintenance completions)
   ├─ governance.state.json      Rebuildable checkpoint for the governance chain
   ├─ telemetry.jsonl            Append-only token telemetry stream (populated via host-usage --apply or --telemetry)
   ├─ streams.json               Physical three-stream routing manifest
   ├─ personal/                  Learner decisions, inquiries and per-item recovery copies
   ├─ blobs/                     Immutable, read-only SHA-256 originals (PDFs, page scans, answer photos)
   └─ migration.json / split-manifest.json / legacy-transactions.jsonl (present on migrated/split instances)
```

> **Path boundary**: Always pass the **logical root** (`instance/`) to `--instance`, never `instance/_store/`. Unorganized legacy flat instances remain readable (writing their notebook under `derived/notebook/` until offline `organize --write` is run).

---

### Personal decisions and erasure

Use `personal` for an owner review. Under current rules 11, the first personal write enables v3 protection under the instance lock and marks `personal` as `enabled`. If a rules 10 or 11 write has already enabled v3, the protection remains and that field is updated. The v2 marker was the historical protection used by rules 9 for the first personal decision. The current program can still read it, but new rules 11 writes use v3. Older programs reject unsupported layouts. Each decision has a local plaintext file. The journal retains opaque references, request fingerprints, versions and deletion facts. Submit with `personal -` over standard input to avoid leaving an external request file. Save only the authorized statement for this item. Refer to other items by identity and version to avoid copying their words into another statement or summary.

Pausing retains the content. Revoking a permission ends that grant. Deletion first stops use and then removes this item's body, old versions, temporary files and managed copies. Only `erasure.status=complete` confirms removal. For `pending`, retry the identical request or run `personal-maintenance recover`. Replaying an old receipt cannot recreate the item.

`personal-maintenance backup` creates a verified recovery copy within each item's directory. Refresh the copy after editing. `personal-maintenance restore` accepts only files matching the current journal identity, version and digest. This local copy supports individual file recovery and cannot protect against loss of the entire disk. External snapshots, host history, copies already delivered and original activity records remain separate. Course grades and reading positions stay intact. If the required retention or deletion terms cannot be met, keep the sensitive material out of storage.

A complete instance and its backups contain private plaintext content. An ordinary copy or ZIP is not automatically encrypted. Restrict access, use protected or encrypted storage as needed, and keep backups separate from public source and commit directories. Manage external backups separately under the owner's retention and deletion requirements.

## 2. Three-Question Headers, Four Governance Pillars & Incremental Refresh

### Multi-Level `README.md` Three-Question Convention (Zero Bare Stubs)
Every directory `README.md` across the entire instance — root, all nine top-level domains, and all second/third-level subdirectories (`curricula/`, `course_groups/`, `bindings/`, course hubs, resource folders, and governance subfolders) — opens directly below `# <Title>` with the **Three-Question blockquote** (`What lives here / Who writes & reads / When to come here`) and structured summary tables, while moving the machine-derived provenance note to a quiet single-line footer. Together with [Flow Atlas](t2ag-flow.en.md) Diagrams 7 & 8, the four governance and compounding pillars land across the reading tree:
- **In-Instance Flow Atlas**: `50_skills_and_rules/flow-atlas.md` renders uniform `● ▼ ◇ ├─ └─ ◉` character flows directly inside your reading space.
- **Process & Four-Line Gate Graph**: Teaching Gates A live in `40_courses/` & `exports/`; Construction & Machine Gates B & C (including `R-GATE`'s Q0 failure-visibility rejection line, `gov.rule.register` negative-test references, and two-strike escalation) live in `90_governance_records/`; Cross-Boundary Gates D (`frozen` pinned SHA-256 vs `copy_on_use` contracts) live in `80_interfaces/`, with cross-cutting **⑥ Evidence Discipline** guarding the `expert learner × thin model data` negative-correlation danger cell.
- **Three-Tier Skill Protection**: `50_skills_and_rules/{00_meta, 10_core, 20_ordinary}` enforces functional/regeneration protection, `diff-patch` boundary discipline, and the 8-point ordinary creation threshold with 14d/40d cold observation (**never auto-deleting a sole copy**), clearly separating `builtin` skills, `active_rule` custom rules, and `legacy_reference` archives.
- **Multi-Chain Compounding**: Course mistakes and evidence-before `EG` logs follow **error-correcting decay** (debt cleared exits; recurrence re-enters); `60_methods/` follows **accumulating reinforcement** (never exits, using `method_use` + `method_feedback` calibration against going *confidently wrong* and advancing methods across `candidate → reinforced → automatic → superseded`); course doubts and governance issues act as **flow ledgers** (closing = settlement).

### Display Language vs. Disk Layout
An explicit `--language en` or `--language zh` on supported read/export commands switches system headings and navigation labels for that call without translating saved textbook text, lesson prose, or learner answers, and without renaming an existing Chinese or English folder layout on disk.

### Clean UTF-8 Markdown Links
Generated Markdown views keep UTF-8 characters (such as Chinese titles) directly readable in raw Markdown instead of turning them into unreadable `%E6%95...` percent-hex strings, while escaping the four ASCII characters that break Markdown link parsers — space (`%20`), `%` (`%25`), `(` (`%28`), and `)` (`%29`) — so filenames containing spaces or parentheses remain 100% clickable in GitHub GFM and local editors.

### Incremental Session-Close Refresh vs. Full `notebook`
- **On close** (`refresh_on_session_close`), T2AG refreshes the top-level `README.md` and `memory.md` after saving the session. For a course session, it also updates the course index (`40_courses/README.md` in an English layout) and that course's `README.md`. It merges just these fingerprints into `.notebook-manifest.json` and leaves other pages in place.
- **Full `notebook` rebuild**: Run `notebook` whenever you want to regenerate all nine domains across the entire instance (or `notebook --governance` for governance logs alone).
- A full or incremental refresh checks managed target pages against `.notebook-manifest.json` before writing. If your edits would be lost, the refresh stops and lists the paths under **`VIEW_CONFLICT`**. Save your notes separately before resolving the conflict. A saved session stays committed.
- A full `notebook` refresh overwrites the **read-only summary** in `memory/host-profile.md`, including any personal notes you added. Keep your notes in a separate file.
- **Legal `AR` Long-Form Sidecar (`AR-NNNN.annotation.md`)**: When an `AR` reading thread needs a long-form Markdown commentary, place a file matching `^AR-\d{4}\.annotation\.md$` directly inside its matching `AR-NNNN_*` folder under `10_student/activity_records_AR/**` (or the Chinese AR layout equivalent, e.g., `10_student/activity_records_AR/reading/AR-0101_Close_Reading/AR-0101.annotation.md`). The filename prefix ID must exactly match the parent folder's `AR-NNNN`, and `reading/<AR-NNNN>` must exist in `state["objects"]`. The protected writer (`projections/ar_sidecar.py`) rejects path traversal and symlinks and raises `AR_SIDECAR_EXISTS` unless `overwrite=True`; full `notebook` rebuilds preserve valid sidecars via `is_preserved_user_sidecar` in `projections/catalog.py`. Uncontracted legacy filenames (such as `AR-0101_ReviewAnnotation.md`), cross-ID misplacements (such as `AR-0102.annotation.md` inside `AR-0101_*`), or unregistered orphan annotations are flagged with `AR_SIDECAR_INVALID`.

---

## 3. Sources, Dates & Legacy Provenance

- Source pages connect each stable source ID, version, and owning course to its read-only SHA-256 entry in `_store/blobs/`. Run `evidence <sha256> --output <new-file>` whenever you need a named copy outside `_store/`. Seeing a resource page in `70_resources/` is not a substitute for current-session `LessonScope` page consumption.
- Monthly grouping uses each record's explicit date rather than import timestamps; undated items stay under `undated/`.
- When `_legacy_archive/` is present, `legacy-map.json` maps every imported original path, snapshot, and SHA-256 to any structured entities referencing it (`blob_path` is relative to the logical instance root; `view_path` is relative to the reading root). Originals without a structured entity reference remain safely preserved bytes rather than missing features, and historical working memory or tickets never override newer stops or grant current-session permissions.
