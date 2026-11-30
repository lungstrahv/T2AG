---
{"name":"exam","id":"builtin/exam","protection":"core","protection_reason":{"zh":"保护考试的日历触发、题库隔离、选题范围、官方评分点判卷与两层归因，不替学生开考。","en":"Protect calendar triggers, pool isolation, selection scope, official scoring-point grading and two-layer attribution; never open an exam for the learner."},"title":{"zh":"考试","en":"Examination"},"entry":"entry.teach","lane":"teach","workflow":true,"steps":[{"id":"calendar","actions":[],"commands":["resume"],"clauses":["CL-EXAM-01"],"gates":["g-exam"]},{"id":"bank","actions":["exam_bank.register","exam_bank.import","exam_bank.freeze","exam_bank.expose","criterion.create"],"commands":[],"clauses":["CL-EXAM-01"],"gates":["g-exam"]},{"id":"select","actions":["exam.select","exam.create"],"commands":[],"clauses":["CL-EXAM-01"],"gates":["g-exam"]},{"id":"sit","actions":["exam.reminder","exam.submit"],"commands":[],"clauses":["CL-EXAM-01"],"gates":["g-exam"]},{"id":"grade","actions":["exam.self_assess","exam.grade","exam.flag.confirm","exam.process.record"],"commands":[],"clauses":["CL-EXAM-01"],"gates":["g-exam"]},{"id":"settle","actions":["exam.recover_mistakes","exam.settle"],"commands":[],"clauses":["CL-EXAM-01"],"gates":["g-exam"]},{"id":"after","actions":["exam.review.complete","exam.reinforcement.configure","exam.reinforcement.record","course.retake.start"],"commands":[],"clauses":["CL-EXAM-01"],"gates":["g-exam"]}],"on_failure":[{"when":"calendar_pending","return_to":"calendar"},{"when":"bank_shortage","return_to":"bank"},{"when":"scope_reconciliation_failed","return_to":"stop"}]}
---

# Examination

## zh

### start

resume 的 exam_calendar 显示建库、小测或期末到期，或学生要求开考；组日历与考试参数已登记。

### done

场次、判定、流程与概念两层归因都有记录；下一步（复习单元、补考或销账）明确。

### stop

一场考试结算或明确顺延即停；补考另起一场。

### checks

只核本场相关的组、题库、选题与判卷；库存看 doctor 的 exam.bank_inventory。

### step/calendar

先读 exam_calendar：到期才在开课时说一次；锚或模式未设，在提示首次出现的那次开课说一次并问学生，不猜、不替学生设锚或开考。库存预警照实转告。

### step/bank

建库日只收合格真题源（年份、国家、排名、原语言或官方双语、官方解答），按种子分池；冻结在最后一个建库循环之后（progress 组在全部碑完成之后）。考核池题不进教学，确需引用先记曝光。

### step/select

按实际学习进度选题：有主干碑的组按已完成的碑取范围并对账，没有的按已确认 checkpoint；用公开种子，不挑题。开考前展示开场语与时限。

### step/sit

学生独立作答；提醒按提醒梯请求记账，不主动给思路。交卷保留原答与时间。

### step/grade

学生先按官方评分点自评，老师逐点核对；等价路径或与自评不同的点挂旗，与学生讨论后确认；期末另记过程分。

rules5 向量用于表达本次证据的帮助、过程和可靠性。未追问的理解证据留未知。实际评分仍用原考试判据和封账规则。


### step/settle

错题按知识点根因回收后结算；期末或补考未达线时记流程层原因（容量不足、循环破线、复习单元未执行、题库不足，附实际记录），或写明「流程层无原因」及理由；不收外因。

### step/after

未达线：按学生参数做复习单元（实际学习记录、学生感受、依赖诊断）后补考；补强按提醒账另起。最终未通过时由学生选择重修或以未完成结课。

### failure/0

日历或锚未设：问学生，不猜场次。

### failure/1

题不够：顺延到下个建库日或缩小测，不用非真题源救场。

### failure/2

碑序列对不上账：不得开卷，先在组里对账。

## en

### start

Recovery's exam_calendar shows a due bank build, quiz or final, or the learner asks for an exam; the group calendar and exam parameters are recorded.

### done

The sitting, its judgment and both layers of attribution are recorded; the next step (review unit, retake or settled) is explicit.

### stop

Stop once a sitting is settled or explicitly postponed; a retake is its own sitting.

### checks

Check this sitting's group, bank, selection and grading; inventory is doctor's exam.bank_inventory.

### step/calendar

Read exam_calendar first: mention a due step once at class start; when the anchor or mode is missing, say so once at the class where the notice first appears and ask the learner, never guess, set the anchor or open an exam for them. Pass on inventory warnings as they are.

<!-- t2ag-pointers -->
<a id="step-calendar"></a>
[CL-EXAM-01](../../gates-and-flows.md#cl-exam-01) · [g-exam](../../gates-and-flows.md#g-exam)

### step/bank

On a bank build date admit only eligible original papers (year, country, ranking, original or official bilingual language, official solutions) and split pools by seed; freeze after the last build cycle (progress: after every keystone). Assessment questions stay out of teaching; record any exposure first.

<!-- t2ag-pointers -->
<a id="step-bank"></a>
[CL-EXAM-01](../../gates-and-flows.md#cl-exam-01) · [g-exam](../../gates-and-flows.md#g-exam)

### step/select

Select by actual progress: groups with keystones take completed keystones and reconcile them, others confirmed checkpoints; use a public seed, never hand-pick. Show the opening line and time limit before starting.

<!-- t2ag-pointers -->
<a id="step-select"></a>
[CL-EXAM-01](../../gates-and-flows.md#cl-exam-01) · [g-exam](../../gates-and-flows.md#g-exam)

### step/sit

The learner works independently; reminders follow the ladder on request and are recorded, never volunteered. Submission keeps the original answers and time.

<!-- t2ag-pointers -->
<a id="step-sit"></a>
[CL-EXAM-01](../../gates-and-flows.md#cl-exam-01) · [g-exam](../../gates-and-flows.md#g-exam)

### step/grade

The learner maps their work to the official scoring points first; the teacher checks each point; equivalent paths or disagreements are flagged and confirmed with the learner; finals also record the process component.

Rules5 vectors record assistance, process and reliability for the actual evidence. Unasked understanding remains unknown. The exam's grading criteria and settlement still govern its grade.

<!-- t2ag-pointers -->
<a id="step-grade"></a>
[CL-EXAM-01](../../gates-and-flows.md#cl-exam-01) · [g-exam](../../gates-and-flows.md#g-exam)

### step/settle

Recover mistakes by knowledge-point root cause, then settle; below the line on a final or retake, record process causes (capacity shortfall, cycle break, review unit not done, bank shortfall, with actual records) or state none with a reason; outside causes are not recorded.

<!-- t2ag-pointers -->
<a id="step-settle"></a>
[CL-EXAM-01](../../gates-and-flows.md#cl-exam-01) · [g-exam](../../gates-and-flows.md#g-exam)

### step/after

Below the line: run the review units from the learner's parameter (actual learning records, the learner's feeling, dependency diagnosis) before the retake; reinforcement follows the reminder ledger. After a final failure the learner chooses a retake or closing incomplete.

<!-- t2ag-pointers -->
<a id="step-after"></a>
[CL-EXAM-01](../../gates-and-flows.md#cl-exam-01) · [g-exam](../../gates-and-flows.md#g-exam)

### failure/0

Calendar or anchor missing: ask the learner; do not guess a sitting.

### failure/1

Too few questions: postpone to the next bank build or shorten a quiz; never fill with non-exam sources.

### failure/2

Keystone sequence does not reconcile: do not open the paper; reconcile the group first.
