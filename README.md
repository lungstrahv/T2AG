# T2AG 0.5.0 — Talk to AI and Grow

**换个对话，接着自己的思路学下去。**

**Pick up your own train of thought in a new chat.**

[中文导览](zh/README.md) · [安装与升级](INSTALL.md) · [English guide](en/README.md) · [Install and upgrade](INSTALL.en.md) · [Release 0.5.0](https://github.com/lungstrahv/T2AG/releases/tag/v0.5.0)

## 昨天那道题，你想到哪一步了？

T2AG 是给长期自学者用的本地学习工具。你可以和 Codex、Claude Code 或 Antigravity 一起读原书、做题、复习。T2AG 把原答、得到的提示和上次停下的位置保存在你的学习文件夹里。换个对话，或换一个能访问同一文件夹的 AI 助手，就能从那里继续。

假设你在算两枚骰子的点数和。昨天你画了一张表，只填了几行就停下了。今天接着做时，可以先看自己填过的几行，想想接下来该怎么数。你可以让 AI 等一等，也可以只请它帮你检查有没有漏掉一种情况。

下次碰到另一道题，你自己想到了列表法。**能看出什么时候适合用这张表，也是一种能力。** 在日常复测里，你可以调出自己保存的方法。评阅会按出题前定好的目标，分别看谁选了方法、哪些条件是你自己想起的，以及你怎样把它用在新题上。正式考试按当场规则执行。

## Where did you leave off yesterday?

T2AG is a local study tool for people who learn with AI agents such as Codex, Claude Code and Antigravity. Work through a book, solve problems and revisit earlier ideas. Your study folder keeps your original answers, the hints you received and your place in the lesson. A new chat or another agent with access to that folder can pick up there.

Suppose you started a table of possible sums for two dice and stopped after a few rows. Today you can look at the rows you filled in and decide how to count the rest. Ask the agent to wait while you think, or ask it to check just one thing, such as whether you missed a case.

A week later, you spot another problem where a table might help. **Recognizing when to use a method is a skill in its own right.** During everyday review, you can bring back a method you saved. Depending on the goals set before the question, feedback can distinguish choosing the method, recalling a condition unaided and applying it to a new problem. Formal exams follow their own rules.

## 一堂课怎么继续 / How a session works

| | 中文 | English |
|---|---|---|
| 续课 · Resume | 用 `resume` 找回停点。上次已经交了答案，就先接着看那份作答。 | Use `resume` to find your place. If an answer is waiting for feedback, start there. |
| 读书 · Read | 教师先核读整讲，再分段准备。你可以沿着同一份讲义读，也可以一步步问答。 | The agent reviews the whole lesson before preparing it in sections. Follow one handout or work through it in dialogue. |
| 交答 · Respond | 上一道的订正和下一道的答案可以一起交。每题按各自的题面和判据评阅。 | Send a correction and a new answer together. Each stays linked to its own question and criteria. |
| 复习 · Review | 根据后来的作答决定哪些内容还值得复测。熟练后可以请教师少给提示。 | Later work helps determine what still needs practice. As you gain confidence, tell your agent to ease off and try a step on your own. |

课外阅读也可以按书保存位置、批注和问题。用 `notebook` 生成 Markdown 笔记本，回看讲义、作答和自己的方法。你可以要求停用某种方法，保留原来的使用记录。

For independent reading, keep your place, notes and questions for each book. Run `notebook` to browse handouts, answers and methods in Markdown. You can retire a method and keep the record of how you used it.

**记录与隐私。** 学习记录保存在本地，部分内容为明文。把学习目录和备份放在公开仓库之外。AI 助手能读到哪些文件、会把哪些内容发送给模型，取决于你使用的宿主及其权限设置。

**Privacy.** T2AG stores your records locally, including plain text. Keep study folders and backups outside public repositories. Your AI agent and its permissions determine which files it can read and what it sends to a model.

[中文流程图](docs/t2ag-flow.zh.md) · [English flow map](docs/t2ag-flow.en.md)

---

## 文件怎么放 / How It Is Organized

默认安装把个人学习文件夹放在 `t2ag-runtime/instance/`。升级会创建新的运行目录，继续使用原来的学习文件夹。**只要新程序仍在使用旧目录里的数据，就要把旧目录留在原处。** 下图展示的是把学习文件夹单独存放的布局。

日常学习只需要 **Python 3.11+ 标准库**。PDF 渲染和 OKF 导出有各自的可选扩展。

By default, your study folder lives in `t2ag-runtime/instance/`. An upgrade creates a new runtime that still uses the same study folder. **Keep the old directory in place while it holds your active instance.** The diagram shows the optional layout with a separate study folder.

Everyday study uses only the **Python 3.11+ standard library**. PDF rendering and OKF export have optional dependencies.

```text
你的工作区 / Your Workspace
├─ T2AG 发行源（本仓库）        源码、文档与打包入口 / Source, docs & packaging root
├─ t2ag-runtime/               安装后的运行环境 / Installed runtime (easy to upgrade side by side)
│  ├─ AGENTS.md                Agent 读取的日常启动说明 / Startup guide read by your AI agent
│  ├─ docs/                    使用手册、流程图与教学协议 / Manuals, flow maps & teaching protocols
│  └─ t2ag_next/               Python 标准库核心包 / Standard-library Python core
└─ instance/                   你的个人学习文件夹 / Your personal study folder (owned by you)
   ├─ _store/                  追加式纯文本账本 / Append-only plain-text ledgers (learning, governance, telemetry)
   ├─ exports/                 讲义、学习记录、理解图谱与实验页 / Handouts, records, atlas & offline labs
   ├─ README.md & memory.md    学习总览与近期记忆 / Human-readable home page & recent study memory
   └─ 10_学生 .. 90_治理记录/   九大 Markdown 笔记本目录 / Nine Markdown notebook folders (10_student .. 90_governance_records)
```

当前版本使用 Journal v4、checker 2、rules10。首次规则 10 写入（包括治理登记）前会启用 `t2ag.instance-layout.v3` 保护，旧程序不能接手后续写入。只有双方均无新增记录且旧程序与原实例仍兼容时才可直接回退。已有增量时保全最新完整实例，用兼容规则 10 的程序恢复，勿以旧备份覆盖。个人实例及备份含明文私有数据，请限制访问并与公开源码分开管理。详见安装指南的[升级与备份](INSTALL.md#upgrade-backup)。

This version uses Journal v4, checker 2 and rules10. Before the first rules 10 write, including a governance registration, it enables `t2ag.instance-layout.v3` protection. Older programs cannot take over subsequent writes. Return directly to the original pair only when neither side has new records and the old program still supports that instance. After any new records, preserve the latest complete instance and recover with a rules 10 compatible program, without overwriting it with an old backup. Restrict access to instances and backups because they contain private data in plain text. Keep them separate from the public source tree. See [upgrade and backup guidance](INSTALL.en.md#upgrade-backup).

---

## 快速体验 / Quick Start

需要 **Python 3.11+**。安装时显式选一下语言（`zh` 或 `en`），并给运行环境挑一个新的目标目录名：

Requires **Python 3.11+**. Choose `zh` or `en` explicitly during installation and point to a fresh directory path:

```console
# 1. Build, verify, and install into a fresh runtime directory (use --language en or --language zh)
python -B -m t2ag_next package . ../t2ag-0.5.0.zip
python -B -m t2ag_next package-verify ../t2ag-0.5.0.zip
python -B -m t2ag_next install ../t2ag-0.5.0.zip ../t2ag-runtime --language en
```

进入装好的 `../t2ag-runtime`，生成可读笔记本并查看首页状态 / Enter `../t2ag-runtime`, build your readable notebook, and verify the instance:

```console
cd ../t2ag-runtime
python -B -m t2ag_next home
python -B -m t2ag_next notebook
python -B -m t2ag_next state --write
python -B -m t2ag_next doctor --full
```

之后把你的 AI Agent（Codex / Claude Code / Antigravity）打开在 `../t2ag-runtime` 目录里，它会按 `AGENTS.md` 引导你建立第一份学习档案和课程计划。关于 Windows PowerShell / macOS / Linux 的详细步骤、独立存放个人目录、备份与升级方法，请看 [`INSTALL.md`](INSTALL.md)。

Then open your AI agent (Codex, Claude Code, or Antigravity) inside `../t2ag-runtime`; it follows `AGENTS.md` to walk you through your profile and first study plan. For Windows PowerShell and macOS/Linux steps, standalone instance paths, backups, and safe upgrades, see [`INSTALL.en.md`](INSTALL.en.md).

---

## 深入阅读 / Documentation & Internals

如果你想了解更细的目录结构、日常命令，或者像白盒一样看清代码底下每一步是怎么运转的，可以顺着这里往下读（Explore the full guides, flow maps, and white-box internals below）：

| 文档 / Document | 中文说明 | English Description |
|---|---|---|
| [`zh/README.md`](zh/README.md) | 中文完整导览：目录结构、两种上课节奏与日常命令 | Full Chinese guide to layout, study modes & daily CLI |
| [`en/README.md`](en/README.md) | 英文对等导览 | Full English guide with structural parity |
| [`INSTALL.md`](INSTALL.md) / [`INSTALL.en.md`](INSTALL.en.md) | 安装、独立实例目录、备份与版本升级 | Installation, standalone instance, backup & upgrade |
| [`docs/user-guide.zh.md`](docs/user-guide.zh.md) / [`en`](docs/user-guide.en.md) | 完整使用手册 | Complete user manual |
| [`docs/t2ag-flow.zh.md`](docs/t2ag-flow.zh.md) / [`en`](docs/t2ag-flow.en.md) | 全链路流程图（恢复、上课、抽查、账本、Token 统计） | End-to-end ASCII flow maps |
| [`docs/structure.md`](docs/structure.md) / [`en`](docs/structure.en.md) | 功能与运行结构说明 | Runtime & capability structure |
| [`docs/instance-layout.md`](docs/instance-layout.md) / [`en`](docs/instance-layout.en.md) | 个人实例九大目录说明 | Personal instance directory layout |
| [`docs/english-walkthrough.md`](docs/english-walkthrough.md) | 从头到尾可跟着跑的英文示例演练 | End-to-end synthetic English walkthrough |

### 源码包导读 / Source Package Guides

五个源码子包各自都有中英双语导读（Each of the five subpackages has its own bilingual white-box guide）：

- [`t2ag_next/core/README.md`](t2ag_next/core/README.md) — 追加式账本、检查点、文件锁与三链存储 / Append-only three-stream ledger, checkpoints & writer locks
- [`t2ag_next/domains/README.md`](t2ag_next/domains/README.md) — 课程、复测、计划、学生档案与规则 10 校验 / Pure planners and `rules10` gates for courses, retests, plans & rules
- [`t2ag_next/service/README.md`](t2ag_next/service/README.md) — 事务提交、会话恢复、`doctor` 自检与三宿主 Token 归因 / Transaction execution, recovery, `doctor` & tri-host token attribution
- [`t2ag_next/projections/README.md`](t2ag_next/projections/README.md) — 可读 Markdown 笔记本、讲义同步、理解图谱与离线实验导出 / Readable notebooks, handout sync, comprehension atlas & offline labs
- [`t2ag_next/guides/README.md`](t2ag_next/guides/README.md) — 14 项内建学习技能、工作流与动作目录 / 14 built-in skills, workflows & action request catalog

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

<details>
<summary>Read the Author's Preface in English</summary>

> This system has no coercive power, and should not have any. An agent can be talked into loosening its grip; files can be rewritten. Honestly: the student always has root, just as nobody can force you to walk into a gym.
>
> It exists for one small reason — a student's small plea: that a tired person, on the days they doubt themselves, still has something trustworthy nearby, such as the rules they themselves once set and kept.
>
> The machine here is responsible for only two things: lowering the price, and leaving a trace. Lowering the price means shrinking "beginning" to its smallest form: the next step was already written when the last one ended, so on the hardest days it can be five minutes, or even just lifting one finger. Leaving a trace means turning "your actions produced results" into an account you can check every day. The contract is re-signed by the student daily: renew, or walk into the ceremony and amend the terms.
>
> So self-discipline here is not a personality trait, still less an unbridgeable neurological deficit. It is only this: today, do you or do you not perform the one action that has already been shrunk very small. The system never asks you to become a disciplined person. It only makes "doing" easy, and then lets the ledger remember how many times you have already done it — proving to you that a person can get better.
>
> What this system optimizes is not task throughput but the state of a human being. Older productivity tools assume an operator of constant state, infinite patience, and no self-doubt. Every page of this system assumes the operator gets tired, wants to quit, and was humiliated by a hard proof last week. That assumption is not pessimism; it rests on a simple belief: state is the matrix of ability. Someone in poor state can barely finish old problems assigned by others. Someone in good state not only learns faster but begins to ask questions they could not previously ask. And once you begin asking, the positive feedback loop has started.
>
> In this era, as AI becomes capable of everything, the anxiety of not being needed appears like a dark cloud on the horizon of people's minds. But even if the machine clusters no longer need you, no longer need most individuals to create value, we humans choose to act simply because we want to. We may advance to any step, and we may stop at any time, because we want to.
>
> Now, let us try once more.
>
> yours sincerely, mikp from t2ac

> **Preface discipline**: The preface is maintained alongside the product documentation. When system behavior changes, the corresponding sentence changes with it — the preface is a promise to the reader, and a promise is not allowed to expire.

</details>

---

## 许可证 / Licensing

- **运行源码、配置与机器可读契约 / Code & machine contracts**：[Apache License 2.0](LICENSE)
- **指南、协议、内建教师模板与散文文书 / Prose & documentation**：[CC BY-SA 4.0](LICENSE-DOCS.md)
- **路径划分与署名声明 / Boundaries & attribution**：[`LICENSING.md`](LICENSING.md) · [`NOTICE`](NOTICE)
