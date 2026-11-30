# T2AG 0.3.4 — Talk to AI and Grow

> **考你而不是替你答的本地双语 AI 学习与自治运行时 / A Local Bilingual AI Learning & Self-Governance Runtime**
>
> **中文导览**：[`zh/README.md`](zh/README.md) · **English Guide**: [`en/README.md`](en/README.md) · **安装与升级 / Install & Upgrade**: [`INSTALL.md`](INSTALL.md)
> **白盒全链路图谱 / System Flows**：[中文全景图](docs/t2ag-flow.zh.md) · [English Flow Map](docs/t2ag-flow.en.md)

---

## 这是什么 / What T2AG Is

**T2AG（Talk to AI and Grow）** 是一套运行在本地、面向长期自学者与 AI 编程/对话宿主（Codex、Claude Code、Antigravity 等）的**白盒学习运行时**。

与直接替你吐出整页标准答案的问答聊天不同，T2AG 让 AI 成为守纪律的讲师与陪练：**切块精读原书、先停下等你给思路、按既定判据核对作答、把错题留进课首抽查闭环，并把每一次真实决策写进归你所有的本地纯文本账本。** 换对话、换模型、甚至换宿主时，下一位 Agent 都能用一条 `resume` 命令从精确停点继续，无需从头复述，也不会篡改你的历史原答。

**T2AG (Talk to AI and Grow)** is a local, whitebox learning runtime built for long-horizon learners working alongside AI agents (Codex, Claude Code, Antigravity, and others).

Instead of dumping full solutions in a chat window, T2AG turns an AI agent into a disciplined tutor: **reading primary sources in bounded scopes, pausing at examples so you think first, grading against explicit rubrics, routing mistakes into spaced retests, and recording every verified step in append-only local plain-text journals that you own.** Across sessions, models, or hosts, a single `resume` command restores your exact stopping point without losing original answers or inventing consent.

---

## 核心理念 / Core Principles

1. **学生始终拥有 `root` 权限 / Learner Sovereignty**
   继续推进的许可（permission to continue）、单题作答表现（performance evidence）与长期掌握（longitudinal verification）彼此独立；Agent 记录实际发生的事，绝不替学生伪造确认。
2. **降价与留痕 / Lowering Friction & Keeping Traceable Facts**
   把“开始学习”的阻力缩到最小——下一步在上一次停课时就已写好；把“今天做过的事”留在追加式账本（JSONL）里，所有人类阅读页均可从账本确定性重建。
3. **程序与个人数据彻底物理分离 / Strict Runtime–Instance Separation**
   公开发行源与运行程序（`runtime/`）不含任何个人数据或教材；你的学习记录、讲义与错题保存在独立的个人实例（`instance/`）中，升级程序绝不覆盖学习增量。
4. **纯标准库零第三方运行依赖 / Pure Python Standard Library Core**
   Python 3.11+ 标准库即可完整运行全部课堂教学、三链账本、可读笔记本投影、全仓自检（`doctor`）与净室打包验证；仅在需要 PDF 页面渲染（`pdf`）或 OKF YAML 导出校验（`okf`）时按需启用可选扩展。

---

## 0.3.4 架构全景 / Architecture Panorama

```text
+-----------------------------------------------------------------------------------+
|                        Learner + AI Agent Host (Codex / Claude / Antigravity)     |
|     Natural dialogue in chat  <--->  Explicit CLI (`python -m t2ag_next ...`)     |
+-----------------------------------------+-----------------------------------------+
                                          |
                 +------------------------+------------------------+
                 v                                                 v
+----------------------------------------+       +----------------------------------+
|  Installed Runtime (`runtime/`)        |       |  Personal Instance (`instance/`) |
|  Stateless, replaceable, verifiable    |       |  Owned by learner, never shipped |
|                                        |       |                                  |
|  AGENTS.md + docs/entry-*.md           |       |  _store/ (1 Main + 2 Side Chains)|
|  t2ag_next/                            |       |   |- transactions.jsonl (Learn)  |
|   |- core/        (Journal v4, locks)  |       |   |- governance.jsonl   (Rules)  |
|   |- domains/     (Course, student...) |       |   `- telemetry.jsonl    (Tokens) |
|   |- service/     (Execute, doctor,    |       |                                  |
|   |                host_usage,         |       |  exports/<course>/               |
|   |                doctor_registry)    |       |   |- comprehension_atlas.html    |
|   |- projections/ (Views, lesson_log,  |       |   `- <lesson>/                   |
|   |                resume_floor,       |       |      |- teaching_log.md          |
|   |                lab_atlas,          |       |      |- learning_record.md       |
|   |                comprehension_ruler)|       |      `- labs/*.html (Fold Atlas) |
|   `- guides/      (14 skills, actions) |       |                                  |
|  installation.json (binds instance)    |       |  README.md, memory.md            |
+----------------------------------------+       |  10_学生..90_治理记录 (zh)        |
                                                 |  10_student..90_governance_...   |
                                                 +----------------------------------+
```

### 0.3.4 关键能力演进 / Key Capabilities in 0.3.4

- **三宿主被动 Token 归因（`time_slice_v1`）**：`host-usage` 在 Codex 与 Antigravity 之外新增 Claude Code（`~/.claude/projects` JSONL + `message.id` 去重）适配器，`--host {codex,antigravity,claude,all}` 默认只读预览、传入 `--apply` 才幂等写入 `telemetry.jsonl`，全程不打扰正常教学。
- **科学仿真双栏 Fold Atlas 与先盲猜硬门（`lab-export`）**：里程碑科学论证强检「先提交归因学生盲猜（`PREDICTION_REQUIRED`）→ 守恒/不变量残差校验（`INVARIANT_CHECK_FAILED`）→ 零外链纯离线双栏 Fold Atlas HTML 导出（`EXTERNAL_ASSET_FORBIDDEN`）」；同时提供 `criterion.subparts` 拆步评分。
- **四维理解细度标尺与课程图谱（`comprehension-atlas`）**：以不折叠总分的四维向量 `[unpack_premise, boundary_counterexample, refute_specious, delayed_retention]` 只读核验理解深度，显式标记「判对独立但边界未探测（`fluent_terse_unprobed_boundary`）」，输出课程 `README.md` 摘要表与单文件交互图谱。
- **可审计诊断语义、长篇阅读旁路与防错复测保护**：`doctor --semantics` 覆盖 34 项诊断码 / 13 族的 4 问语义登记表并内联进治理总页；`ar-annotation` 安全维护 `AR-NNNN.annotation.md` 旁路批注且在 `notebook` 重建中受保护不被误删；强化正式复测变式去重与复测槽位完整性预检，并明确宿主工作记忆与学习者记录主权的物理边界。
- **课堂底线、三链账本与去乱码可读视图（继承自 `0.3.3`）**：保持 `Journal v4 / checker 2 / CURRENT = 6 (rules6)`、`handout_guided` / `stepwise_qa` 双模式、`resume_floor`、`source-edition-check`、`session.close` 停课局部刷新与 UTF-8 Readable GFM links。

---

## 快速导航 / Quick Navigation

| 入口 / Entry | 中文说明 | English Description |
|---|---|---|
| [`INSTALL.md`](INSTALL.md) | 跨平台净室安装、初始化、配对备份与升级指南 | Cross-platform cleanroom install, init, backup & upgrade guide |
| [`zh/README.md`](zh/README.md) | 中文完整导览：三层结构、九大实例域、双课堂模式与日常命令 | Complete Chinese overview of architecture, instance domains & CLI |
| [`en/README.md`](en/README.md) | 英文对等完整导览 | Complete English overview with full structural parity |
| [`docs/t2ag-flow.zh.md`](docs/t2ag-flow.zh.md) / [`en`](docs/t2ag-flow.en.md) | 全链路字符流程图谱（恢复、上课、抽查、三链、Token 归因） | End-to-end ASCII flowcharts (recovery, teaching, retests, 3-chain, tokens) |
| [`docs/user-guide.zh.md`](docs/user-guide.zh.md) / [`en`](docs/user-guide.en.md) | 完整用户操作手册 | Complete user operating manual |
| [`docs/structure.md`](docs/structure.md) / [`en`](docs/structure.en.md) | 运行时与功能结构说明 | Runtime & capability structure reference |
| [`docs/instance-layout.md`](docs/instance-layout.md) / [`en`](docs/instance-layout.en.md) | 个人实例九大域目录布局说明 | Personal instance 9-domain directory layout |
| [`docs/english-walkthrough.md`](docs/english-walkthrough.md) | 纯合成材料端到端英文命令演示 | Synthetic end-to-end command walkthrough |

### 白盒源码包导读 / Whitebox Package Guides

- [`t2ag_next/core/README.md`](t2ag_next/core/README.md) — 追加式账本（`Journal v4`）、检查点、原子锁与三链物理布局 / Append-only journal, checkpoints, locks & 3-chain storage
- [`t2ag_next/domains/README.md`](t2ag_next/domains/README.md) — 学生、教师、学习计划、课程教学、复测与治理领域规则 / Pure domain planners & invariants
- [`t2ag_next/service/README.md`](t2ag_next/service/README.md) — 事务提交编排、`doctor` 体检（含 34 项 4 问语义登记）、迁移导入与三宿主 Token 采集 / Execution orchestration, Doctor & tri-host usage
- [`t2ag_next/projections/README.md`](t2ag_next/projections/README.md) — 九大域可读笔记本、讲义分层、离线 Fold Atlas 实验、四维理解标尺与 AR 旁路批注 / Readable notebooks, Fold Atlas labs & 4D ruler
- [`t2ag_next/guides/README.md`](t2ag_next/guides/README.md) — 14 项内建技能、任务短回路（`workflow`）、动作目录与离线 Token 估算 / Built-in skills, workflows & action catalog

---

## 30 秒净室快速体验 / 30-Second Cleanroom Quickstart

要求 **Python 3.11+**（核心功能仅使用 Python 标准库，零第三方安装依赖）。
安装前必须明确选择语言（`zh` 或 `en`，**无默认语言 / no default language**），且目标路径必须尚不存在：

Requires **Python 3.11+** (standard library only for all core operations). Explicitly choose `zh` or `en` (**there is no default language**), and choose unused destination paths:

```console
python -B -m t2ag_next package . ../t2ag-0.3.4.zip
python -B -m t2ag_next package-verify ../t2ag-0.3.4.zip
python -B -m t2ag_next install ../t2ag-0.3.4.zip ../t2ag-runtime --language zh
```

进入新安装的 `../t2ag-runtime` 目录（英文请将 `--language zh` 换为 `--language en`）：
Enter `../t2ag-runtime` (replace `zh` with `en` for an English edition):

```console
cd ../t2ag-runtime
python -B -m t2ag_next home
python -B -m t2ag_next notebook
python -B -m t2ag_next doctor --full
```

完整 Windows PowerShell / macOS / Linux 安装、独立实例绑定、停课备份与版本升级步骤见 [`INSTALL.md`](INSTALL.md)。

---

## 序 / Author's Preface

> 本系统没有强制力，也不该有。agent 可以被说服松绑，文件可以被改写。诚实地说，学生始终拥有 root 权限，正如没有人能强迫你走进健身房。
>
> 它存在的原因，只是一个学生小小的祈求：让一个疲惫的人，在怀疑自己的时候仍然有些可信的东西，比如过去自己规定并执行的规则。
>
> 机器在其中只负责两件事：降价与留痕。降价，是把“开始”缩到最小：下一步在上一次结束时就已写好，最难的日子里，可以只是坚持五分钟，甚至只是抬起一根手指。留痕，是把“你的行为产生了结果”变成每天可查的账。合同由学生每天重新签：续约，或走进仪式修改条款。
>
> 所以自律在这里不是人格特质，更不是一种难以跨越的神经结构缺陷。它只是：今天，做不做那个已经被缩到很小的动作。系统从不要求你成为自律的人，它只是让“做”变得容易，再让账本记住你已经做过多少次，以此向你证明，一个人有变得更好的可能。Fable 对此的概括我很喜欢：账本空着的日子，靠结构性的善意垫底，账本厚起来之后，信任自己发工资。
>
> 这套系统优化的不是任务吞吐，而是人的状态。以往的效率工具假设操作者状态恒定、无限耐心、从不自我怀疑；这套系统的每一页都假设操作者会疲惫、会想放弃、上周刚被一道困难的证明题羞辱过。这样做假设并非出于悲观，而是出于一个简单的相信：状态是能力的母体。状态差的人只能勉强完成别人布置的旧题；状态好的人不仅掌握得更快，还会开始问出自己以前问不出的问题。而一旦开始发问，就启动了正反馈的循环。
>
> 在这个时代，AI 变得无所不能，不被需要的焦虑，就像一片乌云出现在人们心中的地平线。但是，即使机器集群不再需要你、不再需要大部分个体创造价值，我们人，选择去做，也只是因为自己想做。我们可以前进到任何一步，也可以随时停止，因为我们想。
>
> 现在，让我们再试一次。
>
> yours sincerely, mikp from t2ac

> **序言纪律**：序言随本系统的产品文书一起维护。系统功能变动时，对应句子同步修——序言是对读者的承诺，承诺不许过期。

---

## 许可证 / Licensing

- **运行源码、配置与机器可读契约 / Code & machine contracts**：[Apache License 2.0](LICENSE)
- **指南、协议、内建教师模板与散文文书 / Prose & documentation**：[CC BY-SA 4.0](LICENSE-DOCS.md)
- **路径划分与署名声明 / Boundaries & attribution**：[`LICENSING.md`](LICENSING.md) · [`NOTICE`](NOTICE)
