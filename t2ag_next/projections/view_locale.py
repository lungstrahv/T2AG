"""Static reading-surface copy, Fable mechanism guides, and layout names; never translate saved prose."""
from collections.abc import Mapping
from contextvars import ContextVar
from functools import wraps
import inspect
import json
import os
from pathlib import PurePosixPath
import re

from t2ag_next.core.localization import resolve_language
from t2ag_next.core.model import DomainError, require

_UI = ContextVar('t2ag_view_language', default=None)
_LAYOUT = ContextVar('t2ag_layout_language', default=None)
_SEPARATE_LAYOUT = ContextVar('t2ag_separate_view_layout', default=False)
LAYOUT_VERSION = 2
RENDERER_VERSION = 't2ag.teaching-markdown.v2'

PATH_PARTS = {
    '10_学生': '10_student', '20_教师': '20_teachers', '30_学习计划': '30_learning_plans',
    '40_课程': '40_courses', '50_技能与规则': '50_skills_and_rules', '60_复利': '60_methods',
    '70_资料': '70_resources', '80_跨项目接口': '80_interfaces', '_旧版迁移档案': '_legacy_archive', '90_治理记录': '90_governance_records',
    '档案与偏好': 'profile_and_preferences', '活动记录_AR': 'activity_records_AR', '阅读': 'reading',
    '持续实践_EG': 'engagements_EG', '模板': 'templates', '个性化': 'overlays', '课程—教师映射': 'course-teacher-map', '课程组': 'course_groups',
    '执行绑定': 'bindings', '培养方案': 'curricula', '学生插图': 'student_illustrations',
    '治理记录': 'governance_records', '00_元治理': '00_meta', '10_核心流程': '10_core',
    '20_常规流程': '20_ordinary', '未分级': 'unclassified', '未归类': 'uncategorized',
    '课程与计划': 'courses_and_plans', '课堂与读源': 'classroom_and_sources',
    '练习与收尾': 'practice_and_closing', '方法与复利': 'methods_and_compounding',
    '阅读与实践': 'reading_and_practice', '维护与治理': 'maintenance_and_governance',
    '项目验证': 'project_verification', '未标日期': 'undated', '记录': 'records',
    '全局': 'global', '待明确范围': 'scope_unresolved', '未归属': 'unassigned',
    '教学正文': 'teaching_bodies', '课堂记录': 'classroom_records', '历史课堂': 'classroom_history',
    '原件': 'originals', '旧版工作记忆': 'legacy_working_memory', '共享资料': 'shared_resources',
    '未归属资料': 'unassigned_resources', '根目录文件': 'root_files',
    '想法': 'thoughts', '反思': 'reflections', '方法': 'methods', '关键推理': 'keystones',
    '实际使用': 'uses', '使用反馈': 'feedback', '问题': 'issues', '演进': 'evolutions', '架构决策': 'decisions', '建议': 'suggestions',
    '内建流程': 'builtin', '现役规则': 'active_rule', '旧版参考': 'legacy_reference',
    '知识网络': 'knowledge_network', '全景流程图谱': 'flow-atlas',
}
_REVERSE_PARTS = {v: k for k, v in PATH_PARTS.items()}


def language():
    return _UI.get() or 'zh'


def layout_language():
    return _LAYOUT.get() or 'zh'


def notebook_root(store):
    return store.root if store.path != store.root else store.root / 'derived' / 'notebook'


def notebook_manifest(store):
    if store is None:
        return None
    path = notebook_root(store) / '.notebook-manifest.json'
    for item in (path, *path.parents):
        require(not item.is_symlink() and not (item.exists() and getattr(item.lstat(), 'st_file_attributes', 0) & 0x400),
                'VIEW_PATH', 'Do not read linked notebook paths.')
    if not path.exists():
        return None
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise DomainError('VIEW_MANIFEST', 'Cannot read the notebook file manifest.') from error
    require(isinstance(value, dict) and value.get('schema') == 't2ag.notebook-files.v1'
            and isinstance(value.get('files'), dict), 'VIEW_MANIFEST', 'The notebook file manifest is invalid.')
    selected = value.get('layout_language', 'zh')
    require(isinstance(selected, str) and selected in {'zh', 'en'}, 'VIEW_MANIFEST', 'Unknown notebook layout language.')
    require(isinstance(value.get('entity_paths', {}), dict), 'VIEW_MANIFEST', 'Invalid notebook entity paths.')
    for name in list(value['files']) + list(value.get('entity_paths', {}).values()):
        require(isinstance(name, str) and not re.search(r'[:\\]', name) and not PurePosixPath(name).is_absolute()
                and all(part not in {'', '.', '..'} for part in name.split('/')) and name.endswith(('.md', '.json')),
                'VIEW_MANIFEST', 'The notebook manifest contains an unsafe path.')
    paths = value.get('entity_paths', {})
    require(all(isinstance(key, str) and '/' in key and all(key.split('/', 1)) for key in paths)
            and len(paths) == len({name.casefold() for name in paths.values()}),
            'VIEW_MANIFEST', 'Notebook entity paths must have unique safe ownership.')
    return value


def saved_entity_paths(store):
    # A private export is a distinct derived target. Its explicitly selected
    # layout must not inherit source paths or any source manifest identities.
    if _SEPARATE_LAYOUT.get():
        return {}
    return (notebook_manifest(store) or {}).get('entity_paths', {})


def choose_layout(store, state, explicit=None):
    if explicit is not None:
        return resolve_language(state, explicit)['language']
    manifest = notebook_manifest(store)
    if manifest is not None:
        return manifest.get('layout_language', 'zh')
    if store is not None and any((notebook_root(store) / part).exists() for part in PATH_PARTS if part[:2].isdigit()):
        return 'zh'
    return resolve_language(state)['language']


def localized(*, layout_text=False):
    """Carry explicit language through internal helpers without altering data."""
    def decorate(function):
        signature = inspect.signature(function)
        @wraps(function)
        def call(*args, **kwargs):
            bound = signature.bind(*args, **kwargs).arguments
            state, store = bound.get('state'), bound.get('store')
            explicit = bound.get('language')
            ui = resolve_language(state, explicit)['language'] if explicit is not None or _UI.get() is None else _UI.get()
            layout = bound.get('layout_language') or _LAYOUT.get() or choose_layout(store, state)
            layout = resolve_language(state, layout)['language']
            a, b = _UI.set(layout if layout_text else ui), _LAYOUT.set(layout)
            c = _SEPARATE_LAYOUT.set(bound.get('layout_language') is not None or _SEPARATE_LAYOUT.get())
            try:
                return function(*args, **kwargs)
            finally:
                _UI.reset(a)
                _LAYOUT.reset(b)
                _SEPARATE_LAYOUT.reset(c)
        return call
    return decorate


def path(text):
    """Translate only a static system path, never an entity ID or title."""
    if layout_language() == 'zh':
        return text
    parts = text.split('/')
    for i, part in enumerate(parts):
        stem, suffix = (part[:-3], '.md') if part.endswith('.md') else (part, '')
        parts[i] = PATH_PARTS.get(stem, {'课程_': 'course_', '阅读_': 'reading_',
            '补存_': 'supplement_', '_快照_': '_snapshot_'}.get(stem, stem)) + suffix
    return '/'.join(parts)


def label(text):
    """Display a known directory label in the UI language."""
    return translate(_REVERSE_PARTS.get(text, text))


_LINK_SAFE_ASCII = frozenset('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789/.-_~+')
_FRAGMENT_SAFE_ASCII = frozenset('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.:+~')


def _encode_link_part(text, safe_ascii):
    out = []
    for ch in text:
        code = ord(ch)
        if code >= 0x80 or ch in safe_ascii:
            out.append(ch)
        else:
            out.append(''.join(f'%{b:02X}' for b in ch.encode('utf-8')))
    return ''.join(out)


def encode_md_link_target(target, page='README.md'):
    """Readable GFM/VS Code relative link target: keep UTF-8 text, escape %, space, (), #."""
    raw = str(target)
    if raw.startswith('#'):
        return '#' + _encode_link_part(raw[1:], _FRAGMENT_SAFE_ASCII)
    anchor_match = re.search(r'\.(?:md|json|html)#([^/]*)\Z', raw, flags=re.IGNORECASE)
    if anchor_match:
        split_at = anchor_match.start() + raw[anchor_match.start():].index('#')
        path_part, separator, fragment = raw[:split_at], '#', raw[split_at + 1:]
    else:
        path_part, separator, fragment = raw, '', ''
    relative = os.path.relpath(path_part, str(PurePosixPath(page).parent)).replace('\\', '/')
    encoded = _encode_link_part(relative, _LINK_SAFE_ASCII)
    if separator:
        encoded += '#' + _encode_link_part(fragment, _FRAGMENT_SAFE_ASCII)
    return encoded


_STATUS_LABELS = {
    'ongoing': ('进行中', 'Ongoing'),
    'active': ('进行中', 'Active'),
    'recording': ('记录中', 'Recording'),
    'aged': ('陈年待抽查', 'Aged for review'),
    'maintenance': ('维护抽查', 'Maintenance review'),
    'planned': ('待开始', 'Planned'),
    'paused': ('已暂停', 'Paused'),
    'completed': ('已完成', 'Completed'),
    'closed': ('已关闭', 'Closed'),
    'archived': ('已归档', 'Archived'),
    'retired': ('已退役', 'Retired'),
    'open': ('待处理', 'Open'),
    'answered': ('已答复待确认', 'Answered'),
    'resolved': ('已解决', 'Resolved'),
    'deferred': ('已暂缓', 'Deferred'),
    'unknown': ('未标注', 'Unspecified'),
}

_WAITING_LABELS = {
    'comprehension': ('等待理解作答', 'Comprehension answer'),
    'confirmation': ('等待理解与感受确认', 'Confirmation gate'),
    'feeling': ('等待感受与疑问反馈', 'Feeling & question check'),
    'student_response': ('等待学生回应', 'Learner response'),
    'ready': ('准备进入下一块', 'Ready for next block'),
    'start': ('等待开课确认', 'Class start'),
    'authorization': ('等待推进许可', 'Next-step authorization'),
    'retest': ('等待错题复测', 'Mistake retest'),
    'closing': ('等待课末收尾', 'Lesson closing'),
    'exercise': ('等待习题作答', 'Exercise attempt'),
    'resume': ('等待恢复接续', 'Session resume'),
    'resume_course': ('等待恢复接续', 'Course resume'),
    'resolve_legacy_conflict': ('待核对迁入停点', 'Reconcile migrated stop'),
    'none': ('—', '—'),
}


def human_status(value):
    if value is None or value == '':
        return '—'
    pair = _STATUS_LABELS.get(str(value))
    if pair:
        return pair[1] if language() == 'en' else pair[0]
    return str(value)


def human_waiting(value):
    if value is None or value == '':
        return '—'
    pair = _WAITING_LABELS.get(str(value))
    if pair:
        return pair[1] if language() == 'en' else pair[0]
    return str(value)


def _format_intro_tuple(triple, lang):
    what_val, who_val, when_val = triple
    if lang == 'en':
        return (
            f'> **What lives here**: {what_val}\n'
            f'> **Who writes & reads**: {who_val}\n'
            f'> **When to come here**: {when_val}\n\n'
        )
    return (
        f'> **这里放什么**：{what_val}\n'
        f'> **谁写・谁读**：{who_val}\n'
        f'> **什么时候来这里**：{when_val}\n\n'
    )


_GUIDES = {
    'root': {
        'intro': {
            'zh': (
                '整个学习实例的人类可读总入口，串联当前记忆（`memory.md`）、全景流程图谱与 `10_学生`～`90_治理记录` 九大编号知识域。',
                '所有学习与治理事实仅追加写入 `_store/` 三链账本（`transactions` / `governance` / `telemetry`），再派生生成本目录树；学生与教师直接打开阅读。',
                '第一次打开学习空间、跨课程查看全局停点、查阅系统运转全景图，或确认某类对象归属哪个目录时。',
            ),
            'en': (
                'The human-readable home of this learning instance, linking `memory.md`, the panoramic flow atlas, and all nine numbered domains (`10_student` through `90_governance_records`).',
                'Actions append facts only to the three-stream ledger under `_store/` (`transactions`, `governance`, `telemetry`) and derive these Markdown pages; learners and teachers open and read them directly.',
                'When opening your learning space for the first time, checking positions across courses, consulting the flow atlas, or locating where a record type belongs.',
            ),
        },
        'body': {
            'zh': (
                '## 程序在这里怎么工作\n\n'
                'T2AG 采用**账本唯一权威 + 白盒派生视图 + 四线过程门控 + 多复利回路**架构：课堂、治理与遥测事实各归其链追加写入 `_store/`，绝不把 Markdown 阅读页当可变数据库。停课（`session.close`）时先把停点与时长稳妥写进账本，随后局部刷新首页、`memory.md`（若关联具体课程，一并刷新课程目录与该课主页），刷新状态记入回执 `readable_pages`；遇到人工手改则报 `VIEW_CONFLICT` 停手护稿，绝不静默覆盖，也不会回滚已保存的停课记录。\n\n'
                '```text\n'
                '● 课堂 / 阅读 / 治理动作\n'
                '▼ 追加写入 _store/ 三链账本（权威事实层）\n'
                '├─ transactions.jsonl  → 课程进度、原答、判评、AR/EG、复利方法\n'
                '├─ governance.jsonl    → 问题台账、变更史、自定义现役规则\n'
                '└─ telemetry.jsonl     → 三宿主会话被动 Token 与缓存指标（Codex / Antigravity / Claude Code）\n'
                '▼ 派生投影与多复利沉淀（阅读面层）\n'
                '├─ 停课局部刷新 ──→ 先落账本，再刷 README.md + memory.md（及所属课程目录与主页，见 readable_pages）\n'
                '├─ 纠错衰减回路 ──→ 课程错题库（3 次独立做对转维护）& 事前纪律存证\n'
                '├─ 积累增强回路 ──→ 60_复利 思维方法（四态接替 + method_use 校准）& 生词积累\n'
                '└─ 流量台账部件 ──→ 课堂疑问（结算入理解/方法）& 问题单（同根因复发满两次由 doctor 催办机器防线）\n'
                '◉ 人类在编辑器或 GitHub 中零乱码直读全部 Markdown\n'
                '```\n\n'
            ),
            'en': (
                '## How the program works here\n\n'
                'T2AG separates **append-only ledger authority** from **white-box Markdown projections**, governed by **four-line process gates** and **multi-compounding loops**. Learning, governance, and telemetry facts append to dedicated streams under `_store/`. On `session.close`, T2AG commits the stop to the ledger first and then refreshes `README.md` and `memory.md` in place (plus the course catalog and course page when the course is known), recording refresh status in `readable_pages`; any hand-edited page reports `VIEW_CONFLICT` so your manual notes and committed close both stay safe.\n\n'
                '```text\n'
                '● Classroom / reading / governance action\n'
                '▼ Append to _store/ three-stream journal (sole authority)\n'
                '├─ transactions.jsonl  → course stops, original answers, verdicts, AR/EG, methods\n'
                '├─ governance.jsonl    → issue ledger, changelog, active custom rules\n'
                '└─ telemetry.jsonl     → passive tri-host token and cache metrics (Codex / Antigravity / Claude Code)\n'
                '▼ Derived projections & compounding settlement (reading surface)\n'
                '├─ Session-close refresh ──→ commit stop first, then refresh README.md + memory.md (+ course index & page if known)\n'
                '├─ Error-decay loop      ──→ course mistake bank (3 clean passes → maintenance)\n'
                '├─ Accumulating loop     ──→ 60_methods tactics (4-state takeover + method_use)\n'
                '└─ Flow ledger parts     ──→ open questions & issue log (2 recurrences → doctor flags due check/tool)\n'
                '◉ Humans read clean UTF-8 Markdown directly in VS Code or GitHub\n'
                '```\n\n'
            ),
        },
    },
    '10_学生': {
        'intro': {
            'zh': (
                '你的个人档案与学习偏好（`档案与偏好/`）、低治理日常活动记录 `AR`（`活动记录_AR/`）与持续现实实践 `EG`（`持续实践_EG/`）。',
                '学生表达偏好、登记阅读笔记或实践行动后由程序写入；每次课程恢复（`resume`）时教师必读你的偏好与表达禁忌。',
                '核对老师是否准确记住了你的学习习惯与禁忌，或翻看跨书阅读笔记与长期实践（如生词、投资或项目纪律）的月度记录时。',
            ),
            'en': (
                'Your learner profile and preferences (`profile_and_preferences/`), lightweight activity records `AR` (`activity_records_AR/`), and sustained real-world engagements `EG` (`engagements_EG/`).',
                'Written through preference, reading, and engagement actions; read at the top of every course `resume` so the teacher honors your habits and taboos.',
                'When checking active preferences and taboos, or browsing monthly reading notes and long-running practice logs.',
            ),
        },
        'body': {
            'zh': (
                '## 程序在这里怎么工作\n\n'
                '本域管理**跨课属于你个人的长期信息与非课程活动**，与 `40_课程` 的正式课程进度严格解耦：\n'
                '- **偏好置顶保真**：个人偏好、表达禁忌与开课抽查开关在每次新会话恢复时直接进入不可裁切的 `teaching_floor`，未经你明确改口不会被单次课堂情绪覆盖。\n'
                '- **AR 与 EG 不抢课程进度**：`AR` 承接不占课时的阅读与观察，`EG` 承接带行动规则与复盘的现实实践；追加条目一律按事件自身明确日期分月归档，绝不用导入时间猜测发生月份。\n\n'
                '```text\n'
                '● 学生个人域对象\n'
                '├─ 档案与偏好 ──→ 每次 resume 置顶注入 teaching_floor（守护禁忌与节奏）\n'
                '├─ 活动记录 AR ─→ 稳定阅读意图 + 按真实事件月份归档（不自动变成正式课）\n'
                '└─ 持续实践 EG ─→ 现实规则·行动·证据·复盘（承载衰减纪律链或生词积累链）\n'
                '◉ 各归其位，绝不混写正式课程停点\n'
                '```\n\n'
            ),
            'en': (
                '## How the program works here\n\n'
                'This domain holds **learner-owned context and non-course activities**, cleanly decoupled from formal course progress in `40_courses`:\n'
                '- **Pinned teaching floor**: Personal preferences, expression taboos, and retest switches are injected into the non-droppable `teaching_floor` on every new session recovery.\n'
                '- **Independent AR & EG lifecycles**: `AR` tracks lightweight reading without consuming course slots, while `EG` tracks real-world practice rules, actions, and evidence; entries partition strictly by explicit event month.\n\n'
                '```text\n'
                '● Learner domain objects\n'
                '├─ Profile & preferences ──→ pinned into teaching_floor on every resume\n'
                '├─ Activity records (AR) ──→ stable reading intent + explicit-month pages\n'
                '└─ Engagements (EG)      ──→ real-world rules, actions & compounding logs\n'
                '◉ Clean ownership without perturbing formal course cursors\n'
                '```\n\n'
            ),
        },
    },
    '10_学生/档案与偏好': {
        'intro': {
            'zh': (
                '当前生效的个人学习档案（`current.md`），含长期学习偏好、表达禁忌、开课错题抽查策略与四维认知镜校准基线。',
                '仅在学生明确声明或更新个人设置时写入；教师在每次冷启动恢复（`resume`）时同源提取其中的核心约束。',
                '想确认自己的节奏偏好、提示习惯或表达禁忌是否已生效，或准备修改全局学习设置时。',
            ),
            'en': (
                'Your active learner profile (`current.md`), including study preferences, expression taboos, class-start retest policy, and cognitive calibration baselines.',
                'Updated only when you state or amend personal settings; extracted into `teaching_floor` whenever a teaching session resumes.',
                'When verifying whether your pacing preferences, hint habits, or expression taboos are recorded accurately.',
            ),
        },
        'body': {
            'zh': (
                '## 对象边界与认知校准纪律\n\n'
                '- **缺项留空不脑补**：学生未提供的背景条件保持留空，绝不凭单次闲聊推测画像。\n'
                '- **四维认知镜校准**：围绕「先给全景还是先看细节、直觉先行还是形式化先行、卡壳时偏好哪级提示、易在哪类隐含假设滑倒」持续校准，但单课临时微调归 `20_教师/个性化/`，课程停点归 `40_课程/`。\n\n'
            ),
            'en': (
                '## Boundary & Calibration Discipline\n\n'
                '- **No silent inference**: Unstated personal conditions remain blank rather than guessed from casual remarks.\n'
                '- **Cognitive mirror calibration**: Tracks overview-vs-detail preference, intuition-vs-formalism order, hint-level preference, and recurring assumption traps, while keeping course-specific tweaks in `20_teachers/overlays/` and course stops in `40_courses/`.\n\n'
            ),
        },
    },
    '10_学生/活动记录_AR': {
        'intro': {
            'zh': (
                '低治理、可随时暂停与重启的日常学习活动记录 `AR`；本版启用阅读子类，其他类型尚未开放。',
                '学生发起轻量阅读或观察记录时登记；恢复关联阅读或提炼跨书反思时供师生按需查阅。',
                '想记录一本课外书、一组文章或专题细读笔记，但不想把它变成带考核门槛的正式课程时。',
            ),
            'en': (
                'Low-governance, pausable daily learning activity records (`AR`); this release enables the reading subtype while other subtypes remain reserved.',
                'Created and appended when you log self-directed reading or observations; consulted on demand when resuming an `AR` thread or distilling cross-book reflections.',
                'When tracking books, essays, or close-reading notes without turning them into a formal graded course.',
            ),
        },
        'body': {
            'zh': (
                '## 对象职责与升级边界（对齐 `ActivityRecord` 规范）\n\n'
                '- **低治理、不占正式课时**：低治理、可暂停的活动记录；本版启用阅读子类，其他类型尚未开放。状态在 `recording`（记录中）、`paused`（已暂停）、`closed`（已关闭）间显式流转。\n'
                '- **升级不抹除历史**：若某项 `AR` 后续升级为 `40_课程` 下的正式课程，原 `AR` 完整保留历史原文与升级指针（`upgraded_to_course`），绝不伪造删除或篡改早期笔记。\n\n'
                '```text\n'
                '● 登记 AR 活动（recording）\n'
                '▼ 追加带日期阅读笔记 ──→ 按事件自身 YYYY-MM 分月归档（无日期归入「未标日期」）\n'
                '◇ 后续是否转为正式课程？\n'
                '├─ 否 ──→ 随时 paused / 恢复 recording / 读完 closed\n'
                '└─ 是 ──→ 在 40_课程 新建独立课程，原 AR 保留全文与升级指向指针\n'
                '◉ 轻量留痕，零课时负担\n'
                '```\n\n'
            ),
            'en': (
                '## Object Role & Course-Upgrade Boundary\n\n'
                '- **Lightweight & non-blocking**: Lightweight, pausable activity records (`recording`, `paused`, `closed`) that never consume formal course capacity; this version supports the reading subtype while other types are not yet available.\n'
                '- **Non-destructive course upgrade**: If a reading thread later graduates into a formal course under `40_courses`, the original `AR` keeps all historical notes and records an explicit `upgraded_to_course` pointer.\n\n'
                '```text\n'
                '● Open AR activity (recording)\n'
                '▼ Append reading notes ──→ partition into YYYY-MM pages by explicit event date\n'
                '◇ Promoted to a formal course later?\n'
                '├─ No  ──→ pause, resume recording, or close freely\n'
                '└─ Yes ──→ create independent course in 40_courses; retain AR & upgrade pointer\n'
                '◉ Zero-overhead reading provenance\n'
                '```\n\n'
            ),
        },
    },
    '10_学生/活动记录_AR/阅读': {
        'intro': {
            'zh': (
                '按稳定阅读意图组织的全部 `AR` 阅读活动子目录（每项阅读活动独立一夹，内含主页与 `记录/` 月度归档）。',
                '通过阅读登记与读书笔记动作写入；在阅读讨论或跨书复利提炼时读取。',
                '翻阅某本课外书或专题细读的阅读脉络、查看它与哪门课关联、或按月份回看摘录与批注时。',
            ),
            'en': (
                'All `AR` reading threads organized by stable reading intent (each reading thread has its own folder with `README.md` and monthly `records/` pages).',
                'Populated via reading registration and reading-note actions; read during reading discussions or cross-book reflection distillation.',
                'When revisiting a book or essay thread, checking its linked courses, or browsing monthly reading notes.',
            ),
        },
        'body': {
            'zh': (
                '## 阅读活动组织规则\n\n'
                '围绕稳定阅读意图记录，可跨多份材料；不自动升级课程。每条阅读笔记按其明确发生日期写入 `记录/<YYYY-MM>.md`，触发的方法与反思同步沉淀至 `60_复利/阅读_*/`。\n\n'
            ),
            'en': (
                '## Reading Thread Organization\n\n'
                'Records are organized around a stable reading intent, potentially spanning several materials, and never automatically become courses. Dated notes land in `records/<YYYY-MM>.md`, while distilled reflections settle under `60_methods/reading_*/`.\n\n'
            ),
        },
    },
    'entity:reading': {
        'intro': {
            'zh': (
                '本项 `AR` 阅读活动的意图声明、关联课程边界、本范围复利线索与分月读书笔记入口。',
                '由阅读活动创建与笔记追加动作维护；恢复阅读对话或核对跨书思考轨迹时查阅。',
                '继续推进这一阅读主题、核对上次记到了哪个月份，或查看由本阅读触发的反思与方法时。',
            ),
            'en': (
                'The intent statement, linked-course boundary, scoped compounding cues, and monthly note index for this `AR` reading activity.',
                'Maintained by reading and reading-note actions; read when resuming this reading thread or reviewing cross-book insights.',
                'When continuing this reading thread, checking monthly note pages, or inspecting reflections sparked here.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    '10_学生/持续实践_EG': {
        'intro': {
            'zh': (
                '围绕长期现实目标运转的持续实践 `EG`（每项实践独立一夹，包含行动契约、分月实证记录与可选专项台账如生词词根库）。',
                '记录实践规则、事前承诺、行动证据或生词沉淀时写入；复盘实践纪律与长期复利效果时读取。',
                '检查某项长期实践（如英语生词积累、项目打磨、执行纪律）的规则边界、月度行动留痕或复利统计时。',
            ),
            'en': (
                'Sustained real-world engagements (`EG`), each in its own folder with preserved rules, monthly action evidence, and optional specialized ledgers such as vocabulary roots.',
                'Written when logging engagement rules, action evidence, reviews, or vocabulary entries; read when auditing real-world compounding.',
                'When reviewing rules, monthly action logs, or vocabulary/root progress for a long-running practice.',
            ),
        },
        'body': {
            'zh': (
                '## 持续实践职责与双复利承载（对齐 `FieldPractice / Engagement` 规范）\n\n'
                '- **真实行动闭环**：围绕真实实践及其规则、行动、证据和复盘组织；也可以包含阅读行为，但核心锚点是现实世界中的持续行动与反馈，绝不代管 `40_课程` 进度。\n'
                '- **双子型复利载体**：`EG` 既可承载**事前存证型纠错衰减回路**（行动前锁规则，违规归因于自身动作而非外部环境），也可承载**长期积累增强回路**（如生词与词根家族持续沉淀）；若关联外部治理系统，外部系统保有其自身纪律权威。\n\n'
                '```text\n'
                '● 持续实践 EG（active / paused / archived）\n'
                '├─ 纪律型实践 ──→ 事前存证规则 → 行动与结果对比 → 自身动作归因（衰减违规率）\n'
                '└─ 积累型实践 ──→ 持续采集条目（如生词/作品） → 词根/方法归拢 → 长期存量复利\n'
                '◉ 行动证据按真实日期分月留存，与正式课程互不越权\n'
                '```\n\n'
            ),
            'en': (
                '## Engagement Role & Dual Compounding Support\n\n'
                '- **Action-centered boundary**: Organized around real practice, its rules, actions, evidence, and reviews; engagements may include reading, yet never own formal course progress in `40_courses`.\n'
                '- **Carries both compounding subtypes**: An `EG` can host a **pre-committed discipline decay loop** (locking rules before action, attributing slips to controllable choices) or an **accumulating reinforcement loop** (such as vocabulary and root families), while external governance systems retain their own authority.\n\n'
                '```text\n'
                '● Engagement EG (active / paused / archived)\n'
                '├─ Discipline track   ──→ pre-action rule → observed outcome → self-attribution\n'
                '└─ Accumulation track ──→ recurring entries (e.g. vocabulary) → root/method stock\n'
                '◉ Monthly dated evidence pages, cleanly separated from course cursors\n'
                '```\n\n'
            ),
        },
    },
    'entity:engagement': {
        'intro': {
            'zh': (
                '本项 `EG` 持续实践的目标边界、治理归属、持久规则原文与分月行动证据（含关联生词词根统计）。',
                '由实践登记、行动记录追加与生词管理动作写入；复盘实践执行情况时查阅。',
                '查看本项实践的既定规则、翻阅某个月份的真实行动复盘，或导出对应的生词与词根卡片时。',
            ),
            'en': (
                'The intent, governance boundary, preserved rules, monthly action evidence, and optional vocabulary summary for this `EG` engagement.',
                'Updated through engagement entry and vocabulary actions; read when reviewing real-world execution and progress.',
                'When checking the standing rules of this practice, reading monthly action logs, or running vocabulary queries.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    '20_教师': {
        'intro': {
            'zh': (
                '稳定的教师人格与教学法模板（`模板/`）、共享与单课教学个性化覆盖层（`个性化/`）以及课程—教师映射表。',
                '实例初始化时植入中英双语默认教师模板，调整教学风格时经教师与覆盖层动作登记；开课与恢复上下文时合并读取。',
                '挑选适合某门课的教师风格、核对当前课程绑定了哪位老师，或检查单课讲解微调与不可覆盖底线时。',
            ),
            'en': (
                'Stable teacher persona templates (`templates/`), shared and per-course teaching overlays (`overlays/`), and the derived course-to-teacher mapping table.',
                'Seeded with bilingual teacher templates at initialization and updated via teacher/overlay actions; merged by the runtime whenever a class starts or resumes.',
                'When comparing teacher personas, checking which teacher is mapped to each course, or auditing non-overridable teaching red lines.',
            ),
        },
        'body': {
            'zh': (
                '## 程序在这里怎么工作\n\n'
                '生效教学契约由三层叠加合成，并通过 `resume_floor` 按需精简提取核心语气，既防冷启动丢人设、又防长模板挤爆上下文：\n'
                '- **三层合成公式**：`生效教师表现 = 教师模板（Template） + 全局共享覆盖层（Shared Overlay） + 单课覆盖层（Course Overlay）`。\n'
                '- **7 条不可覆盖教学底线**：无论单课覆盖层如何微调语气，以下红线永久强制生效——①先当次读源再讲授；②单步切块不过载；③独立作答前严禁剧透答案或暗塞提示；④必须依据冻结判据评价学生原话；⑤理解与感受双确认后才推进；⑥严守学生个人表达禁忌；⑦禁止敷衍跳过未闭合疑问。\n\n'
                '```text\n'
                '● 20_教师 三层配置\n'
                '├─ 模板/（T001～T004 等稳定教学人格）\n'
                '├─ 个性化/（全局共享覆盖 + 单课呈现微调 + 课程—教师映射表）\n'
                '└─ 7 条不可覆盖红线（防剧透 · 必读源 · 冻判据 · 护禁忌）\n'
                '▼ resume_floor 同源提取精简底线 + read presentation 按需展开全文\n'
                '◉ 人设鲜活稳定，教学法纪律零退让\n'
                '```\n\n'
            ),
            'en': (
                '## How the program works here\n\n'
                'Effective teaching behavior composes three layers while `resume_floor` distills active persona cues so cold recovery stays lightweight without losing character:\n'
                '- **Three-layer composition**: `Effective Persona = Teacher Template + Shared Overlay + Course Overlay`.\n'
                '- **Seven non-overridable red lines**: Overlays tune tone and pacing, but never bypass core pedagogy—(1) current-session source scan before teaching, (2) single-block pacing, (3) zero spoilers before independent attempts, (4) grading against frozen rubrics, (5) comprehension & feeling confirmation gates, (6) strict respect for learner taboos, and (7) explicit question tracking.\n\n'
                '```text\n'
                '● 20_teachers three-layer stack\n'
                '├─ templates/ (T001–T004 & custom personas)\n'
                '├─ overlays/  (shared rules + per-course tuning + course-teacher-map.md)\n'
                '└─ 7 non-overridable red lines (no spoilers · source-first · frozen rubric)\n'
                '▼ Distilled into resume_floor on recovery + full text on demand via presentation\n'
                '◉ Consistent persona with uncompromised classroom rigor\n'
                '```\n\n'
            ),
        },
    },
    '20_教师/模板': {
        'intro': {
            'zh': (
                '每位可选教师的完整人格设定、提问风格、节奏偏好与示例示范（如内置 `T001`～`T004` 及自定义注册模板）。',
                '初始化时写入内置模板，新增或迭代教师时通过 `teacher.register` 更新；由 `course.teacher` 绑定到具体课程。',
                '想对比不同老师的讲课气质（如博学放松型、苏格拉底追问型、工程实战型等），为新课挑选合适主讲老师时。',
            ),
            'en': (
                'Complete persona definitions, questioning styles, pacing defaults, and dialogue cues for each teacher template (built-in `T001`–`T004` and custom templates).',
                'Seeded at initialization and extended via `teacher.register`; bound to individual courses via `course.teacher`.',
                'When comparing teaching styles to choose or switch the lead persona for a course.',
            ),
        },
        'body': {
            'zh': (
                '## 模板职责边界\n\n'
                '教师模板只定义**稳定的讲授人格、解释切入点与互动温度**，不持有任何单门课的进度或临时约定；同一模板可同时担任多门课的主讲教师，单课差异请放在隔壁 `个性化/` 目录。\n\n'
            ),
            'en': (
                '## Template Ownership Boundary\n\n'
                'A teacher template defines **reusable persona tone, explanation framing, and interaction warmth** without holding course-specific state. One template can serve multiple courses simultaneously; per-course adjustments belong in `overlays/`.\n\n'
            ),
        },
    },
    '20_教师/个性化': {
        'intro': {
            'zh': (
                '全局共享教学覆盖层、针对单门课程的呈现微调（`teacher_overlay`），以及自动派生的 `课程—教师映射.md` 总表。',
                '由 `teacher.overlay.revise` 与 `course.teacher` 动作维护；开课恢复与按需读取 `presentation` 时由运行时合成。',
                '想一眼核对每门课当前配了哪位老师、加了什么专属讲法约定（如「多画几何直觉图」「推导不省中间步」），或检查不可覆盖底线时。',
            ),
            'en': (
                'Shared teaching overlays, course-specific delivery adjustments (`teacher_overlay`), and the derived `course-teacher-map.md` table.',
                'Updated through `teacher.overlay.revise` and `course.teacher`; merged automatically during `resume` and `read presentation`.',
                'When checking which teacher and custom delivery rules apply to each course, or inspecting non-overridable classroom guardrails.',
            ),
        },
        'body': {
            'zh': (
                '## 覆盖层合成与同源提取规则\n\n'
                '- **单课微调不污染全局模板**：对某门课设置「先给直觉再证定理」只写该课 `overlay`，不会篡改其他课共用的 `T001` 模板原文。\n'
                '- **底线锁定**：共享层声明的 `non_overridable` 条款（防剧透、读源门、原答留痕、禁忌保护）优先级高于一切单课覆盖项。\n\n'
            ),
            'en': (
                '## Overlay Merging & Guardrail Priority\n\n'
                '- **Course-local isolation**: Adjusting delivery style for one course updates only its `teacher_overlay`, leaving the shared base template untouched for other courses.\n'
                '- **Guardrail precedence**: Items listed under `non_overridable` always take precedence over course-level convenience preferences.\n\n'
            ),
        },
    },
    '30_学习计划': {
        'intro': {
            'zh': (
                '宏观学习规划的三类解耦对象：参考培养方案（`培养方案/`）、多课并行容量组合（`课程组/`）与周期执行绑定（`执行绑定/`）。',
                '在制定首次方案、调整学期/月度多课配额或挂载弹性支线时经规划动作写入；排课与节奏复盘时读取。',
                '统筹每周学习总时长、决定本阶段主攻哪几门课、查阅学科先修拓扑，或把阅读支线柔性挂入周期日历时。',
            ),
            'en': (
                'Three decoupled macro-planning layers: reference curricula (`curricula/`), multi-course capacity groups (`course_groups/`), and execution bindings (`bindings/`).',
                'Recorded after learner confirmation via planning, group, and binding actions; consulted when balancing weekly capacity and study rhythm.',
                'When reviewing your overall study roadmap, adjusting concurrent course load, or attaching flexible reading tracks to a schedule.',
            ),
        },
        'body': {
            'zh': (
                '## 程序在这里怎么工作\n\n'
                'T2AG 严格拆解「学科参考地图」「时间容量容器」与「真实学习进度」，防止计划变动把真实学过的进度搞丢：\n'
                '1. **`培养方案`（参考拓扑）**：只提供课程先修关系与学分结构参考，**绝不自动建课或强推必学清单**。\n'
                '2. **`课程组`（容量与节奏分配）**：只管理并行门数上限、周工时配比与 `plan / calendar / review` 节奏窗口，**绝不拥有单门课进度**。\n'
                '3. **`执行绑定`（`R` 弹性挂载）**：把课程或自选阅读/通识支线柔性绑定到某个课程组窗口，随时解绑或调权，不影响 `40_课程` 内部停点。\n\n'
                '```text\n'
                '● 个人可用时间与目标盘点（未知条件留空不猜）\n'
                '├─ 培养方案/ ──→ 提供先修拓扑参考（不自动建课）\n'
                '├─ 课程组/   ──→ 分配每周容量、配额与复盘节拍（不持有进度）\n'
                '└─ 执行绑定/ ──→ 柔性挂载主修课与 R 弹性支线\n'
                '▼ 真实学到哪一页哪一题 ──→ 100% 独立保存在 40_课程/<各课>/\n'
                '◉ 换计划不丢进度，暂停课程组不毁学习记录\n'
                '```\n\n'
            ),
            'en': (
                '## How the program works here\n\n'
                'T2AG separates **reference topology**, **time-capacity budgeting**, and **actual course mastery** so changing schedules never corrupts saved progress:\n'
                '1. **`curricula/` (Reference maps)**: Prerequisite graphs and curriculum references that never auto-create courses.\n'
                '2. **`course_groups/` (Capacity & rhythm)**: Allocates weekly hours and `plan / calendar / review` cadences across concurrent courses without owning course state.\n'
                '3. **`bindings/` (`R` flexible links)**: Connects courses or self-chosen side-tracks to a group window; rebinding never alters a course\'s saved position in `40_courses`.\n\n'
                '```text\n'
                '● Learner conditions & goals (unknowns left blank)\n'
                '├─ curricula/     ──→ prerequisite reference topology (no auto-enrollment)\n'
                '├─ course_groups/ ──→ weekly time budget & review cadence (owns no cursor)\n'
                '└─ bindings/      ──→ flexible attachment of core & R side-track studies\n'
                '▼ Actual block/problem progress ──→ owned solely by each course in 40_courses/\n'
                '◉ Schedules adapt freely while mastery evidence stays intact\n'
                '```\n\n'
            ),
        },
    },
    '30_学习计划/培养方案': {
        'intro': {
            'zh': (
                '保留的名校或自定义参考培养方案原件与先修结构说明。',
                '迁入历史参考方案或归档参考蓝图时写入；规划新学期选课顺序与先修依赖时查阅。',
                '想看某门课在完整学科体系里的上下游位置，但暂不决定立刻开课时。',
            ),
            'en': (
                'Preserved reference curricula and prerequisite topology documents.',
                'Populated from imported or archived curriculum references; read when checking prerequisite chains for future courses.',
                'When exploring how subjects connect in a broader degree map before deciding whether to open a course.',
            ),
        },
        'body': {
            'zh': (
                '## 参考方案边界\n\n'
                '培养方案不是待办任务单：保留在这里的方案不会自动建课或改变当前计划；培养方案、课程组与课程之间不存在父子进度汇报链。\n\n'
            ),
            'en': (
                '## Reference Curriculum Boundary\n\n'
                'A curriculum map is a reference library, not an obligation queue: files here never auto-create courses or form a parent-child progress chain over `40_courses`.\n\n'
            ),
        },
    },
    '30_学习计划/课程组': {
        'intro': {
            'zh': (
                '管理多门课程并行节奏与时间配额的课程组对象页（含当前生效与待生效的 `plan / calendar / review` 约定）。',
                '由课程组创建与参数修订动作写入；查看周度排期、容量上限与节奏导航（`read rhythm`）时读取。',
                '同时推进多门课程想平衡主次精力、设置阶段复盘节点，或检查某课程组关联了哪几门课时。',
            ),
            'en': (
                'Course group pages managing concurrent course composition, time budgets, and active/pending `plan / calendar / review` schedules.',
                'Written via group creation and schedule update actions; read when balancing weekly workload or querying `read rhythm`.',
                'When coordinating effort across multiple active courses or checking group capacity agreements.',
            ),
        },
        'body': {
            'zh': (
                '## 课程组容量治理规则（对齐 `course_group_rules`）\n\n'
                '- **只管容量不管进度**：课程组管理组合与时间安排，每门课自己拥有学习进度；组外 `ongoing` 课程完全允许独立存在。\n'
                '- **显式日期基准**：生效与待生效周期参数按显式日期基准展示，绝不暗中改写各课程的停点游标。\n\n'
            ),
            'en': (
                '## Course Group Capacity Rules\n\n'
                '- **Capacity without ownership**: Course groups coordinate composition and weekly time budgets while each course owns its own progress; `ongoing` courses may exist outside any group.\n'
                '- **Explicit schedule basis**: Active and pending schedule parameters resolve against explicit date bases without touching course cursors.\n\n'
            ),
        },
    },
    '30_学习计划/执行绑定': {
        'intro': {
            'zh': (
                '连接课程组与具体课程（含 `R` 弹性通识/自选学习线）的执行绑定关系页。',
                '建立或调整课程组挂接关系时写入；排期导航与检查执行承接关系时读取。',
                '核对某个课程组当前实际挂接了哪些课程，或把一门弹性通识支线挂入/移出本周期节奏时。',
            ),
            'en': (
                'Execution binding pages linking course groups to specific courses (including flexible `R` general-learning tracks).',
                'Written when attaching or updating group-to-course execution links; read during schedule and rhythm navigation.',
                'When checking which courses are bound to a group window or detaching a flexible side-track.',
            ),
        },
        'body': {
            'zh': (
                '## 弹性执行绑定边界（对齐 `general_learning`）\n\n'
                '执行绑定只描述「本阶段在哪个组窗口下安排这门课的执行节拍」，不拥有课程正文、教材或停点；即使解除绑定，原课程在 `40_课程/` 中的一切学习证据分毫无损。\n\n'
            ),
            'en': (
                '## Flexible Binding Boundary\n\n'
                'Bindings describe execution scheduling relationships without owning course bodies, textbooks, or mastery state; unbinding leaves all course evidence in `40_courses/` untouched.\n\n'
            ),
        },
    },
    '40_课程': {
        'intro': {
            'zh': (
                '每门正式课程的独立学习空间（每课一夹：含课程主页 `README.md`、实时 `课堂记录/`、保留的 `教学正文/` 与迁入的 `历史课堂/`）。',
                '读源备课、单块讲授、理解判评、习题批改、错题登记与停课收尾时写入账本并派生更新；每次上课与课后复习时师生必读。',
                '进入某门课继续上课、一眼核对各门课停在哪一页哪一题、查看待复测错题数，或翻阅往期完整课堂问答与批改记录时。',
            ),
            'en': (
                'Independent workspaces for every formal course (one folder per course containing `README.md`, live `classroom_records/`, saved `teaching_bodies/`, and imported `classroom_history/`).',
                'Updated through source scanning, block teaching, comprehension grading, exercise reviews, mistake logging, and session closing; read before, during, and after class.',
                'When resuming a course, comparing exact positions and open mistakes across courses, or reading classroom transcripts.',
            ),
        },
        'body': {
            'zh': (
                '## 程序在这里怎么工作（双课堂模式与单步三门闭环）\n\n'
                '每门课独立拥有自己的契约、真实停点与证据链，支持 **`handout_guided`（长讲义精读 + 聊天窗三行短卡导读）** 与 **`stepwise_qa`（苏格拉底微步问答）** 两种课堂模式，并强制执行单步三门（理解确认 · 感受/疑问确认 · 下一块一次性授权）：\n\n'
                '```text\n'
                '● 开课 / 续课恢复（resume + 当次读源核对原文与整页 PNG）\n'
                '▼ 备块并冻结本块判据（criterion.create）+ 签发一次性呈现票（ticket.issue）\n'
                '◇ 课堂推进模式？\n'
                '├─ handout_guided ──→ 写入完整讲义文件 + 聊天窗只发「三行指路短卡」（可点击行号链接 / 一句路标 / 末尾单句确认短问）\n'
                '└─ stepwise_qa    ──→ 聊天窗直接呈现单步精炼讲解块与探测问题\n'
                '▼ 学生真实回应（说「我思考一下」则静默等待，严禁催促或偷塞提示）\n'
                '├─ 门 ① 理解确认（comprehension.assess，对照冻结判据实判原答）\n'
                '├─ 门 ② 感受与疑问（feeling.record，有疑问开 question 台账直至闭环）\n'
                '└─ 门 ③ 下一块授权（学生明确点头后才签发下一张 ticket，严禁连讲走飞）\n'
                '◉ 停点稳妥落入账本后，局部刷新首页、memory.md 与本课主页（若遇手改则在 readable_pages 提示 VIEW_CONFLICT 保护原稿）\n'
                '```\n\n'
            ),
            'en': (
                '## How the program works here (Dual Modes & Three-Gate Loop)\n\n'
                'Each course independently owns its contract, stopping cursor, and mastery evidence, supporting both **`handout_guided` (full handout file + 3-line chat card)** and **`stepwise_qa` (Socratic micro-step Q&A)** under three mandatory classroom gates:\n\n'
                '```text\n'
                '● Start / resume class (resume + current-session text & whole-page PNG scan)\n'
                '▼ Prepare block, freeze rubric (criterion.create) & issue one-shot ticket\n'
                '◇ Classroom delivery mode?\n'
                '├─ handout_guided ──→ write full handout + send 3-line pointer card (clickable line link / one-line signpost / single check question)\n'
                '└─ stepwise_qa    ──→ present one concise block and check question in chat\n'
                '▼ Learner response ("Let me think" triggers silent waiting—zero hints or rushing)\n'
                '├─ Gate ① Comprehension (comprehension.assess against frozen rubric)\n'
                '├─ Gate ② Feeling & doubts (feeling.record; open question ledger if needed)\n'
                '└─ Gate ③ Next-block authorization (issue next ticket only after learner nod)\n'
                '◉ Commit stop first, then refresh key pages in place (or preserve hand edits via VIEW_CONFLICT in readable_pages)\n'
                '```\n\n'
            ),
        },
    },
    'entity:course': {
        'intro': {
            'zh': (
                '本门课程的总控主页：汇集当前真实停点、全部 `lesson / exercise` 活动进度总表、待复测错题衰减库、待答疑问台账、开课契约与知识网络入口。',
                '每次备课、讲授、判答、批改习题或停课收尾时自动更新账本并在停课时按需刷新本页；师生课前接续与课后复盘直接阅读。',
                '准备开始今天这节课、确认上次停在哪一讲哪一题、核对本课还有几道错题待抽查，或从总表直达某次课堂与习题详情页时。',
            ),
            'en': (
                'The landing hub for this course: bringing together the live stopping position, the full `lesson / exercise` activity table, the mistake decay bank, open questions, the course contract, and compounding links.',
                'Updated by classroom, exercise, mistake, and session-close actions (refreshed automatically on session close); read by learner and teacher before and after every session.',
                'When resuming this course, checking your exact block or problem stop, reviewing open mistakes/questions, or jumping into a classroom record.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    '40_课程/*/课堂记录': {
        'intro': {
            'zh': (
                '本门课程下每次讲授活动（`lesson`）与习题训练活动（`exercise`）的完整白盒记录页。',
                '在课堂分块呈现、记录学生原答、冻结判据评分、习题提交批改与疑问解答时生成；课后复习与证据审计时阅读。',
                '想逐字回看某节课讲过的正文与补充解释、核对某道习题的原答与老师批改理由，或查阅当时的冻结评分判据时。',
            ),
            'en': (
                'Complete white-box transcripts for every `lesson` and `exercise` activity recorded in this course.',
                'Generated from presented blocks, original learner answers, frozen-rubric judgments, exercise submissions, and Q&A records; read for review and evidence auditing.',
                'When rereading a lesson explanation, inspecting your exact exercise answers and teacher feedback, or checking the frozen rubric used at grading time.',
            ),
        },
        'body': {
            'zh': (
                '## 同级活动模型与证据纪律\n\n'
                '- **`Lesson` 与 `Exercise` 同级并列**：新知讲授活动与独立做题活动平级挂在课程下，习题既保留教材题目原序，也记录教师教学编排顺序。\n'
                '- **历史记录不代替当次读源**：阅读本目录下的往期课堂正文或批改记录不构成新提交、重新评分，也不能免除新会话开课前的教材重扫核验。\n\n'
            ),
            'en': (
                '## Peer Activity Model & Evidence Discipline\n\n'
                '- **Peer `Lesson` & `Exercise` activities**: Teaching lessons and practice sets sit side by side under the course, preserving both textbook problem order and the teacher\'s instructional sequence.\n'
                '- **Read-only historical evidence**: Browsing past classroom records never submits a new attempt, alters scores, or substitutes for current-session source scanning.\n\n'
            ),
        },
    },
    '40_课程/*/历史课堂': {
        'intro': {
            'zh': (
                '从旧版工作空间迁入本课程的历史讲义、练习原答、旧考核卷与课堂插图源码快照索引。',
                '仅在迁移导入或补存旧仓快照时写入，原件字节只读锁存于 `_store/blobs/`；追溯迁入前学习历史时查阅。',
                '想翻看迁移前某节老课的原始讲义、旧练习提交原件或对比补存历史快照，且不希望干扰现行课程停点时。',
            ),
            'en': (
                'Index of imported historical lesson handouts, exercise attempts, past assessments, and illustration source snapshots for this course.',
                'Populated only during legacy migration or supplemental snapshot preservation with immutable bytes in `_store/blobs/`; read when auditing pre-migration study history.',
                'When revisiting pre-migration handouts or comparing supplemental historical snapshots without affecting live course progress.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    '40_课程/*/历史课堂原件': {
        'intro': {
            'zh': (
                '单份迁入历史课堂原件或补存快照的只读证据包装页（含来源快照、SHA-256 指纹与安全去活的原文展示）。',
                '迁移与快照补存时派生生成，底层二进制与原始字节严禁修改；查阅旧课细节或复制 `evidence` 导出命令时阅读。',
                '需要核对迁移前某份具体讲义、原答或插图源码的逐字原文与哈希凭据时。',
            ),
            'en': (
                'Read-only evidence wrapper for a single imported classroom original or supplemental snapshot, showing provenance metadata, SHA-256 hash, and inert preserved content.',
                'Derived from immutable legacy file records without executing scripts or modifying bytes; read when inspecting historical work or copying an `evidence` export command.',
                'When checking the exact preserved wording or binary hash of a pre-migration classroom file.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    '40_课程/未归属': {
        'intro': {
            'zh': (
                '暂未绑定到已登记课程编号的历史教学正文保留页。',
                '当迁入的教学记录缺少可唯一定位的课程归属时自动落入此处，绝不凭文件名硬猜课程；人工核清来源后查阅。',
                '排查迁移遗留的未归属讲义正文，确保没有任何一份历史教学文本被静默丢弃时。',
            ),
            'en': (
                'Preserved historical teaching bodies whose course ownership has not yet been uniquely established.',
                'Created automatically when an imported teaching log lacks a verified course ID rather than guessing from filenames; read during provenance review.',
                'When auditing unmapped historical teaching texts to ensure zero silent data loss.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    '50_技能与规则': {
        'intro': {
            'zh': (
                '系统的**程序性记忆（「怎么做」的方法与门控）**：包含 14 项内建流程技能、经治理准入的自定义现役规则、全景流程图谱（`全景流程图谱.md`）及只读旧版参考。',
                '内建技能随运行时只读分发，自定义现役规则必须带负例证据通过 `R-GATE` 准入登记；AI 代理按任务通道加载执行，人类随时白盒审阅。',
                '想看清 AI 老师在建课、读源、讲授、出题、复测、收尾、排障时遵守哪套流程门控，或审计当前有哪些自定义规则在生效时。',
            ),
            'en': (
                'The system\'s **procedural memory ("how to act")**: housing all 14 built-in workflow skills, governance-admitted active custom rules, the panoramic flow atlas (`flow-atlas.md`), and inert legacy references.',
                'Built-in skills ship read-only with the runtime, and active custom rules require negative-evidence admission through `R-GATE`; agents execute them by lane while humans inspect them openly.',
                'When inspecting the exact workflow gates behind planning, source reading, teaching, practice, retests, closing, or repair, or auditing active custom rules.',
            ),
        },
        'body': {
            'zh': (
                '## 程序在这里怎么工作（三级保护与过程治理架构）\n\n'
                'T2AG 严格区分**程序性记忆（`50_技能与规则`，定义怎么做事）**与**事实日志（`40_课程` / `90_治理记录`，记录发生了什么）**，并用**三类过程对象（门 · 流程 · 有向图，只放指针不复制多份正文防漂移）**与**三级保护制度**治理全部技能：\n\n'
                '| 保护级别 | 准入判据 | 修改与折旧纪律 | 典型承载内容 |\n'
                '|---|---|---|---|\n'
                '| **`00_元治理` (`meta`)** | **功能判据 + 再生推论**：管「规则、门控与记忆本身的生命周期」；若其余流程全失，凭元治理可重建秩序 | 改动须过 `R-GATE` **Q0 失败可见性拒收线**（「假保障比无保障更毒」）并留治理审计链 | 规则准入门、两振出局、生命周期与迁移边界 |\n'
                '| **`10_核心流程` (`core`)** | 用户明确要求长期保留，或经 ≥3 次重大迭代且含 ≥12 个关键步骤，或 13 天内触发 >5 次 | **默认 `diff-patch` 增量修补**，禁止无迁移验证整篇重写；替换或归档须有迁移与回归测试保护 | 首次方案、当次读源、单块判评、习题提示、收尾、错题复测 |\n'
                '| **`20_常规流程` (`ordinary`)** | 满足 **8 项创建门槛**（可跨单次事件泛化、触发清晰、步骤可执行、完成可观测、单点拥有者、明确消费方、不与核心重造轮子、过 Q0 线） | 按现役常规自定义规则最近一次有明确日期的使用记录观察：**满 14 天标冷门观察（`cold_watch`），满 40 天列归档候选（`archive_candidate`）**；只做提醒、退役由人拍板，**永不自动删除唯一副本** | 阅读与实践协同、专项项目验证、特定场景辅助流程 |\n'
                '| **`未分级`（非第四级）** | 旧版迁入时未声明保护级别的目录或历史文本 | **不是第四个保护级别**；仅作 `reference_only` 历史溯源，阅读绝不激活为现役规则 | 旧版导航说明与待归类历史参考 |\n\n'
                '### 四线门控有向图速览（详见 `全景流程图谱.md`）\n\n'
                '- **A 线 · 教学门**：①理解确认管教学质量 · ②感受/疑问管未尽之言 · ③下一块一次性授权管控制权防走飞 · ④习题提示闸门归学生开关 + ⑤门留痕。\n'
                '- **B 线 · 施工与维护门**：契约先行冻结、写面物理隔离、非作者独立复审。\n'
                '- **C 线 · 机器门**：`doctor` 确定性硬检查、`R-GATE` **Q0 失败可见性拒收线**（拒收看不出失败差异的品性口号）、**两振出局**（问题登记后同一根因又连续复发满两次，`doctor` 即报出待落实机器防线，须补齐真实检查/工具、失败信号与负例测试才能结案）。\n'
                '- **D 线 · 跨边界门**：公开发行四道零隐私门、云端课堂 `CH` 状态不变量、跨项目 `T1` 引用合同门。\n'
                '- **横切 ⑥ 取证纪律与「学生精熟 × 模型数据薄」危险格**：学生越精熟回答越简短，模型手头的上下文证据反而越薄——严禁把精炼简答脑补成「未考边界条件也已掌握」。\n\n'
                '```text\n'
                '● 进入任务入口（entry.teach / entry.plan / entry.audit）\n'
                '▼ 按通道加载内建流程技能 + 匹配声明了该 consumer 的现役自定义规则（旧版参考保持静默）\n'
                '◇ 过四线门控检查（A 教学三门 / B 施工门 / C Doctor & Q0 / D 跨边界门）？\n'
                '├─ 通过 ──→ 提交原子事务落盘\n'
                '└─ 失败 ──→ 按技能声明的 on_failure 精确回退到指定返工步骤（严禁硬闯或假装完成）\n'
                '◉ 流程白盒可查，规则有据可验\n'
                '```\n\n'
            ),
            'en': (
                '## How the program works here (Three-Tier Protection & Process Governance)\n\n'
                'T2AG separates **procedural memory (`50_skills_and_rules`, defining how to act)** from **factual ledgers (`40_courses` / `90_governance_records`, recording what happened)**, organizing process control through **three object classes (Gates · Flows · Directed Graph, linked by pointers without duplicating canonical text)** and **three protection tiers**:\n\n'
                '| Protection Tier | Admission Criterion | Revision & Depreciation Discipline | Typical Scope |\n'
                '|---|---|---|---|\n'
                '| **`00_meta` (`meta`)** | **Functional + Regeneration criterion**: governs the lifecycle of rules, gates, and memory itself so order can be rebuilt from first principles | Updates must clear `R-GATE` **Q0 failure-visibility rejection** ("false assurance is more toxic than no assurance") with full audit trail | Rule admission gate, two-strikes-out escalation, lifecycle governance |\n'
                '| **`10_core` (`core`)** | Explicitly long-term, or ≥3 major iterations & ≥12 key steps, or >5 triggers within 13 days | **Default `diff-patch` incremental updates** rather than wholesale rewrites; archival or replacement requires migration & negative-test coverage | First plan, current-session source scan, block grading, hints, closing, retests |\n'
                '| **`20_ordinary` (`ordinary`)** | Clears the **8-item creation threshold** (generalizable, clear trigger, executable steps, observable done state, single owner, declared consumer, non-duplicative, Q0-compliant) | Read-only tracking from the latest dated use of active ordinary custom rules: **14d cold watch / 40d archive candidate** (or `unknown` if undated); retirement stays a human decision, and **never auto-delete the sole copy** | Reading/engagement workflows, project verification, specialized routines |\n'
                '| **`unclassified` (not a 4th tier)** | Imported legacy texts lacking an explicit tier header | **Not a fourth protection level**; retained strictly as inert `reference_only` provenance | Legacy index notes & historical references |\n\n'
                '### Four-Line Gate Graph Overview (see `flow-atlas.md` for full diagrams)\n\n'
                '- **Line A · Teaching Gates**: ① Comprehension gate (quality), ② Feeling/question gate (unsaid doubts), ③ One-shot next-block authorization (learner pacing control against runaway lecturing), ④ Student-toggleable exercise hint gate + ⑤ Gate trace.\n'
                '- **Line B · Construction & Maintenance Gates**: Frozen contracts, exclusive write surfaces, independent non-author review.\n'
                '- **Line C · Machine Gates**: Deterministic `doctor` checks, `R-GATE` **Q0 failure-visibility rejection line** (no unobservable virtue slogans), and **two-strikes-out** (once an issue records two recurrences of the same root cause, `doctor` flags an overdue check or tool, requiring an implemented check/tool, failure signal, and negative test to close).\n'
                '- **Line D · Cross-Boundary Gates**: Four-gate zero-PII release check, cloud `CH` state invariants, cross-repo `T1` reference contracts.\n'
                '- **Cross-cutting ⑥ Evidence Discipline & "Learner Mastery × Thin Model Data" Danger Cell**: As a learner grows more fluent, answers get shorter and context data gets thinner—never extrapolate unverified edge conditions from a terse fluent reply.\n\n'
                '```text\n'
                '● Enter task lane (entry.teach / entry.plan / entry.audit)\n'
                '▼ Load built-in workflow skill + scoped active custom rules (legacy references stay inert)\n'
                '◇ Clear 4-line gate checks (A Teaching / B Maintenance / C Doctor & Q0 / D Boundary)?\n'
                '├─ Pass ──→ commit atomic ledger batch\n'
                '└─ Fail ──→ rewind to the exact step named in on_failure (never bluff past a gate)\n'
                '◉ White-box workflows with verifiable enforcement\n'
                '```\n\n'
            ),
        },
    },
    '50_技能与规则/00_元治理': {
        'intro': {
            'zh': (
                '`00_元治理 (meta)` 级别的程序性记忆：管理规则准入、门控架构、折旧归档与系统自身演化纪律的最高保护层。',
                '内建元治理流程随产品发布，自定义元规则须经严格治理审查登记；维护代理与人类治理者在增删改规则时必读。',
                '准备登记一条新规则、复盘为什么某条口号式规则被 `R-GATE` 拒收，或核查故障复发如何升级为机器检查时。',
            ),
            'en': (
                '`00_Meta governance (meta)` procedural memory: the highest protection tier governing rule admission, gate architecture, lifecycle archival, and system self-governance.',
                'Shipped via built-in meta workflows or registered under strict governance audit; read whenever proposing, amending, or retiring rules.',
                'When admitting a new custom rule, checking `R-GATE` Q0 failure-visibility requirements, or escalating a recurring issue into a machine gate.',
            ),
        },
        'body': {
            'zh': (
                '## 元治理判定与准入铁律（`playbook_management` + `R-GATE`）\n\n'
                '- **功能判据 + 再生推论**：只有直接管辖「规则、门控、记忆生命周期」的流程才入 `00_元治理`；若业务层常规技能丢失，依靠元治理准则即可重新审定并长出干净的技能树。\n'
                '- **`R-GATE` Q0 失败可见性拒收线**：任何候选规则若答不出「违反它时会产生什么可观测的失败信号与负例测试（`negative_test_ref`）」，立即在 Q0 线拒收——**假保障比无保障更毒**。\n'
                '- **两振出局（Two-Strikes-Out）**：问题首次登记后，若同一根因又连续复发满两次，`doctor` 会直接报出待落实机器防线（`issue.machine_landing_due`），此后不能再用口头叮嘱软结案，必须补齐确定性检查或工具、可观测失败信号与负例测试引用。\n\n'
            ),
            'en': (
                '## Meta-Governance Criteria & `R-GATE` Discipline\n\n'
                '- **Functional & Regeneration criterion**: Reserved strictly for workflows that govern the lifecycle of rules, gates, and memory itself.\n'
                '- **`R-GATE` Q0 failure-visibility rejection line**: Any proposed rule lacking an observable failure signal and `negative_test_ref` is rejected at Q0—**false assurance is more toxic than no assurance**.\n'
                '- **Two-strikes-out escalation**: Once an issue is logged and the same root cause recurs twice more, `doctor` flags `issue.machine_landing_due`—prose reminders can no longer close it; closure requires an implemented check or tool, an observable failure signal, and a negative-test reference.\n\n'
            ),
        },
    },
    '50_技能与规则/10_核心流程': {
        'intro': {
            'zh': (
                '`10_核心流程 (core)` 级别的关键教学与闭环技能：涵盖首次学习方案、当次读源、单块判评、习题提示、考试、错题复测与停课收尾。',
                '由产品核心目录与带负例测试的现役核心规则组成；每次规划、备课、上课判答与课末收尾时高频调用。',
                '查阅日常课堂主干闭环的每一步输入输出、完成判据与失败回退位置（`on_failure`）时。',
            ),
            'en': (
                '`10_Core workflows (core)` essential skills and active rules covering first plans, source scanning, block grading, practice hints, exams, mistake retests, and session closing.',
                'Maintained through product core skill definitions and negative-tested custom core rules; loaded across everyday planning and classroom turns.',
                'When checking the exact step-by-step gates, completion criteria, and `on_failure` rewind targets of core classroom loops.',
            ),
        },
        'body': {
            'zh': (
                '## 核心流程准入与修改保护纪律\n\n'
                '- **准入门槛**：满足其一即升入核心保护——①学生明确要求长期保留；②经历 ≥3 次重大实战迭代且包含 ≥12 个关键动作步骤；③13 天窗口内真实触发 >5 次。\n'
                '- **保护要求**：核心流程修改默认采用最小 **`diff-patch` 增量修补**，严禁未经语义等价核验与迁移登记（`rule_migration`）就整篇推倒重写或静默归档。\n\n'
            ),
            'en': (
                '## Core Tier Admission & Change Protection\n\n'
                '- **Admission criteria**: Qualifies when explicitly requested long-term by the learner, refined across ≥3 major iterations with ≥12 key steps, or triggered >5 times within 13 days.\n'
                '- **Change protection**: Amendments default to minimal **`diff-patch` updates**; wholesale replacement or archival requires explicit migration tracking and regression coverage.\n\n'
            ),
        },
    },
    '50_技能与规则/20_常规流程': {
        'intro': {
            'zh': (
                '`20_常规流程 (ordinary)` 级别的可复用专项技能与旧版常规手册参考：面向特定场景按需挂载，不阻塞核心主干。',
                '按真实场景需求创建并通过实际消费反馈维护；仅在命中对应专项任务（如课外阅读/实践协同、项目验证等）时按需加载。',
                '查阅非日常主干但可复用的专项工作流，或审视哪些常规流程正处于活跃使用、哪些仅作历史参考时。',
            ),
            'en': (
                '`20_Ordinary workflows (ordinary)` reusable task skills and retained ordinary playbook references, loaded on demand for specialized scenarios.',
                'Created under explicit generalization thresholds and maintained through real usage feedback; loaded only when matching a specific task topic.',
                'When consulting specialized workflows such as reading/engagement coordination or project verification.',
            ),
        },
        'body': {
            'zh': (
                '## 常规流程 8 项创建门槛与 14d/40d 折旧观测纪律\n\n'
                '- **8 项创建门槛**：①超越单次偶发事件可泛化；②触发信号明确；③步骤具体可执行；④完成态可观测；⑤单一责任拥有者；⑥声明具体消费入口（`consumer`）；⑦不与现有核心技能重复造轮子；⑧通过 `R-GATE` Q0 失败可见性检验。\n'
                '- **折旧观测与不删孤本铁律**：运行 `skill --category custom_rule --as-of YYYY-MM-DD`（或 `skill rule/<id>`）可只读查看现役常规自定义规则的 `usage_observation`——距最近一次有明确日期的使用满 **14 天**标为冷门观察（`cold_watch`），满 **40 天**列为归档候选（`archive_candidate`），缺少可靠使用日期则如实标为 `unknown`；只做提醒，退役归档仍由人拍板，**永不自动删除唯一副本**。\n\n'
            ),
            'en': (
                '## Eight-Item Creation Threshold & 14d/40d Depreciation Discipline\n\n'
                '- **8-item creation threshold**: (1) Generalizable beyond one incident, (2) explicit trigger, (3) concrete steps, (4) observable completion, (5) single owner, (6) declared `consumer`, (7) zero duplication of core skills, and (8) `R-GATE` Q0 failure visibility.\n'
                '- **14d/40d observation & sole-copy iron rule**: Run `skill --category custom_rule --as-of YYYY-MM-DD` (or `skill rule/<id>`) for read-only `usage_observation` on active ordinary custom rules: **14 days** since the latest dated use marks `cold_watch`, **40 days** marks `archive_candidate`, and undated rules stay `unknown`; retirement remains an explicit human decision, and **the system never auto-deletes the sole copy**.\n\n'
            ),
        },
    },
    '50_技能与规则/未分级': {
        'intro': {
            'zh': (
                '未声明或无法从原文确定保护级别的迁入历史条目；不是第四个保护级别。',
                '仅在旧版文件导入且原文不含保护级别标头时自动归入；仅供人类溯源查阅，运行时绝不自动加载执行。',
                '核对旧版迁入的导航说明或无标头历史文档原文，确认它们未被误当作现役规则激活时。',
            ),
            'en': (
                'Imported historical entries with no declared or determinable protection tier; this is not a fourth protection level.',
                'Populated only when an imported legacy document lacks a tier declaration; read for provenance inspection and never auto-executed.',
                'When auditing unclassified legacy notes and verifying they remain inert `reference_only` records.',
            ),
        },
        'body': {
            'zh': (
                '## 未分级边界说明\n\n'
                '未声明或无法确定级别的条目；不是第四个保护级别。此处文件一律标为 `reference_only`（仅供历史参考，不是现役规则），如需转化为现役规则必须补齐级别、消费方与负例测试后走治理准入动作。\n\n'
            ),
            'en': (
                '## Unclassified Boundary Note\n\n'
                'Entries with no declared or determinable level; this is not a fourth protection level. Every item here stays `reference_only` and cannot become an active rule without explicit governance registration and negative-test evidence.\n\n'
            ),
        },
    },
    'topic:课程与计划': {
        'intro': {
            'zh': (
                '本保护级别下归属「课程与计划」主题的流程技能、现役规则与旧版参考（覆盖首次学习方案、新课初始化、培养方案与课程组排期）。',
                '由 `builtin/first-plan` 等规划入口消费；在采集学习条件、提出方案、确认开课或调整多课组合时读取。',
                '查看系统如何保护「未知条件留空不猜」「方案未经学生确认绝不擅自建课」等规划门控时。',
            ),
            'en': (
                'Workflows, active rules, and legacy references under this tier for **Courses and plans** (onboarding plans, course initialization, curricula, and group scheduling).',
                'Consumed by planning entries such as `builtin/first-plan`; read when recording learner conditions, proposing plans, or opening courses.',
                'When checking how the system enforces learner plan confirmation and blank-unknown discipline.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    'topic:课堂与读源': {
        'intro': {
            'zh': (
                '本保护级别下归属「课堂与读源」主题的流程技能、现役规则与旧版参考（覆盖冷热恢复、当次读源、OCR 与整页 PNG 核对、单块呈现与理解感受判评）。',
                '由 `resume-source`、`source-ocr`、`feedback-save`、`anchor-contract` 等课堂主入口消费；每节正课高频执行。',
                '核查 AI 老师开课前如何重扫原书页与整页图、如何签发单步呈现票，以及如何基于学生原话过理解与感受双门时。',
            ),
            'en': (
                'Workflows, active rules, and legacy references under this tier for **Classroom and source reading** (session recovery, current-session scans, OCR/PNG verification, block delivery, and comprehension gates).',
                'Consumed by `resume-source`, `source-ocr`, `feedback-save`, and `anchor-contract`; executed on every live teaching session.',
                'When inspecting source-readiness checks, one-shot presentation tickets, and frozen-rubric comprehension grading.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    'topic:练习与收尾': {
        'intro': {
            'zh': (
                '本保护级别下归属「练习与收尾」主题的流程技能、现役规则与旧版参考（覆盖独立做题提示闸门、正式考试、错题到期抽查与停课收尾对账）。',
                '由 `practice-hint`、`exam`、`retest`、`save-close` 等入口消费；做题、考试、开课抽查与下课落盘时调用。',
                '了解分级提示闸门（方向提示 / 指定资料 / 完整解答）如何防剧透、错题如何按证据衰减退出、以及停课时如何核对未完事项并局部刷新阅读页时。',
            ),
            'en': (
                'Workflows, active rules, and legacy references under this tier for **Practice and closing** (exercise hint gates, formal exams, mistake retests, and session-close reconciliation).',
                'Consumed by `practice-hint`, `exam`, `retest`, and `save-close`; invoked during problem sets, assessments, spot-checks, and class wrap-up.',
                'When checking anti-spoiler hint ladders, mistake decay rules, or session-close partial refresh behavior.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    'topic:方法与复利': {
        'intro': {
            'zh': (
                '本保护级别下归属「方法与复利」主题的流程技能、现役规则与旧版参考（覆盖想法捕捉、反思提炼、方法压缩、实战调用与校准反馈）。',
                '由 `builtin/methods` 及复利恢复动作消费；在课中提炼思维方法与后续跨题调用校准时读取。',
                '查看如何把一次具体卡壳提炼成「触发线索 + 停止信号 + 最小替代动作」，并通过后续真题验证其有效性时。',
            ),
            'en': (
                'Workflows, active rules, and legacy references under this tier for **Methods and compounding** (thought capture, reflection, method distillation, real-problem application, and calibration).',
                'Consumed by `builtin/methods` and compounding recovery; read when distilling tactics or recording post-use feedback.',
                'When checking how raw study episodes become calibrated methods (`trigger + stop signal + replacement action`).',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    'topic:阅读与实践': {
        'intro': {
            'zh': (
                '本保护级别下归属「阅读与实践」主题的流程技能、现役规则与旧版参考（覆盖轻量活动记录 `AR`、持续实践 `EG` 与外部跨仓资料协同）。',
                '由 `builtin/reading-practice` 消费；在登记课外阅读、跟进现实实践行动或引用外部项目资料时调用。',
                '查看课外阅读与长期实践如何在不侵占正式课程进度的前提下有序归档与复盘时。',
            ),
            'en': (
                'Workflows, active rules, and legacy references under this tier for **Reading and practice** (`AR` reading threads, `EG` real-world engagements, and external reference coordination).',
                'Consumed by `builtin/reading-practice`; invoked when logging non-course reading, engagement evidence, or cross-project references.',
                'When checking how `AR` and `EG` stay lightweight without taking over formal course progress.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    'topic:维护与治理': {
        'intro': {
            'zh': (
                '本保护级别下归属「维护与治理」主题的流程技能、现役规则与旧版参考（覆盖故障定位修复、问题单与变更史维护、规则生命周期管理）。',
                '由 `builtin/repair`、`builtin/governance-history` 等审计与维护通道消费；登记问题、验证修复或审计规则时调用。',
                '查看遇到系统异常时如何只读取证、定位根因、写入独立治理链并刷新治理阅读页时。',
            ),
            'en': (
                'Workflows, active rules, and legacy references under this tier for **Maintenance and governance** (issue diagnosis, repair verification, changelog recording, and rule lifecycle management).',
                'Consumed by `builtin/repair` and `builtin/governance-history` on the audit lane; read when opening issues or recording verified fixes.',
                'When checking root-cause diagnosis steps, governance ledger separation, and rule maintenance rules.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    'topic:项目验证': {
        'intro': {
            'zh': (
                '本保护级别下归属「项目验证」主题的流程技能、现役规则与旧版参考（覆盖以真实工程或作品交付检验课程掌握度的验证闭环）。',
                '由 `builtin/project-verify` 消费；在 `praxis` 实践型课程或综合项目验收阶段调用。',
                '了解如何冻结项目验收标准、收集可复现的真实工程产物证据并给出分项验收结论时。',
            ),
            'en': (
                'Workflows, active rules, and legacy references under this tier for **Project verification** (verifying mastery through concrete project deliverables and frozen acceptance criteria).',
                'Consumed by `builtin/project-verify`; invoked during `praxis` courses or capstone verification milestones.',
                'When checking how project acceptance criteria are frozen before evaluation and verified against real artifacts.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    'topic:未归类': {
        'intro': {
            'zh': (
                '本保护级别下跨多个消费入口或暂未映射到单一任务主题的规则与历史参考。',
                '当自定义规则或旧版参考同时服务多条流程通道、无法唯一归入单一子主题时自动置于此处（绝不凭标题硬猜主题）。',
                '查阅横跨全局多个环节的通用参考规范（如全景流程总图旧稿、跨模块编码或治理总约）时。',
            ),
            'en': (
                'Rules and legacy references under this tier that span multiple workflow consumers or have no single-topic mapping.',
                'Placed here automatically whenever an item serves multiple built-in consumers or has no declared single topic, rather than guessing from titles.',
                'When inspecting cross-cutting reference contracts that span several workflow domains.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    '50_技能与规则/全景流程图谱': {
        'intro': {
            'zh': (
                '本学习实例内置的全景字符流程图谱（继承并升级自 Fable `t2ag_flow.md` + `gate_index.md` + `pattern_retire_loop.md`），一页看清 T2AG 从首次建档到多复利闭环的 7 张核心运转图。',
                '由投影层随 `notebook` 自动派生（零个人隐私硬编码，中英双语对等）；供学生、教师与维护代理随时白盒对照。',
                '想直观理解双课堂三门怎么过、四线门控怎么拦错、两条复利回路怎么分工、或停课局部刷新与 Token 采集怎么配合时。',
            ),
            'en': (
                'The instance\'s built-in panoramic character flow atlas (inherited and upgraded from Fable\'s `t2ag_flow.md`, `gate_index.md`, and `pattern_retire_loop.md`), presenting all 7 core runtime flows in one place.',
                'Derived automatically during `notebook` generation with full Chinese/English parity; read by learners, teachers, and maintenance agents as a white-box map.',
                'When visualizing how dual classroom modes, four-line gates, dual compounding loops, session-close refresh, and passive token telemetry fit together.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    '60_复利': {
        'intro': {
            'zh': (
                '跨课与单课沉淀的**认知复利存量库**：包含想法（`想法.md`）、反思、可复用思维方法（`方法.md`）、经你确认的关键推理（`关键推理.md`）、实战调用与校准记录，以及各课 `知识网络.md`。',
                '从真实作答、卡壳对比与课后复盘中提炼写入，按明确课程、阅读或全局范围分夹保存；后续同类任务恢复时按需唤醒（独立测验与考试期间自动遮蔽正文防剧透）。',
                '想回顾自己总结出的看家思维方法、查看某门课概念之间的知识网络连边，或检验某条方法在后来实战中到底管不管用时。',
            ),
            'en': (
                'Your **cognitive compounding stock** across courses and reading: housing saved thoughts (`thoughts.md`), reflections, reusable methods (`methods.md`), confirmed keystones (`keystones.md`), actual-use calibration logs, and per-course `knowledge_network.md` pages.',
                'Distilled from real problem-solving episodes under explicit course, reading, or global scope; surfaced during recovery while automatically withholding hints during independent work or exams.',
                'When reviewing distilled thinking tactics, exploring a course\'s concept network, or checking whether a method held up in subsequent practice.',
            ),
        },
        'body': {
            'zh': (
                '## 程序在这里怎么工作（多复利回路的智能架构）\n\n'
                'T2AG 把日常学习的「流量」持续沉淀为长期「存量」。按**恢复力（纠偏力量）落在何处**，全系统统一划分为**两大复利子型 + 一类流量台账部件**：\n\n'
                '| 维度 | 子型一：纠错衰减型（平衡回路 · 六要素） | 子型二：积累增强型（校准回路 · 五要素） | 回路部件：流量台账（外部结算） |\n'
                '|---|---|---|---|'
                '\n| **核心目标** | 让同类错误与违纪发生率随复测趋近于零（**债清退出**） | 让认知画像、思维方法与词汇品味越积越准（**永不退出，持续校准**） | 承接未决疑问与故障流量，防止遗忘丢失 |\n'
                '| **结构要素** | ①治理对象 · ②事前/事后时机 · ③归因层（**禁推外因**） · ④唯一消费方 · ⑤退出条件 · ⑥再入条件 | ①每轮流量 · ②唯一存量 · ③人机分工 · ④有界压缩 · ⑤可观察校准信号 | 登记入口 · 状态流转 · 结算去向（恢复力在外部回路手里） |\n'
                '| **实例代表** | `40_课程` 错题库（3 次独立做对转 `maintenance`，6 轮未过标 `aged`，再错重入）；事前存证型 `EG` 纪律链 | **`60_复利` 思维方法与认知画像**；`10_学生/持续实践_EG` 生词与词根库 | 课堂 `question` 疑问单（结算入理解/方法）；`90_治理记录/problemlog`（结算入规则/机器门） |\n'
                '| **防失真护栏** | 提示下做对不算独立清债；维护抽查失手立即重回活跃池 | 列出或读过绝不算掌握；必须经 `method_use` + `method_feedback` 正反实战信号校准，**防止存量「自信地错下去」** | 关闭条目等于完成下游结算，而非假装问题自动消失 |\n\n'
                '### 思维方法九步提炼与四态接替闭环（`method_distillation`）\n\n'
                '- **经典范式示例**：「**快速压缩，但延迟承诺**」（面对复杂条件先快速压缩结构释放工作记忆，但在核清边界反例前延迟锁定唯一解法承诺）。\n'
                '- **四态接替生命周期**：`candidate`（初提候选） → `reinforced`（变式调用验证有效） → `automatic`（间隔无提示自然内化） → `superseded`（被更深刻的新方法接替退役，保留历史链）。\n\n'
                '```text\n'
                '● 1. 真实原答卡壳 / 解法对比发现  ──→  2. 剥离单题表面数字提取结构矛盾\n'
                '▼ 3. 命名可识别「触发线索」      ──→  4. 定义刹住旧习惯的「停止信号」\n'
                '▼ 5. 压缩一句话「最小替代动作」  ──→  6. 当堂同构小步即时校验 → 落盘 candidate\n'
                '▼ 7. 跨题变式实战调用（记录 method_use；独立作答期仅给指针严禁剧透）\n'
                '▼ 8. 间隔无提示调用检验（记录 method_feedback 正向生效 / 边界失效修正）\n'
                '◉ 9. 更新接替状态：candidate → reinforced → automatic（或升级为新方法后标 superseded）\n'
                '```\n\n'
            ),
            'en': (
                '## How the program works here (Multi-Compounding Loop Intelligence)\n\n'
                'T2AG turns daily study **flows** into durable **stocks**. Classified by **where the restoring force lives**, every loop across the workspace follows **two compounding subtypes plus one flow-ledger component**:\n\n'
                '| Dimension | Subtype 1: Error-Correcting Decay (Balancing · 6 Elements) | Subtype 2: Accumulating Reinforcement (Calibrating · 5 Elements) | Loop Component: Flow Ledger (External Settlement) |\n'
                '|---|---|---|---|\n'
                '| **Goal** | Drive recurring errors toward zero (**retires once debt clears**) | Grow cognitive profile, methods & vocabulary (**never exits; continuously calibrated**) | Hold open doubts and issues until settled downstream |\n'
                '| **Elements** | (1) Target object · (2) Pre/post timing · (3) Attribution layer (**no external blame**) · (4) Sole consumer · (5) Exit · (6) Re-entry | (1) Per-round flow · (2) Sole stock · (3) Human-AI split · (4) Bounded compression · (5) Observable calibration signal | Open entry · status tracking · downstream settlement target |\n'
                '| **Examples** | Course `mistake` bank (3 independent passes → `maintenance`, 6 unpassed → `aged`, miss → re-entry); pre-committed `EG` discipline | **`60_methods` tactics & cognitive profile**; `EG` vocabulary & root families | Classroom `question` ledger (settles into understanding/methods); `problemlog` (settles into rules/checks) |\n'
                '| **Anti-drift guard** | Assisted answers never clear mistake debt; maintenance slips re-activate | Reading or listing a tactic never counts as use; `method_use` + `method_feedback` keep stock from **"going on being confidently wrong"** | Closing means verified downstream settlement, never silent expiry |\n\n'
                '### Nine-Step Method Distillation & Four-State Takeover (`method_distillation`)\n\n'
                '- **Canonical worked paradigm**: **"Compress fast, commit late"** (compress problem structure early to free working memory, while deferring commitment to a single solution path until boundary counterexamples are checked).\n'
                '- **Four-state takeover lifecycle**: `candidate` → `reinforced` → `automatic` → `superseded` (retired cleanly with lineage when replaced by a sharper principle).\n\n'
                '```text\n'
                '● 1. Real snag / solution contrast  ──→  2. Strip surface details to core tension\n'
                '▼ 3. Name observable Trigger Cue    ──→  4. Define habit-halting Stop Signal\n'
                '▼ 5. Distill Minimal Replacement    ──→  6. Immediate isomorphic check → save candidate\n'
                '▼ 7. Variant application in real work (record method_use; pointer-only in exams)\n'
                '▼ 8. Spaced unprompted retrieval & calibration (record method_feedback)\n'
                '◉ 9. Advance takeover state: candidate → reinforced → automatic (or → superseded)\n'
                '```\n\n'
            ),
        },
    },
    '60_复利/全局': {
        'intro': {
            'zh': (
                '跨越单门课程边界、可在多学科通用的全局思维方法、元认知反思与关键推理。',
                '当一条方法经跨课验证具备普适迁移价值（`scope: global`）时写入；各课恢复复利线索时按需共享唤醒。',
                '查阅自己跨数学、编程、阅读或实践通用的底层思维习惯（如「快速压缩，但延迟承诺」「先验量纲与极端特例」）时。',
            ),
            'en': (
                'Cross-disciplinary methods, meta-reflections, and keystones (`scope: global`) transferable across multiple courses and engagements.',
                'Recorded when a tactic proves generalizable beyond a single subject; surfaced across courses during compounding recovery.',
                'When reviewing foundational thinking habits (such as "Compress fast, commit late" or extreme-case sanity checks) that apply workspace-wide.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    '60_复利/课程_*': {
        'intro': {
            'zh': (
                '专属本门课程的想法、课后反思、学科解题方法、关键推理、实战调用校准记录，以及自动派生的课程 `知识网络.md`。',
                '在本课课堂问答、习题复盘、方法调用（`method_use`）与知识注记（`knowledge.tag / link`）时写入；本课恢复上下文时精准召回。',
                '考前或课前集中温习本课沉淀的专属解题套路、追踪某条方法的实战命中率，或打开 `知识网络.md` 查看概念与错题连边时。',
            ),
            'en': (
                'Course-scoped thoughts, reflections, subject-specific methods, keystones, `method_use` calibration records, and the derived `knowledge_network.md` graph.',
                'Populated from classroom episodes, exercise reviews, method applications, and knowledge notes in this course; recalled selectively on course resume.',
                'When reviewing tactics distilled in this course, checking post-use calibration outcomes, or exploring concept links in `knowledge_network.md`.',
            ),
        },
        'body': {
            'zh': (
                '## 课程复利校准与防剧透规则\n\n'
                '- **实战校准闭环**：方法页展示触发条件、停止信号与替代动作；只有登记了真实题目上的 `method_use` 与 `method_feedback` 才推进状态演化。\n'
                '- **独立作答遮蔽**：当本课处于独立习题或考试门控中时，运行时只返回方法编号指针，自动收起提示性正文。\n\n'
            ),
            'en': (
                '## Scoped Calibration & Anti-Spoiler Discipline\n\n'
                '- **Evidence-backed calibration**: Method pages track triggers, stop signals, and replacement actions; only real `method_use` and `method_feedback` entries advance calibration state.\n'
                '- **Independent-work shielding**: During unassisted problem sets or exams, recovery exposes pointer IDs only and withholds tactic prose.\n\n'
            ),
        },
    },
    '60_复利/阅读_*': {
        'intro': {
            'zh': (
                '围绕对应 `AR` 阅读活动沉淀的跨章节想法、读书反思与可迁移阅读方法。',
                '在阅读讨论与读书笔记复盘时按明确 `reading_id` 归属写入；继续该阅读主题时自动召回本范围复利线索。',
                '回顾某本课外书或专题阅读提炼出的核心洞见与论证框架时。',
            ),
            'en': (
                'Thoughts, reading reflections, and transferable analytical methods scoped to a specific `AR` reading activity.',
                'Recorded with explicit `reading_id` ownership during reading sessions; surfaced automatically when resuming that reading thread.',
                'When revisiting core arguments, mental models, and reflections distilled from a reading thread.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    '60_复利/待明确范围': {
        'intro': {
            'zh': (
                '尚未登记明确课程、阅读或全局范围的保留想法与方法条目。',
                '当迁入或草拟记录缺少明确 `scope` 时诚实保留于此，绝不凭标题字眼瞎猜所属课程；核清归属后可显式补标。',
                '盘点并归拢早期未标明适用范围的历史思考碎片时。',
            ),
            'en': (
                'Saved thoughts, reflections, and methods whose course, reading, or global scope has not yet been explicitly recorded.',
                'Placed here honestly whenever a record lacks verified scope metadata rather than guessing ownership from titles.',
                'When reviewing and assigning explicit scope to earlier uncategorized insights.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    '70_资料': {
        'intro': {
            'zh': (
                '教材、讲义 PDF 与参考资料的具名元数据目录（按单课专属 `课程_*`、多课 `共享资料`、`未归属资料` 分栏）及 `学生插图.md` 索引；二进制原件单份保存在 `_store/blobs/`。',
                '登记教材（`source.register`）、注册校验页面（`page.register`）或保存教学插图时自动收录；备课核对书目、检查原件哈希与复制 `evidence` 导出命令时查阅。',
                '想确认某门课挂了哪几本教材、核对本地 `_store/blobs/` 原件是否存在，或查看原文 + OCR + 整页 PNG 双源核对规则时。',
            ),
            'en': (
                'Metadata-only catalog pages for textbooks and reference sources (grouped into single-course `course_*`, `shared_resources`, and `unassigned_resources`) plus `student_illustrations.md`; binary originals stay once in `_store/blobs/`.',
                'Populated when sources, verified pages, or illustrations are registered; read when checking course materials, verifying SHA-256 hashes, or copying an `evidence` export command.',
                'When checking which textbooks belong to a course, confirming local blob existence, or reviewing OCR + whole-page PNG dual-source rules.',
            ),
        },
        'body': {
            'zh': (
                '## 程序在这里怎么工作（教材原文、OCR 文本层与整页 PNG 双源核对）\n\n'
                'T2AG 严禁「靠模型背书名凭记忆瞎讲」或「拿残缺纯文本提取冒充含公式/配图的原书页」：\n'
                '1. **单份原件 + 轻量目录卡**：几百 MB 的 PDF 只在 `_store/blobs/<sha256>` 存一份，本目录只生成可读元数据卡，绝不按文件名猜测课程归属。\n'
                '2. **OCR 文本层 + 整页 PNG 双源核验**：含公式、几何图形、表格或排版敏感结构的页面默认标为 `layout_critical`，**必须渲染并核对整页 PNG 图像（`whole_page_image`）**，纯文字不能单独充当读源证明。\n'
                '3. **存档不等于当次已读**：资料在库只代表原件完好，每次新会话备课讲授前仍须执行当次 `scan.record` 读源核对。\n\n'
                '```text\n'
                '● 教材原件入库（_store/blobs/<sha256> 单份锁定）\n'
                '▼ 页面预热与核验（assets prewarm + page.register）\n'
                '◇ 页面含公式 / 图表 / 排版敏感信息（layout_critical）？\n'
                '├─ 是 ──→ 强制要求整页 PNG 页图（whole_page_image）+ 核验文本双源对照\n'
                '└─ 否 ──→ 允许使用经原件哈希锚定的已核验纯文本（verified_text）\n'
                '◉ 新会话开课经 scan.record 实读核对后才放行备块讲授\n'
                '```\n\n'
            ),
            'en': (
                '## How the program works here (Original File, OCR Text & Whole-Page PNG Rules)\n\n'
                'T2AG forbids lecturing from vague model memory or treating lossy raw text extraction as equivalent to formula/diagram pages:\n'
                '1. **Single blob, zero guessing**: Large PDFs live once under `_store/blobs/<sha256>`; catalog folders follow explicit course links and never infer ownership from filenames.\n'
                '2. **OCR text + whole-page PNG verification**: Pages containing formulas, figures, tables, or layout-critical notation default to `layout_critical` and **require a rendered whole-page PNG (`whole_page_image`)** alongside verified text.\n'
                '3. **Preserved ≠ scanned this session**: Catalog presence proves storage integrity only; every new teaching session still requires a fresh `scan.record` check.\n\n'
                '```text\n'
                '● Source registered (_store/blobs/<sha256> single immutable copy)\n'
                '▼ Page prewarm & verification (assets prewarm + page.register)\n'
                '◇ Formula / figure / layout-sensitive page (layout_critical)?\n'
                '├─ Yes ──→ mandatory whole-page PNG image + verified text dual check\n'
                '└─ No  ──→ hash-anchored verified_text allowed after explicit confirmation\n'
                '◉ Current-session scan.record required before preparing or presenting blocks\n'
                '```\n\n'
            ),
        },
    },
    '70_资料/课程_*': {
        'intro': {
            'zh': (
                '明确归属本门课程的专属教材、讲义与参考资料元数据总表及单本详情核验页。',
                '在课程与资料建立唯一归属关系时自动生成（不复制二进制原件）；备课核查主教材指纹与导出命令时查阅。',
                '核对本门课登记了哪几本教材版本、查看 10 位短指纹，或点进详情页复制 `evidence` 原文件导出命令时。',
            ),
            'en': (
                'Metadata summary table and individual verification cards for textbooks and reference materials owned by this specific course.',
                'Generated automatically from explicit single-course `source` ownership without copying binary blobs; read when verifying course editions and hashes.',
                'When checking registered textbooks for this course, comparing short SHA fingerprints, or opening a detail card to export the original file.',
            ),
        },
        'body': {
            'zh': (
                '## 本课资料读源纪律\n\n'
                '教材原件保留在 `_store/blobs/` 中不等于当前会话已读过原书：凡涉及公式推导、配图与习题原序，备课时须结合核验文本与整页 PNG 页图双源对照。\n\n'
            ),
            'en': (
                '## Course Source Verification Discipline\n\n'
                'Preserving a file in `_store/blobs/` never substitutes for current-session reading: formula derivations, diagrams, and problem orders require checking verified text together with whole-page PNG renders.\n\n'
            ),
        },
    },
    '70_资料/共享资料': {
        'intro': {
            'zh': (
                '被两门及以上课程共同引用的跨课共享教材与参考资料目录（单份归口，避免多处重复建卡）。',
                '当同一 `source` 关联多个 `course_ids` 时自动汇入本目录；各关联课程备课与核对书目时共同查阅。',
                '查找跨多门课共用的基础工具书、公共讲义或共享参考手册及其关联课程清单时。',
            ),
            'en': (
                'Catalog of shared textbooks and reference sources explicitly linked to two or more courses (kept in one place without duplicate cards).',
                'Populated automatically whenever a `source` is linked to multiple `course_ids`; read across all participating courses.',
                'When looking up foundational handbooks or shared references used across several courses.',
            ),
        },
        'body': {
            'zh': (
                '## 多课共享与读源规则\n\n'
                '共享资料只保留一份底层二进制原件与一张详情核验页；各关联课程在上课时分别独立记录各自的当次 `scan.record` 读源范围。\n\n'
            ),
            'en': (
                '## Shared Ownership & Session Scan Rule\n\n'
                'Shared sources keep one underlying blob and one detail card, while each linked course tracks its own independent `scan.record` scope per session.\n\n'
            ),
        },
    },
    '70_资料/未归属资料': {
        'intro': {
            'zh': (
                '已入库保存原件指纹、但尚未登记明确课程关联的待归属资料目录。',
                '当资料入库时未指定 `course_id` 时诚实保留于此，严禁凭文件名里的课程代号自动硬猜归属；核清关系后可绑定课程。',
                '盘点暂未挂课的储备书目、核对其原件是否存在于 `_store/blobs/` 时。',
            ),
            'en': (
                'Catalog of registered source files whose course ownership has not yet been explicitly assigned.',
                'Retained here whenever a `source` has no recorded `course_id`, never guessing course links from filenames.',
                'When auditing unassigned reserve books or checking their preserved blob hashes before linking them to a course.',
            ),
        },
        'body': {
            'zh': (
                '## 未归属诚实保留原则\n\n'
                '即使文件名形如某课代号，只要账本未显式登记课程关系，就留在未归属栏；待师生确认用途后再关联至目标课程。\n\n'
            ),
            'en': (
                '## Explicit Ownership Principle\n\n'
                'Even if a filename resembles a course code, it stays unassigned until an explicit course relationship is recorded in the journal.\n\n'
            ),
        },
    },
    '80_跨项目接口': {
        'intro': {
            'zh': (
                '本学习实例与外部项目仓库、跨系统阅读桥及独立云端课堂交互的合同、消费留痕与同步回执总页。',
                '仅在显式登记外部引用合同（`external`）、记录实际消费（`external_use`）或启用云端课堂交换基线时写入；核查系统边界时读取。',
                '把学习空间与外部代码/研究仓库联动、核查某份外部文档是否被真实读取过，或排查云端课堂锚点映射状态时。',
            ),
            'en': (
                'Cross-project reference contracts, actual consumption receipts, cross-system reading contexts, and independent cloud classroom exchange baselines.',
                'Written only when explicit external-reference or cloud-exchange actions run; read when auditing peer boundaries and synchronization status.',
                'When linking this learning space with another repository, verifying actual consumption of an external artifact, or checking cloud classroom anchors.',
            ),
        },
        'body': {
            'zh': (
                '## 程序在这里怎么工作（两档跨仓引用合同与云端边界）\n\n'
                '各系统各自保有事实与写入权，T2AG 绝不越界直改外部项目文件，也绝不让外部漂移静默篡改本地进度：\n\n'
                '| 接口层级 | 模式 | 核心契约与防漂移机制 | 典型用途 |\n'
                '|---|---|---|---|\n'
                '| **T1 · 静态权威引用** | **`pinned`（锁 SHA 冻结）** | 绑定外部文件精确路径与 SHA-256；若对端上游改版漂移，本地显式告警并须经人工审核执行 `external.rebind` 重绑，绝不静默跟随 | 外部项目规范、题目集定稿、验收基准 |\n'
                '| **T1 · 活数据引用** | **`copy_on_use`（用时拷行留痕）** | 对端仓库保有持续写入权；本地课堂实际引用某行数据时写入 `external_use` 消费快照，分清「合同存在」与「实际读过」 | 关联工程日志、实验数据表、持续迭代仓库 |\n'
                '| **T2 · 阅读桥与云交换** | **`reading_context / cloud_baseline`** | 手机默认直连同一实例；仅显式启用独立云交换时才收发候选包，且云端锚点必须映射回本地真实块/题号后才放行续讲 | 跨端阅读回执、离线/云端候选课堂同步 |\n\n'
                '```text\n'
                '● 外部仓库 / 跨端系统交互\n'
                '├─ T1 pinned 合同 ──────→ 锁定快照 SHA → 上游变更时告警 → 人工审核 external.rebind\n'
                '├─ T1 copy_on_use 合同 ─→ 对端自管写入 → 本地实际消费时记 external_use 留痕\n'
                '└─ T2 云交换 / 阅读桥 ──→ 接收候选回执（≠ 已掌握） → 映射核验本地块/题后才接续课堂\n'
                '◉ 账本主权清晰，跨界联动零暗箱\n'
                '```\n\n'
            ),
            'en': (
                '## How the program works here (Two-Tier Cross-Repo Contracts & Cloud Boundary)\n\n'
                'Each system retains sole write authority over its own facts—T2AG never mutates peer repositories and never lets upstream drift silently alter local learning state:\n\n'
                '| Interface Layer | Mode | Contract & Anti-Drift Discipline | Typical Use |\n'
                '|---|---|---|---|\n'
                '| **T1 · Static Authority** | **`pinned` (SHA-locked)** | Locks exact peer path and SHA-256; upstream edits trigger drift visibility requiring explicit `external.rebind` rather than silent updates | External specs, frozen problem sets, rubrics |\n'
                '| **T1 · Living Data** | **`copy_on_use` (snapshot on read)** | Peer repo keeps ongoing write ownership; actual classroom use records an `external_use` receipt, separating contract existence from real consumption | Active codebases, experiment logs, field data |\n'
                '| **T2 · Reading & Cloud Bridge** | **`reading_context / cloud_baseline`** | Phones share the same instance by default; when independent cloud exchange is enabled, candidate anchors pause until mapped to verified local blocks/problems | Cross-device reading receipts, cloud classroom sync |\n\n'
                '```text\n'
                '● Peer repository / cross-device interaction\n'
                '├─ T1 pinned contract      ──→ lock SHA snapshot → flag drift → explicit external.rebind\n'
                '├─ T1 copy_on_use contract ──→ peer owns writes → log external_use receipt upon real consumption\n'
                '└─ T2 cloud / reading sync ──→ receive candidate (≠ mastery) → verify local block/problem mapping\n'
                '◉ Clear ledger sovereignty across system boundaries\n'
                '```\n\n'
            ),
        },
    },
    '90_治理记录': {
        'intro': {
            'zh': (
                '实际问题、演进、架构决策与建议，以及独立治理链派生的 `problemlog.md`（问题日志）与 `changelog.md`（变更日志）；这些记录不是技能正文。',
                '所有动作写入独立的 `governance.jsonl` 治理账本，可通过 `notebook --governance` 毫秒级单独刷新；供人类与维护代理追踪故障根因与改版验证。',
                '课堂上发现流程异常要提问题单、核查某次修复改了什么并靠什么测试验收，或盘点哪些遗留问题已真正结案时。',
            ),
            'en': (
                'Actual issues, evolution discussions, architectural decisions (`ADR`), and suggestions, plus `problemlog.md` and `changelog.md` derived from `governance.jsonl`; these records are not skill instructions.',
                'Appended to the dedicated `governance.jsonl` stream and refreshable in isolation via `notebook --governance`; read by learners and maintenance agents auditing root causes and repairs.',
                'When logging a workflow bug noticed in class, tracing verified fixes in the changelog, or checking open maintenance items.',
            ),
        },
        'body': {
            'zh': (
                '## 程序在这里怎么工作（过程治理与流量结算机制）\n\n'
                '- **分链隔离不扰课**：治理记录独立存于 `governance.jsonl`，维护登记与 `notebook --governance` 刷新绝不改写 `transactions.jsonl` 学习进度；保留的旧闭合主张（`legacy_resolution_claim`）诚实待核，绝不阻断普通上课。\n'
                '- **`problemlog` 作为流量台账部件 + 两振出局**：问题单本身没有自愈力，须凭可核验的修复证据闭环结案。问题首次登记后，若同一根因又连续复发满两次，`doctor` 会报出待落实机器防线（`issue.machine_landing_due`），此后须落地确定性检查或工具并附上失败信号与负例测试引用才能结案。\n'
                '- **阅读不生特权**：列出或打开问题单、建议单或演进讨论，不会自动产生关闭问题、激活规则或发布改版的授权。\n\n'
                '```text\n'
                '● 发现课堂或系统异常（gov.issue.open 写入 governance.jsonl）\n'
                '▼ 根因取证定位（严禁无证据盲改）\n'
                '◇ 同一根因在首次登记后是否已复发满两次（两振出局）？\n'
                '├─ 是 ──→ doctor 报待落实机器防线：落地确定性检查或工具，登记失败信号与负例测试引用后结案\n'
                '└─ 否 ──→ 修复验证 / 若立规则必过 R-GATE Q0 失败可见性与负例测试\n'
                '▼ 登记完成回执（gov.maintenance.complete）→ 自动刷新 changelog.md 与问题关联链\n'
                '◉ 故障结算为确定性防线，变更全程可追溯\n'
                '```\n\n'
            ),
            'en': (
                '## How the program works here (Process Governance & Flow-Ledger Settlement)\n\n'
                '- **Stream isolation**: Governance records live on `governance.jsonl` so issue tracking and `notebook --governance` refreshes never perturb learning transactions; retained `legacy_resolution_claim` items stay flagged for review without blocking study.\n'
                '- **`problemlog` as flow ledger + two-strikes-out**: Issues settle only through verifiable repair evidence. Once an issue is logged and the same root cause recurs twice more, `doctor` flags `issue.machine_landing_due`: closure then requires an implemented check or tool, its observable failure signal, and a negative-test reference.\n'
                '- **No implicit authority**: Reading or listing an issue, suggestion, or ADR grants no authority to close records, activate rules, or publish changes.\n\n'
                '```text\n'
                '● Observe workflow or runtime defect (gov.issue.open on governance.jsonl)\n'
                '▼ Evidence-based root-cause diagnosis\n'
                '◇ Has the same root cause recurred twice since the original issue (two-strikes-out)?\n'
                '├─ Yes ──→ doctor flags due machine enforcement: implement a check/tool and record its failure signal & negative test\n'
                '└─ No  ──→ verify repair / clear R-GATE Q0 & negative test if registering a rule\n'
                '▼ Record completion (gov.maintenance.complete) → refresh changelog.md & issue backlinks\n'
                '◉ Defects settle into verifiable guardrails\n'
                '```\n\n'
            ),
        },
    },
    '90_治理记录/问题': {
        'intro': {
            'zh': (
                '全部已登记系统与流程问题单（`issue`）的分状态目录索引及独立详情页。',
                '通过 `gov.issue.open` 等治理动作写入独立治理链；排障溯源与验收核对时结合 `problemlog.md` 查阅。',
                '按「未解决 / 已解决 / 旧版结案待核」分类查找具体问题单、核对根因描述及其关联的修复变更单时。',
            ),
            'en': (
                'Status-grouped directory index and individual detail pages for all recorded `issue` entries.',
                'Written to `governance.jsonl` via `gov.issue.open` and linked from completed maintenance entries; read alongside `problemlog.md` during debugging and verification.',
                'When inspecting individual issue records by status (`Open`, `Resolved`, or legacy claims awaiting review) and tracing linked changelog entries.',
            ),
        },
        'body': {
            'zh': (
                '## 问题台账治理准则\n\n'
                '`issue` 属于复利架构中的**流量台账部件**：每张问题单记录观测现象、影响范围与根因定位，修复验收后与 `changes/` 中的变更回执双向互链；旧版迁入的结案主张单独分组列示，不冒充已重验通过，也不阻塞日常学习。\n\n'
            ),
            'en': (
                '## Issue Ledger Discipline\n\n'
                '`issue` records act as a **flow-ledger component**: each page captures observed symptoms, scope, and root cause, cross-linking to verified entries under `changes/`. Imported legacy closure claims stay grouped separately without blocking everyday study.\n\n'
            ),
        },
    },
    '90_治理记录/changes': {
        'intro': {
            'zh': (
                '每次维护修复与版本升级的独立变更回执页（按发生日期倒序支撑 `changelog.md`）。',
                '仅在维护动作完成并通过验证（`gov.maintenance.complete` / `gov.history.record`）时追加写入；审计改版依据时阅读。',
                '核查某次具体更新发生于哪一天、改了什么、为什么改、跑过了什么验证，以及关联解决了哪几张问题单时。',
            ),
            'en': (
                'Individual maintenance and upgrade receipt pages backing `changelog.md` in reverse chronological order.',
                'Appended via `gov.maintenance.complete` or `gov.history.record` once validation passes; read when auditing change history and evidence links.',
                'When checking what changed in a specific update, why it was made, how it was validated, and which issues it addressed.',
            ),
        },
        'body': {
            'zh': (
                '## 变更史纯追加纪律\n\n'
                '变更记录严格只追加不覆盖，完整保留每次修复的发生日期、改动摘要、验证结果、工单证据链接与关联 `issue` 编号。\n\n'
            ),
            'en': (
                '## Append-Only Change History\n\n'
                'Change pages are strictly append-only, preserving occurrence dates, rationale, validation summaries, work-order pointers, and backlinks to addressed issues.\n\n'
            ),
        },
    },
    '90_治理记录/建议': {
        'intro': {
            'zh': (
                '日常上课与使用中捕捉到的体验优化与功能改进建议单（`suggestion`）。',
                '师生提出改进想法时记入 `governance.jsonl` 治理链；规划后续升级迭代时集中评估。',
                '翻看平时顺手记下的好点子、评估哪些建议值得立项进入下一版工单，且确保未采纳建议不会暗中干扰现行课堂时。',
            ),
            'en': (
                'Recorded improvement ideas and workflow `suggestion` entries captured during study or maintenance.',
                'Logged onto `governance.jsonl` without perturbing active classroom sessions; reviewed when planning future upgrades.',
                'When triaging saved improvement ideas or checking deferred suggestions.',
            ),
        },
        'body': {
            'zh': (
                '## 建议单边界\n\n'
                '建议单只保存待评估的改进设想与背景观察，阅读或保留建议不代表已获准修改系统行为或激活新规则。\n\n'
            ),
            'en': (
                '## Suggestion Boundary\n\n'
                'Suggestions preserve candidate ideas and observations only; listing or reading them never alters active runtime rules.\n\n'
            ),
        },
    },
    '90_治理记录/演进': {
        'intro': {
            'zh': (
                '围绕机制取舍、范式迁移与长期设计方向的演进讨论记录（`evolution`）。',
                '在跨版本设计复盘与机制推演时记入治理链；架构审阅与历史决策溯源时阅读。',
                '想弄清某项复杂机制当年比较过哪些备选方案、为什么最终收敛到现行设计时。',
            ),
            'en': (
                'Design `evolution` discussions capturing trade-off analyses and paradigm transitions across versions.',
                'Recorded on `governance.jsonl` during architectural reviews; consulted when tracing design rationale.',
                'When reviewing why a mechanism evolved in a particular direction and what alternatives were weighed.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    '90_治理记录/架构决策': {
        'intro': {
            'zh': (
                '正式架构决策记录（`ADR`），锁定核心不变量、模块边界与存储/协议选型依据。',
                '经架构裁定动作写入治理链；重构、扩写模块或核查底线约束时必读。',
                '确认某条底层架构红线（如三链分储、单实例双语投影、零静默覆盖）背后的正式裁定依据时。',
            ),
            'en': (
                'Formal Architectural Decision Records (`ADR`) locking core invariants, module boundaries, and protocol choices.',
                'Recorded via governance decision actions; consulted before structural changes or release audits.',
                'When verifying the formal rationale behind core invariants such as three-stream storage or conflict-safe views.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
    '_旧版迁移档案': {
        'intro': {
            'zh': (
                '从旧版 T2AG 迁入的全部原件登记、旧路径与现行对象来源对应表（含机器可读 `legacy-map.json` 与旧版工作记忆全文）。',
                '仅在迁移导入与补存历史快照时派生生成，底层原件锁存在 `_store/blobs/`；追溯旧仓文件去向时按需查阅。',
                '只有当你想核查旧仓某个文件迁到了新版哪张阅读页、或查阅旧版人工工作集全文时才来这里；日常上课请直接进 `40_课程`。',
            ),
            'en': (
                'Provenance mapping tables connecting imported legacy files and snapshots to current objects, including `legacy-map.json` and preserved legacy working memory.',
                'Derived from immutable migration records without touching current progress; consulted on demand when auditing historical file provenance.',
                'Only when tracing where a pre-migration file went or reading preserved legacy working memory; everyday study lives under `40_courses`.',
            ),
        },
        'body': {
            'zh': (
                '## 程序在这里怎么工作\n\n'
                '每条旧文件均保留精确的来源命名空间、快照标识与 SHA-256 指纹：能够唯一精确匹配来源的标明对象引用；存在同名多候选无法消歧的单独标记，绝不瞎猜覆盖，也绝不把旧快照误当成当前课堂停点或现役规则。\n\n'
                '```text\n'
                '● 旧版仓库原件与补存快照登记（SHA-256 锁存 _store/blobs/）\n'
                '▼ 核对现行对象的 legacy_path + namespace + snapshot + sha256\n'
                '├─ 唯一匹配 ──→ 生成指向当前阅读页的可点击来源引用\n'
                '└─ 多候选未消歧 / 仅原件保留 ──→ 诚实单列并附上原件直读入口（不等于功能遗漏）\n'
                '◉ 历史凭据零丢失，现行进度零污染\n'
                '```\n\n'
            ),
            'en': (
                '## How the program works here\n\n'
                'Every imported legacy file retains its namespace, snapshot ID, and SHA-256 hash. Uniquely matched provenance links point to current pages, while ambiguous or unmapped paths stay flagged honestly without guessing or activating old text as live state.\n\n'
                '```text\n'
                '● Registered legacy files & snapshots (immutable in _store/blobs/)\n'
                '▼ Match object legacy_path + namespace + snapshot + sha256\n'
                '├─ Unique match ──→ clickable provenance link to current reading page\n'
                '└─ Ambiguous / original-only ──→ flagged transparently with direct blob link\n'
                '◉ Complete historical provenance with zero state contamination\n'
                '```\n\n'
            ),
        },
    },
    '_旧版迁移档案/main-40_course': {
        'intro': {
            'zh': (
                '旧版 `main/40_course/` 目录下各门历史课程文件的分课来源对应表索引。',
                '按旧文件原始路径中的课程段自动分表（每课一表，控制单页体积便于流畅阅读）；核对旧课程文件迁移去向时查阅。',
                '想按原课程代号快速定位迁移前某门课的讲义、练习或配置原件对应关系时。',
            ),
            'en': (
                'Per-course provenance table index for legacy files imported from `main/40_course/`.',
                'Partitioned automatically by the course segment in each original legacy path to keep provenance tables compact and readable.',
                'When tracing how files from a specific pre-migration course directory map to current objects and preserved blobs.',
            ),
        },
        'body': {'zh': '', 'en': ''},
    },
}


_FLOW_ATLAS = {
    'zh': (
        '## 图例约定（继承自 Fable `t2ag_flow.md`）\n\n'
        '- `●` 流程起点 · `▼` 确定性动作 · `◇` 门控与条件分支 · `├─ / └─` 分支路径 · `◉` 落盘终点或稳态出口\n\n'
        '---\n\n'
        '## 图 1：首次启动、条件采集与学习方案确认（`builtin/first-plan`）\n\n'
        '```text\n'
        '● 首次进入学习实例（尚无已确认方案，或学生要求重做方案）\n'
        '▼ 采集学生自愿提供的目标与可用时间（planning.conditions.record，未知条件留空不猜）\n'
        '▼ 起草并完整展示可修改方案及显式假设（planning.propose + planning.present）\n'
        '◇ 学生审阅决定？\n'
        '├─ 提出修改意见 ──→ 更新方案并重新展示当前版（planning.revise → 回到审阅门，严禁套用旧同意）\n'
        '├─ 明确否决本案 ──→ 记录否决留痕（planning.reject）并停在规划态重新探讨\n'
        '└─ 明确确认采用 ──→ 锁定方案哈希（planning.confirm）→ 若含 Mastery 课询问开课错题抽查偏好（retest.policy.set）\n'
        '◉ 方案正式生效，各课程在 40_课程/ 独立建档待启动\n'
        '```\n\n'
        '## 图 2：冷热恢复与教材原文 + 整页 PNG 双源核对（`resume-source` + `source-ocr`）\n\n'
        '```text\n'
        '● 进入或恢复指定课程（views.resume 同源构建精简恢复包）\n'
        '▼ 置顶加载不可裁切底线（teaching_floor：表达禁忌 · 核心人设 · 当前停点 · 讲法模式 · 抽查开关）\n'
        '◇ 是否同一会话且当前 Scope 已核验（same_session & scope_is_current）？\n'
        '├─ 是（热续讲） ──→ 直接沿用本会话已核验读源范围继续当前块\n'
        '└─ 否（新会话冷启动，绝不继承旧会话扫描或旧票）\n'
        '   ▼ 定位当前 Scope 页面清单（source_plan 检查最新 page_head）\n'
        '   ◇ 页面是否含公式 / 配图 / 排版敏感内容（layout_critical）？\n'
        '   ├─ 是 ──→ 强制预热并实读整页 PNG（whole_page_image）+ 核验文本双源对照\n'
        '   └─ 否 ──→ 核对经原件 SHA-256 锚定的 verified_text\n'
        '   ▼ 写入本会话读源回执（scan.record）\n'
        '◉ 读源门放行，进入备块或到期错题抽查\n'
        '```\n\n'
        '## 图 3：双课堂模式、单步三门与「我思考一下」静默分支（`feedback-save`）\n\n'
        '```text\n'
        '● 备妥当前小节（block.create + criterion.create 冻结判据）并签发单步票（ticket.issue）\n'
        '◇ 课程讲授模式？\n'
        '├─ handout_guided（讲义精读） ──→ 完整讲义落盘文件 + 聊天窗仅发「三行指路短卡」（可点击行号链接 / 一句路标 / 末尾单句确认短问）\n'
        '└─ stepwise_qa（微步问答）    ──→ 聊天窗呈现单步讲解与一个清晰理解探测题（block.present）\n'
        '▼ 等待学生回应\n'
        '◇ 学生说「我思考一下 / 等我想想」？\n'
        '├─ 是（静默思考分支） ──→ 立即简短应答并彻底静默等待；严禁追问催促、严禁偷塞提示、严禁推进状态\n'
        '└─ 否（给出实质原答）\n'
        '   ▼ 【门 ① 理解确认】对照冻结判据实判学生原话（comprehension.assess，严禁事后改判据凑对）\n'
        '   ▼ 【门 ② 感受与疑问】询问直觉感受与未尽疑问（feeling.record）\n'
        '   ├─ 仍有疑问 ──→ 开启 question 流量台账逐条答疑，直至学生确认消除阻塞\n'
        '   └─ 已清楚   ──→ 【门 ③ 下一块一次性授权】经学生点头后才为下一块签发新 ticket\n'
        '◉ 单步扎实过门，彻底杜绝 AI 连讲几千字走飞\n'
        '```\n\n'
        '## 图 4：开课错题抽查与独立习题分级提示闸门（`retest` + `practice-hint`）\n\n'
        '```text\n'
        '● 独立解题或开课错题抽查（复利线索自动切为 pointers_only 防剧透模式）\n'
        '◇ 学生卡壳请求帮助？\n'
        '├─ 未请求 ──→ 独立提交原答（attempt.submit，标记 autonomous + not_seen 干净证据）\n'
        '└─ 主动请求提示（提示闸门由学生掌控；一般概念提问只讲概念本身，不自动桥接当前题）\n'
        '   ▼ 按三级分级提示逐级单独授权：方向提示 → 指定资料 → 完整解答（严禁擅自升级）\n'
        '   ▼ 如实登记本次帮助等级（assisted 证据不冒充独立清债）\n'
        '▼ 对照冻结习题判据批改（review.record；多小问支持 criterion.subparts 拆步给分；变式复测强检合法题号与原题干防重）\n'
        '├─ 失分 / 概念性错误 ──→ 登记或重激活错题（mistake.record，定位自身归因层）\n'
        '└─ 独立复测连续 3 次正确 ──→ 错题转入 maintenance 维护期（若超过 6 轮未过则标 aged 重点提示）\n'
        '◉ 掌握度由干净独立证据说话\n'
        '```\n\n'
        '## 图 5：过程管理三类对象与四线门控有向图（`gate_index` + `R-GATE`）\n\n'
        '> **三类过程对象**：**门（Gate，卡住不可跳过的检查点）** · **流程（Flow，带返工回路的步骤链）** · **有向图（Graph，门与流程的全局拓扑）**——索引只存指针，正文单点维护防漂移。\n\n'
        '```text\n'
        '● 全局过程治理有向图\n'
        '├─ 【A 线 · 教学门】 ①理解门（管质量）→ ②感受疑问门（管未尽之言）→ ③一次性推进授权门（管节奏控制权）\n'
        '│                    + ④习题提示闸门（学生开关）+ ⑤门留痕（GT- 账本可查）\n'
        '├─ 【B 线 · 施工门】 冻结契约 → 独占写面隔离 → 非作者独立复审（G2）\n'
        '├─ 【C 线 · 机器门】 Doctor 确定性硬检查 + R-GATE 规则准入门：\n'
        '│   ├─ Q0 失败可见性拒收线：无失败可观测差异与负例测试的品性口号一律拒收（「假保障比无保障更毒」）\n'
        '│   └─ 两振出局（Two-Strikes-Out）：问题首次登记后同根因复发满两次 → doctor 报待落实机器防线，须凭真实检查/工具与负例证据结案\n'
        '├─ 【D 线 · 跨边界门】 公开发行四道零隐私防线（P1～P4）+ 云交换 CH 不变量 + 跨仓 T1 引用合同门\n'
        '└─ 【横切 ⑥ 取证纪律 & 危险格警示】\n'
        '    └─ 「学生精熟 × 模型数据薄」负相关危险格：学生越熟回答越短，模型可见数据越薄——严禁脑补未测边界已会！\n'
        '◉ 口号不入库，复发必落锁\n'
        '```\n\n'
        '## 图 6：多复利回路与思维方法四态接替（`pattern_retire_loop` + `method_distillation`）\n\n'
        '```text\n'
        '● 课堂 / 习题 / 阅读 / 实践产生每轮真实流量\n'
        '◇ 恢复力（纠偏机制）落在何处？\n'
        '├─ 纠错衰减型（平衡回路 · 六要素：对象/时机/禁外因归因/唯一消费方/退出/再入）\n'
        '│   └─ 课程错题库 & 事前纪律 EG ──→ 复测清债后退出活跃池，维护期复发再入\n'
        '├─ 积累增强型（校准回路 · 五要素：流量/唯一存量/人机分工/有界压缩/校准信号）\n'
        '│   └─ 60_复利 思维方法九步提炼（范式：「快速压缩，但延迟承诺」）\n'
        '│      candidate（初提）→ reinforced（变式 method_use 命中）→ automatic（间隔无提示内化）→ superseded（新法接替）\n'
        '│      * 永不退出，靠 method_feedback 正反信号持续校准，防止存量「自信地错下去」\n'
        '└─ 回路部件：流量台账（恢复力在外部回路）\n'
        '    ├─ 课堂 question 疑问单 ──→ 答疑消除阻塞并结算进理解确认或 60_复利\n'
        '    └─ 90_治理记录 problemlog ─→ 根因修复并结算进代码/Doctor/现役规则\n'
        '◉ 错题越学越少，方法越炼越精\n'
        '```\n\n'
        '## 图 7：停课按需局部刷新、三链分储与三宿主被动 Token 采集（`save-close`）\n\n'
        '```text\n'
        '● 学生决定下课或切换任务（session.close）\n'
        '▼ 先把本节停点游标、未闭疑问与时间质量稳妥写入 transactions.jsonl\n'
        '├─ 课后可按需运行 host-usage 只读预览 Codex / Antigravity / Claude Code 日志归因（加 --apply 幂等写入 telemetry.jsonl）\n'
        '▼ 随后触发 refresh_on_session_close 局部刷新（先比对 .notebook-manifest.json 指纹防覆盖手改）：\n'
        '├─ 刷新 README.md（学习空间首页）\n'
        '├─ 刷新 memory.md（全局当前记忆与停点表）\n'
        '└─ 若关联具体课程，一并刷新 40_课程/README.md 与 40_课程/<当前课>/README.md\n'
        '◉ 停点已稳妥落盘；局部阅读页同步刷新（若遇手改则在 readable_pages 提示 VIEW_CONFLICT 保护原稿）\n'
        '```\n\n'
    ),
    'en': (
        '## Diagram Legend (Inherited from Fable `t2ag_flow.md`)\n\n'
        '- `●` Entry point · `▼` Deterministic action · `◇` Gate / branch decision · `├─ / └─` Branch path · `◉` Committed state / exit\n\n'
        '---\n\n'
        '## Diagram 1: First-Run Onboarding & Study Plan Confirmation (`builtin/first-plan`)\n\n'
        '```text\n'
        '● First launch (no confirmed plan yet, or learner requests a fresh plan)\n'
        '▼ Record learner-supplied goals & weekly conditions (planning.conditions.record; unknowns stay blank)\n'
        '▼ Propose and display full editable plan with explicit assumptions (planning.propose + planning.present)\n'
        '◇ Learner decision?\n'
        '├─ Requests edits ──→ update & re-present current plan (planning.revise → re-enter gate; old consent never carries over)\n'
        '├─ Rejects plan   ──→ log rejection (planning.reject) and remain in planning mode\n'
        '└─ Confirms plan  ──→ lock proposal hash (planning.confirm) → ask Mastery retest policy (retest.policy.set)\n'
        '◉ Plan committed; courses stand ready under 40_courses/\n'
        '```\n\n'
        '## Diagram 2: Cold/Warm Recovery & Dual-Source OCR + Whole-Page PNG Check (`resume-source` + `source-ocr`)\n\n'
        '```text\n'
        '● Enter or resume a target course (views.resume builds compact recovery packet)\n'
        '▼ Pin non-droppable teaching_floor (taboos · persona · exact stop · delivery mode · retest switch)\n'
        '◇ Same session with verified current Scope (same_session & scope_is_current)?\n'
        '├─ Yes (warm continuation) ──→ continue directly on the active block\n'
        '└─ No  (cold session start; scans and tickets never carry across sessions)\n'
        '   ▼ Inspect active Scope page heads via source_plan\n'
        '   ◇ Page marked layout_critical (formulas, diagrams, tables)?\n'
        '   ├─ Yes ──→ require rendered whole-page PNG (whole_page_image) + verified text dual check\n'
        '   └─ No  ──→ check SHA-256 anchored verified_text\n'
        '   ▼ Commit current-session scan receipt (scan.record)\n'
        '◉ Source gate cleared; proceed to due mistake spot-check or block preparation\n'
        '```\n\n'
        '## Diagram 3: Dual Classroom Modes, Three Gates & "Let Me Think" Silent Branch (`feedback-save`)\n\n'
        '```text\n'
        '● Prepare block (block.create + frozen criterion.create) & issue one-shot ticket (ticket.issue)\n'
        '◇ Classroom delivery mode?\n'
        '├─ handout_guided ──→ write complete handout file + send 3-line pointer card (clickable line link / one-line signpost / single check question)\n'
        '└─ stepwise_qa    ──→ present one concise block and check question directly in chat (block.present)\n'
        '▼ Wait for learner response\n'
        '◇ Learner says "Let me think / hold on"?\n'
        '├─ Yes (silent thinking branch) ──→ acknowledge briefly and wait in silence; zero hints, zero rushing, zero state mutation\n'
        '└─ No  (substantive learner answer)\n'
        '   ▼ [Gate ① Comprehension] Grade original wording against frozen rubric (comprehension.assess)\n'
        '   ▼ [Gate ② Feeling & Doubts] Record intuitive feeling and lingering doubts (feeling.record)\n'
        '   ├─ Still has questions ──→ open question flow ledger and resolve before advancing\n'
        '   └─ Clear               ──→ [Gate ③ Next-Block Authorization] issue next ticket only after learner nod\n'
        '◉ Single-block progression with zero runaway lecturing\n'
        '```\n\n'
        '## Diagram 4: Mistake Spot-Checks & Tiered Exercise Hint Gate (`retest` + `practice-hint`)\n\n'
        '```text\n'
        '● Independent exercise or class-start mistake retest (compounding cues switch to pointers_only)\n'
        '◇ Learner requests a hint?\n'
        '├─ No  ──→ submit unassisted attempt (attempt.submit with autonomous + not_seen clean evidence)\n'
        '└─ Yes (student-controlled hint gate; general concept questions never bridge the active problem)\n'
        '   ▼ Authorize one tier at a time per problem: directional hint → named reference → full solution (never escalate unasked)\n'
        '   ▼ Record assistance level honestly (assisted solves never count as independent mistake clearance)\n'
        '▼ Grade against frozen exercise rubric (review.record; supports criterion.subparts; retests guard valid IDs & duplicate probes)\n'
        '├─ Miss / conceptual slip ──→ record or re-activate mistake (mistake.record with controllable attribution)\n'
        '└─ 3 consecutive clean independent passes ──→ transition mistake to maintenance (6 unpassed rounds → aged)\n'
        '◉ Mastery grounded strictly in unassisted evidence\n'
        '```\n\n'
        '## Diagram 5: Process Governance Objects & Four-Line Gate Graph (`gate_index` + `R-GATE`)\n\n'
        '> **Three Process Object Classes**: **Gates** (non-skippable checkpoints) · **Flows** (step chains with `on_failure` rewinds) · **Directed Graph** (global topology)—linked by pointers without duplicating canonical prose.\n\n'
        '```text\n'
        '● Global Process Governance Graph\n'
        '├─ [Line A · Teaching Gates] ① Comprehension (quality) → ② Feeling/question (unsaid doubts) → ③ One-shot next-block ticket (pacing control)\n'
        '│                            + ④ Student-toggleable hint gate + ⑤ Gate ledger trace\n'
        '├─ [Line B · Maintenance Gates] Frozen contract → exclusive write surface → independent non-author review\n'
        '├─ [Line C · Machine Gates] Deterministic Doctor checks + R-GATE rule admission:\n'
        '│   ├─ Q0 Failure-Visibility Rejection Line: reject unobservable virtue slogans lacking negative_test_ref ("false assurance is more toxic than no assurance")\n'
        '│   └─ Two-Strikes-Out: once the same root cause recurs twice after the original issue, doctor flags due machine enforcement; close with a real check/tool & negative test\n'
        '├─ [Line D · Cross-Boundary Gates] Four-gate zero-PII release check + cloud CH invariants + cross-repo T1 contracts\n'
        '└─ [Cross-Cutting ⑥ Evidence Discipline & Danger Cell]\n'
        '    └─ "Learner Mastery × Thin Model Data" negative-correlation danger cell: fluent learners write terser replies, leaving thinner context—never infer untested edge conditions!\n'
        '◉ Verifiable gates over unobservable slogans\n'
        '```\n\n'
        '## Diagram 6: Multi-Compounding Loops & Four-State Method Takeover (`pattern_retire_loop` + `method_distillation`)\n\n'
        '```text\n'
        '● Per-session study flows across courses, exercises, reading, and engagements\n'
        '◇ Where does the restoring force live?\n'
        '├─ Error-Correcting Decay (Balancing Loop · 6 elements: target / timing / no-external-blame attribution / sole consumer / exit / re-entry)\n'
        '│   └─ Course mistake bank & pre-committed EG discipline ──→ exits active pool once debt clears; re-enters on relapse\n'
        '├─ Accumulating Reinforcement (Calibrating Loop · 5 elements: flow / sole stock / human-AI split / bounded compression / calibration signal)\n'
        '│   └─ 60_methods 9-step distillation (paradigm: "Compress fast, commit late")\n'
        '│      candidate → reinforced (variant method_use hit) → automatic (spaced unprompted use) → superseded (replaced by sharper method)\n'
        '│      * Never exits; calibrated via method_feedback so stock never "goes on being confidently wrong"\n'
        '└─ Loop Component: Flow Ledger (restoring force lives in downstream loop)\n'
        '    ├─ Classroom question bank ──→ settles into comprehension clarity or 60_methods\n'
        '    └─ 90_governance problemlog ─→ settles into verified fixes, Doctor checks, or active rules\n'
        '◉ Mistakes decay toward zero while methods compound in precision\n'
        '```\n\n'
        '## Diagram 7: Session-Close Partial Refresh, Three-Stream Ledger & Passive Tri-Host Telemetry (`save-close`)\n\n'
        '```text\n'
        '● Learner closes session or switches tasks (session.close)\n'
        '▼ Commit exact cursor stop, open questions & time quality to transactions.jsonl first\n'
        '├─ After class, optionally run host-usage to preview Codex / Antigravity / Claude Code log attribution (--apply appends to telemetry.jsonl)\n'
        '▼ Run refresh_on_session_close partial refresh (checking .notebook-manifest.json hashes to protect hand edits):\n'
        '├─ Refresh README.md (instance home)\n'
        '├─ Refresh memory.md (global current memory & stop table)\n'
        '└─ When the course is known, also refresh 40_courses/README.md and 40_courses/<active>/README.md\n'
        '◉ Session stop safely committed; key pages refreshed in place (or preserved with VIEW_CONFLICT in readable_pages if hand-edited)\n'
        '```\n\n'
    ),
}


def guide_intro(domain_key):
    """Return the localized blockquote Three-Question Intro for any directory or entity README."""
    entry = _GUIDES.get(domain_key)
    if not entry:
        return ''
    lang = 'en' if language() == 'en' else 'zh'
    return _format_intro_tuple(entry['intro'][lang], lang)


def guide_body(domain_key):
    """Return the localized white-box mechanism, rules, and character diagram section."""
    entry = _GUIDES.get(domain_key)
    if not entry:
        return ''
    lang = 'en' if language() == 'en' else 'zh'
    return entry['body'].get(lang, '')


def domain_guide(domain_key):
    """Return the combined Three-Question Intro blockquote and white-box mechanism guide."""
    return guide_intro(domain_key) + guide_body(domain_key)


def dynamic_directory_intro(dir_title):
    """Fallback Three-Question Intro blockquote so even synthetic custom folders never emit stub prose."""
    lang = 'en' if language() == 'en' else 'zh'
    if lang == 'en':
        return _format_intro_tuple((
            f'Derived reading pages and child entries grouped under `{dir_title}`.',
            'Derived read-only from the instance ledger under `_store/`; read directly by learners and teachers.',
            f'When browsing saved records organized under `{dir_title}`.',
        ), 'en')
    return _format_intro_tuple((
        f'归属 `{dir_title}` 分组下的派生阅读页与子目录索引。',
        '由 `_store/` 实例账本只读派生生成；供学生与教师直接打开查阅。',
        f'需要按目录浏览 `{dir_title}` 下已保存的具体记录页时。',
    ), 'zh')


def flow_atlas_body():
    """Return the localized 7-diagram panoramic flow atlas body."""
    return _FLOW_ATLAS['en'] if language() == 'en' else _FLOW_ATLAS['zh']


class LocalizedMap(Mapping):
    def __init__(self, values, *, paths=False, levels=False):
        self.values, self.paths, self.levels = values, paths, levels
    def __iter__(self):
        return iter(self.values)
    def __len__(self):
        return len(self.values)
    def __getitem__(self, key):
        value = self.values[key]
        if self.levels:
            return path(value[0]), translate(value[1])
        return path(value) if self.paths else translate(value)


COPY = {
    '课堂记录': 'Classroom records',
    '档案与偏好': 'Profile and preferences', '教师模板': 'Teacher templates',
    '个性化教学': 'Teaching overlays', '执行绑定': 'Execution bindings',
    '全局': 'Global', '待明确范围': 'Scope unresolved',
    '内建流程': 'Built-in workflows', '现役规则': 'Active rules', '旧版参考': 'Legacy references',
    '想法': 'Thoughts', '反思': 'Reflections', '方法': 'Methods', '关键推理': 'Keystones', '实际使用': 'Actual use', '使用反馈': 'Application feedback',
    '问题': 'Issues', '演进': 'Evolution', '架构决策': 'Architectural decisions', '建议': 'Suggestions',
    '外部引用合同': 'External reference contracts', '实际消费证据': 'Actual consumption evidence',
    '阅读上下文': 'Reading context', '阅读回执': 'Reading receipts', '独立课堂交换基线': 'Independent classroom exchange baseline',
    '课程与计划': 'Courses and plans', '课堂与读源': 'Classroom and source reading',
    '练习与收尾': 'Practice and closing', '方法与复利': 'Methods and compounding',
    '阅读与实践': 'Reading and practice', '维护与治理': 'Maintenance and governance', '项目验证': 'Project verification',
    '00_元治理': '00_Meta governance', '10_核心流程': '10_Core workflows', '20_常规流程': '20_Ordinary workflows',
    '未分级': 'Unclassified', '未归类': 'Uncategorized', '未标日期': 'Undated',
    '管理规则、技能和记录的生命周期。': 'Manage the lifecycle of rules, skills and records.',
    '长期保留的关键流程，修改和归档有保护要求。': 'Long-lived essential workflows with protected updates and archival.',
    '具体可复用流程，按真实使用和反馈维护。': 'Reusable workflows maintained through actual use and feedback.',
    '未声明或无法确定级别的条目；不是第四个保护级别。': 'Entries with no declared or determinable level; this is not a fourth protection level.',
    '技术记录与完整字段': 'Technical record and complete fields',
    '状态': 'Status', '真实停点': 'Saved position', '等待': 'Waiting for', '下一动作': 'Next action',
    '课程': 'Course', '阅读活动': 'Reading activity', '实践': 'Engagement', '活动': 'Activity',
    '治理归属': 'Governance owner', '治理来源': 'Governance source', '关联课程': 'Related courses',
    '课程组': 'Course group', '适用范围': 'Scope', '实际影响': 'Actual effect', '学生原话': 'Student wording',
    '教师观察': 'Teacher observation', '已保存正文': 'Saved body', '已保存内容': 'Saved content',
    '意图': 'Intent', '记录': 'Record', '判断结果': 'Verdict', '判断依据': 'Rationale', '拥有者': 'Owner', '消费者': 'Consumer',
    '触发条件': 'Trigger', '步骤': 'Steps', '可检验预测': 'Testable prediction', '下一校准': 'Next calibration',
    '反馈': 'Feedback', '对端系统': 'Peer system', '引用': 'Reference', '使用边界': 'Usage boundary',
    '合同': 'Contract', '是否实际访问': 'Actually accessed', '传输状态': 'Transport status',
    '根因记录': 'Root cause record', '决策类别': 'Decision class',
    '以下原正文未单独标记为完整讲解；已保存备注需按其原归属另读。': 'The original body below was not explicitly marked as a complete explanation; read saved notes under their original records.',
    '补充解释': 'Supplementary explanation', '补充解释来源': 'Supplement provenance', '正文与教材来源': 'Body and source provenance',
    '> 派生阅读页 / Derived view · 以实例事务记录为准；重新生成不改变学习事实。': '> Derived view · The instance journal is authoritative; regenerating this page does not change learning facts.',
    '按已登记范围浏览；每条原文只有一张对象阅读页，发现或阅读不构成实际使用。': 'Browse by recorded scope. Each saved text has one object page; discovering or reading it does not record actual use.',
    '暂无已保存记录。': 'No saved records yet.', '暂无已登记内容。': 'No registered content yet.', '暂无。': 'None yet.',
    '图片：': 'Image: ', '（旧路径：`': ' (legacy path: `',
    '习题、原答与批改': 'Exercises, original answers and reviews',
    '阅读以下记录不构成新提交、重新评分或完成确认。': 'Reading these records does not submit an answer, rescore work or confirm completion.',
    '实际引用的冻结判据': 'Frozen criteria actually referenced', '判据：`': 'Criterion: `',
    '未登记冻结判据；不补造历史评分依据。': 'No frozen criterion was recorded; no historical scoring basis is inferred.',
    '题目原序': 'Original problem order', '原序核验状态：': 'Source order verification: ',
    '来源题目': 'Source problems', '明确加练': 'Explicit supplemental practice',
    '未列入上述顺序的保留题目': 'Retained problems outside the listed orders',
    '题目来源与完整记录': 'Problem source and complete record', '教师教学安排': 'Teacher sequence',
    '尚未登记。': 'Not recorded yet.', '安排及修改理由': 'Sequence and update rationale', '完整习题配置': 'Complete exercise configuration',
    '学生原答 ·': 'Original student answer ·', '未登记题号': 'Problem ID not recorded',
    '原始答题附件引用': 'Original answer attachment references', '学生原答归属': 'Original answer attribution',
    '提交时的帮助与提示状态': 'Assistance and hint state at submission', '完整提交记录': 'Complete submission record',
    '教师批改 ·': 'Teacher review ·', '此判断已有后续更正；原记录继续保留。': 'A later correction supersedes this judgment; the original remains preserved.',
    '更正原判断：`': 'Corrects judgment: `', '更正理由：': 'Correction reason: ', '未登记': 'Not recorded',
    '· 分数：': '· Score: ', '该题判断与证据类型': 'Problem judgment and evidence type',
    '教师判断归属': 'Teacher judgment attribution', '完整批改记录': 'Complete review record',
    '判据、分值与来源': 'Criterion, scores and provenance',
    '该引用当前不可读取；不改用后来的判据。': 'This reference is currently unavailable; a later criterion is not substituted.',
    '我的档案与学习偏好': 'My profile and learning preferences',
    '这是当前已保存的个人设置；缺项不补猜。': 'These are the saved personal settings; missing values are not inferred.',
    '保留的档案正文': 'Preserved profile body', '已保存偏好': 'Saved preferences',
    '教师与教学偏好 ·': 'Teacher and teaching preferences ·', '保存的教学约定': 'Saved teaching agreement',
    '这是已保存对象的阅读页；范围和实际使用以事务记录为准。': 'This page displays a saved object; the journal determines its scope and actual use.',
    '这是已有治理对象的阅读页，阅读不产生关闭、采纳或发布授权。': 'This page displays an existing governance record. Reading it grants no authority to close, adopt or publish.',
    '**旧闭合主张待核**：原记录可能仍含未决子项；不等于当前已证实解决，不阻断普通学习。': '**Historical closure claim awaiting review**: unresolved items may remain. Resolution has not been verified, and ordinary learning is not blocked.',
    '完整已保存内容': 'Complete saved content', '当前记忆': 'Current memory', '治理记录目录': 'Governance directory',
    '想法与原话': 'Thoughts and original wording', 'T2AG · 当前记忆': 'T2AG · Current memory',
    '学习以实际停点、来源和学生选择为依据。课程、阅读、实践、技能与复利各有入口。': 'Learning follows the saved position, sources and student choices. Courses, reading, engagements, skills and methods each have an entry point.',
    '| 课程 | 状态 | 真实停点 | 等待 |': '| Course | Status | Saved position | Waiting for |',
    '迁入停点较长，请打开本课查看完整记录': 'Open this course to read its full imported position',
    '阅读、实践与组合': 'Reading, engagements and groups', '复利与技能': 'Methods and skills',
    '原答/想法 → 反思/方法 → 下一次实际使用 → 新证据校准。系统故障 → 规则 → 消费者使用 → 复发或改进。': 'Original answers/thoughts → reflections/methods → actual use → calibration with new evidence. System failures → rules → consumer use → recurrence or improvement.',
    '· 反思': '· Reflections', '· 方法': '· Methods', '· 关键推理': '· Keystones', '· 实际使用': '· Actual uses',
    '。自定义现役规则': '. Custom active rules', '；旧参考契约': '; legacy reference contracts',
    '。参考数量不代表现役技能数量。': '. Reference counts do not represent active skill counts.',
    '技能与规则': 'Skills and rules', '方法与校准': 'Methods and calibration', '跨项目接口': 'Cross-project interfaces',
    '当前维护事项': 'Current maintenance work',
    '未完成事项由已有对象派生；列出不构成执行或发布授权。': 'Open work is derived from existing objects; listing it grants no execution or publication authority.',
    '演进讨论': 'Evolution discussions', '（摘要，打开记录查看全文）': ' (summary; open the record for the full text)',
    '暂无已登记的未完成维护事项。': 'No registered open maintenance work.', '旧问题记录待核 ·': 'Historical issue records awaiting review ·',
    '这些是保留的旧闭合主张，可能仍含未决子项；未视作当前授权或已证实解决，也不阻断普通学习。': 'These retained closure claims may contain unresolved items. They provide neither current authorization nor verified resolution and do not block ordinary learning.',
    '可用入口：`read course <id>`、`read reading <id>`、`read engagement <id>`、`read methods`、`read skills`、`read curricula`、`read interfaces`、`read history`。': 'Commands: `read course <id>`, `read reading <id>`, `read engagement <id>`, `read methods`, `read skills`, `read curricula`, `read interfaces`, `read history`.',
    '技能与程序性记忆': 'Skills and procedural memory',
    '内建流程指导实际操作；现役规则由治理动作登记；旧版参考保留来源，**不会自动激活为规则**。': 'Built-in workflows guide action; governance actions register active rules. Legacy references preserve provenance and **do not automatically become active rules**.',
    '先按元治理、核心、常规分级，再按任务主题浏览；来源与生效状态分别标明。旧版等级只描述原文，不使参考条目生效。现役规则数量只统计自定义规则，不等于产品协议和内建约束的数量。': 'Browse by meta, core and ordinary protection level, then by task topic. Provenance and active status are shown separately. Legacy levels describe retained text without activating it. Active rule counts include custom rules only, not product protocols or built-in constraints.',
    '问题、演进、架构决策与建议': 'Issues, evolution, architectural decisions and suggestions',
    '分级：': 'Level: ', '· 来源：': '· Category: ', '· 状态：`': '· Status: `', '分级依据：': 'Level basis: ',
    '仅供历史参考，不是现役规则；本页阅读不会激活它。': 'Historical reference only; reading this page does not activate it as a rule.',
    '已登记的现役规则；发现或阅读不等于实际使用。': 'Registered active rule; discovering or reading it does not record actual use.',
    '入口：': 'Commands: ', '完成：': 'Done: ', '停止：': 'Stop: ', '检查：': 'Checks: ', '返工位置：': 'On failure:',
    '复利：方法与实际使用': 'Compounding: methods and actual use',
    '原答/想法 → 反思或方法 → 实际使用 → 新证据校准。列出或阅读不是使用记录。': 'Original answers/thoughts → reflection or method → actual use → calibration with new evidence. Listing or reading does not record use.',
    '尚无实际使用记录。': 'No actual use recorded yet.', '参考培养方案': 'Reference curricula',
    '参考方案不自动建课或改变计划；培养方案、课程组与课程不是父子进度链。': 'Reference curricula do not create courses or change plans automatically. Curricula, groups and courses do not form a parent-child progress hierarchy.',
    '各系统保有自己的事实和写入权；候选、消费、回执各不相同。手机默认连接同一实例；独立云交换只在明确启用时使用。合同存在不等于对端已经连通。': 'Each system owns its facts and write authority. Candidates, consumption and receipts are distinct. Phones connect to the same instance by default; independent cloud exchange requires explicit activation. A contract does not prove connectivity.',
    '对象直达': 'Direct object links',
    '出现实际多个对端或合同后，按明确合同归属扩展入口；不从名称猜对端，也不先建立空容器。': 'When multiple peers or contracts exist, extend navigation using their recorded ownership. Do not infer peers from names or create empty containers in advance.',
    '学生插图资料': 'Student illustrations',
    '图形是文档所属的教学替代品。双源为 TeX/TikZ 与 HTML/SVG，不生成 PDF，也不作为教师当前会话扫描。': 'Illustrations are teaching aids owned by their documents. Their sources are TeX/TikZ and HTML/SVG; they do not generate PDFs or count as the teacher\'s current-session source scan.',
    '`；导出打开：`illustration-export': '`; export and open: `illustration-export',
    '历史与原件': 'History and originals', '课堂记录：': 'Classroom record: ', '返回课程': 'Return to course',
    '以下为实际保存的课堂记录；阅读历史不构成当前读源或继续教学的许可。': 'These are saved classroom records. Reading history does not establish current source readiness or permission to continue teaching.',
    '教材位置与教学安排': 'Source position and teaching arrangement', '未登记编号': 'ID not recorded',
    '原答归属与证据': 'Answer attribution and evidence', '教师判断 ·': 'Teacher judgment ·',
    '教师更正 ·': 'Teacher correction ·', '学生提出': 'raised by the learner', '老师主动': "on the teacher's own reading",
    '原判：': 'was: ', '后来的原答取代了这一条，不作本门判定。': 'A later answer at this gate replaced this one; it decides nothing.',
    '未登记对应原答编号': 'Corresponding answer ID not recorded', '保留的完整判断记录': 'Complete preserved judgment',
    '感受与疑问反馈': 'Feelings and questions', '仍有疑问': 'Still has questions', '已清楚': 'Clear', '反馈归属': 'Feedback attribution',
    '已保存备注': 'Saved notes', '问题及其当前记录': 'Questions and their current records', '教师答复：': 'Teacher reply:',
    '历史教学正文：': 'Historical teaching body: ',
    '这是迁入的实际教学记录，不能替代当前会话读源，也不补造掌握或许可。': 'This imported teaching record cannot replace current-session source reading or establish mastery or permission.',
    '历史原件：': 'Historical original: ',
    '以下是历史原件，不代表当前进度、许可或重新认证的教材。旧相对链接仅显示原路径；原件字节保持不变。': 'This historical original does not establish current progress, permission or reverified source material. Legacy relative links display their original paths; original bytes remain unchanged.',
    '教材页 · PDF': 'Source page · PDF', '/ 书内': '/ printed label', '未知': 'Unknown',
    '历史页版本 / stale source page：不能作为当前 Scope 读源；当前页为 `': 'Stale source page: this cannot satisfy current Scope reading; the current page is `',
    '此页需要完整页图；文字不能单独证明当前会话读源。': 'This page requires a complete page image; text alone cannot establish current-session source reading.',
    '` · 当前状态: `': '` · Current status: `', '当前停点': 'Current position', '当前没有前台活动。': 'There is no foreground activity.',
    '已保存的课堂备注（按记录保留，含历史状态）': 'Saved classroom notes (preserved with historical states)',
    '课程学习契约': 'Course learning contract',
    '以下是已确认的开课计划；当前进度与后续变更以相应记录为准。': 'This is the accepted opening plan; current progress and later changes belong to their respective records.',
    '尚无可读取的已确认契约。': 'No readable accepted contract yet.', '关联阅读与实践': 'Related reading and engagements',
    '这些关系不转移课程进度或实践事实的拥有权。': 'These relationships do not transfer ownership of course progress or engagement facts.',
    '· 升级关联存在冲突，需核对原记录': '· Conflicting course-upgrade references; inspect the original records',
    '已讲正文': 'Saved teaching bodies', '保留的历史正文 ·': 'Preserved historical body ·',
    '，直接读取：`read teaching-log': '; read directly: `read teaching-log', '课程问题': 'Course questions',
    '反思、方法与关键推理': 'Reflections, methods and keystones',
    '<new-directory>`（TeX＋HTML，不算当前读源）。': '<new-directory>` (TeX + HTML; does not count as current source reading).',
    '**升级关联冲突**：保留两个声称的课程，未选定一个作为真相。': '**Conflicting upgrade references**: both claimed courses are retained; neither is selected as authoritative.',
    '冲突原值': 'Original conflicting values', '**升级目标**：': '**Upgrade target**: ',
    '关联课程（各课独立保存进度）：': 'Related courses (each owns its progress): ', '（当前未登记）': ' (not currently registered)',
    '课程组管理组合与时间安排，课程自己拥有学习进度；组外 ongoing 课程可以存在。': 'Course groups manage composition and time budgets; each course owns its progress. Ongoing courses may exist outside groups.',
    '当前与待生效约定': 'Current and pending agreements', '绑定描述执行关系，不拥有课程正文或进度。': 'Bindings describe execution relationships; they do not own course content or progress.',
    '持久原文与边界': 'Preserved wording and boundaries', '已保存记录': 'Saved records',
    '按记录自身明确日期分月；没有日期的内容保留在未标日期，不用导入时间推断。': 'Records are grouped by their explicit dates. Undated records remain undated; import time is not used to infer a date.',
    '条记录': 'records', '生词与词根': 'Vocabulary and roots', '生词': 'Words', '· 已安放': '· Settled', '· 词根': '· Roots', '· 词根课': '· Root lessons',
    '搜索、词根家族与卡片：`vocabulary summary': 'Search, root families and cards: `vocabulary summary',
    '--query <word-or-root>`。完整可读页面：`vocabulary page': '--query <word-or-root>`. Full reading page: `vocabulary page',
    '历史课堂原件 ·': 'Historical classroom original ·',
    '**补存历史快照**：保留迁入后旧侧的原件版本；不覆盖原登记、当前课程或停点。': '**Supplemental historical snapshot**: retains an original version from the legacy side after import; it does not replace the original registration, current course or position.',
    '这是保留的历史证据；浏览不产生当前讲授、掌握或授权。': 'This is preserved historical evidence. Browsing it does not establish current teaching, mastery or authority.',
    '- 旧路径：`': '- Legacy path: `', '- 来源快照：`': '- Source snapshot: `', '- 来源命名空间：`': '- Source namespace: `',
    '- 原件字节：': '- Original bytes: ', '· SHA-256：`': '· SHA-256: `',
    '保留原件（查看或另存，不自动执行）': 'Preserved original (view or save; never executed automatically)',
    '本课历史目录': 'Course history directory', '当前课程': 'Current course',
    '此项是图片、二进制附件或无法按 UTF-8 展示的文本。使用上方原件入口查看或另存；本页不执行、编译或推测其内容。': 'This item is an image, binary attachment or text that cannot be displayed as UTF-8. Use the original link above to view or save it; this page does not execute, compile or infer its content.',
    '需要带原扩展名的文件时，在运行时显式导出到一个新的文件路径：': 'To preserve the original extension, explicitly export from the runtime to a new file path:',
    '完整保留正文': 'Complete preserved body', '完整保留文本（不执行）': 'Complete preserved text (not executed)',
    '课堂与讲授': 'Lessons and teaching', '历史考核': 'Historical assessments', '课堂插图源': 'Classroom illustration sources',
    '历史课堂 ·': 'Classroom history ·', '这里保留': 'This directory retains',
    '条历史原件登记，按原路径分类。相同旧路径可以有多个快照；补存不覆盖原登记或当前进度。': 'historical original registrations, grouped by original path. A legacy path may have multiple snapshots; supplemental preservation does not overwrite original registrations or current progress.',
    '当前课程与停点': 'Current course and position', '全部来源身份与快照': 'All source identities and snapshots',
    '课程记录与历史': 'Course records and history', '| 原相对路径 | 快照 | 阅读入口 |': '| Original relative path | Snapshot | Reading link |',
    '**补存历史快照**': '**Supplemental historical snapshot**', '原导入快照': 'Original imported snapshot',
    '相同全文：复用教学正文（已逐字核对）': 'Identical text: reuse teaching body (verified character by character)', '查看完整原件': 'View complete original',
    '全部技能与规则': 'All skills and rules', '历史参考仅沿用旧文分级，不激活为现役规则。': 'Historical references retain their original levels without becoming active rules.',
    '返回分级目录': 'Return to protection levels', '返回活动': 'Return to activity', '历史课堂': 'Classroom history',
    '完整历史课堂、习题与原答': 'Complete classroom history, exercises and original answers', '学生插图': 'Student illustrations',
    '旧版工作记忆全文（含人工决策与问题，未自动转为当前规则）': 'Complete legacy working memory (including human decisions and issues; not automatically converted into current rules)',
    '旧版工作记忆全文': 'Complete legacy working memory', '学生': 'Student', '教师': 'Teachers', '学习计划': 'Learning plans',
    '复利': 'Compounding methods', '资料': 'Resources', '旧版迁移档案': 'Legacy migration archive', '活动记录 AR': 'Activity records (AR)',
    '阅读': 'Reading', '持续实践 EG': 'Engagements (EG)', '治理记录': 'Governance records',
    '档案、偏好、轻量活动记录 AR 与持续实践 EG；阅读是 AR 的一种类型，AR/EG 不拥有课程进度。': 'Profile, preferences, lightweight activity records (AR) and engagements (EG). Reading is an AR type; AR/EG do not own course progress.',
    '稳定教师模板与个人教学适配分别保存。': 'Stable teacher templates and personal teaching overlays are stored separately.',
    '参考培养方案、课程组合、时间安排与执行绑定；不接管课程进度。': 'Reference curricula, course groups, schedules and execution bindings; these do not own course progress.',
    '每课独立保存契约、当前停点、教学正文与学习证据。': 'Each course independently retains its contract, position, teaching bodies and learning evidence.',
    '元治理、核心、常规分层；来源和生效状态分别标明。': 'Meta, core and ordinary levels; provenance and active status are shown separately.',
    '想法和证据形成方法，实际使用后继续校准；每个对象一页，按明确课程、阅读或全局范围归属。': 'Thoughts and evidence inform methods, which are calibrated through actual use. Each object has one page under its recorded course, reading or global scope.',
    '具名教材、资源与学生插图；原件仍在内部存储。': 'Named sources, resources and student illustrations; originals remain in internal storage.',
    '引用、候选、消费与回执；各系统保有自己的事实和写入权。': 'References, candidates, consumption and receipts; each system retains its facts and write authority.',
    '迁移原件与旧路径对应；不是日常课堂历史或完整备份。': 'Imported originals and legacy path mappings; this is neither everyday classroom history nor a complete backup.',
    '低治理、可暂停的活动记录；本版启用阅读子类，其他类型尚未开放。': 'Lightweight, pausable activity records. This version supports the reading subtype; other types are not yet available.',
    '围绕稳定阅读意图记录，可跨多份材料；不自动升级课程。': 'Records organized around a stable reading intent, potentially spanning several materials; they do not automatically become courses.',
    '围绕真实实践及其规则、行动、证据和复盘组织；也可以包含阅读行为。': 'Organized around real practice, its rules, actions, evidence and reviews; engagements may include reading.',
    '实际问题、演进、架构决策与建议；这些记录不是技能正文。': 'Actual issues, evolution, architectural decisions and suggestions; these records are not skill instructions.',
    'T2AG · 我的学习空间': 'T2AG · My learning space', '当前记忆与停点': 'Current memory and positions',
    '课程自己拥有进度；课程组组织容量与时间，AR 保存轻量活动记录（目前启用阅读子类），EG 保存持续现实实践。': 'Each course owns its progress. Course groups organize capacity and time; AR retains lightweight activity records (currently reading), and EG retains sustained real-world practice.',
    '| 入口 | 里面有什么 |': '| Entry | Contents |',
    '这些页面是已保存事实的阅读面，直接编辑不会更新学习进度；用 `notebook` 重新生成。': 'These pages display saved facts. Editing them does not update learning progress; use `notebook` to regenerate them. ',
    '内部存储位于 `_store/`，缓存位于 `derived/`，请求和导出保留原位置。': 'Internal storage is in `_store/`, caches are in `derived/`, and requests and exports retain their locations.',
    '增长方式：AR/EG 按实体保存，追加记录按自身明确日期分月；复利按对象与已登记范围浏览；': 'Organization: AR/EG are stored by entity, with appended records grouped by their explicit month; methods are browsed by object and recorded scope. ',
    '技能先按治理与保护级别、再按任务主题；资料按明确课程或共享关系；旧版迁移档案按真实来源域和旧课程分组。': 'Skills are grouped by governance/protection level and task topic; resources by recorded course or shared ownership; legacy archives by actual source domain and legacy course. ',
    '未知日期或归属保留为未标日期或待明确范围，不用名称、导入时间或文件路径猜当前事实。': 'Unknown dates or ownership remain undated or unresolved. Names, import times and file paths do not establish current facts. ',
    '跨项目接口提供对象直达锚点，出现实际多对端内容后再按合同归属分组。': 'Cross-project interfaces provide direct object anchors and are grouped by contract ownership when multiple peers actually exist.',
    '> 派生目录 · 可重新生成。仅核对元数据及文件存在性，未全量校验原件内容。': '> Derived catalog · Regenerable. Only metadata and file existence are checked; original content has not been fully verified.',
    '教材与资源': 'Sources and resources',
    '具名页连接资源身份与保留证据；未复制或执行原件。导出须显式执行 evidence 命令。': 'Named pages connect resource identities with preserved evidence. Originals are neither copied nor executed. Export requires an explicit evidence command.',
    '课程 ·': 'Course ·', '共享资料': 'Shared resources', '未归属资料': 'Unassigned resources',
    '- 稳定 source id：': '- Stable source id: ', '- 关联课程：': '- Related courses: ', '- 原件 SHA-256：': '- Original SHA-256: ',
    '- 保留证据位置：': '- Preserved evidence: ', '未登记或无有效内容标识': 'Not recorded or no valid content identity',
    '- 文件存在：': '- File exists: ', '是': 'Yes', '否或未登记': 'No or not recorded',
    '从已安装运行时执行，显式传入此实例；输出使用新的具名文件路径：': 'Run from the installed runtime with this instance explicitly selected; use a new named output file:',
    '原件保留不等于本会话已经读过教材，也不代表课程掌握或现行功能已验收。': 'Preservation does not establish current-session source reading, course mastery or verified functional coverage.',
    '资源目录': 'Resource directory',
    '单课资料按已登记课程关系归属；多课资料只保留一个共享入口；未登记关系的资料留在未归属，不从文件名推断书籍或课程。': 'Single-course resources follow recorded course relationships; resources shared across courses have one shared entry. Unassigned resources remain unassigned; filenames do not establish a book or course.',
    '全部资料': 'All resources', '项资料': 'resources', '根目录文件': 'Root files', '旧版迁移档案与来源对应': 'Legacy migration archive and provenance map',
    '用于查阅迁入原件和旧路径对应；不是完整备份，日常课堂记录仍归各自课程。': 'Browse imported originals and legacy path mappings. This is not a complete backup; everyday classroom records remain with their courses.',
    '每条旧文件均保留登记；结构化对象引用仅说明来源关系。**原文保留不等于当前功能已接通；仅原件保留也不等于功能遗漏。**引用按同节点已提供的来源命名空间、快照及 SHA 匹配；仅路径唯一时标 path_only_unique，无法消歧的路径引用单独标记，不算精确来源。': 'Every legacy file retains its registration; structured object references describe provenance only. **Preserved text does not prove current functional integration; preservation alone does not imply missing functionality.** References match the namespace, snapshot and SHA supplied at the same node. Unique path-only matches are marked path_only_unique; unresolved path references are marked separately and do not count as exact provenance.',
    '完整机器映射表': 'Complete machine-readable mapping', '个旧文件': 'legacy files', '对应表': 'mapping',
    '| 旧路径 | namespace / snapshot | SHA-256 / 字节 | 分类 / authority | 保留证据位置 | 对象来源引用 / 当前页 |': '| Legacy path | Namespace / snapshot | SHA-256 / bytes | Classification / authority | Preserved evidence | Object provenance / current page |',
    '仅原件保留；无已消歧对象来源引用（不等于功能遗漏）': 'Original preserved only; no resolved object provenance reference (does not imply missing functionality)',
    '未消歧路径引用（非精确来源）：': 'Unresolved path reference (not exact provenance): ',
    '无有效内容标识': 'No valid content identity', '存在（未全量哈希）': 'Present (not fully hashed)', '未找到': 'Not found',
    '阅读保留原件': 'Read preserved original', '<br>补存历史快照（不替换当前进度）': '<br>Supplemental historical snapshot (does not replace current progress)',
    '历史目录': 'History directory', '个文件': 'files', '课程历史来源对应': 'Course historical provenance',
    '按原件实际旧路径中的课程分表；旧课程归属不是当前进度或资料身份的推断。': 'Grouped by the course in each original legacy path; legacy course ownership does not establish current progress or resource identity.',
    'main/40_course · 按课程': 'main/40_course · by course',
    '知识网络': 'Knowledge network', '概念标签': 'Concept tags', '老师记下的连边': 'Links noted by the teacher',
    '迁移想法的解析（待确认）': 'Migrated thoughts as parsed (to be confirmed)',
    '本页由课程记录与知识注记派生，不是新的事实。连边有四种来源：已有字段、正文引用、共同标签、老师记下的连边。':
        'Derived from course records and knowledge notes; not new facts. Links come from four sources: existing fields, references in bodies, shared tags and links noted by the teacher.',
    '标签、正文引用和旧路径都在读取时解析；有误请用知识注记纠正，原文不改。':
        'Tags, references in bodies and old paths are parsed when read; correct mistakes with knowledge notes, never by editing originals.',
    '| 从 | 到 | 理由 |': '| From | To | Reason |',
    '| 想法 | 标签 | 引用 | 未解析 | 所属活动 |': '| Thought | Tags | Cites | Unresolved | Activity |',
    '推理模式': 'Pattern', '错题': 'Mistake', '疑问': 'Question', '知识点': 'Checkpoint', '讲解块': 'Block',
    '作答': 'Attempt', '批改': 'Review', '连边统计：': 'Link counts: ',
    '老师连边': 'teacher links', '已有字段': 'existing fields', '正文引用': 'references in bodies', '共同标签': 'shared tags',
    '14 项内建流程技能总览': 'All 14 built-in workflow skills',
    '| 技能 | 保护级别 | 入口与通道 | 触发时机 | 保护与用途说明 |': '| Skill | Tier | Entry & lane | When to run | Purpose & protection |',
    '按保护级别与主题浏览': 'Browse by protection tier and topic',
    '目录入口': 'Directory entries',
    '错题与待答问题': 'Mistakes and open questions',
    '待复测错题': 'Mistakes awaiting retest',
    '待答与未闭问题': 'Open questions',
    '本课暂无待复测错题与未关闭问题。': 'No open mistakes or unclosed questions for this course.',
    '可用入口：': 'Entry points: ',
    '学习空间首页': 'Learning space home',
    '课程目录': 'Courses',
    '学习计划目录': 'Learning plans',
    '当前状态：': 'Current status: ',
    '编号：`': 'ID: `',
    '全景流程图谱': 'Panoramic flow atlas',
    '课堂与练习活动总览': 'Classroom and exercise activities',
    '| 活动编号 | 标题 | 类型 | 状态 | 进度 | 阅读入口 |': '| Activity ID | Title | Type | Status | Progress | Reading link |',
    '本课尚未登记课堂或习题活动。': 'No classroom or exercise activities registered for this course yet.',
    '错题归属「纠错衰减回路」（连续 3 次独立做对转入维护抽查）；未闭疑问归属「流量台账部件」（答疑消除阻塞后结算入理解或复利方法）。':
        'Mistakes belong to the Error-Correcting Decay Loop (3 consecutive independent passes transition to maintenance review); open questions act as a Flow Ledger Component settled into comprehension or compounding methods.',
    '展开查看早期课堂与维护过程备注（共 ': 'Expand earlier classroom and maintenance notes (',
    ' 条）': ' entries)',
    '| 资料名称 | 类型 | 本地原件 | 短指纹 | 详情与核验页 |': '| Title | Format | Local blob | Short SHA | Verification card |',
    '查看详情与导出命令': 'Verification card & export',
    '| 资料分组 | 资料数量 | 目录入口 |': '| Resource group | Count | Directory link |',
    '| 来源分组 | 旧文件数 | 对应表入口 |': '| Legacy source group | Files | Mapping link |',
    '| 课程代号（旧路径） | 旧文件数 | 对应表入口 |': '| Legacy course code | Files | Mapping link |',
    '未归属教学正文': 'Unassigned teaching bodies',
}


def translate(text):
    """Resolve a source-code literal; this API must never receive saved prose."""
    if language() == 'zh':
        return text
    punctuation = str.maketrans({'：': ': ', '。': '.', '；': '; ', '、': ', ', '（': ' (', '）': ')'})
    if not re.search('[\u4e00-\u9fff]', text):
        return text.translate(punctuation)
    if text in COPY:
        return COPY[text]
    # Static literals include Markdown and whitespace; translate each known
    # line after retaining its structural prefix and exact surrounding spacing.
    output = []
    for line in text.splitlines(keepends=True):
        match = re.fullmatch(r'(\s*(?:#{1,6} )?)(.*?)(\s*)', line, re.DOTALL)
        prefix, core, suffix = match.groups()
        if not re.search('[\u4e00-\u9fff]', core):
            output.append(line.translate(punctuation))
        elif core in COPY:
            output.append(prefix + COPY[core] + suffix)
        else:
            raise KeyError('Untranslated system literal: ' + repr(core))
    return ''.join(output)
