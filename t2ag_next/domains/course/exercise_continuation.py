"""Derive current exercise responsibilities from one authorized learning snapshot."""

from t2ag_next.core.model import get, require, version
from t2ag_next.domains.compounding import running_retests
from t2ag_next.domains.course import episode_evidence as evidence


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _historical(*rows):
    return any(row.get('history_only') or row.get('migration_requires_reconciliation') for row in rows)


def _entry(pid=None, identity=None, criterion_id=None, *, gap=None):
    return {'problem_id': pid, 'attempt_id': identity, 'criterion_id': criterion_id,
            'review_id': None, 'status': 'needs_check', 'gaps': [gap] if gap else []}


def _latest(state, aid, exercise, allowed=None):
    """Only the exercise's append order establishes which answer replaces which."""
    latest, unresolved = {}, []
    # The exercise version binds append order. A writer already binds the named
    # attempts separately. A membership scan must not bind unrelated attempts.
    attempts = {row['id']: row['data'] for row in state['objects'].values()
                if row['kind'] == 'attempt' and row['data'].get('activity_id') == aid}
    for identity in exercise.get('attempt_ids', []):
        # For a scoped handoff only inspect membership to detect a later retry.
        # Do not copy other members' answers or read their evidence.
        attempt = attempts.get(identity)
        if not attempt or attempt.get('exam_id'):
            if allowed is None:
                unresolved.append(_entry(gap='attempt_unresolved'))
            continue
        if not attempt.get('answers') and allowed is None:
            unresolved.append(_entry(identity=identity, gap='answer_missing'))
        for answer in attempt.get('answers', []):
            pid = answer.get('problem_id')
            if not _text(pid) or pid not in exercise.get('problems', {}):
                if allowed is None:
                    unresolved.append(_entry(identity=identity, gap='problem_unresolved'))
                continue
            if allowed is not None and (identity, pid) not in allowed:
                latest.pop(pid, None)
                continue
            latest[pid] = (identity, attempt, answer)
    return latest, unresolved


def _classify(state, exercise, pid, submission, record, has_review):
    identity, attempt, answer = submission
    criterion_id = attempt.get('criterion_id')
    criterion = get(state, 'criterion', criterion_id, False) if _text(criterion_id) else None
    item = _entry(pid, identity, criterion_id)
    gaps = item['gaps']
    if ((attempt.get('student') or {}).get('role') != 'student'
            or not (_text(answer.get('text')) or answer.get('blob_refs'))):
        gaps.append('answer_unverified')
    if (not criterion or criterion.get('target_kind') != 'exercise'
            or criterion.get('target_id') != exercise['activity_id'] or pid not in criterion.get('problem_ids', [])):
        gaps.append('criterion_unverified')
    if _historical(attempt, criterion or {}):
        gaps.append('historical')
    if not record:
        gaps.append('evidence_missing')
        return item

    assessment = record['assessment'] or {}
    if not assessment.get('effective'):
        if record['pending'] == ['assessment_missing'] and not gaps and not has_review:
            item['status'] = 'needs_review'
        # A review that lost its member or has no current leaf needs reconciliation.
        if has_review and 'assessment_missing' in record['pending']:
            gaps.append('review_unverified')
        gaps.extend(gap for gap in record['pending'] if gap not in gaps)
        return item

    rid = assessment['judgment_ref']['id']
    review = get(state, 'review', rid, False) or {}
    result = record['effective_vector']['result']
    if (rid not in exercise.get('review_ids', []) or review.get('attempt_id') != identity
            or review.get('criterion_id') != criterion_id
            or (review.get('teacher') or {}).get('role') not in ('teacher', 'system')
            or result['verdict'] not in ('correct', 'incorrect', 'partial', 'uncertain')
            or type(result['score']) not in (int, float)):
        gaps.append('review_unverified')
    if not gaps:
        item.update(status='reviewed', review_id=rid, gaps=list(record['pending']))
    return item


def _note(state, aid, course_id, pending, reviewed):
    notes = [row for row in state['objects'].values() if row['kind'] == 'study_note'
             and row['data'].get('activity_id') == aid]
    if not notes:
        return None, False
    latest = max(notes, key=lambda row: row['version'])
    note = latest['data']
    cursor = get(state, 'cursor', aid, False) or {}
    saved = note.get('saved_cursor') or {}
    # A pending answer takes precedence. For graded work the review follows
    # submission, whereas an old attempt's version can change on later declarations.
    if ('exercise_steps' in note or pending or note.get('course_id') != course_id or _historical(note)
            or any(saved.get(k) != cursor.get(k) for k in ('block_id', 'waiting_for', 'next_action'))
            or sum(row['version'] == latest['version'] for row in notes) != 1
            or any(version(state, 'review', item['review_id']) >= latest['version'] for item in reviewed)):
        return 'historical', False
    return 'current', _text(note.get('pending_text'))


def _restrictions(state, aid, course, activity, mode):
    cursor = get(state, 'cursor', aid, False) or {}
    limits = [mode] if mode else []
    if course.get('paused') or course.get('status') == 'paused':
        limits.append('course_paused')
    elif course.get('status') != 'ongoing' or course.get('retired'):
        limits.append('course_inactive')
    if any(row.get('uncertainties') for row in (course, activity, cursor)):
        limits.append('conflict')
    if activity['status'] == 'pending_close':
        limits.append('pending_close')
    if (cursor.get('cloud_anchor') or {}).get('status') == 'pending_mapping':
        limits.append('pending_mapping')
    if cursor.get('waiting_for') in ('thinking', 'paused'):
        limits.append(cursor['waiting_for'])
    if any(running_retests(state['objects'].values(), activity['course_id'])):
        limits.append('running_retest')
    return limits


def _action(limits, pending, reviewed, waiting, steps):
    if set(limits) - {'grade_only', 'running_retest'}:
        return 'wait'
    if 'running_retest' in limits:
        return 'retest'
    if pending:
        return 'check' if any(row['status'] == 'needs_check' for row in pending) else 'review'
    if not limits and any(row['kind'] == 'teacher_check' and row['status'] == 'active' for row in steps):
        return 'check'
    return 'wait_student' if waiting or not reviewed else 'reviewed'


def snapshot(state, aid, *, mode=None, records=None, allowed=None):
    """Classify the current exercise, optionally for only the authorized members."""
    activity = get(state, 'activity', aid, False) if _text(aid) else None
    if (not activity or activity.get('activity_type') != 'exercise'
            or activity.get('status') not in ('ongoing', 'pending_close')):
        return None
    cid = activity.get('course_id')
    course = get(state, 'course', cid, False) if _text(cid) else None
    if not course or course.get('current_activity_id') != aid:
        return None
    require(mode in (None, 'pause', 'independent', 'grade_only'), 'INVALID_PAYLOAD', 'Use a supported exercise mode.')
    exercise = get(state, 'exercise', aid, False) or {}
    limits = _restrictions(state, aid, course, activity, mode)
    reviewed = []
    if exercise.get('course_id') != cid or exercise.get('activity_id') != aid:
        pending = [_entry(gap='exercise_unresolved')]
    elif _historical(activity, exercise):
        pending = [_entry(gap='historical')]
    elif evidence.rules10() and allowed is None:
        from .feedback import obligations
        facts = obligations(state, aid, records=records)
        # The current teaching pointer remains the latest submission. This
        # must not remove earlier, independently outstanding feedback above.
        latest, _ = _latest(state, aid, exercise)
        # A withdrawn old grade is a reconciliation matter. Once the learner
        # retries, it must not block reviewing the new answer. Closing still
        # sees the withdrawal through obligations.
        pending = [row for row in facts['unresolved'] if 'withdrawn' not in row['gaps']
                   or latest.get(row['problem_id'], (None,))[0] == row['attempt_id']] + facts['pending']
        reviewed = [item for item in facts['reviewed']
                    if latest.get(item['problem_id'], (None,))[0] == item['attempt_id']]
    else:
        latest, pending = _latest(state, aid, exercise, allowed)
        supplied = {evidence.episode_key(row['episode']): row for row in records} if records is not None else None
        graded = {row['data'].get('attempt_id') for row in state['objects'].values() if row['kind'] == 'review'}
        for pid, submission in latest.items():
            identity = submission[0]
            episode = {'kind': 'attempt', 'id': identity, 'problem_id': pid}
            record = (evidence.read_episode(state, episode) if supplied is None
                      else supplied.get(evidence.episode_key(episode)))
            item = _classify(state, exercise, pid, submission, record, identity in graded)
            (reviewed if item['status'] == 'reviewed' else pending).append(item)
    return cid, limits, pending, reviewed


def decide(state, activity_id, *, mode=None, records=None):
    """Return pointers only. Optional records must be from the same activity snapshot."""
    from t2ag_next.domains.course.exercise_arrangements import derive_steps
    facts = snapshot(state, activity_id, mode=mode, records=records)
    if not facts:
        return None
    cid, limits, pending, reviewed = facts
    steps = derive_steps(state, activity_id, cid, pending + reviewed)
    note_status, waiting = _note(state, activity_id, cid, pending, reviewed)
    if note_status == 'current' and any(step['status'] != 'satisfied' for step in steps):
        note_status, waiting = 'historical', False
    result = {'activity_id': activity_id, 'revision': state['revision'], 'pending': pending, 'reviewed': reviewed,
              'action': _action(limits, pending, reviewed, waiting, steps), 'restrictions': limits,
              'note_status': note_status}
    if steps:
        result['steps'] = steps
    return result
