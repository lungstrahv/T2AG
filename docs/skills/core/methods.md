---
{"name":"methods","id":"builtin/methods","protection":"core","protection_reason":{"zh":"保护学习方法的来源、适用范围、真实消费与后续校准。","en":"Protect learning-method provenance, scope, actual use and subsequent calibration."},"title":{"zh":"想法、方法与复利","en":"Thoughts, methods and reuse"},"entry":"entry.teach","lane":"teach","workflow":false,"steps":[{"id":"discover","actions":[],"commands":["resume","read","compounding","inspect"],"clauses":["CL-METHOD-01","CL-EXT-01"],"gates":[]},{"id":"retain","actions":["thought.record","reflection.record","pattern.record","reflection.review"],"commands":[],"clauses":["CL-METHOD-01"],"gates":[]},{"id":"train","actions":["pattern.method.configure"],"commands":[],"clauses":["CL-METHOD-01"],"gates":[]},{"id":"use","actions":["keystone.record","keystone.confirm","method.consume"],"commands":[],"clauses":["CL-METHOD-01"],"gates":[]},{"id":"calibrate","actions":["method.feedback.record","pattern.observe","pattern.review","keystone.review"],"commands":[],"clauses":["CL-METHOD-01"],"gates":[]}],"on_failure":[{"when":"scope_or_evidence_missing","return_to":"retain"},{"when":"method_failed","return_to":"calibrate"}]}
---

# Thoughts, methods and reuse

## zh

### start

原话有跨活动意义，或当前任务可使用已有方法。

### done

来源、范围、实际使用和下一校准可回看。

### stop

只发现不写消费；无独立迁移证据就保持候选，不制造习惯结论。

### checks

范围、真实引用与方法状态；不替教师证明效果。

### step/discover

复用日常恢复给出的本课/本阅读与全局候选、待校准和复测线索；缺项才展开 compounding。按实际问题判断适用性，目录浏览不算使用。

### step/retain

原话、教师观察、反例和可检验预测分开；跨课方法显式 global，局部方法保持局部。

### step/train

达到重复问题/学生自述/迁移案例准入再写触发、旧路径、停止信号、最小替代动作、因果解释、训练与下一 probe；理解解释不等于习惯。

### step/use

实际改变本次教学或解题后，写 effect 和证据；Keystone 先展示公开逐步逻辑并消费已有真实确认，最多三项/课。

### step/calibrate

后续有新证据才关联原使用，记录支持、反驳或尚不确定及下一验证点，不逐轮填表。实际变式/帮助等级驱动观察；跨至少一天的不同无提示独立变式才能标 automatic。方法状态和心理模式判断分别评审；另会话审 Keystone。

## en

### start

An actual thought has reusable value, or an existing method applies now.

### done

Sources, scope, actual use and the next calibration are recoverable.

### stop

Discovery writes nothing; absent transfer evidence, keep the method a candidate.

### checks

Check scope, actual references and states; do not claim to prove teaching quality.

### step/discover

Reuse scoped method, calibration and retest cues from ordinary recovery; expand compounding only for missing details. Judge applicability to the task; browsing is not use.

<!-- t2ag-pointers -->
<a id="step-discover"></a>
[CL-METHOD-01](../../gates-and-flows.md#cl-method-01) · [CL-EXT-01](../../gates-and-flows.md#cl-ext-01)

### step/retain

Separate original words, teacher observations, counterevidence and testable predictions; explicitly scope cross-course methods as global.

<!-- t2ag-pointers -->
<a id="step-retain"></a>
[CL-METHOD-01](../../gates-and-flows.md#cl-method-01)

### step/train

Admit an actual repeated-problem, learner-report or transfer case; record trigger, old path, stop signal, replacement, explanation, training and next probe. Understanding is not automatic behavior.

<!-- t2ag-pointers -->
<a id="step-train"></a>
[CL-METHOD-01](../../gates-and-flows.md#cl-method-01)

### step/use

Record an effect only after actual application. A Keystone needs the learner's actual stepwise confirmation of its public logic, at most three per course.

<!-- t2ag-pointers -->
<a id="step-use"></a>
[CL-METHOD-01](../../gates-and-flows.md#cl-method-01)

### step/calibrate

When later evidence exists, link it to the actual use with a supported, contradicted or uncertain outcome and next probe; no per-turn form is required. Automatic still needs different unprompted independent variants at least a day apart. Review method and pattern separately; reexamine Keystone in another session.

<!-- t2ag-pointers -->
<a id="step-calibrate"></a>
[CL-METHOD-01](../../gates-and-flows.md#cl-method-01)
