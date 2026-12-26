"""Exercise steps attributed to one submitted answer. No text interpretation or I/O."""

from t2ag_next.core.model import get, require, version
from t2ag_next.domains.common import _course, _read
from t2ag_next.domains.course import episode_evidence as evidence
from t2ag_next.domains.course import exercise_continuation as continuation
from t2ag_next.domains.originals import thought_binding, thought_original_issue
from t2ag_next.domains.reflection_links import _reachable, _thread_edges, _thread_nodes, relation_marker


_ROLES = {'wait_review': 'student', 'self_correct': 'student',
          'teacher_check': 'teacher', 'discussion': 'student'}


def _attributed(actor, kind):
    return (kind in _ROLES and actor.get('role') == _ROLES[kind]
            and all(continuation._text(actor.get(k)) for k in ('source', 'text')))


def _member(step):
    return step['attempt_id'], step['problem_id']


def _check_member(state, request, exercise, identity, pid):
    require(identity in exercise['attempt_ids'] and pid in exercise['problems'], 'EXERCISE_STEPS',
            'Select an actual submitted answer in this exercise.')
    attempt = _read(state, request, 'attempt', identity)
    answers = [a for a in attempt.get('answers', []) if a.get('problem_id') == pid]
    require(attempt.get('activity_id') == exercise['activity_id'] and not attempt.get('exam_id')
            and not continuation._historical(attempt) and (attempt.get('student') or {}).get('role') == 'student'
            and len(answers) == 1 and (continuation._text(answers[0].get('text')) or answers[0].get('blob_refs')),
            'EXERCISE_STEPS', 'The named attempt must contain this learner answer exactly once.')
    return identity, attempt, answers[0]


def _check_basis(state, request, cid, ref):
    require(isinstance(ref, dict) and set(ref) == {'id', 'version'} and continuation._text(ref['id'])
            and type(ref['version']) is int and 0 < ref['version'] <= state['revision'],
            'EXERCISE_STEPS', 'Commit the reflection first, then cite its saved id and version.')
    source = _read(state, request, 'reflection', ref['id'])
    require(('reflection', ref['id']) in _thread_nodes(state, cid) and not continuation._historical(source)
            and version(state, 'reflection', ref['id']) == ref['version'],
            'EXERCISE_STEPS', 'Cite a current, course-local reflection.')


def _check_end(state, request, exercise, submission, step, original):
    require(step['end'] in ('completed', 'withdrawn') and continuation._text(step.get('note_id')),
            'EXERCISE_STEPS', 'Name the original note and attribute completion or withdrawal.')
    _read(state, request, 'study_note', step['note_id'])
    require(original == step['note_id'], 'EXERCISE_STEP_CONFLICT',
            'End an open step of this kind for exactly this answer and original note.')
    if step['end'] == 'completed':
        episode = {'kind': 'attempt', 'id': step['attempt_id'], 'problem_id': step['problem_id']}
        result = continuation._classify(state, exercise, step['problem_id'], submission,
                                        evidence.read_episode(state, episode), has_review=True)
        require(result['status'] == 'reviewed', 'EXERCISE_STEPS',
                'Verify the assessment before reporting completion of a post-review step.')


def check_steps(state, request, activity):
    """Validate attributed facts on save. Keep current status out of the note."""
    payload = request['payload']
    aid, cid, steps = payload['id'], activity['course_id'], payload['exercise_steps']
    course = _course(state, request, cid)
    require(isinstance(steps, list) and activity.get('activity_type') == 'exercise'
            and activity.get('status') == 'ongoing' and course.get('current_activity_id') == aid,
            'EXERCISE_STEPS', 'Supply a step list only for the current independent exercise.')
    exercise = _read(state, request, 'exercise', aid)
    require(exercise.get('activity_id') == aid and exercise.get('course_id') == cid
            and not continuation._historical(activity, exercise),
            'EXERCISE_STEPS', 'Use the current exercise in its own course.')
    required = {'attempt_id', 'problem_id', 'kind'}
    for item in steps:
        require(isinstance(item, dict) and all(continuation._text(item.get(k)) for k in required)
                and _attributed(request['actor'], item['kind']),
                'EXERCISE_STEPS', 'Attribute the named answer and step to the actual deciding person.')
        extras = set(item) - required
        require(extras in (set(), {'via'}, {'needs'}, {'end', 'note_id'}),
                'EXERCISE_STEPS', 'Add only a via or needs reference, or the original note and end.')

    if not steps:
        return
    members = {pair: _check_member(state, request, exercise, *pair) for pair in {_member(s) for s in steps}}
    latest, _ = continuation._latest(state, aid, exercise, members)
    opened = {(*_member(item), item['kind']): note_id
              for note_id, item in _open_steps(state, aid, cid, members)}
    seen = set()
    for item in steps:
        member, kind = _member(item), item['kind']
        key = (*member, kind)
        require(key not in seen, 'EXERCISE_STEP_CONFLICT', 'Name each step only once per note.')
        seen.add(key)
        if 'end' in item:
            _check_end(state, request, exercise, members[member], item, opened.get(key))
            continue
        require(item['problem_id'] in latest and latest[item['problem_id']][0] == item['attempt_id'], 'EXERCISE_STEPS',
                'New steps must refer to the latest submitted answer to this problem.')
        opposite = {'discussion': 'self_correct', 'self_correct': 'discussion'}.get(kind)
        require(key not in opened and (*member, opposite) not in opened and (*member, opposite) not in seen,
                'EXERCISE_STEP_CONFLICT', 'End the existing step explicitly before replacing it.')
        if 'via' in item or 'needs' in item:
            _check_basis(state, request, cid, item.get('via', item.get('needs')))


def _open_steps(state, aid, cid, members):
    """End only the exact original item. Neither save order nor a new note ends others."""
    starts, ends = {}, set()
    for row in state['objects'].values():
        if row['kind'] != 'study_note':
            continue
        note = row['data']
        if (note.get('activity_id') != aid or note.get('course_id') != cid
                or continuation._historical(note)):
            continue
        for step in note.get('exercise_steps', []):
            member = _member(step)
            if member not in members or not _attributed(note['provenance'], step['kind']):
                continue
            key = (*member, step['kind'])
            if 'end' in step:
                ends.add((step['note_id'], key))
            else:
                starts[row['id'], key] = step
    return [(note_id, step) for (note_id, key), step in starts.items() if (note_id, key) not in ends]


def _original_allowed(nodes, thought, aid, allowed):
    """Check membership before resolving a quotation, even on a course-wide thought."""
    ref = thought_binding(thought)
    if ref is None or allowed is None:
        return True
    kind, identity = ref.get('kind'), ref.get('id')
    if (kind not in ('question', 'attempt') or not continuation._text(identity)
            or thought.get('activity_id', aid) != aid):
        return False
    row = nodes.get((kind, identity))
    if not row or row['data'].get('activity_id') != aid:
        return False
    if kind == 'question':
        return any(row['data'].get('problem_id') == pid for _, pid in allowed)
    pid = ref.get('problem_id')
    return continuation._text(pid) and (identity, pid) in allowed


def _changed_bases(state, aid, cid, opened, allowed):
    """Follow only needed upstream judgments once, then propagate changes downstream."""
    bases = [item['needs'] for _, item in opened if 'needs' in item
             and version(state, 'reflection', item['needs']['id']) == item['needs']['version']]
    if not bases:
        return set()
    nodes = _thread_nodes(state, cid)
    frontier = {('reflection', ref['id']) for ref in bases}
    changed, visited, dependents = frontier - nodes.keys(), set(), {}
    frontier &= nodes.keys()
    while frontier:
        visited.update(frontier)
        next_targets, verified, gaps, omissions = set(), set(), [], []
        edges = _thread_edges(state, nodes, targets=frontier, gaps=gaps, omissions=omissions)
        for source, target, relation, _, number in edges:
            if relation != 'needs':
                continue
            verified.add(target)
            dependents.setdefault(source, set()).add(target)
            if nodes[source]['version'] != number:
                changed.add(target)
            elif source[0] == 'thought' and source not in visited:
                # The quotation's source may change without a new thought version.
                visited.add(source)
                thought = nodes[source]['data']
                if not _original_allowed(nodes, thought, aid, allowed) or thought_original_issue(state, thought):
                    changed.add(source)
            elif source[0] == 'reflection':
                next_targets.add(source)
        # The old source position suffices to withhold the dependent step.
        # A limited pickup must not open the omitted source's original words.
        changed.update(target for target, *_ in omissions)
        for target, index in gaps:
            review = nodes[target]['data']['reviews'][index]
            if target not in verified and relation_marker(review.get('observation')) == 'needs':
                changed.add(target)
        frontier = next_targets - visited
    return _reachable(changed, dependents)


def _satisfied(step, assessment):
    return step['kind'] == 'wait_review' and assessment == 'reviewed'


def _status(state, step, assessment, changed):
    if _satisfied(step, assessment):
        return 'satisfied'
    basis = step.get('needs')
    if assessment == 'needs_check' or (basis and (('reflection', basis['id']) in changed
            or version(state, 'reflection', basis['id']) != basis['version'])):
        return 'recheck'
    return 'active' if assessment == 'reviewed' else 'waiting'


def derive_steps(state, aid, cid, members, *, allowed=None):
    """Use the already classified members, including any evidence gaps."""
    statuses = {_member(row): row['status'] for row in members if all(_member(row))
                and (allowed is None or _member(row) in allowed)}
    opened = _open_steps(state, aid, cid, statuses)
    unresolved = [(nid, step) for nid, step in opened if not _satisfied(step, statuses[_member(step)])]
    changed = _changed_bases(state, aid, cid, unresolved, None if allowed is None else statuses.keys())
    steps = [{'note_id': note_id, 'attempt_id': step['attempt_id'], 'problem_id': step['problem_id'],
              'kind': step['kind'], 'status': _status(state, step, statuses[_member(step)], changed)}
             for note_id, step in opened]
    return sorted(steps, key=lambda row: (*_member(row), row['kind'], row['note_id']))


def permits_discussion(state, activity_id, attempt_id, problem_id, assessment):
    """Additional veto for a current, separately authorized and checked discussion."""
    activity = get(state, 'activity', activity_id)
    cid = activity['course_id']
    course = get(state, 'course', cid)
    if not assessment.get('effective') or continuation._restrictions(state, activity_id, course, activity, None):
        return False
    opened = _open_steps(state, activity_id, cid, {(attempt_id, problem_id)})
    if any(step['kind'] == 'self_correct' for _, step in opened):
        return False
    discussion = [(nid, step) for nid, step in opened if step['kind'] == 'discussion']
    changed = _changed_bases(state, activity_id, cid, discussion, {(attempt_id, problem_id)})
    return all(_status(state, step, 'reviewed', changed) == 'active' for _, step in discussion)


def handoff(state, activity_id, allowed, *, mode=None):
    """The caller supplies authorized (attempt, problem) pairs, never a teacher template."""
    if not allowed:
        return {}
    facts = continuation.snapshot(state, activity_id, mode=mode, allowed=allowed)
    if not facts:
        return {}
    cid, limits, pending, reviewed = facts
    pending = [row for row in pending if all(_member(row)) and _member(row) in allowed]
    steps = [row for row in derive_steps(state, activity_id, cid, pending + reviewed, allowed=allowed)
             if row['status'] != 'satisfied']
    if not steps and not pending:
        return {}
    # A note can refer to other questions. Its identity is not a handoff pointer.
    packet = {'steps': [{k: row[k] for k in ('attempt_id', 'problem_id', 'kind', 'status')} for row in steps],
              'restrictions': limits}
    if pending:
        packet['pending'] = [{k: row[k] for k in ('attempt_id', 'problem_id', 'status')} for row in pending]
    return packet
