---
{"name":"feedback-save","id":"builtin/feedback-save","protection":"core","protection_reason":{"zh":"保护原答、冻结判据、实际判断与保存，不把答对变成继续许可。","en":"Protect original answers, frozen criteria, actual judgments and saving without turning correctness into permission."},"title":{"zh":"理解反馈与保存","en":"Understanding feedback and save"},"entry":"entry.teach","lane":"teach","workflow":true,"steps":[{"id":"judge","actions":[],"commands":["classroom-reply"],"clauses":["CL-BLOCK-03","CL-SAVE-02","CL-LOOP-02","CL-GUIDE-11","CL-EPISODE-01","CL-SUBPART-01"],"gates":["g-criterion","g-block-confirmation"]},{"id":"persist","actions":["comprehension.assess","comprehension.submit","comprehension.record"],"commands":[],"clauses":["CL-SAVE-01","CL-SAVE-02"],"gates":[]},{"id":"waiting","actions":["feeling.record","question.open"],"commands":[],"clauses":["CL-BLOCK-02","CL-LOOP-02"],"gates":["g-block-confirmation"]}],"on_failure":[{"when":"result_unknown","return_to":"persist"},{"when":"criterion_or_cursor_changed","return_to":"judge"}]}
---

# Understanding feedback and save

## zh

### start

学生刚回答当前小节，已有冻结判据。

### done

判断与保存状态清楚，原答和当前等待项可恢复。

### stop

反馈和保存结果交代清楚即结束；等待学生实际回应。

### checks

依赖版本和事务检查已在动作内；每题不跑全量检查。

### step/judge

若学生表示先想一想，可用 `classroom-reply` 的 `pause` 请求直接生成一句简短应答并安静等待，不判题也不写盘；收到真实作答后则对照冻结判据直接反馈，证据清楚时不因后台保存延迟把答对说成待判断。

### step/persist

一次 assess 保存原答、判据、教师判断和停点；异步评分才分 submit/record。

### step/waiting

自然反馈并处理实际等待项；不逐步播报 saving/saved。失败或结果未知时如实说明；感受与疑问照实处理，正确不等于许可下一段。

### failure/0

lookup 原 request_id，再决定原样重试；不新造一次确认。

### failure/1

重读相关对象，保留原答，重新核对适用判断。

## en

### start

The learner answered the current block and its criterion is frozen.

### done

Judgment and persistence are clear; the original answer and waiting state are recoverable.

### stop

End once feedback and save status are clear; wait for the learner's actual response.

### checks

The action checks dependencies and persistence; no full check per answer.

### step/judge

When the learner asks for time to think, use a `classroom-reply` `pause` request to return one brief acknowledgment and wait quietly without judging or writing to disk; otherwise judge the actual answer promptly against the frozen criterion—saving delay never turns a clear judgment into "pending."

<!-- t2ag-pointers -->
<a id="step-judge"></a>
[CL-BLOCK-03](../../gates-and-flows.md#cl-block-03) · [CL-SAVE-02](../../gates-and-flows.md#cl-save-02) · [CL-LOOP-02](../../gates-and-flows.md#cl-loop-02) · [CL-GUIDE-11](../../gates-and-flows.md#cl-guide-11) · [g-criterion](../../gates-and-flows.md#g-criterion) · [g-block-confirmation](../../gates-and-flows.md#g-block-confirmation)

### step/persist

Use one assess to save answer, criterion, judgment and cursor; split submit/record only for asynchronous review.

<!-- t2ag-pointers -->
<a id="step-persist"></a>
[CL-SAVE-01](../../gates-and-flows.md#cl-save-01) · [CL-SAVE-02](../../gates-and-flows.md#cl-save-02)

### step/waiting

Give natural feedback and handle the actual waiting item without routine saving/saved announcements. Disclose failed or unknown persistence. Handle feelings/questions without treating correctness as next-block permission.

<!-- t2ag-pointers -->
<a id="step-waiting"></a>
[CL-BLOCK-02](../../gates-and-flows.md#cl-block-02) · [CL-LOOP-02](../../gates-and-flows.md#cl-loop-02) · [g-block-confirmation](../../gates-and-flows.md#g-block-confirmation)

### failure/0

Look up the original request_id, then retry identically if needed; do not invent a second confirmation.

### failure/1

Reread the relevant objects, retain the answer and reconcile the applicable judgment.
