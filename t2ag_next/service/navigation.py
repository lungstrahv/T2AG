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
    'block.supplement.record': ('CL-DELIVERY-02', 'Refresh the handout to include the extension.'),
    'activity.save': ('CL-SAVE-02', 'Resume at the saved stop with the current gate intact.'),
    'activity.close.propose': ('CL-CLOSE-01', 'Save the full review and ask for the actual closing decision.'),
}
_ASSESSMENT_HINTS = {
    'ask_feeling': 'Ask for feeling and questions before offering a new block.',
    'resolve_question': 'Address the open question before asking for a feeling again.',
    'address_response': 'Stay on this block. Discuss the latest response and invite another answer.',
}
_PERMISSION_STOPS = {'authorization', 'ready', 'start'}
EXERCISE_RECEIPTS = frozenset({'attempt.receive', 'attempt.submit', 'review.record', 'attempt.help.declare', 'activity.save'})
ASSESSMENT_RECEIPTS = frozenset({
    'comprehension.assess', 'comprehension.record', 'comprehension.correct',
    'attempt.submit', 'review.record', 'attempt.help.declare', 'hint.record', 'session.close',
    'retest.plan', 'retest.problem.prepare', 'retest.problem.present', 'retest.execution.start',
    'retest.execution.record', 'retest.execution.exception.resolve', 'retest.execution.end',
    'mistake.retest', 'retest.result',
})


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


def _issued_ticket(row):
    return (row['kind'] == 'ticket' and row['data'].get('purpose') == 'next_block'
            and row['data'].get('status') == 'issued')


def _ticket_constraints():
    return [{'code': 'issued_next_block_ticket', 'blocks': ['lesson.prepare_next']}]


def _presentation_navigation():
    return _nav('G.presentation', 'resume-source', 'CL-GUIDE-07',
                constraints=_ticket_constraints())


def _current_delivery(state, activity_id, ticket):
    """Point to the presentation checks, without granting permission or planning a write."""
    from t2ag_next.domains.course.shared import _unclosed_questions, digest

    if ticket.get('activity_id') != activity_id or not ticket.get('block_id'):
        return False
    block = get(state, 'block', ticket['block_id'], False) or {}
    return (block.get('activity_id') == activity_id and block.get('status') == 'planned'
            and bool(block.get('body')) and ticket.get('body_sha256') == block.get('body_sha256')
            and digest(block['body']) == ticket.get('body_sha256')
            and not _unclosed_questions(state, activity_id, gate=True))


def _exercise_navigation(decision):
    action = decision['action']
    if action == 'retest':
        return _nav('G.retest_entry', 'retest', 'CL-RETEST-01', step=action)
    if action == 'wait':
        return _nav('G.resume', 'resume-source', 'CL-ENTRY-03', step=action)
    return _nav('G.exercise_evidence', 'feedback-save', 'CL-SAVE-02', step=action)


def attach_exercise(state, activity_id, ctx, *, mode=None):
    """Align the two pickup views without changing a stored cursor or study note."""
    from t2ag_next.domains.course.exercise_continuation import decide
    from t2ag_next.domains.course.feedback import course_pending
    activity = get(state, 'activity', activity_id)
    if activity.get('status') in ('completed', 'closed_incomplete') and ctx.get('saved_note'):
        ctx['saved_note'] = {'id': ctx['saved_note']['id'], 'status': 'historical'}
    # Keep cross-activity obligations visible without exporting original text
    # or steering a paused learner into another activity.
    if activity.get('course_id'):
        work = course_pending(state, activity['course_id'])
        if work:
            ctx['course_feedback'] = work
    decision = decide(state, activity_id, mode=mode)
    if not decision:
        return
    ctx['exercise_continuation'] = decision
    note = ctx.get('saved_note')
    if note and (decision['note_status'] != 'current' or decision['action'] in ('wait', 'retest')):
        ctx['saved_note'] = {'id': note['id'], 'status': decision['note_status']}
    cursor = ctx['cursor']
    waiting = ctx.get('waiting_for', cursor.get('waiting_for'))
    if waiting in {'confirm_close', 'recover_missing_close_body'}:
        return
    ctx['gate_navigation'] = _exercise_navigation(decision)
    if waiting in _PERMISSION_STOPS or waiting in (None, 'activity_start'):
        action = decision['action']
        ctx['waiting_for'] = {'review': 'teacher_review', 'check': 'teacher_check',
                              'wait_student': 'student_response'}.get(action, action)
        cursor.update(waiting_for=ctx['waiting_for'], next_action=action)


def for_teaching(state, activity_id, session_id, waiting_for, *, learning_ready=False):
    constraints = []
    session = get(state, 'session', session_id, False) if session_id else None
    if session and session.get('status') == 'active' and session.get('activity_id') == activity_id:
        tickets = [row['data'] for row in state['objects'].values()
                   if _issued_ticket(row) and row['data'].get('session_id') == session_id]
        if tickets:
            constraints = _ticket_constraints()
        if (learning_ready and session.get('readiness') == 'ready' and len(tickets) == 1
                and waiting_for in _PERMISSION_STOPS and _current_delivery(state, activity_id, tickets[0])):
            return _presentation_navigation()
    if waiting_for in {'confirmation', 'comprehension', 'feeling', 'questions'}:
        return _nav('G.block_confirmation', 'feedback-save', 'CL-BLOCK-03', constraints=constraints)
    if waiting_for in {'confirm_close', 'recover_missing_close_body'}:
        return _nav('G.close', 'save-close', 'CL-SAVE-02', constraints=constraints)
    if waiting_for == 'authorization' and not constraints:
        from t2ag_next.domains.course.exercise_continuation import decide
        exercise = decide(state, activity_id)
        if exercise:
            return _exercise_navigation(exercise)
        return _nav('G.block_permission', 'resume-source', 'CL-GUIDE-06')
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
        steps = request.get('payload', {}).get('steps', [])
        last = steps[-1] if steps else {}
        effects = result.get('effects', [])
        cursor_effect = next((row for row in reversed(effects) if row['kind'] == 'cursor'), None)
        exercise = result.get('exercise_continuation')
        nav = _batch_ticket_navigation(steps, result)
        if nav is None and cursor_effect:
            cursor = cursor_effect['data']
            waiting = cursor.get('waiting_for')
            if waiting in {'confirmation', 'comprehension', 'feeling', 'questions'}:
                nav = _nav('G.block_confirmation', 'feedback-save', 'CL-BLOCK-03')
                if last.get('action') == 'comprehension.assess':
                    _assessment_hint(nav, last, cursor)
            elif waiting in {'confirm_close', 'recover_missing_close_body'}:
                nav = _nav('G.close', 'save-close', 'CL-CLOSE-01')
            elif (exercise and cursor_effect.get('id') == exercise['activity_id']
                  and waiting in _PERMISSION_STOPS):
                # A trailing question can leave the session's opening cursor unchanged.
                nav = (_after_commit(last, result) if last.get('action') == 'session.close'
                       else _exercise_navigation(exercise))
            else:
                nav = _nav('G.block_permission' if waiting == 'authorization' else 'G.resume',
                           'resume-source', 'CL-BATCH-01')
        elif nav is None:
            for step in reversed(steps):
                if step.get('action') == 'ticket.issue':
                    continue  # Only a matching final ticket effect can guide delivery.
                nav = after_commit(step, result)
                if nav is not None:
                    break
        if warnings and nav is not None:
            nav['warnings'] = list(warnings)
        return nav
    action = request.get('action')
    if result.get('exercise_continuation') and action in EXERCISE_RECEIPTS:
        return _exercise_navigation(result['exercise_continuation'])
    navigation = _after_commit(request, result)
    if action == 'ticket.issue' and not navigation:
        return None
    clause = _ACTION_CLAUSES.get(action)
    if action == 'comprehension.assess':
        cursor = next((row['data'] for row in result.get('effects', []) if row['kind'] == 'cursor'), {})
        _assessment_hint(navigation, request, cursor)
    if action == 'criterion.create' and request.get('payload', {}).get('target_kind') != 'block':
        clause = None
    if clause:
        navigation = navigation or _nav('G.resume', 'resume-source', clause[0])
        navigation['next_clause'] = {'id': clause[0], 'summary': clause[1]}
    if warnings and navigation is not None:
        navigation['warnings'] = list(warnings)
    return navigation


def _ticket_matches(payload, row):
    ticket = row['data']
    return (ticket.get('activity_id') and row.get('id') and row['id'] == payload.get('ticket_id')
            and all(ticket.get(k) and ticket[k] == payload.get(k)
                    for k in ('session_id', 'block_id', 'body_sha256')))


def _batch_ticket_navigation(steps, result):
    """Only a same-activity note is known to leave the issued stop unchanged."""
    effects = result.get('effects', [])
    issued = {row['id']: row for row in effects if _issued_ticket(row) and row.get('id')}
    if not issued:
        return None
    for index, step in enumerate(steps):
        if step.get('action') != 'ticket.issue':
            continue
        payload = step.get('payload') or {}
        row = issued.get(payload.get('ticket_id'))
        if not row or not _ticket_matches(payload, row):
            continue
        aid = row['data']['activity_id']
        if all(s['action'] == 'activity.save' and s['payload'].get('id') == aid for s in steps[index + 1:]):
            delivery = after_commit(step, result)
            if delivery:
                return delivery
        return _nav('G.resume', 'resume-source', 'CL-ENTRY-03', constraints=_ticket_constraints())
    return None


def _assessment_hint(nav, request, cursor):
    summary = _ASSESSMENT_HINTS.get(cursor.get('next_action'))
    if summary and cursor.get('block_id') and cursor['block_id'] == request.get('payload', {}).get('block_id'):
        nav['next_clause'] = {'id': 'CL-BLOCK-03', 'summary': summary}


def _after_commit(request, result):
    """Use only confirmed effects; never reread a later snapshot as this receipt."""
    action = request.get('action', '')
    effects = result.get('effects', [])
    if action == 'ticket.issue':
        issued = [row for row in effects if _issued_ticket(row)]
        payload = request.get('payload')
        if len(issued) == 1 and (payload is None or _ticket_matches(payload, issued[0])):
            aid = issued[0]['data'].get('activity_id')
            if all(e.get('id') == aid and e['data'].get('waiting_for') in _PERMISSION_STOPS
                   for e in effects if e['kind'] == 'cursor'):
                return _presentation_navigation()
        return None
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
