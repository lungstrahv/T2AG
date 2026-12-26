# `t2ag_next/core` — 三链账本、只读原件仓与存储内核 / Three-Stream Journal & Storage Kernel

[返回源码总入口 / Back to Package Root](../../README.md) · [中文全景流程图](../../docs/t2ag-flow.zh.md) · [English Flow Atlas](../../docs/t2ag-flow.en.md) · 同级子包：[domains](../domains/README.md) · [service](../service/README.md) · [projections](../projections/README.md) · [guides](../guides/README.md)

---

## 中文导览

> **这里放什么**：T2AG 最底层的持久化与安全基元——追加式哈希链（`Journal v4`）、`1 主 + 2 副` 物理三链路由、内容寻址只读原件仓（`blobs/`）、跨进程实例写锁（`.writer.lock`）、检查点增量重放，以及逻辑实例根与 `_store/` 的布局组织器。
> **谁写・谁读**：仅由上层 [service](../service/README.md) 在提交事务、恢复状态或离线整理时调用；本包不认识具体教学门或课程业务，只对「字节落没落盘、哈希连没连上、路径安不安全」负责。
> **什么时候来这里**：想弄清「我的学习记录究竟存在哪几个文件里、为什么改阅读页不会丢进度、断电写坏最后一行怎么恢复、多链账本是怎么拆开的」时来这里。

### 程序在这里干什么

当你提交一次答题、登记一条规则或导入一批 Token 遥测时，`core` 负责把内存里的变更安全变成磁盘上可验证、不可篡改的历史链条，并在下次读取时从检查点快速还原：

```text
● 上层请求读取或提交（传入逻辑实例根 instance/，禁止直接传 _store/）
│
▼ instance_layout.resolve(instance)
│  ├─ 校验路径不含符号链接或目录联接（防越界）
│  ├─ 读取 instance.json 布局标记，定位内部存储目录 instance/_store/
│  └─ 按动作/对象类别路由到对应物理流（streams.json）：
│     ├─ 学习与课堂事实 ──► _store/transactions.jsonl（主链，配合 state.json 检查点）
│     ├─ 系统规则与维护 ──► _store/governance.jsonl  （治理副链，配合 governance.state.json）
│     └─ Token 观测跨度 ──► _store/telemetry.jsonl   （遥测副链，纯追加，绝不混入学习状态）
│
◇ 读取路径（read_state / validate）？
│  ├─ 命中有效检查点 state.json ─→ 校验链头摘要后，仅增量重放检查点之后的新增记录
│  └─ 无检查点或全量校验       ─→ 从第 1 条创世记录顺序校验 SHA-256 前后哈希链与 checker 2 规则摘要
│
▼ 写入路径（append / commit）
├─ 获取实例根写锁 .writer.lock（有界等待，防并发交错写坏）
├─ 若含新教材/手写图片原件 ─→ 计算 SHA-256 存入 _store/blobs/<sha256> 并立即设为只读权限
├─ 按 request_id 检查是否已提交：若同一请求重试则直接幂等返回原回执，绝不重复记账
├─ 组装 Journal v4 记录（含 sequence、prev_hash、rules 版本、runtime 版本与对象变更 effects）
├─ 写入对应 .jsonl 并执行 flush + os.fsync 落盘，随后刷新派生状态检查点
└─ 释放写锁，返回持久化回执
◉ 磁盘事实闭合（若尾部因断电出现半行残片，拒绝静默跳过，交由 repair-tail 先备份再截断）
```

### 模块职责表

| 模块文件 | 核心职责（白盒说明） |
|---|---|
| [journal.py](journal.py) | `Journal` 主类：维护 `v1–v4` 哈希链顺序校验、`.writer.lock` 互斥锁、`request_id` 幂等重放、检查点增量读取、残尾检测（`JOURNAL_TORN`）及只读内容寻址 `blobs/`。 |
| [instance_layout.py](instance_layout.py) | 解析逻辑实例根与 `_store/` 物理存储边界；维护 `transactions` / `governance` / `telemetry` 三链流路由与离线可逆整理（`organize --write`）。 |
| [dualchain_migration.py](dualchain_migration.py) | 新实例三链创世初始化（`initialize_instance`），以及将历史单链账本保全拆分为 `1 主 + 2 副` 并封存 `legacy-transactions.jsonl` 的离线确定性拆链器。 |
| [model.py](model.py) | 全仓共用的轻量语义基元：`DomainError` 结构化异常、`require` 断言、严格 JSON 解析及带乐观锁版本号的对象读写辅助函数（零磁盘 I/O）。 |
| [digests.py](digests.py) | 规范化 JSON 的确定性 SHA-256 摘要计算，供账本链、规则表与发行包清单共用。 |
| [staging.py](staging.py) | 在目标父目录创建带访问控制的安全暂存目录，配合原子改名完成文件或安装发布，杜绝半成品暴露。 |
| [paths.py](paths.py) | 阅读面与导出路径的纯路径检查（拒绝符号链接、重解析点与目录逃逸）。 |
| [localization.py](localization.py) | 解析当前命令的展示语言（显式 `--language` > 学生档案 `language` > 默认回退），绝不改写已存事实。 |
| [anki_config.py](anki_config.py) | 逻辑实例根 `anki-decks.json` 牌组配置读写与升级保留（新实例默认 `T2AG Inbox` 与 `T2AG Roots`）。 |

---

## English Guide

> **What lives here**: The lowest-level persistence and safety primitives of T2AG — the hash-linked append-only journal (`Journal v4`), `1 primary + 2 auxiliary` physical stream routing, read-only content-addressed `blobs/`, the `.writer.lock` mutex, checkpoint-accelerated replay, and the `instance/` vs `_store/` layout resolver.
> **Who writes & reads**: Called exclusively by [service](../service/README.md) during commits, snapshot reads, and offline maintenance. `core` knows nothing about classroom pedagogy; it guarantees byte durability, hash-chain integrity, and path safety.
> **When to come here**: Come here when you want to see exactly which files hold your learning history, how checkpoint replay stays fast, how torn tails are detected safely, or how the three streams stay physically isolated.

### What the Program Does Here

```text
● Service requests a snapshot read or durable commit (always passing logical root instance/)
│
▼ instance_layout.resolve(instance)
│  ├─ Reject symlinks / reparse junctions along the path
│  ├─ Inspect instance.json and map machine storage to instance/_store/
│  └─ Route by stream contract (streams.json):
│     ├─ Learning & classroom state ──► _store/transactions.jsonl (+ state.json checkpoint)
│     ├─ Custom rules & maintenance ──► _store/governance.jsonl   (+ governance.state.json)
│     └─ Passive/active token spans ──► _store/telemetry.jsonl    (append-only; never mutates state)
│
◇ Read or Commit?
├─ Read   ─→ Verify checkpoint anchor against chain head → replay only new trailing entries
└─ Commit ─→ Acquire .writer.lock → store new blobs read-only by SHA-256 → deduplicate request_id
             → append Journal v4 record (checker 2, rules11) + fsync → refresh checkpoint
◉ Return verified snapshot or durable commit receipt
```

### Module Inventory

| Module | Responsibility |
|---|---|
| [journal.py](journal.py) | Hash-linked `Journal` (`v1–v4` reader, `v4` writer), `.writer.lock`, `request_id` idempotence, incremental checkpoint replay, torn-tail detection, and read-only `blobs/`. |
| [instance_layout.py](instance_layout.py) | Logical root validation, `_store/` resolution, three-stream routing (`transactions`, `governance`, `telemetry`), and reversible `organize`. |
| [dualchain_migration.py](dualchain_migration.py) | Three-stream genesis initialization and deterministic offline split from legacy single-stream logs (`legacy-transactions.jsonl` preserved byte-for-byte). |
| [model.py](model.py) | Pure semantic helpers: `DomainError`, `require`, strict JSON parsing, and versioned entity helpers with zero I/O. |
| [digests.py](digests.py) | Canonical JSON SHA-256 digests shared across journals, action registries, and package manifests. |
| [staging.py](staging.py) | Safe sibling staging directory creation for atomic publish/rename workflows. |
| [paths.py](paths.py) | Symlink- and traversal-safe path validation for derived views and exports. |
| [localization.py](localization.py) | Display-language resolution (`--language` override vs `student/current.language`) without mutating stored prose. |
| [anki_config.py](anki_config.py) | Sidecar `anki-decks.json` reader/writer preserving existing decks on upgrade (`T2AG Inbox` / `T2AG Roots` defaults). |
