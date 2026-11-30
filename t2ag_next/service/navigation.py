"""Compact pointers to existing gates; no permissions, mutations or guessed state."""
from pathlib import Path

from t2ag_next.core.model import get

_DEFENSE = 'Keep answers and later solution steps out of independent work.'
_ACTION_CLAUSES = {
    'session.opening': ('CL-BLOCK-01', 'Give a short opening and show the route.'),
    'lesson.prepare_next': ('CL-BLOCK-02', 'Use the current Scope and seek actual next-block permission.'),
    'criterion.create': ('CL-BLOCK-04', 'Freeze the criterion and obtain actual permission before the answer.'),
    'ticket.issue': ('CL-DELIVERY-01', 'Choose handout delivery or work through the core in dialogue.'),
    'block.present': ('CL-BLOCK-03', 'Assess the actual answer with its frozen criterion and credit the help given.'),
    'comprehension.assess': ('CL-BLOCK-03', 'Ask for feeling and questions before offering a new block.'),
    'block.supplement.record': ('CL-DELIVERY-02', 'Refresh the handout to include the extension.'),
    'activity.save': ('CL-SAVE-02', 'Resume at the saved stop with the current gate intact.'),
    'activity.close.propose': ('CL-CLOSE-01', 'Save the full review and ask for the actual closing decision.'),
}


def compact_teaching_rules(state, course):
    from t2ag_next.projections.views import teaching_rules
    from t2ag_next import action_registry
    if action_registry.CURRENT >= 6 and 'stream_revisions' not in state:
        return {'defense': _DEFENSE, 'read': ['read', 'continuation', course['id']]}
    return {'defense': _DEFENSE, 'active': [row['id'] for row in teaching_rules(state, course)]}


def _nav(gate, skill, clause, step=None, constraints=()):
    result = {'schema_version': 1, 'gate': gate, 'skill': 'builtin/' + skill,
              'clause': clause, 'constraints': list(constraints)}
    if step:
        result['step'] = step
    return result


def for_teaching(state, activity_id, session_id, waiting_for):
    constraints = []
    session = get(state, 'session', session_id, False) if session_id else None
    if session and session.get('status') == 'active' and session.get('activity_id') == activity_id:
        if any(row['kind'] == 'ticket' and row['data'].get('session_id') == session_id
               and row['data'].get('purpose') == 'next_block' and row['data'].get('status') == 'issued'
               for row in state['objects'].values()):
            constraints.append({'code': 'issued_next_block_ticket', 'blocks': ['lesson.prepare_next']})
    if constraints or waiting_for == 'authorization':
        return _nav('G.block_permission', 'resume-source', 'CL-GUIDE-06', constraints=constraints)
    if waiting_for in {'confirmation', 'comprehension', 'feeling', 'questions'}:
        return _nav('G.block_confirmation', 'feedback-save', 'CL-BLOCK-03', constraints=constraints)
    if waiting_for in {'confirm_close', 'recover_missing_close_body'}:
        return _nav('G.close', 'save-close', 'CL-SAVE-02', constraints=constraints)
    return _nav('G.resume', 'resume-source', 'CL-ENTRY-03', constraints=constraints)


def _collect_supplement_warnings(request):
    from t2ag_next.domains.course.learning import supplement_warnings
    action = request.get('action')
    if action == 'block.supplement.record':
        return supplement_warnings(request.get('payload') or {})
    if action == '__journal_batch__':
        collected = []
        for step in request.get('payload', {}).get('steps', []):
            if isinstance(step, dict) and step.get('action') == 'block.supplement.record':
                collected.extend(supplement_warnings(step.get('payload') or {}))
        return collected
    return []


def after_commit(request, result):
    if result.get('replayed'):
        return None  # Historical effects do not describe the current gate.
    warnings = _collect_supplement_warnings(request)
    if warnings:
        existing = result.setdefault('warnings', [])
        for w in warnings:
            if w not in existing:
                existing.append(w)
    if request.get('action') == '__journal_batch__':
        cursor = next((row['data'] for row in reversed(result.get('effects', [])) if row['kind'] == 'cursor'), None)
        if cursor:
            waiting = cursor.get('waiting_for')
            if waiting in {'confirmation', 'comprehension', 'feeling', 'questions'}:
                nav = _nav('G.block_confirmation', 'feedback-save', 'CL-BLOCK-03')
            elif waiting in {'confirm_close', 'recover_missing_close_body'}:
                nav = _nav('G.close', 'save-close', 'CL-CLOSE-01')
            else:
                nav = _nav('G.block_permission' if waiting == 'authorization' else 'G.resume',
                           'resume-source', 'CL-BATCH-01')
            if warnings:
                nav['warnings'] = list(warnings)
            return nav
        for step in reversed(request.get('payload', {}).get('steps', [])):
            navigation = after_commit(step, result)
            if navigation is not None:
                if warnings and 'warnings' not in navigation:
                    navigation['warnings'] = list(warnings)
                return navigation
        return None
    navigation = _after_commit(request, result)
    action = request.get('action')
    clause = _ACTION_CLAUSES.get(action)
    if action == 'criterion.create' and request.get('payload', {}).get('target_kind') != 'block':
        clause = None
    if clause:
        navigation = navigation or _nav('G.resume', 'resume-source', clause[0])
        navigation['next_clause'] = {'id': clause[0], 'summary': clause[1]}
    if warnings and navigation is not None:
        navigation['warnings'] = list(warnings)
    return navigation


def _after_commit(request, result):
    """Use only confirmed effects; never reread a later snapshot as this receipt."""
    action = request.get('action', '')
    effects = result.get('effects', [])
    if action == 'ticket.issue':
        issued = any(row['kind'] == 'ticket' and row['data'].get('purpose') == 'next_block'
                     and row['data'].get('status') == 'issued' for row in effects)
        constraints = [{'code': 'issued_next_block_ticket', 'blocks': ['lesson.prepare_next']}] if issued else []
        return _nav('G.presentation', 'resume-source', 'CL-GUIDE-07', constraints=constraints)
    if action in {'block.present', 'comprehension.submit', 'comprehension.record', 'comprehension.correct',
                  'comprehension.assess', 'comprehension.attribute_retrospective'}:
        return _nav('G.block_confirmation', 'feedback-save', 'CL-BLOCK-03')
    if action == 'attempt.help.declare' and request.get('payload', {}).get('target', {}).get('kind') == 'block':
        return _nav('G.block_confirmation', 'feedback-save', 'CL-BLOCK-03')
    if action in {'attempt.submit', 'review.record', 'attempt.help.declare'}:
        return _nav('G.exercise_evidence', 'feedback-save', 'CL-SAVE-02')
    if action == 'retest.execution.end':
        execution = next((row['data']['execution'] for row in effects
                          if row['kind'] == 'retest_plan' and row['data'].get('execution')), {})
        if any(row.get('status') == 'open' for row in execution.get('exceptions', [])):
            return _nav('G.retest_credit', 'retest', 'CL-RETEST-02')
        return _nav('G.resume', 'resume-source', 'CL-ENTRY-03')
    if action.startswith('retest.') or action == 'mistake.retest':
        return _nav('G.retest_credit' if action in {'mistake.retest', 'retest.result', 'retest.execution.exception.resolve'}
                    else 'G.retest_entry', 'retest', 'CL-RETEST-02' if action == 'mistake.retest' else 'CL-RETEST-01')
    if action.startswith(('session.close', 'activity.close.', 'course.close.')):
        return _nav('G.close', 'save-close', 'CL-SAVE-02')
    return None


def build_chat_delivery_floor(*, path: str, body_line: int, body_delivery: str = 'log_first',
                              teaching_mode: str = 'handout_guided', language: str = 'zh') -> dict:
    """Recency anti-spam reminder returned right after lesson-stage."""
    zh = language == 'zh'
    filename = Path(path).name or 'teaching_log.md'
    short_link = f'{filename}#L{body_line}'
    full_link = f'{Path(path).as_posix()}#L{body_line}'
    if body_delivery == 'log_first':
        three_lines = (
            [
                f'① 首行独立成行给出可点链接：{short_link}（{full_link}）',
                '② 一句本块路标说明（严禁在聊天框重贴讲义正文或推导全文）',
                '③ 末尾单句当前门确认短问（例题首块只给题面停下等思路，长证明一次只走一支）',
            ]
            if zh else
            [
                f'1. Standalone clickable reading link on line 1: {short_link} ({full_link})',
                '2. One-sentence block signpost (never repost handout prose or full derivations in chat)',
                '3. Single-sentence gate question at the end (example first block: statement only; long proof: one branch at a time)',
            ]
        )
        summary = (
            f'log_first 三行指路短卡：首行独立链接 {short_link}，一句路标不重贴正文，末尾单句短问。'
            if zh else
            f'log_first 3-line pointer card: standalone link {short_link} on line 1, 1-sentence signpost without reposting body, 1-sentence gate question at end.'
        )
    else:
        three_lines = (
            [
                f'① 保留讲义定位链接：{short_link}',
                '② 单步推进当前块（例题首块只给题面等思路，长证明一次只走一支）',
                '③ 末尾单句当前门确认短问',
            ]
            if zh else
            [
                f'1. Keep reading reference: {short_link}',
                '2. Advance one block step at a time (example first block: statement only; long proof: one branch at a time)',
                '3. End with a single-sentence gate question',
            ]
        )
        summary = (
            '单步课堂交付：每轮只推进一块，末尾只留单句确认短问。'
            if zh else
            'Single-step classroom delivery: advance one block per turn and end with one focused question.'
        )
    return {
        'body_delivery': body_delivery,
        'teaching_mode': teaching_mode,
        'format': 'three_line_pointer_card' if body_delivery == 'log_first' else 'single_step_card',
        'reading_link': short_link,
        'full_link': full_link,
        'summary': summary,
        'three_line_card': three_lines,
    }


def lesson_stage(instance, ticket_id, *, language=None, page_turn=None):
    """Stage authorized lesson body and include chat_delivery_floor recency reminder."""
    from t2ag_next.projections.lesson_log import stage_lesson_body
    return stage_lesson_body(instance, ticket_id, language=language, page_turn=page_turn)


def build_three_line_card(*, path, body_line, signpost, question, language="zh"):
    """Format the real staged location as a clickable three-line reply."""
    from urllib.parse import quote
    label = "阅读讲义" if language == "zh" else "Read the handout"
    target = quote(Path(path).absolute().as_posix(), safe="/:@-._~") + ":" + str(body_line)
    return f"[{label}](<{target}>)\n{signpost}\n{question}"
