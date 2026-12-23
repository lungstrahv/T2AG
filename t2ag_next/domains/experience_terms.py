"""Versioned teaching-experience vocabulary and course-local concept definitions.

TERMS is the shared, readable base table. A label describes a sourced event,
never a stable learner trait. The planner is pure and never changes progress.
"""
from copy import deepcopy
import re

from t2ag_next.core.model import DomainError, fields, get, put, require, version
from t2ag_next.domains.common import _read, _provenance

VOCAB_VERSION = 1
ACTIONS = {"experience.term"}
DOMAIN_DECLARATION = {"order": 16, "kinds": {"experience_term"}}

TERMS = {'O01': {'name': '事实与现象',
         'dimension': 'D1',
         'definition': '被讨论的是可观察、可查证的事件、状态或呈现出来的现象，原因是否成立另行判断。',
         'example': '雨后河水上涨',
         'boundary': '观察和原因分开'},
 'O02': {'name': '概念与定义',
         'dimension': 'D1',
         'definition': '被讨论的是一类事物的共同含义、识别标准或规定其适用范围的表述。',
         'example': '比较两种材料对同一术语的定义',
         'boundary': '会背定义与会用定义分开'},
 'O03': {'name': '具体对象',
         'dimension': 'D1',
         'definition': '被讨论的是可单独指认的某个人、事物、数值或实例，而非整个类别。',
         'example': '当前讨论的一件样本',
         'boundary': '对象本身与作用于它的条件分开'},
 'O04': {'name': '条件与前提',
         'dimension': 'D1',
         'definition': '被讨论的是某判断或行动所依赖、要求满足或暂时采用的限制与起始假定。',
         'example': '实验结论成立需要哪些前提',
         'boundary': '注明必要、充分或尚待判断'},
 'O05': {'name': '关系',
         'dimension': 'D1',
         'definition': '被讨论的是两个或多个对象之间的对应、包含、依赖或其他可说明的联系。',
         'example': '两个上界怎样比较',
         'boundary': '同时出现未必有关'},
 'O06': {'name': '过程',
         'dimension': 'D1',
         'definition': '被讨论的是事情怎样逐步发生或完成，包含各阶段的次序与衔接。',
         'example': '完成一次实验的步骤',
         'boundary': '过程与最后产物分开'},
 'O07': {'name': '方法',
         'dimension': 'D1',
         'definition': '被讨论的是为达到目标而组织行动的做法，能够与某次实施及其结果分开说明。',
         'example': '用对照组比较两种处理',
         'boundary': '通用方法与本次具体做法分开'},
 'O08': {'name': '结果与结论',
         'dimension': 'D1',
         'definition': '被讨论的是某次行动或论证最终得到的产物、判断或确定的值。',
         'example': '报告最后写出的结论',
         'boundary': '看见结果不等于理解来历'},
 'O09': {'name': '依据与理由',
         'dimension': 'D1',
         'definition': '被讨论的是支持某项判断或选择的材料、前提或论证，而非单纯发生的先后。',
         'example': '作者凭哪一段下结论',
         'boundary': '分清实际依据和读者补充'},
 'O10': {'name': '表达与呈现',
         'dimension': 'D1',
         'definition': '被讨论的是内容使用的措辞、符号、结构或展示形式，而非仅讨论内容是否成立。',
         'example': '这里的绝对值记号',
         'boundary': '符号的含义可另标 O02'},
 'O11': {'name': '材料片段',
         'dimension': 'D1',
         'definition': '被讨论的是有明确版本和位置范围的文字、图像或其他资源中的局部内容。',
         'example': '当前版本的一段材料',
         'boundary': '停在标题前不代表读完本页'},
 'O12': {'name': '自身学习经历',
         'dimension': 'D1',
         'definition': '被讨论的是本人学习中实际发生、曾自述或正在回顾的尝试、帮助与变化。',
         'example': '回顾自己上次的尝试',
         'boundary': '想起某事仍可待核'},
 'O13': {'name': '他人的思考',
         'dimension': 'D1',
         'definition': '被讨论的是另一人的推理、考虑或作出决定的过程，其公开依据与推测需分开。',
         'example': '追问作者当时的考虑',
         'boundary': '解释须区分原文和推测'},
 'I01': {'name': '获取信息',
         'dimension': 'D2',
         'definition': '本人希望取得某项事实、位置或状态信息，尚不因此要求执行后续活动。',
         'example': '我上次读到哪儿',
         'boundary': '不含恢复阅读'},
 'I02': {'name': '理解含义',
         'dimension': 'D2',
         'definition': '本人希望弄清一个表述、概念或材料片段所指的内容及其意义。',
         'example': '邻域是什么意思',
         'boundary': '不自动解释整个证明'},
 'I03': {'name': '追问来历或发现过程',
         'dimension': 'D2',
         'definition': '本人希望知道一个结果或做法如何被发现、产生或想到，而非仅核其是否成立。',
         'example': '这个分类办法是怎样想到的',
         'boundary': '区别于问既定做法是否可用'},
 'I04': {'name': '寻求依据或解释',
         'dimension': 'D2',
         'definition': '本人希望知道某项判断或做法凭什么成立、为何合理，未必追问其发现经过。',
         'example': '为什么这样就够了',
         'boundary': '若问发现经过另看 I03'},
 'I05': {'name': '核对已有认识',
         'dimension': 'D2',
         'definition': '本人希望对已有答案、判断或理解作检查，检查对象与允许范围由当次请求确定。',
         'example': '请只检查我最后一行',
         'boundary': '范围限制另存'},
 'I06': {'name': '比较不同观点或方法',
         'dimension': 'D2',
         'definition': '本人希望并置不同观点或做法，弄清共同点、差别或各自条件，不预设胜负。',
         'example': '把两种选法放在一起看',
         'boundary': '无须预设哪种更优'},
 'I07': {'name': '解决具体问题',
         'dimension': 'D2',
         'definition': '本人希望达到当前具体任务的完成目标，但希望得到何种帮助仍需另有依据。',
         'example': '我想把这道题证完',
         'boundary': '未说明希望几步帮助'},
 'I08': {'name': '尝试独立完成',
         'dimension': 'D2',
         'definition': '本人希望亲自承担任务中的思考或操作，不把这一意愿当作已独立完成的证据。',
         'example': '我来选这个数',
         'boundary': '可与限步提示同时约定'},
 'I09': {'name': '请求提示',
         'dimension': 'D2',
         'definition': '本人希望获得帮助继续思考的线索，具体可透露的信息仍受当次约定限制。',
         'example': '给我一点方向',
         'boundary': '不等于同意给出结果'},
 'I10': {'name': '表达想法或感受',
         'dimension': 'D2',
         'definition': '本人希望说出自己的判断、念头或体验，未必是在提问或要求改变安排。',
         'example': '我觉得这一跳很突兀',
         'boundary': '不自动生成疑问'},
 'I11': {'name': '提出质疑',
         'dimension': 'D2',
         'definition': '本人希望检视某项说法、证据或安排是否站得住，并指出值得怀疑之处。',
         'example': '这样的样本足以代表全体吗',
         'boundary': '无需假定已经找到反例'},
 'I12': {'name': '探索其他可能',
         'dimension': 'D2',
         'definition': '本人希望寻找现有解释或做法以外的可行方向，不必先否定正在采用的方向。',
         'example': '能不能另找一条路',
         'boundary': '不代表拒绝原路线'},
 'I13': {'name': '应用与迁移',
         'dimension': 'D2',
         'definition': '本人希望把已有认识或做法带到另一任务中尝试，尚未说明尝试是否成功。',
         'example': '我想把这个办法放到新题试试',
         'boundary': '意图有别于实际成功'},
 'I14': {'name': '回顾与整理',
         'dimension': 'D2',
         'definition': '本人希望重新查看并组织已经历的内容与过程，不因此自动授权保存或公开。',
         'example': '我们回看刚才的过程',
         'boundary': '不自动同意公开或存档'},
 'I15': {'name': '保留记录',
         'dimension': 'D2',
         'definition': '本人希望指定的内容被持久保留，保存对象及用途不能由这句话任意扩大。',
         'example': '记下这句话',
         'boundary': '限指定对象'},
 'I16': {'name': '安排后续学习',
         'dimension': 'D2',
         'definition': '本人希望为后续学习确定某项行动、顺序或时机，是否长期有效需另行辨明。',
         'example': '下次先报位置',
         'boundary': '一次安排不扩成长久偏好'},
 'I17': {'name': '暂停或保留思考空间',
         'dimension': 'D2',
         'definition': '本人明确希望暂缓外部介入或留出自己思考的时间，不从无新发言推定此意愿。',
         'example': '先让我想一会儿',
         'boundary': '不从沉默补出暂停指令'},
 'A01': {'name': '观察',
         'dimension': 'D3',
         'definition': '有意识地留意并取得对象的可见特征或发生情况，暂不要求说明其原因。',
         'example': '留意到图中两条线颜色不同',
         'boundary': '先不补原因'},
 'A02': {'name': '辨认',
         'dimension': 'D3',
         'definition': '依据已知特征认出对象的身份、类别或所处结构，尚不等于决定如何处理它。',
         'example': '认出材料使用了对照结构',
         'boundary': '不代表已决定如何处理'},
 'A03': {'name': '回忆',
         'dimension': 'D3',
         'definition': '从记忆中重新取得以前接触的内容或经历，其准确性仍可能需要原件核实。',
         'example': '想起以前做过类似比较',
         'boundary': '回忆可能有误'},
 'A04': {'name': '复述',
         'dimension': 'D3',
         'definition': '依照已有说法重新表达其内容，内容首次由谁提出与复述是否准确分别判断。',
         'example': '照刚才的解释复述实验步骤',
         'boundary': '复述不算首次独创'},
 'A05': {'name': '描述',
         'dimension': 'D3',
         'definition': '陈述对象的样态、事实或发生经过，尚不要求交代为何如此或作价值判断。',
         'example': '写出自己刚做过什么',
         'boundary': '先不推定理由'},
 'A06': {'name': '解释',
         'dimension': 'D3',
         'definition': '给出使对象的含义、发生原因或成立理由可理解的说明，并保留说明的来源。',
         'example': '说明为何需要保留原始记录',
         'boundary': '记录是谁给出的解释'},
 'A07': {'name': '分解',
         'dimension': 'D3',
         'definition': '将一个整体任务、对象或论证拆成可分别处理的部分，同时保留它们的关系。',
         'example': '把报告任务分为取材和分析',
         'boundary': '拆分尚未完成所有步骤'},
 'A08': {'name': '比较',
         'dimension': 'D3',
         'definition': '把两个或多个对象放在共同考察维度下，辨察相同、不同或各自条件。',
         'example': '比较两份报告的论据',
         'boundary': '比较不强求排序'},
 'A09': {'name': '归类',
         'dimension': 'D3',
         'definition': '依据一定的共同特征或判准将实例放入类别，不能只凭表面相似认定同类。',
         'example': '把两例归到选取辅助量',
         'boundary': '保留不适用处'},
 'A10': {'name': '建立联系',
         'dimension': 'D3',
         'definition': '指出原先分开看待的对象或认识之间存在何种联系，并说明联系的根据。',
         'example': '联系上次材料中的判断标准',
         'boundary': '联系本身不证明迁移'},
 'A11': {'name': '区分',
         'dimension': 'D3',
         'definition': '明确划开容易混同的含义、角色或情形，指出用什么标准将它们分开。',
         'example': '区分验算和发现',
         'boundary': '不据术语就推定已理解'},
 'A12': {'name': '选择',
         'dimension': 'D3',
         'definition': '在明确或待查明的备选范围中确定采用的对象或做法，选择判准与条件另记。',
         'example': '从备选材料中选取一份',
         'boundary': '注明学生选、教师选或教材给'},
 'A13': {'name': '建立条件',
         'dimension': 'D3',
         'definition': '提出或确定使某目标或判断得以成立的限制，所建条件是否充分或必要须说明。',
         'example': '提出使比较公平的条件',
         'boundary': '勿改写成必要条件'},
 'A14': {'name': '提出假设',
         'dimension': 'D3',
         'definition': '将尚未证实的说法暂作讨论或推理的起点，并保持其有待核验的地位。',
         'example': '假定两组采用同一测量单位',
         'boundary': '还需说明如何得到'},
 'A15': {'name': '推断',
         'dimension': 'D3',
         'definition': '依据已经给出的材料与规则得到进一步判断，推理成立性不由动作名称保证。',
         'example': '由记录推断发生了什么变化',
         'boundary': '与向后寻找条件分清'},
 'A16': {'name': '预测',
         'dimension': 'D3',
         'definition': '在结果尚未观察或核实之前，对以后会发生或将得到什么作出预期判断。',
         'example': '预计换一组样本后仍有类似现象',
         'boundary': '不是已验结果'},
 'A17': {'name': '举例',
         'dimension': 'D3',
         'definition': '给出一个具体实例以说明某个概念、判断或做法，不凭单例建立普遍结论。',
         'example': '给出另一个符合定义的样本',
         'boundary': '一个例子不能证明普遍性'},
 'A18': {'name': '寻找反例',
         'dimension': 'D3',
         'definition': '尝试找到满足原适用条件却不符合某项判断的实例，以检验该判断的范围。',
         'example': '找一个使概括失效的例子',
         'boundary': '尝试未必成功'},
 'A19': {'name': '验证',
         'dimension': 'D3',
         'definition': '依据条件、标准或原始材料检查已有结果是否成立，不因此补出其发现过程。',
         'example': '用原始数据检查已给结论',
         'boundary': '不自动补上选择过程'},
 'A20': {'name': '评价',
         'dimension': 'D3',
         'definition': '依据某种判准判断对象的质量、合理性或价值，判准与个人感受应可区分。',
         'example': '评价某段论证跳跃',
         'boundary': '感受的具体含义仍可未知'},
 'A21': {'name': '修正',
         'dimension': 'D3',
         'definition': '有依据地调整原有答案、解释或做法，保留被改部分及促成改动的材料。',
         'example': '撤回计算更省的理由',
         'boundary': '原说法和改动依据并存'},
 'A22': {'name': '概括',
         'dimension': 'D3',
         'definition': '从若干具体内容提取共同特征或一般说法，并把结论限于已有证据支持的范围。',
         'example': '归纳几段材料共同的论证步骤',
         'boundary': '适用范围需另查'},
 'A23': {'name': '应用',
         'dimension': 'D3',
         'definition': '在一个实际任务中调用已有认识或做法，成功程度与是否受帮助分别核对。',
         'example': '把既有分析办法用于另一份报告',
         'boundary': '不从成功反推未受帮助'},
 'A24': {'name': '创造或提出方案',
         'dimension': 'D3',
         'definition': '提出供考虑的解释、做法或整体安排，其相对新意与贡献归属需另有依据。',
         'example': '提出另一种资料整理方案',
         'boundary': '记录贡献来源，勿先判原创'},
 'B01': {'name': '接触已有材料',
         'dimension': 'D4_behavior',
         'definition': '有原话或可见行为表明本人曾阅读、听取或见过某项已有内容，接触不等于掌握。',
         'example': '学生说已看过答案',
         'boundary': '标清自述与展示凭据'},
 'B02': {'name': '提出问题',
         'dimension': 'D4_behavior',
         'definition': '本人实际说出或写出希望获得回答的内容，其疑问对象可以明确定位。',
         'example': '写出一个问句或明确提问',
         'boundary': '问号并非必要条件'},
 'B03': {'name': '提出观点',
         'dimension': 'D4_behavior',
         'definition': '本人实际表达了一项可辨认的判断或主张，是否正确及是否有理由支持另判。',
         'example': '认为这份材料存在另一种解释',
         'boundary': '观点可未验证'},
 'B04': {'name': '作出尝试',
         'dimension': 'D4_behavior',
         'definition': '本人已经着手进行与任务有关的思考或操作，即使尚未得到答案也可成立。',
         'example': '设一个量开始试算',
         'boundary': '无需已有结论'},
 'B05': {'name': '给出结果',
         'dimension': 'D4_behavior',
         'definition': '本人实际提交了某个答案、结论或产物，结果来源与此前帮助不由提交行为证明。',
         'example': '报出一次测量的结果',
         'boundary': '检查此前谁给了什么'},
 'B06': {'name': '给出理由',
         'dimension': 'D4_behavior',
         'definition': '本人实际陈述了支持某项判断或做法的根据，理由是否充分仍需核验。',
         'example': '解释为何选择这份材料',
         'boundary': '是否充分另判'},
 'B07': {'name': '提出自己的方法',
         'dimension': 'D4_behavior',
         'definition': '本人实际贡献了一种可辨认的处理办法，其独立程度按先前材料与帮助判断。',
         'example': '提出不同解法并说明过程',
         'boundary': '还原教师帮助'},
 'B08': {'name': '指出困难或疑点',
         'dimension': 'D4_behavior',
         'definition': '本人明确标出了自己暂时做不到、接不上或有待核实的环节，不能由沉默代填。',
         'example': '明确指出一步接不上',
         'boundary': '不能从停顿推出'},
 'B09': {'name': '发现矛盾或错误',
         'dimension': 'D4_behavior',
         'definition': '本人指出了可定位的不一致、计算失误或其他错误候选，其是否成立还须核对。',
         'example': '指出报告前后采用了不同单位',
         'boundary': '还需核实冲突'},
 'B10': {'name': '提出不同解释',
         'dimension': 'D4_behavior',
         'definition': '本人实际给出有别于已有说明的理解或解释，二者是否相容另行判断。',
         'example': '提出另一种对原文的解释',
         'boundary': '不必然否定旧解释'},
 'B11': {'name': '修改原有答案或观点',
         'dimension': 'D4_behavior',
         'definition': '本人实际改变了此前提交的答案或主张，保留原答与新答才能判断改动。',
         'example': '改写上一行答案',
         'boundary': '保留旧答'},
 'B12': {'name': '在新情境中使用已有认识',
         'dimension': 'D4_behavior',
         'definition': '本人已在有别于原现场的任务中调用已有认识，是否完成及独立性仍分开核验。',
         'example': '在新题中用旧方法',
         'boundary': '成功与独立性另核'},
 'F01': {'name': '感到理解',
         'dimension': 'D4_feeling',
         'definition': '本人报告当前内容对自己已经说得通或能够理解，这种感受不能代替表现证据。',
         'example': '这一句我懂了',
         'boundary': '不等于掌握'},
 'F02': {'name': '感到困惑',
         'dimension': 'D4_feeling',
         'definition': '本人报告对内容的含义或各说法的关系感到混乱，不能从答错直接推断这种感受。',
         'example': '两个说法我听糊涂了',
         'boundary': '不从错误推断'},
 'F03': {'name': '感到困难',
         'dimension': 'D4_feeling',
         'definition': '本人报告任务对自己有较大阻力或负担，不等于已经尝试失败或长期不能完成。',
         'example': '这一步对我很难',
         'boundary': '与暂时做不出分开'},
 'F04': {'name': '感到顺畅',
         'dimension': 'D4_feeling',
         'definition': '本人报告理解或进行活动时衔接自然、推进顺利，不因此证明结论正确或已经掌握。',
         'example': '这样读下去很顺',
         'boundary': '不代替答题证据'},
 'F05': {'name': '感到意外',
         'dimension': 'D4_feeling',
         'definition': '本人报告所遇内容超出先前预期，这种出乎意料并不自动表示反对或怀疑。',
         'example': '没想到还能这样取',
         'boundary': '不等于质疑'},
 'F06': {'name': '产生兴趣',
         'dimension': 'D4_feeling',
         'definition': '本人报告对某项内容产生关注或想继续了解的吸引感，不自动形成后续学习安排。',
         'example': '我对这个例子很感兴趣',
         'boundary': '不自动安排学习'},
 'F07': {'name': '感到不确定',
         'dimension': 'D4_feeling',
         'definition': '本人报告对某项理解或判断拿不准，结论的实际对错与这种把握程度分开。',
         'example': '我拿不准这个解释',
         'boundary': '不代表判断错误'},
 'F08': {'name': '感到不认同',
         'dimension': 'D4_feeling',
         'definition': '本人报告不接受某项说法、理由或安排，反对的根据及对象是否有误另核。',
         'example': '这个理由我不认同',
         'boundary': '不自动判作者错'},
 'F09': {'name': '感到不连贯',
         'dimension': 'D4_feeling',
         'definition': '本人报告内容之间难以衔接或无法连起来，是否确有论证缺口仍待查明。',
         'example': '两句话之间我接不上',
         'boundary': '仅说跳得快仍有歧义'},
 'F10': {'name': '感到节奏不合适',
         'dimension': 'D4_feeling',
         'definition': '本人报告活动推进速度或停顿分配不适合当前需要，不据此认定内容本身缺步。',
         'example': '我想读慢一点，节奏太快了',
         'boundary': '不自动判缺失论证'},
 'F11': {'name': '自述能够完成',
         'dimension': 'D4_feeling',
         'definition': '本人明确表示自己能够完成某类或某项动作，尚不能替代当次实际展示。',
         'example': '我能核对表中的数据',
         'boundary': '与实际展示分开'},
 'F12': {'name': '自述暂时无法完成',
         'dimension': 'D4_feeling',
         'definition': '本人明确表示当前无法完成某类或某项动作，限制的时长与范围不得擅自扩大。',
         'example': '我目前还做不到',
         'boundary': '不能推成持久能力限制'},
 'P01': {'name': '含义',
         'dimension': 'D5',
         'definition': '尚待弄清一个概念、表述或材料所指的内容，问题在意义而不只是出处。',
         'example': '材料中这个术语的意思',
         'boundary': '词义先于本次选值'},
 'P02': {'name': '来源',
         'dimension': 'D5',
         'definition': '尚待定位某个说法、材料或结果来自何处，不能用发现过程代替可核出处。',
         'example': '哪段原文给出了这个定义',
         'boundary': '出处和发现经过分开'},
 'P03': {'name': '发现途径',
         'dimension': 'D5',
         'definition': '尚待弄清一个想法、结果或做法通过怎样的探索产生，而非只验其有效性。',
         'example': '怎样想到按这个标准分类',
         'boundary': '给出代入检查仍可能未解'},
 'P04': {'name': '理由与依据',
         'dimension': 'D5',
         'definition': '尚待确定某项判断或行动有什么支持、为何合理，即使结果已知仍可能未解。',
         'example': '为什么这个证据能支持结论',
         'boundary': '也可能已知选法'},
 'P05': {'name': '成立条件',
         'dimension': 'D5',
         'definition': '尚待明确某判断或推断成立需要满足哪些前提，须区分必要、充分与未知。',
         'example': '保证这个推断成立需要什么',
         'boundary': '勿混同适用的题型'},
 'P06': {'name': '中间过程',
         'dimension': 'D5',
         'definition': '尚待还原起点与终点之间如何衔接的步骤，不能仅因感到不顺就断言缺步。',
         'example': '从个人推到群体缺哪一步',
         'boundary': '纯感受不足以断定缺步'},
 'P07': {'name': '对象间关系',
         'dimension': 'D5',
         'definition': '尚待弄清两个或多个对象怎样相联及联系方向，不能用同时出现代替关系。',
         'example': '两条证据怎样共同支撑结论',
         'boundary': '不要猜依赖方向'},
 'P08': {'name': '差异',
         'dimension': 'D5',
         'definition': '尚待辨明对象、观点或做法在哪些方面不同，不预设需要评价谁更优。',
         'example': '两种整理材料的方式差在哪',
         'boundary': '未必在问优劣'},
 'P09': {'name': '选择标准',
         'dimension': 'D5',
         'definition': '尚待确定在若干可能中凭什么选取一项，问题着眼于判准而非必然追溯发现史。',
         'example': '凭什么选择这份资料',
         'boundary': '未必追问完整发现史'},
 'P10': {'name': '正确性',
         'dimension': 'D5',
         'definition': '尚待核实一个答案、推理或说法是否符合相应条件与标准，未必要求重做全部过程。',
         'example': '这一行有没有算错',
         'boundary': '不自动要求重做整题'},
 'P11': {'name': '必要性与可替代性',
         'dimension': 'D5',
         'definition': '尚待确定某要素是否不可缺少、某做法是否必须采用，以及是否存在可行替代。',
         'example': '必须采用这一种整理方法吗',
         'boundary': '比能否采用某种做法多一层'},
 'P12': {'name': '适用范围',
         'dimension': 'D5',
         'definition': '尚待明确某认识或做法能用于哪些对象和场合，不能只凭题名相似扩大范围。',
         'example': '换一组资料还能这样比较吗',
         'boundary': '需看新条件'},
 'P13': {'name': '矛盾',
         'dimension': 'D5',
         'definition': '尚待核实两项说法或证据是否真正不能同时成立，表面不一致可先保留为疑点。',
         'example': '前后两句话似乎冲突',
         'boundary': '可先作为疑点'},
 'P14': {'name': '实现方法',
         'dimension': 'D5',
         'definition': '尚待确定为了完成目标具体应怎样操作或衔接步骤，与最初如何想到做法分开。',
         'example': '具体怎样把条件合起来',
         'boundary': '区分怎么做和怎么想到'},
 'P15': {'name': '影响与后果',
         'dimension': 'D5',
         'definition': '尚待确定某项行动、条件变化或结论会带来什么后续作用，不先假定效果好坏。',
         'example': '若更换样本会影响什么',
         'boundary': '效果可未知'},
 'P16': {'name': '其他可能',
         'dimension': 'D5',
         'definition': '尚待寻找现有解释、方案或判断之外还有哪些说得通的方向，不必先推翻原说法。',
         'example': '还有什么说得通的解释',
         'boundary': '不要求先否认原解释'},
 'H01': {'name': '提供位置或材料',
         'dimension': 'D6',
         'definition': '他方给出寻找对象的定位信息或可访问材料，未必解释材料内容或透露解题步骤。',
         'example': '当前停点的节标题前',
         'boundary': '没有给出页记或下一段'},
 'H02': {'name': '重述问题',
         'dimension': 'D6',
         'definition': '他方在保留原任务条件与目标的情况下重新表述问题，不能暗中替本人完成关键分解。',
         'example': '重说一遍要证明的命题',
         'boundary': '勿暗中缩小求解范围'},
 'H03': {'name': '澄清概念',
         'dimension': 'D6',
         'definition': '他方解释术语、符号或类别的含义与边界，是否同时透露解法按实际内容另记。',
         'example': '说明报告中一个术语的含义',
         'boundary': '不等于已给解法'},
 'H04': {'name': '提出引导性问题',
         'dimension': 'D6',
         'definition': '他方以问题引导本人注意一个有助推进的环节，问题中已透露的信息也属于帮助。',
         'example': '问比较两组材料时还需要核对什么',
         'boundary': '若已点明关键对象，应同时记实际信息'},
 'H05': {'name': '提示思考方向',
         'dimension': 'D6',
         'definition': '他方指出可考虑的路线或关注方向，是否包含关键条件或结果取决于实际透露内容。',
         'example': '建议先比较两份原始记录',
         'boundary': '含关键条件时另列'},
 'H06': {'name': '提供关键条件',
         'dimension': 'D6',
         'definition': '他方给出对当前待完成步骤起决定作用的前提或限制，其关键性相对本步目标判断。',
         'example': '提供比较所必需而尚未提出的前提',
         'boundary': '取决于该题待发现的一步'},
 'H07': {'name': '提供部分步骤',
         'dimension': 'D6',
         'definition': '他方实际展示任务中的若干操作或推理环节，记录所到位置而不自动视为全程演示。',
         'example': '演示资料整理中的一个环节',
         'boundary': '记录老师停在哪一行'},
 'H08': {'name': '提供例子',
         'dimension': 'D6',
         'definition': '他方用一个具体实例帮助说明内容，实例中可能暗含当前任务所需信息。',
         'example': '给一个不同主题的例子',
         'boundary': '例子也可能提前泄露答案'},
 'H09': {'name': '提供反例',
         'dimension': 'D6',
         'definition': '他方提供一个与某判断不相容的具体实例，须注明它针对的命题与适用条件。',
         'example': '给出不符合概括的一种取法',
         'boundary': '注明反驳哪条命题'},
 'H10': {'name': '指出错误',
         'dimension': 'D6',
         'definition': '他方指出当前答案、推理或说法中的问题，是否同时给出修复办法分别记录。',
         'example': '指出把相关误作因果',
         'boundary': '是否讲出改法另记'},
 'H11': {'name': '给出具体结果',
         'dimension': 'D6',
         'definition': '他方直接提供一个确定答案、数值或产物，须相对本步目标区分中间结果与最终结果。',
         'example': '报出具体分类结果或最终结论',
         'boundary': '说清给了中间结果还是终值'},
 'H12': {'name': '完整演示',
         'dimension': 'D6',
         'definition': '他方展示从当前任务起点到完成目标的完整操作或论证，后续复述不能抹去这项帮助。',
         'example': '从目标一直演示到结论',
         'boundary': '后续复述应带此前帮助'},
 'H13': {'name': '比较不同方案',
         'dimension': 'D6',
         'definition': '他方并置不同做法并说明差别、条件或代价，不因此替本人确定唯一选择。',
         'example': '并列两种取法的代价和限制',
         'boundary': '不必宣布唯一优选'},
 'H14': {'name': '总结与整理',
         'dimension': 'D6',
         'definition': '他方将已有内容重新组织成要点或结构，这种整理与本人实际贡献分别归属。',
         'example': '归纳这一题里每步的作用',
         'boundary': '教师总结不算学生发言'},
 'C01': {'name': '原有疑问得到澄清',
         'dimension': 'D7',
         'definition': '前后证据显示原先具体疑问已获得解释或本人能说明所问之处，不能凭不再提问判定。',
         'example': '原来问术语含义，后能说明所指',
         'boundary': '不能凭没再问判定'},
 'C02': {'name': '模糊感受形成明确问题',
         'dimension': 'D7',
         'definition': '前后证据显示本人原先模糊的体验后来才形成可明确表达的问题，而非只是教师现在听懂。',
         'example': '读者明确说后来才意识到缺的是前提',
         'boundary': '若一直知道只是现在说，改教师理解'},
 'C03': {'name': '产生新的问题',
         'dimension': 'D7',
         'definition': '后续出现了此前尚未提出的疑问，须先排除原问题的重复表达或继续追问。',
         'example': '比较后另问分类标准如何产生',
         'boundary': '先查是否已有同问'},
 'C04': {'name': '原有问题进一步细分',
         'dimension': 'D7',
         'definition': '后续将已有问题拆成更具体的子问题，子问题仍保留与原问题的来路和联系。',
         'example': '把材料可靠性细分为来源和测量方式',
         'boundary': '细分保留来路'},
 'C05': {'name': '原有认识得到补充',
         'dimension': 'D7',
         'definition': '后续认识增加了原先未包含的内容，原有说法在原范围内仍可成立。',
         'example': '补充另一个同样适用的样本',
         'boundary': '旧说法仍成立'},
 'C06': {'name': '原有认识得到修正',
         'dimension': 'D7',
         'definition': '后续证据促使原有认识的部分内容改变，须明确改了什么而非仅增添一项信息。',
         'example': '从只能这样分类改为还有另一种标准',
         'boundary': '说明改了哪句话'},
 'C07': {'name': '原有认识被推翻',
         'dimension': 'D7',
         'definition': '后续证据使原有判断在所声称范围内不能成立，不因此抹去仍可核实的具体事实。',
         'example': '反例使一条全称判断失效',
         'boundary': '具体观察可保留'},
 'C08': {'name': '发现新的解释或方法',
         'dimension': 'D7',
         'definition': '后续出现相对该主体此前未有的说明或做法，其新意、来源和帮助须可区分。',
         'example': '首次提出不同的材料整理方案',
         'boundary': '相对谁而言新须说清'},
 'C09': {'name': '在新情境中完成应用',
         'dimension': 'D7',
         'definition': '后续证据显示本人在不同于原现场的任务中实际完成一次运用，而非只有迁移意愿。',
         'example': '换题后实际完成了一次应用',
         'boundary': '不同于想试试'},
 'C10': {'name': '在不同帮助条件下完成同类任务',
         'dimension': 'D7',
         'definition': '前后可比任务均有完成证据，但提供的帮助不同，不能单据这种对照断言能力增长。',
         'example': '两次都完成，前后得到不同帮助',
         'boundary': '不据此单独断言能力增长'},
 'C11': {'name': '原有困难再次出现',
         'dimension': 'D7',
         'definition': '后续另一现场又有证据表明同一困难存在，须核对困难是否确在相同环节。',
         'example': '另一题再次明确指出同一困难',
         'boundary': '先核对是否同一环节'},
 'C12': {'name': '发现原有判断的适用边界',
         'dimension': 'D7',
         'definition': '后续材料使原判断能成立与不能成立的范围更明确，边界须指向具体说法。',
         'example': '发现该比较方式要求统一测量口径',
         'boundary': '写清边界针对哪条说法'},
 'C13': {'name': '感受或态度发生变化',
         'dimension': 'D7',
         'definition': '前后原话或明确证据表明本人对同一对象的体验或态度改变，不能用未反对代替。',
         'example': '从不赞同转为认可特定理由',
         'boundary': '不以没有反驳代替'},
 'C14': {'name': '已解决的问题重新出现',
         'dimension': 'D7',
         'definition': '已有证据表明曾解决的问题后来再次成为疑问，原本未解决的继续追问不属此项。',
         'example': '明确已解后又对同一条件起疑',
         'boundary': '未解决过则属继续追问'}}


def term_index(state, course_id):
    """Return an independent code-keyed snapshot, without expanding source text."""
    get(state, "course", course_id)
    result = {code: {**deepcopy(row), "status": "active", "version": VOCAB_VERSION,
                     "relations": [], "relations_valid": True} for code, row in TERMS.items()}
    for entity in state.get("objects", {}).values():
        if entity["kind"] == "experience_term" and entity["data"].get("course_id") == course_id:
            data = entity["data"]
            result[entity["id"]] = {name: deepcopy(data[name]) for name in
                ("name", "definition", "example", "boundary", "status", "relations", "relation_versions") if name in data}
            result[entity["id"]].update(version=entity["version"], course_id=course_id)
    for code, row in result.items():
        if code in TERMS:
            continue
        bindings = row.get("relation_versions", {})
        row["relations_valid"] = all(target in result and result[target]["status"] == "active"
            and result[target]["version"] == bound for target, bound in bindings.items())
    return result


def term_view(state, course_id=None):
    """General words remain visible; course-specific hints respect independent work."""
    base = {code: {**deepcopy(row), "status": "active", "version": VOCAB_VERSION,
                   "relations": [], "relations_valid": True} for code, row in TERMS.items()}
    protected = False
    if course_id is not None:
        from t2ag_next.domains.compounding import independent_work
        protected = independent_work(state, course_id)
        if not protected:
            base = term_index(state, course_id)
    return {"schema": "t2ag.experience_terms.v1", "vocab_version": VOCAB_VERSION,
            "revision": state["revision"], "course_id": course_id,
            "read_only": True, "course_terms_withheld": protected, "terms": base}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _source(state, request, ref, course_id):
    require(isinstance(ref, dict) and set(ref) == {"kind", "id"}
            and isinstance(ref.get("kind"), str) and ref["kind"] in {"reflection", "thought"} and _text(ref["id"]),
            "EXPERIENCE_TERM_SOURCE", "Use saved course reflection or thought references.")
    data = _read(state, request, ref["kind"], ref["id"])
    require(not data.get("retired") and data.get("status") not in ("withdrawn", "retired"),
            "EXPERIENCE_TERM_SOURCE", "Use a current saved source.")
    actual = None
    if data.get("activity_id"):
        activity = _read(state, request, "activity", data["activity_id"])
        actual = activity.get("course_id")
    declared = data.get("course_id")
    require((declared or actual) == course_id and (not actual or not declared or actual == declared)
            and not data.get("reading_id") and data.get("scope") != "global",
            "EXPERIENCE_TERM_SCOPE", "Concept sources must belong to the same course.")
    return {**deepcopy(ref), "version": version(state, ref["kind"], ref["id"])}


def plan(state, request):
    require(request.get("action") in ACTIONS, "UNKNOWN_ACTION", "Unsupported experience vocabulary action.")
    payload = request["payload"]
    fields(payload, "id", "course_id", "name", "definition", "example", "boundary", "status", "relations", "source_refs", "reason")
    allowed = {"id", "course_id", "name", "definition", "example", "boundary", "status", "relations", "source_refs", "reason"}
    require(not set(payload) - allowed, "EXPERIENCE_TERM_FIELDS", "Generated bindings and historical fields cannot be supplied.")
    require(all(_text(payload[n]) for n in ("id", "course_id", "name", "definition", "example", "boundary", "reason")),
            "EXPERIENCE_TERM_TEXT", "Keep a nonempty definition, example, boundary and change reason.")
    identity, course_id = payload["id"], payload["course_id"]
    require(re.fullmatch(r"X[A-Za-z0-9_-]{1,63}", identity) is not None,
            "EXPERIENCE_TERM_ID", "Use a stable X extension code; base terms cannot be overwritten.")
    require(isinstance(payload["status"], str) and payload["status"] in {"candidate", "active", "retired"}, "EXPERIENCE_TERM_STATUS", "Use candidate, active or retired.")
    actor = _provenance(request)
    require(actor.get("role") == "teacher" and _text(actor.get("source")) and _text(actor.get("text")),
            "EXPERIENCE_TERM_ACTOR", "Concept definitions need attributed teacher judgment.")
    _read(state, request, "course", course_id)
    old = get(state, "experience_term", identity, False)
    if old is not None:
        old = _read(state, request, "experience_term", identity)
        require(old["course_id"] == course_id, "EXPERIENCE_TERM_SCOPE", "A stable concept cannot move between courses.")
    refs = payload["source_refs"]
    require(isinstance(refs, list) and bool(refs), "EXPERIENCE_TERM_SOURCE", "Retain at least one saved source.")
    bound_refs = [_source(state, request, ref, course_id) for ref in refs]
    require(len({(ref["kind"], ref["id"]) for ref in bound_refs}) == len(bound_refs),
            "EXPERIENCE_TERM_SOURCE", "Do not duplicate one source.")
    index = term_index(state, course_id)
    relations = payload["relations"]
    require(isinstance(relations, list), "EXPERIENCE_TERM_RELATION", "Relations must be a list.")
    pairs = set()
    for row in relations:
        require(isinstance(row, dict) and set(row) == {"kind", "target", "reason"}
                and isinstance(row.get("kind"), str) and row["kind"] in {"alias", "is_a", "related", "part_of"}
                and _text(row["target"]) and _text(row["reason"]),
                "EXPERIENCE_TERM_RELATION", "Use a typed relation with its target and scoped reason.")
        target = row["target"]
        require(target != identity and target in index and index[target]["status"] == "active",
                "EXPERIENCE_TERM_RELATION", "Relation targets must be other active concepts in this course.")
        require((row["kind"], target) not in pairs, "EXPERIENCE_TERM_RELATION", "Do not repeat a relation.")
        require(not ({("alias", target), ("is_a", target)} <= pairs | {(row["kind"], target)}),
                "EXPERIENCE_TERM_RELATION", "One target cannot be both equivalent and a strict parent.")
        pairs.add((row["kind"], target))
    # Query aliases are symmetric. Contract their equivalence classes first,
    # then verify that the directed strict-subtype graph remains acyclic.
    graph = {code: row.get("relations", []) for code, row in index.items()
             if row["status"] == "active" and row.get("relations_valid", True)}
    graph[identity] = relations
    parents = {code: code for code in index}
    parents[identity] = identity
    def representative(code):
        while parents[code] != code:
            parents[code] = parents[parents[code]]
            code = parents[code]
        return code
    for code, edges in graph.items():
        for edge in edges:
            if edge["kind"] == "alias":
                parents[representative(code)] = representative(edge["target"])
    hierarchy = {representative(code): set() for code in parents}
    for code, edges in graph.items():
        for edge in edges:
            if edge["kind"] != "is_a":
                continue
            child, parent = representative(code), representative(edge["target"])
            require(child != parent, "EXPERIENCE_TERM_CYCLE",
                    "Equivalent concepts cannot be strict subtypes of one another.")
            hierarchy[child].add(parent)
    indegree = {code: 0 for code in hierarchy}
    for targets in hierarchy.values():
        for target in targets:
            indegree[target] += 1
    ready = [code for code, count in indegree.items() if count == 0]
    visited = 0
    while ready:
        code = ready.pop()
        visited += 1
        for target in hierarchy[code]:
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
    require(visited == len(hierarchy), "EXPERIENCE_TERM_CYCLE",
            "Subtype links between equivalence classes must not form a cycle.")
    bindings = {}
    def bind(target):
        if target in bindings or target == identity:
            return
        row = index[target]
        require(row.get("relations_valid", True), "EXPERIENCE_TERM_STALE", "Review changed relation definitions before using them.")
        bindings[target] = row["version"]
        if target not in TERMS:
            _read(state, request, "experience_term", target)
        for edge in row.get("relations", []):
            if edge["kind"] in {"alias", "is_a"}:
                bind(edge["target"])
    for edge in relations:
        bind(edge["target"])
    history = deepcopy(old.get("history", [])) if old else []
    if old:
        history.append({"version": version(state, "experience_term", identity),
                        "data": {k: deepcopy(v) for k, v in old.items() if k != "history"}})
    data = {k: deepcopy(payload[k]) for k in allowed if k not in {"id", "source_refs"}}
    data.update(source_refs=bound_refs, reviewer=actor, vocab_version=VOCAB_VERSION,
                relation_versions=bindings, history=history)
    return [put("experience_term", identity, data)]
