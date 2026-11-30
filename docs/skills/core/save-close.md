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

仅暂离则关闭 session；确实收活动时先 close-prepare <activity> 一次取覆盖、成绩、问题、顺延和时间依据，保存完整复盘，聊天只展示至多8行要点及完整内容入口，按实际证据填提议模板。版本冲突则重查。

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

For a break, close the session. For activity closure, first use close-prepare <activity> for one snapshot of coverage, grades, questions, deferred work and time. Save the full review, show at most eight lines of key points with access to the full content, fill the proposal template from actual evidence, and prepare again on a version conflict.

<!-- t2ag-pointers -->
<a id="step-choose-end"></a>
[CL-CLOSE-01](../../gates-and-flows.md#cl-close-01)

### step/close

Consume one clear decision bound to the current closing body; record completed or incomplete honestly without inventing consent.

<!-- t2ag-pointers -->
<a id="step-close"></a>
[CL-CLOSE-01](../../gates-and-flows.md#cl-close-01) · [CL-CLOSE-02](../../gates-and-flows.md#cl-close-02) · [g-close](../../gates-and-flows.md#g-close)

### failure/0

Look up the original request before an identical retry; unknown is not saved.

### failure/1

Return to the current body and coverage; preserve incomplete work rather than forcing completion.
