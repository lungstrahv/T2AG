# T2AG：功能、记录与执行结构（0.5.0rc1）

> **这里放什么**：T2AG 内部各领域对象（课程、组、AR 阅读、EG 实践、两条复利链、三链账本与跨系统接口）之间的结构关系图，以及开发仓、运行时与个人实例三层目录全景。
> **谁写・谁读**：随产品架构演进同步维护；供希望从全局理解「学习记录怎么连成网络、源码五子包与实例九大域怎么对位」的学习者与开发者阅读。
> **什么时候来这里**：在看懂日常操作后，想进一步弄清对象归属边界、复利闭环、三链存储职责或外部系统交换边界时来这里。

[English structure guide](structure.en.md) · [中文使用指南](user-guide.zh.md) · [中文全景流程图谱](t2ag-flow.zh.md) · [个人实例目录说明](instance-layout.md)

下文实例树默认展示中文目录布局（`10_学生/`～`90_治理记录/`）；新建英文空间使用完全对等的英文系统目录（`10_student/`～`90_governance_records/`），映射详见 [英文实例布局](instance-layout.en.md)。临时 `--language en` 展示不会重命名既有磁盘目录、用户标题或原件。

T2AG 是个人可审计学习与治理系统。外部工程工单与跨项目治理留在各自工作区，不混入课堂恢复；课程、记忆、技能、复利与外部接口在实例内均有清晰的固定入口。

---

## 1. 学习对象与三链记账关系

```text
● 学生目标、可用材料与真实反馈
│
▼ 学习方案 ──学生确认──► 课程组（30_学习计划：组合容量、日历周期、复盘阈值）
                              │                        │
                              ▼                        ▼
                   Mastery / Project / Praxis     R 弹性执行绑定（零预算权重）
                              │                        │
                              ▼                        └──执行观察──┐
                       lesson / exercise                            │
                              │                                     │
  教材原件(blobs/) → 当轮实读Scope → 教师拆块与判据 → 讲解/练习      │
                                                   │                │
                                            真实原答、判断与感受    │
                                                   │                │
  AR 活动记录（阅读子类：跨书探索，不必先建课）─────┤                │
  EG 持续实践（生词/现实行动与专用流程）───────────┤                │
                                                   └──任一已授权动作┘
                                                            │
                                                            ▼
                                  同链原子事务（act / act --batch）与持久化回执
                                  ├─ 学习主链 _store/transactions.jsonl
                                  ├─ 治理副链 _store/governance.jsonl（规则/问题/维护）
                                  └─ 遥测副链 _store/telemetry.jsonl （host-usage 被动采集）
                                                            │
                                                            ▼
                                  可读派生面（teaching_log / memory.md / 九大域笔记）
                                                            │
                                                            └──► 下次 resume 按精确停点与底线恢复
```

- **课程与课程组分权**：每门课程（如 `MATH101`）各自拥有学习进度、停点与证据；课程组（如 `G01`）只管理学习组合、时间预算、频率与结组评估。
- **AR 与 EG 归属学生本人**：**AR（Activity Record）** 是通用活动记录，本版启用阅读子类（内部 `reading` 对象与 `reading.*` / `read reading <id>` 稳定兼容），按阅读意图跨书记录而不必升级为课程，也不同于课内的 `lesson` / `exercise` 活动。**EG（Engagement）** 承载持续现实实践及其治理边界。**R 弹性绑定**连接一个课程组与一门 `Project`/`Praxis` 课，具有 `idle / active / paused / closed` 状态且预算权重为零。

---

## 2. 两条复利链与三级技能目录

```text
[学习方法复利链]
● 真实原答 / 想法 / 实践行动 ─► 反思与候选方法 ─► 有证据支持的 pattern
                                                         │
                                                         ▼ 按 global / course / reading 范围发现
                                                    课堂或阅读实际调用（method_use）
                                                         │
                                                         ▼ 后续新证据（支持 / 反驳 / 待定）
                                                    校准原方法 ──► 下次恢复按范围带回

[系统治理复利链]
● 观察到的系统故障 ─► issue 登记 ─► 修复与验证 ─► 自定义规则 / 内建技能补强
        ▲                                                   │
        └──────── 复发重开 ◄────── 实际消费者与使用证据 ◄───┘
```

`skill` 命令同时呈现产品内建流程（`builtin`）、实例自定义规则（`custom_rule`）与历史参考契约（`legacy_reference`）；阅读空间的 `50_技能与规则/` 先按三级保护层级、再按任务主题组织，并在目录页直接展开 14 项内建技能的标题、触发时机与一句话用途摘要（完整列表见 [任务回路速查](task-loops.md)）：

| 保护层级 | 维护含义 |
|---|---|
| `00_元治理/`（`00_meta/`） | 管理规则与流程的建立、修改、复审、残尾修复与退役生命周期。 |
| `10_核心流程/`（`10_core/`） | 首课规划、读源恢复、单步课堂、练习提示、抽查复测、考试与结课等核心流程。 |
| `20_常规流程/`（`20_ordinary/`） | AR 跨书阅读与 EG 持续实践等日常流程。 |

缺少分级标记的历史迁入导航单独放在 `未分级/`（`unclassified/`），不凭标题猜测等级，也不构成第四保护级别。问题、演进、架构决策与建议属于治理对象，统一从顶层 `90_治理记录/` 阅读。来源（`builtin` / `custom` / `legacy`）与现役状态独立标注：产品内建流程由源码提供，不占用自定义规则计数；旧手册归档保留参考，不因所在文件夹自动激活。

---

## 3. 三层工程与实例九大域全景图

```text
项目目录（开发、运行与个人空间物理隔离）
├─ AGENTS.md / README.md          Agent 路由入口与人类总导览
├─ development/                   完整开发与公开发行源根（详见 ../README.md）
│  ├─ t2ag_next/                  五层白盒实现子包：
│  │  ├─ core/                    三链 Journal、写锁、只读 blobs/ 与存储布局（../t2ag_next/core/README.md）
│  │  ├─ domains/                 251 个公开动作纯函数规划与 rules10 门控（../t2ag_next/domains/README.md）
│  │  ├─ service/                 执行调度、--batch、恢复切片、34 项诊断语义与三宿主 Token 采集（../t2ag_next/service/README.md）
│  │  ├─ projections/             九大域视图、停课局部刷新、讲义导出、Fold Atlas、四维标尺与 AR 旁路（../t2ag_next/projections/README.md）
│  │  └─ guides/                  14 项内建技能、动作目录示例与离线估算（../t2ag_next/guides/README.md）
│  ├─ docs/                       双语指南、全景流程图谱（t2ag-flow.*.md）与运行协议章节
│  └─ tests/                      合成场景与回归测试（不进入公开发行包）
├─ runtime/                       现役安装运行包（含 AGENTS.md 与 installation.json）
└─ instance/                      个人学习空间（只属学习者本人，绝不打入公开包）
   ├─ README.md / memory.md       学习空间总入口与全局最新停点札记（session.close 自动增量刷新）
   ├─ 10_学生/                    档案与偏好、活动记录_AR/阅读/、持续实践_EG/
   ├─ 20_教师/                    教师模板（含 T001）与个人教学适配（overlay）
   ├─ 30_学习计划/                培养方案、课程组与执行绑定
   ├─ 40_课程/                    每课独立目录（如 MATH101）：README 停点页、教学正文、课堂记录、知识网络
   ├─ 50_技能与规则/              三级保护目录 + 14 项内建技能摘要展开 + 实例规则与历史参考
   ├─ 60_复利/                    想法、方法、关键推理轻目录及按范围展开的使用反馈页
   ├─ 70_资料/                    按课程/共享/未归属组织的具名教材来源页与学生插图
   ├─ 80_跨项目接口/              外部系统只读引用、阅读桥与交换记录
   ├─ 90_治理记录/                changelog.md、problemlog.md 及分类治理记录
   ├─ _旧版迁移档案/              仅在含旧版迁入数据时生成，只属本机，不占编号
   ├─ exports/                    每课固定讲义 teaching_log.md、learning_record.md、离线 Fold Atlas 与四维理解图谱
   ├─ derived/                    可再生缓存（如 page-cache/ PDF 渲染页图）
   ├─ memory/host-profile.md      全量 notebook 单向生成的三宿主共享只读个人速览镜像（<= 2,500 B）
   ├─ instance.json               布局声明（指明机器存储位于 _store）
   ├─ .notebook-manifest.json     受管阅读页指纹清单（防人工手改被静默覆盖，支持局部刷新合并）
   ├─ .writer.lock                跨进程实例写锁
   └─ _store/                     程序管理的底层存储：
      ├─ transactions.jsonl       学习主链（配 state.json 检查点）
      ├─ governance.jsonl         治理副链（配 governance.state.json 检查点）
      ├─ telemetry.jsonl          Token 遥测副链（纯追加，驱动 read token-efficiency）
      ├─ streams.json             物理流路由声明
      ├─ blobs/                   只读内容寻址原件仓（教材 PDF、页图、手写作答原图）
      └─ migration.json 等        仅迁入/拆链实例才有的导入凭据与封存单链快照
```

无需重建整套阅读页，任何时候都可以用只读命令直接从当前快照查询：
- `resume <course>`：一次取回精确停点、不可裁减 `teaching_floor`、`current_criterion`、跨会话续讲定位与教材计划；
- `read memory` / `read course <id>` / `read classroom <activity>` / `read progress <id>` / `read comprehension-depth <id>` / `read doctor-semantics` / `read token-efficiency`：直接读取对应领域快照；
- `session.close` 保存停点后，`refresh_on_session_close` 刷新根导航和 `memory.md`。有关联课程时还会刷新课程总目录和该课主页。运行 `notebook` 可刷新全部九个目录。

---

## 4. 跨系统接口与迁移原件边界

```text
[外部研究系统] ──研究包──► [外部实践治理系统] ──只读 T1 引用──► [T2AG]
                                                                 ⇅
                                             阅读桥 v1 合同：候选、本地消费、回执
                                                                 ⇅
                                                          [外部阅读系统]
```

- 各外部系统独立拥有自己的事实与纪律权威；T2AG 只保存稳定源指纹下的本地摘录、候选消费与传输回执，绝不越界写入其他仓库。
- 迁入的旧版原件按原始字节保存在 `blobs/` 并由 `_旧版迁移档案/` 映射可查；历史票据、旧扫描与旧判断只作为历史档案保留，不能自动签发新会话推进许可。若某个旧停点缺少原生分块，在实读当轮教材后通过 `migration.cursor.restate` 留痕重述，不伪造历史讲解或理解记录。
