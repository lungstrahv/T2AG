---
{"name":"project-verify","id":"builtin/project-verify","protection":"core","protection_reason":{"zh":"保护事前项目验法、逐步验收和不得伪造通过的完成边界。","en":"Protect advance project standards, stepwise verification and evidence-based completion."},"title":{"zh":"Project 里程碑验法","en":"Project milestone verification"},"entry":"entry.teach","lane":"teach","workflow":false,"steps":[{"id":"plan","actions":["project.verification.plan"],"commands":[],"clauses":[],"gates":[]},{"id":"start","actions":["project.verification.start"],"commands":[],"clauses":[],"gates":[]},{"id":"A","actions":[],"commands":[],"clauses":[],"gates":[]},{"id":"B","actions":[],"commands":[],"clauses":[],"gates":[]},{"id":"BK","actions":[],"commands":[],"clauses":[],"gates":[]},{"id":"record","actions":["milestone.record","project.verification.scope","completion.record"],"commands":[],"clauses":[],"gates":[]}],"on_failure":[{"when":"plan_missing_or_changed","return_to":"plan"},{"when":"failed_or_environment_unknown","return_to":"record"}]}
---

# Project milestone verification

## zh

### start

真正 Project 课程的未启动里程碑；Mastery 的 project 学法仍走理解证据。

### done

事前验法与实际逐步验收相连，失败也留痕。

### stop

未通过不得完成；不能事后补造先验标准，不运行外部执行器。

### checks

仅所选模式：A五步，B/B-K三步；真实语义由证据与教师判断。

### step/plan

开始前冻结 A/B/B-K、可判定标准、核心/非核心、外部真相源、独立性测量与失败梯；只改未启动节点，保留原因。

### step/start

绑定当前 plan_sha256 记录开始事实；已有授权不再加确认。现有环境先做最小检查，净室/下载按真实需要和授权另办。

### step/A

A：现有解释器可复现检查→逐条客观验收→学生自写函数口试→同技术栈可行盲改→留档。记录卡壳与提示梯；老师代示范不能把盲改判过。

### step/B

B：事前 tag/分段/题量/AC率/首杀率；提交证据对账→现场同段新题独立验证→留档。看解答算解锁，三天后同类变式；失败先降段清障，不跨模式折算。

### step/BK

B-K：私榜或固定种子 CV、提交预算/允许解锁数/首杀率；公榜仅过程信号。看 kernel 或 AI 代写记解锁；三天后换数据集/特征组独立复现，保留提交次数/增幅。

### step/record

只对所选模式逐步填实际 pass/fail 与可打开的证据；未过项补做再验，仍不过可凭两次失败记录裁减原定非核心项并带注完成，不能豁免核心或五/三步验收。程序只核绑定/步骤/记录，不认证外部私榜或盲改质量。

## en

### start

An unstarted milestone of a Project course; Mastery project-mode still uses comprehension evidence.

### done

Advance standards and actual step evidence are linked, including failures.

### stop

An unpassed milestone stays incomplete; do not invent advance standards or execute an external runner.

### checks

Only the selected mode: five A steps or three B/B-K steps; evidence and teacher judgment own semantics.

### step/plan

Before starting, freeze A/B/B-K, decidable criteria, core/noncore, external truth, independence measurement and failure return; revise only unstarted nodes with a reason.

<!-- t2ag-pointers -->
<a id="step-plan"></a>

### step/start

Bind the current plan hash and record the start, without duplicate approval. Inspect the existing environment first; separate any necessary clean-room/download work.

<!-- t2ag-pointers -->
<a id="step-start"></a>

### step/A

A: reproduce with the existing interpreter, check criteria, explain learner-written functions, perform a feasible same-stack blind change, then record. Retain hesitation and help; a teacher demonstration cannot pass the blind challenge.

<!-- t2ag-pointers -->
<a id="step-A"></a>

### step/B

B: freeze tags/range/count/AC and first-solve thresholds; reconcile submissions, independently solve a new comparable problem, record. Solutions unlock the task; revisit a variant after three days. Remediate a lower range without converting between modes.

<!-- t2ag-pointers -->
<a id="step-B"></a>

### step/BK

B-K: use private leaderboard or fixed-seed CV, submission budget, unlock allowance and first-solve rate; public leaderboard is only process feedback. Kernels/AI-written techniques are unlocked; revisit with another dataset/features after three days, retaining submissions and gain.

<!-- t2ag-pointers -->
<a id="step-BK"></a>

### step/record

For the selected mode, retain actual step outcomes and resolvable evidence. After a failed check and recheck, an explicit scope decision may waive an originally noncore criterion with an annotation; core and ritual steps remain required. The program checks binding and records, not external truth or challenge quality.

<!-- t2ag-pointers -->
<a id="step-record"></a>

