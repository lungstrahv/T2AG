---
{"name":"governance-history","id":"builtin/governance-history","protection":"meta","protection_reason":{"zh":"管理实例内规则、问题与历史的生命周期；产品决定与发行证据在开发侧。","en":"Govern the lifecycle of in-instance rules, issues and history; product decisions and release evidence are development-side."},"title":{"zh":"规则与历史","en":"Rules and history"},"entry":"entry.maintain","lane":"maintain","workflow":false,"steps":[{"id":"classify","actions":["gov.issue.open","gov.issue.recur","gov.history.record"],"commands":[],"clauses":["CL-GOV-02","CL-GOV-03","CL-GUIDE-10"],"gates":[]},{"id":"rule","actions":["gov.rule.register","gov.rule.use","gov.rule.migrate","gov.issue.resolve"],"commands":[],"clauses":["CL-GOV-02"],"gates":[]},{"id":"verify","actions":[],"commands":["doctor --changed"],"clauses":["CL-GOV-01","CL-GOV-03"],"gates":[]},{"id":"complete","actions":["gov.maintenance.complete"],"commands":["maintenance-complete"],"clauses":["CL-GOV-01"],"gates":[]}],"on_failure":[{"when":"same_root_cause_recurs","return_to":"rule"},{"when":"evidence_stale_or_incomplete","return_to":"verify"}]}
---

# Rules and history

## zh

### start

复发故障需沉淀规则，已有维护产物需收尾，或用户要求保存回看记录。架构决定、演进讨论、验证运行与发行记录属于产品治理，在开发侧 development/governance/ 以文书保存。

### done

有规范去处、真实消费与验证证据；剩余待决清楚。

### stop

相关检查通过即停；当前权限照常有效。发行在开发侧（development/governance/releases/），不在学生实例里登记。

### checks

沿用现有 gov 验证；不复制一套更弱的写接口。

### step/classify

故障归 issue；已完成改动归 changelog；用户要求的回看走 journal。观察/决定（EV、ADR）写入开发侧 development/governance/，不写学生实例。历史参考不是当前指令。

### step/rule

有真实重复触发再沉淀规范/流程，指明 owner/consumer/执行边界。两次软补丁复发须程序落点；check/tool 落点给开发侧负例测试引用 negative_test_ref（实例只核格式）。现役 rule 的保护、负例、使用和语义迁移只走 gov。

### step/verify

只跑相关检查（doctor --changed）；验证运行、复审结论与处置记在开发侧 development/governance/。未观测使用不是冷门，不自动归档规则。

### step/complete

每项有实际产物的维护收尾一次：用稳定ID记录实际日期、改动、原因、验证摘要及问题/工单链接，有版本则附上。仅对已有当前证据且明确选择的问题附 resolutions；其余保持未结。补记保留实际发生日期，登记时间自动保存；正常改进可无问题编号，不逐轮填表。

## en

### start

A recurring failure needs a reusable rule, completed maintenance needs its record, or the user asks to keep a reflection. Architecture decisions, evolution discussions, validation runs and release records are product governance, kept as documents under development/governance/.

### done

The rule has a canonical home, real consumers and evidence, with open decisions explicit.

### stop

Stop after relevant checks; existing authorization still applies. Releases are development-side (development/governance/releases/), not recorded in the learner instance.

### checks

Reuse existing gov checks; do not create a weaker write path.

### step/classify

Route faults to issues, completed changes to changelog and requested reflection to journal. Observations and decisions (EV, ADR) go to development/governance/, not to the learner instance. Historical references are not current instructions.

<!-- t2ag-pointers -->
<a id="step-classify"></a>
[CL-GOV-02](../../gates-and-flows.md#cl-gov-02) · [CL-GOV-03](../../gates-and-flows.md#cl-gov-03) · [CL-GUIDE-10](../../gates-and-flows.md#cl-guide-10)

### step/rule

Distill a genuinely recurring trigger with owner, consumer and enforcement boundary. Two soft-remedy recurrences need a program landing; a check/tool landing names its development-side negative test as negative_test_ref (the instance checks the format only). Keep rule protection, negative evidence, use and semantic migration in gov.

<!-- t2ag-pointers -->
<a id="step-rule"></a>
[CL-GOV-02](../../gates-and-flows.md#cl-gov-02)

### step/verify

Run relevant checks (doctor --changed); validation runs, review conclusions and dispositions are recorded under development/governance/. Unobserved use is not cold; never auto-archive rules.

<!-- t2ag-pointers -->
<a id="step-verify"></a>
[CL-GOV-01](../../gates-and-flows.md#cl-gov-01) · [CL-GOV-03](../../gates-and-flows.md#cl-gov-03)

### step/complete

Complete each maintenance item with actual outputs once: use a stable ID and record the actual date, change, reason, validation summary, issue and work-order links, plus a version when applicable. Include resolutions only for explicitly selected issues with current evidence. Backfills retain the occurrence date and automatically record the entry time. Improvements need no issue ID and conversations need no per-turn log.

<!-- t2ag-pointers -->
<a id="step-complete"></a>
[CL-GOV-01](../../gates-and-flows.md#cl-gov-01)
