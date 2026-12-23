---
{"name":"practice-hint","id":"builtin/practice-hint","protection":"core","protection_reason":{"zh":"保护原题、提交前判据、分级帮助和独立作答证据。","en":"Protect source problems, advance criteria, scoped help and independent-answer evidence."},"title":{"zh":"练习与提示","en":"Practice and hints"},"entry":"entry.teach","lane":"teach","workflow":true,"steps":[{"id":"criterion","actions":["exercise.configure","problem.add","criterion.create"],"commands":[],"clauses":["CL-BLOCK-04"],"gates":["g-criterion"]},{"id":"help","actions":["hint.authorize","hint.record"],"commands":[],"clauses":["CL-BLOCK-04","CL-PRACTICE-01"],"gates":["g-help"]},{"id":"review","actions":["attempt.submit","review.record","mistake.record"],"commands":[],"clauses":["CL-PRACTICE-01"],"gates":["g-exercise-evidence"]}],"on_failure":[{"when":"source_or_criterion_missing","return_to":"criterion"},{"when":"help_scope_mismatch","return_to":"help"}]}
---

# Practice and hints

## zh

### start

已进入练习；题目、来源和当前会话可用。

### done

原答、判断和帮助记录可追溯；没有把受助正确当独立掌握。

### stop

当次反馈完成就停；加练、下一题与考试另按实际意图进入。

### checks

只核本题和援助证据；不开全库检查。

### step/criterion

按教材原题序建题并在作答前冻结判据；多小问题目鼓励在 `criterion.create` 同步冻结自然 `criterion.subparts`，以便按小问给出细粒度分项反馈（保留整题总分与历史成绩）。学生请求的加练单独记。

### step/help

先回应实际问题；方向/资料/完整解答按请求等级一次授权并记帮助，不能偷偷升级。物理等非实验学科的日常题可用轻量量纲、极限情形或双路径快检自核；遇到主碑或反直觉卡点时，必须走「先盲猜落字（保留学生原话）→ Python 守恒/不变量校验 → `lab-export` 导出双栏离线 `.html` 图谱」，绝不允许未盲猜先出仿真图。

先保住学生想亲自完成的那一步。说等就等；沉默、绕路或重复算式不证明卡住。比较最近可见尝试是否多了区别、排除了可能或说清了疑问；不知道意图就保留未知，不设固定次数或时限。只有原约允许且有可靠迹象和具体代价时才考虑介入，合看此前提示与这次话语的作用。有可比独立表现时，下次少一句可选提醒，不撤掉约好的核对。临时求助只改这一步，长期约定和额外历史查阅仍按原边界。

### step/review

保留原答后按冻结判据评分（已冻结 `criterion.subparts` 时逐小问给出分项 verdict、分数与依据）；帮助与污染随结果保留，有效错误才入错题。

### failure/0

先补来源或判据，不给历史作答补造先验标准。

### failure/1

回到实际请求的帮助范围，不扩大授权。

## en

### start

An exercise is active, with available problems, sources and current session.

### done

Answer, judgment and help are traceable; assisted correctness is not independent mastery.

### stop

Stop after this feedback; extra practice, the next question and exams follow actual intent.

### checks

Check this problem and help evidence, not the entire bank.

### step/criterion

Keep source question order and freeze criteria before answers; for multi-part problems, freeze natural `criterion.subparts` at `criterion.create` so grading provides granular per-subpart feedback while preserving whole-problem and historical scores. Record requested supplements separately.

<!-- t2ag-pointers -->
<a id="step-criterion"></a>
[CL-BLOCK-04](../../gates-and-flows.md#cl-block-04) · [g-criterion](../../gates-and-flows.md#g-criterion)

### step/help

Answer the actual question; authorize direction/reference/solution once at the requested level and record help without upgrading it. For routine problems in physics or other non-experimental sciences, use lightweight dimensional, limiting-case, or dual-path checks; for keystones or counter-intuitive bottlenecks, follow "written blind prediction first -> Python conservation/invariant check -> `lab-export` dual-pane offline `.html`", and never generate lab HTML before a recorded student prediction.

Preserve the step the learner intends to do. Wait when asked. Silence, a detour or repeated calculations do not prove a block. Compare visible attempts for a new distinction, excluded possibility or clearer question; retain unknown intent, without fixed retry counts or deadlines. Intervene only under the agreement, with reliable evidence and a concrete cost, considering prior help together with the proposed words. Comparable independent evidence can justify one fewer optional reminder next time, while keeping promised checks. A temporary request changes only that step; standing decisions and additional history retain their limits.

<!-- t2ag-pointers -->
<a id="step-help"></a>
[CL-BLOCK-04](../../gates-and-flows.md#cl-block-04) · [CL-PRACTICE-01](../../gates-and-flows.md#cl-practice-01) · [g-help](../../gates-and-flows.md#g-help)

### step/review

Preserve the answer, review against its frozen criterion (recording per-subpart verdicts, scores, and rationales when `criterion.subparts` is frozen), retain help/pollution and record only eligible mistake evidence.

<!-- t2ag-pointers -->
<a id="step-review"></a>
[CL-PRACTICE-01](../../gates-and-flows.md#cl-practice-01) · [g-exercise-evidence](../../gates-and-flows.md#g-exercise-evidence)

### failure/0

Supply source or criterion first; do not invent a prior rubric for historical answers.

### failure/1

Return to the requested help scope without expanding authorization.
