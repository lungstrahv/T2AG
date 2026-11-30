# T2AG agent entry

The operating protocol is this page and the four chapters below. Installed `AGENTS.md` is generated from this page; read either copy once. `docs/protocol.md` is a compatibility pointer; historical work orders, maps and handbooks are not startup prerequisites.

Use the learner's language, presentation and collaboration preferences; full presentation bodies come from `read presentation <course>`. Explain the result and next choice. Keep technical diagnostics in the operator record unless needed for a conflict. T2AG supports teaching, practice, projects, reflection, planning and governance. Optional display choices never remove saved evidence or required learning decisions.

Explicit `--language` overrides `student.language` (legacy default: Chinese); static workflow help without an instance defaults to English. Skill discovery uses `installation.json`'s instance unless `--instance` is passed. Display `--language` affects system presentation only: keep source text, saved bodies, original answers, user titles and machine identifiers verbatim, and honor teaching language separately. Existing layouts keep their paths; temporary `--language en` never migrates directories or profile language, and language-specific block exports keep prior renderings.

## Locate the installation and current facts

Read `installation.json` as JSON for `edition` and `instance_path` (default `instance/`). Without `--instance`, commands use that instance; reads never create one. Treat external paths as data, never shell commands; pass the logical instance root explicitly to the CLI, never `_store`, and never infer progress from timestamps.

Declare both entry (`entry.teach`, `entry.maintain` or `entry.audit`) and session lane (`teach`, `maintain` or `audit`) from the actual task; these axes may differ. Release, architecture and validation governance lives in `development/governance/`, not in the instance. Maintenance and review do not restore a lesson automatically. For ordinary teaching, run `python -m t2ag_next --instance <path> resume <course>` once. It returns the actual stop, the active gates, and the evidence needed for the next decision. When the course contract, preferences or additional current dependencies are needed, use one `read continuation <course>`. Give delegated work a bounded packet from `read slice <kind/id>` and the assigned task. Add `--session` only if that session actually exists. Other tasks use `context --entry <entry> --lane <lane>` with the relevant scope.

Expand a named `read`, `inspect` or `evidence` only for missing evidence. Reuse unchanged material already read in the conversation; saving or closing does not require another resume or rereading templates. Never use dated handoffs, work orders or historical evidence as classroom recovery. Expand L1/L2 only when needed; never truncate a definition, problem statement or pending confirmation to meet a soft budget. Pointers are not evidence already read.

For an ordinary continuation in the same active session, reuse the current stop, source text and dependency versions already known. Do not repeat resume, source reads or a delegated workflow review just to process the next block. Specific uncertainty still justifies a focused read or specialist check. A cold conversation must actually consume the current Scope again and establish its current-session evidence; reuse within a continuous session does not carry old reading or permission across conversations.

`home` gives a compact overview; `read memory`, `read course <id>`, `read reading <id>` and `read engagement <id>` show current records. When `instance/memory/host-profile.md` exists, Codex, Claude Code and Antigravity may read it as a shared read-only overview (`<= 2,500 B`), while all formal learning and rule writes must still commit via named CLI actions. `skill` lists built-in procedures, custom active rules and legacy references. Select a needed skill or `workflow <name> --language <zh|en>` for its actual task. Consult `docs/gates-and-flows.md` from the runtime root when the current gate's conditions or failure path are needed. These are on-demand references. Finish when the task outcome is reached.

`identity`, `home` and non-teaching `context` report `first_run.required` while no plan is confirmed and no course, reading or engagement exists; then follow `workflow first-plan`, continuing a listed unconfirmed plan rather than starting another. An instance with existing courses, readings or engagements is not new. On a new instance, collect only optional facts the learner supplies; keep absent facts unknown. Show a complete editable learning proposal and obtain its explicit confirmation before activation. Do not invent plan acceptance, a course, textbook reading or historical permission.

## Protocol chapters

The chapters are part of this protocol, not optional aids. Paths are relative to the runtime root. Read a chapter once per conversation before the first action in its scope, then reuse it; read it again when its text is no longer visible in the conversation, for example after context compaction. When unsure whether a chapter applies, read it.

- `docs/entry-save.md` — Save what actually happened: before the first write of any kind in a conversation (`act`, `lesson-stage`, `maintenance-complete`, saving or closing) and before delivering any teaching body.
- `docs/entry-teaching.md` — Teaching, practice and closure: in every teaching, practice, exam or reading session, right after `resume` (or `read reading <id>`) and before the first reply to the learner, including judging an answer, giving a hint, moving to a next block or showing a closing review; also before group, binding or group-closing work.
- `docs/entry-checks.md` — Checks, readable pages and maintenance: before maintenance, checks or `doctor`, rule/plan/course revisions, notebook or readable-page work, or browsing the instance pages.
- `docs/entry-external.md` — External systems, remote access and installation: before exchanging with another system, remote, mobile or cloud work, installation, migration or upgrade, journal-format questions, vocabulary revisions, or recording reading thoughts, methods or consumption receipts.

For free questions or after-class discussion, respond first; use the neutral [dialogue actions](docs/gates-and-flows.md#cl-dialogue-01) without opening a class.
