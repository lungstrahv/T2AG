# `t2ag_next/service` — 事务调度、上下文恢复与三宿主被动 Token 采集 / Execution, Recovery & Tri-Host Usage Service

[返回源码总入口 / Back to Package Root](../../README.md) · [中文全景流程图](../../docs/t2ag-flow.zh.md) · [English Flow Atlas](../../docs/t2ag-flow.en.md) · 同级子包：[core](../core/README.md) · [domains](../domains/README.md) · [projections](../projections/README.md) · [guides](../guides/README.md)

---

## 中文导览

> **这里放什么**：连接命令行（`cli.py`）、纯领域规则（`domains`）、底层三链账本（`core`）与派生视图（`projections`）的**业务编排中枢**——负责单步与 `--batch` 原子提交、冷热课堂恢复与备课切片、讲义暂存近因防刷屏提醒、分级 `doctor` 体检（含 34 项四问语义登记表），以及 Codex + Antigravity + Claude Code 三宿主被动 Token 采集与 `time_slice_v1` 归因引擎。
> **谁写・谁读**：由 `cli.py` 直接调用；内部读 `core/journal` 快照、调 `domains` 做纯验证、写回对应账本流，并在关键节点触发 `projections` 做同源讲义同步或停课局部刷新。
> **什么时候来这里**：想看懂「一次 `act` 或 `act --batch` 从进门到回执经历了哪几步」「为什么提交成功但页面冲突不会丢账本」「`lesson-stage` 怎么提醒聊天发三行短卡」以及「`host-usage` 怎么在不打扰课堂的情况下把宿主日志算清到每一块」时来这里。

### 程序在这里干什么

#### 1. 动作提交、同链原子批与近因投影编排（`execute.py` + `batch_dispatch.py` + `navigation.py`）

```text
● 收到 act <req.json> 或 act --batch <batch.json>（或课堂预备/只读命令 classroom-reply / lesson-stage / close-prepare）
│
├─ 若为 classroom-reply FILE（或 lesson-stage <ticket>）：
│  ├─ log_first 讲义新块：校验已签发许可票与跨页公告，调用 projections/lesson_log 安全把正文暂存进固定 teaching_log.md，
│  │  直接返回带真实行号链接的三行指路短卡（其他交付模式或恢复已消费票历史回执走 lesson-stage）；
│  └─ 若收到显式 pause 请求或「我思考一下」等暂停短句：无需读取实例即返回一句安静等待应答（sent:false，由宿主发送）
│
▼ 进入写事务边界（加实例锁 .writer.lock）
├─ 单步 act：定位目标流（transactions 主链 或 governance 副链），读取最新快照并交 domains 规划
├─ 批量 act --batch：校验整批步骤属于同一目标流，逐步以前一步产生的新状态喂给下一步纯规划器；
│                    任一步门控未过则整批动作绝不写入账本，全部通过才合并为单笔原子事务落盘
│
▼ 账本已持久化（persistence = "committed"），执行提交后按需联动（投影异常绝不回滚已提交账本）：
├─ 若刚提交带 sync_to_handout=True 的 question.answer ─→ 自动重导本课 teaching_log.md 并在回执附 handout_sync 行号
├─ 若刚提交 session.close（停课/结课）              ─→ 调用 refresh_on_session_close 局部刷新实例首页与 memory.md
│                                                    （若关联具体课程，一并刷新课程目录与该课主页），刷新状态记入 readable_pages
└─ 若调用方附带 --telemetry <span.json>              ─→ 尽力追加至 _store/telemetry.jsonl
◉ 返回结构化回执（若遇错误，经 error_dispositions.py 附带可执行的下一步恢复指引）
```

#### 2. 三宿主被动 Token 采集与 `time_slice_v1` 归因（`host_usage*.py` + `telemetry.py`）

无需教学 Agent 在课中手算或自报 Token，课后一条 `host-usage` 命令即可从本地宿主日志被动还原真实成本：

```text
● 运行 host-usage --host {codex,antigravity,claude,all} [--since <ISO>] [--apply]
│
▼ 1. 提取实例时间轴（extract_instance_timeline）
│  └─ 只读扫描主链与治理链：收集全部已提交 request_id、各 session 起止时间与每次 block.present 时间点
│
▼ 2. 三宿主适配器只读解析本地会话日志
│  ├─ host_usage_codex.py (codex.v1)             ─→ 解析本地 Codex 会话 JSONL（含主线程、子代理与 guardian_review 审批线程；提取最新配额快照）
│  ├─ host_usage_antigravity.py (antigravity.v1) ─→ 解析本地 Antigravity transcript（关联 invoke_subagent 与 swarm_worker 子会话）
│  └─ host_usage_claude.py (claude_code.v1)      ─→ 解析 ~/.claude/projects/**/*.jsonl（按 message.id 去重归并 input/cache/output 并关联子代理）
│
▼ 3. 被动两级匹配 + 递归树继承
│  ├─ M1：命令行显式带了指向本实例的 --instance 路径
│  ├─ M2：工具输出中出现了本实例已持久提交的事务 request_id
│  └─ 沿 parent_thread_id 整树递归继承实例归属，保留真实角色标签 ext.thread_role (user / subagent / guardian_review / swarm_worker)
│
▼ 4. 时间切片归因（time_slice_v1）
│  ├─ 会话开启至首个块呈现前 ─→ 归入开课准备锚点（opening）
│  ├─ 块呈现窗口内           ─→ 归入对应教学块锚点（block + teaching_mode）
│  ├─ 结课后同一参与线程追问 ─→ 归入结课后讨论锚点（after_close）
│  └─ 未匹配本实例或落点不明 ─→ 记入 unattributed 统计，绝不硬塞进课块
│
◇ 传入了 --apply？
├─ 否（默认只读预览） ─→ 输出候选跨度数、按宿主/角色/锚点汇总、交叉核对差额与 Codex latest_rate_limits（实例文件 0 改动）
└─ 是（幂等落盘）     ─→ 过滤 telemetry.jsonl 中已存在的 request_id，原子批量追加新增 exact 跨度（Codex 配额快照永不写入实例）
◉ 供 read token-efficiency 按教学模式、线程角色与会话覆盖率直接查阅
```

### 模块职责表

| 模块文件 | 核心职责（白盒说明） |
|---|---|
| [execute.py](execute.py) | 动作总入口：路由单步请求至目标流、调用领域规划、原子写盘、触发答疑讲义同步与停课局部刷新、封装错误恢复指引。 |
| [batch_dispatch.py](batch_dispatch.py) | `act --batch` 同链多步原子提交器：内存中串联逐步状态演进，全过同存、一败全撤。 |
| [context.py](context.py), [context_teach.py](context_teach.py), [context_maintain.py](context_maintain.py) | 统一单快照恢复信封：按 `entry.teach` / `entry.maintain` / `entry.audit` 分流，核查当前会话教材 Scope 实读就绪状态。 |
| [classroom_reply.py](classroom_reply.py) & [navigation.py](navigation.py) | `classroom-reply` 讲义 `log_first` 三行指路短卡构建与「我思考一下」静默应答，以及紧凑课堂门路标与 `lesson-stage` 近因提醒。 |
| [prepare_slice.py](prepare_slice.py) & [close_preparation.py](close_preparation.py) | 面向子代理并行准备的轻量只读切片（`prepare_slice`），以及正式结课前对账单快照读取（`close-prepare`）。 |
| [state_queries.py](state_queries.py) & [registry.py](registry.py) | 单快照只读查询辅助（工作集、关联活动、对象当前版本号）与动作分发表绑定。 |
| [host_usage.py](host_usage.py) | 三宿主被动 Token 归因总编排：实例时间轴提取、M1/M2 两级线程匹配、父子树继承与 `time_slice_v1` 切片归因。 |
| [host_usage_codex.py](host_usage_codex.py) | Codex 本地日志只读适配器（`codex.v1`）：增量差分计算单次调用 exact 用量、识别 `guardian_review`、提取只读配额预览。 |
| [host_usage_antigravity.py](host_usage_antigravity.py) | Antigravity 本地日志只读适配器（`antigravity.v1`）：解析步骤级 exact 用量并串联 `invoke_subagent` / `swarm` 子会话。 |
| [host_usage_claude.py](host_usage_claude.py) | Claude Code 本地会话只读适配器（`claude_code.v1`）：解析 `~/.claude/projects` JSONL、`message.id` 去重归并 `input`/`cache`/`output` 用量并关联子代理轨迹。 |
| [telemetry.py](telemetry.py) | `_store/telemetry.jsonl` 遥测副链专用追加器：单条与批量幂等去重写入（按 `request_id` 防重，异常前全量预检）。 |
| [doctor.py](doctor.py) & [doctor_registry.py](doctor_registry.py) & [error_dispositions.py](error_dispositions.py) & [governance_guard.py](governance_guard.py) | 按变更对象局部检查或 `--full` 全量诊断、34 项诊断检查 4 问语义登记表（`doctor --semantics`）、错误码处置导航映射，以及运行时契约与错误码静态自检。 |
| [assets.py](assets.py) | 可选 PDF 页数/DPI 检查、扫描页 C5 栅格版式探测、`derived/page-cache/` 预热与垃圾回收。 |
| [cloud.py](cloud.py), [legacy_import.py](legacy_import.py), [issue_recovery.py](issue_recovery.py) | 云端课堂说明与事件同步服务、旧版冻结交换包导入拆链编排，以及历史问题分节一次性修复。 |

---

## English Guide

> **What lives here**: The orchestration layer connecting `cli.py`, pure `domains` planners, the `core` multi-stream journal, and `projections` — handling single and atomic `--batch` commits, teaching/maintenance context recovery, `classroom-reply` / `lesson-stage` chat-floor reminders, `doctor` diagnostics (with the 34-check semantic registry), and passive Codex + Antigravity + Claude Code tri-host token collection (`time_slice_v1`).
> **Who writes & reads**: Invoked by `cli.py`; reads consistent snapshots from `core`, validates transitions via `domains`, commits to `transactions.jsonl` / `governance.jsonl` / `telemetry.jsonl`, and triggers targeted projections.
> **When to come here**: Come here to trace how `act` and `act --batch` guarantee atomicity, how post-commit projection warnings preserve committed facts, or how `host-usage` passively attributes host logs across parent and subagent threads.

### What the Program Does Here

```text
● CLI command enters service layer
│
├─ [Commit path] execute.py / batch_dispatch.py
│  ├─ Lock instance (.writer.lock) → read latest stream snapshot → run pure domain planner(s)
│  ├─ Commit single action or all-or-nothing same-stream --batch to Journal v4
│  └─ Post-commit hooks (never roll back a durable commit on view conflict):
│     ├─ question.answer(sync_to_handout=True) ─→ refresh lesson teaching_log.md & return line anchor
│     └─ session.close                         ─→ run refresh_on_session_close on instance home and memory.md
│                                                 (plus course catalog and course README.md when known), reporting status in readable_pages
│
├─ [Recovery & staging path] context_teach.py / classroom_reply.py / navigation.py / close_preparation.py
│  └─ Build compact teaching/maintenance snapshots, subagent slices, classroom-reply 3-line cards & quiet-pause replies, and lesson-stage helpers
│
└─ [Passive telemetry path] host_usage.py + host_usage_{codex,antigravity,claude}.py + telemetry.py
   └─ Read local Codex/Antigravity/Claude Code logs → match threads via M1 (--instance) & M2 (committed request_id)
      → inherit across subagent/guardian/swarm trees → slice by time_slice_v1 → preview or --apply idempotently
```

### Module Summary

| Module | Responsibility |
|---|---|
| [execute.py](execute.py) & [batch_dispatch.py](batch_dispatch.py) | Single-action and atomic same-stream `--batch` execution, post-commit handout/close hooks, and structured error wrapping. |
| [context.py](context.py), [context_teach.py](context_teach.py), [context_maintain.py](context_maintain.py), [state_queries.py](state_queries.py) | Entry-routed snapshot recovery, textbook Scope readiness checks, and single-snapshot working-set queries. |
| [classroom_reply.py](classroom_reply.py), [navigation.py](navigation.py), [prepare_slice.py](prepare_slice.py), [close_preparation.py](close_preparation.py), [registry.py](registry.py) | `classroom-reply` 3-line pointer cards & quiet-pause replies, compact gate pointers, `chat_delivery_floor` reminders, read-only subagent slices, and activity close preparation. |
| [host_usage.py](host_usage.py), [host_usage_codex.py](host_usage_codex.py), [host_usage_antigravity.py](host_usage_antigravity.py), [host_usage_claude.py](host_usage_claude.py), [telemetry.py](telemetry.py) | Passive tri-host token log parsing, two-tier thread matching, recursive role inheritance, `time_slice_v1` attribution, and idempotent `telemetry.jsonl` batch appends. |
| [doctor.py](doctor.py), [doctor_registry.py](doctor_registry.py), [error_dispositions.py](error_dispositions.py), [governance_guard.py](governance_guard.py) | Scoped and `--full` integrity checks, 34-check 4-question semantic registry (`doctor --semantics`), error recovery dispositions, and static contract auditing. |
| [assets.py](assets.py), [cloud.py](cloud.py), [legacy_import.py](legacy_import.py), [issue_recovery.py](issue_recovery.py) | Optional PDF/page-cache inspection, cloud event sync, offline legacy import, and retained issue recovery. |
