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

读书和个人追问分别接回。本人明确要长期立题时，优先引用已有页记或讨论原件，按 `docs/entry-external.md` 的本人入口保存独立决定；A 等本人重提，默认 B 只在正常获准活动遇到新材料后择机提醒，C 按具体委托研究。提醒不开放预读、跨书取材或私人原因。只报第19页的位置不带出问题，回查第6页不挪正文书签。同名地点只作线索，核书版、选段、地点和独立上游。学生只说“会不会”就保留疑问语气，撤回误读只重核真正依赖它的结论；现有知识联系不等于实质依赖或分享许可。

EG 只获准定位时，只指出去哪核。发出邀约不证明对方接下，收到反馈不证明作者采用。解除课程关联也不改变外部进度。

独立阅读的第一条业务读取用 `read reading-resume`。不预取课程 context、共享画像、home、旧问题或整档。没有课程、笔记也能接读。多本在读时只列候选，点名后用 `read reading-resume AR0001 --book A --document D1`。核对书名、版次和文档，参考版不能替换主读本。登记未读的书不算在读。建档用 `next_reading_id`，同书补卷用 `reading.resources.append`，保留原停点。

点名时直接用 `read reading-resume --book "完整书名"`，也能找到单独搁置的书。书名忽略首尾空白和大小写，编号须逐字匹配。只记得部分书名时用 `read reading-resume --book '*'`，列出在读、暂停和登记未读的书，含各自当前文档编号及停点。遇同名异版、跨 AR 重号或书名与编号冲突，按候选核对 AR 和书版，无法唯一确定时请读者选择。只查位置不恢复、不执行下次安排。

若整项仍在记录，选中的书单独搁置，`resume_if_requested` 只提示可用动作和字段。“看看这本书停在哪”只报停点，不写入。“继续读这本书”已明确要求恢复，核对动作能力和版本后，依这次读者原话和出处用 `reading.progress.record` 只把该书改为 `reading`。核实回执，再按原停点和读法接读。提示本身不能代替读者决定。

接续先处理本人本次仍保留的寻找或判断，再报正文位置、复述前约或问先后。本人要先自己找且不许提示，就只简短确认等待。连上下文里已有的页码、位置、标题、符号和线索也不复述，不用“按约先看某处”替本人定位，不问定向问题，不交助手寻找，也不接讲正文。保存的停点和读法继续保留，不等于要在等候回复中报出。只说“继续”不解除这项分工。本人改为请老师核对后，才按当次许可接核对。

确认本次可接正文后，看 `next_action`。停点的 `next` 优先于长期读法。若为 `ask`，`report_stop_then_wait_for_reader_question` 表示只报停点，等读者主动提问。教师不出题、不反问，也不催读者选下一步。只问位置时，只报必要的版次、卷册与停点，不附已读范围或完成事实，不执行另约的回查。`continue` 从原处接，`headings` 核过原文只给本节结构，隐去泄底标题、例子和答案。暂停、未选定或没有停点时，先按返回的状态处理。禁止往后看时，连下节标题也不查。

只说“继续”时，区分正文读法与另约的回查。只用本次获准的同书原话和办理结果。需核前约时只核获准指定的那条进展，不扫历史。约好先查且仍未完，在本人当前分工允许时接查证，保留正文停点和读法。回看不证明查完，旧约也不证明仍待办。查毕、约好放下或只有旧疑问时照常接正文。确知两件都待接、先后不明且第一步不同，才问一次先接哪件。问句也不能带出本人仍保留寻找的定位或线索。分工或顺序已经明确就直接依约办理，不把每次接续都变成反问。接手只见停点和读法时照此办理，不猜前约，不透露受限事项。

**依原约接回查时。** 区分当时说过什么和本次仍需办什么。当前办理材料已说明查毕，就不再查。明确仍需查，才按当前分工接这项待办。没有当前办理材料时依前约衔接，不把当时未清写成现在仍未清，也不声称已毕。不因缺办理记录就追加确认或索材。确缺本步必要材料时，只说明实际缺口并守住获准范围。

查证时分清原页所写、读者补证和未核部分。核清材料不代判本人已经理解。讨论中，若已读材料表明眼下的判断依赖旧疑问，且本人未保留寻找、允许提醒，可点明哪一步依据待核。有独立依据时只解释当前这一步，旧疑问及取舍理由只留核验侧，不在给本人的回复里提及或说明无需回查。已约好放下也先不提。提醒不自动续查或暂停正文。没有另约时，只暂缓依赖缺证的判断，不挡住整条主线。不能靠预读判断后文是否受影响。

用 `--source FILE` 核对明确指定的本地原件，登记路径只供定位。遇 `report_stop_saved_mode_and_source_problem_only`，报原版停点、已保存的读法和原件缺失、未核或换版的具体问题。有单次安排时说明它和长期读法的区别。先不展示结构或代用其他版本。看过一屏就只说这一屏。小说探索、外语拆句等约定只用于指定书或当次请求。

“你也别往后看”从第一步起加 `--no-lookahead`，其他取材同样止于获准片段，目录、方法提示和反问也不能泄底。已有上下文无法撤回，需严格隔离就另用干净上下文。否则可按问题核一句或跨章查，不设固定页数。展示默认不预告，`--preview off` 或 `--preview on_demand` 仅管本次。只问下一段就只预告该段，标明“预告”、范围和出处。

明确回查本人页记可用 `--notes --chapter 3 --section 4`，章、节可省。`reaction_only` 仅能核实本人反应和版本，不据此展开引文或推断整段已读。严格模式还须有停点以内的已读区间。明确要某份整理稿且已核准整个范围时用 `--source FILE --material M1`。范围不明、材料已替换或来源变化时不展开。完整审计另行进行，先说明可能含后文。

讨论仅用本次已经获准的同书材料。读者开始讨论后，可主动比较其中反复出现的追问、观点修正、反证及相反解释。先回应当前问题，再判断旧材料能否帮助理解，无需读者先给线索命名。需要提炼、复核或采用旧方法时，运行 `skill methods --language zh`，按其说明区分原话、教师观察和实际使用。阅读不沿用课程扩读入口，不预取旧问题或扩大到未获准的页、书、画像或整档。权限、材料或动作能力不足就保留缺口，不猜测，不以读全档补齐。只查位置或约定等读者发问时，报位置即停，不展示旧问题、比较结论或方法提示。独立阅读、暂停、拒绝提示、可选研读开关和防剧透约定继续有效。

### step/record

留实际行动、反馈、错误根因和来源；读书笔记保留原文/资源/待消费候选。课堂理解不能替代 E1–E4 等真实实践证据。长篇细读笺注等 AR 长文本可写入所属 `AR-NNNN_*` 目录下的合法 Markdown sidecar `AR-NNNN.annotation.md`（由受保护写入器落盘，`notebook` 重建自动保留不误删），但 sidecar 不替代账本中的 `reading.note.record` 事实或课程进度。

普通阅读讨论不自动建档。明确要求“记下”或本次已有适用的记录授权时，才保存获准内容及出处。保留读者原话，把作者引文、读者反应与教师解释分开。不知道一句感想具体指什么时，不补写成已确定的根因。相似页记可成为待复核线索，尚不足以确认稳定偏好、个人模式或已掌握。改变长期读法仍须读者的相应决定。`skill methods --language zh` 的指引不扩张阅读记录授权。未获准记录时不写入。没有新发现时不要求新增写入。

先用 `actions` 和 `action` 核对动作及字段能力，缺失或不明就停下相应写入。“下次先看标题树”随 `reading.progress.record` 的停点记 `next`。新停点未交代就清空旧安排，保存失败仍认原停点。只查、回看、临时换书和单记区间不消耗安排。只记读者报告的实际区间，保留跳段。模型预读、翻页或听过摘要不自动记进度、时间或反应。“这本以后每节先看标题树”或长期预告偏好才用 `reading.preferences.set`。问搁置书停在哪只报位置。明确续读且 AR 在记录时，只恢复该书并核实，已在读不重复写。整项暂停须明确同意后才用 `reading.transition` 恢复，保留单书状态。

“这段跳得太快了。记下这句，停在第 19 页，整个计划先暂停。”保留完整发言、出处及从零计的半开区间 [0, 8)，学生 `actor.text` 和页记 `body` 均取“这段跳得太快了。”。同一 `act --batch` 先存反应、再存停点、最后暂停。原句、个人反应和解释分开，补引文用同位置的 `supplements`。已确认引文优先，OCR 不算确认。保存整理稿须另获指令，记录来源指纹、范围和重组依据。

计时须有时长、带时区的开始时刻、对应的 AR、书、文档及依赖版本。若接读结果的 `versions` 含当前学生档案版本，也须带上。只有“约 20 分钟，停在第 19 页”时随停点保留原话，告知用时尚未入账，补齐只补计时。归属错则整批拒绝。核对日常回执的 `verified` 和每步 `checks`，只确认已证实的字段。失联按原请求 ID 或批次父 ID 用 `lookup`，必要时仅原样重试。已提交但缺定位时说明“正文已存，位置尚未核实”，保留原 ID 查证，不重写。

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

Resume the book and a personal inquiry separately. When the learner chooses an independently managed question, prefer an existing note or dialogue and save that decision through personal continuity in `docs/entry-external.md`. A waits for the learner, default B allows a timely reminder on genuinely new material encountered in permitted work, and C needs a specific research commission. A reminder adds no preview, cross-book access or private reasons. A position-only reply on page 19 brings no old question; checking page 6 does not move the main bookmark. A shared name is a clue: verify edition, selected passage, place and independent upstream source. Preserve "could it be" as a question. On correction recheck only actual dependents; a knowledge link is neither a substantive dependency nor sharing permission.

With locator-only EG access, say where to check. An invitation does not establish acceptance. Feedback does not establish adoption by the author. Removing a course link leaves external progress unchanged.

For standalone reading, make `read reading-resume` the first business read, even with no course or notes. Skip course context, shared profiles, home, old questions and full archives. Offer neutral choices if several books are active. Select with `read reading-resume AR0001 --book A --document D1`. Check the edition and document. A reference copy cannot replace the reading edition. Registered books may be unread. Use `next_reading_id` to start an AR and `reading.resources.append` to add a volume without moving the stop.

Use `read reading-resume --book "Full Title"` to find a named book, even when paused. Titles ignore outer whitespace and case. IDs match exactly. For a partial title, use `read reading-resume --book '*'` to list active, paused and unread books with current document IDs and stops. Check the AR and edition when titles, IDs or both collide. Let the reader choose if ambiguity remains. A location query neither resumes the book nor performs the saved next step.

For a paused book in a recording AR, `resume_if_requested` supplies only an action and payload. “Where did I stop?” calls for the position alone, with no write. “Continue reading this book” explicitly requests resumption. Check action support and versions, attribute the reader's actual statement and source, then use `reading.progress.record` to set only this book to `reading`. Verify the receipt and resume at the saved stop in the agreed mode. The hint cannot supply consent.

Before reporting the main stop, restating an agreement or asking about order, honor any search or judgment the reader still reserves for themselves in this exchange. If the reader will search first and prohibits hints, only briefly acknowledge and wait. Do not repeat even pages, positions, titles, symbols or clues already present in context. Do not locate the passage by saying “as agreed, start at ...”, ask leading questions, delegate the search or begin the main text. Preserve the saved stop and mode without reporting them in the waiting reply. “Continue” alone does not release this division of work. Resume checking within the current permission only after the reader changes it to a request for the teacher to check.

Once the main text may be resumed, follow `next_action`. The stop's `next` takes priority over the book preference. In `ask` mode, `report_stop_then_wait_for_reader_question` means state the stop and wait for the reader to ask. Do not pose a question, quiz the reader or prompt them to choose a next step. A location-only question calls only for the necessary edition, volume and stop, without adding read ranges or completion facts or carrying out a separately agreed check. In `continue` mode, resume in place. For `headings`, give only the verified section structure. Omit revealing titles, examples and answers. Respect paused states, unresolved selections and missing stops. If lookahead is prohibited, skip even the next heading.

For “continue”, distinguish the main reading mode from a separate agreement to check an earlier passage. Use only permitted words and outcomes for this book. If needed, check just the designated, authorized progress entry without scanning history. If the check was to come first and remains open, resume it only as allowed by the reader's current division of work, preserving the main stop and mode. Revisiting a page does not prove completion. An old agreement alone does not prove a current duty. Resume the main text after completion, an agreement to set the issue aside or an old question without a continuing task. Ask once which comes first only if both tasks are known to remain, their order is unclear and their first steps differ. The question must not reveal locations or clues the reader still reserves finding. Follow an already clear division or order without turning every continuation into a question. With just the stop and mode, follow them without guessing or disclosing restricted matters.

**When resuming a check under an earlier agreement.** Distinguish what was said then from what still needs doing now. If current handling material says the check is complete, do not repeat it. If it explicitly remains open, resume that duty within the current division of work. Without current handling material, follow the earlier agreement without turning a past gap into a claim that it remains open, or claiming completion. Missing handling records alone call for neither extra confirmation nor a request for source material. If this step actually lacks necessary material, state only the real gap and stay within the permitted scope.

Separate the author's words from the reader's added reasoning and unverified claims. Verifying the material does not establish that the reader understands it. During discussion, if the permitted passage already read shows the current decision depends on an open issue, the reader has not reserved the search and reminders are welcome, flag the specific gap. With independent support, explain only the current step. Keep the old question and reasons for setting it aside on the verification side, without mentioning them or saying no earlier check is needed in the learner's reply. Leave the question aside when the reader asked to defer it too. A reminder alone neither resumes a check nor pauses reading. Absent another agreement, withhold only the dependent judgment without blocking the entire main thread. Do not look ahead to determine whether later text depends on it.

Verify an explicitly supplied local original with `--source FILE`. A locator is only a reference. For `report_stop_saved_mode_and_source_problem_only`, report the original stop, the saved reading mode and whether the source is missing, unverified or changed. Distinguish any one-time plan from the lasting preference. Withhold the structure and do not substitute another edition. With one screen, cover just that screen. Keep novel exploration or language analysis specific to the book or request.

For “don't look ahead either”, apply `--no-lookahead` from the first read and restrict all other retrieval to allowed excerpts. Avoid indirect clues in contents, methods and questions. Earlier context cannot be erased. Use a clean context for strict isolation. Otherwise check as little as one sentence or search across chapters as needed, without a fixed page window. Default to no unsolicited preview. `--preview off` and `--preview on_demand` last one call. For “what comes next?”, label the preview with its source and requested extent.

Explicitly requested reactions use `--notes --chapter 3 --section 4` with optional chapter and section. A `reaction_only` result confirms the reader's reaction and version. Do not expand the quotation or infer a completed passage. Strict mode also requires a reported range within the stop. Retrieve a requested study aid with `--source FILE --material M1` only when its entire extent is permitted. Withhold ambiguous, superseded or stale material. Warn about possible spoilers before a separate full audit.

Discussion uses only the same-book material already permitted for this exchange. Once the reader starts discussing, proactively compare recurring questions, revised views, counterevidence and alternative explanations within that material. Respond to the present question first, then judge whether old material helps. The reader need not name the cue in advance. When distilling, reviewing or applying an old method, run `skill methods --language en` for the procedure separating original words, teacher observations and actual use. Reading does not permit course expansion commands, prefetching old questions or extending retrieval to unapproved pages, books, profiles or archives. Leave a gap when permission, material or action support is missing. Do not guess or read the full archive to fill it. For a location query or an agreement to wait for the reader's question, report the position and stop without old questions, comparison conclusions or method hints. Preserve independent reading, pauses, refusal of hints, optional-study settings and spoiler boundaries.

<!-- t2ag-pointers -->
<a id="step-route"></a>
[CL-EXT-01](../../gates-and-flows.md#cl-ext-01) · [CL-GUIDE-10](../../gates-and-flows.md#cl-guide-10)

### step/record

Retain actual action, feedback, root cause and sources, plus reading notes/resources/candidates. Classroom understanding is not real-world practice evidence. Long-form reading commentaries may be saved to the legal Markdown sidecar `AR-NNNN.annotation.md` inside the matching `AR-NNNN_*` folder via the protected writer (preserved across full `notebook` rebuilds without replacing journaled `reading.note.record` facts or course progress).

Ordinary reading discussion does not automatically create records. Save only the permitted content and sources when the reader explicitly says to save it or an applicable recording authorization already exists for this exchange. Preserve the reader's words and separate the author's quotation, reader's reaction and teacher's explanation. When a reaction's meaning is unclear, do not fill it in as an established root cause. Similar notes may supply review cues but do not establish lasting preferences, personal patterns or mastery. Changing a lasting reading mode still requires the reader's corresponding decision. The `skill methods --language en` guide does not extend reading-record permission. Do not write without recording permission. With no new discovery, no additional write is required.

Check `actions` and `action` for action and field support before writing. Stop the affected write if support is absent or uncertain. “Headings next time” sets `next` on this `reading.progress.record` stop. A new stop without instructions clears that plan only after a successful save. Queries, switching books and range-only updates preserve it. Retain actual reported ranges and gaps. Model retrieval, page turns and hearing summaries imply no progress, time or reaction. Use `reading.preferences.set` for lasting book choices such as headings each section or preview permission. A location query about a paused book only reports its stop. On explicit continuation within a recording AR, resume just that book and verify once. An active book needs no write. Resume a paused AR through `reading.transition` only on explicit instruction, preserving individual book states.

For “Too fast. Save that, stop on page 19 and pause the plan”, retain the full utterance, source and zero-based half-open span [0, 9). Use “Too fast.” verbatim for both student `actor.text` and note `body`. Order one `act --batch` as reaction, stop, then pause. Separate the author's quotation, reader's reaction and explanation. Use `supplements` at the same location to add a confirmed quotation. Confirmation takes precedence over a pending note. OCR alone is insufficient. Save study aids only when requested, with source fingerprint, extent and basis for reorganization.

Time requires duration, a zoned start, the correct AR, book, document and dependency versions. Include the current student profile version from the continuation’s `versions` map when present. Given “about 20 minutes, stopped on page 19”, keep the statement with the stop, explain that time is pending and add only time once complete. Wrong ownership rejects the batch. Check `verified` and per-step `checks`. Acknowledge only proven fields. After a lost response, use `lookup` with the original request or parent batch ID and retry only the identical request if necessary. If only the body was saved, say the location is unverified and retain the original ID for investigation without resubmitting.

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
