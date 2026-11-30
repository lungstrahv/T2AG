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

进入时resume一次读取真实停点、teaching_floor（含置顶personal_taboos与教师核心底线）及约定；跨会话续接已开课未完结课次时，按continuation_orientation先用2-3句交代上次停点、本节位置与课首抽查触发原因，绝不冷抛裸题。同一连续会话沿用已知状态和版本，只展开缺失或变化的证据，不为下一块重复恢复或常规再派流程审查。具体不确定性可做针对性核查。

### step/source

冷会话须实际重读当前 Scope 后记本次 `scan`，版式敏感页看整页图；当 `verified_text` 与原书整页 PNG 并存时，切块前先分别记下文本与版面的标题、例题编号和定理顺序（连同当前三项哈希写入回执），运行 `source-edition-check RECEIPT` 预检（新建 `preparation.create` 也会强制核验同一 `edition_check`），严禁仅凭纯文本切块漏题。连续会话复用已读且未变的来源；来源或 Scope 真变才走相应备课恢复，不因同 Scope 增补分块重开 session。

### step/prepare

先按waiting_for处理原互动，拆块粒度对标pacing_reference。当前块简短澄清用block.supplement.record，禁止借supplement倾倒完整多步长证明或补教材漏题（超长触发SUPPLEMENT_TOO_LONG_SPLIT_RECOMMENDED时应拆块）；真新增同Scope块用lesson.prepare_next，一次存完整正文、判据和后继map/prep，保留同session、scan和cursor。未消费票先按实际用途处理；此动作不发许可、不关确认门。需要时读一次action例子填JSON，不写临时执行脚本。

### step/resume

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

First handle the actual waiting interaction and align block granularity with pacing_reference. Use block.supplement.record only for concise current-block clarifications, never to dump complete multi-step proofs or missing textbook examples (split when SUPPLEMENT_TOO_LONG_SPLIT_RECOMMENDED applies); use lesson.prepare_next for a genuinely new block in the same Scope, saving its complete body, criterion and successor map/preparation while retaining the session, scan and cursor. Resolve any unused ticket on its actual terms; preparation grants no permission and closes no learning gate. Read an action example once when needed and fill a JSON request, without a temporary execution script.

<!-- t2ag-pointers -->
<a id="step-prepare"></a>
[CL-GUIDE-03](../../gates-and-flows.md#cl-guide-03) · [CL-GUIDE-05](../../gates-and-flows.md#cl-guide-05) · [CL-GUIDE-06](../../gates-and-flows.md#cl-guide-06) · [CL-GUIDE-08](../../gates-and-flows.md#cl-guide-08) · [CL-DELIVERY-02](../../gates-and-flows.md#cl-delivery-02) · [CL-BLOCK-04](../../gates-and-flows.md#cl-block-04) · [g-source](../../gates-and-flows.md#g-source) · [g-block-permission](../../gates-and-flows.md#g-block-permission) · [g-page-turn](../../gates-and-flows.md#g-page-turn)

### step/resume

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
