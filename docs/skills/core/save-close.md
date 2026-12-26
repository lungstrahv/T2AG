---
{"name":"save-close","id":"builtin/save-close","protection":"core","protection_reason":{"zh":"保护保存、暂离和正式闭合的区别及未完成事实。","en":"Protect the distinction between saving, leaving and formal closure, including unfinished facts."},"title":{"zh":"手动保存与收课","en":"Manual save and close"},"entry":"entry.teach","lane":"teach","workflow":true,"steps":[{"id":"save","actions":["activity.save"],"commands":["lookup","act"],"clauses":["CL-SAVE-01","CL-BATCH-01","CL-STREAM-03"],"gates":[]},{"id":"choose-end","actions":["session.close","activity.close.propose"],"commands":["close-prepare"],"clauses":["CL-CLOSE-01"],"gates":[]},{"id":"close","actions":["activity.close.confirm","activity.close.withdraw"],"commands":[],"clauses":["CL-CLOSE-01","CL-CLOSE-02"],"gates":["g-close"]}],"on_failure":[{"when":"result_unknown","return_to":"save"},{"when":"close_body_or_coverage_changed","return_to":"choose-end"}]}
---

# Manual save and close

## zh

### start

学生要保存、暂离，或结束当前学习活动。

### done

所请求的保存/暂离/结课已落盘；未完事项和真实停点保留。

### stop

只要求保存就到保存为止；关闭 session 不等于完成活动或课程。

### checks

常规保存不重读皮肤、不跑全量 doctor。

### step/save

保存尚未记录的课堂要点/待续正文；已提交事实直接确认。保存不移动停点或教学门。

### step/choose-end

仅暂离则关闭 session。确实收活动时按 `docs/entry-teaching.md#cl-close-01` 办理，先核授权和停项，有许可先登记 close。用 `close-prepare <activity>` 一次取覆盖、成绩、问题、顺延和时间依据，本次停项从首次读取就用临时参数。先沿学生自己的话找尝试和重提，再放回当时已见的提示，辨清谁先给出哪一步。保留初判与出处，②启用时再用 `r5i.reconsider.cross` 定位并回看原话。停用仍核实际帮助和正式更正。保存完整复盘，聊天只展示至多8行要点及完整内容入口，按实际证据填提议模板。版本冲突则重查。

影响结课决定的前提与更正理由按 `skill methods` 从原件重核，分开整题、目标步骤、帮助和计次，旧小计不能还原当时具体漏项。重要判断需要且已获准对读时，复用结课只读分工，未见旧答与初判的复核者独立读必要原件。主教师逐项回证，采纳有效反例，也退回无据改判，最后单点提交。无人可独立复核就自核留限，不加日常确认或自动联系。缺旧依据按原版本和下标找回，补列或精确撤用前停用受影响判断。六项停用仍处理正式更正，不自动改分、计次或安排新复测。

课堂回顾、阶段回顾和本人发展回顾按各自范围进行，不每课增加个人分析。逐项目标区分作品质量、独立选择、教法效果和正式成绩；同一作品能回答的可选内测不重复，尚缺的表现留缺口，正式考试、复测和结课门照原约。共用投入只计一次；已记时长与未知/缺报分别说，不从预算、聊天间隔或示例一小时补实际用时。停掉所有课程不结束本人的独立追问或决定；停用、撤权、彻删另按本人入口办理。

### step/close

用已针对当前结课正文的清楚决定确认一次；完成或未完成如实记，不替学生补同意。

### failure/0

查原请求，再原样重试；不要把未知说成已保存。

### failure/1

回到当前正文和覆盖对账；未完成可保留，不强行判完成。

## en

### start

The learner asks to save, leave the session or close the current activity.

### done

The requested save/break/close is persisted; unfinished work and the real cursor remain.

### stop

A save-only request ends at saving; session close does not complete an activity or course.

### checks

An ordinary save needs no skin reload or full doctor.

### step/save

Save unrecorded notes/pending text; acknowledge already committed facts. Saving changes neither cursor nor teaching gates.

<!-- t2ag-pointers -->
<a id="step-save"></a>
[CL-SAVE-01](../../gates-and-flows.md#cl-save-01)

### step/choose-end

For a break, close the session. For activity closure follow `docs/entry-teaching.md#cl-close-01`. Check permission and pauses first. Register close when authorized. Take one `close-prepare <activity>` snapshot of coverage, grades, questions, deferred work and time. For a pause, use the temporary reader from the outset. Trace the learner’s attempts and returns, restore prior hints and identify who supplied each step. Keep the provisional finding and sources before using `r5i.reconsider.cross` under ② to locate passages. Always check actual help and formal corrections against the originals. Save the full review, show at most eight lines of key points with access to the full content, fill the proposal template from actual evidence, and prepare again on a version conflict.

Recheck premises and correction reasons affecting closure against the originals as in `skill methods`. Separate whole-problem results, target steps, help and counts. An old subtotal cannot identify exactly which items were missed. For an important judgment needing an already permitted comparison, reuse closing's read-only division. A reader who has seen neither the old answer nor the provisional finding reads necessary originals independently. The lead checks each difference, accepts valid counterexamples, rejects unsupported revisions and submits once. Without such a reader, self-check and state the limit. Add no routine confirmation or automatic contact. Recover missing grounds by their old version and index, withholding affected judgments until restoration or precise withdrawal. Formal corrections remain with all six practices off and do not automatically change grades, counts or retest plans.

<!-- t2ag-pointers -->
<a id="step-choose-end"></a>
[CL-CLOSE-01](../../gates-and-flows.md#cl-close-01)

### step/close

Consume one clear decision bound to the current closing body; record completed or incomplete honestly without inventing consent.

Keep classroom, stage and learner-requested personal reviews within their own scope. Check work quality, independent choice, teaching effect and formal grades separately. Ordinary work can replace a redundant optional internal test when it answers the same question; keep missing evidence unknown and retain formal exam, retest and closing requirements. Count shared time once and report known time separately from unknown or missing reports. Budgets, chat gaps and a hypothetical hour are not actual study time. Pausing every course does not end personal inquiries or decisions; stopping use, revoking sharing and erasure follow the owner entry.

<!-- t2ag-pointers -->
<a id="step-close"></a>
[CL-CLOSE-01](../../gates-and-flows.md#cl-close-01) · [CL-CLOSE-02](../../gates-and-flows.md#cl-close-02) · [g-close](../../gates-and-flows.md#g-close)

### failure/0

Look up the original request before an identical retry; unknown is not saved.

### failure/1

Return to the current body and coverage; preserve incomplete work rather than forcing completion.
