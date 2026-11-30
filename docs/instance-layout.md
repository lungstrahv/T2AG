# 个人实例的阅读目录与内部存储（0.3.4）

> **这里放什么**：个人学习空间 `instance/` 的完整目录说明书——解释九大编号阅读域、`exports/` 讲义层、`_store/` 三链内部存储、`.notebook-manifest.json` 手改保护与停课局部刷新机制，以及旧版 `main/` 到新版目录的对应表。
> **谁写・谁读**：随 `core/instance_layout.py` 与 `projections/views.py` 同源维护；供学习者了解每个文件夹放什么、哪些页面会自动刷新、哪些文件千万不要手动挪动。
> **什么时候来这里**：想查某个文件为什么出现在 `instance/` 下、遇到 `VIEW_CONFLICT` 怎么处理、中文链接规则是什么、或者核对旧版迁入档案怎么查阅时来这里。

[English instance layout](instance-layout.en.md) · [系统结构图](structure.md) · [中文使用指南](user-guide.zh.md) · [中文全景流程图谱](t2ag-flow.zh.md)

下文展示默认中文实例布局；使用 `init --language en` 创建的新英文空间采用完全对等的英文九大域：`10_student`、`20_teachers`、`30_learning_plans`、`40_courses`、`50_skills_and_rules`、`60_methods`、`70_resources`、`80_interfaces`、`90_governance_records`（含旧迁入数据时另有 `_legacy_archive`），页面内无未译中文残留。临时传入 `--language en` 只改变当次命令展示表头，不会迁移既有中文实例的文件夹或删除已有链接。

---

## 1. 整理后的个人实例全景树

先打开根目录 `README.md` 与 `memory.md` 查看全局最新停点，再按九大职责编号域进入：

```text
instance/                        逻辑实例根（所有 CLI 命令的 --instance 一律传此目录，严禁传 _store/）
├─ README.md                     我的学习空间总入口
├─ memory.md                     全局最新停点、活跃课程、到期抽查与待办概览（已清理机器排障噪音）
├─ 10_学生/
│  ├─ 档案与偏好/                个人画像、学习语言、表达禁忌与协作设置
│  ├─ 活动记录_AR/
│  │  └─ 阅读/<ID_标题>/         本版启用的 AR 子类（跨书阅读）：含 README.md、按月归档的 记录/*.md 与可选合法长文本 sidecar `AR-NNNN.annotation.md`
│  └─ 持续实践_EG/<ID_标题>/     持续现实实践（含生词复利等），保持独立身份与治理边界
├─ 20_教师/
│  ├─ 模板/                      稳定教师模板（含内建 T001）
│  └─ 个性化/                    共享 7 条不可覆盖红线 overlay（与 resume_floor 同源）及「课程—教师映射」页
├─ 30_学习计划/
│  ├─ 培养方案/                  已确认的整体培养方案与目标路径
│  ├─ 课程组/                    课程组容量、频率、日历周期与结组评估规则
│  └─ 执行绑定/                  R 弹性执行绑定与时间预算分配
├─ 40_课程/                      总入口含全部课程进度、活跃停点与待复测错题总表
│  └─ <课程ID_标题>/             例如 MATH101_数学分析：
│     ├─ README.md               三问导言 + 当前真实停点 + 全部 lesson/exercise 进度总表 + 错题衰减库/疑问流量台账 + 课程契约
│     ├─ 知识网络.md             本课概念、讲解块、错题、疑问与方法的关联图谱
│     ├─ 教学正文/               已归档单块教学正文副本
│     ├─ 课堂记录/               同级 Lesson / Exercise 活动总表、已讲正文、习题原序、历次原答、批改、感受与问题
│     └─ 历史课堂/               有旧版迁入材料时保留的历史课次、作答、批改与台账入口
├─ 50_技能与规则/
│  ├─ README.md                  三问导言 + 展开 14 项内建技能摘要 + 三级保护治理与现役自定义规则概览
│  ├─ 全景流程图谱.md            实例内直接派生的字符流程图谱（启动、冷热恢复、三门课堂、三链分储、多复利链、抽查、Token 与局部刷新）
│  ├─ 00_元治理/<任务主题>/      功能判据+再生判据保护的规则准入（R-GATE）与修复流程（分列内建流程 / 现役规则 / 旧版参考）
│  ├─ 10_核心流程/<任务主题>/    长期保护（默认 diff-patch）的建档、读源、课堂、练习、复测、考试、方法与结课流程
│  ├─ 20_常规流程/<任务主题>/    过 8 门槛准入的阅读与持续实践流程（14d/40d 冷门观测，唯一副本永不自动删除）
│  └─ 未分级/                    仅放置确实缺少分级标记的历史迁入导航（不是第四保护级别）
├─ 60_复利/                      积累增强型复利主仓（防“只积累不校准、自信地错下去”）
│  ├─ 想法.md / 方法.md / 关键推理.md  轻目录索引（含接替态 candidate → reinforced → automatic → superseded 与校准状态）
│  └─ <课程_*|阅读_*|全局|待明确范围>/ 每条原话、思维方法卡、实际调用（method_use）与正反校准反馈（method_feedback）成页
├─ 70_资料/<课程_*|共享资料|未归属资料>/ 可读资料总表（短指纹+详情页，原文/OCR 与整页 PNG 版面双源核对）及学生插图
├─ 80_跨项目接口/                外部系统 T1 两档引用合同（frozen 锁 SHA256 vs copy_on_use 按次快照）、阅读桥与交换记录
├─ 90_治理记录/                  changelog.md、problemlog.md、34 项 Doctor 诊断语义折叠表及问题/演进/架构决策/建议/变更分目录（按状态分组，含 R-GATE 负例契约记录）
├─ _旧版迁移档案/                仅在有旧版迁入数据时生成，只属本机，不占编号（含 legacy-map.json 与旧版工作记忆）
├─ exports/
│  ├─ <课程>/comprehension_atlas.html  课程四维理解细度离线交互图谱（由 comprehension-atlas 生成）
│  └─ <课程>/<课次>/             单课固定学生讲义 teaching_log.md（含同步答疑节）、learning_record.md 与离线实验图 labs/*.html
├─ derived/                      可重建派生缓存（固定留在逻辑根，如 page-cache/ 教材页图缓存）
├─ memory/host-profile.md        全量 notebook 刷新时生成的小型可再生个人画像镜像
├─ anki-decks.json               本地 Anki 牌组配置（默认 T2AG Inbox / T2AG Roots，升级时保留既有设置）
├─ instance.json                 机器存储布局标记（声明内部存储位于 _store）
├─ .notebook-manifest.json       受管生成页路径、布局语言与 SHA-256 指纹清单
├─ .writer.lock                  实例级跨进程互斥写锁
└─ _store/                       程序全权管理的底层存储（请勿手工移动或编辑其中文件）：
   ├─ transactions.jsonl         学习主链（唯一学习事实源，Journal v4 / checker 2 / rules6）
   ├─ state.json                 学习主链的可重建状态检查点
   ├─ governance.jsonl           治理副链（自定义规则、系统问题与维护登记）
   ├─ governance.state.json      治理副链状态检查点
   ├─ telemetry.jsonl            遥测副链（纯追加 Token 用量跨度，由 host-usage --apply 等幂等写入）
   ├─ streams.json               物理三链路由配置
   ├─ blobs/                     内容寻址只读原件仓（教材 PDF、扫描图、手写作答图片、保留原件）
   └─ migration.json / split-manifest.json / legacy-transactions.jsonl（仅迁入或拆链历史实例存在）
```

> **操作红线**：`runtime/installation.json` 中的 `instance_path` 与命令行的 `--instance` 必须始终指向逻辑根 `instance/`，绝不能传 `instance/_store`。未执行整理的历史扁平实例仍兼容读取（默认将笔记生成在 `derived/notebook/`）；离线迁移到 `_store` 布局请停下其他操作后运行 `organize --write` 再运行 `notebook`。

---

## 2. 全层级三问导言、四大支柱落地与局部刷新保护

### 全层级子目录 `README.md` 统一三问导言（告别空壳短桩）
实例内所有目录级 `README.md`（从根、九大编号域一直到全部二、三级子目录、课程主页、资料子目录与治理分目录）统一在 `# <标题>` 下方紧接引用块**三问导言**（`这里放什么 / 谁写・谁读 / 什么时候来这里`）与结构化摘要表，并将机器派生说明温和下沉至页脚单行小字，不再出现 7 行空壳兜底页。同时，旧版 Fable 四大设计支柱在实例中各就各位：
- **全景流程图谱**：直接在实例内派生生成 `50_技能与规则/全景流程图谱.md`（统一使用 `● ▼ ◇ ├─ └─ ◉` 字符框线图）。
- **过程管理与四线门控**：A 教学三门与讲义落 `40_课程/` 及 `exports/`；B/C 施工与机器门（含 `R-GATE` Q0 失败可见性拒收线、`gov.rule.register` 负例测试契约与两振出局）落 `90_治理记录/`；D 跨边界两档引用合同（`frozen` 锁 SHA256 vs `copy_on_use` 按次快照）落 `80_跨项目接口/`，横切 **⑥取证纪律**守住「学生精熟 × 模型数据薄」负相关危险格。
- **技能三级分级管理**：`50_技能与规则/{00_元治理, 10_核心流程, 20_常规流程}` 按功能/再生判据、长期 `diff-patch` 保护与普通级 8 门槛 + 14d/40d 冷门观测（**唯一副本永不自动删除**）分级，严格区分内建流程、现役自定义规则与旧版只读参考。
- **多复利链分工**：课程错题与事前存证型 `EG` 走**纠错衰减型**（债清退出、复发再入）；`60_复利/` 走**积累增强型**（永不退出，靠 `method_use` + `method_feedback` 校准防“自信地错下去”，思维方法经 `candidate → reinforced → automatic → superseded` 接替）；课程疑问与问题记录走**流量台账部件**（关闭=结算）。

### 同仓可读 Markdown 链接（告别 `%E6` 百分号乱码）
在 `0.3.3` 生成的全部阅读页中，相对链接直接保留清晰的 UTF-8 中文（或非 ASCII）字符原样显示，方便你在任何编辑器源码模式下直接阅读；同时精确转义四个会打断 Markdown 语法解析的 ASCII 字符——空格转为 `%20`、`%` 转为 `%25`、`(` 转为 `%28`、`)` 转为 `%29`——确保含空格和括号的教师或课程文件名在 GitHub GFM 与主流本地编辑器中 100% 可点击跳转。

### 停课自动局部刷新 vs 全量 `notebook`
- **停课按需局部刷新（`refresh_on_session_close`）**：为了兼顾「写盘飞快」与「打开 `.md` 永远看到最新停点」，每次正常提交 `session.close`（停课/结课）后，程序会自动重算并仅更新**根 `README.md`、根 `memory.md`（及记忆导航）与刚停课那门课的 `README.md`**。它会读取既有 `.notebook-manifest.json`，只合并更新这几个目标页的指纹，**绝不会把未参与本次局部刷新的其余数百个受管页面当成过期文件误删**。
- **全量重建（`notebook`）**：当你新建了课程、新增了资料或希望整站刷新全部九大域页面（及 `memory/host-profile.md`）时，运行 `notebook`（仅刷治理页可用 `notebook --governance`）。
- **人工编辑零覆盖保护（`VIEW_CONFLICT`）**：无论是全量 `notebook` 还是停课局部刷新，写盘前都会将目标页当前磁盘字节与 `.notebook-manifest.json` 登记的上次生成指纹逐一比对。一旦发现你手改过某张目标页（或目标路径上存在未登记的自建文件），程序在第一次写盘前立即返回 `VIEW_CONFLICT` 并保留你的手改现场；若发生在 `session.close` 提交之后，账本中的停课事实已安全落盘绝不回滚，仅在回执 `projection_warning` 中温和提示。
- **AR 长文本合法 Sidecar（`AR-NNNN.annotation.md`）**：对于需要承载长篇细读笺注的活动记录 `AR`，允许在 `10_学生/活动记录_AR/**`（或英文 `10_student/activity_records_AR/**`）下所属 `AR-NNNN_*` 文件夹内放置严格匹配 `^AR-\d{4}\.annotation\.md$` 的 Markdown sidecar（例如 `10_学生/活动记录_AR/阅读/AR-0101_精读示例/AR-0101.annotation.md`），要求前缀 ID 与所属目录的 `AR-NNNN` 完全一致且 `reading/<AR-NNNN>` 已在账本 `state["objects"]` 登记。受保护写入器（`projections/ar_sidecar.py`）禁止路径穿越与符号链接，已存在时默认拒绝覆盖（`AR_SIDECAR_EXISTS`）；全量 `notebook` 重建通过 `projections/catalog.py` 的 `is_preserved_user_sidecar` 保留合法 sidecar 不误删。任何非法命名残留（如 `AR-0101_ReviewAnnotation.md`）、跨 ID 错放（如在 `AR-0101_*` 下放置 `AR-0102.annotation.md`）或未登记孤儿注解均会被扫描器拦截并报 `AR_SIDECAR_INVALID`。

---

## 3. 旧版 `main/` 与当前实例的职责对应表

旧版 `main/` 把通用规则代码与个人学习历史混在同一棵目录树里；新版将通用机制收归 `development/` 与 `runtime/`，让 `instance/` 纯粹承载你的个人学习事实与可读札记：

| 旧版 `main/` 目录职责 | 当前 `0.3.4` 入口位置 |
|---|---|
| `t2ag.md`（宪法与序） | 项目根与开发根 `README.md`（《序》与核心原则）+ `runtime/AGENTS.md`（启动页）及 `docs/entry-*.md` |
| `00_core/` 工作记忆 | 根 `memory.md`（实时停点）；迁入实例的旧人工工作集单独保存在 `_旧版迁移档案/旧版工作记忆.md` |
| `00_core/pattern_retire_loop.md` & `gate_index.md` | 全景图谱 [t2ag-flow.zh.md](t2ag-flow.zh.md) 图 7/图 8 + 实例 `50_技能与规则/全景流程图谱.md`、`60_复利/` 与 `90_治理记录/` |
| `10_student/profile` | `10_学生/档案与偏好/`、`60_复利/` 与 `30_学习计划/` |
| `10_student/activities/reading` | `10_学生/活动记录_AR/阅读/`（跨书低治理阅读，不必先升级为课程） |
| `10_student/engagements` | `10_学生/持续实践_EG/`（含生词与外部实践边界） |
| `20_teacher/` | `20_教师/模板/`（含默认 `T001`）与 `20_教师/个性化/`（含不可覆盖红线） |
| `30_group/` | `30_学习计划/{培养方案, 课程组, 执行绑定}/` |
| `40_course/<ID>/` | `40_课程/<ID_标题>/`（课程页、知识网络、课堂记录）+ `exports/<ID>/<lesson>/`（固定讲义与学习记录） |
| `50_playbook/{t2ag_flow,method_distillation,playbook_management,rule_admission_gate}.md` | 产品文档 [t2ag-flow.zh.md](t2ag-flow.zh.md) / [task-loops.md](task-loops.md) + 实例 `50_技能与规则/全景流程图谱.md` 与三级目录 `{00_元治理, 10_核心流程, 20_常规流程}/` |
| `60_journal/` 与问题/变更台账 | 实例级记录在 `90_治理记录/`（底层 `governance.jsonl`）；产品级 ADR 与发行记录留在 `development/` |
| `70_tools/` 与 `bin/` | `development/t2ag_next/` 五大白盒源码子包与已安装 `runtime/` CLI |
| `80_interface/` & `cross_repo_reference.md` | 呈现偏好归入学生/教师个性化；`80_跨项目接口/` 专管 `frozen` / `copy_on_use` 外部引用与交换 |

---

## 4. `_旧版迁移档案/` 逐文件对应表的读法

当实例包含从旧版迁入的历史数据时，`_旧版迁移档案/legacy-map.json` 为每个迁入的 `legacy_file` 完整记录旧路径、来源命名空间、快照标识、SHA-256、字节数、权威属性及底层 `blobs/` 位置：

- 一个旧文件可支撑多个新结构化对象，多个历史路径也可指向同一份内容寻址 blob。
- 没有结构化对象反向引用的历史文件标注为「仅原件保留」——**原件字节完整保留不代表旧手工流程已自动变成现役规则；无对象反向引用也不等于遗漏学习数据**（例如旧脚本缓存或空白模板本就无需转为现役课程对象）。
- 机器表内 `blob_path` 相对于逻辑实例根计算，`view_path` 相对于阅读根计算；当你需要把某份 `blobs/<sha256>` 导出成具名普通文件查阅时，可按 `70_资料/` 页面提示执行 `evidence <sha256> --output <新文件路径>`。
