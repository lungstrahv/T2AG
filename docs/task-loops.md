# 可复用任务回路与内建技能导览 / Reusable Task Loops & Built-in Skills Guide

> **这里放什么**：日常高频学习与维护任务的**短回路速查卡**、多复利回路与四线/三级治理卡片，以及 14 份内建技能（`builtin/*`）和 8 条工作流别名（`workflow`）的触发地图。
> **谁写・谁读**：与 [技能目录](skills/README.md) 同源维护；人类读者用来快速看清「一件事分几步走、归哪条复利链、受哪道门保护」，Agent 在执行具体任务时按需读取对应技能页。
> **什么时候来这里**：不需要翻阅完整八张全景大图，只想快速核对「开课、讲一块、做题提示、抽查、结课、方法复利校准、规则准入与修尾」的标准短回路和查询命令时来这里。

> **What lives here**: Quick-reference loop cards for recurring learning and maintenance tasks, compact summaries of multi-chain compounding and four-line / three-tier governance, and a map of the 14 built-in skills (`builtin/*`) and 8 `workflow` aliases.
> **Who writes & reads**: Maintained alongside the [skill catalog](skills/README.md); read by learners for a fast overview of each loop and queried on demand by agents.
> **When to come here**: Come here when you want the compact step-by-step loop, compounding/governance card, or CLI discovery commands without opening the full eight-diagram atlas.

**关联图谱与参考 / Related Atlases & References**
- 全景字符流程图谱：[中文全景流程图谱](t2ag-flow.zh.md) · [English Flow Atlas](t2ag-flow.en.md)
- 内建技能正本与门表：[技能目录 / Skill Catalog](skills/README.md) · [动作请求示例 / Action Guide](action-guide.md) · [门与流程 / Gates and Flows](gates-and-flows.md)

---

## 1. 八大高频任务短回路 / Eight Core Task Loops

```text
[回路 1 · 首次建档 first-plan]
● 自然交流目标与材料 ─► 展示完整可修改方案 ─► 学生一次确认 ─► 建立课程与组 ─► notebook 生成阅读面 ◉

[回路 2 · 恢复与读源 resume-source + source-ocr]
● resume <course>（带 teaching_floor + current_criterion + 跨对话 continuation_orientation）
  ─► 冷会话实读当前 LessonScope 每页证据（PNG 版式核对标题/例题防漏题） ─► 课首抽查门或开场知识树 ◉

[回路 3 · 课堂单步与保存 feedback-save]
● 冻结判据 + ticket.issue ─► handout_guided（log_first 用 classroom-reply 暂存并输出三行指路短卡；其余讲义模式用 lesson-stage）或 stepwise_qa（微步对话）
  ─► 若学生说「我思考一下」则零提示静默等待 ─► 原答判据反馈 + act/--batch 落盘（可选 sync_to_handout）
  ─► 最新作答判对后说明依据 → 必问感受与疑问 → 本块确认门闭合后，点名下一块并取得学生一次性授权 ◉

[回路 4 · 习题、分级提示与科学验证 practice-hint]
● 仅展示当前题面保护独立尝试（多小问支持 criterion.subparts 拆步评分） ─► 概念提问不桥接原题 / 方向·资料·全解按题逐级授权
  ─► 科学里程碑先提交归因盲猜再过守恒残差与零外链 lab-export ─► 保存原答与手写原图 ─► 对照冻结判据批改 ─► 错题与疑问各自归档 ◉

[回路 5 · 课首抽查、错题复测与理解细度 retest + exam]
● 检测到活跃/陈年错题 ─► retest.plan 变式抽查（强检合法题号、变式防重与未决槽位完整，或学生显式 retest.skip）
  ─► 分离抽查执行与正式周期计次（独立答对进周期 / 受助答对不冒充独立 / 剧透记污染） ─► 可随时以 comprehension-atlas 检视四维理解细度 ◉

[回路 6 · 结课与局部刷新 save-close]
● 正式结课时用 close-prepare 对账 ─► 保存完整复盘 + 聊天展示至多 8 行要点 ─► activity.close.propose 存待确认提议
  ─► 学生明确同意该版和结论后用 activity.close.confirm 结课 ◉
● 结束会话另用 session.close 记真实时长与学习日 ─► 刷新根 README.md、memory.md（有关联课程时还刷新课程总目录与该课主页） ◉

[回路 7 · 阅读、实践与多复利校准 reading-practice + methods]
● AR 低治理跨书阅读 / EG 持续实践各自留痕；区分纠错衰减链（债清退出+复发再入）与积累增强链（永不退出）：
  提炼「触发线索 → 停止信号 → 最小替代动作」方法卡 ─► 实际调用记 method_use ─► 变式反馈记 method_feedback
  （supported / contradicted / uncertain，防存量“自信地错下去”）─► candidate → reinforced → automatic → superseded ◉

[回路 8 · 体检、准入门与治理对账 repair + governance-history]
● 按变更面跑最小充分检查（异常/发版跑 doctor --full；doctor --semantics 查全部 34 项诊断四问语义）；新增自定义规则过 R-GATE Q0 失败可见性拒收线
  （check/tool 必填 implementation_ref + negative_test_ref，两振出局落机器层）；
  断电残尾先实例外备份再 repair-tail；维护闭合写治理链后换干净新对话再恢复上课 ◉
```

---

## 2. 多复利回路与四线/三级治理速查 / Compounding Loops & Governance Cards

详细字符流程图见 [中文图 7 & 图 8](t2ag-flow.zh.md) / [English Diagrams 7 & 8](t2ag-flow.en.md)：

| 维度 / Pillar | 核心划分与硬约束 / Core Distinctions & Hard Invariants |
|---|---|
| **多复利回路模式**<br>Compounding Loops | **判据：恢复力在谁手里**（复利的载体是存量而非单轮产出）。① **纠错衰减型（六要素）**：如 `mistake` 错题链（事后归因禁外因，课首抽查驱动，债清退出/复发再入）与事前存证型 `EG` 纪律链；② **积累增强型（五要素）**：如 `60_复利` 画像/方法与生词链，永不退出，靠 `method_use` + `method_feedback` 正反校准防“自信地错下去”；③ **流量台账部件**：如 `question` 疑问与 `problemlog` 台账，关闭=结算而非自驱衰减。 |
| **思维方法接替**<br>Method Supersession | 九步提炼走 `candidate → reinforced → automatic → superseded`（间隔 ≥1 天、至少两道表面不同变式在无提示下主动识别触发线索并执行最小替代动作才算 `automatic`）。经典范式：**「快速压缩，但延迟承诺」/ "Compress fast, but defer commitment"**。 |
| **四线门控有向图**<br>Four-Line Gate Graph | 过程对象分**门 · 流程 · 有向图**（索引只放指针不复制正文防漂移）。**A 教学门**：①理解确认管质量、②感受疑问、③下一块一次性授权管控制权防走飞、④学生可开关提示闸门 + ⑤门留痕；**B 施工门**：授权不放大、禁擅自 Git 写；**C 机器门**：Doctor 确定性 `FAIL`、`R-GATE` Q0 拒收失败无差异的品性口号（「假保障比没有保障更毒」+ `gov.rule.register` 负例证据）、两振出局（`STRIKE_LIMIT = 2`）；**D 跨边界门**：写前四道隐私门 + 外部引用 `frozen` / `copy_on_use` 两档合同；横切 **⑥取证纪律**与**「学生精熟 × 模型数据薄」**负相关危险格。 |
| **技能三级保护**<br>Three-Tier Skills | 程序性记忆分三级：**`00_meta`**（功能判据+再生判据，`diff-patch` 与迁移闭包）、**`10_core`**（长期保留或高频复杂流程，禁自动归档/随意合并）、**`20_ordinary`**（须过 8 项创建门槛；14d 冷门提醒 / 40d 归档候选报告，**唯一副本永不自动删除**）。 |

---

## 3. 14 项内建技能与保护层级对照 / The 14 Built-in Skills

| 保护层级 / Tier | 技能入口 / Skill Asset | CLI ID (`skill <id>`) | 短回路 (`workflow`) | 一句话职责 / Purpose |
|---|---|---|---|---|
| `00_meta` | [repair.md](skills/meta/repair.md) | `builtin/repair` | `repair` | 日志残尾备份截断、冲突恢复与异常诊断 / Torn-tail backup repair & recovery |
| `00_meta` | [governance-history.md](skills/meta/governance-history.md) | `builtin/governance-history` | — | 问题追踪、自定义规则与维护完成登记 / Issues, custom rules & maintenance logs |
| `10_core` | [first-plan.md](skills/core/first-plan.md) | `builtin/first-plan` | `first-plan` | 首次认识学习者、方案确认与建课建组 / Onboarding & editable first plan |
| `10_core` | [resume-source.md](skills/core/resume-source.md) | `builtin/resume-source` | `resume-source` | 恢复停点、当轮教材 Scope 实读与备课 / Exact recovery & session Scope reading |
| `10_core` | [source-ocr.md](skills/core/source-ocr.md) | `builtin/source-ocr` | — | 原件导入、PNG 版式判定与防漏题核对 / Source assets, layout flags & PNG check |
| `10_core` | [feedback-save.md](skills/core/feedback-save.md) | `builtin/feedback-save` | `feedback-save` | 单步呈现、三行短卡、判答保存与块间过渡三步 / Block delivery, grading, save & three transition steps |
| `10_core` | [practice-hint.md](skills/core/practice-hint.md) | `builtin/practice-hint` | `practice-hint` | 习题独立尝试保护、分级提示门与批改 / Exercise hint gate & per-problem review |
| `10_core` | [save-close.md](skills/core/save-close.md) | `builtin/save-close` | `save-close` | 日常保存、8 行结课复盘与停课局部刷新 / Routine save, 8-line close & local refresh |
| `10_core` | [retest.md](skills/core/retest.md) | `builtin/retest` | `retest` | 课首错题抽查、变式复测与独立计次 / Class-start checks & mistake-cycle credit |
| `10_core` | [exam.md](skills/core/exam.md) | `builtin/exam` | — | 独立题库组卷、隔离冷却与考试结算 / Independent exam bank & settlement |
| `10_core` | [methods.md](skills/core/methods.md) | `builtin/methods` | — | 想法留存、方法使用证据与复利校准 / Thoughts, method uses & calibration |
| `10_core` | [project-verify.md](skills/core/project-verify.md) | `builtin/project-verify` | — | Project 课程外部可复现里程碑核验 / Reproducible external milestone checks |
| `10_core` | [anchor-contract.md](skills/core/anchor-contract.md) | `builtin/anchor-contract` | — | 知识锚点、跨课前置与成本锚点规范 / Knowledge, prerequisite & cost anchors |
| `20_ordinary` | [reading-practice.md](skills/ordinary/reading-practice.md) | `builtin/reading-practice` | `reading-practice` | AR 跨书阅读与 EG 持续实践（含生词） / AR reading & EG practice workflows |

---

## 4. 按需命令行查询约定 / On-Demand CLI Discovery

```console
# 无需打开任何学习实例，按显式语言直接列出或阅读随包内建技能
python -m t2ag_next skill --category builtin --language zh
python -m t2ag_next skill builtin/feedback-save --language en
python -m t2ag_next workflow feedback-save --language zh

# 绑定具体实例时，同时发现内建技能、实例现役自定义规则（custom_rule）与旧版参考（legacy_reference）
python -m t2ag_next --instance ./demo-instance skill
```

- 显式传入展示语言的纯内建技能查询（`--category builtin --language zh|en` 或 `builtin/<id>`）直接读取随包文档资产，**不会打开或修改学习账本**。
- 需要一并发现某实例的自定义规则（`rule/*`）或迁入旧手册参考（`legacy/*`）时，请传入对应的真实实例根 `--instance`。
- **只读边界 / Read-only boundary**：浏览技能或工作流永远不会自动执行步骤、不会登记规则或方法已被使用、不会签发学生继续许可，也不会产生保存记录。
  Explicit-language built-in queries do not read the learning journal. Use an actual instance when discovering its custom rules or legacy references. Discovery never records method use, rule use, learner permission or a save.
