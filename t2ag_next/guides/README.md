# `t2ag_next/guides` — 内建技能、动作示例目录与离线 Token 估算 / Built-in Skills, Action Guides & Token Estimator

[返回源码总入口 / Back to Package Root](../../README.md) · [中文全景流程图](../../docs/t2ag-flow.zh.md) · [English Flow Atlas](../../docs/t2ag-flow.en.md) · 同级子包：[core](../core/README.md) · [domains](../domains/README.md) · [service](../service/README.md) · [projections](../projections/README.md)

---

## 中文导览

> **这里放什么**：随产品发行包自带的**纯只读操作手册与规划助手**——管理 14 份中英双语内建技能（`docs/skills/`）、8 条短工作流别名、251 个 `rules10` 公开动作的请求模板与前置门说明，以及不联网、不改账本的离线多代理 Token 预算估算器。
> **谁写・谁读**：版本演进时与公开动作表同步维护，并由单测逐项对账；人类与 Agent 通过 `skill`、`workflow`、`actions`、`action <name>`、`token-estimate`、`cost-summary` 按需查阅，避免为了填一个 JSON 请求去通读整棵源码树。
> **什么时候来这里**：想知道「系统内置了哪 14 个标准流程」「某个动作（如 `lesson.prepare_next` 或 `question.answer`）具体传什么 JSON 字段、挂在哪条流上」或「派多个子代理前大概会花多少 Token」时来这里。

### 程序在这里干什么

`guides` 的铁律是**「翻说明书绝不等于按开关」**——无论怎么查询技能、工作流、动作示例或估算 Token，都不会写入账本、不会登记方法已被使用，也不会替学习者签发任何继续授权：

```text
● 收到只读导航或估算查询（skill / workflow / actions / action <name> / token-estimate / cost-summary）
│
├─► 1. 技能与短回路发现（skills.py + skill_assets.py + workflows.py）
│    ├─ 若显式指定 --category builtin --language zh|en（或打开单个 builtin/<id>）：
│    │  └─ 直接从随包 docs/skills/{meta,core,ordinary}/*.md 解析双语正文与步骤锚点，无需读取任何实例账本
│    └─ 若绑定了具体实例（--instance）：
│       └─ 同时列出 14 项 builtin 内建技能 + 实例内注册的 custom_rule 现役规则 + legacy_reference 历史参考，
│          清晰区分「保护层级（00_meta / 10_core / 20_ordinary）」「来源」与「现役状态」
│
├─► 2. 动作目录与精选请求示例（action_catalog.py + action_guide.py + action_scenarios.py）
│    ├─ actions：返回现役 rules10 全部公开动作及其所属领域 owner
│    └─ action <name...>：一次返回多个动作的最小合法 UTF-8 JSON 请求示例、前置条件、所属物理流与常见失败门指引
│       （所有公开场景均在 action_scenarios.py 中有真实可重放合成用例校验，防文档与代码脱节）
│
└─► 3. 离线 Token 情景估算与成本对账（token_estimate.py）
     ├─ token-estimate (--file / --plan)：按 UTF-8 字节区间或工厂语料校准密度，计算多阶段、多轮历史累积（history_turns）
     │  与多代理扇出（fanout）的输入/输出/缓存区间；未知项诚实保持 partial，绝不用估算冒充实测
     └─ cost-summary (--input)：汇总调用方提交的 v1/v2 执行记录，按阶段、锚点与教学模式对比已确认单元成本
◉ 纯只读返回（实例账本 0 写入、教学门状态 0 变动）
```

### 14 项内建技能速览（对应 `docs/skills/`）

> **常规自定义规则使用观察（`usage_observation`）**：绑定实例运行 `skill --category custom_rule --as-of YYYY-MM-DD`（或 `skill rule/<id> --as-of YYYY-MM-DD`）可只读查看现役普通自定义规则（`ordinary`）的闲置天数——按 `dated_uses.used_at` 中不晚于观察日的最近一次明确当地日历日计算，`0–13` 天为 `active`，满 `14` 天标为冷门观察（`cold_watch`），满 `40` 天列为归档候选（`archive_candidate`）；缺少可靠使用日期则如实标为 `unknown`（绝不从 ID、登记日或列表顺序猜测，内建技能、`meta`/`core` 保护规则与历史参考均不参与）。观察结果仅供参考，退役归档仍须由人显式拍板并通过 `gov.rule.migrate` 登记语义映射，绝不自动改写状态。Python 端 `list_skills` / `get_skill` 接收可选 `as_of: datetime.date`，省略时保持原返回结构不变。

| 保护层级 | 技能 ID | 触发时机与核心用途 |
|---|---|---|
| `00_meta`（元治理） | `builtin/repair` | 账本残尾（`repair-tail`）、异常排查与受控修复。 |
| `00_meta`（元治理） | `builtin/governance-history` | 问题登记、自定义规则演进、`maintenance-complete` 与历史对账。 |
| `10_core`（核心流程） | `builtin/first-plan` | 首次认识学习者、整理目标条件、提出并确认首份学习方案。 |
| `10_core`（核心流程） | `builtin/resume-source` | 冷/热会话恢复课程停点、核查当轮教材 Scope 实读与拆块备课。 |
| `10_core`（核心流程） | `builtin/source-ocr` | 教材原件导入、版式敏感页（PNG vs 核验文本）判定与页级核对防漏题。 |
| `10_core`（核心流程） | `builtin/feedback-save` | 课堂单步呈现、三行指路短卡、判答反馈、块间三门与保存回执。 |
| `10_core`（核心流程） | `builtin/practice-hint` | 习题独立尝试保护、分级提示授权（方向/资料/全解）与逐题批改闭环。 |
| `10_core`（核心流程） | `builtin/save-close` | 日常随时保存、课后讨论、结课前对账（`close-prepare`）与停课局部刷新。 |
| `10_core`（核心流程） | `builtin/retest` | 课首错题抽查、随堂变式与正式错题周期复测（区分独立与受助）。 |
| `10_core`（核心流程） | `builtin/exam` | 独立题库建卷、隔离冷却、冻结评分判据与考试台账结算。 |
| `10_core`（核心流程） | `builtin/methods` | 学生想法捕获、可检验方法提炼、实际使用登记与后续证据校准。 |
| `10_core`（核心流程） | `builtin/project-verify` | Project 课程外部可复现里程碑定义与证据核验。 |
| `10_core`（核心流程） | `builtin/anchor-contract` | 知识点锚点、跨课前置依赖与开放成本锚点契约。 |
| `20_ordinary`（常规流程） | `builtin/reading-practice` | AR 低治理跨书阅读记录、EG 持续现实实践（含生词与 Anki 传输）。 |

### 模块职责表

| 模块文件 | 核心职责（白盒说明） |
|---|---|
| [skill_assets.py](skill_assets.py) | 解析 [docs/skills/](../../docs/skills/README.md) 下 14 份双语 Markdown 技能资产的元数据头与按语言拆分正文。 |
| [skills.py](skills.py) | `skill` 命令实现：聚合内建技能、实例自定义规则与 47 项旧参考 owner 映射，支持无实例纯内建查询。 |
| [workflows.py](workflows.py) | `workflow` 兼容短入口：在带工作流标记的 8 项核心技能资产上提供轻量步骤速查。 |
| [action_catalog.py](action_catalog.py) & [action_guide.py](action_guide.py) | 登记 `rules10` 全部公开动作的归属模块、流向、前置依赖与精选 JSON 请求示例（`actions` / `action <name>`）。 |
| [action_scenarios.py](action_scenarios.py) | 覆盖公开动作与受限恢复动作的可重放合成场景库，确保指南中的示例与真实状态机始终一致。 |
| [token_estimate.py](token_estimate.py) | 离线只读 `token-estimate`（多阶段、历史轮次累积、多代理扇出、语料校准区间）与 `cost-summary`（v1/v2 成本对账）。 |

---

## English Guide

> **What lives here**: Pure read-only procedural guides and planning helpers shipped with the runtime — powering the 14 bilingual built-in skills (`docs/skills/`), 8 short workflow aliases, curated JSON templates for all 251 public `rules10` actions, and the offline multi-agent token estimator.
> **Who writes & reads**: Maintained in lockstep with `action_registry.py` and verified by replay tests; queried on demand by humans and agents via `skill`, `workflow`, `actions`, `action <name>`, `token-estimate`, and `cost-summary`.
> **When to come here**: Come here whenever you want to browse the 14 standard workflows, check the exact JSON shape and preconditions of an action without reading source code, or model multi-agent token budgets offline.

### What the Program Does Here

```text
● Read-only discovery or estimation query (never opens a write transaction or grants learner consent)
│
├─► skill / workflow (skills.py + skill_assets.py + workflows.py)
│    ├─ Built-in query with explicit --language zh|en ─→ load directly from docs/skills/* without touching an instance
│    └─ Instance-backed query                         ─→ list builtin + custom_rule + legacy_reference with protection tiers
│
├─► actions / action <name...> (action_catalog.py + action_guide.py + action_scenarios.py)
│    └─ Return curated UTF-8 JSON request payloads, target stream, preconditions, and caution notes
│
└─► token-estimate / cost-summary (token_estimate.py)
     └─ Compute offline byte/calibrated token ranges across turns & agent fanout, or summarize v1/v2 usage records
◉ Pure read-only output
```

### Module Summary

> **Custom-Rule Usage Observation (`usage_observation`)**: Running `skill --category custom_rule --as-of YYYY-MM-DD` (or `skill rule/<id> --as-of YYYY-MM-DD`) attaches read-only idle-day tracking for active `ordinary` custom rules, measured from the latest explicit `dated_uses.used_at` local calendar day on or before `as_of`: `0–13` idle days is `active`, `14–39` days enters `cold_watch`, `40+` days marks `archive_candidate`, and rules without a reliable dated use report `unknown` (never inferred from IDs, registration dates, or list order; built-ins, `meta`/`core` protected rules, and `legacy_reference` entries are excluded). Observation never mutates state—retirement remains an explicit human decision recorded via `gov.rule.migrate`. Python `list_skills` / `get_skill` accept an optional `as_of: datetime.date` and preserve their original output shape when omitted.

| Module | Responsibility |
|---|---|
| [skill_assets.py](skill_assets.py), [skills.py](skills.py), [workflows.py](workflows.py) | Load the 14 bilingual Markdown skill assets (`00_meta`, `10_core`, `20_ordinary`), merge with instance custom rules and legacy maps, and expose the 8 short `workflow` views. |
| [action_catalog.py](action_catalog.py), [action_guide.py](action_guide.py), [action_scenarios.py](action_scenarios.py) | Map every public `rules10` action to its owner, target stream, curated JSON request example, and replay-tested synthetic scenario. |
| [token_estimate.py](token_estimate.py) | Offline `token-estimate` scenario planner (`history_turns`, `fanout`, `cached_input_per_call`) and `cost_summary_v2` reconciler. |
