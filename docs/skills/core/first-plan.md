---
{"name":"first-plan","id":"builtin/first-plan","protection":"core","protection_reason":{"zh":"保护完整学习方案、未知事实与真实确认的开课边界。","en":"Protect complete learning proposals, unknown facts and actual acceptance before opening a course."},"title":{"zh":"首次学习方案","en":"First learning plan"},"entry":"entry.teach","lane":"teach","workflow":true,"steps":[{"id":"conditions","actions":["planning.conditions.record"],"commands":[],"clauses":["CL-ENTRY-06"],"gates":[]},{"id":"proposal","actions":["planning.propose","planning.revise","planning.present"],"commands":[],"clauses":["CL-ENTRY-06"],"gates":[]},{"id":"decision","actions":["planning.confirm","planning.reject"],"commands":[],"clauses":["CL-ENTRY-06"],"gates":[]},{"id":"class-start-check","actions":["retest.policy.set"],"commands":[],"clauses":["CL-ENTRY-06","CL-RETEST-01"],"gates":["g-retest-entry"]}],"on_failure":[{"when":"plan_changed","return_to":"proposal"},{"when":"result_unknown","return_to":"decision"}]}
---

# First learning plan

## zh

### start

尚无已确认方案，或学生明确要重做方案。

### done

完整方案与原决定已保存，课程引用和状态可读。

### stop

确认成功即结束方案回路；未确认就停在方案，不擅自开课。

### checks

核当前方案及引用即可；不为制订方案跑全量检查。

### step/conditions

先办眼前的事。可直接读书、提问、改稿或从 `personal` 接回本人决定，不必先访谈、建课或分享。首次规划信号不等于从未见过。确需正式方案时沿用已知语言和目标；只收学生愿意提供的条件，未知留空。合适停顿时可推荐有限协作，允许分别学习、深度协作、只选一部分或跳过；按 `entry-external.md` 的本人入口逐项落实范围，未选不新增共享。不得索要整周日历。

### step/proposal

展示完整可改方案及假设；有修改就更新并展示当前版。

### step/decision

用针对当前方案的清楚决定确认一次；学生明确不要这份方案时记录否决（planning.reject），之后另提新方案。已有决定不再问。按真实结果说明课程状态。

### step/class-start-check

方案确认后，若学生尚未选过且方案含 Mastery 课，问开课时要不要每次先抽查错题（每次开课／只在到期时提醒），按其回答用 retest.policy.set 记下；不替学生选。

### failure/0

回到当前方案，不把旧同意套给新内容。

### failure/1

先 lookup 原请求；必要时原样重试。

## en

### start

No confirmed plan, or the learner asks to revise it.

### done

The complete plan and original decision are saved; course references and states are readable.

### stop

End after confirmation; otherwise leave the proposal pending, without starting teaching.

### checks

Check this plan and its references, not the entire instance.

### step/conditions

Handle the present task first. Reading, questions, a draft or `personal` need no interview, course or sharing. A first-plan signal does not mean you have never met. When a formal plan is needed, reuse the known language and goal; collect optional conditions without guessing. At a suitable pause recommend limited collaboration, allowing separate, deep, partial or skipped choices. Apply item-specific terms through personal continuity in `entry-external.md`; no choice adds no sharing. Do not demand a weekly calendar.

<!-- t2ag-pointers -->
<a id="step-conditions"></a>
[CL-ENTRY-06](../../gates-and-flows.md#cl-entry-06)

### step/proposal

Present the complete editable plan and assumptions; revise and show the current version.

<!-- t2ag-pointers -->
<a id="step-proposal"></a>
[CL-ENTRY-06](../../gates-and-flows.md#cl-entry-06)

### step/decision

Consume the clear decision on this plan once; when the learner declines it, record the rejection (planning.reject) and propose a new plan later. Do not ask again. Report the resulting course state.

<!-- t2ag-pointers -->
<a id="step-decision"></a>
[CL-ENTRY-06](../../gates-and-flows.md#cl-entry-06)

### step/class-start-check

After confirmation, if the learner has not chosen yet and the plan has a Mastery course, ask whether each class should start with the mistake check (every class or only when due) and record the answer with retest.policy.set; never choose for the learner.

<!-- t2ag-pointers -->
<a id="step-class-start-check"></a>
[CL-ENTRY-06](../../gates-and-flows.md#cl-entry-06) · [CL-RETEST-01](../../gates-and-flows.md#cl-retest-01) · [g-retest-entry](../../gates-and-flows.md#g-retest-entry)

### failure/0

Return to the current plan; old consent does not cover changed content.

### failure/1

Look up the original request before an identical retry.
