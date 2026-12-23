# T2AG 0.5.0rc1 全景功能与程序流程图谱

> **这里放什么**：把 T2AG 从首次建档、冷热恢复、双模式单步课堂、错题抽查复测、停课局部刷新、三链账本与三宿主被动 Token 采集、**多复利回路模式与思维方法接替、四线门控有向图与技能三级保护**，到 **`0.3.4` 可验证科学 Fold Atlas、四维理解细度标尺、AR 旁路批注与 34 项诊断语义**的九张全景回路，用统一的字符框线图摊开呈现（个人实例运行 `notebook` 后也会在 `50_技能与规则/全景流程图谱.md` 生成实例侧可读图谱）。
> **谁写・谁读**：随产品版本同源维护；主要供学习者自己通读以掌控全局，也供开发者与教学 Agent 对照程序在底下究竟做了什么。
> **什么时候来这里**：想一眼看懂「整套系统是怎么转起来的」「讲义导读与逐步问答差在哪」「错题衰减链与方法积累链为什么不一样」「四线门控与三级技能保护管什么」时，直接翻阅本图谱。

[English Flow Atlas](t2ag-flow.en.md) · [中文使用指南](user-guide.zh.md) · [任务回路速查](task-loops.md) · [系统结构图](structure.md) · [实例目录说明](instance-layout.md) · [源码总入口](../README.md)

> 本文件是运行协议（[runtime-entry.md](runtime-entry.md) 及 `entry-*.md`）与五层源码的派生白盒视图，不单独立法；若与机器门或协议冲突，以协议与源码实测为准并同步修图。

**全图统一使用纯文本字符图（` ```text ` 围栏）。** 流程图编码的是系统的**意图、门控顺序与责任边界**：字符图在终端、代码编辑器、Git diff 与离线页面里长得完全一样，无需额外渲染层。

字符图记号：`●` 起点 · `▼` 动作 · `◇` 判断 · `├─ └─` 分支出口 · `◉` 终点 · `·` 后为该步的白盒补充说明。

---

## 图 1 · 首次建档与规划流

<!-- FLOW:first_run -->
```text
● 打开一个全新的目标实例目录（切勿对已有学习数据的实例重跑 init）
│
▼ init --language zh|en       · 建立三链创世账本、_store 布局、默认教师 T001、不可覆盖红线 overlay 与默认牌组
▼ 校验身份与新实例信号        · identity / home 确认尚无已激活课程，进入首次认识流程
│
◇ 一次自然对话：目标 + 材料 + 偏好  · 停顿 A：想学什么、用什么教材、时间预算与表达禁忌，全部可跳过
│  └─ 未说的事项 ─→ 诚实记为 not_provided 或标明「规划假设」，绝不用默认档位冒充学生事实
│
▼ 回显已收到的条件与假设      · 不再开第二轮问卷盘问
▼ 展示完整可修改的参考学习方案 · 说明课程类型（Mastery / Project / Praxis）、学习模式、默认教师 T001 与时间安排
│
◇ 学生确认、修改还是否决方案？ · 停顿 B：决定权完全在学生
│  ├─ 修改 ─→ 按学生意见调整后重新展示完整方案
│  ├─ 否决 ─→ 记录方案已否决保留历史，不强行建课
│  └─ 确认 ─→ 进入内部原子建档（不再设第三次确认停顿）
│
▼ 同链提交建课与激活计划      · 建立课程（如 MATH101）、首个活动、教师映射与课程组（如 G01）
▼ notebook 生成九大域可读目录 · 产出根 README.md、memory.md 与九大域阅读面（沿用实例已保存的目录布局）
│
◇ doctor 检查通过（0 FAIL）？
│  └─ 否 ─→ 先修复状态异常，不带病开讲新内容
│
◉ 只向学生展示课程、模式与第一步 · 隐藏内部对象版本号与机器字段，直接进入图 2 开启第一节课
```
<!-- /FLOW:first_run -->

**程序在底下做了什么**：初始化不靠模型照着模板手抄 Markdown，而是由 `core/dualchain_migration.py` 与 `domains/student/teachers.py` 在 `_store/` 内一次性建好 `transactions.jsonl`、`governance.jsonl`、`telemetry.jsonl` 三条哈希链，并写入内建教师 `T001` 与 7 条不可覆盖的防剧透/情绪红线。如果前置校验失败，不会在磁盘上留下半个残缺课程。

---

## 图 2 · 冷/热会话恢复与读源门（含跨会话续讲定位）

<!-- FLOW:recovery_and_source -->
```text
● 学生进入对话（例如说「继续 MATH101」，或只说一句「上课」）
│
◇ 只说了「上课」而未指明意图？
│  └─ 是 ─→ 先简短询问：接着上次停点继续，还是先做复习/抽查？等学生选定再推进
│
▼ 解析 runtime/installation.json → 运行 resume <course> [--session <sid>]
▼ core/journal 走检查点增量重放，projections/resume_floor 拼装恢复上下文：
│  ├─ teaching_floor（不可裁减底线）：生效教师核心规则 + 置顶个人表达禁忌（personal_taboos） + 交付模式一句释义
│  ├─ current_criterion：若当前块已有冻结判据，直接内联，防止跨对话判答漏看标准
│  └─ pacing_reference：同课程历史已完成课次的平均块数与字数参照，供拆块备课对标
│
◇ 属于同会话热续接，还是新对话冷恢复？
│
├─ [分支 A：同会话热续接（same_session == True）]
│  ├─ 复用本会话已实读且未发生变化的教材 Scope，不重复整窗重扫
│  ├─ 偏好长文与呈现全文只给按需指针，节省上下文窗口
│  └─ 若需在已读 Scope 内补新块 ─→ 用 lesson.prepare_next 原会话续备，不重开 session
│
└─ [分支 B：新对话冷恢复（same_session == False）]
   ├─ 历史许可票与历史扫描一律作废，绝不跨对话自动继承推进权
   ├─ 若当前课次已开场（opening_confirmed == True）且未完结：
   │  └─ 读取 continuation_orientation（已完成块标题清单 + 当前块位置 + 接续提示）
   │     ─→ 教师先用 2–3 句温和交代上次停点、本节所在位置与（如需）课首抽查原因，绝不冷抛裸题
   └─ 若当前活动为教材课（textbook Lesson）：
      ▼ 执行本会话 LessonScope 逐页实读门（准备快照 ≠ 当轮已读，扫描 ≠ 课堂已讲）
      ├─ 版式敏感页或未判定页 ─→ 必须读取整页渲染图（PNG）
      ├─ 已人工确认纯文本可用页 ─→ 读取 verified_text 全文
      ├─ 缺少本课版本或覆盖 → read preparation-dependencies ACTIVITY → 按需复核已变的页
      └─ 切块备课硬核对：当历史 verified_text 与原书扫描 PNG 并存时，切块前先运行 source-edition-check RECEIPT
         对照两边记录的小节标题、例题编号与定理顺序（新建 preparation.create 同样强制核验，同 Scope 未变沿用旧回执），严禁漏题
         可一次核多页 → 独立题目并行拟稿 → 教师审查备课批次 → act --batch → 按回执更新版本
│
◉ 达到可教学就绪态（learning-ready） · 进入图 3（正课循环）或图 4（课首抽查门）
```
<!-- /FLOW:recovery_and_source -->

**程序在底下做了什么**：长对话或换窗口最容易出现的毛病是「老师忘了学生讨厌空泛比喻」「忘了当前题的判分标准」或「一上来没头没尾甩一道题」。`0.3.3` 由 `projections/resume_floor.py` 从教师模板和学生档案同源提取精炼底线置顶放进 `resume` 顶层，让核心教学红线始终处在模型的视野正中央（测试中的 `< 8,500 B` 预算针对标准合成压测基准，真实课堂的恢复包大小会随课程历史与待核上下文自然浮动）。

---

## 图 3 · 双课堂单步循环、块间过渡三步与「我思考一下」静默分支

<!-- FLOW:classroom_dual_loop -->
```text
● 进入当前课次正课循环（每轮至多展开一个新教学块）
│
◇ 本课首次开讲，或 opening_confirmed 尚未完成？
│  └─ 是 ─→ 展示整课内容概览 + ASCII 字符知识树（标明主干、分支与依赖）
│           ─→ 询问学生对路线的感受及是否进入第一块 ─→ 确认后提交 session.opening
│
◇ 存在到期或策略要求的课首错题抽查（见图 4）？
│  └─ 是 ─→ 先走完 retest.plan 抽查或由学生显式 retest.skip，才能签发本会话首张新块许可票
│
▼ 为当前块冻结判据（criterion），取得针对该块的单次许可票（ticket.issue）
│
◇ 当前块采用哪种课堂教学模式（teaching_mode）？
│
├─ [模式 A：handout_guided · 讲义导读（默认配 log_first 交付）]
│  ├─ 1. 教师将完整讲解/推导/例题题面保存在 block.body
│  ├─ 2. 若涉及跨页：先在聊天展示上一页覆盖清单、宣布「翻页：PDF N / 书内 M」与新页课堂树，
│  │     再将上述真实事实填入请求 page_turn（或经 --page-turn 传给 lesson-stage）
│  ├─ 3. 运行 classroom-reply FILE（传入已获票 ticket_id、一句路标与单句短问）：安全将本块正文暂存进固定
│  │     exports/<课程>/<课次>/teaching_log.md（保留原手写内容与换行），生成三行指路短卡
│  │     （其他讲义交付方式或恢复已消费票的历史回执仍用 lesson-stage <ticket>）
│  ├─ 4. 宿主在聊天框向学生发出这张「三行指路短卡」：
│  │     ├─ 第 1 行：独立成行的可点击讲义真实行号链接
│  │     ├─ 第 2 行：一句本块结构路标（严禁在聊天框重贴讲义正文或完整推导刷屏！）
│  │     └─ 第 3 行：末尾单句确认短问（例题首块只给题面停下等思路；长证明一次只走一支）
│  └─ 5. 实际向学生展示链接后，提交 block.present，再运行 lesson-export 刷新讲义与独立 learning_record.md
│
└─ [模式 B：stepwise_qa · 逐步问答（配 direct_chat 微步推进）]
   ├─ 1. 先保存本块核心目标主干与冻结判据，不在开头倾倒整篇讲义
   ├─ 2. 在聊天中按微步一问一答推进推导或概念辨析
   └─ 3. 核心主干在对话中真正走通后，提交 block.present 与当轮真实作答记录（中途停下只存停点）
│
◇ 学生回应分支（含「我思考一下」静默保护）：
│
├─ 学生说「我思考一下 / 等我想想 / 我先自己算」
│  └─► 立即进入静默等待（classroom-reply 遇到 pause 请求或上述暂停短句也会无需读实例直接返回一句安静应答，由宿主发送）：
│      零推导、零提示、零追贴新题、不凑单落盘！安静停在当前门等学生下一句
│
├─ 学生提出疑问，或要求暂缓当前块
│  ├─ 提疑问 ─→ 登记 question.open → 原地解答澄清 → 提交 question.answer
│  │            （若该答疑对复习有长期价值，传 sync_to_handout=True 自动同源写入 teaching_log.md 受管答疑节并返回行号；
│  │              若只是本块简短补充用 block.supplement.record，长证明或补漏题须改用 lesson.prepare_next 拆成独立新块）
│  └─ 想暂缓 ─→ 提交 block.defer（或 block.confirm outcome="deferred"），挂起本块未闭疑问，稍后可用 revisit 回到本块
│
└─ 学生给出确认题作答
   ▼ 对照冻结判据判答（保留学生原话与首次判断；若只给最终得数未写过程，先追问关键步骤）
   ▼ 用 comprehension.assess 原子提交学生原答与教师判断（分别保留双方归属；同链多动作也可 act --batch，未拿到持久化回执绝不称「已保存」）
   │
   ◇ 理解确认硬条件已满足（判对）？
   ├─ 否 ─→ 按错因针对性引导或按提示梯推进，留在当前块重新确认（可按实登记错题）
   └─ 是 ─→ 本块只有一个确认门，块间过渡分三步
            ├─ ① 点明学生最新作答中答对了什么
            ├─ ② 必问这一步听起来顺不顺、有无疑问。理解、感受、疑问三项都满足时自动闭合
            │     ├─ 有疑问先记 question.open，解答后经学生确认已解决才记 question.close
            │     └─ 有未表达项或需携带未解疑问时，老师可写明理由，用 block.confirm outcome="proceed" 闭合本块
            │        携带的疑问仍未关闭，结课时须核对
            └─ ③ 本块闭合后，点名下一块并取得学生对该块的一次性授权。本轮已明确授权就不重复问
│
◉ 若本课仍有未完成块则回到循环顶部；全部块闭合且学生同意收尾则进入图 5
```
<!-- /FLOW:classroom_dual_loop -->

---

## 图 4 · 课首抽查、习题独立提示门与错题正式复测流

<!-- FLOW:retest_and_practice -->
```text
● 错题与练习证据入口
│
├─ [入口 1：独立习题活动 Exercise]
│  ├─ 保持教材原题顺序与教学顺序分离，首次只展示当前题面，保护学生独立尝试
│  ├─ 若启用三级分级提示闸门（Hint Gate）：
│  │  ├─ 问一般概念 ─→ 只解释该概念本身，绝不自动桥接点破当前题做法
│  │  └─ 请求方向提示 / 指定资料 / 完整解答 ─→ 绑定当前题号逐级单独授权，受助情况如实记入独立性维度
│  └─ 提交真实作答（文字 / 手写原图存入只读 blobs/）→ 逐题对照冻结判据批改：
│     ├─ 独立正确 ─→ 保留完整证据
│     └─ 部分正确 / 错误 ─→ 登记错题（mistake）及根因，未解疑问记入问题库（question）
│
└─ [入口 2：课首抽查与错题周期复测回路]
   ▼ 新会话准备签发第一张新块许可票前，domains/course/retests.py 检查课首抽查门
   │
   ◇ 课程存在活跃/到期错题且本课次尚未处理抽查？
   ├─ 学生明确选择先不抽查 ─→ 提交 retest.skip（留痕放行正课，错题保留下次提醒）
   └─ 正常执行课首抽查     ─→ 提交 retest.plan 生成变式抽查题（variant.create 强检合法字符串题号 INVALID_PROBLEM_ID 与正式复测原题干防重 RETEST_REPETITION；
                                 criterion.create 强检未决复测槽位齐全 RETEST_SLOTS_INCOMPLETE，绝不拿原题背答案充数）
                                │
                                ▼ 学生作答变式题 → 记录抽查执行（execution）与评价证据
                                │
                                ◇ 严格分离「抽查执行流转」与「正式错题周期计次（credit）」：
                                ├─ 独立答对（无实质提示、未被剧透） ─→ 正式推进错题复习周期 / 满足条件转入维护态
                                ├─ 受提示后答对                     ─→ 记受助有效练习，不冒充独立迁移计次
                                └─ 题目提前泄露（contaminated）      ─→ 标记污染作废，保留原错题周期重排后续复测
                                │
                                ▼ 抽查门闭合（计次异常若需复核可作为待办带走，不卡死正课开讲）
                                ◉ 放行进入图 3 正课新块
```
<!-- /FLOW:retest_and_practice -->

---

## 图 5 · 结课、停课局部刷新与课后讨论流

<!-- FLOW:close_and_partial_refresh -->
```text
● 学生提出「今天先学到这里 / 下课」（或本课全部教学块已完成准备收课）
│  （注：课中普通保存随时可做，绝不自动暂停或关闭当前活动；维护登记 gov.maintenance.complete 后建议换干净新对话再上课）
│
◇ 只结束本次会话？是 ─→ 直接走下方 session.close，保留活动和停点
▼ 要正式结束活动时，运行只读 close-prepare <activity>
│  └─ 单快照汇总本课已覆盖块、未做部分、本轮作答成绩、带走的未闭疑问与暂缓块（宿主支持时可派只读子代理并行核对草稿）
│
▼ 保存完整结课复盘正文，并在聊天框向学生展示 **至多 8 行** 核心要点（附完整复盘查阅入口）
│
▼ 展示拟议结论（completed / closed_incomplete）和剩余事项
│  └─ 仍有未闭疑问时，先解决再报完成，或以未完成结课并保留疑问
▼ activity.close.propose 将所示复盘和结论存为待确认提议（pending_close）
◇ 学生对该版提议如何决定？
├─ 明确继续学 ─→ 按学生决定用 activity.close.withdraw 撤回该版提议，回到原停点继续
├─ 修改复盘 ─→ 重新核对并展示新版，重新提议，等学生决定
├─ 未明确同意 ─→ 保留待确认状态，停在此处
└─ 明确同意该版及其结论 ─→ 用 activity.close.confirm 确认活动结课
│
◇ 本次会话也要结束吗？否 ─→ 保持会话开启，停在此处
▼ 要结束会话，另用 session.close（写入真实开始时间与时长，按学生时区折算学习日）
│
▼ 停点与学习时长落入账本后，service/execute 自动执行停课局部刷新（projections/views.refresh_on_session_close）：
│  ├─ 1. 读取现有 .notebook-manifest.json，仅重算本次关键页面：
│  │     实例首页 README.md + memory.md（若关联具体课程，一并刷新课程总目录与当前课程主页）
│  ├─ 2. 手改冲突保护：对比目标页磁盘哈希与清单指纹，刷新结果写入回执 readable_pages
│  │     ├─ 若发现学生手改过目标页 ─→ 在 readable_pages 提示 VIEW_CONFLICT 保护原稿不覆盖，已落盘的停课记录绝不回滚
│  │     └─ 无手改冲突             ─→ 仅覆写这几页最新停点（可读中文/英文链接无 %E6 乱码），合并更新 .notebook-manifest.json
│  └─ 3. 安全红线：未参与局部刷新的其余数百个受管阅读页保持原字节不动，绝不当成 stale 页面误删！
│
◇ 结课后学生顺手追问延伸问题或闲聊探讨？
│  └─ 是 ─→ 记入中性 dialogue 流（按需导出至课后讨论页或 inquiry-export），不倒改已闭合课次的停点与覆盖率
│
◉ 停点已稳妥落盘；局部阅读页同步刷新（若遇手改则在 readable_pages 提示 VIEW_CONFLICT 保护原稿）
```
<!-- /FLOW:close_and_partial_refresh -->

---

## 图 6 · 三链账本分流与三宿主被动 Token 采集归因流

<!-- FLOW:tri_stream_and_host_usage -->
```text
● T2AG 实例内部存储（instance/_store/）与本地宿主日志协同全景
│
├─ [上半部：1 主 + 2 副物理三链分储（Journal v4 / checker 2 / rules10）]
│  │
│  ├─ 学习主链 transactions.jsonl ◄── 课堂、备课、作答、判断、复测、阅读、实践、计划（支持同链 act --batch 原子提交）
│  │     └─ 派生检查点 state.json ──► 驱动 resume、teaching_log.md、learning_record.md 与九大域阅读页
│  │
│  ├─ 治理副链 governance.jsonl   ◄── 实例自定义规则（gov.rule.*）、问题追踪、历史对账与 maintenance-complete
│  │     └─ 派生检查点 governance.state.json ──► 驱动治理记录域（changelog.md、problemlog.md），零扰动学习主链版本号
│  │
│  ├─ 只读原件仓 blobs/<sha256>   ◄── 教材 PDF、扫描页图、手写作答图片与迁入原件（落盘即只读，内容寻址永不重名覆盖）
│  │
│  └─ 遥测副链 telemetry.jsonl    ◄── 课中附带 --telemetry 或课后 host-usage --apply 批量幂等追加的 Token 跨度
│
└─ [下半部：三宿主被动 Token 采集与 time_slice_v1 归因流（无需课中自报、无需改宿主）]
   │
   ● 运行 python -m t2ag_next --instance <abs> host-usage --host {codex,antigravity,claude,all} [--since <ISO>] [--apply]
   │
   ▼ 1. 提取实例时间轴（service/host_usage.extract_instance_timeline）
   │  └─ 从主链与治理链提取全部已提交事务 request_id、各 session 起止时刻与每次 block.present 时间戳
   │
   ▼ 2. 三宿主只读适配器扫描本地会话日志
   │  ├─ Codex 适配器（codex.v1）：解析会话 JSONL 累计差分 exact 用量，识别 user / subagent / guardian_review 审批线程，
   │  │                            并提取最新配额快照 latest_rate_limits
   │  ├─ Antigravity 适配器（antigravity.v1）：解析 transcript 步骤级 exact 用量，串联 invoke_subagent 与 swarm_worker 子会话
   │  └─ Claude Code 适配器（claude_code.v1）：解析 ~/.claude/projects/**/*.jsonl，按 message.id 去重归并 input/cache/output 并关联子代理
   │
   ▼ 3. 被动两级匹配 + 父子线程树递归继承
   │  ├─ M1 匹配：线程工具调用中显式出现了指向本实例的 --instance 路径
   │  ├─ M2 匹配：工具输出中出现了本实例已持久提交的事务回执 request_id
   │  └─ 树继承：沿父子调用链整树继承实例归属，保留每个子线程的真实 ext.thread_role
   │
   ▼ 4. 时间切片归因（time_slice_v1）
   │  ├─ session.start 至首块呈现前 ─→ 归入开课准备锚点（opening）
   │  ├─ block.present 活跃窗口内   ─→ 归入对应教学块锚点（block + 当块 teaching_mode）
   │  ├─ session.close 后同树追问   ─→ 归入结课后讨论锚点（after_close）
   │  └─ 非本实例或会话外调用       ─→ 列入 unattributed 统计，绝不伪造归属
   │
   ◇ 是否带 --apply 参数？
   ├─ 否（默认只读预览） ─→ 输出候选跨度数、按宿主/角色/锚点小计、交叉核对差额与 latest_rate_limits（实例磁盘 0 改动）
   └─ 是（幂等写入）     ─→ 按 request_id 过滤已记录项，原子追加新跨度至 _store/telemetry.jsonl（配额快照永不写入实例）
   │
   ▼ 运行 read token-efficiency
   ◉ 查看按锚点、双教学模式对比、线程角色（by_thread_role）与会话覆盖率（session_coverage）汇总的真实 Token 账单
```
<!-- /FLOW:tri_stream_and_host_usage -->

---

## 图 7 · 多复利回路模式与思维方法接替流

<!-- FLOW:compounding_loops -->
```text
● 新学习信号（流量 flow）在课堂、练习、跨书阅读或持续实践中产生
│  （核心铁律：复利的载体是「存量 stock」而非单轮产出；入册判据 =「恢复力在谁手里」）
│
◇ 按恢复力归属与存量目标分流为三类角色（严禁把纯追加历史日志如 changelog 强凑入册）：
│
├─ [子型 1：纠错衰减型 · 平衡回路（六要素：对象 / 事前或事后时机 / 归因层禁外因 / 唯一消费方 / 退出 / 再入）]
│  ├─ 隐喻：清偿负债 —— 误差存量趋零，抽查频率递减，债清即退出，旧错复发必有再入入口
│  ├─ 事后归因型实例：各课 mistake 错题链（如 MATH101 错题库，domains/course/retests.py）
│  │  └─ 归因限概念/规则/流程层（禁推给粗心或运气）→ 唯一消费方=课首变式抽查
│  │     → 独立三次答对转 maintenance（退出密集期）；六次未过转 aged；陈年卷抽中答错重回强化（再入）
│  └─ 事前存证型实例：持续实践 EG 纪律链（如 EG-101 自律决策日志，domains/support.py）
│     └─ 事前写预测论点与止损线 → 定期复盘消费改规则 → 连续达标期满 retired；同标签复发重开计数再入
│
├─ [子型 2：积累增强型 · 校准回路（五要素：每轮流量 / 唯一存量 / 人机分工 / 有界压缩 / 可观察校准信号）]
│  ├─ 隐喻：持有复利资产 —— 理解精度无上限且学习者非平稳，永不退出；头号失效模式=「只积累不校准，自信地错下去」
│  ├─ 实例：复利域中的认知画像与思维方法链、EG 持续生词/品味积累链（domains/compounding.py + domains/support.py）
│  ├─ 有界压缩：里程碑提炼进唯一存量后，原始条目保留关闭指针退役，严防无限只追加膨胀
│  ├─ 教师报出下一步 → 同课匹配 → 核原答、在先帮助与更正 → 采用或放下
│  │  学生可随时反馈或叫停。获准的原话可供下次参考。独立作答时不展开
│  └─ 强制校准闭环（method_use → method_feedback）：
│     ▼ 仅在真实改变本次教学或解题后登记 method.consume（method_use；目录浏览发现绝不算消费）
│     ▼ 后续拿到真实变式表现后登记 method.feedback.record（method_feedback）：
│       ├─ supported    ─→ 标 observed_support（预测命中，存量变准）
│       ├─ contradicted ─→ 标 review_needed（预测落空，写明修正条目与新 probe，严禁静默覆盖旧判断）
│       └─ uncertain    ─→ 保持待验，安排下一轮可观察触发点
│
└─ [回路部件：流量台账（不是第三种子型 —— 驱动力与存量均在外部，关闭 = 结算而非自驱衰减）]
   ├─ 课程 question 疑问台账：学生提问记 open → 课堂解答转 answered/closed 结算；学生复问则重开回看
   │  └─ 集合层模式跨课沉淀进复利域画像；若疑问背后实为知识错误，按边界规则转投 mistake 衰减链（不双开消费方）
   └─ 治理 problemlog / issue 台账：系统与流程案例结算至技能与规则域或机器检查；同类复发则重开并累加计数
│
▼ 二阶积累专列：思维方法九步提炼与四态接替闭环（builtin/methods ·「快速压缩，但延迟承诺」）
│  ├─ 准入门槛：≥2 题重复路径 / 学生主动指认旧路径 / 高迁移单错 / 既有画像升级训练协议（普通算错与一次听懂不入）
│  ├─ 候选综合保护：允许快速复用熟悉结构建候选综合，但严禁吞掉原始定义分歧、量词/方向差异与失败反例
│  ├─ 九步提炼主链：
│  │  1.捕捉旧路径原话 → 2.分类失效源 → 3.建立新旧分叉对照 → 4.识别触发线索（trigger）
│  │  → 5.生成停止信号（stop_signal）→ 6.生成最小替代动作（replacement_action）→ 7.建立因果解释
│  │  → 8.阶梯撤除提示安排变式调用（完整提醒 → 仅触发词 → 零提示）→ 9.凭真实证据更新接替状态
│  └─ 四态接替晋级门（模式确认态与方法接替态严格分离，绝不随时间自动晋级）：
│     ├─ candidate  ─→ 有试用价值证据，尚无独立变式迁移表现
│     ├─ reinforced ─→ 至少一次在变式问题中成功调用（允许受助，须如实记录提示强度）
│     ├─ automatic  ─→ 间隔 ≥ 1 天、至少两道表面不同问题中，无教师提示主动识别触发线索并执行最小替代动作
│     └─ superseded ─→ 被更一般、更可靠或动作成本更低的新方法取代（保留来源与取代关系）
│
◉ 各司其职的多复利网络闭合：债清者有序退出，长青者受反例校准，建议经无提示变式沉淀为真习惯
```
<!-- /FLOW:compounding_loops -->

**程序在底下做了什么**：很多笔记系统最后沦为「只进不出的坟场」或「AI 顺着自己上次编的画像继续自我强化」。T2AG 把 Fable 复利回路模式落进了 [domains/compounding.py](../t2ag_next/domains/compounding.py)、[domains/support.py](../t2ag_next/domains/support.py) 与 [domains/course/retests.py](../t2ag_next/domains/course/retests.py)：独立做题或抽查运行期间自动抑制剧透式方法提示（`withheld_during_independent_work`）；浏览方法目录永远不记消费（`discovery_is_not_consumption`）；每条积累型方法调用（`method_use`）都挂着校准状态，一旦实测反驳（`contradicted`）立即翻为 `review_needed`，从机制上拦住“把听懂一句建议冒充习惯养成”。经典接替范式**「快速压缩，但延迟承诺」**正是这一哲学的缩影：遇到“它本质上就是……”的强确定感（触发线索）时先亮停止信号，标为候选并写出至少一个剩余差异或寻找一个失败反例（最小替代动作），核验通过再正式承诺。

---

## 图 8 · 过程管理、四线门控有向图与技能三级保护流

<!-- FLOW:process_and_skill_governance -->
```text
● 过程对象总纲：门（Gates）· 流程（Flows）· 有向图（Directed Graph）
│  （反漂移铁律：索引与图只放指针，绝不复制规则正文；新增或修改任何门与流程，必须同批更新图谱）
│
├─ [四线门控有向图：一次会话与跨会话演化的职责边界]
│  │
│  ├─ A 教学线（管一次课堂对话怎么往下走 · 正文归 runtime-entry.md / entry-teaching.md）
│  │  ├─ ① 本块确认门 ── 按冻结判据判对最新作答，才满足理解要求
│  │  ├─ ② 同门内必问感受与疑问。实际疑问先登记，未表达项与未解疑问按图 3 的 proceed 分支处理
│  │  ├─ ③ 下一块授权门 ─ 管【控制权】：一轮一块，「继续」一次性有效、用后即作废（删 ③ 则 Agent 走飞）
│  │  ├─ ④ 习题提示闸门 ─ 唯一由【学生开关】的门，按题号与提示等级单独授权梯子
│  │  └─ ⑤ 门留痕 ────── 不是门，是每次过门在 transactions.jsonl 中只追加不改写的审计留痕
│  │
│  ├─ B 施工与维护线（管 Agent 能不能动文件与规则 · 正文归 entry-save.md / access-authority.md）
│  │  ├─ 个人实例根即生产环境（direct_user） · 内容裁决与工单闸门步骤由学生一句话显式批准
│  │  ├─ 授权不可放大（一句批准绝不自动推出后续步骤） · 未获当次明确授权严禁执行 Git 写操作
│  │  └─ 治理维护闭合（gov.maintenance.complete）写入治理链后，换干净新对话再恢复上课
│  │
│  ├─ C 机器线（不依赖任何人“记得跑” · 正文归 entry-checks.md / domains/governance/rules.py）
│  │  ├─ Doctor 确定性检查：只有可复现、可定位、违反现行契约的事实才判 FAIL；按变更面选最小充分检验级防越级
│  │  ├─ R-GATE 规则准入门（Q0 失败可见性拒收线）：
│  │  │  ├─ 第一问不是“话对不对”，而是“违反时仓库有没有可观测差异”
│  │  │  ├─ 拒收“要诚实/别偷懒”等失败无差异的品性口号 ——【假保障比没有保障更毒】
│  │  │  └─ 0.3.3 机器契约（gov.rule.register）：声明 check/tool（program 强制）须绑定真实已注册
│  │  │     implementation_ref 与负例单测引用 negative_test_ref（tests/<file>.py::<case>）；
│  │  │     声明 context/prose 软约束须如实写明 accepted_risk，严禁伪称程序强制（RULE_FALSE_PROGRAM）
│  │  └─ 两振出局（STRIKE_LIMIT = 2）：问题首次登记后，若同一根因又连续复发满 2 次，doctor 即报出待落实机器防线（issue.machine_landing_due）；
│  │     此后不能再用口头或上下文叮嘱软结案，须补齐真实检查/工具、失败信号与负例测试引用才能关闭
│  │
│  ├─ D 跨边界线（管什么能出门、外部材料怎么引 · 正文归 entry-external.md / distribution.py）
│  │  ├─ 公开与分享写盘前四道隐私门：白名单源头隔离 + 私词与路径模式 0 命中 + 净室双语冒烟 + SHA256 清单
│  │  ├─ 云端非受信记录隔离（retain_only / evidence_only），未经本地核验绝不篡改正式停点
│  │  └─ 跨项目引用 T1 两档合同（domains/course/references.py）：frozen 锁死 SHA256 防静默漂移（EXTERNAL_DRIFT）
│  │     vs copy_on_use 按次校验并留存原件快照
│  │
│  └─ 横切全线 · ⑥ 取证纪律与「学生精熟 × 模型数据薄」负相关危险格
│     ├─ 约束「作出断言」动作本身：任何面向学生的断言须带原话锚、文件指针或持久回执；配齐冷会话读源门防“该读没读”
│     └─ 为什么不能随学生熟练度放松核验：学生熟悉度与模型语料密度不保证同向！在小众或私有系统（如 T2AG 自身）中，
│        处于【学生精熟 × 模型数据薄】负相关危险格 —— 人越熟越易松懈，模型恰恰最缺训练数据最易编造，故取证纪律永不降级
│
└─ [程序性记忆三级分级保护流：技能与规则域（沿用实例已保存布局）]
   ▼ 区分「程序性记忆（怎么做一件事）」与「事实/案例日志（记 memory.md / problemlog.md，不乱造新流程）」
   │
   ◇ 准备新增或修改某条技能流程 / 自定义规则？
   ├─ 00_元治理（00_meta）
   │  └─ 功能判据为主（管规则、问题、修复与技能自身生命周期）+ 再生判据校验（抽走无上游正本即不可再生）；
   │     修改默认走 diff-patch，改动具名硬边界须登记规则迁移闭包
   │
   ├─ 10_核心流程（10_core）
   │  └─ 准入：学生明确要求长期保留 / ≥3 次重大修订且 ≥12 关键步 / 13 天内触发 >5 次；
   │     长期保护，禁止自动归档或随意合并，大改同样守 diff-patch 与迁移闭包
   │
   └─ 20_常规流程（20_ordinary）
      ├─ 创建 8 门槛：非一次性 · ≥6 关键步 · ≥6 工具调用 · ≥1 次纠错反馈 · 可跨课泛化 · 7 天不过时 · 无现成覆盖 · 写清触发/IO/坑
      ├─ 冷门折旧观测：运行 skill --category custom_rule --as-of YYYY-MM-DD（或 skill rule/<id>）只读查看现役常规自定义规则的闲置天数——
      │  距最近一次有明确日期记录的使用满 14 天标为冷门观察（cold_watch），满 40 天列为归档候选（archive_candidate），缺少可靠日期标为 unknown；只做提醒，退役仍由人拍板
      └─ 安全铁律：【唯一副本永不自动删除】，归档永远先预览并由人拍板；实例内严格分列
         内建流程（builtin）/ 现役自定义规则（active_rule）/ 旧版只读参考（legacy_reference）（未分级目录仅放历史缺标导航）
│
◉ 教学有节奏、改档有边界、准入验负例、技能有分级 · 整套系统在长期演化中保持自洽可信
```
<!-- /FLOW:process_and_skill_governance -->

**程序在底下做了什么**：旧版 Fable 总结出的两大血泪教训是——「删掉确认门会讲错照走，删掉下一块授权门会直接走飞」以及「写一句没有失败可见性的品性口号，只会制造让人盲目安心的假保障」。`0.3.3` 起将这套过程治理固化进源码：教学门 A 线由 `domains/course/learning.py` 逐块验票；机器门 C 线由 [domains/governance/rules.py](../t2ag_next/domains/governance/rules.py) 在 `gov.rule.register` 时强验 `protection in {'meta', 'core', 'ordinary'}`、区分 `program` 强制（必填 `implementation_ref` + `negative_test_ref`）与软约束风险声明（`accepted_risk`），并用 `STRIKE_LIMIT = 2` 追踪重复发作的问题；跨边界 D 线由 [domains/course/references.py](../t2ag_next/domains/course/references.py) 与 `distribution.py` 守住外部漂移与零隐私底线。

---

## 图 9 · 可验证科学 Fold Atlas、四维理解标尺、AR 长文旁路与诊断语义流（`0.3.4`）

<!-- FLOW:verifiable_science_and_ruler -->
```text
● 科学论证、深度理解核验、长篇细读或可审计体检入口（全部只读派生或受保护旁路，绝不污染学习主链）
│
├─ [分支 A：分层可验证科学与离线双栏 Fold Atlas（projections/lab_atlas.py · lab-export <spec>）]
│  ├─ 日常概念与小题 ─→ 轻量量纲分析、极限趋势或双路径快检（不滥建重型实验）
│  └─ 里程碑 / 反直觉科学探究 ─→ 运行 lab-export <spec> 依次通过三道硬门：
│     ◇ 门 1 · 是否绑定可归因学生盲猜原文（attempt/block/response 真实记录）？
│     │  └─ 否 ─→ 拒绝导出（PREDICTION_REQUIRED），严禁先给仿真动画再问猜想
│     ◇ 门 2 · 是否至少有一条有效分支，且每条有效分支的每个采样点都满足守恒或不变量残差的容差要求？
│     │  └─ 否 ─→ 拒绝导出（INVARIANT_CHECK_FAILED）
│     ◇ 门 3 · HTML/SVG 是否零外链、全量转义且无手改冲突？
│        └─ 否 ─→ 拒绝导出（EXTERNAL_ASSET_FORBIDDEN / LAB_EXPORT_CONFLICT）
│     ▼ 通过全部三门 ─→ 导出纯离线双栏交互 HTML（实线成立 vs 虚线越界、分叉切换与盲猜对比）
│
├─ [分支 B：四维理解细度标尺与课程图谱（projections/comprehension_ruler.py · comprehension-atlas <course>）]
│  ▼ 只读扫取该课全部已提交作答、判评与复测证据（绝不折叠为单一总分）
│  ├─ 四条独立正交维度：[前提拆解 · 边界与反例 · 辨伪抗干扰 · 跨期独立保持]
│  ├─ 严格核验口径：仅无提示独立通过（independent）计为 verified，受助通过单独留痕
│  └─ 盲区探测：命中「已判正确且独立，但边界或辨伪未探测」─→ 显式标出 fluent_terse_unprobed_boundary 告警
│  ▼ 渲染进当前课程主页的矩阵表（按实例已保存布局定位），并导出单文件离线 exports/<课程>/comprehension_atlas.html
│
├─ [分支 C：AR 长篇细读旁路批注（projections/ar_sidecar.py · ar-annotation <reading_id> <file>）]
│  ▼ 校验 reading/<AR-NNNN> 已登记、文件名严守 AR-NNNN.annotation.md 且无路径穿越/符号链接
│  ├─ 默认保护已有文件（AR_SIDECAR_EXISTS）；全量 notebook 经 catalog.is_preserved_user_sidecar 保留不误删
│  └─ 非法命名、跨 ID 错放或未登记孤儿注解 ─→ 扫描器报 AR_SIDECAR_INVALID
│
└─ [分支 D：Doctor 34 项诊断语义入册与跨宿主只读画像（service/doctor_registry.py + projections/host_memory_bridge.py）]
   ├─ doctor --semantics [CODE] / read doctor-semantics ─→ 返回全部 34 项 / 13 族的四问语义（归属/管什么/退场策略/删去失明什么）
   │  └─ 同步以可折叠 <details> 嵌入治理记录域首页，单测双向锁死防未来出现孤儿检查
   └─ notebook 刷新单向生成 memory/host-profile.md（<= 2,500 B）：三宿主共享只读概览，手改绝不反写 _store
◉ 科学论断可证伪、理解深度不压缩、长文批注有护栏、机器检查全透明
```
<!-- /FLOW:verifiable_science_and_ruler -->

**程序在底下做了什么**：`0.3.4` 在零新增 `rules6` 账本动作的前提下，把四块容易流于口号的学习体验落成了机器硬门：[projections/lab_atlas.py](../t2ag_next/projections/lab_atlas.py) 在导出物理/数学交互仿真前强检真实学生盲猜与数值残差；[projections/comprehension_ruler.py](../t2ag_next/projections/comprehension_ruler.py) 直接从既有账本证据抽出四维理解细度并暴露「学生精熟 × 边界未测」盲区；[projections/ar_sidecar.py](../t2ag_next/projections/ar_sidecar.py) 让长篇细读笺注在 `notebook` 刷新下安全共存；[service/doctor_registry.py](../t2ag_next/service/doctor_registry.py) 让每一项 `doctor` 诊断检查都能回答「为什么留着它」。

---

## 延伸阅读与代码对照

- 想按具体任务查命令与最小动作回路：见 [可复用任务回路速查](task-loops.md) 与 [动作请求指南](action-guide.md)。
- 想查全部机器错误码与门控返回点：见 [门与流程表](gates-and-flows.md)。
- 想深入核对五层源码模块：见 [core](../t2ag_next/core/README.md) · [domains](../t2ag_next/domains/README.md) · [service](../t2ag_next/service/README.md) · [projections](../t2ag_next/projections/README.md) · [guides](../t2ag_next/guides/README.md)。
