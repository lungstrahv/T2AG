# T2AG 0.5.2 中文导览

> 返回总入口：[`../README.md`](../README.md) · 安装与升级：[`../INSTALL.md`](../INSTALL.md) · English Guide：[`../en/README.md`](../en/README.md)
> 流程图谱：[`../docs/t2ag-flow.zh.md`](../docs/t2ag-flow.zh.md) · 完整使用手册：[`../docs/user-guide.zh.md`](../docs/user-guide.zh.md)

**翻开上次没读完的书，或接着做那道只写了一半的题。** T2AG 把学习位置、原答和提示保存在本地。只要让新的 AI 助手访问同一个学习文件夹，就可以在新对话里接着学。

比如，你昨天想用一张表列出两枚骰子的所有点数组合。今天可以请助手调出上次的作答，先让你自己填完。若还不确定有没有漏项，再请它检查表中的一行。以后遇到新题，你也可以主动找回存过的列表法，试着自己判断这次是否适用。

- **读教材时**，可以一段段跟着讲义走，也可以改用问答。读课外书时，每本书都能单独保存进度。
- **交作业时**，可以在一条消息里订正旧题、回答新题。每份回答都能追溯到原题和当时的要求。
- **日常复测时**，主动选用方法、独立回忆条件和实际应用可以分别评价。正式考试按当场规则处理查阅请求。

先看[安装说明](../INSTALL.md)。升级前请先备份原程序和完整学习目录。记录与备份可能包含明文，请放在公开仓库之外。

---

## 1. 你的学习记录存在哪里

默认安装会把学习文件夹建在 `t2ag-runtime/instance/`。升级时，程序会新建运行目录，继续使用原来的学习文件夹。请查看新 `installation.json` 里的 `instance_path`。**如果它仍指向旧运行目录内的学习文件夹，就要把旧目录留在原处。**

也可以[单独存放学习文件夹](../INSTALL.md#bind-instance)，如下图所示。

```text
<你的工作目录>/
├─ t2ag-release-source/       [1. 发行源仓库] 克隆或下载的代码，用来打包和安装
├─ t2ag-runtime/              [2. 运行环境]   由 install 生成，可并存多个版本
│  ├─ AGENTS.md               Agent 每次打开目录时读取的启动说明
│  ├─ installation.json       记录所选语言（zh）以及绑定的个人学习目录位置
│  ├─ docs/                   使用手册、流程图、教学协议与默认教师模板
│  └─ t2ag_next/              Python 标准库运行时（零第三方核心依赖）
└─ my-learning-instance/      [3. 个人学习目录] 归你所有，放着所有学习记录与阅读页
   ├─ _store/                 追加式纯文本账本（学习、治理、Token 记录）与原件
   ├─ exports/                每门课、每次课的讲义、学习记录、实验页与理解图谱
   ├─ README.md & memory.md   打开就能看的总导航与近期学习记忆
   └─ 10_学生 .. 90_治理记录/   九个分类清晰的 Markdown 笔记本目录
```

- 绑定已有学习文件夹前，先核对实例语言和 `instance_id`。
- **安装时显式选语言**：安装或初始化时通过 `--language zh`（或 `--language en`）确定目录与界面语言，不靠系统环境猜测。

---

## 2. 你的个人笔记本里有什么（`10_学生` ～ `90_治理记录`）

运行 `notebook` 后，T2AG 会把账本里的学习记录整理成一套可以直接用任意 Markdown 编辑器打开看的文件夹（中文文件名和链接都保持原样可读）：

| 目录 | 里面放什么 |
|---|---|
| `10_学生/` | 你的学习档案、个人偏好与禁忌、在读的书（`阅读/`）和长期实践（`持续实践_EG/`） |
| `20_教师/` | 默认教师风格（`T001`）、你微调过的个性化规则（`overlay`）以及每门课对应的老师 |
| `30_学习计划/` | 你的时间与学习条件、培养方案、计划草案和历次确认过的学习计划 |
| `40_课程/` | 每门课的主页（`README.md`）、知识关系图、各次课的讲义入口、练习与错题台账 |
| `50_技能与规则/` | 14 项内建学习流程的速查摘要，以及你自己添过的自定义规则 |
| `60_复利/` | 跨课程攒下来的想法、反思、方法、关键推理和使用反馈 |
| `70_资料/` | 导入教材的元数据、页码对应关系和参考资料索引 |
| `80_跨项目接口/` | 外部系统只读检查与跨项目数据交换说明 |
| `90_治理记录/` | 使用中记下的问题单、维护记录与变更日志 |

> **手写笔记放在哪里**　停课时，程序先保存停点和时长，再刷新根目录的 `README.md` 和 `memory.md`。若关联了课程，还会刷新课程总目录和该课主页。目标页出现手改冲突时，程序会停下刷新、保留原稿，停课记录已经保存。
>
> 请把个人笔记另存。运行全量 `notebook` 会重建只读摘要 `memory/host-profile.md`，覆盖写在里面的内容。

---

## 3. 两种上课节奏，和几个顺手的小约定

不同内容适合不同的学法。在同一套记账方式下，每门课或每一小块内容都可以按需要切换两种节奏：

1. **讲义导读（`handout_guided`）**
   适合顺着原书精讲概念、拆解定理。AI 会先把这一小块的讲义写进固定的 `exports/<course>/<lesson>/teaching_log.md`，聊天窗口里只留简短的三行——指向讲义具体行号的链接、一句话路标、和一个当前要思考的小问题，不用在对话里翻几屏长文。课上有价值的追问，也可以顺手同步回讲义的对应位置。
2. **逐步问答（`stepwise_qa`）**
   适合做习题、自己摸索证明思路，或者课首抽查，按一问一答的步子慢慢推。

为了不让 AI 在课上跑偏，日常上课默认带着几项贴近自学者习惯的约定：

- **带着你的偏好开课**：每次 `resume <course>` 都会把你置顶的个人偏好、教师核心约定和当前这一块的核对标准一起交给 Agent，不用每次换窗口重新叮嘱。
- **换新对话先接上话头**：在新的聊天窗口继续一节没上完的课，Agent 会先看清前面已经学完的块和停点，用两三句话帮你回忆上次学到哪、为什么先抽查某道旧题，再往下问。
- **先核对原书版次**：当教材页面同时有整理好的文字和扫描原图时，切块备课前会先对照两边的小节标题、例题编号和定理顺序（`source-edition-check`），尽量避免漏题或看串页码。
- **你说“我思考一下”，它就真的停下来**：表示想自己想想时，Agent 会安静等着，不给提示、不接着追问，也不急着替你记进度。

课堂之外，你也能请 Agent 记录阅读、长期实践的真实尝试和反思。隔一段时间，用笔记本找回方法及其使用反馈，自己决定是否适合今天的任务。若已练熟某个方法，可以明确要求少提醒，把下一次尝试留给自己独立完成。以后决定不用了，可以请 Agent 撤下方法，之前的记录仍可查阅。

---

## 4. 背后的纯文本账本

`_store/` 目录下放着三份按时间追加的 JSONL 纯文本文件，各记各的，互相不打架：

- **`transactions.jsonl`（学习记录）**：建档、学习计划、备课、上课、作答、错题复测和每次停课，按顺序追加保存，改判或补充也只追加新记录，留着你当时的原答和想法。
- **`governance.jsonl`（规则与维护）**：记录使用中发现的问题、你给自己定过的学习规则和维护记录。想看看哪些旧规则很久没用到了，可以随时用 `skill --category custom_rule` 只读回看，留不留由你自己决定；同一个问题反复出现时，`doctor` 也会提醒你该补个更稳的做法。
- **`telemetry.jsonl`（Token 记录）**：记录各次课的 Token 消耗，只做补充观察，不会影响正常上课和存盘。

---

## 5. 长期自学的几项工具

除了日常读原书和抽查错题，从 0.3.4 起还提供几个对长期自学者很实用的辅助功能：

- **回看实际 Token 消耗（`host-usage`）**：不用课上自己估，直接只读扫描 Codex、Antigravity 和 Claude Code 的本地会话日志，把和当前学习目录相关的真实用量对应到具体课次和教学块。默认只预览，确认后再加 `--apply` 记进账本。
- **离线交互实验页（`lab-export`）**：遇到需要做数值或科学探究的里程碑内容时，先记下你自己的猜测、核对守恒关系，再导出成一个不依赖外部网络的离线双栏 HTML 实验页，方便反复动手调参数观察。
- **四个维度看理解深度（`comprehension-atlas`）**：不把“懂没懂”压成一个干巴巴的分数，而是从展开前提、举出边界反例、反驳似是而非的说法、以及隔一段时间后是否还能答上这四个角度分别记录，帮你看清哪些地方只是答得顺口、还没试过边界。
- **长篇阅读批注与可读自检**：阅读长篇材料时，可以用 `ar-annotation` 维护独立的 `AR-NNNN.annotation.md` 批注文件（重建笔记本时会自动保留）；`doctor --semantics` 可以把每一项体检检查“查什么、为什么查、失败了怎么办”直接解释给你看。

---

## 6. 常用命令速查

装好后，进入运行目录执行即可（会自动读取 `installation.json` 里绑定的个人目录；也可以随时用 `--instance <path>` 指定目录）：

```console
# 1. 看首页状态，或查首次建档步骤与内建技能
python -B -m t2ag_next home --language zh
python -B -m t2ag_next workflow first-plan --language zh
python -B -m t2ag_next skill --language zh

# 2. 开课前恢复停点（以及在有扫描图时核对教材版次）
python -B -m t2ag_next resume <course_id>
python -B -m t2ag_next source-edition-check <receipt.json>

# 3. 课中生成讲义短卡、暂存讲义与记录学习动作（通常由 Agent 代跑）
python -B -m t2ag_next classroom-reply <reply.json>
python -B -m t2ag_next lesson-stage <ticket_id>
python -B -m t2ag_next act <request.json>

# 4. 结课准备、刷新 Markdown 笔记本、导出理解图谱与健康自检
python -B -m t2ag_next close-prepare <activity_id>
python -B -m t2ag_next notebook --language zh
python -B -m t2ag_next comprehension-atlas <course_id>
python -B -m t2ag_next state --write
python -B -m t2ag_next doctor --full
python -B -m t2ag_next doctor --semantics --language zh

# 5. 预览本地各宿主的真实 Token 消耗，或回看自定义规则使用情况
python -B -m t2ag_next host-usage --host all
python -B -m t2ag_next skill --category custom_rule --as-of 2026-11-15
```

---

## 7. 延伸阅读

- **给学习者**：[中文使用手册](../docs/user-guide.zh.md) · [全链路流程图](../docs/t2ag-flow.zh.md) · [运行时结构说明](../docs/structure.md) · [个人实例目录说明](../docs/instance-layout.md) · [动作请求示例指南](../docs/action-guide.md) · [Token 估算与实测说明](../docs/token-estimation.md)
- **给 Agent 与维护者**：[启动页 `AGENTS.md`](../AGENTS.md) · [保存边界 `entry-save.md`](../docs/entry-save.md) · [教学与结课 `entry-teaching.md`](../docs/entry-teaching.md) · [检查与维护 `entry-checks.md`](../docs/entry-checks.md) · [外部接口与升级 `entry-external.md`](../docs/entry-external.md)
- **五个源码子包说明**：[`core`](../t2ag_next/core/README.md) · [`domains`](../t2ag_next/domains/README.md) · [`service`](../t2ag_next/service/README.md) · [`projections`](../t2ag_next/projections/README.md) · [`guides`](../t2ag_next/guides/README.md)
