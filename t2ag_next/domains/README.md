# `t2ag_next/domains` — 纯函数领域规则与 `rules10` 门控 / Pure Domain Planners & Gates

[返回源码总入口 / Back to Package Root](../../README.md) · [中文全景流程图](../../docs/t2ag-flow.zh.md) · [English Flow Atlas](../../docs/t2ag-flow.en.md) · 同级子包：[core](../core/README.md) · [service](../service/README.md) · [projections](../projections/README.md) · [guides](../guides/README.md)

---

## 中文导览

> **这里放什么**：T2AG 全部教学、练习、考试、错题复测、课程组规划、学生画像、生词复利、系统规则治理与外部交换桥的**纯函数业务规划器**（对应 `rules10` 的 251 个公开动作）。
> **谁写・谁读**：不读写任何磁盘文件、不调外部进程；由 [service/execute.py](../service/execute.py) 传入只读状态快照 `state` 与动作请求 `payload`，返回待提交的对象变更集（`effects`）与提示警告（`warnings`）。
> **什么时候来这里**：想查清「为什么某个教学动作被门控拦下（如漏做开场树、未做课首错题抽查、跳页未报覆盖清单）」「理解确认门怎么判定放行」「答疑怎么标记同步到讲义」或「长补充为什么提醒拆块」时来这里。

### 程序在这里干什么

`domains` 是整套系统的「裁判席」。它没有任何文件 I/O 副作用——输入是当前内存状态与一个动作请求，输出要么是一份精确的状态变更计划，要么是一个说明「差哪道前置门」的 `DomainError`：

```text
● service 层传入：(只读快照 state, 动作名 action, 请求参数 payload, 当前规则版本 rules10)
│
▼ 1. 身份与乐观锁校验（model + course/shared + common）
│  ├─ 目标课程、课次、教学块、题目、疑问或规则是否存在且归属一致？
│  └─ 请求声明的对象 expected_version 是否等于当前快照版本？（防过期上下文覆盖最新进度）
│
▼ 2. 领域前置门校验（以课堂主线 domains/course/* 为例）
│  ├─ 开课与续讲门：首次发块许可前是否已完成 session.opening？同会话已读 Scope 是否未漂移？
│  ├─ 课首抽查门（retests.py）：存在活跃/陈年错题时，是否已建立本课抽查计划或由学生明确 retest.skip？
│  ├─ 呈现与翻页门（learning.py）：新块呈现前是否已绑定有效冻结判据？跨页前上一页各块是否均已覆盖或显式暂缓？
│  └─ 理解确认门（learning.py）：block.confirm 放行前，学生是否已有判对的理解记录，感受与未决疑问是否已如实交代？
│
◇ 任一前置门未通过？
│  └─ 是 ─→ 立即抛出 DomainError(code, message) · 不产生任何半成品状态
│
▼ 3. 纯函数生成变更与非阻断提醒（effects + warnings）
├─ 保留历史原答与原判，将新评价、更正、事后归属或复测积分计算为增量对象版本
├─ question.answer：若带 sync_to_handout=True，在回答记录上落标以便投影层同源写入本课讲义受管区
├─ block.supplement.record：若单次补充过长或似完整多步证明未拆块，附带 SUPPLEMENT_TOO_LONG_SPLIT_RECOMMENDED 提醒改走 lesson.prepare_next
└─ 返回纯字典结果给 service 层统一原子落盘
◉ 规划完成（零磁盘副作用）
```

### 子目录与模块职责表

| 模块 / 子包 | 核心职责（白盒说明） |
|---|---|
| `course/` · [learning.py](course/learning.py) | 课堂与练习主状态机：备课与 Scope、开场确认、许可票签发、双模式呈现（`handout_guided` / `stepwise_qa`）、合门确认（`proceed` / `deferred` / `revisit`）、`lesson.prepare_next` 同会话续备、`question.answer`（含 `sync_to_handout`）、`block.supplement.record`（含超长拆块提醒）、习题 `criterion.subparts` 拆步评分、未决复测槽位完整性预检（`RETEST_SLOTS_INCOMPLETE`）与考试结算。 |
| `course/` · [retests.py](course/retests.py) | 课首错题抽查门控、抽查计划与跳过、随堂变式与正式错题周期计次分离、合法字符串题号校验（`INVALID_PROBLEM_ID`）与正式复测变式防重预检（`RETEST_REPETITION`）、跨日学习结算（`settle_session`）。 |
| `course/` · [episode_evidence.py](course/episode_evidence.py) | 单次作答与评价的多维学习证据（结果、受助程度、推理过程、可靠性）及开放锚点 `scope_anchor` 规范化。 |
| `course/` · [knowledge.py](course/knowledge.py) & [knowledge_verification.py](course/knowledge_verification.py) | 课程内知识网络四类连边（字段、引用、同标签、教师注记）推导，以及单知识锚点的纵向多源验证读取。 |
| `course/` · [continuity.py](course/continuity.py) & [attribution.py](course/attribution.py) | 修订块的显式连续性追踪，以及已存理解证据的事后结构化归属补记（保留原始记录不篡改）。 |
| `course/` · [illustrations.py](course/illustrations.py) & [references.py](course/references.py) | 归属教材来源的教学插图（TeX/TikZ + HTML/SVG 双源保全）与跨项目 T1 稳定外部来源引用。 |
| `course/` · [migration_recovery.py](course/migration_recovery.py) & [shared.py](course/shared.py) | 迁入旧课载体的受限证据恢复动作（如游标重述 `migration.cursor.restate`）与课程公共校验辅助。 |
| [experience_terms.py](experience_terms.py) · [teacher_experience.py](teacher_experience.py) · [reflection_links.py](reflection_links.py) | 维护单课词项和有出处的研究修订，复用 rules6 的反思归属。新写入采用 rules10。 |
| [planning.py](planning.py) & `groups/` · [planning.py](groups/planning.py) | 首次建档方案确认/否决、课程定义修订，以及课程组容量、频率、日历周期、评估与结组阈值规则。 |
| `student/` · [teachers.py](student/teachers.py) & [vocabulary.py](student/vocabulary.py) | 新实例内建默认教师 `T001` 与不可覆盖防剧透/情绪红线 `overlay`；持续实践生词（EG）双语词义、词根族与收件箱规划。 |
| [support.py](support.py) & [compounding.py](compounding.py) & [dialogue.py](dialogue.py) | 学生档案/心情、AR 低治理跨书阅读、EG 实践、R 弹性绑定、想法/方法/关键推理复利回路，以及课后/自由提问中性 `dialogue` 记录。 |
| `governance/` · [rules.py](governance/rules.py), [reconciliation.py](governance/reconciliation.py), [contract.py](governance/contract.py), [migration_records.py](governance/migration_records.py) | 实例级自定义规则注册/原位更新、系统问题（issue）生命周期、维护完成登记、历史歧义显式对账与迁移记录校验（写入治理链）。 |
| `bridges/` · [cloud.py](bridges/cloud.py), [exchange.py](bridges/exchange.py), [reading_bridge.py](bridges/reading_bridge.py) | 独立云端课堂事件（`retain_only` / `evidence_only` / 停点采纳）、显式 JSON 交换信封与外部阅读桥 v1 合同规划。 |
| [common.py](common.py) | 跨领域共用的纯读取辅助与按学生时区/日界折算真实学习日（`student_learning_day`）。 |

---

## English Guide

> **What lives here**: Pure, side-effect-free domain planners and gate validators for all 251 public `rules10` actions — covering lessons, exercises, exams, mistake retests, course groups, student profiles, vocabulary engagements, custom governance rules, and external bridges.
> **Who writes & reads**: Performs **zero file or network I/O**. Invoked by [service/execute.py](../service/execute.py) with an immutable `state` snapshot and an action `payload`, returning deterministic state `effects` and non-blocking `warnings`.
> **When to come here**: Come here to inspect exact gate preconditions (`OPENING_REQUIRED`, class-start retest gate, page-turn coverage checklist, single confirmation gate, optimistic locking), `question.answer` handout sync flags, or `block.supplement.record` split advisories.

### What the Program Does Here

```text
● Service passes (immutable state snapshot, action name, payload, rules10 profile)
│
▼ 1. Identity & optimistic concurrency check
│  └─ Verify target IDs, ownership, and expected object versions
│
▼ 2. Pedagogical & governance gate check
│  ├─ Opening route tree confirmed? Class-start mistake retest planned or explicitly skipped?
│  ├─ Frozen criterion bound before block presentation? Previous page fully accounted for before page turn?
│  └─ Understanding verified and feelings/questions addressed before block.confirm closes the gate?
│
◇ Any precondition violated?
│  └─ Yes ─→ Raise structured DomainError immediately (zero state mutation)
│
▼ 3. Pure transition plan
└─ Emit versioned entity updates + optional warnings (e.g., sync_to_handout marker on answers,
   SUPPLEMENT_TOO_LONG_SPLIT_RECOMMENDED when a supplement dumps a multi-step proof)
◉ Return pure plan to service for atomic commit
```

### Subpackage & Module Summary

| Module / Subpackage | Responsibility |
|---|---|
| `course/` ([learning.py](course/learning.py), [retests.py](course/retests.py), [episode_evidence.py](course/episode_evidence.py), [knowledge.py](course/knowledge.py), [knowledge_verification.py](course/knowledge_verification.py), [continuity.py](course/continuity.py), [attribution.py](course/attribution.py), [illustrations.py](course/illustrations.py), [references.py](course/references.py), [migration_recovery.py](course/migration_recovery.py)) | Complete classroom, exercise, exam, class-start retest, mistake-cycle credit, knowledge graph, longitudinal verification, and source-grounded continuity logic. |
| [experience_terms.py](experience_terms.py), [teacher_experience.py](teacher_experience.py), [reflection_links.py](reflection_links.py) | Maintain course terms and sourced research revisions. Reuse the rules6 reflection scope and write under rules10. |
| [planning.py](planning.py) & `groups/` ([planning.py](groups/planning.py)) | First-run plan confirmation/rejection, course revisions, and group capacity, cadence, and closing evaluation. |
| `student/` ([teachers.py](student/teachers.py), [vocabulary.py](student/vocabulary.py)) | Default `T001` teacher + non-overridable anti-spoiler/emotional red-line overlay; EG vocabulary and root-family planning. |
| [support.py](support.py), [compounding.py](compounding.py), [dialogue.py](dialogue.py), [common.py](common.py) | Learner profile/mood, AR reading, EG engagements, R bindings, method compounding cues, neutral after-class/free dialogue, and learner-timezone day math. |
| `governance/` ([rules.py](governance/rules.py), [reconciliation.py](governance/reconciliation.py), [contract.py](governance/contract.py), [migration_records.py](governance/migration_records.py)) | Custom rules, issue tracking, maintenance completion, and explicit historical reconciliation on the governance stream. |
| `bridges/` ([cloud.py](bridges/cloud.py), [exchange.py](bridges/exchange.py), [reading_bridge.py](bridges/reading_bridge.py)) | Untrusted cloud classroom event adoption, JSON exchange envelopes, and Reading Bridge v1 wire contracts. |
