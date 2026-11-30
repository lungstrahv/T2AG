---
{"name":"repair","id":"builtin/repair","protection":"meta","protection_reason":{"zh":"管理问题的复现、复发、修复验证与停止生命周期。","en":"Govern the lifecycle of problem reproduction, recurrence, verified repair and stopping."},"title":{"zh":"维护修复","en":"Maintenance repair"},"entry":"entry.maintain","lane":"maintain","workflow":true,"steps":[{"id":"reproduce","actions":["gov.issue.open","gov.issue.recur"],"commands":["context","inspect"],"clauses":["CL-GOV-03","CL-LOOP-04"],"gates":[]},{"id":"repair","actions":[],"commands":[],"clauses":["CL-GOV-03","CL-LOOP-04"],"gates":[]},{"id":"verify","actions":["gov.issue.resolve"],"commands":["doctor --changed"],"clauses":["CL-GOV-03","CL-LOOP-04"],"gates":[]},{"id":"complete","actions":["gov.maintenance.complete"],"commands":["maintenance-complete"],"clauses":["CL-GOV-03","CL-LOOP-04","CL-GOV-01"],"gates":[]}],"on_failure":[{"when":"new_evidence","return_to":"reproduce"},{"when":"same_failure_no_new_evidence","return_to":"stop"}]}
---

# Maintenance repair

## zh

### start

已有具体故障或获授权的改动；不自动恢复教学。

### done

原问题已验证修复，或明确保留未决项及继续所需输入。

### stop

相关验证通过即结束；同一核心失败无新证据时停止扩大。

### checks

按改动选检查；全量检查只用于真实迁移、完整性调查或发行门。

### step/reproduce

读取相关状态，复现最小问题；已有根因用同一 issue 记复发。

### step/repair

优先修结构性错误，做范围内可回退的小改动；小的可恢复问题不扩成新机制。

### step/verify

重跑复现和受影响检查，记录真实结果；需要独立复审时交实际产物。验证运行与复审结论记在开发侧 development/governance/。

### step/complete

有实际维护产物后，用稳定维护ID完成一次收尾，保存日期、改动、原因、验证摘要及问题/工单链接。仅将有当前证据且明确选择结案的问题放入 resolutions，其余保持未结；同一维护重试沿用原ID，不逐轮登记。

### failure/0

携新证据回到复现，调整方法。

### failure/1

停止重复和扩大改动，报告具体阻点；预算/权限边界照常生效。

## en

### start

A concrete fault or authorized change exists; do not automatically restore teaching.

### done

The original fault is verified fixed, or remaining uncertainty and required input are explicit.

### stop

End after relevant checks pass; stop expanding after repeated core failure without new evidence.

### checks

Select checks by change; full validation belongs to real migration, integrity investigation or release gates.

### step/reproduce

Read relevant state and reproduce the smallest failure; record recurrence against the same root-cause issue.

<!-- t2ag-pointers -->
<a id="step-reproduce"></a>
[CL-GOV-03](../../gates-and-flows.md#cl-gov-03) · [CL-LOOP-04](../../gates-and-flows.md#cl-loop-04)

### step/repair

Fix structural faults first with a small recoverable change; do not turn minor recoverable issues into new mechanisms.

<!-- t2ag-pointers -->
<a id="step-repair"></a>
[CL-GOV-03](../../gates-and-flows.md#cl-gov-03) · [CL-LOOP-04](../../gates-and-flows.md#cl-loop-04)

### step/verify

Rerun the reproduction and affected checks, retain actual results and hand over artifacts when independent review is required. Validation runs and review conclusions are recorded under development/governance/.

<!-- t2ag-pointers -->
<a id="step-verify"></a>
[CL-GOV-03](../../gates-and-flows.md#cl-gov-03) · [CL-LOOP-04](../../gates-and-flows.md#cl-loop-04)

### step/complete

After producing actual maintenance outputs, complete the item once with a stable ID, date, change, reason, validation summary and issue/work-order links. Include only explicitly selected, currently evidenced closures in resolutions; keep the rest open. Reuse the same ID on retry; no per-turn logging.

<!-- t2ag-pointers -->
<a id="step-complete"></a>
[CL-GOV-03](../../gates-and-flows.md#cl-gov-03) · [CL-LOOP-04](../../gates-and-flows.md#cl-loop-04) · [CL-GOV-01](../../gates-and-flows.md#cl-gov-01)

### failure/0

Return to reproduction with new evidence and adjust the approach.

### failure/1

Stop repeating or widening changes; report the concrete blocker and respect budget/authority limits.
