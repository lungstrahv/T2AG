---
{"name":"resume-source","id":"builtin/resume-source","protection":"core","protection_reason":{"zh":"保护真实停点、本会话教材消费与不得继承旧许可的恢复边界。","en":"Protect the actual cursor, current-session source consumption and noninheritance of old permission."},"title":{"zh":"恢复与读源","en":"Resume and read sources"},"entry":"entry.teach","lane":"teach","workflow":true,"steps":[{"id":"context","actions":[],"commands":["resume","read","inspect"],"clauses":["CL-ENTRY-03","CL-BLOCK-01","CL-BLOCK-05","CL-SOURCE-02","CL-LEARNING-DAY-01"],"gates":["g-resume"]},{"id":"source","actions":["session.start","scope.create","lessonmap.create","preparation.create","scan.record"],"commands":["evidence","assets prewarm","source-edition-check"],"clauses":["CL-SOURCE-01","CL-SOURCE-02","CL-GUIDE-03"],"gates":["g-source"]},{"id":"prepare","actions":["block.supplement.record","lesson.prepare_next"],"commands":["action","act"],"clauses":["CL-GUIDE-03","CL-GUIDE-05","CL-GUIDE-06","CL-GUIDE-08","CL-DELIVERY-02","CL-BLOCK-04"],"gates":["g-source","g-block-permission","g-page-turn"]},{"id":"resume","actions":["session.opening","ticket.issue","block.present","cloud.anchor.resolve","migration.cursor.recover","migration.cursor.restate"],"commands":["classroom-reply","lesson-stage","lesson-export","teaching-export","read teaching-body"],"clauses":["CL-DELIVERY-01","CL-BLOCK-06","CL-GUIDE-07","CL-GUIDE-08","CL-GUIDE-09"],"gates":["g-opening","g-block-permission","g-presentation","g-page-turn"]}],"on_failure":[{"when":"source_missing_or_changed","return_to":"source"},{"when":"cursor_conflict","return_to":"context"},{"when":"unused_ticket","return_to":"prepare"},{"when":"lesson_log_conflict","return_to":"resume"},{"when":"file_delivery_failed","return_to":"resume"}]}
---

# Resume and read sources

## zh

### start

进入或恢复指定课程；跨会话不继承旧扫描和旧票。

### done

停点、原文和本次会话对应，下一步由实际等待项决定。

### stop

本次读源未证成或前门未闭，就停在该等待项。

### checks

只核当前来源闭包；普通恢复不跑全量 doctor。

### step/context

主教师在明确教学意图时按 `docs/entry-teaching.md#teacher-registration` 核本机本课授权。默认关。只读接课、查阅和准备均不采集。学生可一次同意双端，此后换窗、换端、新课或沿用会话都由老师按有效范围登记。学生不用找窗、报位置、抄话或跑命令。

从接课信息取课程和活动，用 `python -m t2ag_next.service.dialogue --instance DIR -` 从标准输入读一份 UTF-8 JSON。用 `{"op":"consent","course_id":"C"}` 查本课，附 `activity_id` 查活动限制。只在学生明确允许本机为复盘定位来源、核前缀与近期消息及工具标记、保留登记与可见师生原话并约定留存期后，用同范围最新 generation 提交一次 `{"op":"grant","course_id":"C","hosts":["codex","antigravity"],"authorized":true,"expires_at":null,"generation":0}`。可缩至单端或活动，null 表示保留至清除，定期用带时区的到期时间。

每次在当前主窗单独调用，如 `{"op":"event","course_id":"C","activity_id":"C/lesson","host":"codex","event":"begin","call":"NewTeacherCall45"}`。在本次工具命令内直接写入整份 JSON 和新选的 16–64 位英数字标记，程序核本次调用与最近学生发言。工具尚未落源时，若能安全私下传递，用当前可见学生整句作 `trigger` 替代 `call`，按 JSON 编码，勿拼入命令执行。Codex 沿用宿主 `CODEX_THREAD_ID`。另一端用 antigravity，教师仅据宿主明确提供的当前主窗标识为本次进程设置 `T2AG_ANTIGRAVITY_THREAD_ID`。无依据就留缺，不能猜最近文件。核回执状态、位置、条数和缺口。窗已定位也可能没有原话。

开课和每次续课用 begin，活动尚未建立时正常建好即核开场句，不等首份作答。连续授课每条新学生发言用 sync，收至该句并带入其间教师回复。暂停、换课、转维护或交接用 break 截在转场句前。思考暂停先静候，来不及截断则留旧尾未核。回课、切窗及中断后重用 begin。仅当教师亲历连续课堂才接段。停①当次用 `"skip":["1"]` 断段且不传原句。隐私暂停用 suspend，须明确重授。withdraw 或 erase 停收并清本范围自动副本，expire 清到期副本。禁收期不补。私有明文目录 `.dialogue-auto-v1` 禁共享。

首次备课或冷续课用一次 `read continuation <course>`，已有同一快照就复用。按安装根目录的 `docs/entry-teaching.md#cl-block-01`（接课与定位）分清初案、当前定义与本堂路线，核对实际活动模式、停点、待答和许可。核 `learner_profile.custom_fields.r5i_preferences`，按本次、本课、全局和包默认次序决定是否查相关依据。定义或偏好变动时更新依据。⑤启用且当前问题确有需要时，用 `compounding course <course> --full` 查 `r5i.thread_map`，按 `docs/entry-teaching.md#cl-block-02` 从原话找回追问，逐项核实 `recheck`。未选问题和试想只供回看。独立作答、暂停或拒绝提示时不展开。

进入时resume一次读取真实停点、teaching_floor（含置顶personal_taboos与教师核心底线）及约定；跨会话续接已开课未完结课次时，按continuation_orientation先用2-3句交代上次停点、本节位置与课首抽查触发原因，绝不冷抛裸题。同一连续会话沿用已知状态和版本，只展开缺失或变化的证据，不为下一块重复恢复或常规再派流程审查。具体不确定性可做针对性核查。

### step/source

冷会话须实际重读当前 Scope 后记本次 `scan`，版式敏感页看整页图；当 `verified_text` 与原书整页 PNG 并存时，切块前先分别记下文本与版面的标题、例题编号和定理顺序（连同当前三项哈希写入回执），运行 `source-edition-check RECEIPT` 预检（新建 `preparation.create` 也会强制核验同一 `edition_check`），严禁仅凭纯文本切块漏题。连续会话复用已读且未变的来源；来源或 Scope 真变才走相应备课恢复，不因同 Scope 增补分块重开 session。

### step/prepare

需要核实本课已采用的块、版本或覆盖时用 `read preparation-dependencies ACTIVITY`，按已提交回执更新。修页可用 `read page-revision-draft FILE`。多页核版把各页回执放进一个只含 `receipts` 数组的对象，一次交给 `source-edition-check`。逐项核对返回页与预定范围，`all_checked` 只说明所交各页的图文比对情况。未做比对的页要另核读源形式。通过后可并行拟题和判据。

没有活动会话时，已有 Scope 的新备课可用 `read preparation-draft FILE`。课中同范围续备走 `lesson.prepare_next`，换范围沿用原授权流程，不为使用草稿而提前关课。主教师对照原文、题目、判据及实际授权，复核后只把草稿里的 `batch` 交给 `act --batch`。不确定引文位置时提供原句及出处，避免猜字符偏移。本次读源、许可和正式复盘另按原规程办理。

备课中，若教师推断会改变题面、判据或提示，按 `skill methods` 的教师复核流程回到原件。重要判断需要且已获准对读时，复用现有只读分工，让未见旧答与主教师初判的复核者独立读必要原件。主教师逐项回证，采纳有效反例、退回无据改判后单点提交。无人可独立对读就自核留限。复用已核证据，普通续讲不加组队、全课扫描或确认。

先按waiting_for处理原互动，拆块粒度对标pacing_reference。当前块简短澄清用block.supplement.record，禁止借supplement倾倒完整多步长证明或补教材漏题（超长触发SUPPLEMENT_TOO_LONG_SPLIT_RECOMMENDED时应拆块）；真新增同Scope块用lesson.prepare_next，一次存完整正文、判据和后继map/prep，保留同session、scan和cursor。未消费票先按实际用途处理；此动作不发许可、不关确认门。需要时读一次action例子填JSON，不写临时执行脚本。

### step/resume

按安装根目录的 `docs/entry-teaching.md#cl-block-02`（展示、改线和六项研读的启停）办理。首次展示或实际改线并展示后才随 `session.opening` 写 `skeleton`。只找回、比较或听取建议不写。启用时课前按问题查证，结课复盘，课后在当次操作内研读。课中不另加环节。独立作答不提示，本次暂停不写偏好，停用仍能查回更正。

有许可时，收到结课请求先登记 close，随后才做只读准备。对照 `dialogue.automatic.events` 和实收原话，跨窗未核尾条、超过十分钟的触发、可见性不明或登记失败都留缺，继续核正式材料。待确认讨论和更正用 review，重读受影响材料。继续学习先按原门撤回待确认提案再 begin。正式确认回执落地后才登记 finish，省略 call 和 trigger，由程序据回执核决定原句与时间。不能以登记代替决定或重开已结课。

正常说结课就按 `docs/entry-teaching.md#cl-close-01` 用 `close-prepare <活动>` 通读全课（本次停项从第一次读取就用下述临时参数），不让学生点题。逐段读 `dialogue.segments` 获准发言及 `material.items` 中的讲授、原答、帮助、评阅、已解和未解疑问、笔记、想法、反思及全部复核。跨页接上追问，未归题和无标记的也读，记录缺段。按目标、条件和推理辨认跨日换记号与同名异题，按 `groups`、`episodes` 核到具体作答成员。从 `reflection_hits` 和 `links` 回查触发处、更正及引用版本，保留未选原问。试想不当采纳。保存顺序不能代替发言先后，重新 inspect 得到的新版不能冒充旧原话。

先只看学生自己的话，串起尝试、停顿、改口和隔段重提，分出引文和转述。再按当时可见的顺序放回题面、示范、提示和更正。一句话可能既接自己的旧问，又答老师的新问，两头都回查。逐步辨清谁先给出、学生复述了什么、受助后自己又补了什么、后来是否独立用过。隔段重提或换了记号都不足以证明独立迁移。只见片段时说清是“在所见记录中首次出现”。先在草稿留下初判与出处。

②启用时，再用 `r5i.reconsider.cross` 定位值得复查的一两处。回到原文对照每次重提前的提示、同一说法下各自做的事、限定语及其成立条件。判断一段讨论为何发生时，固定目标和其余条件，试想抽掉一步还有哪些问题要谈。先核原课是否已有答案，再按需说明相对旧判断改了什么、哪份答复独有哪一点，缺参照就留未知。命中和漏检都不能代替核实。②暂停仍核实际帮助与正式更正。

复用旧判断或解释更正理由时，按 `skill methods` 核前提、反例和重建，遗漏依据回旧版本与下标找回。定点 correction 不枚举下游，不暗扩读取。正式复盘的重要决定需要且已获准时沿上述只读分工独立对读，由主教师裁定。六项停用仍纠正正式判断，分开整题、目标、帮助和计次，保留独立成立的部分。

按 `closing_preferences` 沿问题写完整首稿。讲清本课范围与全课分母、成绩、暂缓待办、计时依据和可选结果。把学生先看出什么、尝试和改口、教师给了哪一步及为何更正、学生随后做了什么、尚未独立验证什么写进正文。对照相似问题的其他解释，区分反馈、推断和实际决定。缺哪句就收窄相关判断。先从原件查正文遗漏，再从正文查每项判断。仅在缺口影响决定时自然核实，允许不答。临时缩小目标且证据已足便交所需结果，不另追问调查。全文可读可复制，私有底稿不转发。提案前和确认前重核相关变化，改稿重示重提，等新决定。无关变化不重复问。聊天至多八行并附全文，学生明确同意并核回执后才报完成。

长课或本次停项用同一服务的 `python -m t2ag_next.service.close_preparation --instance DIR ACTIVITY`。按需加 `--page-size 12000`，逐次带回 `--cursor NEXT`，到 `reading_page.next_cursor` 为 null 为止。按序拼接解码后的 text，来源变化从第一页重读。当次停项从一开始加 `--skip-r5i 1` 等，五偏好可用 `--preference lesson_student_feedback=off`，按请求逐项重复。①停不读底稿，②停仍核正式更正，③停不延伸研究，知识吸收开时仍要写透，关时不强写。归档另需许可。

下列仅用于另获授权的历史补取。清除全部资料时还要处理这类独立副本。

私人归档默认关闭。获单独明确授权后，教师只在本地核实主窗、文件头、纯课堂区段及师生实际可见性，依 `docs/entry-teaching.md#cl-close-01` 用 `python -m t2ag_next.service.dialogue --instance DIR REQUEST.json` 做 preview，再带原区段、sha256 和 generation 做 import。后续只补已核的不重叠区段。不明、暂停、混窗或子代理不收。status 查状态，pause 停读停存，重新允许才 resume，停用期不补。revoke 或 delete 清该活动本地底稿与索引，到期禁读后用 purge 清理。私有目录 `.dialogue-v1`、请求及输出是本地明文，勿共享。清除不涉及宿主原件、外部备份和正式结论。

云锚待定位先按当前来源 resolve 并保留原门。`log_first` 讲义导读模式下遵守 `chat_delivery_floor`，新块取得有效 `ticket` 后运行 `classroom-reply FILE`（传入 `ticket_id`、一句路标与单句短问），将正文安全暂存进固定 `teaching_log.md` 并生成带真实行号链接的三行指路短卡（跨页时先在聊天宣布页码、课堂树与前页覆盖，再把真实 `page_turn` 一并传入）；不重贴讲义全文，例题首块只给题面等思路，长证明一次只走一支。其他讲义交付方式与恢复已消费票的历史回执继续使用 `lesson-stage`。宿主向学生实际展示链接后再记 `block.present`，随后用 `lesson-export` 更新讲义并将原答、评价与进度分存 `learning_record.md`。暂存不耗票、不记呈现，严禁手写脚本改日志。学生说「我思考一下」时立即安静等待（`classroom-reply` 也可在读取实例前直接返回一句静默应答，由宿主发送）：零推导、零提示、零追贴题、不凑单落盘。有长期讲义价值的答疑可在 `question.answer` 传 `sync_to_handout` 同步写回讲义并返回行号；逐步问答模式先备妥核心 `block.body`、冻结判据并领票，微步互动过程不写盘，真正走通核心后再 `present` 与 `assess`；延伸补充走 `supplement` 与 `export`，中途停下走 `activity.save`。

### failure/0

补当前来源证据；摘要或历史哈希不能替代读源。

### failure/1

保留冲突与原正文，先查清停点，不猜进度。

### failure/2

核已有票的实际用途，不挪用、不伪造拒绝；同Scope续备不会代替当前许可。

### failure/3

保留旧手工日志和已有内容；核对人工修改冲突后再刷新，不盲目覆盖或推进教学门。

### failure/4

文件已准备不等于已交付；保留未消费票，处理实际交付失败后再呈现，不提前block.present。

## en

### start

Enter or resume a named course; a new conversation does not inherit scans or tickets.

### done

Cursor, source and current session agree; actual waiting state determines the next step.

### stop

Stop at the pending item if current reading or an earlier gate remains incomplete.

### checks

Check the current source closure; ordinary resume needs no full doctor.

### step/context

On first preparation or a cold return use `read continuation <course>` once, reusing the same snapshot. Follow the lesson pickup rules in `docs/entry-teaching.md#cl-block-01` from the installation root to separate initial plan, current definition and displayed route. Check the active mode, stop, pending answer, permission and `learner_profile.custom_fields.r5i_preferences` (this turn, course, global, then package default). Refresh changed definition or preference evidence. With ⑤ enabled, use `compounding course <course> --full` only when relevant. Follow `r5i.thread_map` back to the original question and verify `recheck` as in `docs/entry-teaching.md#cl-block-02`. Deferred questions and trials stay inactive. Skip expansion during independent work, a pause or refusal of hints.

Use resume once on entry for the actual stop, teaching_floor (including top-pinned personal_taboos and core teacher rules) and contract; when continuing an opened unfinished lesson across sessions, follow continuation_orientation with a 2-3 sentence orientation naming completed blocks, current route position and any class-start retest trigger before asking a question (never cold-drop a bare question). Within one continuous session reuse known state and versions; expand only missing or changed evidence, without repeating recovery or routinely commissioning a workflow review for the next block. Check specific uncertainties when needed.

<!-- t2ag-pointers -->
<a id="step-context"></a>
[CL-ENTRY-03](../../gates-and-flows.md#cl-entry-03) · [CL-BLOCK-01](../../gates-and-flows.md#cl-block-01) · [CL-BLOCK-05](../../gates-and-flows.md#cl-block-05) · [CL-SOURCE-02](../../gates-and-flows.md#cl-source-02) · [g-resume](../../gates-and-flows.md#g-resume)

### step/source

A cold conversation must actually read the current Scope and record its current-session scan, viewing whole layout-critical pages. Whenever `verified_text` coexists with a full-page scanned PNG, compare both before splitting blocks: record separate `text` and `image` observations (section heading, theorem order, and example markers) alongside current source/text/PNG hashes, and run `source-edition-check RECEIPT` before drafting (new `preparation.create` enforces the same `edition_check`); never split blocks from plain text alone. Reuse unchanged consumed sources within a continuous session, and do not restart a session merely to add a same-Scope block.

<!-- t2ag-pointers -->
<a id="step-source"></a>
[CL-SOURCE-01](../../gates-and-flows.md#cl-source-01) · [CL-SOURCE-02](../../gates-and-flows.md#cl-source-02) · [CL-GUIDE-03](../../gates-and-flows.md#cl-guide-03) · [g-source](../../gates-and-flows.md#g-source)

### step/prepare

Use `read preparation-dependencies ACTIVITY` for missing adopted blocks, coverage or versions. Update from committed receipts. Use `read page-revision-draft FILE` for corrections. Group separate page checks in a single object containing only a `receipts` array for `source-edition-check`. Compare the page list with the intended Scope. `all_checked` concerns the submitted pages only. Check the reading mode of pages without a paired comparison. After checking editions, independent questions and criteria can be drafted in parallel.

For an existing Scope with no active session, use `read preparation-draft FILE`. During class use `lesson.prepare_next` for the same Scope or the regular authorized transition for a changed Scope. Never close a session just to use a draft. Prefer an exact quote and locator to guessed offsets. The lead teacher checks the original, question, criterion and authorization before submitting only the reviewed `batch` with `act --batch`. Current reading, permission and full closing review remain separate.

When a teacher inference changes a question, criterion or hint during preparation, follow the teacher judgment procedure in `skill methods` against the originals. For an important judgment needing an already permitted independent comparison, reuse the existing read-only division of work. A reader who has seen neither the old answer nor the lead's finding reads only necessary originals independently. The lead checks each difference, accepts valid counterexamples, rejects unsupported revisions and submits once. If no independent reader is available, self-check and state the limit. Reuse verified evidence. Ordinary continuation adds no team, full-course scan or confirmation.

First handle the actual waiting interaction and align block granularity with pacing_reference. Use block.supplement.record only for concise current-block clarifications, never to dump complete multi-step proofs or missing textbook examples (split when SUPPLEMENT_TOO_LONG_SPLIT_RECOMMENDED applies); use lesson.prepare_next for a genuinely new block in the same Scope, saving its complete body, criterion and successor map/preparation while retaining the session, scan and cursor. Resolve any unused ticket on its actual terms; preparation grants no permission and closes no learning gate. Read an action example once when needed and fill a JSON request, without a temporary execution script.

<!-- t2ag-pointers -->
<a id="step-prepare"></a>
[CL-GUIDE-03](../../gates-and-flows.md#cl-guide-03) · [CL-GUIDE-05](../../gates-and-flows.md#cl-guide-05) · [CL-GUIDE-06](../../gates-and-flows.md#cl-guide-06) · [CL-GUIDE-08](../../gates-and-flows.md#cl-guide-08) · [CL-DELIVERY-02](../../gates-and-flows.md#cl-delivery-02) · [CL-BLOCK-04](../../gates-and-flows.md#cl-block-04) · [g-source](../../gates-and-flows.md#g-source) · [g-block-permission](../../gates-and-flows.md#g-block-permission) · [g-page-turn](../../gates-and-flows.md#g-page-turn)

### step/resume

Follow the route and review rules in `docs/entry-teaching.md#cl-block-02` from the installation root. Include `skeleton` in `session.opening` only after showing the opening or an actual change. Recall, comparison and suggestions alone make no write. When enabled, check relevant evidence before class, review at closing and compare sources after class in this operation. Skip extra classroom steps, hints during independent work and preference writes for temporary pauses. Corrections remain accessible when off.

Follow `docs/entry-teaching.md#teacher-registration` from entry. Check effective consent first. One course grant can include both hosts. The main teacher registers begin, sync on each student turn, break before switching, and begin again even in the same session. Register close before preparation, review for corrections, then finish only after a formal receipt. Leave gaps on uncertainty and keep teaching. No learner should have to locate a window or run a command.

On a normal closing request, follow `docs/entry-teaching.md#cl-close-01`. Use `close-prepare <activity>` or its temporary reader from the outset for a pause. Read all pages of authorized dialogue and formal originals including unassigned records and corrections. Trace the learner’s attempts, pauses and returns apart from quoted material. Restore the prompts, examples and hints visible at the time. Check both the earlier question and the turn being answered. Distinguish what the learner repeated, added after help or later used independently. Delayed repetition or changed notation alone cannot establish transfer. Keep a provisional finding and its sources.

With ② enabled, use `r5i.reconsider.cross` to locate passages for rechecking returns against prior hints, words against actions and qualifiers against supporting conditions. Ask what would still need discussion if one step were removed. Check what the lesson already answered before comparing a prior judgment or other drafts. Leave missing comparisons open. Always verify actual help and formal corrections. Check the full first draft against the originals in both directions. Keep private material local. Stop when a narrower request has enough evidence. Retain the learner’s actual closing decision and receipt.

When reusing an old judgment or explaining a correction, follow `skill methods` to check premises, counterexamples and reconstruction. Recover omitted sources by their old version and index. Pointed correction does not enumerate downstream items or widen access. For an important formal-review decision needing an already permitted independent comparison, reuse the read-only division above and let the lead adjudicate. Formal corrections remain with all six practices off. Separate whole-problem results, targets, help and counts while preserving independently supported parts.

Resolve pending cloud anchors against current sources while retaining their gates. In `log_first` handout-guided delivery, follow `chat_delivery_floor`: once an issued ticket authorizes the new body, run `classroom-reply FILE` with `ticket_id`, one signpost, and one question to safely stage the body into `teaching_log.md` and generate the three-line pointer card with its real reading link (on a page turn, announce page/tree/previous coverage first and pass those exact facts in `page_turn`). Never paste handout prose into chat; worked-example first blocks show only the problem statement and wait, and long proofs advance one branch at a time. Keep `lesson-stage` for other handout modes and spent-ticket historical receipt recovery. Have the host show the reading link before `block.present`, then refresh the handout with `lesson-export` while keeping answers, judgments, and progress in `learning_record.md`. Staging neither consumes the ticket nor records presentation; never hand-append the log. When the learner says "wait, let me think", pause immediately (`classroom-reply` also returns a quiet one-line acknowledgment for pause requests or recognized phrases before touching the instance, to be sent by the host): zero derivation, zero hints, zero follow-up prompts, and zero batch-padding writes. Substantive Q&A clarifications may pass `sync_to_handout` on `question.answer` to render into `teaching_log.md` and return the line anchor; stepwise Q&A prepares the core body, frozen criterion, and ticket ahead of answers without staging or pasting the body, recording `present` and `assess` only once dialogue covers the core; export extensions as supplements, and use `activity.save` for an interruption.

<!-- t2ag-pointers -->
<a id="step-resume"></a>
[CL-DELIVERY-01](../../gates-and-flows.md#cl-delivery-01) · [CL-BLOCK-06](../../gates-and-flows.md#cl-block-06) · [CL-GUIDE-07](../../gates-and-flows.md#cl-guide-07) · [CL-GUIDE-08](../../gates-and-flows.md#cl-guide-08) · [CL-GUIDE-09](../../gates-and-flows.md#cl-guide-09) · [g-opening](../../gates-and-flows.md#g-opening) · [g-block-permission](../../gates-and-flows.md#g-block-permission) · [g-presentation](../../gates-and-flows.md#g-presentation) · [g-page-turn](../../gates-and-flows.md#g-page-turn)

### failure/0

Obtain current source evidence; summaries and historical hashes do not replace reading.

### failure/1

Retain the conflict and original body; resolve the cursor instead of guessing progress.

### failure/2

Check the existing ticket's actual purpose without repurposing it or inventing a rejection; same-Scope preparation does not replace permission.

### failure/3

Preserve old manual logs and existing content; reconcile manual-edit conflicts before refreshing, without blindly overwriting or advancing a teaching gate.

### failure/4

A prepared file is not a delivered explanation. Retain the unused ticket, resolve the actual delivery failure and do not record block.present prematurely.
