"""Readable learning surfaces derived from one journal snapshot, never new facts."""
from __future__ import annotations

from copy import deepcopy
from datetime import date
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
from types import SimpleNamespace

from t2ag_next.core.journal import Journal
from t2ag_next.core.digests import digest
from t2ag_next.core.model import DomainError, get, require
from t2ag_next.core.localization import resolve_language
from t2ag_next.projections.view_locale import LocalizedMap, domain_guide, dynamic_directory_intro, encode_md_link_target, flow_atlas_body, guide_body, guide_intro, human_status, human_waiting, localized, translate as _t, path as _p, label as _label, language as _language, layout_language as _layout_language, notebook_manifest, saved_entity_paths, LAYOUT_VERSION, RENDERER_VERSION


def entities(state, kind):
    rows = {e['id']: deepcopy(e['data']) for e in state['objects'].values() if e['kind'] == kind}
    if kind == 'binding':
        from t2ag_next.domains.support import binding_view
        return {i: binding_view(d) for i, d in rows.items()}
    return rows


def original_text(store, data):
    """Explicitly expand the named preserved original, not the whole archive."""
    if data.get('body'):
        return data['body']
    if data.get('original_body'):
        return data['original_body']
    ref = data.get('legacy', data)
    sha = ref.get('blob_sha256')
    return store.read_blob(sha).decode('utf-8-sig') if sha else ''


def course_contract(store, course, state=None):
    current = course.get('learning_contract')
    if current:
        return deepcopy(current)
    plan_ref = course.get('initial_plan_ref')
    if plan_ref and state is not None:
        plan = get(state, 'learning_plan', plan_ref['id'], False) or {}
        available = plan.get('status') == 'accepted' and plan.get('proposal_sha256') == plan_ref.get('sha256')
        return {'body': plan.get('body', '') if available else '', 'available': available,
                'role': 'accepted_initial_plan_not_current_progress', 'plan_ref': deepcopy(plan_ref),
                'decision': deepcopy(plan.get('decision')) if available else None,
                'meaning': 'Accepted opening plan; current progress and later changes remain owned by their records.',
                'unavailable_reason': None if available else 'The named accepted plan and its fingerprint could not be matched.'}
    # Early imports retained the course declaration only as an immutable blob.
    # Consume that exact declaration without changing current course state.
    body = original_text(store, course)
    return {'body': body, 'role': 'inherited_course_declaration_not_current_progress',
            'provenance': deepcopy(course.get('legacy')), 'available': bool(body)}


def home(state, *, language=None):
    courses = entities(state, 'course')
    rows = []
    for identity, course in courses.items():
        aid = course.get('current_activity_id')
        cursor = get(state, 'cursor', aid, False) if aid else {}
        rows.append({'id': identity, 'title': course.get('title', identity), 'type': course.get('course_type'),
                     'status': course.get('status'), 'activity_id': aid, 'position': (cursor or {}).get('position'),
                     'waiting_for': (cursor or {}).get('waiting_for'), 'read': ['course', identity]})
    def compact(kind):
        return [{'id': i, **{k: d[k] for k in ('title', 'intent', 'status', 'governance', 'governance_source', 'course_ids', 'group_id', 'binding_type') if k in d},
                 'read': [kind, i]} for i, d in entities(state, kind).items()]
    from t2ag_next.domains.planning import first_run
    return {'revision': state['revision'], 'display_language': resolve_language(state, language), 'authority': False,
            'first_run': first_run(state), 'courses': rows,
            'reading': compact('reading'), 'engagements': compact('engagement'), 'groups': compact('group'),
            'bindings': compact('binding'), 'rules': {'active': sum(d.get('status') == 'active' for d in entities(state, 'rule').values()),
                                                  'legacy_references': len(entities(state, 'rule_contract'))},
            'methods': {k: len(entities(state, k)) for k in ('thought', 'reflection', 'pattern', 'keystone', 'method_use', 'method_feedback')},
            'interfaces': compact('external'),
            'navigation': ['read memory', 'read course <id>', 'read reading <id>', 'read engagement <id>',
                           'read methods', 'read skills', 'read curricula', 'read interfaces', 'read illustrations', 'read history',
                           'read changelog', 'read problemlog']}


def source_plan(state, course, activity, *, compact=False):
    source_ids = course.get('source_ids', [])
    scope = get(state, 'scope', activity.get('scope_id'), False) if activity.get('scope_id') else None
    ids = scope.get('page_ids', []) if scope else []
    def current(pid):
        from t2ag_next.domains.course.learning import validate_current_page
        try:
            validate_current_page(state, pid)
            return True
        except DomainError:
            return False
    # The inventory is a preparation aid, not a guessed active Scope.
    if not scope and not compact:
        heads = {d['page_id'] for d in entities(state, 'page_head').values()}
        ids = [i for i, p in entities(state, 'page').items() if p.get('source_id') in source_ids and i in heads]
    rows = []
    for pid in ids:
        p = get(state, 'page', pid)
        row = {'page_id': pid, 'source_id': p['source_id'], 'pdf_page_index': p['pdf_page_index'],
               'printed_page_label': p.get('printed_page_label'), 'layout_critical': p.get('layout_critical', 'unknown'),
               'form': 'verified_text' if p.get('layout_critical') is False else 'whole_page_image',
               'read': ['source-page', pid], 'verified_text_sha256': p.get('verified_text_sha256')}
        row['is_current'] = current(pid)
        if p.get('render_blob_sha256'):
            row['image_blob_sha256'] = p['render_blob_sha256']
            if not compact and row['is_current']:
                from t2ag_next.service.source_preparation import source_delivery_candidate
                row['delivery'] = source_delivery_candidate(state, pid)
        else:
            row['render'] = ['assets', 'prewarm', p['source_id'], str(p['pdf_page_index'])]
        rows.append(row)
    if compact:
        return {'scope': {'id': activity['scope_id'], 'current_page_id': scope.get('current_page_id')} if scope else None,
                'scope_is_current': bool(scope) and all(row['is_current'] for row in rows),
                'page_ids': [row['page_id'] for row in rows],
                'stale_page_ids': [row['page_id'] for row in rows if not row['is_current']],
                'source_count': len(source_ids)}
    return {'scope': scope, 'scope_is_current': bool(scope) and all(current(pid) for pid in ids),
            'stale_page_ids': [pid for pid in ids if not current(pid)],
            'pages': sorted(rows, key=lambda p: (p['source_id'], p['pdf_page_index'])),
            'sources': [{'id': i, **{k: v for k, v in (get(state, 'source', i, False) or {}).items()
                                   if k in {'title', 'format', 'page_count', 'purpose', 'source_role', 'content_sha256'}}} for i in source_ids],
            'instruction': 'Read the complete current Scope in this session. Without a Scope, the listed pages are only an inventory; choose and prepare the actual range from the saved position.'}


def presentation_contract(state, course):
    profile = get(state, 'student', 'current', False) or {}
    activity_id = course.get('current_activity_id')
    activity = {} if activity_id is None else get(state, 'activity', activity_id, False) or {}
    effective_mode = activity.get('learning_mode', course.get('learning_mode'))
    defaults = 'log_first' if course.get('course_type') == 'mastery' and effective_mode == 'textbook' else 'conversation'
    choices = []
    if isinstance(profile.get('presentation'), dict):
        choices.append(('student', profile['presentation'].get('body_delivery')))
    if course.get('teacher_overlay_id'):
        overlay = get(state, 'teacher_overlay', course['teacher_overlay_id'])
        presentation = overlay.get('preferences', {}).get('presentation', overlay.get('overrides', {}).get('presentation', overlay.get('presentation', {})))
        if isinstance(presentation, dict):
            choices.append(('course_overlay', presentation.get('body_delivery')))
    selected = next(((owner, mode) for owner, mode in reversed(choices) if mode in {'log_first', 'conversation'}), ('course_default', defaults))
    return {'schema': 't2ag.presentation.v1', 'body_delivery': selected[1], 'selected_by': selected[0], 'effective_activity_learning_mode': effective_mode,
            'body_source': 'block.body is the core actually delivered in the chosen mode; source_refs contain source excerpts; extensions retain separate supplement identities',
            'body_read': ['read', 'teaching-body', '<block_id>'],
            'body_export': ['lesson-export', '<activity_id>'] if activity.get('activity_type') == 'lesson' else ['teaching-export', '<block_id>'],
            'block_export': ['teaching-export', '<block_id>'],
            'reading_unit': 'lesson' if activity.get('activity_type') == 'lesson' else 'block',
            'reading_boundary': 'The lesson handout contains teaching and useful Q&A; answers, judgments, feelings and progress belong to its separate learning record. Internal identities and hashes belong to evidence.',
            'chat_content': ['reading link', 'comprehension question', 'feedback', 'feelings and questions', 'tree and coverage', 'actual next decision'],
            'closing_review': 'full_body_saved_chat_summary_max_8_lines',
            'teaching_modes': ['handout_guided', 'stepwise_qa'],
            'mode_choice': 'Learner choice overrides default: handout_guided or stepwise_qa.',
            'stepwise_qa': 'Freeze criterion and obtain the ticket before answers; present only after dialogue covers the core. Save interruptions; export extensions as supplements.',
            'display_preferences': {name: deepcopy(profile[name]) for name in ('lesson_tree_display_mode', 'lesson_actual_review',
                'lesson_knowledge_absorption', 'lesson_student_feedback', 'exercise_problem_review', 'exercise_knowledge_mastery') if name in profile},
            'display_boundary': 'Optional display settings do not remove saved evidence, completion requirements or learning gates.',
            'legacy_commands': 'Preserved teacher text explains intent; use current actions and reading commands, not legacy script paths.'}


def teaching_body(state, block_id):
    from t2ag_next.domains.course.learning import digest as body_digest
    block = get(state, 'block', block_id)
    selected = {'block_id': block_id, 'activity_id': block['activity_id'], 'title': block.get('teacher_title', block_id),
                'body': block['body'], 'body_sha256': block['body_sha256'],
                'body_role': block.get('body_role', 'legacy_unspecified'),
                'source_refs': deepcopy(block.get('source_refs', [])), 'supplements': deepcopy(block.get('supplements', []))}
    require(body_digest(selected['body']) == selected['body_sha256'], 'BLOCK_BODY_STORED_INVALID', 'The saved teaching body fingerprint is inconsistent.')
    for supplement in selected['supplements']:
        require(body_digest(supplement['body']) == supplement['body_sha256']
                and supplement['original_body_sha256'] == selected['body_sha256'],
                'SUPPLEMENT_BODY_CHANGED', 'A supplement must retain its body and original block identity.')
    selected['content_sha256'] = digest(selected)
    return selected


@localized()
def render_teaching_body(state, block_id, *, language=None):
    body = teaching_body(state, block_id)
    text = '# ' + body['title'] + '\n\n'
    if body['body_role'] == 'legacy_unspecified':
        text += _t('以下原正文未单独标记为完整讲解；已保存备注需按其原归属另读。\n\n')
    text += body['body'] + '\n\n'
    for supplement in body['supplements']:
        text += _t('## 补充解释\n\n') + supplement['body'] + '\n\n'
        text += _details({k: v for k, v in supplement.items() if k != 'body'}, _t('补充解释来源'))
    text += _details({k: v for k, v in body.items() if k not in {'body', 'supplements', 'title'}}, _t('正文与教材来源'))
    return text


def export_teaching_body(instance, block_id, *, language=None):
    """Publish one immutable reading copy; never rewrite a learner's log."""
    store = Journal(instance)
    with store._lock():
        state = store._read_locked()[0]
        body = teaching_body(state, block_id)
        render_language = resolve_language(state, language)['language']
        content = render_teaching_body(state, block_id, language=render_language).encode('utf-8')
        render_identity = digest({'content_sha256': body['content_sha256'],
            'language': render_language, 'renderer_version': RENDERER_VERSION})
        target = store.root / 'exports' / 'teaching' / (render_identity + '.md')
        for item in (target, *target.parents):
            require(not item.is_symlink() and not (item.exists() and getattr(item.lstat(), 'st_file_attributes', 0) & 0x400),
                    'VIEW_PATH', 'Teaching exports cannot traverse linked paths.')
        if target.exists():
            require(target.is_file() and target.read_bytes() == content, 'VIEW_CONFLICT', 'The reading copy was edited; preserve it instead of overwriting it.')
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(prefix='.teaching-', dir=target.parent)
            try:
                with os.fdopen(fd, 'wb') as handle:
                    handle.write(content); handle.flush(); os.fsync(handle.fileno())
                os.replace(temporary, target)
            finally:
                if os.path.exists(temporary): os.unlink(temporary)
        return {'ok': True, 'path': str(target), 'block_id': block_id, 'activity_id': body['activity_id'],
                'content_sha256': body['content_sha256'], 'body_sha256': body['body_sha256'],
                'render_language': render_language, 'renderer_version': RENDERER_VERSION,
                'render_sha256': hashlib.sha256(content).hexdigest(), 'render_identity': render_identity,
                'block_version': state['objects']['block/' + block_id]['version'],
                'saved_facts_changed': False, 'presentation_proven': False}



# ---- DEV13b-2: the learner's own settings and retained thinking, handed to the teacher on recovery.
_PROFILE_INTERNAL = {'legacy', 'legacy_fields', 'legacy_profile_body', 'preferences_body', 'last_declaration', 'migration_status', 'moods',
                     'class_start_retest_decision', 'exercise_problem_closure', 'exercise_problem_closure_decision', 'type', 'updated', 'initialization_status'}
_ONRAMP_IDS = ('preview', 'crosstext')


def _preferences_for_teaching(body):
    """The learner's preference text as written, without the duplicated field header and dead old paths (user ruling on ◆5)."""
    if not isinstance(body, str):
        return body
    body = re.sub(r'\A---\r?\n.*?\r?\n---\r?\n', '', body, flags=re.S)
    # DEV13c-5 #7 (13b2 R2-3): old main/ paths and old top folders without main/ (e.g. 30_group/) are history.
    def old(match):
        path = match.group(1)
        top = path.split('/', 1)[0]
        return '〔旧路径〕' if path.startswith('main/') or (re.fullmatch(r'\d\d_[a-z_]+', top) and top not in _CURRENT_TOP) else match.group(0)
    return re.sub(r'`([^`\n]*/[^`\n]*)`', old, body).strip()


# Current reading-page top folders in both languages; any other NN_name/ folder in old preference text is an old path.
from t2ag_next.projections.view_locale import PATH_PARTS as _PATH_PARTS
_CURRENT_TOP = {part for pair in _PATH_PARTS.items() for part in pair if re.fullmatch(r'\d\d_.+', part)}
AGENT_COLLABORATION_FIELDS = ('agent_pool_limit', 'agent_max_active', 'agent_parallel_startup', 'agent_startup_readiness',
                              'agent_background_reporting', 'agent_collaboration_schema')


def _retest_due(state, course, due_mistakes):
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    row = {'as_of': now.isoformat(), 'note': 'Read-only; with when_due, suggest a check when this lists mistakes. retest.plan decides the actual slots.'}
    try:
        row['mistakes'] = due_mistakes(state, course['id'], now)
    except DomainError as exc:
        # A bad time-zone or cutoff setting must not block recovery; only this list is unavailable (DEV13b-2 R2-1).
        row.update(mistakes=None, error=exc.code)
    return row


def learner_profile(state, course, *, same_conversation=False):
    """Preferences in full, custom fields, recent moods, the class-start check, onramp and close-review switches."""
    from t2ag_next.domains.course.learning import class_start_gate, class_start_retest, due_mistakes
    from t2ag_next.domains.support import CLOSE_REVIEW_SWITCHES
    from datetime import datetime, timezone
    student = get(state, 'student', 'current', False) or {}
    body = student.get('preferences_body')
    if not isinstance(body, str):
        body = student.get('preferences') if isinstance(student.get('preferences'), str) else None
    policy = class_start_retest(state, course)
    source = 'course' if course.get('class_start_retest') else 'student' if student.get('class_start_retest') and course.get('course_type', 'mastery') == 'mastery' else 'default'
    merged = {}
    for name in sorted(CLOSE_REVIEW_SWITCHES):
        layer = course.get('close_review', {}).get(name)
        if layer in ('on', 'off'):
            merged[name] = {'value': layer, 'source': 'course'}
        elif student.get(name) in ('on', 'off'):
            merged[name] = {'value': student[name], 'source': 'student'}
        else:
            # The old close-review default is on; an unknown stored value is reported, not guessed (review F6).
            merged[name] = {'value': 'on', 'source': 'default'}
            if name in student:
                merged[name]['unrecognized_student_value'] = deepcopy(student[name])
    raw_off = str(student.get('onramp_off') or '')
    off = [x for x in re.split(r'[\s,，]+', raw_off) if x]
    profile = {
        'preferences_text': _preferences_for_teaching(body) if not same_conversation or not isinstance(body, str) else _pointer(
            _preferences_for_teaching(body), ['read', 'learner-preferences'],
            'Same conversation: read again only if this conversation no longer shows the text or its sha256 changed.'),
        'custom_fields': {k: deepcopy(v) for k, v in student.items() if k not in _PROFILE_INTERNAL and k not in CLOSE_REVIEW_SWITCHES and k not in AGENT_COLLABORATION_FIELDS},
        'recent_moods': deepcopy(student.get('moods', [])[-3:]),
        'mood_use': 'Moods adjust pace and manner only; they never lower standards, skip required content or soften grading.',
        'class_start_retest': {'policy': policy, 'source': source, 'gate': class_start_gate(state, course)},
        'retest_due': _retest_due(state, course, due_mistakes),
        'close_review': merged,
        'close_review_rule': "This closing's explicit learner request wins, then the course switch, then the learner's.",
        'onramp': {'preview': 'off' if 'preview' in off else 'on', 'crosstext': 'off' if 'crosstext' in off else 'manual',
                   'unknown_ids': [x for x in off if x not in _ONRAMP_IDS]},
        'read': ("Structured fields come with every resume: follow them. The preference text comes in full in a new conversation "
                 "and must be read before the first block; in the same conversation it is a pointer (read learner-preferences "
                 "if the text is no longer visible or its sha256 changed).")}
    agents = {k: deepcopy(student[k]) for k in AGENT_COLLABORATION_FIELDS if k in student}
    if agents:
        # DEV13c-5 ◆a 「读出来照执行」: given once here, not again in custom_fields.
        profile['agent_collaboration'] = {'settings': agents, 'rule': (
            "The learner's own settings for working with several agents (pool size, how many at once, parallel start, "
            "start-up readiness, background reporting). When the host supports several agents, follow them and never exceed "
            "them; when it does not support several agents, say so to the learner instead.")}
    return profile


DEFERRED_REMINDER = ("Remind the learner once at each class start in the same activity, and once more after the lesson's last block, "
                     "before closing; never block. The learner may keep a block deferred, and a carried question stays open until it is closed.")


def student_rights(state, course):
    """Deferred blocks with their suspended questions, questions carried past a block the teacher moved on from
    (DEV13c-1b ◆6), and the reminder rule; the per-problem closure setting and problem questions; questions without a
    problem, which never count in the hard gate (DEV13c-1 ◆a, ◆c, ◆j). A pause that has ended, or a paused block being
    revisited as the current block, is not listed. The teacher's inferred learner state stays on the block and is not
    repeated here (◆g)."""
    from t2ag_next.domains.course.learning import exercise_closure, held_questions, question_problem
    student = get(state, 'student', 'current', False) or {}
    activities = {i for i, a in entities(state, 'activity').items() if a.get('course_id') == course['id']}
    deferred, carried = [], []
    questions, blocks = entities(state, 'question'), entities(state, 'block')
    for aid in sorted(activities):
        for qid, held in sorted(held_questions(state, aid).items()):
            if held['held_as'] == 'carried' and questions.get(qid, {}).get('status') not in (None, 'closed', 'merged'):
                carried.append({'question_id': qid, 'block_id': held['block_id'], 'activity_id': aid, 'title': blocks[held['block_id']].get('teacher_title'),
                                'status': questions[qid].get('status'), 'label': {'zh': '带走的疑问', 'en': 'Carried question'},
                                'inspect': ['question', qid]})
    for ident, block in sorted(blocks.items()):
        if block.get('activity_id') not in activities:
            continue
        deferral = block.get('deferral')
        if deferral and block.get('status') == 'deferred' and 'revisit' not in deferral:
            deferred.append({'block_id': ident, 'activity_id': block['activity_id'], 'title': block.get('teacher_title'), 'gate': deferral.get('gate'),
                             'reason': deferral.get('reason'), 'suspended_question_ids': list(deferral.get('suspended_question_ids', [])),
                             'coverage': block.get('coverage'), 'coverage_before': deferral.get('coverage_before'),
                             'label': ({'zh': '已覆盖·暂缓', 'en': 'Covered · deferred'} if block.get('coverage') == 'covered'
                                       else {'zh': '暂缓', 'en': 'Deferred'}), 'inspect': ['block', ident]})
    exercises = {i for i in activities if get(state, 'exercise', i, False)}
    problem_questions, unlinked = [], []
    for ident, q in sorted(entities(state, 'question').items()):
        if q.get('activity_id') not in exercises or q.get('status') in ('closed', 'merged'):
            continue
        row = {'question_id': ident, 'activity_id': q['activity_id'], 'status': q.get('status')}
        pid = question_problem(q)
        if pid:
            problem_questions.append({**row, 'problem_id': pid, 'provenance': 'inferred' if not q.get('problem_id') else 'recorded'})
        else:
            unlinked.append(row)
    policy = exercise_closure(state)
    return {'deferred_blocks': deferred, 'carried_questions': carried, 'deferred_reminder': DEFERRED_REMINDER if deferred or carried else None,
            'exercise_problem_closure': {'policy': policy, 'source': 'student' if student.get('exercise_problem_closure') == policy else 'default'},
            'problem_questions': problem_questions, 'unlinked_questions': unlinked,
            'unlinked_rule': 'Questions without a problem (未关联题号的疑问) never count in the hard gate; resolve or link them in class.'}


def _pointer(text, read, must_read):
    data = text.encode('utf-8') if isinstance(text, str) else json.dumps(text, ensure_ascii=False, sort_keys=True).encode('utf-8')
    return {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(), 'read': read, 'must_read': must_read}


def previous_blocks(state, activity_id, block_id, count=2):
    """The blocks taught just before `block_id` in this activity, nearest first. Teaching order is the order in which
    next-block tickets were consumed (a ticket is written when its block is presented); a block presented without a
    ticket (recovery, revisit) takes its own version."""
    # Across the course's lessons, so a lesson's first block takes the previous lesson's last ones (X review F4).
    activity = get(state, 'activity', activity_id, False) or {}
    activities = {i for i, a in entities(state, 'activity').items() if a.get('course_id') == activity.get('course_id')} or {activity_id}
    order = {}
    for ident, entry in state['objects'].items():
        data = entry['data']
        if entry['kind'] == 'ticket' and data.get('purpose') == 'next_block' and data.get('activity_id') in activities and data.get('status') == 'consumed':
            order.setdefault(data['block_id'], entry['version'])
    for ident, block in entities(state, 'block').items():
        if block.get('activity_id') in activities and (block.get('presented_in') or block.get('status') not in (None, 'planned')):
            order.setdefault(ident, state['objects']['block/' + ident]['version'])
    taught = sorted(order, key=lambda b: (order[b], b))
    if block_id not in taught:
        return list(reversed(taught))[:count]
    return list(reversed(taught[:taught.index(block_id)]))[:count]


def compounding_text_full(state, course, activity_id, block_id=None, *, up=3, down=1):
    """Everything compounding text holds: reflections in full, the thought index and the network with every graph
    node's record in full (the `read compounding-text` view)."""
    short = compounding_text(state, course, activity_id, block_id, up=up, down=down)
    from t2ag_next.domains.course.knowledge import graph, text_of, title_of
    network = graph(state, course['id'])
    reflections = []
    for ident, item in entities(state, 'reflection').items():
        if item.get('course_id') == course['id'] or item.get('scope') == 'global':
            reflections.append({'id': ident, 'title': item.get('title'), 'scope': 'global' if item.get('scope') == 'global' else 'course',
                                'body': item.get('body') or item.get('original_body')})
    if short['network']['body_policy'] != 'pointers_only_during_independent_work':
        for row in short['network']['nodes']:
            node = (row['kind'], row['id'])
            if node in network['nodes'] and row['kind'] != 'block':
                data = network['nodes'][node]['data']
                if not (row['kind'] == 'keystone' and data.get('confirmation_status') != 'student_confirmed'):
                    row['body'] = text_of(row['kind'], data)
                row['title'] = title_of(row['kind'], row['id'], data)
    return {**short, 'reflections': reflections}


def compounding_text(state, course, activity_id, block_id=None, *, up=3, down=1):
    """An index of course reflections (bodies on demand), an index of every course thought, and the knowledge network
    around the current block (else the activity) as a character graph, with the related records of the current block
    and the two blocks taught before it in full (DEV13c-3; DEV13c-5 ◆c-2)."""
    from t2ag_next.domains.course.knowledge import for_resume, network_view, own_tags, title_of
    reflections, index = [], []
    for ident, item in entities(state, 'reflection').items():
        if item.get('course_id') == course['id'] or item.get('scope') == 'global':
            body = item.get('body') or item.get('original_body') or ''
            reflections.append({'id': ident, 'title': item.get('title'), 'scope': 'global' if item.get('scope') == 'global' else 'course',
                                **{k: v for k, v in _pointer(body, None, None).items() if k in ('bytes', 'sha256')}})
    from t2ag_next.domains.compounding import recovery
    start = ('block', block_id) if block_id else ('activity', activity_id) if activity_id else None
    # The same independent-work test as compounding recovery: no related bodies during an ongoing exercise or exam (review F1).
    independent = recovery(state, course_id=course['id'])['cue_policy'] == 'pointers_only_during_independent_work'
    # The current block and the two taught before it; with no current block, the activity itself.
    full_for = [('block', b) for b in [block_id] + previous_blocks(state, activity_id, block_id)] if block_id else ([start] if start else [])
    network = network_view(state, course['id'], start, up=up, down=down, independent=independent, full_for=full_for)
    walked = for_resume(state, course['id'], start, 0, independent=independent)
    network['course_wide'] = walked['course_wide']
    shown = {row['id'] for row in network['related_in_full'] if row['kind'] == 'thought' and 'body' in row}
    # "Near the current work" keeps its DEV13c-3 meaning (two hops), plus anything the graph now shows.
    near = {row['id'] for row in walked['not_shown'] if row['kind'] == 'thought'} | {row['id'] for row in network['related_in_full'] + network['nodes'] if row['kind'] == 'thought'}
    for ident, item in entities(state, 'thought').items():
        if item.get('course_id') != course['id']:
            continue
        # During independent work a thought near the current work keeps only a saved title: no first line, no tags.
        hidden = independent and ident in near
        title = (item.get('title') or None) if hidden else title_of('thought', ident, item)[:80]
        index.append({'id': ident, 'title': title, 'tags': [] if hidden else own_tags('thought', item), 'shown_in_full': ident in shown})
    return {'reflections': reflections, 'thought_index': index, 'network': network, 'read': ['read', 'compounding-text', course['id']],
            'more': ('Reflection bodies and every graph record in full: read compounding-text <course>. knowledge around <kind> <id> '
                     'shows what lies around any record; record meaning links with knowledge.link and tags with knowledge.tag.')}


def teaching_rules(state, course):
    """Live rules owned by or consumed in this course, or global ones (COV-1 B1-27)."""
    rows = []
    for ident, rule in entities(state, 'rule').items():
        if rule.get('status') in ('retired', 'superseded'):
            continue
        refs = rule.get('consumer_refs', [])
        here = rule.get('owner') in (f"course/{course['id']}", 'global') or any(r.get('kind') == 'course' and r.get('id') == course['id'] for r in refs)
        if here:
            rows.append({'id': ident, 'body': rule.get('body'), 'wake': rule.get('wake'), 'clauses': deepcopy(rule.get('clauses')),
                         'enforcement': rule.get('enforcement')})
    return rows

def presentation_full(state, course_or_id):
    """The complete presentation: contract, teacher, teacher overlay and shared overlay (the `read presentation` view)."""
    course = get(state, 'course', course_or_id) if isinstance(course_or_id, str) else course_or_id
    result = {'contract': presentation_contract(state, course)}
    for kind, field in (('teacher', 'teacher_id'), ('teacher_overlay', 'teacher_overlay_id')):
        if course.get(field):
            value = get(state, kind, course[field])
            # These two bodies are duplicate representations in early imports.
            if value.get('template') == value.get('original_body'):
                value.pop('original_body', None)
            # Imported sections repeat the original overlay verbatim. Keep the
            # complete declaration once, with provenance available by identity.
            if value.get('original_body'):
                value.pop('sections', None)
            value = {k: v for k, v in value.items() if k not in {'legacy', 'legacy_fields', 'evidence'}}
            value['inspect'] = [kind, course[field]]
            result[kind] = value
    # A course's own overlay overrides the shared one, but the shared fixed rules always apply: give both layers.
    shared = get(state, 'teacher_overlay', 'current', False)
    if shared is not None and 'course_id' not in shared and course.get('teacher_overlay_id') not in (None, 'current'):
        result['shared_teacher_overlay'] = {
            **{k: v for k, v in shared.items() if k not in {'legacy', 'legacy_fields', 'evidence', 'sections'}},
            'inspect': ['teacher_overlay', 'current'],
            'precedence': 'course teacher_overlay overrides these preferences; non_overridable rules always apply'}
    from t2ag_next.projections.resume_floor import slim_presentation_full
    return slim_presentation_full(result)


def _resume_block(state, cursor, waiting_for, *, independent):
    from t2ag_next.domains.course.learning import OPEN_GATES
    block_id = cursor.get('block_id')
    block = get(state, 'block', block_id, False) if block_id else None
    if not block:
        return None
    summary = {'id': block_id, **{key: block[key] for key in
               ('teacher_title', 'status', 'coverage', 'body_sha256', 'criterion_id') if key in block}}
    if waiting_for in OPEN_GATES:
        gate = cursor.get('gate') or {}
        responses = block.get('responses', [])
        if len(responses) > gate.get('responses_from', 0):
            answer = responses[-1]
            summary['response'] = {k: answer[k] for k in ('response_id', 'answer', 'criterion_id',
                                     'criterion_frozen_before_answer') if k in answer}
            if (answer.get('recovery') or {}).get('frozen_before_response') is False:
                summary['response']['criterion_frozen_before_answer'] = False
            judgments = block.get('judgments', [])[gate.get('judgments_from', 0):]
            judgment = next((j for j in reversed(judgments) if j.get('response_id') == answer.get('response_id')), None)
            if judgment and not independent:
                summary['judgment'] = {k: judgment[k] for k in ('response_id', 'verdict', 'rationale') if k in judgment}
        if 'comprehension_question' in block:
            summary['comprehension_question'] = block['comprehension_question']
    return summary


def _next_prepared_block(state, activity, cursor, session_id):
    prep_id = activity.get('preparation_id')
    preparation = (get(state, 'preparation', prep_id, False) or {}) if prep_id else {}
    map_id = preparation.get('lessonmap_id')
    lessonmap = (get(state, 'lessonmap', map_id, False) or {}) if map_id else {}
    for row in state['objects'].values():
        data = row['data']
        if (session_id and row['kind'] == 'ticket' and data.get('session_id') == session_id
                and data.get('activity_id') == activity.get('id') and data.get('status') == 'issued'
                and data.get('purpose') == 'next_block'):
            return data['block_id']
    ids = lessonmap.get('block_ids', [])
    current = cursor.get('block_id')
    if current in ids:
        ids = ids[ids.index(current) + 1:]
    return next((bid for bid in ids if (get(state, 'block', bid, False) or {}).get('status') == 'planned'), None)


def _continuation_questions(state, course_id, activity_id):
    from t2ag_next.domains.course.shared import _unclosed_questions
    from t2ag_next.domains.support import question_status
    blocking = {qid for qid, _ in _unclosed_questions(state, activity_id, gate=True)} if activity_id else set()
    questions = [{**q, 'id': qid, 'holds_gate': qid in blocking,
                  'effective_status': question_status(state, qid)}
                 for qid, q in entities(state, 'question').items()
                 if q.get('course_id') == course_id or (activity_id and q.get('activity_id') == activity_id)]
    return ([q for q in questions if q['effective_status'] not in ('closed', 'merged')],
            [q for q in questions if q['effective_status'] in ('closed', 'merged') and q.get('answers')])


def _latest_activity_skeleton(state, activity_id):
    """Most recent recorded route for this activity, regardless of class binding."""
    if not activity_id:
        return None, None
    latest = max((row for row in state['objects'].values()
                  if row['kind'] == 'session' and row['data'].get('activity_id') == activity_id
                  and (row['data'].get('opening') or {}).get('skeleton')),
                 key=lambda row: row['version'], default=None)
    if latest:
        return latest['id'], latest['data']['opening']['skeleton']
    return None, None


def _lesson_skeleton(state, activity_id, session_id):
    sid = session_id
    seen = set()
    while sid and sid not in seen:
        seen.add(sid)
        session = get(state, 'session', sid, False)
        if not session or session.get('activity_id') != activity_id:
            break
        route = (session.get('opening') or {}).get('skeleton')
        if route:
            return {'binding_status': 'current_session' if sid == session_id else 'same_class_chain',
                    'session_id': sid, 'skeleton': route}
        sid = (session.get('class_continuation') or {}).get('previous_session_id')
    sid, route = _latest_activity_skeleton(state, activity_id)
    return {'binding_status': 'prior_activity_reference' if sid else 'unknown',
            'session_id': sid, 'skeleton': deepcopy(route)}


def continuation(state, store, course_id, *, exercise_mode=None):
    from t2ag_next.domains.compounding import recovery
    from t2ag_next.domains.course.learning import exam_calendar
    from t2ag_next.projections.progress import course_progress
    from t2ag_next.service.state_queries import _effective_cursor, resume_versions
    course = {'id': course_id, **get(state, 'course', course_id)}
    aid = course.get('current_activity_id')
    activity = {'id': aid, **get(state, 'activity', aid)} if aid else {}
    session_id = next((sid for sid, session in entities(state, 'session').items()
                       if aid and session.get('activity_id') == aid and session.get('status') == 'active'), None)
    cursor = _effective_cursor(state, get(state, 'cursor', aid, False) or {}) if aid else {}
    block_id = cursor.get('block_id')
    next_id = _next_prepared_block(state, activity, cursor, session_id)
    opened, answered = _continuation_questions(state, course_id, aid)
    compounding = recovery(state, course_id=course_id, limit=1)
    independent = compounding['cue_policy'] == 'pointers_only_during_independent_work'
    block = get(state, 'block', block_id, False) if block_id else None
    criterion_id = (block or {}).get('criterion_id')
    examining = independent or bool(cursor.get('cloud_anchor', {}).get('status') == 'pending_mapping')
    gate = cursor.get('gate') or {}
    has_response = len((block or {}).get('responses', [])) > gate.get('responses_from', 0)
    pending = cursor.get('next_action') == 'student_response' and not has_response
    available_block = block and not examining and not pending
    notes = [row for row in state['objects'].values() if row['kind'] == 'study_note'
             and aid and row['data'].get('activity_id') == aid]
    latest = max(notes, key=lambda row: row['version'], default=None)
    ctx = {'course_contract': course_contract(store, course, state),
            'current_course_definition': {name: course.get(name) for name in (
                'id', 'title', 'goal', 'course_type', 'learning_mode', 'teaching_mode', 'definition_revision')},
            'lesson_skeleton': _lesson_skeleton(state, aid, session_id),
            'presentation': presentation_full(state, course),
            'learner_profile': learner_profile(state, course),
            'student_rights': student_rights(state, course),
            'exam_calendar': exam_calendar(state, course_id),
            'progress': course_progress(state, course_id),
            'cursor': cursor,
            'current_block': ({'id': block_id, **block} if available_block else
                              _resume_block(state, cursor, cursor.get('waiting_for'), independent=examining)),
            'current_criterion': get(state, 'criterion', criterion_id, False) if available_block and criterion_id else None,
            'next_block': {'id': next_id, 'inspect': ['block', next_id]} if next_id else None,
            'source_plan': source_plan(state, course, activity),
            'saved_note': {'id': latest['id'], **latest['data']} if latest else None,
            'open_questions': opened,
            'answered_questions': [{k: q[k] for k in ('id', 'status', 'text') if k in q} for q in answered],
            'teaching_rules': teaching_rules(state, course),
            'versions': resume_versions(state, course_id, aid, session_id, (block_id, next_id),
                                        (q['id'] for q in opened if q['holds_gate']))}
    if aid:
        from t2ag_next.service.navigation import attach_exercise
        attach_exercise(state, aid, ctx, mode=exercise_mode)
    if next_id:
        target = get(state, 'block', next_id)
        ctx['next_block'].update({key: target[key] for key in ('teacher_title', 'body_sha256', 'criterion_id')
                                  if key in target})
        if not examining and cursor.get('waiting_for') in ('authorization', 'ready', 'start'):
            ctx['next_block']['teaching_body'] = teaching_body(state, next_id)
    return ctx


def resume(instance, course_id, *, session_id=None, language=None, exercise_mode=None):
    from t2ag_next.service.context import context_from_snapshot
    from t2ag_next.service.state_queries import resume_versions
    from t2ag_next.domains.course.learning import OPEN_GATES
    store = Journal(instance)
    state = store.read_state()
    ctx = context_from_snapshot(state, entry='entry.teach', session_lane='teach', scope=course_id,
                                session_id=session_id, level='critical', verification=getattr(store, 'last_verification', {}),
                                language=language, exercise_mode=exercise_mode)
    course_id = ctx['course']['id']
    course = get(state, 'course', course_id)
    reader = ['read', 'continuation', course_id]
    ctx['continuation'] = reader
    ctx['course_contract'] = {'read': reader, 'course_version': state['objects'][f'course/{course_id}']['version']}
    ctx['course'] = {k: v for k, v in ctx['course'].items() if k in ('id', 'title', 'course_type', 'status',
                        'learning_mode', 'paused', 'current_activity_id', 'teacher_id')}
    full = presentation_full(state, course)
    # Keep fixed overlay rules; the full delivery contract is available in one continuation read.
    fixed = [{'rule': rule, 'source': part} for part in ('teacher_overlay', 'shared_teacher_overlay')
             for rule in ((full.get(part) or {}).get('non_overridable') or [])]
    ctx['presentation'] = {'contract': {k: full['contract'][k] for k in ('body_delivery', 'selected_by',
                                      'reading_unit', 'mode_choice')}, 'fixed_rules': fixed,
                           'on_demand': [{'part': part} for part in full if part != 'contract'],
                           'read': ['read', 'presentation', course_id]}
    aid = course.get('current_activity_id')
    identified = {**course, 'id': ctx['course']['id']}
    session = get(state, 'session', session_id, False) if session_id else None
    same = bool(session and session.get('status') == 'active' and session.get('activity_id') == aid)
    ctx['conversation'] = {'same_session': same}
    ctx['learner_profile'] = learner_profile(state, identified, same_conversation=same)
    profile = ctx['learner_profile']
    ctx['learner_profile'] = {k: profile[k] for k in ('class_start_retest', 'onramp', 'retest_due')}
    due = ctx['learner_profile']['retest_due']
    due.pop('note')
    if due.get('mistakes') is not None:
        mistakes = due['mistakes']
        due['count'] = len(mistakes)
        due['mistakes'] = [row['id'] for row in mistakes[:3]]
    if 'agent_collaboration' in profile:
        ctx['learner_profile']['agent_collaboration'] = {k: v for k, v in profile['agent_collaboration']['settings'].items()
                                                         if k != 'agent_collaboration_schema'}
    rights = student_rights(state, identified)
    ctx['student_rights'] = {k: rights[k] for k in ('exercise_problem_closure', 'deferred_reminder') if rights[k]}
    for field in ('deferred_blocks', 'carried_questions', 'problem_questions', 'unlinked_questions'):
        if rights[field]:
            ctx['student_rights'][field] = len(rights[field])
    from t2ag_next.domains.course.learning import exam_calendar
    calendar = exam_calendar(state, identified['id'])
    if calendar:
        ctx['exam_calendar'] = [{k: v for k, v in row.items() if k != 'rule'} for row in calendar]
    progress = ctx['progress']
    ctx['progress'] = {k: progress[k] for k in ('activity',) if progress[k] is not None}
    if ctx['progress'].get('activity', {}).get('task_progress'):
        ctx['progress']['activity'] = {k: ctx['progress']['activity'][k] for k in
                                       ('id', 'status', 'task_progress')}
    if progress['course']['percent'] is not None:
        ctx['progress']['course_percent'] = progress['course']['percent']
    cursor_block = (get(state, 'cursor', aid, False) or {}).get('block_id') if aid else None
    independent = ctx['compounding']['cue_policy'] == 'pointers_only_during_independent_work'
    ctx['compounding'] = {'cue_policy': ctx['compounding']['cue_policy'],
                         'read': ['compounding', 'course', course_id, '--full']}
    local_blocks = ([cursor_block] + previous_blocks(state, aid, cursor_block)) if cursor_block else []
    ctx['compounding_text'] = {'nearby_blocks': local_blocks, 'read': ['read', 'compounding-text', course_id]}
    from t2ag_next.service.navigation import compact_teaching_rules
    ctx['teaching_rules'] = compact_teaching_rules(state, identified)
    ctx.pop('active_rules', None)
    for field in ('first_run', 'teacher', 'teacher_overlay', 'shared_teacher_overlay', 'skin_display', 'profile_evidence',
                  'preferences', 'methods', 'suggestions', 'answered_questions', 'current_criterion', 'saved_response'):
        ctx.pop(field, None)
    ctx['working_set'] = {'total': ctx['working_set']['total']} if ctx['working_set']['total'] else None
    if not ctx['working_set']:
        ctx.pop('working_set')
    ctx['groups'] = [{k: row[k] for k in ('id', 'status', 'closing_condition_count')} for row in ctx['groups']]
    ctx['bindings'] = [{k: row[k] for k in ('id', 'course_ids', 'ritual_anchor')} for row in ctx['bindings']]
    ctx['handoffs'] = [{k: row[k] for k in ('id', 'source_stale')} for row in ctx['handoffs']]
    ctx['verification'] = {k: v for k, v in ctx['verification'].items() if k in ('scope', 'checkpoint_status', 'full_asset_audit_pending')}
    next_id = None
    opened, _ = _continuation_questions(state, course_id, aid)
    ctx['open_questions'] = [{k: q[k] for k in ('id', 'status', 'text') if k in q} | {'holds_gate': True}
                             for q in opened if q['holds_gate']]
    other_questions = [q for q in opened if not q['holds_gate']]
    if other_questions:
        ctx['other_questions'] = {'unclosed': len(other_questions), 'read': reader}
    if aid:
        activity = get(state, 'activity', aid)
        ctx['current_activity'] = {k: v for k, v in ctx['current_activity'].items() if k in
                                   ('id', 'title', 'status', 'course_id', 'activity_type', 'scope_id')}
        ctx['source_plan'] = source_plan(state, course, activity, compact=True)
        cursor = get(state, 'cursor', aid, False) or {}
        next_id = _next_prepared_block(state, {'id': aid, **activity}, cursor, session_id if same else None)
        if next_id:
            ctx['next_block'] = {'id': next_id, **{k: v for k, v in get(state, 'block', next_id).items()
                                  if k in ('teacher_title', 'status', 'body_sha256', 'criterion_id')}}
        current_cursor = ctx['cursor']
        if current_cursor.get('evidence_refs'):
            current_cursor['evidence_refs'] = current_cursor['evidence_refs'][-1:]
        if cursor.get('waiting_for') not in OPEN_GATES:
            current_cursor.pop('judgement', None)
        elif current_cursor.get('judgement'):
            current_cursor['judgement'] = {k: v for k, v in current_cursor['judgement'].items()
                                          if k in ('response_id', 'verdict', 'evidence_class', 'independent')}
        if ctx.get('saved_note') and 'status' not in ctx['saved_note']:
            note = ctx['saved_note']
            saved = note.get('saved_cursor') or {}
            current_note = all(saved.get(k) == cursor.get(k) for k in ('block_id', 'waiting_for', 'next_action'))
            ctx['saved_note'] = {'id': note['id']}
            if current_note:
                ctx['saved_note']['body'] = note.get('body')
                if note.get('pending_text') and note['pending_text'] != note.get('body'):
                    ctx['saved_note']['pending_text'] = note['pending_text']
        block_summary = _resume_block(state, cursor, cursor.get('waiting_for'), independent=independent)
        if block_summary:
            ctx['current_block'] = block_summary
            if current_cursor.get('body_sha256') == block_summary.get('body_sha256'):
                current_cursor.pop('body_sha256', None)
            if block_summary.get('judgment') and current_cursor.get('judgement', {}).get('response_id') == block_summary['judgment']['response_id']:
                current_cursor.pop('judgement', None)
        from t2ag_next.domains.course.learning import gate_requests
        if cursor.get('waiting_for') in OPEN_GATES:
            # DEV13c-1b: one confirmation gate; its three requests are computed from the block's records, in any order.
            ctx['confirmation_gate'] = {'block_id': cursor.get('block_id'), 'requests': gate_requests(state, aid),
                                        'revisit': bool((cursor.get('gate') or {}).get('revisit')),
                                        'rule': 'Understanding gates progression. Ask for feeling and questions. The learner can defer.'}
        if activity.get('activity_type') == 'lesson':
            from t2ag_next.projections.lesson_log import lesson_log_path, lesson_block_anchor
            ctx['teaching_log'] = {'activity_id': aid, 'export': ['lesson-export', aid],
                                   'path': lesson_log_path(state, aid).as_posix(),
                                   'learning_record_path': lesson_log_path(state, aid).with_name('learning_record.md').as_posix(),
                                   'stage_authorized_body': ['lesson-stage', '<ticket_id>']}
            ctx['lesson_continuation'] = {
                'supplement_current_block': ['action', 'block.supplement.record'],
                'prepare_new_block_same_scope': ['action', 'lesson.prepare_next']}
            if cursor.get('block_id'):
                ctx['teaching_log']['current_block_anchor'] = lesson_block_anchor(cursor['block_id'])
        if cursor.get('block_id') and get(state, 'block', cursor['block_id'], False):
            ctx['teaching_body'] = {'read': ['read', 'teaching-body', cursor['block_id']]}
        if cursor.get('cloud_anchor'):
            anchor = deepcopy(cursor['cloud_anchor'])
            ctx['cloud_anchor'] = anchor
            if anchor.get('status') == 'pending_mapping':
                ctx['learning_ready'] = False
                ctx.pop('current_block', None)
                ctx['cloud_position_recovery'] = {'action': 'cloud.anchor.resolve', 'activity_id': aid,
                    'event_id': anchor['event_id'], 'event_sha256': anchor['event_sha256'],
                    'requires': ['current session source readiness', 'exact local block or exercise problem mapping', 'retain unfinished local gate']}
        # Legacy imports store null when a saved position has no checkpoint.
        if cursor.get('legacy') and (cursor_block is None or not get(state, 'block', cursor_block, False)):
            unresolved = bool(cursor.get('uncertainties') or cursor.get('migration_requires_reconciliation'))
            action = 'migration.cursor.map' if unresolved else 'migration.cursor.restate'
            requirements = ['resolve preserved cursor evidence'] if unresolved else ['prepared current sources', 'one actual current learner decision']
            evidence = []
            meaning = 'A new, source-backed restatement at the preserved position, not a reconstructed historical answer.'
            if cursor.get('pending_body'):
                action = 'migration.cursor.recover' if unresolved else None
                requirements = ['inspect exact preserved body and its existing recovery state; do not invent a new ambiguity']
                evidence = [['cursor', aid], ['activity', aid]]
                meaning = 'An exact retained body uses its original recovery route, not a newly written restatement.'
            elif not unresolved and activity.get('learning_mode', course.get('learning_mode')) == 'textbook':
                log = get(state, 'teaching_log', aid, False) or {}
                sequences = re.findall(r'已呈现（正典seq([1-9]\d*)），理解确认pending', cursor.get('legacy_current_section', ''))
                events = [(i, e) for i, e in entities(state, 'teaching_event').items()
                          if e.get('activity_id') == aid and str(e.get('sequence')) in sequences]
                if log.get('body') and len(events) == 1 and '当前理解确认：' in cursor.get('position', ''):
                    evidence = [['teaching_log', aid], ['teaching_event', events[0][0]], ['cursor', aid]]
                    if cursor_block is None:
                        action = None
                        requirements = ['inspect the saved question and missing checkpoint identity']
                        meaning = 'Keep the pending question for review. Recovering it requires a saved checkpoint ID.'
                    else:
                        action = 'migration.cursor.resume_comprehension'
                        requirements = ['verify exact preserved presentation and original pending question', 'prepare current source and original-body block']
                        evidence.append(['checkpoint', cursor_block])
                        meaning = 'Candidate recovery of the original unanswered interaction. The action verifies the retained body/question; it grants no next-block permission.'
            if not unresolved and activity.get('learning_mode', course.get('learning_mode')) == 'textbook':
                requirements.insert(1, 'current session scan')
            ctx['saved_position_recovery'] = {'action': action, 'activity_id': aid,
                                             'target_sha256': digest(cursor), 'position': cursor.get('position'),
                                             'requires': requirements,
                                             'inspect_evidence': evidence,
                                             'on_conflict': 'Keep the conflict and resolve only the named evidence; do not force mapping.',
                                             'meaning': meaning}
    versions = resume_versions(state, course_id, aid, session_id if same else None, (cursor_block, next_id),
                               (q['id'] for q in opened if q['holds_gate']))
    if 'student/current' in state['objects']:
        versions['student/current'] = state['objects']['student/current']['version']
    ctx['versions'] = {k: v for k, v in versions.items() if not k.startswith(('page/', 'page_head/', 'source/'))}
    for field in ('groups', 'bindings', 'handoffs', 'open_questions', 'related_activities', 'warnings', 'uncertainties'):
        if not ctx.get(field):
            ctx.pop(field, None)
    from t2ag_next.projections.resume_floor import build_resume_floor
    ctx.update(build_resume_floor(state, course_id, same_session=same, language=language))
    ctx.pop('size', None)
    encoded = json.dumps(ctx, ensure_ascii=False, sort_keys=True)
    ctx['size'] = {'characters_before_size_field': len(encoded), 'utf8_bytes_before_size_field': len(encoded.encode())}
    return ctx


def _json(value):
    return '```json\n' + json.dumps(value, ensure_ascii=False, indent=2) + '\n```\n'


def _cell(value):
    return str(value if value is not None else '—').replace('\r\n', ' ').replace('\r', '').replace('\n', ' ').replace('|', '\\|')


def _entity_title(kind, identity, data, store=None):
    if kind == 'binding':
        courses = ', '.join(data.get('course_ids', [])) or data.get('course_id', '—')
        return f'{identity} · {data.get("group_id", "—")} → {courses}'
    title = data.get('title') or data.get('name') or data.get('intent')
    if title and title != identity:
        return str(title)
    # Imported EG records sometimes retained only their ID as intent. A heading
    # is a display label, not a new goal or a mutation of the imported record.
    if kind in {'engagement', 'reading', 'group'}:
        body = original_text(store, data) if store else data.get('original_body', '')
        heading = re.search(r'^#\s+(.+?)\s*#*\s*$', body, re.MULTILINE)
        if heading:
            return heading.group(1).strip()
    return identity


def _header(title, state):
    # No revision in page text: a page's bytes change only when its content does; the manifest records revisions.
    return '# ' + f'{title}\n\n'


def _footer():
    return '\n---\n\n' + _t('> 派生阅读页 / Derived view · 以实例事务记录为准；重新生成不改变学习事实。') + '\n'


def _append_before_footer(body, extra):
    for suffix in (
        _footer(),
        '\n---\n\n' + _t('> 派生目录 · 可重新生成。仅核对元数据及文件存在性，未全量校验原件内容。') + '\n',
    ):
        if body.endswith(suffix):
            return body[:-len(suffix)].rstrip('\n') + '\n' + extra + suffix
    return body + extra


def notebook_name(kind, identity):
    """Legacy public filename helper; current layouts use notebook_paths."""
    slug = re.sub(r'[^A-Za-z0-9_-]', '_', identity)[:64] + '-' + hashlib.sha256(identity.encode()).hexdigest()[:10]
    return f'{kind}/{slug}.md'


_DOMAINS = LocalizedMap({'student': '10_学生/档案与偏好', 'reading': '10_学生/活动记录_AR/阅读', 'engagement': '10_学生/持续实践_EG', 'teacher': '20_教师/模板', 'teacher_overlay': '20_教师/个性化', 'group': '30_学习计划/课程组', 'binding': '30_学习计划/执行绑定', 'course': '40_课程'}, paths=True)
_PAGES = LocalizedMap({'memory': 'memory.md', 'skills': '50_技能与规则/README.md', 'flow_atlas': '50_技能与规则/全景流程图谱.md', 'methods': '60_复利/方法.md', 'thoughts': '60_复利/想法.md', 'keystones': '60_复利/关键推理.md', 'interfaces': '80_跨项目接口/README.md', 'curricula': '30_学习计划/培养方案/README.md', 'illustrations': '70_资料/学生插图.md'}, paths=True)
_PAGES.values.update({'changelog': '90_治理记录/changelog.md',  # under _GOVERNANCE_DIR
                      'problemlog': '90_治理记录/problemlog.md'})

_SKILL_CATEGORIES = LocalizedMap({'builtin': '内建流程', 'custom_rule': '现役规则', 'legacy_reference': '旧版参考'})
_SKILL_LEVELS = LocalizedMap({'meta': ('00_元治理', '管理规则、技能和记录的生命周期。'), 'core': ('10_核心流程', '长期保留的关键流程，修改和归档有保护要求。'), 'ordinary': ('20_常规流程', '具体可复用流程，按真实使用和反馈维护。'), None: ('未分级', '未声明或无法确定级别的条目；不是第四个保护级别。')}, levels=True)
_HISTORY_DIR = '_旧版迁移档案'
_GOVERNANCE_DIR = '90_治理记录'  # also the prefix of _PAGES changelog/problemlog
_METHOD_KINDS = LocalizedMap({'thought': '想法', 'reflection': '反思', 'pattern': '方法', 'keystone': '关键推理', 'method_use': '实际使用', 'method_feedback': '使用反馈'})
_GOVERNANCE_KINDS = LocalizedMap({'issue': '问题', 'evolution': '演进', 'adr': '架构决策', 'suggestion': '建议'})
_INTERFACE_KINDS = LocalizedMap({'external': '外部引用合同', 'external_use': '实际消费证据', 'reading_context': '阅读上下文', 'reading_receipt': '阅读回执', 'cloud_baseline': '独立课堂交换基线'})
_SKILL_TOPICS = LocalizedMap({'first-plan': '课程与计划', 'resume-source': '课堂与读源', 'feedback-save': '课堂与读源', 'source-ocr': '课堂与读源', 'anchor-contract': '课堂与读源', 'practice-hint': '练习与收尾', 'exam': '练习与收尾', 'retest': '练习与收尾', 'save-close': '练习与收尾', 'methods': '方法与复利', 'reading-practice': '阅读与实践', 'repair': '维护与治理', 'governance-history': '维护与治理', 'project-verify': '项目验证'}, paths=True)


def _skill_topic(row, state):
    """Use registered consumers, never infer a rule's role from its title."""
    from t2ag_next.guides.skills import contract_map
    if row['category'] == 'builtin':
        consumers = [row['id']]
    elif row['category'] == 'legacy_reference':
        filename = row['id'].split('/', 1)[1].removesuffix('.md') + '.md'
        consumers = next((m['consumers'] for m in contract_map() if m['legacy_contract'] == filename), [])
    else:
        rule = get(state, 'rule', row['id'].split('/', 1)[1])
        consumers = rule.get('consumer', [])
        consumers = [consumers] if isinstance(consumers, str) else consumers
        consumers = consumers if isinstance(consumers, list) else []
    topics = {_SKILL_TOPICS[c.removeprefix('builtin/')] for c in consumers
              if isinstance(c, str) and c.removeprefix('builtin/') in _SKILL_TOPICS}
    return next(iter(topics)) if len(topics) == 1 else _p('未归类')


def _negative_evidence_line(rule):
    """Negative evidence of a rule: a test reference, or a preserved old-format value (REL-030 §3.3)."""
    old = [str(rule[name]) for name in ('negative_validation_id', 'negative_evidence') if rule.get(name)]
    if old:
        return (_gov_label('**旧格式负例证据**：', '**Legacy negative evidence**: ') + ' / '.join('`' + v + '`' for v in dict.fromkeys(old))
                + _gov_label('（旧版记下的 validation 记录编号或旧接口自由文本，保留原样，未按测试引用重核）\n\n',
                             ' (a validation record ID or free text kept by an older writer; preserved as is, not rechecked as a test reference)\n\n'))
    if rule.get('negative_test_ref'):
        return (_gov_label('**负例测试引用**：', '**Negative test reference**: ') + '`' + str(rule['negative_test_ref']) + '`'
                + _gov_label('（只核格式；测试真实性由开发侧回归与发行复审负责）\n\n',
                             ' (format checked only; the development regression and release review establish it)\n\n'))
    return ''


def _skill_directory(row):
    level = row.get('protection')
    return _p('50_技能与规则/') + _SKILL_LEVELS.get(level, _SKILL_LEVELS[None])[0]


def _record_month(data):
    # Explicit event dates only. Import time, revision and record IDs do not
    # establish when a learner's observation actually happened.
    for field in ('date', 'occurred_at'):
        value = data.get(field)
        if isinstance(value, str) and re.match(r'^\d{4}-\d{2}-\d{2}(?:$|T| )', value):
            try:
                return date.fromisoformat(value[:10]).isoformat()[:7]
            except ValueError:
                pass
    return _p('未标日期')


def _activity_records(state, kind, identity):
    record_kind, owner = ('reading_note', 'reading_id') if kind == 'reading' else ('engagement_entry', 'engagement_id')
    return {i: d for i, d in entities(state, record_kind).items() if d.get(owner) == identity}


def _record_pages(state, kind, identity, parent):
    groups = {}
    for record_id, data in _activity_records(state, kind, identity).items():
        page = str(PurePosixPath(parent).parent) + _p('/记录/') + _record_month(data) + '.md'
        groups.setdefault(page, {})[record_id] = data
    return groups


def _method_directory(state, data, paths):
    from t2ag_next.domains.support import method_scope
    scoped = deepcopy(data)
    if not scoped.get('course_id') and scoped.get('activity_id'):
        activity = get(state, 'activity', scoped['activity_id'], False) or {}
        if activity.get('course_id'):
            scoped['course_id'] = activity['course_id']
    scope = method_scope(scoped)
    if scope['kind'] in {'course', 'reading'}:
        kind, identity = scope['kind'], scope['id']
        prefix = _p('课程_') if kind == 'course' else _p('阅读_')
        parent = paths.get((kind, identity))
        name = PurePosixPath(parent).parent.name if parent else _stem(identity, identity) + '-' + hashlib.sha256(identity.encode()).hexdigest()[:10]
        return _p('60_复利/') + prefix + name
    return _p('60_复利/') + (_p('全局') if scope['kind'] == 'global' else _p('待明确范围'))


def _record_anchor(kind, identity):
    return kind.replace('_', '-') + '-' + hashlib.sha256(identity.encode()).hexdigest()[:12]


def _knowledge_page(state, course_id, course, view_paths, page):
    from t2ag_next.domains.course.knowledge import course_summary
    summary = course_summary(state, course_id)
    if not summary['by_tag'] and not summary['links'] and not summary['legacy_thoughts']:
        return None
    labels = {'thought': _t('想法'), 'reflection': _t('反思'), 'pattern': _t('推理模式'), 'keystone': _t('关键推理'), 'mistake': _t('错题'),
              'question': _t('疑问'), 'checkpoint': _t('知识点'), 'block': _t('讲解块'), 'attempt': _t('作答'), 'review': _t('批改'), 'activity': _t('活动')}

    def ref(kind, identity, title=None):
        label = labels[kind] + ' · ' + str(title or identity)
        target = view_paths.get((kind, identity))
        return _link(label, target, page) if target else _cell(label)
    text = _header(_t('知识网络') + ' · ' + str(course.get('title') or course_id), state)
    text += _t('本页由课程记录与知识注记派生，不是新的事实。连边有四种来源：已有字段、正文引用、共同标签、老师记下的连边。') + '\n\n'
    sources = {'link': _t('老师连边'), 'field': _t('已有字段'), 'reference': _t('正文引用'), 'tag': _t('共同标签')}
    text += _t('连边统计：') + ', '.join(f'{sources[k]} {v}' for k, v in summary['edge_counts'].items()) + '\n\n'
    text += '## ' + _t('概念标签') + '\n\n'
    for name, members in summary['by_tag'].items():
        text += '### ' + _cell(name) + '\n\n' + ''.join('- ' + ref(m['kind'], m['id'], m['title']) + '\n' for m in members) + '\n'
    if not summary['by_tag']:
        text += _t('暂无。') + '\n\n'
    text += '## ' + _t('老师记下的连边') + '\n\n'
    if summary['links']:
        text += _t('| 从 | 到 | 理由 |') + '\n|---|---|---|\n'
        for edge in summary['links']:
            text += '| ' + ref(*edge['a']) + ' | ' + ref(*edge['b']) + ' | ' + _cell(edge['reason'].removeprefix('teacher note: ')) + ' |\n'
        text += '\n'
    else:
        text += _t('暂无。') + '\n\n'
    if summary['legacy_thoughts']:
        text += '## ' + _t('迁移想法的解析（待确认）') + '\n\n' + _t('标签、正文引用和旧路径都在读取时解析；有误请用知识注记纠正，原文不改。') + '\n\n'
        text += _t('| 想法 | 标签 | 引用 | 未解析 | 所属活动 |') + '\n|---|---|---|---|---|\n'
        for row in summary['legacy_thoughts']:
            text += ('| ' + ref('thought', row['id'], row['title'][:40]) + ' | ' + _cell(', '.join(row['tags']) or '—') + ' | '
                     + _cell(', '.join(c['token'] for c in row['cites']) or '—') + ' | ' + _cell(', '.join(row['unresolved']) or '—') + ' | '
                     + _cell(row['activity_id'] or '—') + ' |\n')
        text += '\n'
    return text + _footer()


def _method_index(rows, paths, page):
    groups = {}
    for kind, identity, data in rows:
        target = paths[(kind, identity)]
        scope = PurePosixPath(target).parent.name
        groups.setdefault(scope, []).append((kind, identity, data, target))
    text = _t('按已登记范围浏览；每条原文只有一张对象阅读页，发现或阅读不构成实际使用。\n\n')
    for scope, records in sorted(groups.items()):
        text += '### ' + _scope_label(scope) + '\n\n'
        for kind, identity, data, target in records:
            label = data.get('title') or identity
            text += '- ' + _link(label, target, page) + ' · ' + _METHOD_KINDS[kind] + '\n'
        text += '\n'
    return text if groups else _t('暂无已保存记录。\n')


def _stem(identity, title):
    ident, title = str(identity), str(title)
    if title == ident:
        name = ident
    elif re.match(r'^' + re.escape(ident) + r'[\s:：_-]+(.+)$', title):
        rest = re.sub(r'^' + re.escape(ident) + r'[\s:：_-]+', '', title).strip()
        name = ident + '_' + rest if rest else ident
    else:
        name = ident + '_' + title
    name = re.sub(r'[<>:"/\\|?*#\x00-\x1f]', '_', name).strip(' .')[:110].rstrip(' .') or 'record'
    if re.fullmatch(r'(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?', name):
        name = '_' + name
    return name


def _scope_label(scope):
    for source in ('全局', '待明确范围'):
        if scope == _p(source):
            return _t(source)
    for prefix, display in (('课程_', '课程'), ('阅读_', '阅读')):
        value = _p(prefix)
        if scope.startswith(value):
            return _t(display) + ' · ' + scope[len(value):]
    return scope


def _directory_label(directory):
    # These are known system directories, not titles inferred from user text.
    names = {
        '10_学生': '学生',
        '10_学生/档案与偏好': '档案与偏好',
        '10_学生/活动记录_AR': '活动记录 AR',
        '10_学生/活动记录_AR/阅读': '阅读',
        '10_学生/持续实践_EG': '持续实践 EG',
        '20_教师': '教师',
        '20_教师/模板': '教师模板',
        '20_教师/个性化': '个性化教学',
        '30_学习计划': '学习计划',
        '30_学习计划/培养方案': '培养方案',
        '30_学习计划/课程组': '课程组',
        '30_学习计划/执行绑定': '执行绑定',
        '40_课程': '课程',
        '40_课程/未归属': '未归属教学正文',
        '50_技能与规则': '技能与规则',
        '60_复利': '复利',
        '70_资料': '资料',
        '80_跨项目接口': '跨项目接口',
        '90_治理记录': '治理记录',
        '_旧版迁移档案': '历史原件索引',
    }
    for source, name in names.items():
        if directory == _p(source):
            if source == '40_课程':
                return _gov_label('课程', 'Courses')
            return _t(name)
    if directory.startswith(_p('40_课程') + '/') and PurePosixPath(directory).name == _p('课堂记录'):
        return _t('课堂记录')
    if str(PurePosixPath(directory).parent) == _p('60_复利'):
        return _scope_label(PurePosixPath(directory).name)
    return PurePosixPath(directory).name


def _directory_guide_key(directory):
    static = {
        _p(key): key for key in (
            '10_学生', '10_学生/档案与偏好', '10_学生/活动记录_AR', '10_学生/活动记录_AR/阅读', '10_学生/持续实践_EG',
            '20_教师', '20_教师/模板', '20_教师/个性化',
            '30_学习计划', '30_学习计划/培养方案', '30_学习计划/课程组', '30_学习计划/执行绑定',
            '40_课程', '40_课程/未归属',
            '50_技能与规则', '60_复利', '60_复利/全局', '60_复利/待明确范围',
            '70_资料', '80_跨项目接口', '90_治理记录',
            '90_治理记录/问题', '90_治理记录/changes', '90_治理记录/建议', '90_治理记录/演进', '90_治理记录/架构决策',
            '_旧版迁移档案', '_旧版迁移档案/main-40_course',
        )
    }
    if directory in static:
        return static[directory]
    leaf = PurePosixPath(directory).name
    parent = str(PurePosixPath(directory).parent)
    if directory.startswith(_p('40_课程') + '/'):
        if leaf == _p('课堂记录'):
            return '40_课程/*/课堂记录'
        if leaf == _p('历史课堂'):
            return '40_课程/*/历史课堂'
    if parent == _p('60_复利'):
        if leaf.startswith(_p('课程_')):
            return '60_复利/课程_*'
        if leaf.startswith(_p('阅读_')):
            return '60_复利/阅读_*'
    if parent == _p('70_资料'):
        if leaf.startswith(_p('课程_')):
            return '70_资料/课程_*'
        if leaf == _p('共享资料'):
            return '70_资料/共享资料'
        if leaf == _p('未归属资料'):
            return '70_资料/未归属资料'
    return None


@localized(layout_text=True)
def notebook_paths(store, state, *, language=None, layout_language=None):
    """One readable path per object, with case-insensitive collision protection."""
    candidates = {}
    for kind, directory in _DOMAINS.items():
        for identity, data in entities(state, kind).items():
            name = _stem(identity, _entity_title(kind, identity, data, store))
            candidates[(kind, identity)] = directory + '/' + name + ('/README.md' if kind in {'course', 'reading', 'engagement'} else '.md')
    for kind, label in _GOVERNANCE_KINDS.items():
        label = _p(_GOVERNANCE_KINDS.values[kind])
        for identity, data in entities(state, kind).items():
            candidates[(kind, identity)] = (_p(_GOVERNANCE_DIR) + '/' + label + '/'
                + _stem(identity, data.get('title') or identity) + '.md')
    for identity, data in entities(state, 'history').items():
        if data.get('category') == 'changelog':
            candidates[('history', identity)] = (_p(_GOVERNANCE_DIR) + '/changes/'
                + _stem(identity, identity) + '.md')
    from t2ag_next.guides.skills import list_skills
    for row in list_skills(state, language=_layout_language()):
        candidates[('skills', row['id'])] = (_skill_directory(row) + '/' + _skill_topic(row, state) + '/'
            + _p(_SKILL_CATEGORIES.values[row['category']]) + '_' + _stem(row['id'].split('/', 1)[-1], row['title']) + '.md')
    for identity, data in entities(state, 'legacy_file').items():
        if '/curricula/' in str(data.get('legacy_path', identity)):
            candidates[('original', identity)] = _p('30_学习计划/培养方案/') + _stem(PurePosixPath(identity).stem, PurePosixPath(identity).stem) + '.md'
    def disambiguate(paths):
        counts = {}
        for path in paths.values():
            counts[path.casefold()] = counts.get(path.casefold(), 0) + 1
        result = {}
        for key, path in paths.items():
            if counts[path.casefold()] > 1:
                suffix = '-' + hashlib.sha256((key[0] + '/' + key[1]).encode()).hexdigest()[:10]
                path = path.removesuffix('/README.md') + suffix + '/README.md' if path.endswith('/README.md') else path[:-3] + suffix + '.md'
            result[key] = path
        return result
    paths = disambiguate(candidates)
    saved = {identity: _relocated(path) for identity, path in saved_entity_paths(store).items()}
    for key in paths:
        paths[key] = saved.get(key[0] + '/' + key[1], paths[key])
    logs = {}
    for identity, data in entities(state, 'teaching_log').items():
        activity = get(state, 'activity', identity, False) or {}
        course_id = data.get('course_id') or activity.get('course_id')
        parent = str(PurePosixPath(paths[('course', course_id)]).parent) if ('course', course_id) in paths else _p('40_课程/未归属')
        logs[('teaching_log', identity)] = parent + _p('/教学正文/') + _stem(identity, identity) + '.md'
    paths.update(disambiguate(logs))
    classrooms = {}
    recorded_activities = {e['data'].get('activity_id') for e in state['objects'].values()
                           if e['kind'] in {'block', 'study_note', 'question', 'exercise', 'attempt'}}
    for identity, data in entities(state, 'activity').items():
        if ('course', data.get('course_id')) not in paths:
            continue
        if identity in recorded_activities:
            parent = str(PurePosixPath(paths[('course', data['course_id'])]).parent)
            classrooms[('classroom', identity)] = parent + _p('/课堂记录/') + _stem(identity, data.get('title') or identity) + '.md'
    paths.update(disambiguate(classrooms))
    methods = {}
    for kind, label in _METHOD_KINDS.items():
        label = _p(_METHOD_KINDS.values[kind])
        for identity, data in entities(state, kind).items():
            methods[(kind, identity)] = (_method_directory(state, data, paths) + '/' + label + '_'
                + _stem(identity, data.get('title') or identity) + '.md')
    paths.update(disambiguate(methods))
    # Persist identity-to-page ownership separately from display labels. New
    # labels and temporary language overrides cannot relocate existing pages.
    reserved = {value.casefold() for value in saved.values()}
    for key, value in list(paths.items()):
        identity = key[0] + '/' + key[1]
        if identity in saved:
            paths[key] = saved[identity]
        elif value.casefold() in reserved:
            suffix = '-' + hashlib.sha256(identity.encode()).hexdigest()[:10]
            paths[key] = value.removesuffix('/README.md') + suffix + '/README.md' if value.endswith('/README.md') else value[:-3] + suffix + '.md'
    return paths


# Directories renamed by a layout change. Saved page paths stay stable (including any disambiguation
# suffix) except for these prefixes, which move to their new home; both layouts are listed.
_RELOCATED_DIRECTORIES = (
    ('50_技能与规则/治理记录/', '90_治理记录/'),
    ('50_skills_and_rules/governance_records/', '90_governance_records/'),
    ('90_旧版迁移档案/', '_旧版迁移档案/'),
    ('90_legacy_archive/', '_legacy_archive/'),
)


def _relocated(path):
    for old, new in _RELOCATED_DIRECTORIES:
        if path.startswith(old):
            return new + path[len(old):]
    return path


def _link(label, target, page='README.md'):
    clean = (
        str(label)
        .replace('\r\n', ' ')
        .replace('\r', '')
        .replace('\n', ' ')
        .replace('[', '【')
        .replace(']', '】')
        .replace('|', '｜')
    )
    return '[' + clean + '](' + encode_md_link_target(target, page) + ')'


def _details(value, title=None):
    title = _t('技术记录与完整字段') if title is None else title
    return '<details>\n<summary>' + title + '</summary>\n\n' + _json(value) + '\n</details>\n'


def _legacy_display(text):
    """Display old relative links as evidence paths, never relocated navigation.

    This only formats explicitly inherited prose. Immutable originals and JSON
    details retain their exact text; generated links never pass through here.
    """
    def replace(match):
        image, label, target = match.groups()
        address = target.strip().strip('<>')
        if address.startswith(('#', '//')) or re.match(r'^[A-Za-z][A-Za-z0-9+.-]*:', address):
            return match.group(0)
        return (_t('图片：') if image else '') + label + _t('（旧路径：`') + target.replace('`', '&#96;') + _t('`）')
    # Links inside code are already plain evidence, so keep them verbatim.
    parts = re.split(r'(```[\s\S]*?```|~~~[\s\S]*?~~~|`+[^`\n]*`+)', str(text))
    for index in range(0, len(parts), 2):
        parts[index] = re.sub(r'(!?)\[([^\]\n]+)\]\(([^)\n]+)\)', replace, parts[index])
    return ''.join(parts)


def _is_legacy(data):
    return bool(data.get('legacy') or data.get('legacy_path')
                or data.get('provenance', {}).get('role') == 'legacy_record')


def _display_body(store, data):
    body = original_text(store, data)
    return _legacy_display(body) if _is_legacy(data) else body


_LABELS = LocalizedMap({'status': '状态', 'position': '真实停点', 'waiting_for': '等待', 'next_action': '下一动作', 'course_id': '课程', 'reading_id': '阅读活动', 'engagement_id': '实践', 'activity_id': '活动', 'governance': '治理归属', 'governance_source': '治理来源', 'linked_courses': '关联课程', 'course_ids': '关联课程', 'group_id': '课程组', 'scope': '适用范围', 'effect': '实际影响', 'student_text': '学生原话', 'teacher_observation': '教师观察', 'body': '已保存正文', 'text': '已保存内容', 'intent': '意图', 'note': '记录', 'verdict': '判断结果', 'rationale': '判断依据', 'owner': '拥有者', 'consumer': '消费者', 'trigger': '触发条件', 'steps': '步骤', 'method': '方法', 'prediction': '可检验预测', 'next_probe': '下一校准', 'feedback': '反馈', 'peer_system': '对端系统', 'reference_id': '引用', 'usage_rule': '使用边界', 'contract': '合同', 'peer_accessed': '是否实际访问', 'transport_status': '传输状态', 'root_cause': '根因记录', 'decision_class': '决策类别'})


def _fields(data, names):
    text = ''
    for name in names:
        value = data.get(name)
        if value is None or value == '' or value == []:
            continue
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False, indent=2)
        value = _legacy_display(value) if _is_legacy(data) else str(value)
        text += '**' + _LABELS.get(name, name) + _t('**：') + value + '\n\n'
    return text


def _records(rows, *, kind=None):
    text = ''
    for identity, data in rows.items():
        if kind:
            text += '<a id="' + _record_anchor(kind, identity) + '"></a>\n\n'
        text += '### ' + str(data.get('title') or identity) + '\n\n'
        text += _fields(data, tuple(_LABELS))
        if data.get('original_body') and not data.get('body'):
            text += (_legacy_display(data['original_body']) if _is_legacy(data) else str(data['original_body'])) + '\n\n'
        text += _details(data) + '\n'
    return text or _t('暂无已保存记录。\n')


def _reading_problem_id(activity_id, field, value):
    if not isinstance(value, str) or not value.strip():
        raise DomainError('VIEW_PROBLEM_ID', _gov_label(
            '题号字段需要非空字符串。', 'A problem ID field requires a nonempty string.'),
            {'activity_id': activity_id, 'field': field, 'actual_type': type(value).__name__, 'value': value})
    return value


def _reading_problem_ids(activity_id, field, values):
    if not isinstance(values, list):
        raise DomainError('VIEW_PROBLEM_ID', _gov_label(
            '题号顺序字段需要列表。', 'A problem ID sequence field requires a list.'),
            {'activity_id': activity_id, 'field': field, 'actual_type': type(values).__name__, 'value': values})
    for index, value in enumerate(values):
        _reading_problem_id(activity_id, f'{field}[{index}]', value)
    return values


def _exercise_reading(state, activity_id):
    """Read saved practice through its actual activity/attempt references."""
    exercise = get(state, 'exercise', activity_id, False)
    attempts = {i: d for i, d in entities(state, 'attempt').items() if d.get('activity_id') == activity_id}
    if not exercise and not attempts:
        return ''
    text = _t('\n## 习题、原答与批改\n\n阅读以下记录不构成新提交、重新评分或完成确认。\n\n')
    criterion_ids = []
    def criterion_ref(data):
        identity = data.get('criterion_id')
        if identity and identity not in criterion_ids:
            criterion_ids.append(identity)
        return (_t('判据：`') + identity + _t('`。\n\n')) if identity else _t('未登记冻结判据；不补造历史评分依据。\n\n')
    if exercise:
        text += '<a id="' + _record_anchor('exercise', activity_id) + '"></a>\n\n'
        text += _t('### 题目原序\n\n原序核验状态：') + str(exercise.get('source_order_status', 'unknown')) + _t('。\n\n')
        problems = exercise.get('problems', {})
        source_order = _reading_problem_ids(activity_id, 'exercise.source_order', exercise.get('source_order', []))
        supplemental = _reading_problem_ids(activity_id, 'exercise.supplemental_ids', exercise.get('supplemental_ids', []))
        problem_ids = _reading_problem_ids(activity_id, 'exercise.problems.keys()', list(problems))
        shown = set()
        for label, ids in ((_t('来源题目'), source_order), (_t('明确加练'), supplemental),
                           (_t('未列入上述顺序的保留题目'), problem_ids)):
            rows = [(pid, problems[pid]) for pid in ids if pid in problems and pid not in shown]
            if not rows:
                continue
            text += '#### ' + label + '\n\n'
            for pid, problem in rows:
                shown.add(pid)
                text += '**' + pid + '**\n\n' + str(problem.get('text', '')) + '\n\n' + _details(problem, _t('题目来源与完整记录'))
        sequence = _reading_problem_ids(activity_id, 'exercise.teaching_sequence', exercise.get('teaching_sequence', []))
        text += _t('\n### 教师教学安排\n\n') + (' → '.join(sequence) or _t('尚未登记。')) + '\n\n'
        if exercise.get('sequence_history'):
            text += _details(exercise['sequence_history'], _t('安排及修改理由'))
        text += criterion_ref(exercise) + _details(exercise, _t('完整习题配置'))
    reviews = entities(state, 'review')
    for attempt_id, attempt in attempts.items():
        text += '\n<a id="' + _record_anchor('attempt', attempt_id) + _t('"></a>\n\n### 学生原答 · ') + attempt_id + '\n\n'
        for index, answer in enumerate(attempt.get('answers', [])):
            problem_id = _reading_problem_id(activity_id, f'attempt/{attempt_id}.answers[{index}].problem_id',
                                             answer.get('problem_id', _t('未登记题号')))
            text += '**' + problem_id + '**\n\n' + str(answer.get('text', '')) + '\n\n'
            if answer.get('blob_refs'):
                text += _details(answer['blob_refs'], _t('原始答题附件引用'))
        text += _details(attempt.get('student'), _t('学生原答归属'))
        text += _details({'assistance': attempt.get('assistance'), 'hint_gate': attempt.get('hint_gate')}, _t('提交时的帮助与提示状态'))
        text += criterion_ref(attempt) + _details(attempt, _t('完整提交记录'))
        judgments = {rid: r for rid, r in reviews.items() if r.get('attempt_id') == attempt_id}
        superseded = {r.get('supersedes') for r in judgments.values() if r.get('supersedes')}
        for review_id, review in judgments.items():
            text += '\n<a id="' + _record_anchor('review', review_id) + _t('"></a>\n\n#### 教师批改 · ') + review_id + '\n\n'
            if review_id in superseded:
                text += _t('此判断已有后续更正；原记录继续保留。\n\n')
            if review.get('supersedes'):
                text += _t('更正原判断：`') + review['supersedes'] + _t('`。\n\n更正理由：') + str(review.get('correction_reason', _t('未登记'))) + '\n\n'
            for index, rating in enumerate(review.get('ratings', [])):
                problem_id = _reading_problem_id(activity_id, f'review/{review_id}.ratings[{index}].problem_id',
                                                 rating.get('problem_id', _t('未登记题号')))
                text += '**' + problem_id + '** · ' + str(rating.get('verdict', 'unknown')) + _t(' · 分数：') + str(rating.get('score', _t('未登记'))) + '\n\n'
                text += str(rating.get('rationale', '')) + '\n\n' + _details(rating, _t('该题判断与证据类型'))
            text += _details(review.get('teacher'), _t('教师判断归属'))
            text += criterion_ref(review) + _details(review, _t('完整批改记录'))
        from t2ag_next.projections.evidence import episode_markdown
        for answer in attempt.get('answers', []):
            if isinstance(answer.get('problem_id'), str) and answer['problem_id']:
                text += episode_markdown(state, {'kind': 'attempt', 'id': attempt_id,
                                                 'problem_id': answer['problem_id']}, _language())
    text += _t('\n### 实际引用的冻结判据\n\n')
    for criterion_id in criterion_ids:
        criterion = get(state, 'criterion', criterion_id, False)
        text += '#### ' + criterion_id + '\n\n'
        text += (str(criterion.get('rubric', '')) + '\n\n' + _details(criterion, _t('判据、分值与来源'))) if criterion else _t('该引用当前不可读取；不改用后来的判据。\n\n')
    return text


def _methods_body(state, identity, paths, page, *, as_index):
    from t2ag_next.domains.support import discover_methods
    rows = discover_methods(state, course_id=identity, include_history=True)
    uses = entities(state, 'method_use')
    if identity:
        uses = {i: d for i, d in uses.items() if d.get('course_id') == identity or
                (d.get('activity_id') and (get(state, 'activity', d['activity_id'], False) or {}).get('course_id') == identity)}
    feedback = {i: d for i, d in entities(state, 'method_feedback').items() if d.get('method_use_id') in uses}
    if as_index:
        candidates = [(r['kind'], r['id'], r) for r in rows]
        candidates.extend(('method_use', i, d) for i, d in uses.items())
        candidates.extend(('method_feedback', i, d) for i, d in feedback.items())
        index_page = paths[('course', identity)] if identity and ('course', identity) in paths else page
        return _method_index(candidates, paths, index_page)
    records = {r['kind'] + '/' + r['id']: r for r in rows}
    return (_t('原答/想法 → 反思或方法 → 实际使用 → 新证据校准。列出或阅读不是使用记录。method_state 标明当前可用、待复核或历史记录；待复核条目只给原件入口。\n\n')
            + _records(records) + _t('\n## 实际使用\n\n') + (_t('尚无实际使用记录。\n') if not uses else _records(uses))
            + ('\n## ' + ('使用后的校准证据' if _language() == 'zh' else 'Evidence after application') + '\n\n' + _records(feedback) if feedback else ''))


@localized()
def render(store, state, section='memory', identity=None, *, view_paths=None, language=None, layout_language=None, diagnostics=None):
    """Return Markdown. Original evidence is expanded only by explicit selection."""
    paths = view_paths if view_paths is not None else (
        notebook_paths(store, state) if section in {'memory', 'home', 'course', 'classroom', 'reading', 'engagement', 'skills', 'flow_atlas', 'curricula', 'changelog', 'problemlog', 'history', 'issue'} else {})
    page = paths.get((section, identity), _PAGES.get(section, 'README.md'))
    if section in {'changelog', 'problemlog'}:
        return _governance_log(store, state, section, paths, page)
    if section == 'flow_atlas':
        text = _header(_t('全景流程图谱'), state) + guide_intro('50_技能与规则/全景流程图谱')
        text += _link(_t('技能与规则'), _PAGES['skills'], page) + ' · ' + _link(_t('学习空间首页'), 'README.md', page) + '\n\n'
        text += flow_atlas_body()
        return text + _footer()
    if section == 'student':
        data = get(state, 'student', identity or 'current')
        current = {k: v for k, v in data.items() if k not in {'legacy', 'legacy_fields', 'legacy_profile_body', 'preferences_body'}}
        return (_header(_t('我的档案与学习偏好'), state) + _t('这是当前已保存的个人设置；缺项不补猜。\n\n') + _fields(current, tuple(current)) + _details(data)
                + _t('\n## 保留的档案正文\n\n') + _legacy_display(data.get('legacy_profile_body', ''))
                + _t('\n## 已保存偏好\n\n') + (_legacy_display(data.get('preferences_body', '')) if _is_legacy(data) else data.get('preferences_body', ''))
                + '\n' + _footer())
    if section in {'teacher', 'teacher_overlay'}:
        require(bool(identity), 'VIEW_ID_REQUIRED', 'Select the teacher or overlay identity.')
        data = get(state, section, identity)
        title = data.get('name', identity)
        body = data.get('template') or original_text(store, data)
        if _is_legacy(data):
            body = _legacy_display(body)
        if not body and (data.get('items') or data.get('non_overridable')):
            # A built-in shared overlay keeps its overrides and fixed rules as fields; show them as lists.
            colon = _gov_label('：', ': ')
            body = ('### ' + _gov_label('当前覆盖项', 'Current overrides') + '\n\n'
                    + ''.join(f'- {_cell(label)}{colon}{_cell(value)}\n' for label, value in data.get('items', {}).items())
                    + '\n### ' + _gov_label('不可覆盖', 'Not overridable') + '\n\n'
                    + ''.join(f'- {_cell(rule)}\n' for rule in data.get('non_overridable', [])))
        details = {k: v for k, v in data.items() if k not in {'template', 'original_body', 'legacy', 'legacy_fields', 'evidence', 'sections'}}
        return _header(_t('教师与教学偏好 · ') + title, state) + _fields(details, ('name', 'preferences', 'status')) + _t('\n## 保存的教学约定\n\n') + body + '\n\n' + _details(data) + _footer()
    if section in _METHOD_KINDS:
        require(bool(identity), 'VIEW_ID_REQUIRED', 'Select the saved method record.')
        data = get(state, section, identity)
        return (_header(_METHOD_KINDS[section] + ' · ' + str(data.get('title') or identity), state)
                + _t('这是已保存对象的阅读页；范围和实际使用以事务记录为准。\n\n')
                + _records({identity: data}) + _footer())
    if section in _GOVERNANCE_KINDS:
        require(bool(identity), 'VIEW_ID_REQUIRED', 'Select the saved governance record.')
        data = get(state, section, identity)
        body = _display_body(store, data)
        if not body:
            body = str(data.get('problem') or '')
            body = _legacy_display(body) if _is_legacy(data) else body
        text = _header(_GOVERNANCE_KINDS[section] + ' · ' + str(data.get('title') or identity), state)
        text += _t('这是已有治理对象的阅读页，阅读不产生关闭、采纳或发布授权。\n\n')
        if section == 'issue' and data.get('status') == 'legacy_resolution_claim':
            text += _t('**旧闭合主张待核**：原记录可能仍含未决子项；不等于当前已证实解决，不阻断普通学习。\n\n')
        text += _fields(data, ('status', 'scope', 'owner', 'consumer', 'root_cause', 'decision_class'))
        if section == 'issue':
            text += _issue_changes(state, identity, paths, page)
        text += _t('## 完整已保存内容\n\n') + body + '\n\n'
        text += _details(data) + '\n' + _link(_t('当前记忆'), 'memory.md', page)
        text += ' · ' + _link(_t('治理记录目录'), _p(_GOVERNANCE_DIR) + '/README.md', page) + '\n'
        return text + _footer()
    if section in {'thoughts', 'keystones'}:
        kind = 'thought' if section == 'thoughts' else 'keystone'
        rows = entities(state, kind)
        body = (_method_index([(kind, i, d) for i, d in rows.items()], paths, page)
                if view_paths is not None else _records(rows))
        return _header(_t('想法与原话') if kind == 'thought' else _t('关键推理'), state) + body + _footer()
    if section in ('memory', 'home'):
        data = home(state)
        text = _header(_t('T2AG · 当前记忆'), state)
        text += _t('学习以实际停点、来源和学生选择为依据。课程、阅读、实践、技能与复利各有入口。\n\n')
        text += _t('| 课程 | 状态 | 真实停点 | 等待 |\n|---|---|---|---|\n')
        for row in data['courses']:
            target = paths[('course', row['id'])]
            position = str(row['position'] or '—')
            if len(position) > 100:
                position = _t('迁入停点较长，请打开本课查看完整记录')
            text += ('| ' + _link(row['title'], target, page) + ' | ' + _cell(human_status(row['status']))
                     + ' | ' + _link(_cell(position), target, page) + ' | ' + _cell(human_waiting(row['waiting_for'])) + ' |\n')
        text += _t('\n## 阅读、实践与组合\n\n')
        for category in ('reading', 'engagements', 'groups', 'bindings'):
            for row in data[category]:
                kind = {'engagements': 'engagement', 'groups': 'group', 'bindings': 'binding'}.get(category, category)
                label = _entity_title(kind, row['id'], get(state, kind, row['id']), store)
                text += '- ' + _link(row['id'] + ' · ' + label, paths[(kind, row['id'])], page) + ' · ' + human_status(row.get('status')) + '\n'
        text += _t('\n## 复利与技能\n\n')
        text += _t('原答/想法 → 反思/方法 → 下一次实际使用 → 新证据校准。系统故障 → 规则 → 消费者使用 → 复发或改进。\n\n')
        text += _t('想法 ') + f"{data['methods']['thought']}" + _t(' · 反思 ') + f"{data['methods']['reflection']}" + _t(' · 方法 ') + f"{data['methods']['pattern']}" + _t(' · 关键推理 ') + f"{data['methods']['keystone']}" + _t(' · 实际使用 ') + f"{data['methods']['method_use']}" + _t('。自定义现役规则 ') + f"{data['rules']['active']}" + _t('；旧参考契约 ') + f"{data['rules']['legacy_references']}" + _t('。参考数量不代表现役技能数量。\n\n')
        text += _link(_t('技能与规则'), _PAGES['skills'], page) + ' · ' + _link(_t('全景流程图谱'), _PAGES['flow_atlas'], page) + ' · ' + _link(_t('方法与校准'), _PAGES['methods'], page) + ' · ' + _link(_t('跨项目接口'), _PAGES['interfaces'], page) + '\n\n'
        from t2ag_next.service.state_queries import working_set
        work = working_set(state, limit=None)
        text += _t('\n## 当前维护事项\n\n未完成事项由已有对象派生；列出不构成执行或发布授权。\n\n')
        # Counts and links only: each item is listed in the problem log and governance records,
        # which governance refreshes keep current. Session close also rebuilds this page.
        counts = [f'{label} · {n}' for label, n in (
            (_t('问题'), sum(row['kind'] == 'issue' for row in work['items'])),
            (_t('建议'), sum(row['kind'] == 'suggestion' for row in work['items']))) if n]
        if work['historical_total']:
            counts.append(_t('旧问题记录待核 ·') + f" {work['historical_total']}")
        text += ('; ' if _language() == 'en' else '；').join(counts) + '\n\n' if counts else _t('暂无已登记的未完成维护事项。\n\n')
        # The problem log lists issues only; evolution, decisions and suggestions are in the governance index.
        text += (_gov_label('问题见', 'Issues: ') + _link(_gov_label('问题日志', 'Problem log'), _PAGES['problemlog'], page)
                 + _gov_label('；演进讨论、架构决策与建议见', '; evolution discussions, decisions and suggestions: ')
                 + _link(_gov_label('治理目录', 'Governance index'), _p(_GOVERNANCE_DIR) + '/README.md', page) + _gov_label('。', '.'))
        if work['historical_total']:
            text += _gov_label('旧问题记录是保留的旧闭合主张，不视作当前授权或已证实解决，也不阻断普通学习。',
                               ' Historical issue records are retained legacy closure claims: neither current authorization nor verified resolution, and they do not block ordinary learning.')
        text += '\n\n'
        text += (_t('可用入口：')
                 + _link(_t('学习空间首页'), 'README.md', page) + ' · '
                 + _link(_t('课程目录'), _p('40_课程/README.md'), page) + ' · '
                 + _link(_t('档案与偏好'), _p('10_学生/README.md'), page) + ' · '
                 + _link(_t('学习计划目录'), _p('30_学习计划/README.md'), page) + ' · '
                 + _link(_t('资源目录'), _p('70_资料/README.md'), page) + '\n\n')
        text += _refresh_note()
        return text + _footer()
    if section == 'skills':
        from t2ag_next.guides.skills import list_skills, get_skill
        text = _header(_t('技能与程序性记忆'), state)
        if not identity:
            text += domain_guide('50_技能与规则')
            text += '**' + _link(_t('全景流程图谱'), _PAGES['flow_atlas'], page) + '** · ' + _link(_t('学习空间首页'), 'README.md', page) + '\n\n'
            text += _t('内建流程指导实际操作；现役规则由治理动作登记；旧版参考保留来源，**不会自动激活为规则**。\n\n')
            rows = list_skills(state, language=_language())
            text += ' · '.join(f'{label} · {sum(r["category"] == category for r in rows)}'
                               for category, label in _SKILL_CATEGORIES.items()) + '\n\n'
            text += (_t('先按元治理、核心、常规分级，再按任务主题浏览；来源与生效状态分别标明。旧版等级只描述原文，不使参考条目生效。现役规则数量只统计自定义规则，不等于产品协议和内建约束的数量。\n\n'))
            builtins = [r for r in rows if r['category'] == 'builtin']
            if builtins:
                text += '## ' + _t('14 项内建流程技能总览') + '\n\n'
                text += _t('| 技能 | 保护级别 | 入口与通道 | 触发时机 | 保护与用途说明 |') + '\n|---|---|---|---|---|\n'
                for r in builtins:
                    detail = get_skill(r['id'], state, language=_language())
                    tier = _label(_SKILL_LEVELS.get(r.get('protection'), _SKILL_LEVELS[None])[0]).split('_', 1)[-1]
                    skill_link = _link(r['title'], paths[('skills', r['id'])], page) if ('skills', r['id']) in paths else _cell(r['title'])
                    entry_lane = f"`{r.get('entry', '—')}` · `{r.get('lane', '—')}`"
                    start_text = _cell(detail.get('start', ''))
                    reason_text = _cell((r.get('protection_basis') or {}).get('reason', ''))
                    text += f"| {skill_link} | {_cell(tier)} | {entry_lane} | {start_text} | {reason_text} |\n"
                text += '\n'
            text += '## ' + _t('按保护级别与主题浏览') + '\n\n'
            for level, (label, meaning) in _SKILL_LEVELS.items():
                selected = [r for r in rows if r.get('protection') == level]
                if not selected:
                    continue
                text += '- ' + _link(_label(label), _p('50_技能与规则/') + label + '/README.md', page) + ' · ' + meaning + ' · '
                text += ' / '.join(f'{label} {sum(r["category"] == category for r in selected)}'
                                   for category, label in _SKILL_CATEGORIES.items()) + '\n'
            if any(entities(state, kind) for kind in _GOVERNANCE_KINDS):
                text += '\n' + _link(_t('问题、演进、架构决策与建议'), _p(_GOVERNANCE_DIR) + '/README.md', page) + '\n'
            return text + _footer()
        row = get_skill(identity, state, language=_language())
        text += f'## {row["title"]}\n\n'
        level_label = _label(_SKILL_LEVELS.get(row.get('protection'), _SKILL_LEVELS[None])[0]).split('_', 1)[-1]
        text += (_t('分级：') + level_label + _t(' · 来源：') + _SKILL_CATEGORIES[row['category']]
                 + _t(' · 状态：`') + row['status'] + '`\n\n')
        basis = row.get('protection_basis') or {}
        if basis.get('reason'):
            text += _t('分级依据：') + basis['reason'] + '\n\n'
        if row['category'] != 'builtin':
            data = row.get('rule') or row.get('contract') or {}
            text += (_t('仅供历史参考，不是现役规则；本页阅读不会激活它。\n\n') if row['category'] == 'legacy_reference' else _t('已登记的现役规则；发现或阅读不等于实际使用。\n\n'))
            text += _fields(data, ('owner', 'consumer', 'trigger', 'steps', 'status'))
            if row['category'] != 'legacy_reference':
                text += _negative_evidence_line(data)
            text += (_legacy_display(original_text(store, data)) if row['category'] == 'legacy_reference' else _display_body(store, data)) + '\n\n'
            return text + _details(row) + _footer()
        text += row['start'] + '\n\n'
        for n, step in enumerate(row['steps'], 1):
            text += f'{n}. {step["text"]}\n\n'
            commands = step.get('actions', []) + step.get('commands', [])
            if commands: text += _t('   入口：') + _t('、').join('`' + c + '`' for c in commands) + '\n\n'
        text += _t('完成：') + row['done'] + _t('\n\n停止：') + row['stop'] + _t('\n\n检查：') + row['checks'] + _t('\n\n返工位置：\n\n')
        for failure in row['on_failure']:
            text += '- ' + failure['when'] + ' → ' + failure['return_to'] + '\n'
        return text + _footer()
    if section == 'methods':
        return _header(_t('复利：方法与实际使用'), state) + _methods_body(state, identity, paths, page, as_index=(view_paths is not None)) + _footer()
    if section == 'curricula':
        text = _header(_t('参考培养方案'), state) + domain_guide('30_学习计划/培养方案')
        text += _t('参考方案不自动建课或改变计划；培养方案、课程组与课程不是父子进度链。\n\n')
        originals = [(key, target) for (kind, key), target in paths.items() if kind == 'original']
        for key, target in originals:
            text += '- ' + _link(PurePosixPath(key).name, target, page) + '\n'
        if not originals:
            text += _t('暂无已登记内容。\n')
        return text + _footer()
    if section == 'interfaces':
        text = _header(_t('跨项目接口'), state) + domain_guide('80_跨项目接口')
        text += _t('各系统保有自己的事实和写入权；候选、消费、回执各不相同。手机默认连接同一实例；独立云交换只在明确启用时使用。合同存在不等于对端已经连通。\n\n')
        text += _t('## 对象直达\n\n')
        has_interface_obj = False
        for kind, label in _INTERFACE_KINDS.items():
            for record_id, data in entities(state, kind).items():
                has_interface_obj = True
                target = _PAGES['interfaces'] + '#' + _record_anchor(kind, record_id)
                text += '- ' + _link(str(data.get('title') or record_id), target, page) + ' · ' + label + '\n'
        if not has_interface_obj:
            text += _t('暂无已登记内容。\n')
        text += _t('\n出现实际多个对端或合同后，按明确合同归属扩展入口；不从名称猜对端，也不先建立空容器。\n\n')
        for kind, label in _INTERFACE_KINDS.items():
            text += '## ' + label + '\n\n' + _records(entities(state, kind), kind=kind) + '\n'
        return text + _footer()
    if section == 'illustrations':
        text = _header(_t('学生插图资料'), state) + _t('图形是文档所属的教学替代品。双源为 TeX/TikZ 与 HTML/SVG，不生成 PDF，也不作为教师当前会话扫描。\n\n')
        for i, d in entities(state, 'illustration').items():
            text += '- **' + f"{d['label']}" + '** · ' + f"{d['status']}" + ' · `illustration ' + f'{i}' + _t('`；导出打开：`illustration-export ') + f'{i}' + _t(' <new-directory>`。\n')
        return text + _footer()
    if section == 'history':
        from t2ag_next.domains.course.continuity import history_index, resolve_history
        if identity:
            record = resolve_history(state, identity)
            if record['kind'] == 'history' and record['record'].get('category') == 'changelog':
                page = paths.get(('history', record['id']), page)
                return _change_page(store, state, record['id'], record['record'], paths, page)
        return _header(_t('历史与原件'), state) + _json(resolve_history(state, identity) if identity else history_index(state)) + _footer()
    if section == 'teaching-body':
        require(bool(identity), 'VIEW_ID_REQUIRED', 'Select a saved teaching block.')
        return render_teaching_body(state, identity)
    if section == 'classroom':
        activity = get(state, 'activity', identity)
        text = _header(_t('课堂记录：') + str(activity.get('title') or identity), state)
        if ('course', activity.get('course_id')) in paths:
            text += _link(_t('返回课程'), paths[('course', activity['course_id'])], page) + '\n\n'
        text += _t('以下为实际保存的课堂记录；阅读历史不构成当前读源或继续教学的许可。\n\n')
        for bid, block in entities(state, 'block').items():
            if block.get('activity_id') != identity or not (block.get('presented_in') or block.get('status') in {'presented', 'understood', 'feeling_recorded'}):
                continue
            text += '## ' + str(block.get('teacher_title') or bid) + '\n\n' + block.get('body', '') + '\n\n'
            for supplement in block.get('supplements', []):
                text += _t('### 补充解释\n\n') + supplement['body'] + '\n\n' + _details({k: v for k, v in supplement.items() if k != 'body'}, _t('补充解释来源'))
            text += _details({k: v for k, v in block.items() if k not in {'body', 'responses', 'judgments', 'feelings', 'supplements'}}, _t('教材位置与教学安排'))
            for response in block.get('responses', []):
                text += _t('\n### 学生原答 · ') + str(response.get('response_id', _t('未登记编号'))) + '\n\n' + response['answer'] + '\n\n' + _details(response, _t('原答归属与证据'))
            for judgment in block.get('judgments', []):
                rid = str(judgment.get('response_id', _t('未登记对应原答编号')))
                if judgment.get('corrects'):
                    raised = _t('学生提出') if judgment.get('initiated_by') == 'learner' else _t('老师主动')
                    text += _t('\n### 教师更正 · ') + rid + _t('（') + raised + _t('；') + _t('原判：') + str(judgment['corrects'].get('verdict', '')) + _t('）') + '\n\n'
                else:
                    text += _t('\n### 教师判断 · ') + rid + '\n\n'
                if judgment.get('latest_at_gate') is False:
                    text += _t('后来的原答取代了这一条，不作本门判定。\n\n')
                if (judgment.get('recovery') or {}).get('action') == 'comprehension.attribute_retrospective':
                    text += ('事后归属更正：判据晚于学生原答，呈现与评价为后续补存；原答和原判保留，不作独立测验证据。\n\n'
                             if _language() == 'zh' else
                             'Retrospective attribution: the criterion followed the original answer; presentation and evaluation were recorded later. The answer and verdict are retained, not independent-assessment evidence.\n\n')
                text += _fields(judgment, ('verdict', 'rationale')) + _details(judgment, _t('保留的完整判断记录'))
            from t2ag_next.projections.evidence import episode_markdown
            for response in block.get('responses', []):
                if response.get('response_id'):
                    text += episode_markdown(state, {'kind': 'block', 'id': bid,
                                                     'response_id': response['response_id']}, _language())
            if block.get('feelings'):
                text += _t('\n### 感受与疑问反馈\n\n')
                for feeling in block['feelings']:
                    text += (_t('仍有疑问') if feeling['disposition'] == 'question' else _t('已清楚')) + _t('：') + feeling['student']['text'] + '\n\n' + _details(feeling, _t('反馈归属'))
        try:
            text += _exercise_reading(state, identity)
        except DomainError as error:
            if diagnostics is None or error.code != 'VIEW_PROBLEM_ID':
                raise
            diagnostic = {**error.as_dict(), 'path': page}
            diagnostics.append(diagnostic)
            text += '\n## ' + _gov_label('习题记录生成不完整', 'Exercise records could not be rendered') + '\n\n'
            text += _json(diagnostic)
        notes = {i: d for i, d in entities(state, 'study_note').items() if d.get('activity_id') == identity}
        questions = {i: d for i, d in entities(state, 'question').items() if d.get('activity_id') == identity}
        text += _t('\n## 已保存备注\n\n') + (_records(notes) if notes else _t('暂无。\n'))
        text += _t('\n## 问题及其当前记录\n\n')
        if not questions:
            text += _t('暂无。\n')
        for qid, question in questions.items():
            text += _records({qid: question})
            for answer in question.get('answers', []):
                text += _t('\n教师答复：\n\n') + answer['text'] + '\n\n'
        return text + _footer()
    if section == 'teaching-log':
        require(bool(identity), 'VIEW_ID_REQUIRED', 'Select the retained activity teaching log.')
        data = get(state, 'teaching_log', identity)
        return _header(_t('历史教学正文：') + identity, state) + _t('这是迁入的实际教学记录，不能替代当前会话读源，也不补造掌握或许可。\n\n') + _display_body(store, data) + '\n' + _footer()
    if section == 'original':
        require(bool(identity), 'VIEW_ID_REQUIRED', 'Select the preserved original path.')
        data = get(state, 'legacy_file', identity)
        return _header(_t('历史原件：') + identity, state) + _t('以下是历史原件，不代表当前进度、许可或重新认证的教材。旧相对链接仅显示原路径；原件字节保持不变。\n\n') + _legacy_display(original_text(store, data)) + '\n' + _footer()
    if section == 'source-page':
        require(bool(identity), 'VIEW_ID_REQUIRED', 'Select a page identity.')
        p = get(state, 'page', identity)
        text = _header(_t('教材页 · PDF ') + f"{p['pdf_page_index']}" + _t(' / 书内 ') + f"{p.get('printed_page_label', _t('未知'))}", state)
        head = get(state, 'page_head', f"{p['source_id']}/{p['pdf_page_index']}", False) or {}
        if head.get('page_id') != identity:
            text += _t('历史页版本 / stale source page：不能作为当前 Scope 读源；当前页为 `') + str(head.get('page_id', 'unknown')) + _t('`。\n\n')
        if p.get('layout_critical') is not False:
            image = {'page_id': identity, 'source_id': p['source_id'], 'image_blob_sha256': p.get('render_blob_sha256'),
                     'render': ['assets', 'prewarm', p['source_id'], str(p['pdf_page_index'])]}
            if head.get('page_id') == identity:
                from t2ag_next.service.source_preparation import source_delivery_candidate
                try:
                    image['delivery'] = source_delivery_candidate(state, identity)
                except DomainError as error:
                    image['delivery'] = {'status': 'blocked', 'code': error.code}
            return text + _t('此页需要完整页图；文字不能单独证明当前会话读源。\n\n') + _json(image) + _footer()
        return text + p['verified_text'] + '\n' + _footer()
    require(section in {'course', 'reading', 'engagement', 'group', 'binding'}, 'VIEW_SECTION', 'Unknown reading surface.')
    if identity is None:
        return _header(section, state) + _json([{'id': i, 'title': d.get('title', d.get('intent')), 'status': d.get('status')} for i, d in entities(state, section).items()]) + _footer()
    data = get(state, section, identity)
    if section == 'reading':
        from t2ag_next.domains.support import reading_view
        data = reading_view(data)
    if section == 'binding':
        from t2ag_next.domains.support import binding_view
        data = binding_view(data)
    text = _header(_entity_title(section, identity, data, store), state)
    if section in {'course', 'reading', 'engagement'}:
        text += guide_intro('entity:' + section)
    if section == 'course':
        text += _link(_t('课程目录'), _p('40_课程/README.md'), page) + ' · ' + _link(_t('当前记忆'), 'memory.md', page) + '\n\n'
    text += _t('编号：`') + f'{identity}` · ' + _t('当前状态：') + human_status(data.get('status')) + '\n\n'
    if section == 'course':
        from t2ag_next.domains.course.knowledge import title_of
        from t2ag_next.domains.support import question_status
        from t2ag_next.projections.progress import course_progress, progress_markdown
        text += progress_markdown(course_progress(state, identity), _language())
        aid = data.get('current_activity_id')
        if aid:
            from t2ag_next.service.state_queries import _effective_cursor
            cursor = _effective_cursor(state, get(state, 'cursor', aid, False) or {})
            stop_view = {
                'position': cursor.get('position'),
                'waiting_for': human_waiting(cursor.get('waiting_for')) if cursor.get('waiting_for') else None,
            }
            text += _t('## 当前停点\n\n') + (_fields(stop_view, ('position', 'waiting_for')) or _t('暂无。\n\n'))
            text += _fields(cursor.get('judgement') or {}, ('verdict', 'rationale'))
        else:
            text += _t('当前没有前台活动。\n\n')
        course_acts = [(act_id, act) for act_id, act in sorted(entities(state, 'activity').items()) if act.get('course_id') == identity]
        all_blocks = entities(state, 'block')
        all_attempts = entities(state, 'attempt')
        text += '\n## ' + _t('课堂与练习活动总览') + '\n\n'
        if course_acts:
            text += _t('| 活动编号 | 标题 | 类型 | 状态 | 进度 | 阅读入口 |') + '\n|---|---|---|---|---|---|\n'
            for act_id, act in course_acts:
                act_title = str(act.get('title') or act_id)
                ex = get(state, 'exercise', act_id, False)
                act_kind = str(act.get('activity_type') or act.get('kind') or act.get('type') or ('exercise' if ex else 'lesson'))
                act_status = human_status(act.get('status') or ('active' if act_id == aid else 'recorded'))
                blocks_here = [b for b in all_blocks.values() if b.get('activity_id') == act_id]
                covered_here = sum(1 for b in blocks_here if b.get('coverage') == 'covered' or b.get('status') in {'understood', 'feeling_recorded'})
                if act_kind == 'lesson' and blocks_here:
                    prog_str = _gov_label(f'小节 {covered_here}/{len(blocks_here)}', f'Blocks {covered_here}/{len(blocks_here)}')
                elif ex:
                    probs_n = len(ex.get('problems') or {})
                    att_n = sum(1 for a in all_attempts.values() if a.get('activity_id') == act_id)
                    prog_str = _gov_label(f'习题 {probs_n} · 提交 {att_n}', f'Problems {probs_n} · Attempts {att_n}')
                elif blocks_here:
                    prog_str = _gov_label(f'小节 {covered_here}/{len(blocks_here)}', f'Blocks {covered_here}/{len(blocks_here)}')
                else:
                    prog_str = '—'
                if ('classroom', act_id) in paths:
                    entry_cell = _link(_gov_label('课堂记录', 'Classroom record'), paths[('classroom', act_id)], page)
                elif ('teaching_log', act_id) in paths:
                    entry_cell = _link(_gov_label('教学正文', 'Teaching body'), paths[('teaching_log', act_id)], page)
                else:
                    entry_cell = '—'
                text += f"| `{_cell(act_id)}` | {_cell(act_title)} | `{_cell(act_kind)}` | {_cell(act_status)} | {_cell(prog_str)} | {entry_cell} |\n"
            text += '\n'
        else:
            text += _t('本课尚未登记课堂或习题活动。\n')
        text += _t('\n## 已讲正文\n\n')
        has_taught_items = False
        for log_id, log in entities(state, 'teaching_log').items():
            if log.get('course_id') == identity:
                has_taught_items = True
                text += '- ' + _link(_t('保留的历史正文 · ') + log_id, paths[('teaching_log', log_id)], page) + _t('，直接读取：`read teaching-log ') + f'{log_id}' + _t('`。\n')
        if has_taught_items:
            text += '\n'
        for (kind, activity_id), target in paths.items():
            if kind == 'classroom' and get(state, 'activity', activity_id)['course_id'] == identity:
                has_taught_items = True
                activity = get(state, 'activity', activity_id)
                text += '- ' + _link(str(activity.get('title') or activity_id), target, page) + '\n'
        if not has_taught_items:
            text += _t('暂无已保存记录。\n')
        from t2ag_next.projections.comprehension_ruler import course_comprehension_profile, render_comprehension_section
        comp_profile = course_comprehension_profile(state, identity, language=_language(), instance=store.root)
        text += '\n' + render_comprehension_section(comp_profile, language=_language()) + '\n'
        open_mistakes = [(mid, m) for mid, m in sorted(entities(state, 'mistake').items())
                         if m.get('course_id') == identity and m.get('status') in {'active', 'aged', 'maintenance', 'open'}]
        open_questions = []
        for qid, q in sorted(entities(state, 'question').items()):
            q_course = q.get('course_id') or ((get(state, 'activity', q['activity_id'], False) or {}).get('course_id') if q.get('activity_id') else None)
            if q_course == identity and question_status(state, qid) not in {'closed', 'merged'}:
                open_questions.append((qid, q, question_status(state, qid)))
        text += '\n## ' + _t('错题与待答问题') + '\n\n'
        text += _t('错题归属「纠错衰减回路」（连续 3 次独立做对转入维护抽查）；未闭疑问归属「流量台账部件」（答疑消除阻塞后结算入理解或复利方法）。') + '\n\n'
        if not open_mistakes and not open_questions:
            text += _t('本课暂无待复测错题与未关闭问题。\n')
        if open_mistakes:
            text += '### ' + _t('待复测错题') + f' · {len(open_mistakes)}\n\n'
            for mid, m in open_mistakes:
                text += '- **' + _cell(title_of('mistake', mid, m)) + '** · ' + human_status(m.get('status')) + '\n'
            text += '\n'
        if open_questions:
            text += '### ' + _t('待答与未闭问题') + f' · {len(open_questions)}\n\n'
            for qid, q, q_stat in open_questions:
                q_title = title_of('question', qid, q)
                q_act = q.get('activity_id')
                q_display = _link(q_title, paths[('classroom', q_act)], page) if q_act and ('classroom', q_act) in paths else _cell(q_title)
                text += '- ' + q_display + ' · ' + human_status(q_stat) + '\n'
            text += '\n'
        contract = course_contract(store, data, state)
        contract_body = contract.get('body', '')
        if contract.get('role') == 'inherited_course_declaration_not_current_progress':
            contract_body = re.sub(r'\A---\r?\n.*?\r?\n---\r?\n', '', contract_body, flags=re.S)
            contract_body = re.sub(r'\A#\s+', '### ', contract_body)
            contract_body = _legacy_display(contract_body)
        text += _t('\n## 课程学习契约\n\n')
        if contract.get('role') == 'accepted_initial_plan_not_current_progress':
            text += _t('以下是已确认的开课计划；当前进度与后续变更以相应记录为准。\n\n')
        text += contract_body or _t('尚无可读取的已确认契约。\n')
        from t2ag_next.service.state_queries import related_activities
        related = related_activities(state, identity)
        if related:
            text += _t('\n## 关联阅读与实践\n\n这些关系不转移课程进度或实践事实的拥有权。\n\n')
            for row in related:
                label = row['id'] + ' · ' + _entity_title(row['kind'], row['id'], get(state, row['kind'], row['id']), store)
                text += '- ' + _link(label, paths[(row['kind'], row['id'])], page)
                text += _t(' · 升级关联存在冲突，需核对原记录\n') if row['relationship'] == 'unresolved_upgrade' else '\n'
        course_questions = {i: q for i, q in entities(state, 'question').items() if q.get('course_id') == identity and not q.get('activity_id')}
        if course_questions:
            text += _t('\n## 课程问题\n\n')
            for qid, question in course_questions.items():
                text += '### ' + str(question.get('title') or qid) + '\n\n'
                text += _fields(question, ('status', 'text'))
                for answer in question.get('answers', []):
                    text += _t('\n教师答复：\n\n') + answer['text'] + '\n\n'
        text += _t('\n## 反思、方法与关键推理\n\n') + _methods_body(state, identity, paths, page, as_index=True)
        figures = [(i, d) for i, d in entities(state, 'illustration').items() if d['source_id'] in data.get('source_ids', [])]
        if figures:
            text += _t('\n## 学生插图资料\n\n')
            for i, d in figures:
                text += '- ' + f"{d['label']}" + ' · ' + human_status(d.get('status')) + ' · `illustration-export ' + f'{i}' + _t(' <new-directory>`（TeX＋HTML，不算当前读源）。\n')
        notes_for_aid = [note for note in entities(state, 'study_note').values() if aid and note.get('activity_id') == aid]
        if notes_for_aid:
            text += _t('\n## 已保存的课堂备注（按记录保留，含历史状态）\n\n')
            if len(notes_for_aid) > 3:
                earlier = notes_for_aid[:-2]
                recent = notes_for_aid[-2:]
                for note in recent:
                    text += '\n' + str(note.get('body', note.get('note', ''))) + '\n'
                summary_label = _t('展开查看早期课堂与维护过程备注（共 ') + str(len(earlier)) + _t(' 条）')
                text += '\n<details>\n<summary>' + summary_label + '</summary>\n'
                for note in earlier:
                    text += '\n' + str(note.get('body', note.get('note', ''))) + '\n'
                text += '\n</details>\n'
            else:
                for note in notes_for_aid:
                    text += '\n' + str(note.get('body', note.get('note', ''))) + '\n'
        return text + _footer()
    text += _fields(data, ('intent', 'governance', 'governance_source', 'linked_courses', 'group_id', 'course_ids'))
    if section in {'reading', 'engagement'}:
        targets = set(data.get('linked_courses') or [])
        conflict = data.get('relationship_conflict')
        if section == 'reading':
            if conflict:
                text += _t('**升级关联冲突**：保留两个声称的课程，未选定一个作为真相。\n\n') + _details(conflict, _t('冲突原值'))
                targets.update(conflict.values())
            elif data.get('upgraded_to_course'):
                targets.add(data['upgraded_to_course'])
                text += _t('**升级目标**：') + str(data['upgraded_to_course']) + '\n\n'
            text += _fields(data, ('scope',))
            from t2ag_next.domains.compounding import recovery
            text += render_compounding(recovery(state, reading_id=identity))
        if targets:
            text += _t('关联课程（各课独立保存进度）：')
            text += _t('、').join(_link(course_id, paths[('course', course_id)], page)
                if ('course', course_id) in paths else _cell(course_id) + _t('（当前未登记）')
                for course_id in sorted(targets)) + '\n\n'
    if section == 'group':
        text += _t('课程组管理组合与时间安排，课程自己拥有学习进度；组外 ongoing 课程可以存在。\n\n')
        from t2ag_next.domains.groups.planning import plan_view
        from t2ag_next.service.state_queries import _group_display_day
        day, clock_basis = _group_display_day(get(state, 'student', 'current', False) or {})
        parameters = plan_view(data, day)
        parameters['display_date_basis'] = clock_basis
        text += _t('## 当前与待生效约定\n\n') + _json(parameters)
    if section == 'binding':
        text += _t('绑定描述执行关系，不拥有课程正文或进度。\n\n')
    text += _t('\n## 持久原文与边界\n\n') + _display_body(store, data)
    records = _activity_records(state, section, identity) if section in {'reading', 'engagement'} else {}
    if records:
        text += _t('\n## 已保存记录\n\n')
        if view_paths is None:
            text += _records(records)
        else:
            text += _t('按记录自身明确日期分月；没有日期的内容保留在未标日期，不用导入时间推断。\n\n')
            for target, rows in sorted(_record_pages(state, section, identity, page).items()):
                text += '- ' + _link(_label(PurePosixPath(target).stem), target, page) + ' · ' + f'{len(rows)}' + _t(' 条记录\n')
    if section == 'engagement' and get(state, 'vocabulary', identity, False):
        from t2ag_next.domains.student.vocabulary import summary
        vocabulary = summary(state, identity)
        brief = {k: vocabulary[k] for k in ('word_count', 'settled_count', 'root_lesson_count', 'goals', 'goal_progress', 'statistics_as_of', 'unresolved_root_refs')}
        brief['root_count'] = len(vocabulary['roots'])
        text += _t('\n## 生词与词根\n\n生词 ') + f"{brief['word_count']}" + _t(' · 已安放 ') + f"{brief['settled_count']}" + _t(' · 词根 ') + f"{brief['root_count']}" + _t(' · 词根课 ') + f"{brief['root_lesson_count']}" + '\n\n' + _details(brief) + _t('\n搜索、词根家族与卡片：`vocabulary summary ') + identity + _t(' --query <word-or-root>`。完整可读页面：`vocabulary page ') + identity + _t(' --output <new.html>`。\n')
    if section == 'reading' and view_paths is not None:
        from t2ag_next.projections.catalog import preserved_user_sidecars
        sidecars = preserved_user_sidecars(store.root, state, language=_language()).get(identity, [])
        if sidecars:
            text += '\n## ' + _gov_label('长篇阅读批注（学生手写旁路）', 'Long-form reading annotations (learner sidecars)') + '\n\n'
            for row in sidecars:
                text += '- ' + _link(row['name'], row['path'], page) + f" · `{row['bytes']} B`\n"
    return text + '\n' + _details(data) + _footer()


def render_compounding(cues):
    """Readable bounded cues, without expanding evidence bodies or private solutions."""
    english = _language() == 'en'
    labels = {'methods': 'Methods' if english else '可用方法', 'uses': 'Recent actual uses' if english else '近期实际使用',
              'calibration': 'Awaiting calibration' if english else '待校准', 'retests': 'Retest reminders' if english else '复测提醒'}
    names = {'body': 'Reflection' if english else '反思', 'trigger': 'Trigger' if english else '触发条件',
             'stop_signal': 'Stop signal' if english else '停止信号', 'replacement_action': 'Replacement action' if english else '替代动作',
             'training_plan': 'Training' if english else '训练办法', 'next_probe': 'Next probe' if english else '下一验证',
             'effect': 'Actual effect' if english else '实际影响', 'claim': 'Attributed claim' if english else '记录中的判断',
             'testable_prediction': 'Prediction' if english else '待验证预测'}
    text = '\n## ' + ('Compounding cues for this activity' if english else '本次活动的复利线索') + '\n\n'
    text += ('Selected by recorded scope. Reading is not application, evidence confirmation, or permission to advance.\n\n' if english else
             '按已登记范围选择；读取不等于实际使用、证据成立或继续学习的许可。\n\n')
    if cues['cue_policy'] == 'pointers_only_during_independent_work':
        text += ('Independent work is pending; tactic and probe text is withheld.\n\n' if english else '独立作答尚在进行；暂只给记录入口，不展开方法和验证内容。\n\n')
    for name, label in labels.items():
        packet = cues[name]
        text += '### ' + label + ' · ' + str(packet['total']) + '\n\n'
        for row in packet['items']:
            status = row.get('calibration_state') or row.get('method_status') or row.get('status') or 'recorded'
            text += '- `' + row['id'] + '` · ' + status + ' · `inspect ' + ' '.join(row['inspect']) + '`\n'
            for field, title in names.items():
                if row.get(field):
                    text += '  - ' + title + ': ' + row[field].replace('\n', '\n    ') + '\n'
            if row.get('unavailable_reason'):
                text += '  - ' + ('Unavailable for use: ' if english else '暂不可使用：') + row['unavailable_reason'] + '\n'
            if row.get('method_available_now') is False:
                text += '  - ' + ('Historical application; this method is unavailable for new use.\n' if english else '历史使用记录；该方法当前不可再次使用。\n')
            feedback = row.get('latest_feedback')
            if feedback:
                text += '  - ' + ('Latest feedback: ' if english else '最新校准：') + str(feedback['outcome']) + '\n'
                for field in ('observation', 'next_probe'):
                    if feedback.get(field):
                        text += '    ' + feedback[field].replace('\n', '\n    ') + '\n'
            if row.get('truncated_fields'):
                text += '  - ' + ('Text shortened; inspect the saved record.\n' if english else '文本已缩短；完整内容见记录入口。\n')
        if packet['omitted']:
            text += '\n' + ('Additional records: ' if english else '另有记录：') + str(packet['omitted']) + '\n'
        text += '\n'
    return text + ('Full scoped expansion: ' if english else '展开本范围全部线索：') + '`' + ' '.join(cues['expansion']) + '`\n\n'


def verification(instance, course_id, anchor, goal=None):
    """Read longitudinal evidence and its ledger head from exactly one snapshot."""
    from t2ag_next.domains.course.knowledge_verification import knowledge_verification
    snapshot = Journal(instance).read_snapshot()
    get(snapshot['state'], 'course', course_id)
    return {'read_only': True, **knowledge_verification(snapshot['state'], course_id, anchor, goal,
                                                      snapshot=snapshot['basis'])}


def read(instance, section='memory', identity=None, *, language=None, sub_ref=None, as_of=None, stream=None,
         exercise_mode=None):
    store = Journal(instance)
    governance_sections = {'memory', 'continuation', 'history', 'changelog', 'problemlog', 'issue', 'evolution', 'adr', 'suggestion', 'skills', 'rule'}
    if section == 'history' and stream is not None:
        store = Journal(instance, stream=stream)
        state = store.read_state()
    elif section in governance_sections:
        from t2ag_next.service.context import display_snapshot_locked
        with store._lock():
            state = display_snapshot_locked(store, store._read_locked()[0])
    else:
        state = store.read_state()
    if section == 'host-profile':
        from t2ag_next.projections.host_memory_bridge import render_host_profile
        return {'format': 'markdown', 'revision': state['revision'], 'body': render_host_profile(state)}
    if section == 'doctor-semantics':
        from t2ag_next.service.doctor import doctor_semantics
        lang = resolve_language(state, language)['language']
        value = doctor_semantics(identity, language=lang)
        return {'format': 'json', 'revision': state['revision'], 'section': section,
                'display_language': resolve_language(state, language),
                'body': json.dumps(value, ensure_ascii=False, sort_keys=True)}
    if section == 'comprehension-depth':
        from t2ag_next.projections.comprehension_ruler import course_comprehension_profile
        from t2ag_next.service.state_queries import resolve
        require(bool(identity), 'READ_IDENTITY', 'Name the course.')
        course_id, _ = resolve(state, 'course', identity)
        lang = resolve_language(state, language)['language']
        value = course_comprehension_profile(state, course_id, language=lang, instance=instance)
        return {'format': 'json', 'revision': state['revision'], 'section': section,
                'display_language': resolve_language(state, language),
                'body': json.dumps(value, ensure_ascii=False, sort_keys=True)}
    if section == 'dialogue':
        from t2ag_next.projections.dialogue_export import _render_entries
        require(bool(identity), 'READ_IDENTITY', 'Name the dialogue.')
        dialogue = get(state, 'dialogue', identity)
        return {'format': 'markdown', 'revision': state['revision'],
                'body': '# ' + str(identity) + '\n\n' + _render_entries(dialogue)}
    if section == 'rhythm':
        from t2ag_next.domains.groups.planning import rhythm_navigation
        value = rhythm_navigation(state, as_of=as_of or date.today().isoformat(), course_id=identity)
        return {'format': 'json', 'revision': state['revision'], 'section': section,
                'body': json.dumps(value, ensure_ascii=False, sort_keys=True)}
    if section == 'token-efficiency':
        from t2ag_next.core.instance_layout import registered_stream_paths
        from t2ag_next.projections.token_efficiency import token_efficiency
        with store._lock():
            state = store._read_locked()[0]
            path = registered_stream_paths(instance, include_missing=True).get('telemetry')
            rows = [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()] if (path and path.is_file()) else []
        confirmed = {identity: {'teaching_mode': data.get('teaching_mode'),
                                'difficulty': data.get('difficulty'), 'length': len(data.get('body', '')),
                                'assistance': data.get('assistance')}
                     for identity, data in entities(state, 'block').items() if data.get('coverage') == 'covered'}
        sessions = {
            'session_ids': sorted(entities(state, 'session')),
            'block_sessions': {
                identity: data.get('presented_in')
                for identity, data in entities(state, 'block').items()
                if data.get('presented_in')
            },
        }
        value = token_efficiency(rows, confirmed_blocks=confirmed, sessions=sessions)
        return {'format': 'json', 'revision': state['revision'], 'section': section,
                'body': json.dumps(value, ensure_ascii=False, sort_keys=True)}
    if section == 'preparation-dependencies':
        from t2ag_next.service.preparation_dependencies import prepare_dependencies
        require(bool(identity), 'READ_IDENTITY', 'Name a lesson activity.')
        return prepare_dependencies(state, identity)
    if section == 'slice':
        from t2ag_next.service.prepare_slice import prepare_slice
        require(isinstance(identity, str) and '/' in identity, 'READ_IDENTITY', 'Name a kind/identity anchor.')
        kind, anchor_id = identity.split('/', 1)
        anchor = {'anchor_kind': kind, 'anchor_id': anchor_id}
        if sub_ref is not None:
            anchor['sub_ref'] = sub_ref
        return prepare_slice(state, anchor)
    if section == 'continuation':
        require(bool(identity), 'READ_IDENTITY', 'Name the course.')
        from t2ag_next.service.state_queries import resolve
        identity, _ = resolve(state, 'course', identity)
        value = continuation(state, store, identity, exercise_mode=exercise_mode)
        return {'format': 'json', 'revision': state['revision'], 'section': section,
                'stream_revisions': state.get('stream_revisions', {'transactions': state['revision']}),
                'body': json.dumps(value, ensure_ascii=False, sort_keys=True)}
    if section in ('progress', 'learning-evidence', 'retest-executions'):
        require(bool(identity), 'READ_IDENTITY', 'Name the course or activity for this reading surface.')
        if section == 'progress':
            from t2ag_next.projections.progress import course_progress
            value = course_progress(state, identity)
        elif section == 'learning-evidence':
            from t2ag_next.domains.course.episode_evidence import activity_records
            from t2ag_next.domains.course.exercise_continuation import decide
            from t2ag_next.domains.course.retests import credits_for_episode
            get(state, 'activity', identity)
            records = list(activity_records(state, identity))
            value = {'activity_id': identity, 'episodes': [
                {**row, 'formal_credits': credits_for_episode(state, row['episode'], observed=row)}
                for row in records]}
            decision = decide(state, identity, mode=exercise_mode, records=records)
            if decision:
                value['exercise_continuation'] = decision
        else:
            from t2ag_next.domains.course.retests import execution_view
            get(state, 'course', identity)
            value = {'course_id': identity, 'executions': [execution_view(state, row['id'])
                     for row in state['objects'].values() if row['kind'] == 'retest_plan'
                     and row['data'].get('course_id') == identity]}
        return {'format': 'json', 'revision': state['revision'], 'section': section,
                'display_language': resolve_language(state, language),
                'body': json.dumps(value, ensure_ascii=False, sort_keys=True)}
    if section in ('presentation', 'compounding-text', 'learner-preferences'):
        # DEV13c-5 ◆c: the on-demand parts of resume, read-only and unchanged.
        if section == 'learner-preferences':
            student = get(state, 'student', 'current', False) or {}
            body = student.get('preferences_body') if isinstance(student.get('preferences_body'), str) else student.get('preferences')
            value = _preferences_for_teaching(body) if isinstance(body, str) else None
        else:
            require(bool(identity), 'READ_IDENTITY', 'Name the course.')
            course = {**get(state, 'course', identity), 'id': identity}
            if section == 'presentation':
                value = presentation_full(state, course)
            else:
                aid = course.get('current_activity_id')
                cursor_block = (get(state, 'cursor', aid, False) or {}).get('block_id') if aid else None
                value = compounding_text_full(state, course, aid, cursor_block if cursor_block and get(state, 'block', cursor_block, False) else None)
        return {'format': 'json', 'revision': state['revision'], 'section': section,
                'body': json.dumps(value, ensure_ascii=False, sort_keys=True)}
    result = {'format': 'markdown', 'revision': state['revision'], 'display_language': resolve_language(state, language),
              'body': render(store, state, section, identity, language=language)}
    if 'stream_revisions' in state:
        result['stream_revisions'] = state['stream_revisions']
    if section == 'reading' and identity:
        from t2ag_next.domains.compounding import recovery
        result['compounding'] = recovery(state, reading_id=identity)
    return result


def classroom_history_files(store, state, paths):
    """Expose retained course evidence without creating another progress store."""
    courses = entities(state, 'course')
    selected = []
    excluded = {'_cache', '.cache', '__pycache__', '_templates', 'templates', '_shared', 'shared'}
    text_types = {'.md', '.txt', '.json', '.jsonl', '.csv', '.py', '.cpp', '.c', '.h', '.hpp',
                  '.tex', '.html', '.htm', '.css', '.js', '.ps1', '.yaml', '.yml', '.toml'}
    view_root = store.root if store.path != store.root else store.root / 'derived' / 'notebook'
    for identity, data in sorted(entities(state, 'legacy_file').items()):
        old_path = str(data.get('legacy_path', ''))
        parts = PurePosixPath(old_path).parts
        if len(parts) < 4 or parts[:2] != ('main', '40_course') or parts[2] not in courses:
            continue
        relative = parts[3:]
        if any(part in excluded or part in {'.', '..'} for part in relative):
            continue
        if relative[0] == 'book' and not ('illustrations' in relative and PurePosixPath(old_path).suffix.lower() in {'.html', '.tex'}):
            continue
        course_id = parts[2]
        directory = str(PurePosixPath(paths[('course', course_id)]).parent) + _p('/历史课堂')
        # Keep ordinary historical filenames readable. Only supplement
        # snapshots and actual filename collisions need a distinguishing tag.
        safe_parts = [_stem(part, part) for part in relative]
        leaf = safe_parts[-1]
        if not leaf.lower().endswith('.md'):
            leaf += '.md'
        if data.get('preservation_role') == 'post_import_snapshot':
            date = re.search(r'@(\d{8})-', identity)
            tag = _p('补存_') + (date.group(1) + '_' if date else '') + str(data.get('blob_sha256', ''))[:8]
            leaf = leaf[:-3] + '_' + tag + '.md'
        page = directory + _p('/原件/') + '/'.join([*safe_parts[:-1], leaf])
        selected.append({'id': identity, 'data': data, 'course_id': course_id,
                         'relative': '/'.join(relative), 'directory': directory, 'page': page})
    counts = {}
    for row in selected:
        key = row['page'].casefold()
        counts[key] = counts.get(key, 0) + 1
    for row in selected:
        if counts[row['page'].casefold()] > 1:
            tag = hashlib.sha256(row['id'].encode()).hexdigest()[:8]
            row['page'] = row['page'][:-3] + _p('_快照_') + tag + '.md'
    files, original_paths, indexes = {}, {}, {}
    log_bodies = {}
    for identity, data in entities(state, 'teaching_log').items():
        activity = get(state, 'activity', identity, False) or {}
        course_id = data.get('course_id') or activity.get('course_id')
        if course_id in courses and ('teaching_log', identity) in paths:
            log_bodies.setdefault(course_id, []).append((original_text(store, data), paths[('teaching_log', identity)]))
    grouped = {}
    for row in selected:
        data, page = row['data'], row['page']
        sha = data.get('blob_sha256')
        require(isinstance(sha, str) and re.fullmatch(r'[0-9a-f]{64}', sha),
                'HISTORY_BLOB', 'A classroom historical original needs a valid retained blob identity.')
        suffix = PurePosixPath(row['relative']).suffix.lower()
        body = None
        if suffix in text_types:
            raw = store.read_blob(sha)
            try:
                body = raw.decode('utf-8-sig')
            except UnicodeDecodeError:
                pass  # Preserve non-UTF-8 bytes through the explicit original link.
        matching_log = next((target for text, target in log_bodies.get(row['course_id'], [])
                             if body is not None and suffix == '.md' and body == text), None)
        row['reuse'] = bool(matching_log)
        if matching_log:
            row['page'] = matching_log
        else:
            post_import = data.get('preservation_role') == 'post_import_snapshot'
            text = _header(_t('历史课堂原件 · ') + row['relative'], state) + guide_intro('40_课程/*/历史课堂原件')
            text += (_t('**补存历史快照**：保留迁入后旧侧的原件版本；不覆盖原登记、当前课程或停点。\n\n')
                     if post_import else _t('这是保留的历史证据；浏览不产生当前讲授、掌握或授权。\n\n'))
            text += _t('- 旧路径：`') + str(data['legacy_path']) + '`\n'
            text += _t('- 来源快照：`') + str(data.get('snapshot_id', _t('未登记'))) + '`\n'
            text += _t('- 来源命名空间：`') + str(data.get('source_namespace', _t('未登记'))) + '`\n'
            text += _t('- 原件字节：') + str(data.get('bytes', _t('未登记'))) + _t(' · SHA-256：`') + sha + '`\n'
            blob_path = os.path.relpath(store.path / 'blobs' / sha, view_root).replace('\\', '/')
            text += '- ' + _link(_t('保留原件（查看或另存，不自动执行）'), blob_path, page) + '\n\n'
            text += _link(_t('本课历史目录'), row['directory'] + '/README.md', page) + ' · '
            text += _link(_t('当前课程'), paths[('course', row['course_id'])], page) + '\n\n'
            if body is None:
                text += _t('此项是图片、二进制附件或无法按 UTF-8 展示的文本。使用上方原件入口查看或另存；本页不执行、编译或推测其内容。\n')
                text += _t('\n需要带原扩展名的文件时，在运行时显式导出到一个新的文件路径：\n\n')
                text += f'```text\npython -m t2ag_next --instance "{store.root}" evidence {sha} --output "<new-directory>/{PurePosixPath(row["relative"]).name}"\n```\n'
            elif suffix == '.md':
                text += _t('## 完整保留正文\n\n') + _legacy_display(body) + '\n'
            else:
                # Fence longer than any backtick run in the source; HTML and
                # code remain visible source rather than executable content.
                fence = '`' * max(3, 1 + max((len(m.group()) for m in re.finditer(r'`+', body)), default=0))
                text += _t('## 完整保留文本（不执行）\n\n') + fence + 'text\n' + body + '\n' + fence + '\n'
            files[page] = text + _footer()
        original_paths[row['id']] = row['page']
        grouped.setdefault(row['course_id'], []).append(row)
    labels = {'lessons': _t('课堂与讲授'), 'exercises': _t('习题、原答与批改'), '_exam': _t('历史考核'), 'book': _t('课堂插图源')}
    for course_id, rows in grouped.items():
        index = rows[0]['directory'] + '/README.md'
        indexes[course_id] = index
        text = _header(_t('历史课堂 · ') + _entity_title('course', course_id, courses[course_id]), state)
        text += domain_guide('40_课程/*/历史课堂')
        text += _t('这里保留 ') + f'{len(rows)}' + _t(' 条历史原件登记，按原路径分类。相同旧路径可以有多个快照；补存不覆盖原登记或当前进度。\n\n')
        text += _link(_t('当前课程与停点'), paths[('course', course_id)], index) + ' · '
        text += _link(_t('全部来源身份与快照'), _p(_HISTORY_DIR) + '/legacy-map.json', index) + '\n\n'
        categories = {}
        for row in rows:
            category = labels.get(row['relative'].split('/')[0], _t('课程记录与历史'))
            categories.setdefault(category, []).append(row)
        for category, records in categories.items():
            text += '## ' + category + '\n\n'
            text += _t('| 原相对路径 | 快照 | 阅读入口 |\n|---|---|---|\n')
            for row in records:
                d = row['data']
                role = _t('**补存历史快照**') if d.get('preservation_role') == 'post_import_snapshot' else _t('原导入快照')
                role += ' · `' + str(d.get('snapshot_id', _t('未登记')))[:12] + '`'
                label = _t('相同全文：复用教学正文（已逐字核对）') if row['reuse'] else _t('查看完整原件')
                text += '| ' + _cell(row['relative']) + ' | ' + role + ' | ' + _link(label, row['page'], index) + ' |\n'
            text += '\n'
        files[index] = text + _footer()
    return files, original_paths, indexes


@localized()
def notebook_files(store, state, *, language=None, layout_language=None, diagnostics=None):
    paths = notebook_paths(store, state)
    files = {path: render(store, state, section, view_paths=paths) for section, path in _PAGES.items()}
    view_paths = dict(paths)
    for (kind, identity), path in paths.items():
        section = 'teaching-log' if kind == 'teaching_log' else kind
        files[path] = render(store, state, section, identity, view_paths=paths, diagnostics=diagnostics)
    incomplete = {row['path']: row['details']['activity_id'] for row in diagnostics or ()}
    from t2ag_next.guides.skills import contract_map, get_skill, list_skills
    skill_rows = list_skills(state, language=_language())
    c_map = contract_map()
    topic_guide_keys = {
        _p(zh_t): 'topic:' + zh_t
        for zh_t in ('课程与计划', '课堂与读源', '练习与收尾', '方法与复利', '阅读与实践', '维护与治理', '项目验证', '未归类')
    }
    for level, (label, meaning) in _SKILL_LEVELS.items():
        rows = [row for row in skill_rows if row.get('protection') == level]
        if not rows:
            continue
        page = _p('50_技能与规则/') + label + '/README.md'
        body = _header(_label(label).split('_', 1)[-1], state)
        body += domain_guide('50_技能与规则/' + _SKILL_LEVELS.values[level][0])
        body += _link(_t('全部技能与规则'), _PAGES['skills'], page) + ' · ' + _link(_t('全景流程图谱'), _PAGES['flow_atlas'], page) + '\n\n'
        body += meaning + _t(' 历史参考仅沿用旧文分级，不激活为现役规则。\n\n')
        body += _gov_label('| 主题目录 | 内建流程 | 现役规则 | 旧版参考 | 主题入口 |\n', '| Topic | Built-in | Active rules | Legacy refs | Topic link |\n')
        body += '|---|---|---|---|---|\n'
        for topic in sorted({_skill_topic(row, state) for row in rows}):
            t_rows = [r for r in rows if _skill_topic(r, state) == topic]
            n_b = sum(r['category'] == 'builtin' for r in t_rows)
            n_c = sum(r['category'] == 'custom_rule' for r in t_rows)
            n_l = sum(r['category'] == 'legacy_reference' for r in t_rows)
            t_target = _p('50_技能与规则/') + label + '/' + topic + '/README.md'
            body += f'| {_cell(_label(topic))} | {n_b} | {n_c} | {n_l} | {_link(_label(topic), t_target, page)} |\n'
        files[page] = body + _footer()
    for directory, topic in sorted({(_skill_directory(row), _skill_topic(row, state)) for row in skill_rows}):
        page = directory + '/' + topic + '/README.md'
        tkey = topic_guide_keys.get(topic)
        body = _header(_label(topic), state)
        body += domain_guide(tkey) if tkey else dynamic_directory_intro(_label(topic))
        body += _link(_t('返回分级目录'), directory + '/README.md', page) + ' · ' + _link(_t('全部技能与规则'), _PAGES['skills'], page) + '\n\n'
        for category, label in _SKILL_CATEGORIES.items():
            rows = [row for row in skill_rows if row['category'] == category
                    and _skill_directory(row) == directory and _skill_topic(row, state) == topic]
            body += f'## {label} · {len(rows)}\n\n'
            if rows:
                body += _gov_label('| 条目 | 状态 | 触发时机与职责摘要 |\n', '| Entry | Status | Trigger & summary |\n')
                body += '|---|---|---|\n'
                for row in rows:
                    if category == 'builtin':
                        detail = get_skill(row['id'], state, language=_language())
                        summary_cell = _cell(detail.get('start', ''))
                    elif category == 'custom_rule':
                        rule_id = row['id'].split('/', 1)[1]
                        rule_data = get(state, 'rule', rule_id, False) or {}
                        consumers = rule_data.get('consumer') or '—'
                        if isinstance(consumers, list):
                            consumers = ', '.join(str(c) for c in consumers) or '—'
                        summary_cell = _cell(
                            _gov_label('消费者：', 'Consumer: ') + f'`{consumers}`'
                            + _gov_label(' · 保护级别：', ' · Tier: ') + f'`{rule_data.get("protection") or "—"}`'
                        )
                    else:
                        filename = row['id'].split('/', 1)[1].removesuffix('.md') + '.md'
                        cm = next((m for m in c_map if m['legacy_contract'] == filename), None)
                        if cm:
                            summary_cell = _cell(_gov_label(
                                f"职责已映射至 `{', '.join(cm['consumers'])}` · 仅供历史参考，不是现役规则",
                                f"Mapped to `{', '.join(cm['consumers'])}` ({cm['responsibility']}) · Historical reference only, not active",
                            ))
                        else:
                            summary_cell = _cell(_gov_label(
                                '保留旧仓契约原文 · 仅供历史参考，不是现役规则',
                                'Retained legacy contract text · Historical reference only, not an active rule',
                            ))
                    body += f'| {_link(row["title"], paths[("skills", row["id"])], page)} | `{_cell(row["status"])}` | {summary_cell} |\n'
                body += '\n'
            else:
                body += _t('暂无已登记内容。\n\n')
        files[page] = body + _footer()
    record_directories = set()
    for (kind, identity), parent in paths.items():
        if kind not in {'reading', 'engagement'}:
            continue
        record_kind = 'reading_note' if kind == 'reading' else 'engagement_entry'
        for page, rows in _record_pages(state, kind, identity, parent).items():
            title = _entity_title(kind, identity, get(state, kind, identity), store)
            files[page] = (_header(title + ' · ' + _label(PurePosixPath(page).stem), state)
                           + _link(_t('返回活动'), parent, page) + '\n\n' + _records(rows) + _footer())
            view_paths.update({(record_kind, record_id): page for record_id in rows})
            record_directories.add(str(PurePosixPath(page).parent))
    for kind in _INTERFACE_KINDS:
        view_paths.update({(kind, identity): _PAGES['interfaces'] + '#' + _record_anchor(kind, identity)
                           for identity in entities(state, kind)})
    for kind in ('activity', 'cursor', 'checkpoint', 'exercise', 'question', 'mistake', 'attempt', 'review'):
        for identity, data in entities(state, kind).items():
            activity_id = data.get('activity_id')
            if kind == 'review' and data.get('attempt_id'):
                attempt = get(state, 'attempt', data['attempt_id'], False) or {}
                activity_id = attempt.get('activity_id')
            if kind in {'exercise', 'attempt', 'review'} and ('classroom', activity_id) in view_paths:
                page = view_paths[('classroom', activity_id)]
                view_paths[(kind, identity)] = page if page in incomplete else page + '#' + _record_anchor(kind, identity)
                continue
            course_id = data.get('course_id')
            if not course_id and data.get('activity_id'):
                activity = get(state, 'activity', data['activity_id'], False) or {}
                course_id = activity.get('course_id')
            if ('course', course_id) in view_paths:
                view_paths[(kind, identity)] = view_paths[('course', course_id)]
    history_files, original_view_paths, history_indexes = classroom_history_files(store, state, paths)
    files.update(history_files)
    for course_id, index in history_indexes.items():
        page = paths[('course', course_id)]
        files[page] = _append_before_footer(files[page], _t('\n## 历史课堂\n\n') + _link(_t('完整历史课堂、习题与原答'), index, page) + '\n')
    from t2ag_next.projections.catalog import build_files
    view_root = store.root if store.path != store.root else store.root / 'derived' / 'notebook'
    has_migration = bool(entities(state, 'legacy_file') or entities(state, 'rule_contract'))
    catalog_files = build_files(store, state, view_paths, view_root=view_root,
                               resource_dir=_p('70_资料'), history_dir=_p(_HISTORY_DIR), original_view_paths=original_view_paths)
    files.update({name: body for name, body in catalog_files.items()
                  if has_migration or not name.startswith(_p(_HISTORY_DIR) + '/')})
    files[_p('70_资料/README.md')] = _append_before_footer(
        files[_p('70_资料/README.md')],
        '\n' + _link(_t('学生插图'), _PAGES['illustrations'], _p('70_资料/README.md')) + '\n',
    )
    # Mixed old memory contains a human work set as well as generated pointers.
    # Preserve its complete body visibly without treating it as current state.
    memory_originals = _memory_original_paths(state)
    for identity, path in memory_originals:
        files[path] = render(store, state, 'original', identity, view_paths=paths)
        files['memory.md'] = _append_before_footer(
            files['memory.md'],
            '\n' + _link(_t('旧版工作记忆全文（含人工决策与问题，未自动转为当前规则）'), path, 'memory.md') + '\n',
        )
        files[_p(_HISTORY_DIR) + '/README.md'] = _append_before_footer(
            files[_p(_HISTORY_DIR) + '/README.md'],
            '\n' + _link(_t('旧版工作记忆全文'), path, _p(_HISTORY_DIR) + '/README.md') + '\n',
        )

    domains = _domains_map(has_migration)
    section_descriptions = {
        _p('10_学生/活动记录_AR'): (_t('活动记录 AR'), _t('低治理、可暂停的活动记录；本版启用阅读子类，其他类型尚未开放。')),
        _p('10_学生/活动记录_AR/阅读'): (_t('阅读'), _t('围绕稳定阅读意图记录，可跨多份材料；不自动升级课程。')),
        _p('10_学生/持续实践_EG'): (_t('持续实践 EG'), _t('围绕真实实践及其规则、行动、证据和复盘组织；也可以包含阅读行为。')),
    }
    # Governance pages and their directory indexes come from the one governance
    # renderer, so a full rebuild and a governance refresh write identical bytes.
    files.update(_governance_pages(store, state))
    # Course-to-teacher mapping, as in the old overlay.md table (derived; one row per course).
    mapping = _p('20_教师/个性化/课程—教师映射.md')
    teachers_by_id = entities(state, 'teacher')
    body = (_header(_gov_label('课程—教师映射', 'Course-to-teacher mapping'), state)
            + _gov_label('生效教师 = 课程映射到的教师模板 + 个性化设置；本页由课程记录派生，改动请通过教师与个性化动作。',
                         'Effective teacher = the mapped teacher template + its overlay; derived from course records, changed only through teacher and overlay actions.')
            + '\n\n' + _gov_label('| 课程 | 名称 | 教师 | 教师名称 | 个性化设置 |', '| Course | Title | Teacher | Teacher name | Overlay |') + '\n|---|---|---|---|---|\n')
    for identity, course in sorted(entities(state, 'course').items()):
        teacher_id = course.get('teacher_id') or ''
        name = teachers_by_id.get(teacher_id, {}).get('name', '') if teacher_id else ''
        body += f"| {_cell(identity)} | {_cell(str(course.get('title', identity)))} | {_cell(teacher_id)} | {_cell(name)} | {_cell(course.get('teacher_overlay_id') or '')} |\n"
    files[mapping] = body + _footer()
    # One knowledge-network page per course (DEV13c-3 ◆b): derived from records and notes, never new facts.
    for course_id, course in sorted(entities(state, 'course').items()):
        if ('course', course_id) in paths:
            page = _method_directory(state, {'course_id': course_id}, paths) + '/' + _p('知识网络') + '.md'
            text = _knowledge_page(state, course_id, course, view_paths, page)
            if text:
                files[page] = text
    # Generate directory indexes from the actual pages, never empty activity
    # scaffolds. A course README is already the course's own landing page.
    directories = set(domains)
    for filename in files:
        directories.update(str(p) for p in PurePosixPath(filename).parents if str(p) != '.')
    # One course history index already links every original and snapshot.
    # Do not add redundant per-folder indexes throughout the retained subtree.
    history_roots = [str(PurePosixPath(index).parent) for index in history_indexes.values()]
    directories = {directory for directory in directories
                   if not any(directory.startswith(history_root + '/') for history_root in history_roots)}
    # Entity and course pages already list these records directly; a second
    # index adds an unused navigation hop without adding any content.
    directories.difference_update(record_directories)
    directories.difference_update(str(PurePosixPath(path).parent)
                                  for (kind, _), path in paths.items()
                                  if kind == 'teaching_log')
    for directory in sorted(directories, key=lambda d: (-d.count('/'), d)):
        index = directory + '/README.md'
        if index in files:
            continue
        if directory == _p('40_课程'):
            files[index] = _render_courses_index(store, state, paths, domains)
            continue
        if directory in domains:
            title, description = domains[directory]
        elif directory in section_descriptions:
            title, description = section_descriptions[directory]
        else:
            title, description = _directory_label(directory), ''
        children = sorted(path for path in files if path != index and
                          (str(PurePosixPath(path).parent) == directory or
                           (path.endswith('/README.md') and str(PurePosixPath(path).parent.parent) == directory)))
        child_items = []
        for child in children:
            heading = re.search(r'^# (.+)$', files[child], re.MULTILINE)
            child_items.append((child, heading.group(1) if heading else PurePosixPath(child).name))
        files[index] = _render_directory_readme(
            store, state, paths, files, directories, index, directory, title, description, child_items
        )
    files['README.md'] = _root_readme(state, domains, incomplete=incomplete)
    return files


def _memory_original_paths(state):
    memory_originals = [(i, d) for i, d in entities(state, 'legacy_file').items()
                        if str(d.get('legacy_path', i)) == 'main/00_core/t2ag_memory.md']
    return [
        (identity, _p(_HISTORY_DIR) + _p('/旧版工作记忆')
         + ('-' + hashlib.sha256(identity.encode()).hexdigest()[:10] if len(memory_originals) > 1 else '') + '.md')
        for identity, _ in memory_originals
    ]


def _domains_map(has_migration):
    domains = {
        _p('10_学生'): (_t('学生'), _t('档案、偏好、轻量活动记录 AR 与持续实践 EG；阅读是 AR 的一种类型，AR/EG 不拥有课程进度。')),
        _p('20_教师'): (_t('教师'), _t('稳定教师模板与个人教学适配分别保存。')),
        _p('30_学习计划'): (_t('学习计划'), _t('参考培养方案、课程组合、时间安排与执行绑定；不接管课程进度。')),
        _p('40_课程'): (_gov_label('课程', 'Courses'), _t('每课独立保存契约、当前停点、教学正文与学习证据。')),
        _p('50_技能与规则'): (_t('技能与规则'), _t('元治理、核心、常规分层；来源和生效状态分别标明。')),
        _p('60_复利'): (_t('复利'), _t('想法和证据形成方法，实际使用后继续校准；每个对象一页，按明确课程、阅读或全局范围归属。')),
        _p('70_资料'): (_t('资料'), _t('具名教材、资源与学生插图；原件仍在内部存储。')),
        _p('80_跨项目接口'): (_t('跨项目接口'), _t('引用、候选、消费与回执；各系统保有自己的事实和写入权。')),
        _p(_GOVERNANCE_DIR): (_t('治理记录'), _t('实际问题、演进、架构决策与建议；这些记录不是技能正文。')),
    }
    if has_migration:
        domains[_p(_HISTORY_DIR)] = (_t('旧版迁移档案'), _t('迁移原件与旧路径对应；不是日常课堂历史或完整备份。'))
    return domains


def _render_courses_index(store, state, paths, domains):
    courses_dir = _p('40_课程')
    courses_index = courses_dir + '/README.md'
    title, description = domains[courses_dir]
    body = _header(title, state) + domain_guide('40_课程')
    body += _link(_t('学习空间首页'), 'README.md', courses_index) + ' · ' + _link(_t('当前记忆与停点'), 'memory.md', courses_index) + '\n\n'
    if description:
        body += description + '\n\n'
    course_rows = []
    all_mistakes = entities(state, 'mistake')
    for cid, cdata in entities(state, 'course').items():
        cpath = paths.get(('course', cid))
        if not cpath:
            continue
        course_rows.append((cpath, cid, cdata))
    course_rows.sort(key=lambda item: item[0])
    body += '## ' + _gov_label('课程总览', 'Course overview') + '\n\n'
    if course_rows:
        body += _gov_label(
            '| 课程编号 | 课程名称 | 状态 | 当前活动与停点 | 待复测错题 | 课程入口 |\n',
            '| Course ID | Title | Status | Active stop | Open mistakes | Course link |\n',
        ) + '|---|---|---|---|---|---|\n'
        for cpath, cid, cdata in course_rows:
            ctitle = _entity_title('course', cid, cdata, store)
            aid = cdata.get('current_activity_id')
            cursor = (get(state, 'cursor', aid, False) or {}) if aid else {}
            pos = str(cursor.get('position') or '').strip()
            if len(pos) > 48:
                pos = pos[:48] + '…'
            wait = human_waiting(cursor.get('waiting_for')) if cursor.get('waiting_for') else ''
            stop_str = ' · '.join(part for part in (aid or '', pos, wait) if part) or '—'
            m_count = sum(
                1 for m in all_mistakes.values()
                if m.get('course_id') == cid and m.get('status') in {'active', 'aged', 'maintenance', 'open'}
            )
            body += (
                f'| `{_cell(cid)}` | {_link(ctitle, cpath, courses_index)} '
                f'| {_cell(human_status(cdata.get("status")))} | {_cell(stop_str)} '
                f'| {m_count} | {_link(_gov_label("进入本课", "Open course"), cpath, courses_index)} |\n'
            )
        body += '\n'
    else:
        body += _t('暂无已登记内容。\n\n')
    unassigned_dir = _p('40_课程/未归属')
    if any(lpath.startswith(unassigned_dir + '/') for (kind, _), lpath in paths.items() if kind == 'teaching_log'):
        body += '- ' + _link(_directory_label(unassigned_dir), unassigned_dir + '/README.md', courses_index) + '\n'
    return body + _footer()


def _child_table_cells(state, paths_rev, files, child):
    if child in paths_rev:
        kind, obj_id = paths_rev[child]
        data = get(state, kind, obj_id, False) or {}
        if kind == 'student':
            return (
                _gov_label('学生档案', 'Learner profile'),
                _cell(data.get('language') or 'zh'),
                _gov_label('已保存个人背景、表达偏好与学习条件', 'Saved learner profile, preferences, and study conditions'),
            )
        if kind == 'reading':
            n = sum(1 for note in _activity_records(state, 'reading', obj_id).values()
                    if not note.get('supplements'))
            return (
                f'`{_cell(obj_id)}` · AR',
                _cell(human_status(data.get('status'))),
                _gov_label(f'阅读笔记 {n} 条', f'{n} reading note(s)'),
            )
        if kind == 'engagement':
            n = len(_activity_records(state, 'engagement', obj_id))
            return (
                f'`{_cell(obj_id)}` · EG',
                _cell(human_status(data.get('status'))),
                _gov_label(f'实践记录 {n} 条', f'{n} engagement record(s)'),
            )
        if kind == 'teacher':
            mc = sum(1 for c in entities(state, 'course').values() if c.get('teacher_id') == obj_id)
            return (
                f'`{_cell(obj_id)}` · ' + _gov_label('教师模板', 'Template'),
                _cell(human_status(data.get('status') or 'active')),
                _gov_label(f'关联课程 {mc} 门', f'Mapped to {mc} course(s)'),
            )
        if kind == 'teacher_overlay':
            mc = sum(1 for c in entities(state, 'course').values() if c.get('teacher_overlay_id') == obj_id)
            return (
                f'`{_cell(obj_id)}` · ' + _gov_label('个性化适配', 'Overlay'),
                _cell(human_status(data.get('status') or 'active')),
                _gov_label(f'关联课程 {mc} 门', f'Applied to {mc} course(s)'),
            )
        if kind == 'group':
            cids = ', '.join(str(c) for c in (data.get('course_ids') or [])) or '—'
            return (
                f'`{_cell(obj_id)}` · ' + _gov_label('课程组', 'Group'),
                _cell(human_status(data.get('status'))),
                _gov_label('组合课程：', 'Courses: ') + _cell(cids),
            )
        if kind == 'binding':
            cids = ', '.join(str(c) for c in (data.get('course_ids') or [])) or str(data.get('course_id') or '—')
            return (
                f'`{_cell(obj_id)}` · ' + _gov_label('执行绑定', 'Binding'),
                _cell(human_status(data.get('status'))),
                _cell(f"{data.get('group_id') or '—'} → {cids}"),
            )
        if kind == 'classroom':
            act = get(state, 'activity', obj_id, False) or {}
            ex = get(state, 'exercise', obj_id, False)
            blocks_n = sum(1 for b in entities(state, 'block').values() if b.get('activity_id') == obj_id)
            probs_n = len((ex or {}).get('problems') or {})
            act_kind = str(act.get('kind') or act.get('type') or ('exercise' if ex else 'lesson'))
            return (
                f'`{_cell(act_kind)}`',
                _cell(human_status(act.get('status'))),
                _gov_label(f'讲解块 {blocks_n} · 习题 {probs_n}', f'Blocks {blocks_n} · Problems {probs_n}'),
            )
        if kind in _METHOD_KINDS:
            st_val = data.get('calibration_state') or data.get('status') or 'recorded'
            owner_ref = data.get('course_id') or data.get('reading_id') or data.get('scope') or 'global'
            return (
                _cell(_METHOD_KINDS[kind]),
                _cell(human_status(st_val)),
                _gov_label('归属范围：', 'Scope: ') + f'`{_cell(owner_ref)}`',
            )
        if kind == 'teaching_log':
            return (
                _gov_label('历史教学正文', 'Historical teaching body'),
                f'`{_cell(obj_id)}`',
                _gov_label('迁入课堂讲授正文记录', 'Imported teaching log'),
            )
    if child.endswith('/README.md'):
        sub_dir = str(PurePosixPath(child).parent)
        sub_count = sum(
            1 for p in files
            if p != child and (
                str(PurePosixPath(p).parent) == sub_dir
                or (p.endswith('/README.md') and str(PurePosixPath(p).parent.parent) == sub_dir)
            )
        )
        gkey = _directory_guide_key(sub_dir)
        intro_first = ''
        if gkey:
            first_line = guide_intro(gkey).splitlines()[0] if guide_intro(gkey) else ''
            intro_first = re.sub(r'^>\s*\*\*[^*]+\*\*[：:]\s*', '', first_line)
        return (
            _gov_label('子目录', 'Subdirectory'),
            _gov_label(f'{sub_count} 项入口', f'{sub_count} entries'),
            _cell(intro_first or _directory_label(sub_dir)),
        )
    if child == _PAGES['methods']:
        return (
            _gov_label('全局索引', 'Global index'),
            _gov_label(
                f"反思 {len(entities(state, 'reflection'))} · 方法 {len(entities(state, 'pattern'))}",
                f"Reflections {len(entities(state, 'reflection'))} · Methods {len(entities(state, 'pattern'))}",
            ),
            _gov_label('汇总全部反思、方法与实际使用校准记录', 'Index of all reflections, methods, and actual-use calibrations'),
        )
    if child == _PAGES['thoughts']:
        return (
            _gov_label('全局索引', 'Global index'),
            _gov_label(f"共 {len(entities(state, 'thought'))} 条", f"{len(entities(state, 'thought'))} entries"),
            _gov_label('按范围汇总学习过程中的原始想法与直觉提问', 'Scoped index of learner thoughts and raw observations'),
        )
    if child == _PAGES['keystones']:
        return (
            _gov_label('全局索引', 'Global index'),
            _gov_label(f"共 {len(entities(state, 'keystone'))} 条", f"{len(entities(state, 'keystone'))} entries"),
            _gov_label('按范围汇总支撑学科骨架的关键推理与定理节点', 'Scoped index of foundational reasoning keystones'),
        )
    if child == _p('20_教师/个性化/课程—教师映射.md'):
        return (
            _gov_label('派生映射表', 'Derived mapping'),
            _gov_label(f"课程 {len(entities(state, 'course'))} 门", f"{len(entities(state, 'course'))} courses"),
            _gov_label('每门课程当前绑定的教师模板与个性化适配总表', 'Effective teacher template and overlay mapping per course'),
        )
    if PurePosixPath(child).stem == _p('知识网络'):
        return (
            _gov_label('派生图谱', 'Derived graph'),
            _gov_label('概念与连边', 'Tags & links'),
            _gov_label('由本课概念标签、正文引用与教师注记派生的知识网络', 'Knowledge network derived from concept tags, citations, and teacher links'),
        )
    return (_gov_label('阅读页', 'Reading page'), '—', '—')


def _render_directory_readme(store, state, paths, files, directories, index, directory, title, description, child_items):
    gkey = _directory_guide_key(directory)
    body = _header(title, state)
    body += domain_guide(gkey) if gkey else dynamic_directory_intro(title)
    parent_dir = str(PurePosixPath(directory).parent)
    if parent_dir == '.':
        body += _link(_t('学习空间首页'), 'README.md', index) + ' · ' + _link(_t('当前记忆与停点'), 'memory.md', index) + '\n\n'
    elif parent_dir in directories or (parent_dir + '/README.md') in files:
        body += _link(_gov_label('返回上级目录', 'Parent directory'), parent_dir + '/README.md', index) + ' · ' + _link(_t('学习空间首页'), 'README.md', index) + '\n\n'
    if description:
        body += description + '\n\n'
    body += '## ' + _t('目录入口') + '\n\n'
    if child_items:
        paths_rev = {p: (k, i) for (k, i), p in paths.items()}
        body += _gov_label(
            '| 条目 | 类别 | 状态 / 范围 | 摘要说明 |\n',
            '| Entry | Type | Status / scope | Summary |\n',
        ) + '|---|---|---|---|\n'
        for child, label in child_items:
            kind_col, stat_col, sum_col = _child_table_cells(state, paths_rev, files, child)
            body += f'| {_link(label, child, index)} | {kind_col} | {stat_col} | {sum_col} |\n'
        body += '\n'
    else:
        body += _t('暂无已登记内容。\n')
    return body + _footer()


def _refresh_note():
    return _gov_label(
        '停课（`session.close`）先保存停点，再刷新首页（`README.md`）和 `memory.md`。若关联课程，还会刷新课程总目录和当前课程主页。'
        '任何一张目标页有手改，程序都会跳过本批刷新，并在回执 `readable_pages` 中报告 `VIEW_CONFLICT`。已保存的停点不受影响。\n\n'
        '全量运行 `notebook` 会覆盖 `memory/host-profile.md` 中的手改。请把个人笔记另存到其他文件。\n\n',
        'When you close a session (`session.close`), T2AG saves your stopping point, then refreshes `README.md` and `memory.md`. '
        'For a course session, it also refreshes the course index and the current course home page. '
        'If you edited any of these target pages, T2AG skips the entire refresh and reports `VIEW_CONFLICT` in `readable_pages`. '
        'Your stopping point stays saved.\n\n'
        'A full `notebook` refresh overwrites edits to `memory/host-profile.md`. Keep personal notes in a separate file.\n\n',
    )


def _root_readme(state, domains, *, incomplete=None):
    body = (
        _header(_t('T2AG · 我的学习空间'), state)
        + guide_intro('root')
        + _governance_nav(state)
        + '**' + _link(_t('当前记忆与停点'), 'memory.md') + ' · ' + _link(_t('全景流程图谱'), _PAGES['flow_atlas']) + '**\n\n'
        + guide_body('root')
        + _t('课程自己拥有进度；课程组组织容量与时间，AR 保存轻量活动记录（目前启用阅读子类），EG 保存持续现实实践。\n\n')
        + _t('| 入口 | 里面有什么 |\n|---|---|\n')
        + ''.join('| ' + _link(title, directory + '/README.md') + ' | ' + description + ' |\n'
                  for directory, (title, description) in domains.items())
        + _t('\n这些页面是已保存事实的阅读面，直接编辑不会更新学习进度；用 `notebook` 重新生成。')
        + _t('内部存储位于 `_store/`，缓存位于 `derived/`，请求和导出保留原位置。\n\n')
        + _refresh_note()
        + _t('增长方式：AR/EG 按实体保存，追加记录按自身明确日期分月；复利按对象与已登记范围浏览；')
        + _t('技能先按治理与保护级别、再按任务主题；资料按明确课程或共享关系；旧版迁移档案按真实来源域和旧课程分组。')
        + _t('未知日期或归属保留为未标日期或待明确范围，不用名称、导入时间或文件路径猜当前事实。')
        + _t('跨项目接口提供对象直达锚点，出现实际多对端内容后再按合同归属分组。\n')
    )
    if incomplete:
        body += '\n## ' + _gov_label('阅读页刷新不完整', 'Notebook refresh incomplete') + '\n\n'
        for path, identity in sorted(incomplete.items()):
            activity = get(state, 'activity', identity)
            body += '- ' + _link(activity.get('title') or identity, path) + '\n'
    return body + _footer()


def _course_has_history_index(state, course_id):
    excluded = {'_cache', '.cache', '__pycache__', '_templates', 'templates', '_shared', 'shared'}
    for data in entities(state, 'legacy_file').values():
        old_path = str(data.get('legacy_path', ''))
        parts = PurePosixPath(old_path).parts
        if len(parts) < 4 or parts[:2] != ('main', '40_course') or parts[2] != course_id:
            continue
        relative = parts[3:]
        if any(part in excluded or part in {'.', '..'} for part in relative):
            continue
        if relative[0] == 'book' and not ('illustrations' in relative and PurePosixPath(old_path).suffix.lower() in {'.html', '.tex'}):
            continue
        return True
    return False


def _gov_label(zh, en):
    return en if _language() == 'en' else zh


def _governance_nav(state, page='README.md'):
    return ('<!-- governance-navigation -->\n'
        + '**' + _link(_gov_label('变更日志', 'Changelog'), _PAGES['changelog'], page) + ' · '
        + _link(_gov_label('问题日志', 'Problem log'), _PAGES['problemlog'], page) + '**\n\n'
        + _link(_gov_label('治理目录', 'Governance index'), _p(_GOVERNANCE_DIR) + '/README.md', page) + '\n\n'
        + _gov_label('刷新：', 'Refresh: ') + '`notebook --governance`\n'
        + '<!-- /governance-navigation -->\n\n')


def _issue_changes(state, identity, paths, page):
    rows = [(i, d) for i, d in entities(state, 'history').items()
            if identity in d.get('issue_ids', []) and ('history', i) in paths]
    if not rows:
        return ''
    text = '## ' + _gov_label('相关变更与验证', 'Related changes and validation') + '\n\n'
    for i, d in sorted(rows, key=lambda row: (row[1].get('occurred_at', ''), row[0]), reverse=True):
        text += '- ' + _link(d.get('title', i), paths[('history', i)], page) + '\n'
    return text + '\n'


def _change_page(store, state, identity, data, paths, page):
    text = _header(data.get('title', identity), state)
    if data.get('change'):
        for field, zh, en in (('occurred_at', '发生日期', 'Occurred'), ('recorded_at', '登记时间', 'Recorded'),
                              ('version', '版本', 'Version'), ('change', '改了什么', 'Change'),
                              ('reason', '原因', 'Reason'), ('validation', '验证结果', 'Validation')):
            if data.get(field):
                text += '**' + _gov_label(zh, en) + '**\n\n' + str(data[field]) + '\n\n'
        if data.get('work_order'):
            target = data['work_order']
            if not re.match(r'^[A-Za-z][A-Za-z0-9+.-]*:', target) and not Path(target).is_absolute():
                target = (store.root.parent / target).resolve().as_posix()
            text += '[' + _gov_label('工单与详细证据', 'Work order and evidence') + '](<' + target + '>)\n\n'
    else:
        text += _display_body(store, data) + '\n\n'
    for issue_id in data.get('issue_ids', []):
        text += '- ' + _link(issue_id, paths[('issue', issue_id)], page) + '\n'
    return text + '\n' + _link(_gov_label('返回变更日志', 'Back to changelog'), _PAGES['changelog'], page) + '\n' + _footer()


def _governance_log(store, state, section, paths, page):
    title = _gov_label('变更日志', 'Changelog') if section == 'changelog' else _gov_label('问题日志', 'Problem log')
    text = _header(title, state) + _governance_nav(state, page)
    if section == 'changelog':
        rows = [(i, d) for i, d in entities(state, 'history').items() if d.get('category') == 'changelog']
        for legacy, zh, en in ((False, '已记录变更', 'Recorded changes'), (True, '旧版变更史原文', 'Retained legacy changelog')):
            text += '## ' + _gov_label(zh, en) + '\n\n'
            selected = sorted(((i, d) for i, d in rows if bool(d.get('legacy')) == legacy),
                              key=lambda row: (row[1].get('occurred_at', ''), row[0]), reverse=True)
            for i, d in selected:
                text += '### ' + _link(d.get('title', i), paths[('history', i)], page) + '\n\n'
                if not legacy:
                    text += d.get('occurred_at', _gov_label('未标发生日期', 'Occurrence date not recorded'))
                    if d.get('version'):
                        text += ' · ' + d['version']
                    text += '\n\n' + str(d.get('change', '')) + '\n\n'
                    if d.get('validation'):
                        text += _gov_label('验证：', 'Validation: ') + d['validation'] + '\n\n'
            if not selected:
                text += _gov_label('暂无记录。', 'No records.') + '\n\n'
        return text + _footer()
    statuses = [('open', '未解决', 'Open'), ('resolved', '已解决', 'Resolved'),
                ('legacy_resolution_claim', '旧版结案主张待核', 'Legacy resolution claims awaiting review')]
    issues = entities(state, 'issue')
    known = {s for s, _, _ in statuses}
    statuses += [(s, s, s) for s in sorted({d.get('status', 'unknown') for d in issues.values()} - known)]
    for status, zh, en in statuses:
        rows = [(i, d) for i, d in issues.items() if d.get('status', 'unknown') == status]
        text += '## ' + _gov_label(zh, en) + f' · {len(rows)}\n\n'
        for i, d in sorted(rows):
            text += '### ' + _link(d.get('title', i), paths[('issue', i)], page) + '\n\n'
            problem = d.get('problem', '')
            summary = re.search(r'\*\*问题\*\*[：:]\s*(.+)', problem)
            summary = summary.group(1) if summary else next((line for line in problem.splitlines() if line.strip()), '')
            text += _legacy_display(summary) + '\n\n'
            cause = d.get('root_cause', '')
            if not cause or cause.startswith('legacy_unspecified:'):
                cause = _gov_label('未明确，详见原文。', 'Unspecified; see the retained original.')
            text += _gov_label('根因：', 'Root cause: ') + _legacy_display(cause) + '\n\n'
            text += _issue_changes(state, i, paths, page)
    return text + _footer()


@localized()
def governance_files(store, state, *, language=None, layout_language=None):
    """Governance readers, their indexes and the root README navigation block; no classroom/original sweep."""
    files = _governance_pages(store, state)
    view_root = store.root if store.path != store.root else store.root / 'derived' / 'notebook'
    if (view_root / 'README.md').is_file():
        # Keep the full notebook's stable domain navigation; refresh only its governance block.
        body = (view_root / 'README.md').read_text(encoding='utf-8')
        block = _governance_nav(state)
        if '<!-- governance-navigation -->' in body:
            body = re.sub(r'<!-- governance-navigation -->.*?<!-- /governance-navigation -->\n*',
                          lambda _: block, body, flags=re.S)
        else:
            body += '\n' + block
        files['README.md'] = body
    return files


def _governance_pages(store, state):
    """Pages under the governance directory, shared by full rebuilds and governance refreshes."""
    paths = notebook_paths(store, state)
    files = {_PAGES[k]: render(store, state, k, view_paths=paths) for k in ('changelog', 'problemlog')}
    for (kind, identity), path in paths.items():
        if kind in _GOVERNANCE_KINDS or kind == 'history':
            files[path] = render(store, state, kind, identity, view_paths=paths)
    root = _p(_GOVERNANCE_DIR)
    directories = {root} | {str(PurePosixPath(p).parent) for p in files}
    labels = {}
    path_to_gov = {}
    for (kind, identity), path in paths.items():
        if kind == 'history':
            labels.setdefault(str(PurePosixPath(path).parent), _gov_label('变更记录', 'Changes'))
            path_to_gov[path] = (kind, identity)
        elif kind in _GOVERNANCE_KINDS:
            labels.setdefault(str(PurePosixPath(path).parent), _GOVERNANCE_KINDS[kind])
            path_to_gov[path] = (kind, identity)
    all_history = entities(state, 'history')
    for directory in sorted(directories, key=lambda p: -p.count('/')):
        index = directory + '/README.md'
        title = _gov_label('治理记录', 'Governance records')
        if directory != root and directory in labels:
            title += ' · ' + labels[directory]
        gkey = _directory_guide_key(directory)
        body = _header(title, state)
        body += guide_intro(gkey) if gkey else dynamic_directory_intro(title)
        body += _governance_nav(state, index)
        if directory == root:
            body += _t('实际问题、演进、架构决策与建议；这些记录不是技能正文。') + '\n\n'
        body += guide_body(gkey)
        child_ps = [
            p for p in sorted(files)
            if p != index and (
                str(PurePosixPath(p).parent) == directory
                or (p.endswith('/README.md') and str(PurePosixPath(p).parent.parent) == directory)
            )
        ]
        if directory == _p('90_治理记录/问题') and child_ps:
            statuses = [
                ('open', '未解决', 'Open'),
                ('resolved', '已解决', 'Resolved'),
                ('legacy_resolution_claim', '旧版结案主张待核', 'Legacy resolution claims awaiting review'),
            ]
            known = {s for s, _, _ in statuses}
            extra_st = sorted({
                (get(state, 'issue', path_to_gov[p][1], False) or {}).get('status', 'unknown')
                for p in child_ps if p in path_to_gov
            } - known)
            statuses += [(s, s, s) for s in extra_st]
            emitted = set()
            for st_code, zh, en in statuses:
                grp = [
                    p for p in child_ps
                    if p in path_to_gov
                    and (get(state, 'issue', path_to_gov[p][1], False) or {}).get('status', 'unknown') == st_code
                ]
                if not grp:
                    continue
                body += '## ' + _gov_label(zh, en) + f' · {len(grp)}\n\n'
                body += _gov_label('| 问题单 | 范围 | 关联变更 |\n', '| Issue | Scope | Linked changes |\n') + '|---|---|---|\n'
                for p in grp:
                    emitted.add(p)
                    _, iid = path_to_gov[p]
                    idata = get(state, 'issue', iid, False) or {}
                    ptitle = files[p].splitlines()[0].removeprefix('# ')
                    chg_n = sum(1 for h in all_history.values() if iid in (h.get('issue_ids') or []))
                    body += f'| {_link(ptitle, p, index)} | `{_cell(idata.get("scope") or "—")}` | {chg_n} |\n'
                body += '\n'
            for p in child_ps:
                if p not in emitted:
                    ptitle = files[p].splitlines()[0].removeprefix('# ')
                    body += '- ' + _link(ptitle, p, index) + '\n'
        elif directory == _p('90_治理记录/changes') and child_ps:
            body += '## ' + _gov_label('变更回执列表', 'Change receipts') + '\n\n'
            body += _gov_label('| 变更记录 | 发生日期 | 版本 |\n', '| Change record | Occurred | Version |\n') + '|---|---|---|\n'
            ordered = sorted(
                child_ps,
                key=lambda p: (
                    (all_history.get(path_to_gov[p][1], {}) if p in path_to_gov else {}).get('occurred_at', ''),
                    p,
                ),
                reverse=True,
            )
            for p in ordered:
                ptitle = files[p].splitlines()[0].removeprefix('# ')
                hdata = all_history.get(path_to_gov[p][1], {}) if p in path_to_gov else {}
                occ = _cell(hdata.get('occurred_at') or '—')
                ver = _cell(hdata.get('version') or ('legacy' if hdata.get('legacy') else '—'))
                body += f'| {_link(ptitle, p, index)} | `{occ}` | `{ver}` |\n'
            body += '\n'
        elif directory == root:
            body += '## ' + _t('目录入口') + '\n\n'
            body += _gov_label('| 台账与子目录 | 条目数 | 职责说明 |\n', '| Ledger / subdirectory | Count | Role |\n') + '|---|---|---|\n'
            for p in child_ps:
                ptitle = files[p].splitlines()[0].removeprefix('# ')
                if p == _PAGES['changelog']:
                    cnt = len([h for h in all_history.values() if h.get('category') == 'changelog'])
                    role_desc = _gov_label('汇总全部已验收维护变更与历史变更史', 'Reverse-chronological maintenance and release changelog')
                elif p == _PAGES['problemlog']:
                    cnt = len(entities(state, 'issue'))
                    role_desc = _gov_label('按未决 / 已决 / 旧主张分列全部问题单', 'Status-grouped problem ledger of all issues')
                elif p.endswith('/README.md'):
                    sub_d = str(PurePosixPath(p).parent)
                    cnt = sum(1 for fp in files if fp != p and str(PurePosixPath(fp).parent) == sub_d)
                    sub_gkey = _directory_guide_key(sub_d)
                    first_ln = guide_intro(sub_gkey).splitlines()[0] if (sub_gkey and guide_intro(sub_gkey)) else ''
                    role_desc = _cell(re.sub(r'^>\s*\*\*[^*]+\*\*[：:]\s*', '', first_ln) or ptitle)
                else:
                    cnt = 1
                    role_desc = '—'
                body += f'| {_link(ptitle, p, index)} | {cnt} | {role_desc} |\n'
            body += '\n'
            from t2ag_next.service.doctor_registry import list_doctor_semantics
            sem = list_doctor_semantics(language=_language())
            summary_lbl = _gov_label(
                f"展开查看全部 {sem['total_checks']} 项 Doctor 诊断检查的 4 问语义登记表（{sem['total_families']} 族）",
                f"Expand 4-question semantic registry for all {sem['total_checks']} Doctor checks ({sem['total_families']} families)",
            )
            body += '<details>\n<summary>' + summary_lbl + '</summary>\n\n'
            body += _gov_label(
                '| 检查码 | 家族 / 级别 | 退场策略 | 归属 | 管什么 | 若删去会失明什么 |\n',
                '| Check code | Family / Severity | Retirement | Owner | What it governs | What is lost if removed |\n',
            ) + '|---|---|---|---|---|---|\n'
            for code, meta in sem['checks'].items():
                tier = meta['tier']
                body += (
                    f"| `{_cell(code)}` | `{_cell(tier['family'])}` / `{_cell(tier['severity'])}` "
                    f"| `{_cell(tier['retirement_policy'])}` | `{_cell(meta['owner'])}` "
                    f"| {_cell(meta['governs'])} | {_cell(meta['loss_if_removed'])} |\n"
                )
            body += '\n</details>\n\n'
        else:
            body += '## ' + _t('目录入口') + '\n\n'
            if child_ps:
                body += _gov_label('| 记录 | 状态 | 范围 / 类别 |\n', '| Record | Status | Scope / class |\n') + '|---|---|---|\n'
                for p in child_ps:
                    ptitle = files[p].splitlines()[0].removeprefix('# ')
                    if p in path_to_gov:
                        gkind, gid = path_to_gov[p]
                        gdata = get(state, gkind, gid, False) or {}
                        gst = _cell(human_status(gdata.get('status') or 'recorded'))
                        gsc = _cell(gdata.get('scope') or gdata.get('decision_class') or '—')
                    else:
                        gst, gsc = '—', '—'
                    body += f'| {_link(ptitle, p, index)} | {gst} | `{gsc}` |\n'
                body += '\n'
        files[index] = body + _footer()
    return files


def write_governance(instance, *, language=None):
    return write_notebook(instance, language=language, governance_only=True)


def write_notebook(instance, *, language=None, governance_only=False):
    store = Journal(instance)
    with store._lock():
        main_state = store._read_locked()[0]
        from t2ag_next.service.context import display_snapshot_locked
        state = display_snapshot_locked(store, main_state)
        # Rendering consumes preserved originals under this same lock; avoid
        # reacquiring the root lock through the public read_blob operation.
        reader = SimpleNamespace(root=store.root, path=store.path,
            read_blob=lambda sha: store._verify_blob(sha, return_bytes=True))
        result = _write_notebook_locked(reader, state, language=language, governance_only=governance_only)
        if not governance_only:
            from t2ag_next.projections.host_memory_bridge import write_host_profile
            result['host_profile'] = write_host_profile(instance, main_state)
        if 'stream_revisions' in state:
            result['stream_revisions'] = state['stream_revisions']
        return result


def _page_unchanged(target, body, expected):
    """The page renders to its recorded bytes and the file still holds them, through no linked path."""
    if hashlib.sha256(body.encode('utf-8')).hexdigest() != expected:
        return False
    if any(path.is_symlink() or (path.exists() and getattr(path.lstat(), 'st_file_attributes', 0) & 0x400)
           for path in (target, *target.parents)):
        return False
    return target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == expected


@localized()
def _write_notebook_locked(store, state, *, language=None, governance_only=False):
    root = store.root if store.path != store.root else store.root / 'derived' / 'notebook'
    manifest_path = root / '.notebook-manifest.json'
    previous = {}
    manifest = {}
    if manifest_path.exists():
        require(not manifest_path.is_symlink() and not (getattr(manifest_path.lstat(), 'st_file_attributes', 0) & 0x400),
                'VIEW_PATH', 'Do not read a linked notebook manifest.')
        try:
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
            previous = manifest['files']
            require(manifest.get('schema') == 't2ag.notebook-files.v1' and isinstance(previous, dict),
                    'VIEW_MANIFEST', 'The notebook file manifest is invalid.')
        except (OSError, ValueError, KeyError) as error:
            raise DomainError('VIEW_MANIFEST', 'Cannot read the notebook file manifest.') from error
    governance_only = governance_only and bool(previous)
    unchanged = 0
    diagnostics = []
    if governance_only:
        # A page whose rendered content is unchanged keeps its bytes and its recorded page revision.
        files = {}
        for name, body in governance_files(store, state).items():
            if name in previous and _page_unchanged(root / name, body, previous[name]):
                unchanged += 1
            else:
                files[name] = body
    else:
        files = notebook_files(store, state, diagnostics=diagnostics)
    ar_preserved = 0
    if not governance_only:
        from t2ag_next.projections.ar_sidecar import scan_ar_sidecars
        from t2ag_next.projections.catalog import is_preserved_user_sidecar
        ar_scan = scan_ar_sidecars(store.root, state, language=_language())
        diagnostics.extend(ar_scan['findings'])
        ar_preserved = sum(len(rows) for rows in ar_scan['valid'].values())
    else:
        is_preserved_user_sidecar = lambda *_args, **_kwargs: False
    hashes ={name: hashlib.sha256(body.encode('utf-8')).hexdigest() for name, body in files.items()}
    stale = []
    retained = []
    for name, expected in previous.items():
        require(isinstance(name, str) and not re.search(r'[:\\]', name) and not PurePosixPath(name).is_absolute()
                and all(part not in {'', '.', '..'} for part in name.split('/')) and name.endswith(('.md', '.json')),
                'VIEW_MANIFEST', 'The notebook manifest contains an unsafe path.')
        if name in files or governance_only or is_preserved_user_sidecar(name, state=state):
            continue
        target = root / name
        linked = any(path.is_symlink() or (path.exists() and getattr(path.lstat(), 'st_file_attributes', 0) & 0x400)
                     for path in (target, *target.parents))
        if not linked and target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
            stale.append(target)
        elif target.exists():
            retained.append(name)
    # Check the whole output set before writing any page. A prior manifest
    # authorizes replacement of its unchanged content, not a learner's edits.
    conflicts = []
    for name in files:
        target = root / name
        for path in (target, *target.parents):
            require(not path.is_symlink() and not (path.exists() and getattr(path.lstat(), 'st_file_attributes', 0) & 0x400),
                    'VIEW_PATH', 'Do not overwrite linked view paths.')
        if target.exists():
            if not target.is_file():
                conflicts.append(name)
            else:
                current = hashlib.sha256(target.read_bytes()).hexdigest()
                if current not in {previous.get(name), hashes[name]}:
                    conflicts.append(name)
    if conflicts:
        raise DomainError('VIEW_CONFLICT', 'Readable pages contain user edits or conflicting files; no pages were written.',
                          {'paths': conflicts, 'write': False})
    paths = notebook_paths(store, state)
    page_revisions = {**manifest.get('page_revisions', {}), **{name: state['revision'] for name in files}} if governance_only else {name: state['revision'] for name in files}
    entity_paths = {kind + '/' + identity: path for (kind, identity), path in paths.items()
                    if not governance_only or path in files}
    files['.notebook-manifest.json'] = json.dumps({'schema': 't2ag.notebook-files.v1',
        'revision': manifest.get('revision', state['revision']) if governance_only else state['revision'],
        'governance_revision': state.get('stream_revisions', {}).get('governance', state['revision']), 'page_revisions': page_revisions,
        'stream_revisions': state.get('stream_revisions', {'transactions': state['revision']}),
        'files': {**previous, **hashes} if governance_only else hashes, 'layout_language': _layout_language(),
        'layout_version': LAYOUT_VERSION,
        'entity_paths': {**manifest.get('entity_paths', {}), **entity_paths} if governance_only else entity_paths}, ensure_ascii=False, indent=2) + '\n'
    for name, body in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix='.view-', dir=target.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as handle:
                handle.write(body)
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    for target in stale:
        target.unlink()
        parent = target.parent
        while parent != root:
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent
    return {'ok': not diagnostics, 'status': 'partial' if diagnostics else 'complete',
            'diagnostics': diagnostics, 'authority': False, 'revision': state['revision'], 'files': len(files),
            'scope': 'governance' if governance_only else 'notebook',
            'display_language': resolve_language(state, language), 'layout_language': _layout_language(),
            'removed_obsolete_views': len(stale), 'preserved_modified_views': retained, 'unchanged_files': unchanged,
            **({'preserved_ar_sidecars': ar_preserved} if not governance_only else {}),
            'entry': str((root / 'README.md').absolute())}


def refresh_on_session_close(root: Path, course_id: str | None = None, *, language: str | None = None) -> dict:
    """Refresh home and memory, plus the course index and course home for a known course."""
    store = Journal(Path(root))
    with store._lock():
        main_state = store._read_locked()[0]
        from t2ag_next.service.context import display_snapshot_locked
        state = display_snapshot_locked(store, main_state)
        reader = SimpleNamespace(root=store.root, path=store.path,
            read_blob=lambda sha: store._verify_blob(sha, return_bytes=True))
        result = _refresh_on_session_close_locked(reader, state, course_id=course_id, language=language)
        if 'stream_revisions' in state:
            result['stream_revisions'] = state['stream_revisions']
        return result


@localized()
def _refresh_on_session_close_locked(store, state, *, course_id=None, language=None):
    view_root = store.root if store.path != store.root else store.root / 'derived' / 'notebook'
    manifest_path = view_root / '.notebook-manifest.json'
    previous = {}
    manifest = {}
    if manifest_path.exists():
        require(not manifest_path.is_symlink() and not (getattr(manifest_path.lstat(), 'st_file_attributes', 0) & 0x400),
                'VIEW_PATH', 'Do not read a linked notebook manifest.')
        try:
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
            previous = manifest['files']
            require(manifest.get('schema') == 't2ag.notebook-files.v1' and isinstance(previous, dict),
                    'VIEW_MANIFEST', 'The notebook file manifest is invalid.')
        except (OSError, ValueError, KeyError) as error:
            raise DomainError('VIEW_MANIFEST', 'Cannot read the notebook file manifest.') from error
    for name in previous:
        require(isinstance(name, str) and not re.search(r'[:\\]', name) and not PurePosixPath(name).is_absolute()
                and all(part not in {'', '.', '..'} for part in name.split('/')) and name.endswith(('.md', '.json')),
                'VIEW_MANIFEST', 'The notebook manifest contains an unsafe path.')

    paths = notebook_paths(store, state)
    has_migration = bool(entities(state, 'legacy_file') or entities(state, 'rule_contract'))
    domains = _domains_map(has_migration)

    memory_body = render(store, state, 'memory', view_paths=paths)
    for _, legacy_mem_path in _memory_original_paths(state):
        memory_body = _append_before_footer(
            memory_body,
            '\n' + _link(_t('旧版工作记忆全文（含人工决策与问题，未自动转为当前规则）'), legacy_mem_path, 'memory.md') + '\n',
        )

    root_body = _root_readme(state, domains)
    existing_readme = view_root / 'README.md'
    if existing_readme.is_file() and 'README.md' in previous:
        if hashlib.sha256(existing_readme.read_bytes()).hexdigest() == previous['README.md']:
            old_text = existing_readme.read_text(encoding='utf-8')
            old_core = old_text[:-len(_footer())] if old_text.endswith(_footer()) else old_text
            for marker in ('\n## 阅读页刷新不完整\n', '\n## Notebook refresh incomplete\n'):
                if marker in old_core:
                    root_body = _append_before_footer(root_body, old_core[old_core.index(marker):])
                    break

    target_files = {
        'README.md': root_body,
        'memory.md': memory_body,
    }

    if course_id and get(state, 'course', course_id, False) is not None and ('course', course_id) in paths:
        course_page = paths[('course', course_id)]
        course_body = render(store, state, 'course', course_id, view_paths=paths)
        if _course_has_history_index(state, course_id):
            history_index = str(PurePosixPath(course_page).parent) + _p('/历史课堂/README.md')
            course_body = _append_before_footer(
                course_body,
                _t('\n## 历史课堂\n\n') + _link(_t('完整历史课堂、习题与原答'), history_index, course_page) + '\n',
            )
        target_files[course_page] = course_body
        courses_index = _p('40_课程') + '/README.md'
        target_files[courses_index] = _render_courses_index(store, state, paths, domains)

    hashes = {name: hashlib.sha256(body.encode('utf-8')).hexdigest() for name, body in target_files.items()}
    conflicts = []
    for name in sorted(target_files):
        target = view_root / name
        for path in (target, *target.parents):
            require(not path.is_symlink() and not (path.exists() and getattr(path.lstat(), 'st_file_attributes', 0) & 0x400),
                    'VIEW_PATH', 'Do not overwrite linked view paths.')
        if target.exists():
            if not target.is_file():
                conflicts.append(name)
            else:
                current = hashlib.sha256(target.read_bytes()).hexdigest()
                if current not in {previous.get(name), hashes[name]}:
                    conflicts.append(name)
    if conflicts:
        raise DomainError('VIEW_CONFLICT', 'Readable pages contain user edits or conflicting files; no pages were written.',
                          {'paths': conflicts, 'write': False})

    prior_revisions = manifest.get('page_revisions', {})
    updated_revisions = {
        name: (prior_revisions[name] if name in previous and previous[name] == hashes[name] and name in prior_revisions
               else state['revision'])
        for name in target_files
    }
    subset_entity_paths = {
        kind + '/' + identity: path
        for (kind, identity), path in paths.items()
        if path in target_files
    }
    to_write = dict(target_files)
    to_write['.notebook-manifest.json'] = json.dumps({
        'schema': 't2ag.notebook-files.v1',
        'revision': manifest.get('revision', state['revision']),
        'governance_revision': state.get('stream_revisions', {}).get('governance', manifest.get('governance_revision', state['revision'])),
        'page_revisions': {**prior_revisions, **updated_revisions},
        'stream_revisions': state.get('stream_revisions', {'transactions': state['revision']}),
        'files': {**previous, **hashes},
        'layout_language': _layout_language(),
        'layout_version': LAYOUT_VERSION,
        'entity_paths': {**manifest.get('entity_paths', {}), **subset_entity_paths},
    }, ensure_ascii=False, indent=2) + '\n'

    for name, body in to_write.items():
        if name != '.notebook-manifest.json' and name in previous and _page_unchanged(view_root / name, body, previous[name]):
            continue
        target = view_root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix='.view-', dir=target.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as handle:
                handle.write(body)
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    return {
        'ok': True,
        'refreshed': sorted(target_files),
        'mode': 'session_close_partial',
        'authority': False,
        'revision': state['revision'],
        'display_language': resolve_language(state, language),
        'layout_language': _layout_language(),
    }
