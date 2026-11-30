---
{"name":"reading-practice","id":"builtin/reading-practice","protection":"ordinary","protection_reason":{"zh":"提供按需阅读、实践及绑定的操作指引；不接管所属对象的治理权威。","en":"Provide task-specific reading, practice and binding guidance without taking over their governing authority."},"title":{"zh":"阅读、实践与弹性 R","en":"Reading, practice and elastic R"},"entry":"entry.teach","lane":"teach","workflow":false,"steps":[{"id":"route","actions":["reading.create","reading.transition","engagement.create","engagement.transition"],"commands":[],"clauses":["CL-EXT-01","CL-GUIDE-10"],"gates":[]},{"id":"record","actions":["reading.note.record","reading.resources.append","engagement.record","engagement.entry.record","praxis.record"],"commands":[],"clauses":["CL-EXT-01","CL-GUIDE-10"],"gates":[]},{"id":"retire-recur","actions":["engagement.record","engagement.entry.record"],"commands":[],"clauses":[],"gates":[]},{"id":"vocabulary","actions":["vocabulary.import_legacy","vocabulary.inbox.import","vocabulary.word.settle","vocabulary.root.decide","vocabulary.root.graduate","vocabulary.anki.record"],"commands":["vocabulary summary","vocabulary page","vocabulary export"],"clauses":["CL-EXT-02"],"gates":[]},{"id":"bind","actions":["binding.create","binding.transition","binding.record","binding.retire"],"commands":[],"clauses":["CL-EXT-01"],"gates":[]}],"on_failure":[{"when":"ownership_or_scope_conflict","return_to":"route"},{"when":"evidence_window_missing","return_to":"record"}]}
---

# Reading, practice and elastic R

## zh

### start

继续阅读/实践，或把明确 Project/Praxis 关联到组的弹性执行。

### done

本地记录、外部权威与下一步可区分。

### stop

不自动升级课程、不授予掌握、不改外部事实；专业生词链走专用消费者。

### checks

R引用/类型/状态；行为退役的语义窗口仍须实际判断。若为 AR 产出长文本注解侧车文件，须核验其位于 `10_学生/活动记录_AR/**`（或英文 `10_student/activity_records_AR/**`）对应 `AR-NNNN_*` 文件夹内且严格命名为 `AR-NNNN.annotation.md`，前缀 ID 与目录及已登记 `reading/<ID>` 一致；历史残留命名（如 `AR-0101_ReviewAnnotation.md`）、跨 ID 错放或未登记孤儿文件均触发 `AR_SIDECAR_INVALID`。

### step/route

阅读先进入 AR，可跨书且不必升课；EG 是持续实践。外部治理的事实仍归外部系统，T2AG 只索引/注记。

### step/record

留实际行动、反馈、错误根因和来源；读书笔记保留原文/资源/待消费候选。课堂理解不能替代 E1–E4 等真实实践证据。长篇细读笺注等 AR 长文本可写入所属 `AR-NNNN_*` 目录下的合法 Markdown sidecar `AR-NNNN.annotation.md`（由受保护写入器落盘，`notebook` 重建自动保留不误删），但 sidecar 不替代账本中的 `reading.note.record` 事实或课程进度。

### step/retire-recur

行为问题按原治理约定，用完整观察窗口证据（如两个月净记录）判退役；复发引用原根因重新进入。净记录不能由缺日志推断；外部治理只保存其决定的注记，不代它改状态。

### step/vocabulary

生词 EG 用 import_legacy 显式接回旧资料，Inbox 去重后人工安放词义/词根；三词只成候选，真实根课与两个家族词才毕业。summary 查当前链，page/export 显式写新文件；Anki 仅在真实外部回执后 record，目录和导出不算发送。

### step/bind

R 默认单 Project/Praxis + group owner，idle/active/paused/closed，预算权重0；不抵 G 欠账。共享仪式明确 shared_ritual，冻结旧 Reading R 永不激活。

## en

### start

Resume reading/practice, or bind a Project/Praxis to a group's flexible execution.

### done

Local records, external authority and the next step are distinguishable.

### stop

Do not upgrade to a course, award mastery or rewrite external facts automatically; use the vocabulary consumer for that specialized practice.

### checks

Check R references/types/states; behavioral retirement still needs real window evidence and judgment. For long-form AR annotation sidecars, verify the file is named `AR-NNNN.annotation.md` (`^AR-\d{4}\.annotation\.md$`), lives inside its matching `AR-NNNN_*` folder under `10_student/activity_records_AR/**` (or the localized Chinese AR folder), shares the parent folder's `AR-NNNN` prefix, and references a registered `reading/<ID>` object; uncontracted suffixes (such as `AR-0101_ReviewAnnotation.md`), cross-ID placement, or orphan annotations trigger `AR_SIDECAR_INVALID`.

### step/route

Reading belongs to AR without requiring a course; EG is ongoing practice. Externally governed facts remain external, with local indexes/annotations only.

<!-- t2ag-pointers -->
<a id="step-route"></a>
[CL-EXT-01](../../gates-and-flows.md#cl-ext-01) · [CL-GUIDE-10](../../gates-and-flows.md#cl-guide-10)

### step/record

Retain actual action, feedback, root cause and sources, plus reading notes/resources/candidates. Classroom understanding is not real-world practice evidence. Long-form reading commentaries may be saved to the legal Markdown sidecar `AR-NNNN.annotation.md` inside the matching `AR-NNNN_*` folder via the protected writer (preserved across full `notebook` rebuilds without replacing journaled `reading.note.record` facts or course progress).

<!-- t2ag-pointers -->
<a id="step-record"></a>
[CL-EXT-01](../../gates-and-flows.md#cl-ext-01) · [CL-GUIDE-10](../../gates-and-flows.md#cl-guide-10)

### step/retire-recur

Retire a behavioral issue only with its policy's actual observation window (for example two clean months); recurrence reenters the same root cause. Missing logs are not clean evidence. For external governance, retain the owner's decision as an annotation.

<!-- t2ag-pointers -->
<a id="step-retire-recur"></a>

### step/vocabulary

For vocabulary EG, explicitly import retained legacy data, deduplicate Inbox captures and settle meanings/roots by human judgment. Three words create a candidate; graduation needs an actual root lesson and two family words. Read summary, or explicitly write a new page/export file. Record Anki only after an actual external receipt; discovery/export is not sending.

<!-- t2ag-pointers -->
<a id="step-vocabulary"></a>
[CL-EXT-02](../../gates-and-flows.md#cl-ext-02)

### step/bind

Elastic R owns one Project/Praxis reference and a group, with idle/active/paused/closed and zero budget credit. Shared rituals have another type; frozen legacy Reading R cannot activate.

<!-- t2ag-pointers -->
<a id="step-bind"></a>
[CL-EXT-01](../../gates-and-flows.md#cl-ext-01)
