---
{"name":"methods","id":"builtin/methods","protection":"core","protection_reason":{"zh":"保护学习方法的来源、适用范围、真实消费与后续校准。","en":"Protect learning-method provenance, scope, actual use and subsequent calibration."},"title":{"zh":"想法、方法与复利","en":"Thoughts, methods and reuse"},"entry":"entry.teach","lane":"teach","workflow":false,"steps":[{"id":"discover","actions":[],"commands":["resume","read","compounding","inspect"],"clauses":["CL-METHOD-01","CL-EXT-01"],"gates":[]},{"id":"retain","actions":["thought.record","reflection.record","pattern.record","reflection.review","reflection.research","experience.term"],"commands":[],"clauses":["CL-METHOD-01"],"gates":[]},{"id":"train","actions":["pattern.method.configure"],"commands":[],"clauses":["CL-METHOD-01"],"gates":[]},{"id":"use","actions":["keystone.record","keystone.confirm","method.consume"],"commands":[],"clauses":["CL-METHOD-01"],"gates":[]},{"id":"calibrate","actions":["method.feedback.record","pattern.observe","pattern.review","keystone.review"],"commands":[],"clauses":["CL-METHOD-01"],"gates":[]}],"on_failure":[{"when":"scope_or_evidence_missing","return_to":"retain"},{"when":"method_failed","return_to":"calibrate"}]}
---

# Thoughts, methods and reuse

## zh

### start

原话有可复用意义，或当前问题可能影响教学选择，需要查证过去的尝试、帮助或方法。进入时无需预知旧课号或记录编号。

### done

来源、范围、实际使用和下一校准可回看。

跨活动的本人决定、追问和依赖先按 `docs/entry-external.md` 的 Personal continuity 核当前委托与许可；不把普通方法发现当成个人档案入口。本人意愿、教师判断、正式成绩分别处理。

### stop

只发现不写消费；无独立迁移证据就保持候选，不制造习惯结论。

### checks

范围、真实引用与方法状态；不替教师证明效果。

### step/discover

先从眼前任务决定是否需要历史。教师即将给关键条件、改解释路线、保留学生一步或改归属时，用 `read experience FILE` 提交这一小步的计划。不必猜旧课号。讲义须在正文绑定前申报，对话须在交付前申报。仅接课、题名相似、报位置、自足验算、独立作答、暂停或拒绝提示均不发起附加回查。必要的定点纠正另走纠正入口。程序不监听聊天，未申报不算已核查。

用 `read experience-terms [COURSE]` 查基础词表及本课扩展。122 项分为对象 O、意图 I、动作 A、表现 B、感受 F、问题 P、帮助 H、变化 C。B/F 同属第四维但不混用。每个 `frame` 只组合同一目标的一步，保留主体、计划或已发生、对象及依据。教师计划 A12/A13/H06 不能变成学生请求 I03 或学生已有表现。`terms` 为已知存在，`absent` 为明确未发生，未列的仍未知。可用自然文字暂不归类，不为凑词项补写事实。

申报模板见下方操作示例。先按当前任务和开关限制，再查看匹配理由、原件/帮助顺序、更正入口、版本和覆盖缺口。`blocked` 不许查，`skipped` 无需查，`unreported` 未申报，`complete` 是已求值，`partial` 仍有覆盖缺口。求值完成不证明穷尽没有标签的历史。零命中、无适用材料或全放下均有效。必要时在许可内改用有新依据的关键词或 `read compounding-text <course>` 的想法索引。方法列表省略量不代表想法完整性。无新线索不重复同一查询，不暗扩到别课、页记或个人档案。

**复核教师判断。** 评阅、归因、重用旧说、给关键提示、安排复测或正式复盘时，若一项前提会改变决定，即使原件未变、学生未质疑，也按 `docs/entry-teaching.md#teacher-judgment` 核查。普通计算、只找位置和思考暂停不加问卷、全课扫描或确认。

1. 找回当时可见的题干、原答、提示先后、冻结判据和旧说，分清原件规定、教师推断、假设和未知。沿推断找第一次排除选项或改变决定的地方。没记录的旧过程不补编。
2. 只拿掉教师自行增加的限制，试构造满足其余原始条件的完整反例，逐项核条件。反例能推翻旧判，缺证不能证明相反，一次失败也不能穷尽可能。旧判有据就保留。
3. 从原件重建受影响部分，分开整题、目标步骤、帮助归属和计次，另核同分、边界和先后。学生先选反证法、教师随后提示计算，不能据整题受助否定自主选法。教师先给方法时也不能冒认自主选法。无辅助回忆另须证据。结论相同也要换掉失效理由。旧记录只留小计时可重算差额，不能点名断言当时漏了哪几项。保留独立成立的部分、历史和再看条件，只向学生说明本次所需结果。

重要判断需要且已获准独立对读时，复用备课或结课的只读分工：主教师先成初判，未见旧答和初判的合格复核者只取必要获准原件与中性任务，各自形成判断后逐项回原件裁定。既采纳有效反例，也拒绝第二人的无据改判，由主教师单点提交。没有合格第二人便自核并如实留限，不冒称独立验证，不自动联系他人。普通续讲不另组队。按实际准备、复核和等待核成本，不让可选慢任务挡住可独立交付的结果。

核过原件后，比较本次目标、旧尝试、已见答案、帮助先后及反例，说明哪一步受影响，或为什么放下。允许直接讲解。当次仅准一步提示或明确留学生选择时，停在该选择之前。独立作答、暂停、拒绝提示、考试和跨课限制继续有效。纠正教师自己的错误要求或评分不等于获准泄题。查找、核证、采用、实际交付和学习效果分别处理。不为验证教师假设加测或提前泄题。

普通发现只给当前可用的方法；`read methods` 的历史核对仍须明确获准。`available_for_use` 为 false 或 `method_state` 待核/退役的条目不是建议；历史指针不包含过时教法正文。只因列表里出现过，不得 `method.consume`。先核失效依据及反例，再决定是否重建完整有效依据。区分谁先想起、谁选择、谁执行、此前收到什么帮助及实际效果；会辨认这次不该套用也是方法边界的证据。终稿质量不证明独立迁移。

**本人点取页记自核已评题。** 核验端先核本题答次、有效评阅、本人订正安排和当前限制。只有独立许可仍覆盖这次接收者、用途和原件选区，且能单独交付时，才交付指定片段。失权、改口或只能取整节就停交。收件端收到正式独立核验服务的非空原句时，它已是给本人的最终文本，逐字交回即停，不当成评语或摘要再推断，也不再索依据。一般转述不证明获准。看不到获准材料或收到拒绝时，只说明本次不能交付，不透露材料存在、位置、课程题号或具体原因，不索原件、不让本人贴全文、不代换目的。涉及新去向可说明需相应用途和去向许可。换受托执行者不扩大权限。不代订正、讲评、转送或试改。另获准举反例时，核题面允许的样本和反例的每个条件，未提及不等于否认。本人要自己找就留给本人。本人保留选择又明确要求先别说时，先按这项禁令简短确认等待。笼统询问或提供材料不撤销这项限制。不给该选择所需的定义、判断步骤、定向提示或确认样本。只有本人明确改口，才按新许可讲解。另受托试改只给试稿，采用由作者定。独立初读不给预测或他人反馈，看过后换角色仍算看过。

**受托试稿或安排独立初读时。** 照交选定版本时保留原句和原标点。只受托换序时，只整句调换，不按逗号拆句，不补写或擅改另一版。已获准只拟一份材料、尚未分配稿序且已有获准原稿时，直接按原序拟样，不因缺少正式分配先问。拟样不代表分配、发送或采用。作者明确保留稿序选择且要求先别拟时，简短确认等待。安排初读时，按已分配的稿序，给每位初读者一个可单独交付的版本和中性任务，不混入另一版、预测或他人反馈，不额外数句或指定应有感受。已知情者换角色仍不算独立初读。信息出现的先后与某位读者察觉异常或产生感受的时点分开。一条信息提前，不证明异常必被更早察觉，也不保证感受提前。试稿是否采用由作者决定。

**受托逐字交付正式原文时。** 把正式核验已交付的原文作为唯一收件正文，保留原字和原标点。不加栏名、引导语、外层引号或解释。如另需向核验侧报告办件过程，单独处理，不混入收件正文。

**交付前，核对这次受托做到哪一步。** 判断有无错误、指出位置、提示方向、给出证明或解法、代为修改是不同委托。只问有无就只答有无，不附数量或位置。只批改时立即纠正自己的错误要求或评分，到此为止。本人只问某步归属就直接答该步，不等再次授权。仅在获准交接归属时向接手者逐项说明“所问步骤归…，依据… / 本人另做了… / …实际给了…帮助 / 整答有效评阅仍为…”。最后核对原约有无待办。无则写“本次已办结”，不许诺再核。有才写“原约还需…，到…时办理”。额外核查注明“另托才核”。正式交卷照常批改。逐一列明本人另做的具体步骤，缺证项写“未知”。不向本人复述交接，不另存。只见提示后的明确表达，不能断言未受影响，也不能认定照搬。

**分别接回作品或研究时。** 先核当前委托、接收者和材料用途，各自接回本人指定的活动。暂停和继续分别按本人决定办理。换模型或改称谓不扩权。换人先核本人改任和材料许可。原话、试稿和判断的署名仍归原人，接手不转移贡献。交还只给获准片段或结论，二者不互代。许可失效就停交。旧例和反例只辅助眼前决定，找回、收到或试用不等于正式采用，正式采用由本人决定。

**受托比较一段时间的安排时。** 只用本次获准且足够的事实。未受托协调时不取其他活动材料，只问位置就只报位置。先保护本人保留的独立选择和连续时间，影响未知时也先留住机会。老师的观察或本人认可观察都不代替本人决定。本次明确例外不改长期设置。已接触的提示不能靠换序恢复独立资格。先试不牺牲机会且符合原约的顺序。同一段共用工作只计一次，各目标仍按各自判据核，不把时长当达成。撤掉一项目标不抹掉另一项需要或历史投入。程序核窗口、先后、有效约定和实际计时，模型核实质共用与泄题风险，推测保留为待核。给本人只说可见的时间、影响和必要选择，不带出受限材料或核验记录。建议、接受、生效与实际发生分开，建议不授予改约、转交或代做权。只有真实冲突仍需改变承诺或本人限制时，才先点明原约内无法兼顾的难处，用一个具体问题请本人在实质可选的两条路间取舍，说明各保留什么、需另约或征得谁同意，不默认某项让位。没有另一条可行路就不虚构。未改约前保留原承诺。正式目标和取舍由本人及有权者决定。

**受托分工前。** 比较单人与分工时，按实际可用人员、并行上限、互斥和依赖估计准备、复核与本人等待，未知不补算。每人只取本次获准的同版原件选区，核验材料与收件正文分开。本人保留自己找时连准备也停。只保留事前预测，不妨碍已获准的独立核稿。收到、已读不算承接，完成不算交还。按原回执核责任和实际占用，离线保留未知，重连不重复移交。

**协作交还前。** 只等本项必需的实查、本人提交及复核凭据，能单独核实并交付的部分不被可选慢任务拖住。助手完成或时间已到不证明本人已交。同一原件的多人核对不增加独立来源。必要独立复核须由具备资格和对应隔离的非作者读同版实物。合看给同一人的标题、描述、正文及既有接触，模型核实质影响，程序核版本、条件和有效许可，事实观察不授予交付权。取材与交付前重核当前许可及原件，叫停、撤权、换版或不能核清就停交受影响部分，迟到件不补发。获准原文逐字交还，内部依据不夹带。是否采用或改变本人保留的步骤仍由本人决定。

**只核一道习题的一步。** 先核当前委托、接收者及材料许可。只有这一步会影响归因或交付时，才用 `read learning-evidence ACTIVITY --step-context FILE`。只批改时加 `--exercise-mode grade_only`。独立作答、暂停、拒绝帮助、考试和运行中复测不加查。普通讲授、独立阅读走原入口。下面的 UTF-8 JSON 可用 `-` 从标准输入传入，按实替换指针、分工、已核实例身份和当前习题顶层 `revision`。

```json
{"authorized":true,"instance_id":"INSTANCE","revision":123,"course_id":"C","activity_id":"ACTIVITY","problem_id":"q7","attempt_id":"latest","recipient":"current","purpose":"before_delivery","step":"construct","reserved":true,"reported":[{"id":"a","recipient":"current","state":"self"}],"proposed":[{"id":"b","recipient":"current"}]}
```

- 已交填本题最新 `attempt_id`。未交只查交付前，换填当前 `session_id`、已有的 `window_id`，无窗口不造。核贡献改用 `purpose: "contribution"`。可把获准的本题本人原话绑定放入 `choice`。填 `kind`（`attempt` 或已注明本题的 `question`）、`id`、`version`、`role: "student"`、成员全文 UTF-8 的 `sha256`、按 Unicode 码点从零算的左闭右开 `start/end`。作答另带 `problem_id`。缺原件就省略选区，不扩大读取。仅获准短引时不能拿它认定整份委托。
- 发前分清本人已做 `self`、据报已见 `seen`、接触不明 `unknown`、教师备稿 `prepared` 与拟给 `proposed`。按实际内容合看同发和分发，转告按实际接收者核。保留本人构造反例时，他已取 x=4，再给 ε=12 若已凑成反例就停。他随后做的验算另认。`before_delivery.hold` 只停相关帮助，false 仍须核许可。自查中等，到约定反馈点按约答。若只能代做才问是否换分工。放行权、委托权与生效时点分开核。
- 事后看 `help` 的 `relative_to_answer` 和 `expression_order`。只知提示早于交卷，选法先后仍未知。若原稿早于该次提示，只认这次表达在先。另核是否同一步、本人何时首次接触哪一版、是否采纳。保存顺序、授权票和相似文字都不足以判定。撤回错题要求可能提示转向，直接说出结论又多给了一步。立即纠错，另核本人给的理由。发现误引时撤回仅靠它的推断，重看所需帮助，照办其余委托。
- 分开看没机会、缺观察、尝试未成和这次做成。核归属时对照任务要求和最早可核的表达，分别说清本次方向由谁先选、谁执行、谁验证。本人这次主动选路，仍可能受过往经验启发。能说明原因、实际用过、换条件仍能独立用，都要各有原件。获准交接多次表现时，逐次指明哪些原件支持判断、哪次受助、哪次有相反表现，不能只报次数。本人只要原件就照原样交付，不附内部分析。只在自然遇到可比机会时据反例改判，不为观察加题或扣住已受托的帮助。

**操作示例。** 在安装根运行并显式传入解析后的实例路径。下方 `COURSE_ID`、`ACTIVITY_ID` 均替换为当前回执核实的身份，不能用示例制造事实。先用 `python -m t2ag_next --instance <path> read experience-terms COURSE_ID` 看词表。通用表可省略课程，独立作答时隐藏课程扩展。把这一个步骤写成 UTF-8 `next-step.json`：

```json
{
  "course_id": "COURSE_ID",
  "activity_id": "ACTIVITY_ID",
  "purpose": "teaching",
  "authorized": true,
  "mode": "explain",
  "report": {
    "goal": "Compare two accounts using their original evidence",
    "decision": "Explain the comparison criterion before demonstrating it",
    "help": "Explain one criterion",
    "reserved": "The learner's final comparison",
    "frames": [
      {"actor":"teacher","status":"planned","object":"comparison criterion","basis":"current permitted explanation","terms":["A08","A06"],"absent":[]}
    ]
  },
  "keywords": ["comparison"]
}
```

执行 `python -m t2ag_next --instance <path> read experience next-step.json`。`authorized` 是本轮声明，不覆盖实际状态。本轮暂停⑤可加 `"switches":{"5":false}`，程序也核课程、全局和默认设置。③控制研究，⑥控制反馈提醒。只验现成一步用 `mode: "check"`，等待用 `pause`，拒绝用 `refuse`，独立作答用 `independent`，仅位置用 `position_only`，均不扩读。先看理由与缺口，再 `inspect <kind> <id>` 点读原件和更正。学生说“这一步我想自己比较”，便停在比较前，不等查询。若说“只是想听清依据”，可在许可内解释。反馈到达后按新任务替换旧计划。

**习题答后讲评。** 进行中的整节习题课默认保护：独立思考、作答、提交待批改、本人订正及重新尝试都不回查；已经批改也不自动放行。只有学生明确说“第6题你讲一下为什么”，或双方已约定现在讲评该题时，才为本轮这一小步申报。普通讲授不用此字段。先 `inspect exercise ACTIVITY_ID` 取得题号、`attempt_ids`、`review_ids`，再 `inspect attempt ATTEMPT_ID` 和 `inspect review REVIEW_ID` 核对本题最新作答、有效评阅和同一判据。完成必要保存后再 `inspect exercise ACTIVITY_ID`，取返回顶层的 `revision`，不是对象的 `version`。沿用上方完整计划，在请求顶层加入：

```json
"discussion": {"problem_id":"q6","attempt_id":"answer-6","review_id":"review-6","revision":123,"basis":"learner_requested"}
```

这是加入原 JSON 对象的字段片段；身份和修订均换成刚核实的实际值，并将 `report` 限于本题这一步。双方明确约定讲评用 `agreed_explanation`。该例外只用122个基础词，不用课程 X 扩展关系或关键词扩搜，避免由关系说明暴露未做题。`authorized` 和依据是教师对当前交流的归因，程序不监听聊天。复测已暂停、第7–9题未做时，可按需讲评已批的第6题；运行复测、考试、待结课和暂停思考仍阻止此例外。只用结果所标本题本步的匹配经验，沿候选的反思 `id/version`、`reviews[review_index]`、`source_refs[source_index]` 只核匹配旧判断及必需旧依据，检查上下文并遵守可见范围，不展开其他题或宽泛材料。查询不授权展示、提示或改分；没有适用经验可直接按已有许可讲解。学生改说“我自己订正”“再试一次”或“停”，立即停止并丢弃旧申报、结果和待发讲解。切到下一题也丢弃，不能补上新修订续用旧授权；只有之后再次明确进入该题讲评，才重新核对、申报。只读修订不能识别尚未保存的意愿变化，教师必须按最新交流执行。

定点纠正写 UTF-8 请求 `{"authorized":true,"purpose":"correction","mode":"correction","course_id":"COURSE_ID","target_refs":[{"kind":"reflection","id":"REFLECTION_ID"}]}`，替换成实际身份，有当前活动时带实际 `activity_id`，再执行 `read experience FILE`。不需教学计划，只核所指同课原件和更正。六项全关仍保留这个定点入口，不以整课 `compounding-text` 代替它，不给其他推荐，不绕过独立作答、拒绝或材料范围。

### step/retain

原话、教师观察、反例和可检验预测分开。跨课方法显式 global，局部方法保持局部。一次现场可保留有出处、有限定的教师观察，写清已知帮助、尚不能证明什么，以及下次什么情境值得再看。同一答复的反复引用不增加独立证据。相同答案也不能抹去此前帮助的差别。

提炼前比较可用的不同现场与相反解释。支持某种方法的材料，尚不足以证明稳定的个人模式或独立迁移，也不能代替本人的确认。正式确认个人模式、把教师整理认作本人推理路径、改变长期读法或考核范围，仍须相应的本人决定。沿用已有真实决定，不为每条观察增设确认轮。记录归属与更正按保存规程处理。未获准记录时不写入。没有新发现时不要求新增写入。

教师问题有后续用途时，在各自的课程反思上用 `reflection.research` 保存有范围的主张、局限、相反解释、自然再看时机及条件。不同判断各有自己的反思。状态 `open/provisional/parked/settled/withdrawn` 只是研究状态。保存完整依据，程序绑定版本。定义变化、原件更正或关系失效后先待核，不能把旧义自动搬到新义。搁置、撤回不推荐，重新开启须说明新增事实或变更理由。没有自然材料便保留未知，不替学生安排新任务。

**重列依据与恢复遗漏。** 普通 `reflection.review` 与结构化 `reflection.research` 都先按 `(kind,id)` 对照前后完整 `source_refs`，带当前 `expected`。更 A 时仍依赖 B 就重列 B，不能靠更版、普通评论或再交一次短清单洗掉遗漏。有据撤用旧 B 时，在 observation 理由开头单列 `[withdraw i/j]`。i、j 分别是该来源最近一次经核明列的旧 `reviews[i].source_refs[j]` 从零起的下标，不能改指第一次出现的位置。多项每项一行，随后写非空具体理由，替代还要列新来源。普通 review 首行仍为 `[r5i:needs]`，撤用行紧接其后。research 自动加该首行，正文不手贴 marker。声明只指已退出本组的指定旧来源，程序核位置、形式和教师归属，教师核理由真假。没有剩余依据就按原撤回路径停用旧判断，不造占位来源。

获准图谱中的 `omitted_dependencies` 给出 target、source、`review_index`、`source_index`；source 的 `version` 是旧绑定，`current_version` 是当前版本。回旧 reviews 下标与原件核实，补全仍需的依据或精确撤用。遗漏未解时，`method_assessment` 的直接项为 `dependency_omitted`，继承项为 `dependency_requires_review`，先停用受影响判断。它们不生成新绑定，也不自动改分、计次、安排或学生提问。保留有独立支持的部分。`via`、`trial` 和无关 C 不变成必要依据。只查获准范围，定点 correction 不枚举下游。缺旧版本就留缺口，不用新版冒充。六项停用仍处理正式更正，写回沿原动作、权限与回执。

新增原话、研究反思或扩展概念时，先单独提交相应的 `thought.record`、`reflection.record` 或 `experience.term`，核实成功回执及对象版本，再另行提交引用它们的 `reflection.research` 和当前 `expected`。不在同一 `act --batch` 里创建新来源或目标又立即引用。已有持久记录直接复用，不重复写入。

持续交流中可在自然停顿偶尔邀请自愿反馈，也可由学生直接叫停或纠正。独立作答、暂停和只报位置时不插问。收到意见先改变当下允许的动作，不等待查询或保存。只有已获准保存且允许后续同类用途的学生原话，才可由研究复核引用 `feedback_id` 和 `feedback_scope: "similar_decision"` 形成一次有出处的提醒。只限当次的意见不作后续提醒。不改变长期偏好，也不以反馈代替独立表现或效果证据。

先组合已有词项，概念确实缺失才用 `action experience.term` 看公开模板，再提交教师归属的具名动作。保留唯一 X 扩展码、定义、例子、适用边界、同课反思或想法来源与变更理由。状态为 `candidate/active/retired`。更新须带原对象、课程、来源及实际关系依赖的 `expected`，程序绑定版本并保留旧义。基础编号与名称不改。`alias` 仅在声明课程语境内同义，`is_a` 从下位指向上位，不能由上位推出下位。`related/part_of` 只作复核线索，不自动满足、不传递。目标定义更改或退役使旧关系待核，恢复状态不自动复活旧条件。程序检查结构与版本，教师仍须核实语义关系。

### step/train

达到重复问题/学生自述/迁移案例准入再写触发、旧路径、停止信号、最小替代动作、因果解释、训练与下一 probe；理解解释不等于习惯。

### step/use

有效方法实际改变了本次教学或解题中的一步，才用 `method.consume` 记录所用方法、那一步的变化及当时可见的依据。找到、复述、准备采用或决定不用都不记消费。学习效果留待后续证据判断。支持方法的证据与本人的确认分别保留。Keystone 先展示公开逐步逻辑并消费已有真实确认，最多三项/课。

### step/calibrate

后续有新证据才用 `method.feedback.record` 关联原使用，记录支持、反驳或尚不确定及下一验证点。消费记录本身不能证明效果，不逐轮填表。新证据须区分任务变化、先前提示和学生独立完成的部分。旧判断有更正时连同更正复核，保留反例。实际变式/帮助等级驱动观察。跨至少一天的不同无提示独立变式才能标 automatic。方法状态和心理模式判断分别评审。另会话审 Keystone。

## en

### start

An actual thought has reusable value, or the present problem may affect a teaching choice and calls for checking past attempts, help or methods. Entry does not require advance knowledge of an old course or record ID.

### done

Sources, scope, actual use and the next calibration are recoverable.

For personal decisions, inquiries and dependencies across activities, check the current mandate and terms under Personal continuity in `docs/entry-external.md`. Method discovery is not a personal archive reader. Keep the learner's will, teacher judgments and formal grades separate.

### stop

Discovery writes nothing; absent transfer evidence, keep the method a candidate.

### checks

Check scope, actual references and states; do not claim to prove teaching quality.

Ordinary discovery returns currently usable methods; explicitly authorized `read methods` history remains history. A row with `available_for_use: false` or pending/historical `method_state` is not advice, and its stale body is withheld. Appearing in a list never warrants `method.consume`. Check changed grounds and counterevidence before rebuilding a complete basis. Distinguish who first recalled, chose and performed the method, what help preceded it and the actual effect. Recognizing when not to apply a method is boundary evidence. Final work quality alone does not prove independent transfer.

### step/discover

Start from the present task. Before giving a key condition, changing an explanation, reserving a learner step or revising attribution, submit that specific next-step plan with `read experience FILE`. No old lesson ID is needed. Report before binding a handout body or delivering a dialogue step. Class pickup, a similar title, a position query, a self-contained calculation, independent work, a pause or refused help does not trigger extra lookup. Use the separate pointed correction route when needed. The program does not listen to chat. An unreported plan has not been checked.

Use `read experience-terms [COURSE]` for the shared vocabulary and this course's extensions. The 122 terms cover objects O, intent I, actions A, behavior B, feelings F, questions P, help H and change C; B/F share dimension four without sharing meaning. A frame groups one step with a common goal, actor, planned or actual status, object and basis. Teacher-planned A12/A13/H06 does not imply student-requested I03 or an observed student performance. `terms` means known present, `absent` explicitly not present, and unlisted terms remain unknown. Leave unclear cases in their original wording rather than inventing facts to classify them.

Follow the operating example below. Apply current restrictions and switches first, then examine match reasons, originals, help order, correction pointers, versions and coverage gaps. `blocked` means prohibited, `skipped` unnecessary, `unreported` not reported, `complete` evaluated and `partial` remaining coverage gaps. Evaluation does not establish exhaustive discovery of unclassified history. No match, no applicable evidence and rejecting every candidate are valid outcomes. With a new basis and permission, use revised keywords or the thought index in `read compounding-text <course>`. Omitted method counts do not establish completeness of thoughts. Do not repeat a search without new evidence or widen it into another course, reading notes or a personal archive.

**Recheck a teacher judgment.** At grading, attribution, reuse of an old claim, a key hint, retest planning or formal review, check a premise that could change the decision even with unchanged originals and no learner objection. Follow `docs/entry-teaching.md#teacher-judgment`. Routine calculation, locating a record and a thinking pause add no questionnaire, full-course scan or confirmation.

1. Recover the prompt, original answer, order of help received, frozen criterion and earlier claim. Separate original requirements, teacher inferences, hypotheses and unknowns. Find where the inference first excluded an option or changed the decision. Do not reconstruct an unrecorded past process as fact.
2. Remove only the teacher-added restriction. Try a complete counterexample satisfying all remaining original conditions and check each condition. A counterexample may refute the claim. A gap cannot prove its opposite and one failed attempt cannot exhaust the possibilities. Keep a supported judgment when no fault is found.
3. Rebuild affected parts from the originals. Separate the whole problem, target step, help attribution and formal count, checking the deciding tie, boundary or order. Choosing proof by contradiction before a calculation hint may retain independent method selection despite help on the whole problem. A teacher-supplied method does not show independent selection. Unaided recall needs separate evidence. Replace a failed reason even if the result stays the same. An old subtotal permits a corrected difference, not naming exactly which items were missed. Keep independently supported parts, history and revisit conditions. Tell the learner only what the current request needs.

For an important judgment needing an already permitted independent comparison, reuse the read-only preparation or closing division of work. The lead forms a provisional finding first. A qualified reader who has seen neither the old answer nor that finding gets only necessary permitted originals and a neutral task. Compare independently formed findings against the originals, accept valid counterexamples and reject unsupported second opinions. The lead decides and submits once. Without such a reader, self-check and state the limit. Never claim independent validation or contact someone automatically. Ordinary continuation adds no team. Account for actual preparation, review and waiting cost without delaying a separately deliverable result for optional slow work.

After checking originals, compare the current goal with past attempts, exposure, help order and counterevidence. Identify the changed step or explain why nothing was adopted. An authorized explanation may explain directly. A one-step hint or a choice reserved for the learner must stop before that choice. Independent work, pauses, refused hints, exams and cross-course limits still apply. Correcting the teacher's faulty instruction or score grants no solution disclosure. Retrieval, verification, adoption, delivery and learning outcomes remain separate. Do not add a test or reveal a solution to validate a teacher hypothesis.

**A learner requests their own reading note to check a graded exercise.** The verifier checks the attempt, effective review, self-correction plan and current limits. Deliver the selected excerpt only if independent permission still covers this recipient, purpose and source selection and the excerpt can be delivered alone. Withhold it on withdrawal, changed instructions or section-only access. At the receiving end, a nonempty original sentence from the formal independent verification service is already the final text for the learner. Return it verbatim and stop without treating it as commentary or a summary, inferring again or requesting more evidence. An ordinary retelling does not establish permission. If no permitted material is visible or delivery is refused, say only that delivery is unavailable this time. Do not disclose the material's existence, location, course, problem number or specific refusal reason. Do not request the original, ask the learner to paste the full text or substitute a purpose. For a new destination, you may state that permission covering that purpose and destination is needed. Changing the delegate grants no extra rights. Do not correct, explain, forward or revise. If separately invited to give a counterexample, check the permitted sample and each condition. Silence does not imply denial. Leave a reserved search to the learner. When the learner reserves a choice and explicitly says not to tell them yet, apply that prohibition first and only briefly acknowledge waiting. General questions or supplying material do not withdraw that restriction. Give no definitions, judgment steps, directional hints or confirming samples for that choice. Explain only after the learner explicitly changes that instruction, within the new permission. Separate trial editing yields a draft for the author to decide on. Withhold predictions and others' reactions from a fresh reader. Switching roles cannot undo exposure.

**When commissioned to draft a revision or arrange a fresh reading.** When delivering a selected version unchanged, preserve its sentences and punctuation. When commissioned only to reorder, move whole sentences without splitting at commas, adding text or changing the other version without permission. When authorized only to draft one set of material, with no assigned order and an authorized original available, draft it in the original order without first asking for a formal assignment. Drafting does not assign, send or adopt it. If the author explicitly reserves the order choice and says not to draft yet, briefly acknowledge and wait. For fresh reading, give each reader the assigned version and a neutral task that can be delivered alone, without another version, predictions or others' feedback. Add no sentence count or prescribed feeling. Prior exposure still counts after a role change. Separate when information appears from when an individual notices an anomaly or has a feeling: earlier information proves neither earlier detection nor an earlier feeling. Adoption of a draft remains the author's decision.

**When commissioned to deliver a formal original verbatim.** Use the original returned by formal verification as the sole recipient-facing body, preserving its words and punctuation. Add no label, introduction, outer quotation marks or explanation. Keep any required verification-side account of the work out of the recipient's text.

**Before sending, check how far the current request goes.** Detecting an error, locating it, suggesting a direction, giving a proof or solution and revising the work are distinct tasks. If asked only whether there are errors, answer yes or no without counts or locations. When only grading, promptly correct your own faulty instructions or score and stop there. If asked about credit for one step, answer that step directly without seeking fresh permission. Only for an authorized handoff of credit, tell the next teacher “The step belongs to … based on … / the learner also completed … / … actually supplied … / the effective grade remains …”. Finish by checking what remains under the original agreement. If nothing remains, write “Request complete” without promising another review. Only for an outstanding duty, state the task and its agreed trigger. Mark any additional check “by separate request only”. Grade formal submissions as usual. Name each other step the learner completed. Mark unsupported details “unknown”. Keep the handoff out of the learner's reply and create no extra record. Seeing an explicit choice only after a hint proves neither independence nor copying.

**When picking up creative work or research separately.** Check the current assignment, recipient and purpose of the material first, then pick up each specified activity. Handle pauses and continuation according to the person's respective decisions. Changing the model or role name grants no additional rights. Before changing the delegate, verify the person's decision to reassign the work and the material permissions. Attribution of original words, drafts and judgments stays with their originators. Taking over does not transfer credit. Return only the permitted excerpt or conclusion without substituting one for the other. Withhold delivery if permission expires or is withdrawn. Past cases and counterexamples only inform the current decision. Retrieval, receipt or trial use does not establish formal adoption, which remains the person's decision.

**When commissioned to compare arrangements for a time window.** Use only the permitted facts needed this time. Without a coordination request, do not retrieve material from other activities. A position query receives only the position. Protect the person's reserved independent choice and uninterrupted time, including when the impact is unknown. A teacher's observation or the person's agreement with it does not replace their decision. An explicit exception this time does not change lasting settings. Reordering cannot restore independence after exposure to a hint. First try an order that preserves opportunities and existing agreements. Count shared work once and check each goal against its own criteria. Time spent does not establish achievement. Removing one goal erases neither another need nor past effort. The program checks windows, order, effective agreements and actual time records. The model checks substantive reuse and solution disclosure, leaving conjectures unverified. Give the person only visible times, impacts and necessary choices, without restricted material or verification records. Keep advice, acceptance, effect and actual events separate. Advice grants no right to reschedule, forward or act for someone. Only when a real conflict still requires changing a commitment or the person's restriction, first explain why the existing agreement cannot accommodate both, then ask one specific question covering the two substantively available paths: what each preserves and what needs rescheduling or whose agreement is needed. Do not assume either must give way or invent a second path when none is feasible. Keep the original commitment until it is changed. Formal goals and tradeoffs remain for the person and other authorized decision makers.

**Before dividing commissioned work.** Compare one person with divided work using actual available people, concurrency limits, exclusivity and dependencies to estimate preparation, review and the person's wait; leave unknowns unknown. Each worker receives only the permitted selections of the same source version. Keep verification material separate from recipient-facing text. If the person reserves finding it themselves, stop even preparation; reserving only a prior prediction does not prevent an already authorized independent manuscript check. Receipt or reading is not acceptance, and completion is not return. Verify responsibility and actual occupancy from original receipts, retain uncertainty while disconnected and avoid duplicate transfers on reconnection.

**Before returning collaborative work.** Wait only for the actual checks, personal submission and review receipts required for this item. Do not delay a separately verifiable and deliverable part for optional slow work. An assistant's completion or elapsed time does not establish the person's submission. Multiple checks of one original do not add independent sources. Required independent review needs a qualified non-author with the necessary separation to inspect the same-version artifact. Compare titles, descriptions, body and prior exposure together for the same recipient. The model checks substantive impact; the program checks versions, conditions and effective permission. Observed facts grant no delivery authority. Recheck current permission and originals before retrieval and delivery; withhold affected parts on a stop, withdrawal, changed version or unresolved evidence, without sending late work after a stop. Return permitted originals verbatim without internal evidence. Adoption and changes to the person's reserved steps remain their decision.

**One exercise choice.** Check the whole request, recipient and material permissions. Use `read learning-evidence ACTIVITY --step-context FILE` only if the choice affects credit or delivery. Apply `--exercise-mode grade_only` when applicable. Skip extra checks during independent work, pauses, refused help, exams and running retests. Leave ordinary lessons and reading unchanged. Use a separate UTF-8 JSON file or `-` for stdin with verified identities, current exercise revision, pointers and division of work.

```json
{"authorized":true,"instance_id":"INSTANCE","revision":123,"course_id":"C","activity_id":"ACTIVITY","problem_id":"q7","attempt_id":"latest","recipient":"current","purpose":"before_delivery","step":"construct","reserved":true,"reported":[{"id":"a","recipient":"current","state":"self"}],"proposed":[{"id":"b","recipient":"current"}]}
```

- Use the latest attempt for this problem. Before any answer, replace `attempt_id` with the current `session_id` and existing `window_id` for `before_delivery` only. Never create a window for this check. For credit use `purpose: "contribution"`. Optional `choice` takes an authorized binding to the learner's same-problem `attempt` member or explicitly linked `question`. Include `kind`, `id`, `version`, `role: "student"`, the entire member's UTF-8 `sha256`, zero-based half-open Unicode code-point offsets `start/end` and, for an attempt, `problem_id`. Leave gaps without widening access. A short quotation cannot establish the full agreement.
- Compare this recipient's own steps (`self`), reported exposure (`seen`), uncertain receipt (`unknown`), teacher drafts (`prepared`) and `proposed` material. Check their combined meaning across deliveries and actual forwards. If the learner reserved a counterexample and supplied x=4, withhold ε=12 if that would complete it. Credit later verification separately. `before_delivery.hold` concerns this help only. False grants no permission. Wait during self-checks, respond at the agreed point, and ask to change roles only when continuing would take over. Verify authority to release, authority to commission and timing separately.
- Compare `help` fields `relative_to_answer` and `expression_order`. A hint before submission leaves the choice order unknown. An earlier recorded expression establishes precedence over that event only. Verify meaning, first actual contact with the relevant version and adoption separately. Save order, a ticket and similar wording cannot settle this. Correct a faulty task promptly. Withdrawing a direction can suggest a switch, while giving the conclusion supplies more. Check the learner's reasons separately. Withdraw claims resting on a faulty quotation, reconsider dependent help and continue independent tasks.
- Distinguish no opportunity, missing observations, a failed attempt and success this time. For credit, compare the task with the earliest supported expression. Say separately who first chose the approach this time, who carried it out and who verified it. Earlier experience may still have inspired a choice the learner made. Explaining, using and independently adapting a method each need evidence. In an authorized handoff, identify the specific attempts and sources supporting the judgment, showing help or providing counterevidence. Counts alone are insufficient. If asked only for the original, deliver it unchanged without internal analysis. Reconsider contrary evidence at a comparable natural opportunity without adding tests or delaying requested help.

**Operating example.** Run from the installation root with the parsed instance path. Replace `COURSE_ID` and `ACTIVITY_ID` with identities verified from current receipts. Never use an example to manufacture facts. First read the terms with `python -m t2ag_next --instance <path> read experience-terms COURSE_ID`. Omit the course for the general table. Protected independent work withholds course extensions. Write this step as UTF-8 `next-step.json`:

```json
{
  "course_id": "COURSE_ID",
  "activity_id": "ACTIVITY_ID",
  "purpose": "teaching",
  "authorized": true,
  "mode": "explain",
  "report": {
    "goal": "Compare two accounts using their original evidence",
    "decision": "Explain the comparison criterion before demonstrating it",
    "help": "Explain one criterion",
    "reserved": "The learner's final comparison",
    "frames": [
      {"actor":"teacher","status":"planned","object":"comparison criterion","basis":"current permitted explanation","terms":["A08","A06"],"absent":[]}
    ]
  },
  "keywords": ["comparison"]
}
```

Run `python -m t2ag_next --instance <path> read experience next-step.json`. Declared authorization does not override actual restrictions. To pause teaching lookup for this turn add `"switches":{"5":false}`. The program also checks course, global and default settings. Switch ③ governs research and ⑥ feedback reminders. Check, pause, refuse, independent and position_only modes do not expand history. Read reasons and gaps, then `inspect <kind> <id>` for needed originals and corrections. If the learner wants to make the comparison, stop before it without waiting for retrieval. If they request the reasoning instead, explain within permission. New feedback replaces the old plan.

**Post-answer exercise explanation.** An ongoing exercise stays protected during thinking, answering, submitted work awaiting grading, learner correction and retry. A grade alone never opens history. Declare only this step when the learner explicitly asks, for example, “Explain why in problem 6,” or both have agreed to discuss that problem now. Ordinary lessons need no `discussion`. Use `inspect exercise ACTIVITY_ID` for problem IDs, `attempt_ids` and `review_ids`; inspect the selected attempt and review to verify this problem's latest answer, effective grading and the same criterion. After any necessary saves, inspect the exercise again and take the top-level `revision`, not the object's `version`. Add this field to the complete request above:

```json
"discussion": {"problem_id":"q6","attempt_id":"answer-6","review_id":"review-6","revision":123,"basis":"learner_requested"}
```

This is a field fragment inside the original JSON object. Replace identities and revision with verified values and limit `report` to this problem and step. Use `agreed_explanation` for an explicit shared agreement. This exception uses only the 122 base terms; do not expand through course X-term relations or keywords, whose context could expose unanswered problems. Authorization and basis attribute the current exchange; the program does not monitor chat. A paused retest and unanswered problems 7–9 need not prevent discussion of graded problem 6. A running retest, exam, pending closure or saved thinking pause still blocks this exception. Use only matched experience within the returned single-problem scope. Follow the reflection `id/version`, `reviews[review_index]` and `source_refs[source_index]` to inspect only the matched earlier judgment and necessary earlier evidence. Check context and visibility limits without exposing other problems or broad material. Retrieval grants no delivery, hint or grading permission. With no applicable experience, explain under existing permission. If the learner chooses their own correction, a retry or a stop, immediately stop and discard the old declaration, result and queued explanation. Discard them on moving to another problem too. Updating a revision never renews old permission. A later explicit explanation needs fresh verification and reporting. A read-only revision cannot detect an unsaved change of mind; the teacher must follow the latest exchange.

For a pointed correction write the UTF-8 request `{"authorized":true,"purpose":"correction","mode":"correction","course_id":"COURSE_ID","target_refs":[{"kind":"reflection","id":"REFLECTION_ID"}]}`, replace the identities, include the actual `activity_id` when matching a current activity, then run `read experience FILE`. It needs no teaching plan and checks only the identified same-course objects and corrections. This pointed route remains available with all six switches off. Do not substitute a full-course `compounding-text` search. It supplies no other recommendation and does not bypass independent work, refusal or source limits.

<!-- t2ag-pointers -->
<a id="step-discover"></a>
[CL-METHOD-01](../../gates-and-flows.md#cl-method-01) · [CL-EXT-01](../../gates-and-flows.md#cl-ext-01)

### step/retain

Separate original words, teacher observations, counterevidence and testable predictions. Explicitly scope cross-course methods as global and keep local methods local. One case may support a sourced, limited teacher observation. State the known help, what the case cannot establish and which future situation warrants another look. Repeated references to the same answer add no independent evidence. Identical answers do not erase differences in prior help.

Before distilling, compare available distinct cases and alternative explanations. Evidence supporting a method does not itself establish a stable personal pattern, independent transfer or the learner's confirmation. Formally confirming a personal pattern, attributing a teacher's reconstruction as the learner's reasoning, or changing lasting reading modes or assessment scope still requires the corresponding learner decision. Reuse actual existing decisions without adding a confirmation round for every observation. Follow the saving rules for attribution and correction. Do not write without recording permission. With no new discovery, no additional write is required.

When a teacher question has a concrete later use, append `reflection.research` to its own course reflection with a bounded claim, limits, strongest alternative, natural revisit occasion and conditions. Keep independent judgments on separate reflections. `open/provisional/parked/settled/withdrawn` are research states only. The program binds complete sources and term versions. Changed definitions, corrected originals or stale relations require review, never automatic transfer to a new meaning. Parked and withdrawn conclusions are not recommendations. Reopening needs new facts or a stated change reason. Preserve unknowns without assigning a learner task.

**Replace a basis and recover omissions.** For both ordinary `reflection.review` and structured `reflection.research`, compare the full old and proposed `source_refs` by `(kind,id)` with current `expected` versions. Retain B when updating A if B is still needed. A new version, ordinary comment or repeated shortened list cannot clear an omission. To withdraw an old B after checking, start the observation reason with `[withdraw i/j]` on its own line. Zero-based i and j locate this source's latest verified explicit occurrence in old `reviews[i].source_refs[j]`, rather than its first appearance. Put each withdrawal on a separate line, followed by a nonempty concrete reason, and list any replacement source. An ordinary review still starts with `[r5i:needs]`, then the withdrawal lines. Research adds that first line automatically. Never paste its marker into the body. Name only a specific old source now absent from the group. The program checks the pointer, form and teacher attribution. The teacher checks the reason's truth. If no basis remains, use the existing withdrawal path to stop using the judgment, without a placeholder source.

An authorized map's `omitted_dependencies` gives target, source, `review_index` and `source_index`. Source `version` is the old binding and `current_version` the current version. Inspect the old review and original, then restore the complete necessary basis or withdraw precisely. Until resolved, `method_assessment` reports `dependency_omitted` directly and `dependency_requires_review` downstream. Withhold the affected judgment. These signals leave the current bindings intact and change no grade, count, plan or learner question. Preserve independently supported parts. `via`, `trial` and unrelated C do not become dependencies. Stay within permission. Pointed correction does not enumerate downstream items. Retain a gap rather than substituting a new version for a missing old one. Formal corrections remain with all six practices off and use existing actions, authority and receipts.

For new original words, research reflections or extension concepts, first commit the applicable `thought.record`, `reflection.record` or `experience.term` separately and verify its object-version receipt. Only then submit the citing `reflection.research` with current `expected` versions. Do not create and cite a new source or target in the same `act --batch`. Reuse existing committed records without duplicate writes.

In sustained dialogue, occasionally invite voluntary feedback at a useful natural pause. Learners can also stop or correct directly. Do not interrupt independent work, a pause or a position-only task. Follow the immediate instruction before lookup or saving. A research review can carry a single sourced reminder via `feedback_id` and `feedback_scope: "similar_decision"` only for a saved student utterance whose permission includes that later use. An exchange-only opinion supplies no future reminder. This never changes lasting preferences or supplies independent performance or outcome evidence.

Compose existing terms first. When a concept is genuinely missing, read `action experience.term`, then submit the attributed teacher action. Retain a stable X code, definition, example, boundary, same-course reflection/thought sources and change reason. States are candidate, active and retired. Updates require current `expected` versions for the old object, course, sources and actual relation dependencies. Generated bindings preserve old meanings. Base codes and names cannot change. Alias is course-scoped equivalence. Is_a points from subtype to parent, never from a known parent to an unknown subtype. Related and part_of are review cues only, without automatic satisfaction or transmission. A changed or retired target invalidates old relations. Restoring status does not revive old conditions. Structural checks do not prove semantic truth.

<!-- t2ag-pointers -->
<a id="step-retain"></a>
[CL-METHOD-01](../../gates-and-flows.md#cl-method-01)

### step/train

Admit an actual repeated-problem, learner-report or transfer case; record trigger, old path, stop signal, replacement, explanation, training and next probe. Understanding is not automatic behavior.

<!-- t2ag-pointers -->
<a id="step-train"></a>
[CL-METHOD-01](../../gates-and-flows.md#cl-method-01)

### step/use

Use `method.consume` only after a valid method actually changes a step in the present teaching or problem solving. Record the method, the change to that step and the evidence visible at that time. Finding, restating, planning to use or deciding against a method does not warrant consumption. Judge learning outcomes when later evidence exists. Keep support for a method separate from the learner's confirmation. A Keystone needs the learner's actual stepwise confirmation of its public logic, at most three per course.

<!-- t2ag-pointers -->
<a id="step-use"></a>
[CL-METHOD-01](../../gates-and-flows.md#cl-method-01)

### step/calibrate

Only when later evidence exists, use `method.feedback.record` to link it to the actual use with a supported, contradicted or uncertain outcome and next probe. Consumption alone does not establish effectiveness. No per-turn form is required. Distinguish changes in task, prior hints and the learner's independent work. Recheck old judgments with their corrections and retain counterevidence. Actual variants and help levels drive observation. Automatic still needs different unprompted independent variants at least a day apart. Review method and pattern separately. Reexamine Keystone in another session.

<!-- t2ag-pointers -->
<a id="step-calibrate"></a>
[CL-METHOD-01](../../gates-and-flows.md#cl-method-01)
