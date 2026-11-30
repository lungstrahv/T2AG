# T2AG 0.3.4 中文公开导览

> 返回总入口：[`../README.md`](../README.md) · 安装与升级：[`../INSTALL.md`](../INSTALL.md) · 英文导览：[`../en/README.md`](../en/README.md)
> 全链路流程图：[`../docs/t2ag-flow.zh.md`](../docs/t2ag-flow.zh.md) · 中文使用手册：[`../docs/user-guide.zh.md`](../docs/user-guide.zh.md)

欢迎来到 **T2AG（Talk to AI and Grow）0.3.4** 中文入口。本页用白盒视角说明：下载本仓后目录如何分工、你的个人学习实例长什么样、日常上课与停课在后台经历了哪些步骤，以及最常用的命令如何组合。

---

## 1. 三层物理分离结构（发行源 / `runtime` / `instance`）

T2AG 严格区分**代码包**、**已装运行环境**与**个人学习实例**，确保任何一次程序更新都不会碰坏学生的历史账本：

```text
<工作目录>/
├─ t2ag-release-source/       [第 1 层：只读发行源] 克隆或解压得到的本仓库，可打包出候选 .zip
├─ t2ag-runtime/              [第 2 层：运行环境 runtime/] 由 install 命令生成，无状态、可并存多版本
│  ├─ AGENTS.md               Agent 启动页（与 docs/runtime-entry.md 逐字节同源）
│  ├─ installation.json       显式记录绑定的语言（zh）与 instance_path / instance_id
│  ├─ docs/                   运行协议章节（entry-*.md）、白盒流程图与内建教师模板
│  └─ t2ag_next/              Python 标准库运行时（core / domains / service / projections / guides）
└─ my-learning-instance/      [第 3 层：个人实例 instance/] 归学生所有，承载账本、教材资产与阅读页
   ├─ _store/                 追加式权威存储（1 主链 + 2 副链 + 内容寻址资产）
   ├─ exports/                分课程/分课次的固定学生讲义与独立学习记录
   ├─ README.md & memory.md   人类可读总导航与近期学习记忆摘要
   └─ 10_学生 .. 90_治理记录/   九大可读实例域（由账本确定性派生，绝不反向覆盖账本）
```

- **默认同目录或独立目录均可**：首次 `install <package.zip> <path-to-runtime> --language zh` 会在 `<path-to-runtime>/instance` 初始化新实例；升级时 `upgrade` 会创建全新的运行目录并指向同一个既有 `instance/`，旧运行目录完整保留以便随时回退。
- **无默认语言**：安装或初始化时必须显式传入 `--language zh`（或 `--language en`），程序绝不根据操作系统环境静默猜测。

---

## 2. 个人实例九大可读域（`10_学生` ～ `90_治理记录`）

运行 `notebook` 后，系统会从 `_store/` 账本单向生成结构化 Markdown 笔记本，所有中文标题与含括号名称保持 UTF-8 原样可读（仅对空格、`%`、`(`、`)` 做安全链接转义，彻底告别 `%E6%95...` 乱码）：

| 实例目录 | 存放内容与人类阅读用途 |
|---|---|
| `10_学生/` | 学生档案、学习偏好、个人表达禁忌、阅读书目（`阅读/`）与持续实践（`持续实践_EG/`） |
| `20_教师/` | 内建教师模板（`T001`）、共享个性化覆盖层（`overlay`）及 `课程—教师映射.md` |
| `30_学习计划/` | 学习条件记录、培养方案、待确认草案与已确认生效的学习计划历史 |
| `40_课程/` | 各门课程主页（`README.md`）、知识网络字符图、分课次讲义链接、练习与错题复测台账 |
| `50_技能与规则/` | **14 项内建流程技能可读摘要**（标题、触发时机、用途概览）与实例自定义现役规则 |
| `60_复利/` | 跨课程沉淀的想法（`想法/`）、反思（`反思/`）、方法（`方法/`）、关键推理（`关键推理/`）与实际使用反馈 |
| `70_资料/` | 导入教材原件元数据、页码映射与共享参考资料索引 |
| `80_跨项目接口/` | 外部系统只读检查、云端基线说明与跨项目交换契约视图 |
| `90_治理记录/` | 实例级问题追踪（`problemlog`）、维护完成回执与变更日志（`changelog`） |

> **单向派生铁律**：阅读页是供人和编辑器浏览的派生视图，不是第二份可写数据库。系统在 `session.close` 停课时先把停点与学习时长稳妥写进账本，随后自动局部刷新实例首页 `README.md`、`memory.md`（若关联具体课程，一并刷新课程目录与该课 `README.md`），刷新状态记入回执的 `readable_pages`；其余受管页原字节保留，若检测到你手工批注过目标页则报 `VIEW_CONFLICT` 保护原稿，绝不静默覆盖，也不会回滚已保存的停课记录。

---

## 3. 双课堂模式与防刷屏呈现底线

T2AG 支持在同一套 `rules6` 动作契约下按课程或块切换两种教学节奏：

1. **`handout_guided`（结构化讲义引导模式）**
   适合概念精讲、定理拆解与教材主线推进。在 `log_first` 交付下，教师运行 `classroom-reply <reply.json>` 将已获票的本块讲义安全暂存进 `exports/<course>/<lesson>/teaching_log.md`，直接生成带真实行号定位的**三行指路短卡**（由宿主在聊天框发给学生展示链接后再记 `block.present`；其他讲义交付方式或恢复历史回执仍用 `lesson-stage <ticket>`）：
   - 第 1 行：独立成行的讲义真实定位可点击链接；
   - 第 2 行：一句话交代本块路标（**严禁在聊天框重贴讲义全文或长篇推导**）；
   - 第 3 行：末尾单句当前确认门短问（例题首块只给题面停下等思路，长证明一次只走一支）。
2. **`stepwise_qa`（苏格拉底渐进问答模式）**
   适合习题演练、证明思路探路与抽查答辩，支持 `direct_chat` 按问微切互动。

### 课堂关键保护机制
- **底线同源内联（`teaching_floor`）**：每次 `resume <course>` 顶层直接内联教师不可覆盖核心准则、置顶学生个人禁忌、生效呈现指南与当前块冻结判据（`current_criterion`），无需靠碰运气翻找长文档。
- **跨会话续讲定位（`continuation_orientation`）**：换新对话续讲未完结课次时，`resume` 自动给出已完成块清单与当前位置，引导教师先用 2–3 句交代上次停点与课首抽查原因，再进入当前问题。
- **教材图文版次预检（`source-edition-check`）**：当同一页同时存有核验文本与整页扫描 PNG 时，备课切块前运行 `source-edition-check <receipt.json>` 对照两边记录的小节标题、例题编号与定理顺序（新建 `preparation.create` 同样强制核验，同一 Scope 未变时直接沿用已有回执），严防错版漏题。
- **答疑同源同步讲义（`sync_to_handout`）**：课中追问澄清在提交 `question.answer` 时开启 `"sync_to_handout": true`，即可自动同步渲染至对应教学块的讲义受管答疑区并返回新行号。
- **「我思考一下」零剧透硬边界**：当学生表示先自己想一想时，立即零推导、零提示、零追贴题停步等待，不凑单抢写账本（`classroom-reply` 遇到显式 `pause` 请求或协议列明的暂停短句也会无需读实例直接返回一句安静等待应答，由宿主发送）。

---

## 4. 三链追加账本与规则治理（`1 主 + 2 副`）

个人实例的 `_store/` 采用 **`Journal v4 / checker 2 / CURRENT = 6 (rules6)`** 三链物理分流：

- **`transactions.jsonl`（学习主链）**：记录学生建档、学习计划、课程备课、出票呈现、问答判分、错题复测与会话开关，携带完整哈希链与检查点加速；
- **`governance.jsonl`（治理副链）**：独立记录实例问题单（`gov.issue.*`）、自定义规则与维护回执（`gov.maintenance.complete`），维护操作零扰动学习主链版本号；支持用 `skill --category custom_rule --as-of YYYY-MM-DD` 只读查看现役常规自定义规则的 14/40 天闲置折旧提醒（只做观察，退役由人拍板），并在同一问题根因连续复发满两次时由 `doctor` 报出待落实机器防线（`issue.machine_landing_due`）；
- **`telemetry.jsonl`（遥测副链）**：最佳努力追加记录课堂与宿主 Token 消耗跨度，绝不阻塞课堂事务提交。

---

## 5. 三宿主被动 Token 监测（`host-usage`）与 0.3.4 可验证学习能力

无需在课堂每一步手工抄写 Token 数字，`host-usage` 命令支持只读扫描本地宿主会话日志并按 **`time_slice_v1`** 算法归因到具体课堂会话与教学块：

- **支持宿主**：`--host codex`、`--host antigravity`、`--host claude`（支持 `~/.claude/projects` JSONL 与 `message.id` 去重）或 `--host all`；
- **严格归属隔离**：仅匹配显式携带当前实例 `--instance` 路径或已提交事务 `request_id` 回执的会话树（含子代理分支），自动过滤无关项目对话；
- **先预览后落盘**：默认只读预览汇总，显式加 `--apply` 才幂等追加写入 `telemetry.jsonl`。

`0.3.4` 同时在科学探究、理解深度、阅读旁路与可审计诊断上补齐机器防线：
- **离线 Fold Atlas 实验图谱（`lab-export`）**：先有归因盲猜（`PREDICTION_REQUIRED`）、再过守恒残差校验（`INVARIANT_CHECK_FAILED`）、最后零外链输出单文件双栏交互式 HTML（`EXTERNAL_ASSET_FORBIDDEN`）；
- **四维理解细度标尺（`comprehension-atlas` / `read comprehension-depth`）**：保持四维向量独立呈示、绝不折叠单一总分，标出「判对独立但边界未探测」盲区；
- **长篇阅读旁路与可审计诊断**：`ar-annotation` 安全维护受 `notebook` 保护的 `AR-NNNN.annotation.md`；`doctor --semantics` 返回全量 34 项诊断码的 4 问语义元数据。

---

## 6. 快速建档与日常上课命令速查

假设已按 [`../INSTALL.md`](../INSTALL.md) 安装至 `<path-to-runtime>`（在运行目录内执行会自动读取 `installation.json` 绑定的实例，也可随时显式加 `--instance <path-to-instance>`）：

```console
# 1. 查看实例首页概览与首次建档提示
python -B -m t2ag_next --instance <path-to-instance> home --language zh

# 2. 查看首次建档任务回路、内建技能与常规规则闲置观察（只读，不修改状态）
python -B -m t2ag_next workflow first-plan --language zh
python -B -m t2ag_next skill --language zh
python -B -m t2ag_next --instance <path-to-instance> skill --category custom_rule --as-of 2026-11-15

# 3. 课前精确恢复与教材图文版次预检
python -B -m t2ag_next --instance <path-to-instance> resume <course_id>
python -B -m t2ag_next --instance <path-to-instance> source-edition-check <receipt.json>

# 4. 讲义先行暂存（生成三行指路短卡）与提交已归因动作请求
python -B -m t2ag_next --instance <path-to-instance> classroom-reply <reply.json>
python -B -m t2ag_next --instance <path-to-instance> lesson-stage <ticket_id>
python -B -m t2ag_next --instance <path-to-instance> act <request.json>

# 5. 结课准备、生成全量可读笔记本、理解图谱与全仓健康自检
python -B -m t2ag_next --instance <path-to-instance> close-prepare <activity_id>
python -B -m t2ag_next --instance <path-to-instance> notebook --language zh
python -B -m t2ag_next --instance <path-to-instance> comprehension-atlas <course_id>
python -B -m t2ag_next --instance <path-to-instance> doctor --full
python -B -m t2ag_next doctor --semantics --language zh

# 6. 只读预览三宿主被动 Token 用量归因
python -B -m t2ag_next --instance <path-to-instance> host-usage --host all
```

---

## 7. 延伸阅读与白盒文档地图

- **使用与结构文档**：[中文使用指南](../docs/user-guide.zh.md) · [全链路白盒流程图](../docs/t2ag-flow.zh.md) · [运行时结构说明](../docs/structure.md) · [个人实例目录说明](../docs/instance-layout.md) · [动作请求示例指南](../docs/action-guide.md) · [Token 估算与实测说明](../docs/token-estimation.md)
- **Agent 运行协议**：[启动页 `AGENTS.md`](../AGENTS.md) · [保存边界 `entry-save.md`](../docs/entry-save.md) · [教学与结课 `entry-teaching.md`](../docs/entry-teaching.md) · [检查与维护 `entry-checks.md`](../docs/entry-checks.md) · [外部接口与升级 `entry-external.md`](../docs/entry-external.md)
- **五大源码子包白盒导读**：[`core`](../t2ag_next/core/README.md) · [`domains`](../t2ag_next/domains/README.md) · [`service`](../t2ag_next/service/README.md) · [`projections`](../t2ag_next/projections/README.md) · [`guides`](../t2ag_next/guides/README.md)
