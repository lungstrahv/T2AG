"""Outstanding exercise feedback, derived from the retained answers and grades."""

from t2ag_next.core.digests import digest
from t2ag_next.core.model import get
from . import episode_evidence as evidence


def replaced_members(state, exercise):
    """An amendment retires only the cited unreviewed problem in a draft."""
    local = set(exercise.get('attempt_ids', []))
    replaced = set()
    for row in state['objects'].values():
        if row['kind'] != 'attempt' or row['id'] not in local or row['data'].get('activity_id') != exercise['activity_id']:
            continue
        link = row['data'].get('submission') or {}
        prior = link.get('prior_episode') or {}
        if link.get('relation') in ('replace', 'supplement') and prior.get('id') in local:
            replaced.add((prior['id'], prior.get('problem_id')))
    return replaced


def obligations(state, activity_id, *, read=None, records=None):
    """Keep each outstanding answer unless it was replaced or incorporated.

    Shared by the ordinary continuation and both sides of close confirmation.
    A scoped teaching query must continue to use its own authorized members.
    Returned pointers never carry the answer or rubric text.
    """
    from .exercise_continuation import _classify, _entry, _text

    exercise = get(state, 'exercise', activity_id, False) or {}
    attempts = {row['id']: row['data'] for row in state['objects'].values()
                if row['kind'] == 'attempt' and row['data'].get('activity_id') == activity_id
                and not row['data'].get('exam_id')}
    graded = {row['data'].get('attempt_id') for row in state['objects'].values() if row['kind'] == 'review'}
    supplied = {evidence.episode_key(row['episode']): row for row in records} if records is not None else None
    pending, reviewed, unresolved, waiting, evidence_keys = [], [], [], [], []
    replaced, answered = replaced_members(state, exercise), set()
    for identity in exercise.get('attempt_ids', []):
        attempt = attempts.get(identity)
        if not attempt:
            unresolved.append(_entry(gap='attempt_unresolved'))
            continue
        if read:
            attempt = read('attempt', identity)
        if not attempt.get('answers'):
            unresolved.append(_entry(identity=identity, gap='answer_missing'))
        for answer in attempt.get('answers', []):
            pid = answer.get('problem_id')
            if not _text(pid) or pid not in exercise.get('problems', {}):
                unresolved.append(_entry(identity=identity, gap='problem_unresolved'))
                continue
            answered.add(pid)
            if (identity, pid) in replaced:
                continue
            episode = {'kind': 'attempt', 'id': identity, 'problem_id': pid}
            observed = (evidence.read_episode(state, episode) if supplied is None
                        else supplied.get(evidence.episode_key(episode)))
            item = _classify(state, exercise, pid, (identity, attempt, answer), observed, identity in graded)
            if observed:
                evidence_keys.append((identity, pid, observed['independent'], observed['evidence_refs']))
            if item['status'] == 'reviewed':
                reviewed.append(item)
            elif item['status'] == 'needs_review':
                pending.append(item)
            else:
                unresolved.append(item)
    for pid, binding in exercise.get('presentations', {}).items():
        if pid not in answered:
            waiting.append({'problem_id': pid, 'criterion_id': binding['criterion_id'],
                            'plan_id': binding['plan_id'], 'slot_index': binding['slot_index']})
    for mid, message in exercise.get('received', {}).items():
        for fragment in message['fragments']:
            if not fragment.get('attempt_id'):
                unresolved.append({**_entry(fragment.get('problem_id'), gap='fragment_pending'),
                                   'message_id': mid, 'fragment_id': fragment['fragment_id']})
    result = {'pending': pending, 'reviewed': reviewed, 'unresolved': unresolved, 'waiting': waiting}
    result['signature'] = digest([result, evidence_keys])
    return result


def course_pending(state, course_id):
    """Return pointers for the same course, including a deferred closed exercise."""
    items = []
    for row in state['objects'].values():
        activity = row['data']
        if (row['kind'] != 'activity' or activity.get('course_id') != course_id or activity.get('retired')
                or activity.get('status') not in ('ongoing', 'pending_close', 'closed_incomplete', 'completed')):
            continue
        aid = row['id']
        exercise = get(state, 'exercise', aid, False)
        if not exercise or exercise.get('course_id') != course_id or exercise.get('activity_id') != aid:
            continue
        facts = obligations(state, aid)
        if activity['status'] in ('closed_incomplete', 'completed'):
            facts['waiting'] = []
        if facts['pending'] or facts['unresolved'] or facts['waiting']:
            items.append({'activity_id': aid, **{k: facts[k] for k in ('pending', 'unresolved', 'waiting')}})
    return items


def close_facts(state, activity_id, activity_type, read):
    """Bind the same actionable answers and daily goals in preview and both close steps."""
    if not evidence.rules10() or activity_type not in ('exercise', 'lesson'):
        return None
    if activity_type == 'lesson':
        # Do not bind a legacy probe carrier as a new dependency for an
        # ordinary lesson. Group membership is rechecked under the writer lock.
        if not any(row['kind'] == 'exercise' and row['id'] == activity_id
                   and row['data'].get('carrier_kind') == 'lesson_probes'
                   and row['data'].get('retest_plan_ids') for row in state['objects'].values()):
            return None
    exercise = get(state, 'exercise', activity_id, False)
    if not exercise or 'attempt_ids' not in exercise:
        return None
    read('exercise', activity_id)
    facts = obligations(state, activity_id, read=read)
    if exercise.get('purpose') == 'retest' or exercise.get('retest_plan_ids'):
        from .daily_retest import close_basis
        goals = close_basis(state, exercise, read)
        outstanding = {row['problem_id'] for row in facts['pending'] + facts['unresolved']}
        for goal in goals:
            if goal['problem_id'] in outstanding and goal['reviewed']:
                goal.update(reviewed=False, status='needs_review')
        facts['goals'] = goals
        facts['signature'] = digest([facts['signature'], goals])
    return facts
