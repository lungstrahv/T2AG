"""Course-level daily retests. Existing whole-group checks retain their original route."""
from copy import deepcopy

from t2ag_next.core.model import DomainError, fields, get, put, require, require_student, version
from . import episode_evidence as evidence, retests, retest_targets
from .shared import (_class_anchor, _course_activity, _list, _new, _number, _objects,
                     _read, _teacher, _text, _timestamp, digest)


def method_context(state, course_id, *, session_id=None, problem_id=None):
    """Evaluate the current activity and exam boundary at the point of delivery."""
    result = {'allowed': False, 'reason': 'unverified_context', 'activity_id': None,
              'plan_id': None, 'slot_index': None, 'exam_ids': []}
    if not isinstance(course_id, str) or not course_id.strip():
        return result
    exams = [identity for identity, exam in _objects(state, 'exam')
             if exam.get('status') in ('open', 'submitted', 'flagged')
             or (exam.get('status') != 'graded' and exam.get('course_id') in (None, course_id))]
    if exams:
        return {**result, 'reason': 'exam_restricted', 'exam_ids': sorted(exams)}
    course = get(state, 'course', course_id, False) or {}
    aid = course.get('current_activity_id')
    if not aid or course.get('retired') or course.get('status') != 'ongoing' or course.get('uncertainties'):
        return result
    activity = get(state, 'activity', aid, False) or {}
    if activity.get('course_id') != course_id or activity.get('retired') or activity.get('uncertainties'):
        return result
    result['activity_id'] = aid
    if session_id:
        session = get(state, 'session', session_id, False) or {}
        if (session.get('status') != 'active' or session.get('activity_id') != aid
                or session.get('course_id') != course_id):
            return result
    if problem_id:
        exercise = get(state, 'exercise', aid, False) or {}
        if exercise.get('course_id') != course_id or problem_id not in exercise.get('problems', {}):
            return result
        binding = exercise.get('presentations', {}).get(problem_id)
        if binding:
            result.update(plan_id=binding['plan_id'], slot_index=binding['slot_index'])
        elif problem_id in exercise.get('prepared_retests', {}) or exercise.get('purpose') == 'retest':
            return result
    return {**result, 'allowed': True, 'reason': None}


def _daily():
    require(evidence.rules10(), 'RULES10_REQUIRED', 'Daily retests require classroom rules10.')


def decide(state, request, p):
    """A teacher's choice changes the next action, never the recorded cycle."""
    _daily()
    fields(p, 'course_id', 'mistake_id', 'disposition', 'reason', 'episode')
    teacher = _teacher(request)
    mid = p['mistake_id']
    mistake = _read(state, request, 'mistake', mid)
    retests._require_cause(state, mistake)
    require(mistake['course_id'] == p['course_id'], 'RETEST_COURSE', 'Choose an actual course target.')
    require(p['disposition'] in ('special', 'observe', 'reteach', 'sufficient'), 'RETEST_DECISION',
            'Choose targeted practice, observation, reteaching or sufficient evidence.')
    basis = evidence.answer_basis(state, p['episode'])
    current = evidence.effective_judgment(state, p['episode'])
    require(basis and basis['course_id'] == p['course_id'] and current['effective'],
            'RETEST_EVIDENCE', 'Use an effective judgment from this course.')
    if p['disposition'] == 'sufficient':
        require(current['verdict'] == 'correct' and current['independent'] == 'verified',
                'RETEST_EVIDENCE', 'A correct assisted repetition alone cannot demonstrate independent mastery.')
    timing = p.get('timing', 'opening')
    require(timing in ('opening', 'during', 'after', 'later'), 'RETEST_DECISION',
            'Choose the actual time for targeted observation or review.')
    decision = {'disposition': p['disposition'], 'reason': _text(p['reason'], 'reason'),
                'episode': deepcopy(p['episode']), 'judgment_ref': current['judgment_ref'],
                'timing': timing,
                'recurrences': len(mistake.get('recurrences', [])), 'credits': len(mistake.get('retests', [])),
                'teacher': teacher}
    mistake.setdefault('teaching_decisions', []).append(decision)
    return [put('mistake', mid, mistake)]


def _execution(state, request, p):
    fields(p, 'plan_id', 'session_id')
    plan = _read(state, request, 'retest_plan', p['plan_id'])
    session, activity, course = retests._execution_context(state, request, p['session_id'])
    aid = session['activity_id']
    execution = plan.get('execution') or {}
    require(plan.get('group_id') and plan.get('status') == 'pending'
            and execution.get('status') == 'running' and execution.get('current_session_id') == p['session_id']
            and plan['course_id'] == session['course_id'] and execution.get('activity_id') == aid
            and course.get('current_activity_id') == aid,
            'RETEST_EXECUTION_STATE', 'Use the active course retest session.')
    require(method_context(state, plan['course_id'], session_id=p['session_id'])['allowed'],
            'EXAM_ISOLATION', 'Do not enter daily teaching in a restricted examination.')
    return plan, aid, _read(state, request, 'exercise', aid)


def _source(state, request, cid, slot):
    if slot.get('checkpoint_id'):
        cp = _read(state, request, 'checkpoint', slot['checkpoint_id'])
        original, _ = _course_activity(state, request, cp['activity_id'])
        require(cp['status'] == 'confirmed' and original['course_id'] == cid
                and original['status'] in ('completed', 'closed_incomplete', 'ongoing', 'pending_close'),
                'RETEST_EXECUTION_SOURCE_UNVERIFIED', 'Use a confirmed checkpoint from actual earlier course learning.')
        return {'kind': 'checkpoint', 'id': slot['checkpoint_id']}
    fields(slot, 'mistake_id')
    mistake = _read(state, request, 'mistake', slot['mistake_id'])
    require(mistake['course_id'] == cid and (mistake.get('original_attempt_id') or mistake.get('response_id')),
            'RETEST_EXECUTION_SOURCE_UNVERIFIED', 'Use retained learning evidence from this course.')
    retests._require_cause(state, mistake)
    require(retests.targeted(state, mistake), 'RETEST_DECISION', 'Recheck the current teaching decision for this target.')
    return {'kind': 'mistake', 'id': slot['mistake_id']}


def prepare(state, request, p):
    """Freeze the current problem without moving the ordinary exercise rubric."""
    _daily()
    require(not {'retest_rule', 'retest_targets'} & p.keys(), 'OBJECTIVES_INVALID',
            'Prepare a single retest_target for this daily problem.')
    fields(p, 'problem_id', 'criterion_id', 'slot_index', 'rubric', 'known_help')
    teacher = _teacher(request)
    plan, aid, exercise = _execution(state, request, p)
    slot = retests._slot_index(plan, p['slot_index'])
    source = _source(state, request, plan['course_id'], slot)
    pid, rid = _text(p['problem_id'], 'problem_id'), p['criterion_id']
    _new(state, 'criterion', rid)
    require(not slot.get('binding') and pid not in exercise.get('prepared_retests', {}),
            'RETEST_SLOT_OCCUPIED', 'A prepared slot or problem already exists.')
    if source['kind'] == 'checkpoint':
        require(pid not in exercise['problems'], 'PROBLEM_EXISTS', 'Use a distinct recall problem.')
        body = _text(p.get('text'), 'text')
        exercise['problems'][pid] = {'text': body, 'origin': 'checkpoint_recall',
                                    'coverage_checkpoint_ids': [source['id']]}
        exercise.setdefault('retest_ids', []).append(pid)
        exercise['teaching_sequence'].append(pid)
    else:
        fields(p, 'variant_id')
        variant = _read(state, request, 'variant', p['variant_id'])
        problem = exercise['problems'].get(pid, {})
        body = variant['body']
        require(variant['mistake_id'] == source['id'] and variant['activity_id'] == aid
                and variant['problem_id'] == pid and problem.get('variant_id') == p['variant_id']
                and problem.get('text') == body and p.get('text', body) == body,
                'RETEST_VARIANT', 'Bind the exact approved problem and variant.')
    require(not any(any(a['problem_id'] == pid for a in get(state, 'attempt', item)['answers'])
                    for item in exercise['attempt_ids']), 'CRITERION_TOO_LATE', 'This problem has already been answered.')
    known = _list(p['known_help'], 'known_help', nonempty=False)
    for event in known:
        fields(event, 'level', 'content', 'occurred')
        require(event['level'] in evidence.HELP_LEVELS, 'HINT_LEVEL', 'Retain actual support at its real level.')
        exercise['assistance'].append({'id': request['request_id'] + '/' + str(len(exercise['assistance'])),
            'problem_id': pid, 'session_id': p['session_id'], 'level': event['level'],
            'content': _text(event['content'], 'content'), 'teacher': teacher,
            'occurred': evidence._checked_occurrence(state, event['occurred'], plan['course_id'])})
    rubric = {'target_kind': 'exercise', 'target_id': aid, 'rubric': _text(p['rubric'], 'rubric'),
              'problem_ids': [pid], 'max_scores': {pid: slot['max_score']},
              'created_by': teacher, 'plan_id': p['plan_id'], 'slot_index': p['slot_index']}
    if 'objectives' in slot:
        rubric['objectives'] = {pid: deepcopy(slot['objectives'])}
        evidence.validate_objectives(rubric)
    if 'retest_target' in p:
        rubric['retest_targets'] = {pid: deepcopy(p['retest_target'])}
        retest_targets.freeze(state, request, exercise, rubric, daily=True)
    binding = {'plan_id': p['plan_id'], 'slot_index': p['slot_index'], 'problem_id': pid,
               'criterion_id': rid, 'source_ref': source, 'body_sha256': digest(body), 'activity_id': aid,
               'criterion_sha256': digest(rubric), 'known_help': deepcopy(known)}
    slot['binding'] = binding
    exercise.setdefault('prepared_retests', {})[pid] = deepcopy(binding)
    return [put('exercise', aid, exercise), put('criterion', rid, rubric), put('retest_plan', p['plan_id'], plan)]


def present(state, request, p):
    _daily()
    fields(p, 'slot_index', 'problem_id', 'criterion_id', 'body_sha256', 'presented_at', 'presentation_ref')
    teacher = _teacher(request)
    plan, aid, exercise = _execution(state, request, p)
    slot = retests._slot_index(plan, p['slot_index'])
    _source(state, request, plan['course_id'], slot)
    pid = p['problem_id']
    binding = slot.get('binding')
    require(binding and binding == exercise.get('prepared_retests', {}).get(pid)
            and binding['criterion_id'] == p['criterion_id'] and binding['body_sha256'] == p['body_sha256']
            and digest(exercise['problems'][pid]['text']) == binding['body_sha256']
            and digest(_read(state, request, 'criterion', p['criterion_id'])) == binding['criterion_sha256'],
            'RETEST_BINDING', 'Present exactly the approved question and frozen criterion.')
    require(pid not in exercise.get('presentations', {}), 'RETEST_PRESENTED', 'Resume the original presentation.')
    _timestamp(p['presented_at'])
    record = {**binding, 'session_id': p['session_id'], 'presented_at': p['presented_at'],
              'presentation_ref': _text(p['presentation_ref'], 'presentation_ref'), 'teacher': teacher,
              'criterion_version': version(state, 'criterion', p['criterion_id'])}
    goal = retest_targets.target(get(state, 'criterion', p['criterion_id']), pid)
    if goal:
        record['authorized_review_sheet_versions'] = retests.authorized_review_sheets(
            state, aid, goal['mistake_id'], goal['variant_id'], presented_at=p['presented_at'])
    exercise.setdefault('presentations', {})[pid] = record
    slot['presented_at'] = p['presented_at']
    return [put('exercise', aid, exercise), put('retest_plan', p['plan_id'], plan)]


def receive(state, request, p):
    """Persist one original before independent per-fragment attribution and review."""
    _daily()
    fields(p, 'activity_id', 'message_id', 'submitted_at', 'fragments')
    actor = require_student(request)
    aid, mid = p['activity_id'], _text(p['message_id'], 'message_id')
    original = _text(actor['text'], 'original answer')
    exercise = _read(state, request, 'exercise', aid)
    activity, course = _course_activity(state, request, aid)
    require(course.get('status') == 'ongoing' and activity['course_id'] == exercise['course_id'],
            'COURSE_NOT_ONGOING', 'Retain the answer in the original course.')
    _timestamp(p['submitted_at'])
    messages = exercise.setdefault('received', {})
    require(mid not in messages, 'SUBMISSION_EXISTS', 'Use the retained original for this message.')
    fragments = []
    for row in _list(p['fragments'], 'fragments'):
        fields(row, 'fragment_id', 'spans')
        marker = _text(row['fragment_id'], 'fragment_id')
        spans = _list(row['spans'], 'spans')
        require(not any(f['fragment_id'] == marker for f in fragments)
                and all(isinstance(pair, list) and len(pair) == 2 and all(type(n) is int for n in pair)
                        and 0 <= pair[0] < pair[1] <= len(original) for pair in spans),
                'SUBMISSION_FRAGMENT', 'Use distinct fragment IDs and valid original character ranges.')
        fragments.append({'fragment_id': marker, 'spans': deepcopy(spans), 'problem_id': row.get('problem_id')})
    messages[mid] = {'student': actor, 'submitted_at': p['submitted_at'], 'fragments': fragments}
    if evidence.rules11():
        # Batch steps share a revision. Keep the problem bindings visible at
        # this step, before an unassigned fragment can acquire a problem ID.
        frozen = dict(exercise.get('retest_criteria', {}))
        frozen.update({pid: row['criterion_id'] for pid, row in exercise.get('prepared_retests', {}).items()
                       if row['source_ref']['kind'] == 'mistake'})
        messages[mid]['frozen_criteria'] = frozen
    return [put('exercise', aid, exercise)]


def plan_course(state, request, p):
    _daily()
    fields(p, 'plan_id', 'course_id', 'group_id', 'goals', 'as_of')
    teacher = _teacher(request)
    cid, group = p['course_id'], _text(p['group_id'], 'group_id')
    _new(state, 'retest_plan', p['plan_id'])
    course = _read(state, request, 'course', cid)
    require(course.get('status') == 'ongoing' and not course.get('retired') and not course.get('paused'),
            'COURSE_NOT_ONGOING', 'Resume this course before planning new work.')
    _timestamp(p['as_of'])
    anchor = None
    if p.get('session_id'):
        session, _, _ = retests._execution_context(state, request, p['session_id'])
        require(session['course_id'] == cid, 'RETEST_COURSE', 'Use this course’s session.')
        anchor = _class_anchor(p['session_id'], session)
    slots = []
    sources = []
    for item in _list(p['goals'], 'goals'):
        fields(item, 'goal', 'max_score')
        require(bool(item.get('checkpoint_id')) != bool(item.get('mistake_id')), 'RETEST_GOAL',
                'Choose a single confirmed checkpoint or valid cause per slot.')
        ref = _source(state, request, cid, item)
        require(ref not in sources, 'RETEST_GOAL', 'Do not duplicate a source in this group.')
        sources.append(ref)
        _number(item['max_score'], 'max_score')
        goal = {'kind': 'coverage_recent' if ref['kind'] == 'checkpoint' else 'active_mistake',
                ref['kind'] + '_id': ref['id'], 'goal': _text(item['goal'], 'goal'), 'max_score': item['max_score']}
        if 'objectives' in item:
            evidence.validate_objectives({'target_kind': 'exercise', 'problem_ids': ['slot'],
                                          'objectives': {'slot': item['objectives']}})
            goal['objectives'] = deepcopy(item['objectives'])
        slots.append(goal)
    total = sum(slot['max_score'] for slot in slots)
    if 'pass_score' in p:
        _number(p['pass_score'], 'pass_score')
    require(p.get('total_score', total) == total and p.get('pass_score', 0) <= total,
            'RETEST_SCORE', 'The group total and pass score must agree with all planned slots.')
    # Stable across request IDs, slot order, presentations and session transitions.
    scope = sorted((ref['kind'], ref['id']) for ref in sources)
    for identity, existing in _objects(state, 'retest_plan'):
        if existing.get('course_id') != cid or existing.get('status') == 'invalidated':
            continue
        same_class = anchor and anchor == existing.get('class_session_id', existing.get('session_id'))
        existing_scope = sorted(('checkpoint', row['checkpoint_id']) if row.get('checkpoint_id')
                                else ('mistake', row.get('mistake_id', '')) for row in existing['slots'])
        if existing.get('group_id') == group or (scope == existing_scope and (
                existing['status'] in ('pending', 'paused') or same_class or not (anchor or p.get('new_arrangement')))):
            raise DomainError('RETEST_CLASS_ALREADY_PLANNED', 'Reuse the existing group or identify a real new arrangement.',
                              {'plan_id': identity, 'status': existing['status']})
    data = {'course_id': cid, 'group_id': group, 'as_of': p['as_of'], 'teacher': teacher,
            'session_ids': [], 'class_session_id': anchor, 'slots': slots, 'sources': sources,
            'status': 'pending', 'total_score': total, 'pass_score': p.get('pass_score'), 'results': []}
    if p.get('new_arrangement'):
        data['new_arrangement'] = _text(p['new_arrangement'], 'new_arrangement')
    return [put('retest_plan', p['plan_id'], data)]


def start(state, request, p, plan):
    fields(p, 'session_id', 'purpose', 'presentation_ref', 'occurred')
    teacher = _teacher(request)
    sid, identity = p['session_id'], p['plan_id']
    session, activity, course = retests._execution_context(state, request, sid)
    aid = session['activity_id']
    require(plan['course_id'] == session['course_id'] and course.get('current_activity_id') == aid
            and method_context(state, plan['course_id'], session_id=sid)['allowed'],
            'RETEST_COURSE', 'Use the current ordinary activity of the planned course.')
    require(plan['status'] == 'pending' and not plan.get('execution'),
            'RETEST_EXECUTION_STATE', 'Resume the existing execution instead of starting a second one.')
    exercise = _read(state, request, 'exercise', aid, False)
    if exercise is None and activity['activity_type'] == 'lesson':
        exercise = {'activity_id': aid, 'course_id': plan['course_id'], 'carrier_kind': 'lesson_probes',
                    'problems': {}, 'source_order': [], 'supplemental_ids': [], 'teaching_sequence': [],
                    'assistance': [], 'attempt_ids': [], 'review_ids': []}
    require(exercise and (exercise.get('purpose') == 'retest' or exercise.get('carrier_kind') == 'lesson_probes'),
            'RETEST_CARRIER', 'Use a dedicated exercise or a lesson probe carrier.')
    for _, other in _objects(state, 'retest_plan'):
        execution = other.get('execution') or {}
        require(execution.get('current_session_id') != sid or execution.get('status') != 'running',
                'RETEST_EXECUTION_STATE', 'Pause or finish the running group before starting another.')
    for slot in plan['slots']:
        _source(state, request, plan['course_id'], slot)
    root = session.get('same_class_as') or _class_anchor(sid, session)
    require(not plan['class_session_id'] or plan['class_session_id'] == root, 'RETEST_EXECUTION_STATE',
            'Use the planned actual class, or plan the course group without an opening-session binding.')
    evidence._assert_refs(state, [p['presentation_ref']], course_id=plan['course_id'])
    plan.update(session_id=sid, session_ids=[sid], class_session_id=root)
    plan['execution'] = {'schema_version': 2, 'activity_id': aid, 'class_session_id': root,
                         'status': 'running', 'purpose': _text(p['purpose'], 'purpose'),
                         'scope_refs': deepcopy(plan['sources']), 'current_session_id': sid,
                         'items': [], 'exceptions': [], 'transitions': [],
                         'started': {'session_id': sid, 'presentation_ref': deepcopy(p['presentation_ref']),
                                     'occurred': evidence._checked_occurrence(state, p['occurred'], plan['course_id']),
                                     'actor': teacher}}
    exercise.setdefault('retest_plan_ids', []).append(identity)
    return [put('exercise', aid, exercise), put('retest_plan', identity, plan)]


def release_session(state, request, sid):
    """A session boundary preserves outstanding items. It is never a skip."""
    effects = []
    for pid, plan in _objects(state, 'retest_plan'):
        execution = plan.get('execution') or {}
        if not plan.get('group_id') or execution.get('current_session_id') != sid or execution.get('status') != 'running':
            continue
        plan = _read(state, request, 'retest_plan', pid)
        plan['status'] = plan['execution']['status'] = 'paused'
        plan['execution']['transitions'].append({'action': 'session.close', 'session_id': sid})
        effects.append(put('retest_plan', pid, plan))
    return effects


def close_basis(state, exercise, read):
    """Derive coverage from real group goals, including unissued items."""
    rows = []
    for identity in exercise.get('retest_plan_ids', []):
        plan = read('retest_plan', identity)
        execution = plan.get('execution') or {}
        require(execution.get('activity_id') == exercise['activity_id'] and plan['course_id'] == exercise['course_id'],
                'RETEST_COURSE', 'The execution must belong to this exercise.')
        for index, slot in enumerate(plan['slots']):
            binding = slot.get('binding') or {}
            item = next((row for row in execution.get('items', []) if row['slot_index'] == index), {})
            episode = item.get('current_episode', item.get('episode'))
            actual = evidence.effective_judgment(state, episode) if episode else {}
            reviewed = bool(actual.get('effective') and slot.get('presented_at'))
            rows.append({'plan_id': identity, 'slot_index': index, 'goal': slot['goal'],
                         'execution_status': execution.get('status'),
                         'ending': (execution.get('ended') or {}).get('mode'),
                         'problem_id': binding.get('problem_id'), 'reviewed': reviewed,
                         'status': 'reviewed' if reviewed else 'needs_review' if episode else
                         'waiting' if slot.get('presented_at') else 'unissued'})
    return rows


def split_message(request, p, exercise):
    fields(p, 'message_id', 'fragment_id', 'problem_id')
    _daily()
    require(not p.get('answers') and not p.get('answer_occurred'), 'SUBMISSION_FRAGMENT',
            'Use the original fragment and time instead of submitting a new transcript.')
    message = exercise.get('received', {}).get(p['message_id'])
    require(message, 'SUBMISSION_MISSING', 'Recover the saved original message first.')
    fragment = next((r for r in message['fragments'] if r['fragment_id'] == p['fragment_id']), None)
    require(fragment and fragment.get('problem_id') in (None, p['problem_id']) and not fragment.get('attempt_id'),
            'SUBMISSION_FRAGMENT', 'Resolve an unassigned fragment from this original message.')
    actor = deepcopy(message['student'])
    if request['actor'].get('role') != 'student':
        _teacher(request)
    original = actor['text']
    body = '\n'.join(original[a:b] for a, b in fragment['spans'])
    actor['text'] = body
    fragment.update(problem_id=p['problem_id'], attempt_id=p['attempt_id'])
    return {**p, 'answers': [{'problem_id': p['problem_id'], 'text': body}],
            'submitted_at': message['submitted_at']}, actor


def bind_submission(state, request, p, exercise, answers, activity):
    """Resolve by actual presentation, never by the latest exercise pointer."""
    bindings = exercise.get('presentations', {})
    daily = any(a['problem_id'] in exercise.get('prepared_retests', {}) for a in answers)
    opening = evidence.rules11() and (any(a['problem_id'] in exercise.get('retest_criteria', {}) for a in answers)
              or p.get('retest_plan_id') and ('presentation_ref' in p or 'presented_at' in p))
    if not daily and not opening and not ('relation' in p or 'prior_episode' in p or p.get('message_id')):
        require(exercise.get('purpose') != 'retest', 'RETEST_NOT_PRESENTED', 'Present the approved question first.')
        return None, None, []
    _daily()
    require(len(answers) == 1, 'SUBMISSION_FRAGMENT', 'Associate each part with its own presented question.')
    answer = answers[0]
    pid = answer['problem_id']
    binding = bindings.get(pid)
    if daily or exercise.get('purpose') == 'retest':
        require(binding, 'RETEST_NOT_PRESENTED', 'Present the approved question first.')
    relation = p.get('relation', 'first')
    require(relation in ('first', 'supplement', 'replace', 'correction', 'alternative'),
            'SUBMISSION_RELATION', 'Use the actual relationship between the drafts.')
    prior = p.get('prior_episode')
    rid = binding['criterion_id'] if binding else exercise.get('retest_criteria', {}).get(pid, exercise.get('criterion_id'))
    old = None
    link = {'relation': relation}
    if p.get('message_id'):
        link.update(message_id=p['message_id'], fragment_id=p['fragment_id'])
        fragments = exercise['received'][p['message_id']]['fragments']
        spans = next(row['spans'] for row in fragments if row['fragment_id'] == p['fragment_id'])
        link['shared_fragments'] = [row['fragment_id'] for row in fragments
                                    if row['fragment_id'] != p['fragment_id'] and any(
                                    a < d and c < b for a, b in spans for c, d in row['spans'])]
    if relation != 'first':
        old = evidence.answer_basis(state, prior)
        require(old and prior['kind'] == 'attempt' and prior['problem_id'] == pid
                and old['activity_id'] == p['activity_id'] and not old['parent'].get('exam_id')
                and prior['id'] in exercise['attempt_ids'] and old['criterion_id'],
                'SUBMISSION_RELATION', 'Link the prior answer to this exact problem.')
        rid = old['criterion_id']
        link['prior_episode'] = deepcopy(prior)
        if binding:
            require(rid == binding['criterion_id'], 'CRITERION_CHANGED', 'Retain the originally displayed rubric.')
        prior_review = evidence.effective_judgment(state, prior)
        assessed = prior_review['effective']
        if relation in ('supplement', 'replace'):
            from .feedback import replaced_members
            require(not prior_review['history'] and (prior['id'], pid) not in replaced_members(state, exercise), 'SUBMISSION_RELATION',
                'Append to the current unreviewed draft. Use a correction after feedback.')
        if relation == 'correction':
            require(assessed, 'SUBMISSION_RELATION', 'A correction follows feedback on the named draft.')
    else:
        require(not prior, 'SUBMISSION_RELATION', 'A first answer has no parent.')
    if evidence.rules11() and rid and (daily or opening or old):
        retest_targets.bind(state, request, p, exercise, rid, link, answer, binding, old)
    if relation == 'supplement':
        if old['answer'].get('text'):
            answer['text'] = '\n'.join(filter(None, (old['answer']['text'], answer.get('text'))))
        if old['answer'].get('blob_refs'):
            answer['blob_refs'] = old['answer']['blob_refs'] + answer.get('blob_refs', [])
    if activity['status'] in ('completed', 'closed_incomplete'):
        fields(p, 'followup_session_id')
        later, _, _ = retests._execution_context(state, request, p['followup_session_id'])
        require(later['course_id'] == activity['course_id'] and later['activity_id'] != p['activity_id']
                and (prior or binding) and p.get('message_id'), 'FOLLOWUP_SESSION',
                'A late answer needs the original and a current same-course follow-up.')
        link['followup_session_id'] = p['followup_session_id']
        return rid, link, []
    if not binding:
        return rid, link, []
    fields(p, 'session_id', 'submitted_at')
    require(not p.get('answer_occurred') and not answer.get('occurred')
            and _timestamp(p['submitted_at']) >= _timestamp(binding['presented_at']),
            'SUBMISSION_TIME', 'Use the actual answer time after the presentation.')
    plan_id, index = binding['plan_id'], binding['slot_index']
    require(p.get('retest_plan_id', plan_id) == plan_id, 'RETEST_BINDING', 'Use the original group.')
    plan = _read(state, request, 'retest_plan', plan_id)
    execution = plan['execution']
    session, _, _ = retests._execution_context(state, request, p['session_id'], allow_pending_close=True)
    require(session['activity_id'] == binding['activity_id'] and session['course_id'] == plan['course_id']
            and digest(exercise['problems'][pid]['text']) == binding['body_sha256']
            and digest(_read(state, request, 'criterion', rid)) == binding['criterion_sha256']
            and method_context(state, plan['course_id'], session_id=p['session_id'], problem_id=pid)['allowed'],
            'RETEST_BINDING', 'Keep the displayed source, problem, session and criterion.')
    link.update(plan_id=plan_id, slot_index=index, criterion_version=binding['criterion_version'])
    episode = {'kind': 'attempt', 'id': p['attempt_id'], 'problem_id': pid}
    item = next((r for r in execution['items'] if r['slot_index'] == index), None)
    if relation == 'first':
        require(not item, 'RETEST_SLOT_OCCUPIED', 'Link a follow-up to the original answer.')
        require(execution['status'] == 'running' and execution['current_session_id'] == p['session_id'],
                'RETEST_EXECUTION_STATE', 'Resume the current group before assigning a new slot.')
        execution['items'].append({'slot_index': index, 'episode': episode, 'session_id': p['session_id'],
                                   'source_refs': [binding['source_ref']], 'actor': deepcopy(request['actor']),
                                   'judgment_ref': None})
    else:
        require(item, 'RETEST_BINDING', 'A follow-up needs the earlier occupied slot.')
        if execution['status'] != 'ended':
            item['current_episode'] = episode
            if relation in ('supplement', 'replace') and item.get('score_episode', item['episode']) == prior:
                require(not any(row['slot_index'] == index for row in plan.get('results', [])),
                        'RETEST_SLOT_OCCUPIED', 'Retain the scored answer after formal consumption.')
                link['continues_first_attempt'] = True
                item['score_episode'] = episode
        else:
            return rid, link, []
    return rid, link, [put('retest_plan', plan_id, plan)]
