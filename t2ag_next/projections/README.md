# `t2ag_next/projections` — 九大域可读阅读面、同源讲义与续讲底线 / Readable Views, Handouts & Resume Floor

[返回源码总入口 / Back to Package Root](../../README.md) · [中文全景流程图](../../docs/t2ag-flow.zh.md) · [English Flow Atlas](../../docs/t2ag-flow.en.md) · 同级子包：[core](../core/README.md) · [domains](../domains/README.md) · [service](../service/README.md) · [guides](../guides/README.md)

---

## 中文导览

> **这里放什么**：把底层三链账本翻译成**人类直接打开就能顺畅阅读的 Markdown 视图**与**高信噪比恢复面板**的全部纯派生渲染器——包括实例九大编号域页面（`notebook`）、停课按需局部刷新（`refresh_on_session_close`）、每课固定讲义 `teaching_log.md` 与学习记录 `learning_record.md`、不可裁减课堂底线（`resume_floor`），以及按角色拆分的 Token 效率视图。
> **谁写・谁读**：只从 `core/journal` 读取已提交快照并向外渲染受管文件或 JSON 视图，**绝不反向修改任何学习账本事实**；人类读者在编辑器里翻阅它生成的 `.md`，教学 Agent 在 `resume` 时读取它提炼的底线摘要。
> **什么时候来这里**：想看懂「`instance/` 里九个文件夹的 Markdown 是怎么生成的、为什么中文链接不再变成 `%E6%95...` 乱码、下课时怎么做到毫秒级只刷两三页而不误删别的页、答疑怎么自动写进讲义」时来这里。

### 程序在这里干什么

`projections` 解决一个核心问题：**既让底层账本严密可审计，又让人打开文件夹就能看到干净、实时、带温度的中文/英文学习札记**。它主要运行三条派生流水线：

```text
● 已提交的一致性状态快照（来自 _store/transactions.jsonl + governance.jsonl + telemetry.jsonl）
│
├─► 流水线 A：九大域阅读笔记与停课局部刷新（views.py + view_locale.py + catalog.py）
│    ├─ 全量 notebook：渲染根 README.md、memory.md 与 10_学生..90_治理记录（英文实例为 10_student..90_governance_records，零未译中文残留）；
│    │                 在 50_技能与规则 中直接展开 14 项内建技能的标题、触发时机与用途摘要；剥离面向机器的排障噪音
│    ├─ 可读链接编码：保留 UTF-8 中文/非 ASCII 原样可读，仅精确转义空格(%20)、%(%25)、((%28)、)(%29)，确保编辑器点击不截断
│    ├─ 停课局部刷新（refresh_on_session_close）：session.close 落盘后仅局部刷新实例首页 README.md、memory.md
│    │                 （若关联具体课程，一并刷新课程目录与该课 README.md），合并更新该子集的 .notebook-manifest.json 哈希，刷新状态记入 readable_pages
│    └─ 手改保护门：写盘前核对 .notebook-manifest.json 指纹；发现用户手改目标页立即报 VIEW_CONFLICT 停手护稿，绝不回滚已提交的停课记录
│
├─► 流水线 B：单课固定讲义与学习记录分层（lesson_log.py + lesson_layers.py）
│    ├─ 讲义暂存（classroom-reply / lesson-stage）：在讲义受管区之外安全追加刚获授权的单块正文，保留既有字节与换行并返回精确行号 #L<body_line>
│    │            （若暂存副本本身冲突则报 LESSON_STAGE_CONFLICT 保护现场）
│    └─ lesson-export（及带 sync_to_handout=True 的 question.answer 提交后自动触发）：
│       ├─ 讲义层 exports/<课程>/<课次>/teaching_log.md：渲染已呈现正文、补充说明及已答澄清问答（受管区被手改或写入期间文件变化时报 LESSON_LOG_CONFLICT）
│       └─ 记录层 exports/<课程>/<课次>/learning_record.md：单独存放历次原答、判据判断、学习感受与停点，不污染讲义正文
│
├─► 流水线 C：课堂恢复不可裁减底线与效率汇总（resume_floor.py + token_efficiency.py）
│    ├─ build_resume_floor：同源提取生效教师核心规则、置顶学生个人表达禁忌、当前交付模式一句释义（含三行短卡与思考静默铁律）、
│    │                      内联当前块冻结判据 current_criterion、跨对话续讲定位 continuation_orientation 与历史块粒度参照 pacing_reference
│    └─ token_efficiency：汇总 telemetry.jsonl，按锚点、教学模式、线程角色（user/subagent/guardian_review/swarm_worker）与会话覆盖率输出真实成本
│
└─► 流水线 D：可验证科学实验、四维理解标尺、AR 旁路与宿主只读镜像（lab_atlas.py + comprehension_ruler.py + ar_sidecar.py + host_memory_bridge.py）
     ├─ lab_atlas：强检归因学生盲猜（PREDICTION_REQUIRED）、守恒残差（INVARIANT_CHECK_FAILED）与零外链（EXTERNAL_ASSET_FORBIDDEN），导出单文件离线双栏 Fold Atlas HTML
     ├─ comprehension_ruler：不折叠单一总分，仅以独立四维向量呈示理解细度并标记未探测边界盲区，导出课程 README 摘要表与 exports/<课程>/comprehension_atlas.html
     ├─ ar_sidecar：校验并保护合法长篇阅读批注 AR-NNNN.annotation.md（notebook 重建绝不误删，非法/错放报 AR_SIDECAR_INVALID）
     └─ host_memory_bridge：全量 notebook 时单向生成有界只读 memory/host-profile.md（<= 2,500 B，手改不反写账本）
◉ 输出受管可读 Markdown / 离线 HTML 页面或精炼恢复面板（底层账本零副作用；测试中的 `< 8,500 B` 恢复预算针对标准合成压测基准，真实课堂体积随课程历史与待核上下文自然浮动）
```

### 模块职责表

| 模块文件 | 核心职责（白盒说明） |
|---|---|
| [views.py](views.py) | 九大域 Markdown 阅读页总渲染器、`resume` / `home` / `read` 视图组装、全量 `notebook` 发布及停课按需局部刷新 `refresh_on_session_close`（严格合并 `.notebook-manifest.json`）。 |
| [view_locale.py](view_locale.py) | 中英文九大域目录名映射（`10_学生` ↔ `10_student` 等）、静态界面双语文案、`.notebook-manifest.json` 校验与展示语言上下文隔离。 |
| [catalog.py](catalog.py) | `70_资料/`（`70_resources/`）来源页与 `_旧版迁移档案/`（`_legacy_archive/`）逐文件映射目录构建器。 |
| [resume_floor.py](resume_floor.py) | `0.3.3` 恢复底线纯函数：构建 `teaching_floor`（教师规则 + 置顶个人禁忌 + 交付释义）、`current_criterion`、`continuation_orientation`、`pacing_reference`，并为 `presentation_full` 去重瘦身。 |
| [lesson_log.py](lesson_log.py) & [lesson_layers.py](lesson_layers.py) | 每课固定讲义 `teaching_log.md` 暂存（`stage_lesson_body`）、同源导出（含 `sync_to_handout` 答疑节与精确行号回执）、`learning_record.md` 分离导出及旧混合讲义无损分类迁移。 |
| [progress.py](progress.py) & [evidence.py](evidence.py) | 三轨进度投影（PDF 物理页码、活动已采纳覆盖、已确认全课分母进度）与多维作答/复测学分可读渲染。 |
| [token_efficiency.py](token_efficiency.py) | `telemetry.jsonl` 只读汇总：校验 `exact` / `estimated` / `unknown` 跨度，输出按锚点、教学模式、`by_thread_role` 与 `session_coverage` 的效率面板。 |
| [dialogue_export.py](dialogue_export.py) & [host_memory_bridge.py](host_memory_bridge.py) & [ar_sidecar.py](ar_sidecar.py) | 课后讨论与自由提问（`inquiry-export`）按需阅读页导出、全量刷新时在 `memory/host-profile.md` 生成有界可再生个人画像镜像，以及 `AR-NNNN.annotation.md` 长篇阅读旁路批注校验保护。 |
| [lab_atlas.py](lab_atlas.py) & [comprehension_ruler.py](comprehension_ruler.py) | 单文件离线双栏 Fold Atlas 导出器（含先盲猜、守恒残差与零外链三道硬门），以及绝不折叠单一总分的四维理解细度标尺与课程知识图谱导出。 |
| [private_projection.py](private_projection.py) & [distribution_projection.py](distribution_projection.py) & [state.py](state.py) | 选定记录的私有复核快照导出、公开源码只读 `lite` 投影与可选 OKF 0.2 知识包导出、以及派生 `state.json` 刷新。 |

---

## English Guide

> **What lives here**: Every pure, read-only projection that turns committed journal state into **human-readable Markdown notebooks**, **refreshable lesson handouts**, **non-truncatable `resume` teaching floors**, and **role-split token efficiency summaries**.
> **Who writes & reads**: Reads committed snapshots from `core` and writes manifest-guarded Markdown views or returns structured read views. **Never mutates learning facts.** Read directly by learners in their editor and by agents during `resume`.
> **When to come here**: Come here to see how the nine instance domains (`10_student`–`90_governance_records`) are rendered, how UTF-8 Markdown links stay clean without `%E6` hex noise, how `refresh_on_session_close` updates just the active course and `memory.md` safely, or how `teaching_log.md` syncs `question.answer` clarifications.

### What the Program Does Here

```text
● Committed journal snapshot (never mutated by projections)
│
├─► A. Nine-Domain Notebook & Incremental Session-Close Refresh (views.py + view_locale.py + catalog.py)
│    ├─ Render clean ZH/EN pages (expanding all 14 built-in skills in domain 50; stripping machine debug noise)
│    ├─ Readable GFM links: keep UTF-8 characters intact while escaping space (%20), % (%25), ( (%28), ) (%29)
│    ├─ refresh_on_session_close: once session.close commits, refresh instance README.md and memory.md in place
│    │  (plus the course catalog and course README.md when the course is known), merging hashes into .notebook-manifest.json
│    └─ Conflict guard: report hand-edited target files as VIEW_CONFLICT under readable_pages while preserving the committed close
│
├─► B. Same-Source Handout & Learning Record Split (lesson_log.py + lesson_layers.py)
│    ├─ Block staging (classroom-reply / lesson-stage): safely append authorized text outside the managed region
│    │  (preserving existing bytes and reporting LESSON_STAGE_CONFLICT if the staged copy conflicts)
│    ├─ teaching_log.md: presented blocks, supplements, and sync_to_handout Q&A sections (reporting LESSON_LOG_CONFLICT
│    │  if the managed section was hand-edited or the file changed mid-write)
│    └─ learning_record.md: learner's original answers, judgments, feelings, and stopping points
│
├─► C. Non-Truncatable Resume Floor & Token Efficiency (resume_floor.py + token_efficiency.py)
│    ├─ Inject teaching_floor (teacher rules, top-pinned personal taboos, body_delivery guide), current_criterion,
│    │  cross-session continuation_orientation, and historical pacing_reference
│    └─ Summarize telemetry.jsonl by anchor, teaching mode, thread_role, and session_coverage
│
└─► D. Offline Fold Atlas Labs, 4D Comprehension Ruler, AR Sidecars & Host Mirror (lab_atlas.py + comprehension_ruler.py + ar_sidecar.py + host_memory_bridge.py)
     ├─ lab_atlas: enforce attributed prediction, conservation tolerance & zero external URLs before emitting offline dual-pane HTML
     ├─ comprehension_ruler: project four uncollapsed comprehension axes + unprobed-boundary warnings into course README & comprehension_atlas.html
     ├─ ar_sidecar: validate & preserve legal AR-NNNN.annotation.md commentary files across notebook rebuilds
     └─ host_memory_bridge: emit bounded read-only memory/host-profile.md (<= 2,500 B; never writes back to _store)
◉ Emit manifest-guarded Markdown / offline HTML views or compact read payloads (zero journal mutation)
```

> **Note on `resume` payload size**: The `< 8,500 B` budget benchmark targets a standard synthetic history fixture; in live courses, `resume` output scales naturally with course history and active recovery context.

### Module Summary

| Module | Responsibility |
|---|---|
| [views.py](views.py), [view_locale.py](view_locale.py), [catalog.py](catalog.py) | Full and incremental (`refresh_on_session_close`) nine-domain bilingual Markdown rendering, manifest conflict protection, and source/legacy catalogs. |
| [resume_floor.py](resume_floor.py) | Pure `resume` floor builder (`teaching_floor`, `current_criterion`, `continuation_orientation`, `pacing_reference`, `slim_presentation_full`). |
| [lesson_log.py](lesson_log.py) & [lesson_layers.py](lesson_layers.py) | Safe block staging, `teaching_log.md` (with `sync_to_handout` answers) + `learning_record.md` export, and legacy mixed-log separation. |
| [progress.py](progress.py), [evidence.py](evidence.py), [token_efficiency.py](token_efficiency.py) | Three-track progress views, multi-dimensional episode/credit Markdown, and role-aware token efficiency summaries. |
| [dialogue_export.py](dialogue_export.py), [host_memory_bridge.py](host_memory_bridge.py), [ar_sidecar.py](ar_sidecar.py), [lab_atlas.py](lab_atlas.py), [comprehension_ruler.py](comprehension_ruler.py), [private_projection.py](private_projection.py), [distribution_projection.py](distribution_projection.py), [state.py](state.py) | After-class exports, bounded `memory/host-profile.md` mirror, AR annotation sidecar preservation, offline Fold Atlas lab & 4D comprehension exports, private-review snapshots, `lite`/OKF projections, and `state.json` refresh. |
