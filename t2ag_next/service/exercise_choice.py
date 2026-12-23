"""One authorized exercise member, with delivery plans separate from observed evidence."""

from t2ag_next.core.model import DomainError, get, require, version
from t2ag_next.domains import originals
from t2ag_next.domains.course import episode_evidence as evidence
from t2ag_next.domains.course import exercise_continuation as continuation
from t2ag_next.domains.course.exercise_arrangements import derive_steps


_REQUIRED = {'authorized', 'instance_id', 'revision', 'course_id', 'activity_id', 'problem_id',
             'recipient', 'purpose', 'step', 'reserved'}
_OPTIONAL = {'attempt_id', 'session_id', 'window_id', 'choice', 'proposed', 'reported'}


def _short(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 160 and value.isprintable()


def _valid(condition):
    require(condition, 'EXERCISE_CHOICE', 'Select one current exercise member and supported step fields.')


def _available(condition):
    require(condition, 'EXERCISE_CHOICE_SCOPE', 'The selected exercise evidence is unavailable.')


def _scope(state, basis, aid, p, mode):
    _valid(isinstance(p, dict) and _REQUIRED <= p.keys() <= _REQUIRED | _OPTIONAL
           and type(p['revision']) is int and type(p['reserved']) is bool
           and all(_short(p[k]) for k in ('step', 'course_id', 'activity_id', 'problem_id', 'instance_id'))
           and p['purpose'] in ('before_delivery', 'contribution')
           and mode in (None, 'grade_only', 'pause', 'independent'))
    _available(p['authorized'] is True and p['recipient'] == 'current'
               and p['instance_id'] == basis['instance_id'] and p['activity_id'] == aid
               and p['revision'] == basis['revision'] == state['revision'])
    cid = p['course_id']
    course = get(state, 'course', cid, False) or {}
    activity = get(state, 'activity', aid, False) or {}
    _available(course.get('current_activity_id') == aid and activity.get('course_id') == cid
               and activity.get('activity_type') == 'exercise' and activity.get('status') == 'ongoing'
               and not activity.get('retired') and not continuation._historical(course, activity))
    limits = continuation._restrictions(state, aid, course, activity, mode)
    _available(not set(limits) - {'grade_only'} and not any(
        exam.get('status') in ('open', 'submitted', 'flagged')
        and (exam.get('course_id') == cid or exam.get('activity_id') == aid)
        for _, exam in evidence._rows(state, 'exam')))
    exercise = get(state, 'exercise', aid, False) or {}
    _available(exercise.get('course_id') == cid and exercise.get('activity_id') == aid
               and p['problem_id'] in exercise.get('problems', {})
               and not exercise.get('retired') and not continuation._historical(exercise))
    return exercise, limits


def _materials(p):
    proposed, reported, gaps = {}, {}, set()
    for key, target in [('proposed', proposed), ('reported', reported)]:
        rows = p.get(key, [])
        fields = {'id', 'recipient'} if key == 'proposed' else {'id', 'recipient', 'state'}
        _valid(isinstance(rows, list))
        for row in rows:
            _valid(isinstance(row, dict) and row.keys() == fields and all(_short(row[k]) for k in fields)
                   and (key == 'proposed' or row['state'] in ('seen', 'unknown', 'prepared', 'self')))
            if row['recipient'] != p['recipient']:
                continue
            identity, status = row['id'], row.get('state')
            if identity in target and target[identity] != status:
                gaps.add('reported_conflict')
                status = 'unknown'
            target[identity] = status
    return {'proposed': list(proposed), 'reported': [{'id': k, 'state': v} for k, v in reported.items()],
            'reserved': p['reserved'], 'gaps': sorted(gaps)}


def _unknown_time():
    return {'quality': 'unknown', 'at': None, 'sources': []}


def _time(state, p, occurred, session_id, attempt_id, source=None):
    """A reference to another member or a bare timestamp cannot date this expression."""
    occurred = occurred or {}
    refs = occurred.get('refs', [])
    timing = {'quality': occurred.get('quality', 'unknown'), 'at': occurred.get('at'), 'sources': []}
    for ref in refs + ([source] if source else []):
        kind, identity, member = ref.get('kind'), ref.get('id'), ref.get('member')
        if kind == 'session' and identity == session_id and member is None:
            session = get(state, 'session', identity, False) or {}
            if (session.get('activity_id') != p['activity_id'] or session.get('course_id') != p['course_id']
                    or continuation._historical(session)):
                return timing
        elif (member != {'problem_id': p['problem_id']} or
              (kind, identity) not in (('attempt', attempt_id), ('exercise', p['activity_id']))):
            return timing
        if evidence.resolve_ref(state, ref, course_id=p['course_id'])['status'] != 'resolved':
            return timing
    timing['sources'] = [{k: v for k, v in ref.items() if k in ('kind', 'id', 'member')} for ref in refs]
    return timing


def _instant(occurred):
    if occurred['sources'] and occurred['quality'] in ('observed', 'reported'):
        return evidence._instant(occurred.get('at'))
    return None


def _expression(state, p, identity, parent, answer):
    # A multi-problem submission's timestamp cannot date one member's expression.
    occurred = answer.get('occurred')
    if occurred is None and len(parent['answers']) == 1:
        occurred = parent.get('answer_occurred')
    return _time(state, p, occurred, parent.get('session_id'), identity)


def _choice(state, exercise, p, gaps):
    if 'choice' not in p:
        return None, _unknown_time()
    ref, pid = p['choice'], p['problem_id']
    _valid(isinstance(ref, dict) and {'kind', 'id', 'version', 'sha256', 'role', 'start', 'end'} <= ref.keys()
           and ref['role'] == 'student' and ref['kind'] in ('attempt', 'question') and _short(ref['id'])
           and (ref['kind'] == 'question' or ref.get('problem_id') == pid))
    original = get(state, ref['kind'], ref['id'], False) or {}
    _available(original.get('activity_id') == p['activity_id'])
    if ref['kind'] == 'attempt':
        members = [row for row in original.get('answers', []) if row.get('problem_id') == pid]
        _available(ref['id'] in exercise['attempt_ids'] and not original.get('exam_id') and len(members) == 1)
    else:
        _available(original.get('problem_id') == pid and original.get('status') != 'merged')
    scope = {'course_id': p['course_id'], 'activity_id': p['activity_id']}
    try:
        _, binding = originals.resolve(state, scope, ref)
    except DomainError:
        raise DomainError('EXERCISE_CHOICE_SCOPE', 'The selected exercise evidence is unavailable.') from None
    if ref['kind'] == 'question':
        # A saved question retains words and attribution but no occurrence.
        return binding, _unknown_time()
    expression = _expression(state, p, ref['id'], original, members[0])
    # Submission bounds a retained expression. It cannot date the expression.
    at, submitted = _instant(expression), evidence._instant(original.get('submitted_at'))
    if at is not None and submitted is not None and at > submitted:
        gaps.add('expression_conflict')
    return binding, expression


def _window(state, exercise, p):
    _valid(p['purpose'] == 'before_delivery' and 'attempt_id' not in p
           and _short(p.get('session_id')) and _short(p.get('window_id')))
    session = get(state, 'session', p['session_id'], False) or {}
    _available(session.get('status') == 'active' and session.get('activity_id') == p['activity_id']
               and session.get('course_id') == p['course_id'] and not continuation._historical(session))
    return [(row, None, p['session_id']) for row in exercise.get('assistance', [])
            if row.get('problem_id') == p['problem_id'] and row.get('session_id') == p['session_id']
            and row.get('window_id') == p['window_id'] and not row.get('episode')
            and not row.get('retest_plan_id')]


def _submitted_events(exercise, episode, basis, gaps):
    """Keep the original whole-answer vector intact. Select only this member's events."""
    parent = basis['parent']
    session = parent.get('session_id')
    events = []
    for event in evidence._legacy_help(basis, episode):
        # A window can carry a copy of a hint explicitly bound to an older
        # answer. Only the owning answer's active declaration may supply it.
        if 'episode' in event:
            if event['episode'] != episode:
                gaps.add('help_target_mismatch')
            continue
        events.append((event, None, session))

    # A real hint.record may occur in a later session. Match its receipt to
    # the original declaration, even when its time was subsequently corrected.
    registered = {(row['id'], row['recorded_ref']): row.get('session_id')
                  for row in exercise.get('assistance', [])
                  if row.get('episode') == episode and row.get('id') and row.get('recorded_ref')}
    origins = {}
    for row in parent.get('episode_declarations', []):
        if row['target'] == episode and row['fact_type'] == 'help_event':
            origins[row['declaration_id']] = origins.get(row.get('supersedes'), row.get('recorded_ref'))
    for row in evidence.active_declarations(parent, episode):
        if row['fact_type'] != 'help_event':
            continue
        claim = row['claim']
        if (claim.get('episode', episode) != episode
                or claim.get('problem_id', episode['problem_id']) != episode['problem_id']):
            gaps.add('help_target_mismatch')
            continue
        actual = registered.get((claim['id'], origins[row['declaration_id']]), session)
        events.append((claim, row['actor'], actual))
    return events


def _submission(state, exercise, p, submission, gaps):
    identity, parent, answer = submission
    pid = p['problem_id']
    _available(identity == p.get('attempt_id') and not {'session_id', 'window_id'}.intersection(p)
               and not continuation._historical(parent, answer) and not parent.get('retired')
               and sum(row.get('problem_id') == pid for row in parent['answers']) == 1)
    episode = {'kind': 'attempt', 'id': identity, 'problem_id': pid}
    record = evidence.read_episode(state, episode)
    graded = any(row.get('attempt_id') == identity for _, row in evidence._rows(state, 'review'))
    member = continuation._classify(state, exercise, pid, submission, record, graded)
    gaps.update(member['gaps'])
    steps = derive_steps(state, p['activity_id'], p['course_id'], [member], allowed={(identity, pid)})
    assessment = None
    if member['status'] == 'reviewed':
        assessment = {'review_id': member['review_id'], 'verdict': record['effective_vector']['result']['verdict'],
                      'independent': record['independent']}
    # A missing assessment also means no effective vector. The underlying events
    # still exist, including active corrections made after the original answer.
    basis = evidence.answer_basis(state, episode)
    events = _submitted_events(exercise, episode, basis, gaps)
    return assessment, [{'kind': s['kind'], 'status': s['status']} for s in steps], events, basis


def _help_time(state, p, event, declaring_actor, basis, session):
    # Declarations are bound by their episode. A recorded hint is bound by
    # the actual session and help window, never the authorization ticket.
    if declaring_actor is None:
        window = basis['answer'].get('help_window_id') if basis else p['window_id']
        actor = event.get('teacher') or {}
        if (actor.get('role') not in ('teacher', 'system') or not window or not session
                or event.get('problem_id') != p['problem_id']
                or event.get('window_id') != window):
            return _unknown_time()
    else:
        actor = declaring_actor
        if actor.get('role') not in ('teacher', 'system', 'student'):
            return _unknown_time()
    if not actor.get('text') or not actor.get('source') or event.get('session_id', session) != session:
        return _unknown_time()
    return _time(state, p, event.get('occurred'), session, p.get('attempt_id'), event.get('source_ref'))


def _help(state, p, events, basis, expression, gaps):
    rows = {}
    for event, actor, session in events:
        identity = event.get('id')
        if not identity:
            gaps.add('unidentified_help')
            continue
        timing = _help_time(state, p, event, actor, basis, session)
        before, at = _instant(expression), _instant(timing)
        order = 'unknown'
        if before is not None and at is not None and before != at and 'expression_conflict' not in gaps:
            order = 'choice_before_help' if before < at else 'help_before_choice'
        if order == 'unknown':
            gaps.add('expression_order_unknown')
        row = {'id': identity, 'level': event['level'], 'occurred': timing,
               'relative_to_answer': evidence._relative(event, basis) if basis else 'unknown',
               'expression_order': order}
        # A window and an independent declaration can reuse an id. Their
        # redacted projections can be identical even when their contents differ.
        if identity in rows:
            row.update(level='unknown', occurred=_unknown_time(), relative_to_answer='unknown', expression_order='unknown')
            gaps.add('help_conflict')
        rows[identity] = row
    return list(rows.values())


def inspect_choice(snapshot, activity_id, payload, *, mode=None):
    """Read one pre-authorized member of a Journal snapshot. Never grant delivery."""
    state, p = snapshot['state'], payload
    exercise, limits = _scope(state, snapshot['basis'], activity_id, p, mode)
    pid = p['problem_id']
    gaps = set()
    before = _materials(p)
    # Limit the append-order membership scan to the named problem. Even an
    # unanswered request must detect an existing attempt before using a window.
    allowed = {(identity, pid) for identity in exercise.get('attempt_ids', [])}
    latest, _ = continuation._latest(state, activity_id, exercise, allowed)
    submission = latest.get(pid)
    if submission:
        assessment, steps, events, basis = _submission(state, exercise, p, submission, gaps)
    else:
        assessment, steps, events, basis = None, [], _window(state, exercise, p), None
    choice, expression = _choice(state, exercise, p, gaps)
    if not choice:
        gaps.add('choice_missing')
    elif not _instant(expression):
        gaps.add('expression_time_unknown')
    elif basis:
        current = _instant(_expression(state, p, p['attempt_id'], basis['parent'], basis['answer']))
        if current is not None and _instant(expression) > current:
            gaps.add('expression_conflict')
    help_rows = _help(state, p, events, basis, expression, gaps)
    if not help_rows:
        gaps.add('no_identified_help')
    reasons = list(limits)
    if p['reserved']:
        reasons.append('reserved')
    if submission and not assessment:
        reasons.append('assessment_pending')
    for step in steps:
        if step['status'] == 'recheck' and step['kind'] == 'discussion':
            reasons.append('recheck')
        if step['kind'] == 'self_correct' and step['status'] != 'satisfied':
            before['reserved'] = True
            reasons.append('self_correct')
    before.update(hold=bool(reasons), hold_reasons=sorted(set(reasons)))
    contribution = {'choice': choice, 'occurred': expression,
                    'gaps': sorted(gaps | {'step_meaning_unchecked', 'first_contact_unverified'})}
    return {'read_only': True, 'revision': state['revision'], 'activity_id': activity_id,
            'problem_id': pid, 'purpose': p['purpose'], 'step': p['step'], 'recipient': p['recipient'],
            'attempt_id': p.get('attempt_id'),
            'attempt_version': version(state, 'attempt', p['attempt_id']) if submission else None,
            'assessment': assessment, 'restrictions': limits, 'steps': steps, 'help': help_rows,
            'before_delivery': before, 'contribution': contribution, 'gaps': sorted(gaps.union(before['gaps']))}
