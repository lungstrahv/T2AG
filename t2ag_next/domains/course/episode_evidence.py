"""Resolve and retain single-answer evidence without opening the journal."""

from copy import deepcopy
from datetime import datetime
from typing import TypedDict

from t2ag_next import action_registry
from t2ag_next.core.digests import digest
from t2ag_next.core.model import DomainError, fields, get, key, put, require, require_student, version


HELP_LEVELS = frozenset({'concept', 'reasoning_feedback', 'direction', 'reference', 'solution'})
MODES = frozenset({'autonomous', 'guided', 'restatement_after_reading', 'redo_without_solution', 'unknown'})
ABILITIES = (
    'explain_basis', 'explain_key_step', 'identify_error',
    'unpack_premise', 'boundary_counterexample', 'refute_specious',
)
FACTS = frozenset({'help_event', 'help_coverage', 'process', 'understanding', 'exposure', 'reliability',
                   'knowledge_link', 'evidence_disposition'})
REFERENCE_KINDS = frozenset({
    'attempt', 'block', 'review', 'criterion', 'exercise', 'session', 'ticket', 'exam', 'exam_bank',
    'evidence_attribution', 'retest_plan', 'mistake', 'variant', 'aged_review', 'timespan', 'student',
    'activity', 'course', 'source', 'page', 'page_head', 'scope', 'checkpoint', 'cursor',
    'learning_structure', 'learning_segment', 'knowledge_note', 'study_note', 'pattern', 'method_use',
    'method_feedback', 'milestone', 'praxis', 'engagement', 'engagement_entry', 'reading', 'reading_note',
})


class StoredFinding(TypedDict):
    code: str
    status: str
    message: str
    object: str
    details: dict


GOVERNANCE_KINDS = frozenset({'issue', 'rule', 'history', 'adr', 'evolution', 'campaign', 'case_matrix', 'governance_history', 'governance_run', 'governance_verdict', 'independent_review', 'validation', 'version_qualification', 'version_record'})
DOMAIN_EPISODES = frozenset({'milestone', 'praxis', 'engagement', 'engagement_entry', 'reading'})


def rules6():
    return action_registry.CURRENT >= 6


def rules10():
    return action_registry.CURRENT >= 10


def rules11():
    return action_registry.CURRENT >= 11


def teaching_mode(value):
    require(value in ('handout_guided', 'stepwise_qa'), 'TEACHING_MODE', 'Use handout_guided or stepwise_qa.')
    return value


def scope_anchor(value):
    require(isinstance(value, dict) and _string(value.get('anchor_kind')) and _string(value.get('anchor_id')),
            'SCOPE_ANCHOR', 'Retain an open anchor_kind and anchor_id locator.')
    return deepcopy(value)


def discussion_source(state, request, payload):
    if 'source_discussion_ref' not in payload:
        return None
    from t2ag_next.domains.dialogue import source_entry
    source_entry(state, request, payload['source_discussion_ref'])
    return deepcopy(payload['source_discussion_ref'])


def canonical_episode(episode):
    if isinstance(episode, dict) and 'anchor_kind' in episode:
        anchor = scope_anchor(episode)
        result = {'kind': anchor['anchor_kind'], 'id': anchor['anchor_id']}
        selector = {'attempt': 'problem_id', 'block': 'response_id'}.get(result['kind'])
        if selector and isinstance(anchor.get('sub_ref'), str):
            result[selector] = anchor['sub_ref']
        return result
    return episode


def rules5():
    return action_registry.CURRENT >= 5


def require_rules5():
    require(rules5(), 'RULES5_REQUIRED', 'This evidence field or action requires installed rules5.')


def guard_fields(payload, names):
    if set(payload) & set(names):
        require_rules5()


def _string(value):
    return isinstance(value, str) and bool(value.strip())


def _rows(state, kind):
    return ((e['id'], e['data']) for e in state['objects'].values() if e['kind'] == kind)


def _data(state, kind, identity):
    return get(state, kind, identity, False) if _string(identity) else None


def episode_key(episode):
    episode = canonical_episode(episode)
    if not isinstance(episode, dict) or not _string(episode.get('id')):
        return None
    kind = episode.get('kind')
    if kind in DOMAIN_EPISODES and set(episode) == {'kind', 'id'}:
        return kind, episode['id'], None
    field = {'attempt': 'problem_id', 'block': 'response_id'}.get(kind) if isinstance(kind, str) else None
    if field and set(episode) == {'kind', 'id', field} and _string(episode.get(field)):
        return kind, episode['id'], episode[field]
    return None


def _member(rows, field, identity):
    return next((row for row in rows if isinstance(row, dict) and row.get(field) == identity), None)


def _course(state, kind, data):
    if kind == 'course':
        return data.get('id')
    if kind == 'review':
        attempt = _data(state, 'attempt', data.get('attempt_id'))
        return _course(state, 'attempt', attempt) if attempt else None
    if kind == 'criterion':
        target_kind, identity = data.get('target_kind'), data.get('target_id')
        if target_kind == 'course':
            return identity
        if target_kind == 'exercise':
            activity = _data(state, 'activity', identity)
            return activity.get('course_id') if activity else None
        if target_kind in {'block', 'exam_bank'}:
            target = _data(state, target_kind, identity)
            return _course(state, target_kind, target) if target else None
    if data.get('course_id'):
        return data['course_id']
    activity = _data(state, 'activity', data.get('activity_id'))
    return activity.get('course_id') if activity else None


def _selected_member(kind, data, member):
    if member is None:
        return data
    if not isinstance(member, dict):
        return None
    if set(member) == {'declaration_id'} and kind in {'attempt', 'block'} | DOMAIN_EPISODES:
        return _member(data.get('episode_declarations', []), 'declaration_id', member['declaration_id'])
    if set(member) == {'problem_id'}:
        if kind == 'attempt':
            return _member(data.get('answers', []), 'problem_id', member['problem_id'])
        if kind == 'review':
            return _member(data.get('ratings', []), 'problem_id', member['problem_id'])
        if kind in {'exercise', 'exam_bank'} and _string(member['problem_id']):
            return data.get('problems', {}).get(member['problem_id'])
    if kind == 'block' and 'response_id' in member:
        if set(member) == {'response_id'}:
            return _member(data.get('responses', []), 'response_id', member['response_id'])
        if set(member) == {'response_id', 'judgment_id'}:
            result = _member(data.get('judgments', []), 'judgment_id', member['judgment_id'])
        elif set(member) == {'response_id', 'legacy_index'}:
            index = member['legacy_index']
            rows = data.get('judgments', [])
            result = rows[index] if type(index) is int and 0 <= index < len(rows) else None
        else:
            return None
        return result if result and result.get('response_id') == member['response_id'] else None
    if kind in DOMAIN_EPISODES and set(member) == {'assessment'} and member['assessment'] is True:
        return data.get('assessment')
    if kind == 'mistake' and set(member) == {'credit_id'}:
        return _member(data.get('retests', []), 'credit_id', member['credit_id'])
    if kind == 'mistake' and set(member) == {'legacy_index'}:
        index = member['legacy_index']
        rows = data.get('retests', [])
        return rows[index] if type(index) is int and 0 <= index < len(rows) and not rows[index].get('credit_id') else None
    if kind == 'retest_plan' and set(member) == {'slot_index'}:
        index = member['slot_index']
        slots = data.get('slots', [])
        return slots[index] if type(index) is int and 0 <= index < len(slots) else None
    if kind == 'retest_plan' and set(member) == {'exception_id'}:
        return _member(data.get('execution', {}).get('exceptions', []), 'id', member['exception_id'])
    return None


def resolve_ref(state, ref, *, usage='evidence', episode=None, course_id=None):
    """Resolve an allowlisted object/member and its ownership at the given snapshot."""
    if isinstance(ref, dict) and 'anchor_kind' in ref:
        anchor = scope_anchor(ref)
        return {'status': 'annotation', 'ref': anchor, 'reason': 'weak_anchor'}
    if (not isinstance(ref, dict) or not set(ref) <= {'kind', 'id', 'member', 'event_seq', 'sha256'}
            or not _string(ref.get('kind')) or ref['kind'] not in REFERENCE_KINDS or not _string(ref.get('id'))
            or ('event_seq' in ref and (type(ref['event_seq']) is not int or ref['event_seq'] < 0))):
        return {'status': 'invalid', 'ref': ref, 'reason': 'invalid_shape'}
    kind, identity = ref['kind'], ref['id']
    target = _data(state, kind, identity)
    result = {'ref': deepcopy(ref)}
    if target is None:
        return {**result, 'status': 'missing', 'reason': 'missing_target'}
    member = _selected_member(kind, target, ref.get('member'))
    if not isinstance(member, dict):
        return {**result, 'status': 'missing', 'reason': 'missing_member'}
    owner = identity if kind == 'course' else _course(state, kind, target)
    if kind == 'cursor' and owner is None:
        activity = _data(state, 'activity', identity)
        owner = activity.get('course_id') if activity else None
    if course_id is not None and kind in {'source', 'page', 'page_head'}:
        source = target if kind == 'source' else _data(state, 'source', target.get('source_id'))
        if not source or course_id not in source.get('course_ids', []):
            return {**result, 'status': 'mismatch', 'reason': 'ownership_mismatch'}
    if course_id is not None and owner is not None and owner != course_id:
        return {**result, 'status': 'mismatch', 'reason': 'ownership_mismatch'}
    if (course_id is not None and owner is None and kind not in {'source', 'page', 'page_head', 'student', 'reading', 'engagement', 'engagement_entry'}
            and not (kind == 'pattern' and target.get('scope') == 'global')):
        return {**result, 'status': 'mismatch', 'reason': 'ownership_mismatch'}
    if episode is not None and usage in {'answer', 'judgment'}:
        canonical = episode_key(episode)
        selector = ref.get('member') or {}
        actual = {'attempt': ('attempt', identity, selector.get('problem_id')),
                  'review': ('attempt', target.get('attempt_id'), selector.get('problem_id')),
                  'block': ('block', identity, selector.get('response_id'))}.get(kind)
        if kind in DOMAIN_EPISODES:
            actual = (kind, identity, None)
        permitted = (kind == 'attempt' or kind == 'block' and set(selector) == {'response_id'}) if usage == 'answer' else (
            kind == 'review' or kind == 'block' and bool({'judgment_id', 'legacy_index'} & selector.keys()))
        if kind in DOMAIN_EPISODES:
            permitted = not selector if usage == 'answer' else selector == {'assessment': True}
        if actual != canonical or not permitted:
            return {**result, 'status': 'mismatch', 'reason': 'ownership_mismatch'}
    if 'sha256' in ref and ref['sha256'] not in (digest(member), member.get('sha256'), member.get('blob_sha256')):
        return {**result, 'status': 'mismatch', 'reason': 'digest_mismatch'}
    if 'event_seq' in ref and ref['event_seq'] > state.get('revision', -1):
        return {**result, 'status': 'missing', 'reason': 'unverifiable_source'}
    if 'event_seq' in ref and (target.get('history_only') or target.get('migration_requires_reconciliation')):
        return {**result, 'status': 'unverifiable', 'reason': 'unverifiable_source'}
    if usage == 'student_words' and not _student_words(kind, target, member):
        return {**result, 'status': 'invalid', 'reason': 'unverifiable_source'}
    return {**result, 'status': 'resolved', 'owner_version': version(state, kind, identity),
            'course_id': owner, 'evidence': deepcopy(member)}


def _student_words(kind, entity, item):
    if kind not in {'attempt', 'block', 'study_note'} or item is entity and kind != 'study_note':
        return False
    actor = item.get('student') or entity.get('student') or item.get('actor') or item.get('provenance') or {}
    text = item.get('answer') or item.get('text') or item.get('body')
    return actor.get('role') == 'student' and _string(text)


def _assert_refs(state, refs, *, course_id=None, usage='evidence'):
    require(isinstance(refs, list) and bool(refs), 'EPISODE_REF_INVALID', 'Retain concrete evidence references.')
    resolved = []
    for ref in refs:
        item = resolve_ref(state, ref, course_id=course_id, usage=usage)
        if item['status'] == 'mismatch':
            raise DomainError('EPISODE_REF_MISMATCH', 'Evidence belongs to a different object, answer or course.', {'ref': ref})
        require(item['status'] == 'resolved', 'EPISODE_REF_INVALID', 'Evidence reference must resolve to a retained member.')
        resolved.append(item)
    return resolved


def _instant(value):
    if not _string(value):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def occurrence(value):
    if value is None:
        return {'at': None, 'quality': 'unknown', 'refs': []}
    require(isinstance(value, dict) and value.get('quality') in ('observed', 'reported', 'estimated', 'unknown')
            and isinstance(value.get('refs', []), list), 'EPISODE_REF_INVALID', 'Use a sourced, timezone-aware occurrence.')
    if value['quality'] == 'unknown':
        require(value.get('at') is None, 'EPISODE_REF_INVALID', 'Unknown occurrence has no claimed instant.')
    else:
        require(_instant(value.get('at')) is not None, 'EPISODE_REF_INVALID', 'Use an actual occurrence with timezone.')
    return {'at': value.get('at'), 'quality': value['quality'], 'refs': deepcopy(value.get('refs', []))}


def _answer_ref(episode):
    kind, identity, member = episode_key(episode)
    return {'kind': kind, 'id': identity, **({'member': {'problem_id' if kind == 'attempt' else 'response_id': member}} if member is not None else {})}


def answer_basis(state, episode):
    episode = canonical_episode(episode)
    canonical = episode_key(episode)
    if canonical is None:
        return None
    kind, identity, _ = canonical
    parent = _data(state, kind, identity)
    answer = _selected_member(kind, parent, _answer_ref(episode).get('member')) if parent else None
    if answer is None:
        return None
    happened = answer.get('occurred') or parent.get('answer_occurred')
    if not happened and (submitted := parent.get('submitted_at')):
        happened = {'at': submitted, 'quality': 'reported', 'refs': [_answer_ref(episode)]}
    return {'answer': answer, 'parent': parent, 'activity_id': parent.get('activity_id'),
            'course_id': _course(state, kind, parent), 'session_id': answer.get('session_id') or parent.get('session_id'),
            'occurred': happened or occurrence(None), 'criterion_id': answer.get('criterion_id') or parent.get('criterion_id')}


def _judgments(state, episode, basis):
    kind, identity, member = episode_key(episode)
    if kind in DOMAIN_EPISODES:
        assessment = basis['parent'].get('assessment')
        return [({'kind': kind, 'id': identity, 'member': {'assessment': True}}, assessment, assessment, True)] if assessment else []
    if kind == 'attempt':
        exam = _data(state, 'exam', basis['parent'].get('exam_id'))
        all_rows = [(rid, review) for rid, review in _rows(state, 'review') if review.get('attempt_id') == identity]
        superseded = {row.get('supersedes') for _, row in all_rows}
        return [({'kind': 'review', 'id': rid, 'member': {'problem_id': member}}, rating, review,
                 rid == exam.get('review_id') if exam and exam.get('review_id') else rid not in superseded)
                for rid, review in all_rows if (rating := _member(review.get('ratings', []), 'problem_id', member))]
    rows = [(index, row) for index, row in enumerate(basis['parent'].get('judgments', [])) if row.get('response_id') == member]
    return [({'kind': 'block', 'id': identity, 'member': {'response_id': member, **(
        {'judgment_id': row['judgment_id']} if row.get('judgment_id') else {'legacy_index': index})}}, row, row, index == rows[-1][0])
        for index, row in rows]


def active_declarations(parent, episode):
    rows = [row for row in parent.get('episode_declarations', []) if row.get('target') == episode]
    replaced = {row.get('supersedes') for row in rows}
    return [row for row in rows if row.get('declaration_id') not in replaced and row.get('operation') != 'withdraw']


def _relative(event, basis):
    help_time = event.get('occurred') or {}
    answer_time = basis.get('occurred') or {}
    instant, submitted = _instant(help_time.get('at')), _instant(answer_time.get('at'))
    # Estimated values cannot establish ordering around the immutable original answer.
    if instant and submitted and help_time.get('quality') in {'observed', 'reported'} and answer_time.get('quality') in {'observed', 'reported'}:
        if instant > submitted:
            return 'after'
        if instant < submitted:
            return 'during' if event.get('relative_to_answer') == 'during' and event.get('relation_refs') else 'before'
    if event.get('verified_relative_to_answer') in {'before', 'during', 'after'}:
        return event['verified_relative_to_answer']
    return 'unknown'


def _legacy_help(basis, episode):
    episode = canonical_episode(episode)
    if episode['kind'] != 'attempt':
        return []
    return [deepcopy(row) for row in basis['parent'].get('assistance', {}).get(episode['problem_id'], {}).get('evidence', [])
            if row.get('level') in HELP_LEVELS]


def validate_objectives(criterion):
    objectives = criterion.get('objectives')
    require(rules10() and criterion.get('target_kind') == 'exercise' and isinstance(objectives, dict)
            and objectives and objectives.keys() <= set(criterion.get('problem_ids', [])),
            'OBJECTIVES_INVALID', 'Bind the objectives to actual daily exercise problems before presentation.')
    for rows in objectives.values():
        require(isinstance(rows, list) and rows and all(isinstance(row, dict) and _string(row.get('id'))
                and row.get('kind') in ('selection', 'recall', 'application') and _string(row.get('condition'))
                for row in rows) and len({row['id'] for row in rows}) == len(rows),
                'OBJECTIVES_INVALID', 'Each objective needs a unique identity, ability and condition.')


def submission_chain(state, episode, parent):
    """Only a supplement incorporates the earlier draft into its actual proof."""
    seen = set()
    while episode.get('kind') == 'attempt' and episode['id'] not in seen:
        seen.add(episode['id'])
        yield episode['id'], parent
        link = parent.get('submission') or {}
        prior = link.get('prior_episode') or {}
        if (link.get('relation') != 'supplement' or prior.get('kind') != 'attempt'
                or prior.get('problem_id') != episode['problem_id']):
            break
        earlier = _data(state, 'attempt', prior.get('id'))
        if not earlier or earlier.get('activity_id') != parent.get('activity_id'):
            break
        episode, parent = prior, earlier


def _method_contacts(state, episode, basis):
    contacts = {}
    contributions = {identity for identity, _ in submission_chain(state, episode, basis['parent'])}
    for identity, use in _rows(state, 'course_method_use'):
        if (use.get('course_id') != basis['course_id'] or use.get('activity_id') != basis['activity_id']
                or use.get('problem_id') != episode.get('problem_id')):
            continue
        event = {'occurred': {'at': use.get('delivered_at'), 'quality': 'observed'}}
        relative = 'none' if use.get('delivered_scope') == 'none' else _relative(event, basis)
        bound = use.get('applied_to') or use.get('attempt_id')
        previous = bound is not None and bound not in contributions
        if previous and relative in ('none', 'after'):
            continue
        use = _data(state, 'course_method_use', identity)
        contact = {'method_use_id': identity, 'method_id': use.get('method_id'), 'relative_to_answer': relative,
                   'selected_by': use.get('selected_by'), 'prior_hint': use.get('prior_hint'),
                   'delivered_at': use.get('delivered_at'), 'delivered_scope': use.get('delivered_scope')}
        if previous:
            # Preserve what was seen without awarding another selection/use
            # or assigning the work on a previous draft to the current one.
            contact['contact_only'] = True
        else:
            contact.update({k: use.get(k) for k in ('requested_by', 'used', 'performed_by')})
            if bound is not None and bound != episode['id']:
                contact['incorporated_attempt_id'] = bound
        contacts[identity] = contact
    return contacts


def _objective_results(state, episode, basis, criterion, rating, *, validate=False, events=()):
    goals = criterion.get('objectives', {}).get(episode.get('problem_id'), [])
    if not goals:
        if validate:
            require('objective_results' not in rating, 'OBJECTIVES_INVALID', 'Use only the original objectives.')
        return []
    results = rating.get('objective_results', [])
    if validate:
        require(isinstance(results, list) and len(results) == len(goals)
                and all(isinstance(r, dict) and _string(r.get('id')) and _string(r.get('step'))
                        and r.get('judgment') in ('achieved', 'not_achieved', 'unverified')
                        and r.get('completed_by') in ('student', 'teacher', 'joint', 'unknown') for r in results)
                and {r['id'] for r in results} == {g['id'] for g in goals},
                'OBJECTIVE_RESULTS', 'Assess exactly the previously specified objectives and identify each contribution.')
    contacts = _method_contacts(state, episode, basis)
    applicable = {i for i, contact in contacts.items() if contact['relative_to_answer'] != 'after'}
    current = {i for i in applicable if not contacts[i].get('contact_only')}
    selected_methods = {contacts[i]['method_id'] for i in current if contacts[i].get('used')}
    rows = []
    for goal in goals:
        result = _member(results, 'id', goal['id']) or {}
        ids = result.get('method_use_ids', [result['method_use_id']] if 'method_use_id' in result else [])
        if validate:
            require(isinstance(ids, list) and all(_string(i) for i in ids) and len(ids) == len(set(ids))
                    and not ('method_use_id' in result and 'method_use_ids' in result)
                    and current <= set(ids) <= contacts.keys(), 'OBJECTIVE_METHOD',
                    'Cite the relevant method records of this problem, including previous help.')
        completed = result.get('completed_by', 'unknown')
        standing = ('unknown' if completed == 'unknown' or result.get('judgment') == 'unverified'
                    else 'verified' if completed == 'student' else 'disproved')
        prior_step = result.get('prior_step_episode')
        prior = answer_basis(state, prior_step) if prior_step else None
        if prior_step and validate:
            require(prior and prior_step.get('kind') == 'attempt' and prior_step['id'] != episode['id']
                    and prior_step.get('problem_id') == episode.get('problem_id')
                    and prior['activity_id'] == basis['activity_id'] and _string(result.get('prior_excerpt'))
                    and result['prior_excerpt'] in prior['answer'].get('text', ''),
                    'OBJECTIVE_METHOD', 'Bind the earlier step to the original words on this problem.')
        for identity in applicable:
            contact = contacts[identity]
            scope = contact['delivered_scope']
            earlier = (_instant(prior['occurred'].get('at')) if prior
                       and prior['occurred'].get('quality') in ('observed', 'reported') else None)
            delivery = _instant(contact['delivered_at'])
            if earlier and delivery and earlier < delivery:
                continue
            if goal['kind'] == 'selection' and contact.get('contact_only'):
                # The learner can choose a different route. A later request
                # for the same route cannot erase who already supplied it.
                if (contact['method_id'] and selected_methods and None not in selected_methods
                        and contact['method_id'] not in selected_methods):
                    continue
                if (contact['method_id'] and contact['method_id'] in selected_methods
                        and contact['relative_to_answer'] in ('before', 'during')
                        and (contact['selected_by'] in ('teacher', 'joint') or contact['prior_hint'] is True)):
                    standing = 'disproved'
                elif (not selected_methods or not contact['method_id'] or None in selected_methods
                      or contact['relative_to_answer'] == 'unknown' or contact['selected_by'] != 'student'
                      or contact['prior_hint'] is not False) and standing != 'disproved':
                    standing = 'unknown'
                continue
            if (identity in current and identity not in ids) or scope == 'unknown' or contact['relative_to_answer'] == 'unknown':
                if standing != 'disproved':
                    standing = 'unknown'
            elif goal['kind'] == 'selection':
                if contact['selected_by'] in ('teacher', 'joint') or contact['prior_hint'] is True:
                    standing = 'disproved'
                elif (contact['selected_by'] != 'student' or contact['prior_hint'] is not False
                      or contact['used'] is not True) and standing != 'disproved':
                    standing = 'unknown'
            elif ((goal['kind'] == 'recall' and scope not in ('name', 'none'))
                  or (goal['kind'] == 'application' and (scope == 'solution_step'
                      or contact.get('used') and contact['performed_by'] in ('teacher', 'joint')))):
                standing = 'disproved'
        for event in events:
            when = event['relative_to_answer']
            if when == 'after':
                continue
            # A direction can select a route without supplying its application.
            # A teacher-provided key verification is recorded as a solution.
            if when == 'unknown':
                if standing != 'disproved':
                    standing = 'unknown'
            elif (event['level'] == 'solution' or
                  (event['level'] == 'direction' and goal['kind'] == 'selection') or
                  (event['level'] == 'reference' and goal['kind'] in ('recall', 'selection'))):
                standing = 'disproved'
        rows.append({**deepcopy(goal), 'judgment': result.get('judgment', 'unverified'),
                     'step': result.get('step'), 'completed_by': completed, 'independent': standing,
                     'contacts': list(contacts.values())})
    return rows


def validate_objective_results(state, episode, basis, rating):
    if rules10():
        criterion = _data(state, 'criterion', basis['criterion_id']) or {}
        _objective_results(state, episode, basis, criterion, rating, validate=True)


def _vector(state, episode, basis, judgment_ref, rating, assessment, *, rows=None):
    episode = canonical_episode(episode)
    criterion_id = assessment.get('criterion_id') or basis.get('criterion_id')
    criterion = _data(state, 'criterion', criterion_id) or {}
    declared = rows if rows is not None else active_declarations(basis['parent'], episode)
    claims = {row['fact_type']: row.get('claim', {}) for row in declared}
    facts = {**basis['answer'].get('episode_evidence', {}), **rating.get('episode_evidence', {})}
    process = {'mode': 'unknown', 'evidence_refs': [], **facts.get('process', {}), **claims.get('process', {})}
    understanding = {name: {'status': 'unknown', 'evidence_refs': []} for name in ABILITIES}
    understanding.update(facts.get('understanding', {}))
    for declaration in declared:
        if declaration['fact_type'] == 'understanding':
            claim = declaration['claim']
            understanding[claim['ability']] = {key_: value for key_, value in claim.items() if key_ != 'ability'}
    goal = None
    if rules11() and episode['kind'] == 'attempt' and criterion.get('retest_rule') == 11:
        from . import retest_targets
        goal = retest_targets.target(criterion, episode['problem_id'])
    if goal:
        events = [{**event, 'relative_to_answer': retest_targets.relative(event, episode, basis)}
                  for event in retest_targets.help_events(state, episode)]
    else:
        help_events = _legacy_help(basis, episode)
        help_events += [row['claim'] for row in declared if row['fact_type'] == 'help_event']
        events = [{**event, 'relative_to_answer': _relative(event, basis)} for event in help_events]
    help_coverage = {**facts.get('help_coverage', {}), **claims.get('help_coverage', {})}
    exposure = {'kind': 'unknown', 'prior_answer_contact': 'unknown', 'prior_attempt_count': None,
                'lineage_refs': [], 'difference_reason': None, **basis['answer'].get('observed_exposure', {}),
                **facts.get('exposure', {}), **claims.get('exposure', {})}
    if any(item.get('level') == 'solution' and item['relative_to_answer'] in {'before', 'during'} for item in events):
        exposure['prior_answer_contact'] = 'seen'
    reliability = {'completeness': 'unknown', 'criterion_frozen_before_answer': 'unknown', 'interference': 'unknown',
                   'issues': [], 'repair_refs': [], **facts.get('reliability', {}), **claims.get('reliability', {})}
    if criterion.get('recovery') or assessment.get('recovery') or basis['answer'].get('recovery'):
        reliability['criterion_frozen_before_answer'] = 'no'
    elif basis['answer'].get('criterion_frozen_before_answer') is True or basis['parent'].get('criterion_frozen_before_answer') is True:
        reliability['criterion_frozen_before_answer'] = 'yes'
    if (basis['parent'].get('exam_id') and rating.get('evidence_class') == 'polluted' or
            any(event.get('polluted') and event['relative_to_answer'] in {'before', 'during'} for event in events)):
        reliability['interference'] = 'affected'
    elif any(event.get('polluted') and event['relative_to_answer'] == 'unknown' for event in events):
        reliability['interference'] = 'unknown'
    objectives = (_objective_results(state, episode, basis, criterion, rating, events=events)
                  if rules10() and episode['kind'] == 'attempt' and criterion.get('objectives') else [])
    vector = {'schema_version': 1, 'episode': deepcopy(episode),
            **({'objectives': objectives} if objectives else {}),
            'assessment': {'judgment_ref': deepcopy(judgment_ref), 'criterion_ref': {'kind': 'criterion', 'id': criterion_id} if criterion else None},
            'result': {'verdict': rating.get('verdict'), 'score': rating.get('score'),
                       'max_score': criterion.get('max_scores', {}).get(episode.get('problem_id')),
                       'parts': deepcopy(rating.get('parts', rating.get('subparts', []))), 'rationale_ref': deepcopy(judgment_ref)},
            'help': {'coverage': help_coverage.get('coverage', 'unknown'), 'events': deepcopy(events),
                     'evidence_refs': deepcopy(help_coverage.get('evidence_refs', []))},
            'process': deepcopy(process), 'understanding': deepcopy(understanding), 'exposure': deepcopy(exposure),
            'reliability': deepcopy(reliability)}
    if goal:
        retest_targets.assess(state, episode, basis, goal, rating, vector)
    return vector


def project_vector(state, identity, record, course):
    record = deepcopy(record)
    episode = {'kind': 'milestone', 'id': identity}
    configured = course.get('verification_plans', {}).get(record.get('milestone_id'), {})
    # A recorded advance plan proves its own timing; an imported narrative does not.
    record['criterion_frozen_before_answer'] = bool(configured.get('started_revision') is not None
        and configured['started_revision'] <= state['revision'] and record.get('plan_sha256') == configured.get('plan_sha256'))
    record['answer_occurred'] = occurrence(record.get('answer_occurred'))
    assessment = {'verdict': {'pass': 'correct', 'fail': 'incorrect', 'environment_failure': 'uncertain'}[record['result']],
                  'rationale': deepcopy(record['verification']), 'verification_plan_ref': record.get('plan_sha256')}
    record['assessment'] = assessment
    working = deepcopy(state)
    working['objects'][key('milestone', identity)] = {'kind': 'milestone', 'id': identity,
        'version': state['revision'] + 1, 'data': record}
    basis = answer_basis(working, episode)
    if record.get('episode_facts'):
        assessment['episode_evidence'] = validate_inline(working, episode, basis, record['episode_facts'])
    vector = build_vector(working, episode, basis, {'kind': 'milestone', 'id': identity, 'member': {'assessment': True}}, assessment, assessment)
    verify_vector_consistency(vector)
    assessment['vector'] = vector
    return record


def independence(vector):
    events = vector['help']['events']
    mode = vector['process']['mode']
    contact = vector['exposure']['prior_answer_contact']
    interference = vector['reliability']['interference']
    goals = vector.get('objectives', [])
    if any(row['independent'] == 'disproved' for row in goals):
        return 'disproved'
    if any(row['independent'] != 'verified' for row in goals):
        return 'unknown'
    if vector['result']['verdict'] == 'correct' and any(row['judgment'] != 'achieved' for row in goals):
        return 'unknown'
    if goals:
        if mode == 'restatement_after_reading' or contact == 'seen' or interference == 'affected':
            return 'disproved'
        if (mode in ('autonomous', 'guided') and contact == 'not_seen' and interference == 'clean'
                and vector['help']['coverage'] == 'complete'):
            return 'verified'
        return 'unknown'
    if mode in {'guided', 'restatement_after_reading'} or contact == 'seen' or interference == 'affected' or any(
            event['relative_to_answer'] in {'before', 'during'} for event in events):
        return 'disproved'
    if (mode == 'autonomous' and contact == 'not_seen' and interference == 'clean'
            and vector['help']['coverage'] == 'complete' and all(event['relative_to_answer'] == 'after' for event in events)):
        return 'verified'
    return 'unknown'


def build_vector(state, episode, basis, judgment_ref, rating, assessment):
    return _vector(state, episode, basis, judgment_ref, rating, assessment)


def read_episode(state, episode, *, judgment_ref=None):
    """Return the retained judgment and current evidence without changing either."""
    episode = canonical_episode(episode)
    basis = answer_basis(state, episode)
    if basis is None:
        return {'episode': deepcopy(episode), 'assessment': None, 'original_vector': None, 'effective_vector': None,
                'evidence_refs': [], 'independent': 'unknown', 'pending': ['answer_missing']}
    rows = _judgments(state, episode, basis)
    if judgment_ref is None:
        candidates = [row for row in rows if row[3]]
    else:
        candidates = [row for row in rows if row[0] == judgment_ref]
    if len(candidates) != 1:
        return {'episode': deepcopy(episode), 'assessment': None, 'original_vector': None, 'effective_vector': None,
                'evidence_refs': [_answer_ref(episode)], 'independent': 'unknown',
                'pending': ['assessment_conflict' if len(candidates) > 1 else 'assessment_missing']}
    ref, rating, judgment, effective = candidates[0]
    declared = active_declarations(basis['parent'], episode)
    withdrawn = any(row['fact_type'] == 'evidence_disposition' and row['claim'].get('judgment_ref') == ref for row in declared)
    history = any(row.get('history_only') or row.get('migration_requires_reconciliation') for row in (judgment, basis['parent']))
    current = _vector(state, episode, basis, ref, rating, judgment, rows=declared)
    original = rating.get('vector') or _vector(state, episode, basis, ref, rating, judgment, rows=[])
    valid = effective and not withdrawn and not history
    independent = independence(current) if valid else 'unknown'
    pending = (['withdrawn'] if withdrawn else []) + (['historical'] if not effective or history else [])
    if independent == 'unknown' and valid:
        pending.append('independence_unverified')
    fact_refs = [{'kind': episode['kind'], 'id': episode['id'], 'member': {'declaration_id': row['declaration_id']}}
                 for row in declared]
    if 'retest_target' in current:
        from . import retest_targets
        for step, part in retest_targets.attempt_chain(state, episode):
            if step != episode:
                fact_refs.append(_answer_ref(step))
                fact_refs.extend({'kind': 'attempt', 'id': step['id'], 'member': {'declaration_id': row['declaration_id']}}
                                 for row in active_declarations(part['parent'], step))
    return {'episode': deepcopy(episode), 'assessment': {**current['assessment'], 'effective': valid,
            'historical_verdict': rating.get('verdict'), 'historical_independent': rating.get('independent'),
            'historical_evidence_class': rating.get('evidence_class')}, 'original_vector': deepcopy(original),
            'effective_vector': current, 'evidence_refs': [_answer_ref(episode), ref, *fact_refs],
            'independent': independent, 'pending': pending}


def effective_judgment(state, episode):
    """Resolve the current leaf and the exact member-level correction chain.

    An unchanged attempt (or unchanged old review version) is not proof that
    a teacher's earlier judgment still stands. Missing and conflicting leaves
    stay unresolved. A replacement can also leave a sibling rating intact.
    """
    episode = canonical_episode(episode)
    observed = read_episode(state, episode)
    assessment = observed['assessment'] or {}
    current = assessment.get('judgment_ref')
    active = bool(assessment.get('effective'))
    basis = answer_basis(state, episode)
    rows = _judgments(state, episode, basis) if basis else []
    history = []
    supersedes = None
    equivalent = []
    for ref, rating, review, _ in rows:
        previous = None
        if ref['kind'] == 'review' and review.get('supersedes'):
            previous = {**ref, 'id': review['supersedes']}
        elif ref['kind'] == 'block' and history:
            previous = history[-1]['judgment_ref']
        if ref == current:
            supersedes = previous
        history.append({'judgment_ref': ref, 'supersedes': previous,
                        'verdict': rating.get('verdict'), 'effective': active and ref == current})
    if active and current['kind'] == 'review':
        # Membership scans find the leaf. Bind that specific dependency too.
        _data(state, 'review', current['id'])
        by_id = {ref['id']: (ref, {k: v for k, v in rating.items() if k != 'vector'}, review)
                 for ref, rating, review, _ in rows}
        ref, actual, review = by_id[current['id']]
        while review.get('supersedes') in by_id:
            ref, prior, review = by_id.pop(review['supersedes'])
            if prior != actual or review.get('criterion_id') != basis['criterion_id']:
                break
            equivalent.append(ref)
    return {'episode': deepcopy(episode), 'judgment_ref': current, 'effective': active,
            'supersedes': supersedes, 'history': history, 'equivalent_refs': equivalent,
            'pending': observed['pending'], 'independent': observed['independent'],
            'objectives': (observed['effective_vector'] or {}).get('objectives', []),
            'verdict': (observed['effective_vector'] or {}).get('result', {}).get('verdict') if active else None}


def _checked_occurrence(state, value, course_id):
    occurred = occurrence(value)
    if occurred['refs']:
        _assert_refs(state, occurred['refs'], course_id=course_id)
    return occurred


def check_claim(state, episode, basis, fact_type, claim):
    require(isinstance(claim, dict), 'EPISODE_REF_INVALID', 'Use a structured evidence claim.')
    cid = basis.get('course_id')
    result = deepcopy(claim)
    if fact_type == 'help_event':
        fields(claim, 'id', 'level', 'source_ref')
        require(_string(claim['id']) and claim['level'] in HELP_LEVELS, 'EPISODE_REF_INVALID', 'Name actual help and its level.')
        require(claim['source_ref'].get('kind') != 'ticket' if isinstance(claim['source_ref'], dict) else False,
                'EPISODE_REF_INVALID', 'A permission ticket alone does not establish actual help.')
        _assert_refs(state, [claim['source_ref']], course_id=cid)
        result['occurred'] = _checked_occurrence(state, claim.get('occurred'), cid)
        require(result['occurred']['quality'] == 'unknown' or result['occurred']['refs'],
                'EPISODE_REF_INVALID', 'A reported help time needs an actual source reference.')
        result.pop('verified_relative_to_answer', None)
        relative = claim.get('relative_to_answer', 'unknown')
        require(relative in ('before', 'during', 'after', 'unknown'), 'EPISODE_REF_INVALID', 'Use a supported relationship to the original answer.')
        if claim.get('relation_refs'):
            related = _assert_refs(state, claim['relation_refs'], course_id=cid)
            if any(item['evidence'].get('help_relation') == {'episode': episode, 'help_id': claim['id'], 'relation': relative}
                   for item in related):
                result['verified_relative_to_answer'] = relative
        result['relative_to_answer'] = _relative(result, basis)
    elif fact_type == 'help_coverage':
        require(claim.get('coverage') in ('complete', 'partial', 'unknown'), 'EPISODE_REF_INVALID', 'Specify the actual help record coverage.')
        if claim['coverage'] == 'complete':
            require(claim.get('window') == {'scope': 'whole_episode', 'episode': episode},
                    'EPISODE_REF_INVALID', 'Complete help coverage must identify the exact whole-answer window.')
            _assert_refs(state, claim.get('evidence_refs'), course_id=cid)
    elif fact_type == 'process':
        require(claim.get('mode') in MODES, 'EPISODE_REF_INVALID', 'Use a supported completion process.')
        if claim['mode'] != 'unknown':
            _assert_refs(state, claim.get('evidence_refs'), course_id=cid)
    elif fact_type == 'understanding':
        require(claim.get('ability') in ABILITIES and claim.get('status') in ('verified', 'failed', 'unknown'),
                'EPISODE_REF_INVALID', 'Name one explanation ability and an observed judgment.')
        if claim['status'] != 'unknown':
            refs = claim.get('evidence_refs')
            retained = _assert_refs(state, refs, course_id=cid, usage='student_words')
            occurred = _checked_occurrence(state, claim.get('occurred'), cid)
            require(occurred['quality'] in {'observed', 'reported'} and occurred['refs'],
                    'EPISODE_REF_INVALID', 'Verified explanation requires an attributed actual time basis.')
            for ref, words in zip(refs, retained):
                direct = resolve_ref(state, ref, usage='answer', episode=episode, course_id=cid)
                if direct['status'] == 'resolved':
                    require(ref in occurred['refs'] and _instant(basis['occurred'].get('at')) == _instant(occurred['at']),
                            'EPISODE_REF_MISMATCH', 'Explanation time must match the actual retained answer.')
                else:
                    relation = claim.get('relates_to', {})
                    binding = {'episode': episode, 'step': relation.get('step')}
                    require(relation.get('episode') == episode and _string(relation.get('step'))
                            and words['evidence'].get('relates_to') == binding and ref in occurred['refs'],
                            'EPISODE_REF_MISMATCH', 'Link later student words to this exact original answer and step.')
                    answered = _instant(basis['occurred'].get('at'))
                    later = _instant((words['evidence'].get('occurred') or {}).get('at'))
                    require(answered is not None and later is not None and later == _instant(occurred['at']) and later >= answered,
                            'EPISODE_REF_MISMATCH', 'Retain the actual sequence of the original answer and later explanation.')
    elif fact_type == 'exposure':
        require(claim.get('kind', 'unknown') in ('first', 'repeat', 'near_variant', 'far_transfer', 'unknown')
                and claim.get('prior_answer_contact', 'unknown') in ('seen', 'not_seen', 'unknown')
                and (claim.get('prior_attempt_count') is None or type(claim['prior_attempt_count']) is int and claim['prior_attempt_count'] >= 0),
                'EPISODE_REF_INVALID', 'Describe actual contact, provenance and earlier attempts.')
        if basis['answer'].get('observed_exposure', {}).get('kind') == 'repeat':
            require(claim.get('kind') not in {'first', 'near_variant', 'far_transfer'},
                    'EPISODE_CLAIM_CONFLICT', 'A repeated problem cannot be classified as a new question.')
        if claim.get('kind', 'unknown') != 'unknown' or claim.get('prior_answer_contact', 'unknown') != 'unknown':
            _assert_refs(state, claim.get('lineage_refs'), course_id=cid)
        if claim.get('kind') in ('near_variant', 'far_transfer'):
            require(_string(claim.get('difference_reason')), 'EPISODE_REF_INVALID', 'Describe how the actual variant differs.')
            require(any(ref['kind'] in {'variant', 'exercise', 'exam_bank', 'page', 'source', 'attempt', 'block'}
                        and ref != _answer_ref(episode) for ref in claim['lineage_refs']),
                    'EPISODE_REF_INVALID', 'A variant needs actual problem lineage beyond the original answer.')
    elif fact_type == 'reliability':
        require(claim.get('completeness', 'unknown') in ('complete', 'partial', 'unknown')
                and claim.get('criterion_frozen_before_answer', 'unknown') in ('yes', 'no', 'unknown')
                and claim.get('interference', 'unknown') in ('clean', 'affected', 'unknown'),
                'EPISODE_REF_INVALID', 'Use explicit reliability states.')
        if any(claim.get(key_, 'unknown') != 'unknown' for key_ in ('completeness', 'criterion_frozen_before_answer', 'interference')):
            _assert_refs(state, claim.get('evidence_refs'), course_id=cid)
        if claim.get('criterion_frozen_before_answer') == 'yes':
            require(basis['answer'].get('criterion_frozen_before_answer') is True or basis['parent'].get('criterion_frozen_before_answer') is True,
                    'EPISODE_CLAIM_CONFLICT', 'Only a retained pre-answer criterion can establish prior freezing.')
    elif fact_type == 'knowledge_link':
        require(_string(claim.get('knowledge_key')) and _string(claim.get('scope')) and _string(claim.get('relation')),
                'EPISODE_REF_INVALID', 'Name a knowledge point and its actual relation to this answer.')
        _assert_refs(state, claim.get('source_refs'), course_id=cid)
    elif fact_type == 'evidence_disposition':
        require(claim.get('status') == 'withdrawn', 'EPISODE_REF_INVALID', 'Withdraw only the named evidence use.')
        resolved = resolve_ref(state, claim.get('judgment_ref'), usage='judgment', episode=episode, course_id=cid)
        require(resolved['status'] == 'resolved', 'EPISODE_REF_MISMATCH', 'Evidence withdrawal must identify this answer’s judgment.')
    for name in ('issues', 'repair_refs', 'evidence_refs'):
        if result.get(name):
            strong = []
            for ref in result[name]:
                weak = isinstance(ref, str) or isinstance(ref, dict) and (ref.get('kind') in GOVERNANCE_KINDS or 'anchor_kind' in ref)
                if weak:
                    require(name in {'issues', 'repair_refs'}, 'EPISODE_REF_INVALID', 'Governance and open anchors annotate reliability; they are not scored evidence.')
                    if isinstance(ref, dict) and 'anchor_kind' in ref:
                        scope_anchor(ref)
                else:
                    strong.append(ref)
            if strong:
                _assert_refs(state, strong, course_id=cid)
    return result


def validate_inline(state, episode, basis, claims):
    require(isinstance(claims, dict) and set(claims) <= {'process', 'understanding', 'exposure', 'reliability', 'help_coverage'},
            'EPISODE_REF_INVALID', 'Use structured evaluation evidence fields.')
    results = {}
    for fact_type, claim in claims.items():
        if fact_type == 'understanding':
            require(isinstance(claim, dict) and set(claim) <= set(ABILITIES), 'EPISODE_REF_INVALID', 'Name an actual explanation ability.')
            results[fact_type] = {}
            for ability, item in claim.items():
                checked = check_claim(state, episode, basis, fact_type, {**item, 'ability': ability})
                checked.pop('ability')
                results[fact_type][ability] = checked
        else:
            results[fact_type] = check_claim(state, episode, basis, fact_type, claim)
    return results


def verify_vector_consistency(vector):
    if vector['process']['mode'] == 'autonomous' and vector['exposure']['kind'] == 'first':
        require(vector['exposure']['prior_answer_contact'] != 'seen', 'EPISODE_CLAIM_CONFLICT',
                'A first autonomous answer cannot also follow actual answer exposure.')


def _fact_slot(fact_type, claim):
    field = {'help_event': 'id', 'understanding': 'ability', 'knowledge_link': 'knowledge_key'}.get(fact_type)
    if fact_type == 'evidence_disposition':
        return digest(claim['judgment_ref'])
    return claim[field] if field else fact_type


def declare(state, request, p):
    require_rules5()
    fields(p, 'target', 'declaration_id', 'fact_type', 'operation', 'reason', 'source_refs')
    target, fact_type, operation = canonical_episode(p['target']), p['fact_type'], p['operation']
    require(fact_type in FACTS and operation in ('declare', 'correct', 'withdraw') and _string(p['declaration_id']) and _string(p['reason']),
            'EPISODE_REF_INVALID', 'Use an identified evidence declaration with an actual reason.')
    basis = answer_basis(state, target)
    require(basis is not None, 'EPISODE_REF_MISMATCH', 'Declaration target must be an actual original answer.')
    kind, identity, _ = episode_key(target)
    require(request.get('expected', {}).get(key(kind, identity)) == version(state, kind, identity),
            'STALE_OBJECT', 'Read the current answer owner before appending a declaration.')
    _data(state, 'course', basis['course_id'])
    actor = request.get('actor', {})
    if actor.get('role') == 'student':
        require_student(request)
        require(fact_type not in {'knowledge_link', 'evidence_disposition', 'reliability', 'understanding'},
                'TEACHER_REQUIRED', 'An attributed teacher judgment is required.')
    else:
        require(actor.get('role') in {'teacher', 'system'} and _string(actor.get('source')) and _string(actor.get('text')),
                'TEACHER_REQUIRED', 'An attributed teacher judgment is required.')
    _assert_refs(state, p['source_refs'], course_id=basis['course_id'])
    parent = basis['parent']
    rows = parent.setdefault('episode_declarations', [])
    active = active_declarations(parent, target)
    require(not any(row['declaration_id'] == p['declaration_id'] for row in rows),
            'EPISODE_DECLARATION_TARGET', 'Declaration identities cannot be reused.')
    old = _member(active, 'declaration_id', p.get('supersedes'))
    if operation == 'withdraw':
        require(old is not None and old['fact_type'] == fact_type and 'claim' not in p,
                'EPISODE_DECLARATION_TARGET', 'Withdraw only the current declaration of this fact.')
        claim, slot = None, old['slot']
    else:
        claim = check_claim(state, target, basis, fact_type, p.get('claim'))
        slot = _fact_slot(fact_type, claim)
        if operation == 'correct':
            require(old is not None and old['fact_type'] == fact_type and old['slot'] == slot,
                    'EPISODE_DECLARATION_TARGET', 'Correct only the current declaration of the same fact.')
        else:
            require('supersedes' not in p and not any(row['fact_type'] == fact_type and row['slot'] == slot for row in active),
                    'EPISODE_DECLARATION_TARGET', 'Use correction for a fact that already has a current declaration.')
    rows.append({'target': deepcopy(target), 'declaration_id': p['declaration_id'], 'fact_type': fact_type,
                 'operation': operation, 'slot': slot, 'claim': claim, 'supersedes': p.get('supersedes'),
                 'actor': deepcopy(actor), 'reason': p['reason'], 'source_refs': deepcopy(p['source_refs']),
                 'recorded_ref': request.get('request_id')})
    judgments = _judgments(state, target, basis)
    for ref, rating, assessment, effective in judgments:
        if effective:
            vector = _vector(state, target, basis, ref, rating, assessment)
            if fact_type == 'process' or fact_type == 'exposure':
                verify_vector_consistency(vector)
    return [put(kind, identity, parent)]


def activity_records(state, activity_id):
    """Yield full records in display order, independent of submission chronology."""
    for kind, field, item_key in (('attempt', 'answers', 'problem_id'), ('block', 'responses', 'response_id')):
        for identity, parent in sorted(_rows(state, kind)):
            if parent.get('activity_id') != activity_id:
                continue
            for original in parent.get(field, []):
                if not _string(original.get(item_key)):
                    continue
                episode = {'kind': kind, 'id': identity, item_key: original[item_key]}
                yield read_episode(state, episode)


def activity_evidence(state, activity_id):
    summaries = []
    for evidence in activity_records(state, activity_id):
        vector = evidence['effective_vector']
        assessment = evidence['assessment'] or {}
        summaries.append({'episode': evidence['episode'], 'judgment_ref': assessment.get('judgment_ref'),
                          'verdict': vector['result']['verdict'] if vector else None,
                          'independent': evidence['independent'],
                          'help_coverage': vector['help']['coverage'] if vector else 'unknown',
                          'exposure_kind': vector['exposure']['kind'] if vector else 'unknown',
                          'eligibility': 'assessed' if assessment.get('effective') else 'unknown',
                          'pending': evidence['pending']})
    return tuple(summaries)


def evidence_hint(state, *, episode=None, plan_id=None):
    if plan_id is not None:
        plan = _data(state, 'retest_plan', plan_id) or {}
        execution = plan.get('execution') or {}
        opened = [row for row in execution.get('exceptions', []) if row.get('status') == 'open']
        return {'gate': 'G.retest_credit' if opened else 'G.retest_entry', 'clauses': ['CL-RETEST-02' if opened else 'CL-RETEST-01'],
                'skill': 'builtin/retest', 'step': 'retest' if opened else 'plan',
                'reason': 'credit_exception_open' if opened else 'execution_state',
                'refs': [{'kind': 'retest_plan', 'id': plan_id}], 'missing': [row['id'] for row in opened]}
    record = read_episode(state, episode)
    return {'gate': 'G.block_confirmation' if isinstance(episode, dict) and episode.get('kind') == 'block' else 'G.exercise_evidence',
            'clauses': ['CL-SAVE-02'], 'skill': 'builtin/feedback-save', 'step': 'judge',
            'reason': record['pending'][0] if record['pending'] else 'assessment_recorded',
            'refs': record['evidence_refs'], 'missing': record['pending']}


_REF_FIELDS = frozenset({'judgment_ref', 'criterion_ref', 'rationale_ref', 'source_ref', 'credit_ref',
                         'presentation_ref', 'end_ref', 'time_ref', 'scope_refs', 'source_refs',
                         'relation_refs', 'evidence_refs', 'lineage_refs', 'repair_refs', 'issues', 'refs'})


def _reference_fields(value, path):
    if isinstance(value, dict):
        for name, item in value.items():
            child = f'{path}.{name}'
            if name in _REF_FIELDS and item is not None:
                if isinstance(item, list):
                    for index, ref in enumerate(item):
                        yield f'{child}[{index}]', name, ref
                else:
                    yield child, name, item
            elif isinstance(item, (dict, list)):
                yield from _reference_fields(item, child)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _reference_fields(item, f'{path}[{index}]')


def stored_episode_reference_findings(state) -> tuple[StoredFinding, ...]:
    """Read only newly structured stored evidence using the write-side resolver."""
    findings = []

    def fail(kind, ident, path, reason, ref=None, *, retest=False, review=False):
        code = ('domain.episode_reference_unverifiable' if review else 'retest.execution_reference_invalid'
                if retest else 'domain.episode_reference_invalid')
        findings.append({'code': code, 'status': 'REVIEW' if review else 'FAIL',
                         'message': ('Stored historical source needs its retained event reviewed.' if review else
                                     'Stored learning evidence has an invalid reference or lineage.'),
                         'object': f'{kind}/{ident}',
                         'details': {'owner': {'kind': kind, 'id': ident}, 'path': path, 'reason': reason,
                                     **({'ref': deepcopy(ref)} if ref is not None else {})}})

    def check(kind, ident, value, path, episode=None, cid=None, *, retest=False):
        if episode is not None:
            basis = answer_basis(state, episode)
            if basis is None and isinstance(episode, dict) and 'anchor_kind' in episode and not retest:
                return  # An unresolved open locator is not a claim of verified learning.
            if basis is None:
                fail(kind, ident, path + '.episode', 'missing_target', episode, retest=retest)
            elif cid is not None and basis['course_id'] != cid:
                fail(kind, ident, path + '.episode', 'ownership_mismatch', episode, retest=retest)
        for field, name, ref in _reference_fields(value, path):
            if isinstance(ref, dict) and (ref.get('kind') in GOVERNANCE_KINDS or 'anchor_kind' in ref):
                continue
            usage = 'judgment' if name in {'judgment_ref', 'rationale_ref'} and episode else 'evidence'
            result = resolve_ref(state, ref, episode=episode, usage=usage, course_id=cid)
            if result['status'] != 'resolved':
                fail(kind, ident, field, result['reason'], ref, retest=retest, review=result['status'] == 'unverifiable')

    def check_vector(kind, ident, vector, path, episode, cid):
        if (not isinstance(vector, dict) or vector.get('schema_version') != 1 or vector.get('episode') != episode
                or not all(isinstance(vector.get(k), dict) for k in ('assessment', 'result', 'help', 'process', 'understanding', 'exposure', 'reliability'))):
            fail(kind, ident, path, 'invalid_shape')
            return
        check(kind, ident, vector, path, episode, cid)
        basis = answer_basis(state, episode)
        if basis is not None:
            for ability, detail in vector['understanding'].items():
                if not isinstance(detail, dict):
                    fail(kind, ident, path + '.understanding.' + ability, 'invalid_shape')
                    continue
                try:
                    check_claim(state, episode, basis, 'understanding', {**detail, 'ability': ability})
                except (DomainError, TypeError, KeyError, AttributeError):
                    fail(kind, ident, path + '.understanding.' + ability, 'ownership_mismatch')

    for kind in ('attempt', 'block'):
        for identity, parent in _rows(state, kind):
            cid = _course(state, kind, parent)
            answer_field, selector = ('answers', 'problem_id') if kind == 'attempt' else ('responses', 'response_id')
            for i, answer in enumerate(parent.get(answer_field, [])):
                if not isinstance(answer, dict):
                    continue
                target = {'kind': kind, 'id': identity, selector: answer.get(selector)}
                for field in ('episode_evidence', 'observed_exposure', 'occurred'):
                    if field in answer:
                        check(kind, identity, answer[field], f'{answer_field}[{i}].{field}', target, cid)
                if 'relates_to' in answer and not answer_basis(state, (answer.get('relates_to') or {}).get('episode')):
                    fail(kind, identity, f'{answer_field}[{i}].relates_to', 'missing_target')
            previous = {}
            replaced = set()
            for i, row in enumerate(parent.get('episode_declarations', [])):
                path = f'episode_declarations[{i}]'
                if not isinstance(row, dict) or not _string(row.get('declaration_id')) or not episode_key(row.get('target')):
                    fail(kind, identity, path, 'invalid_shape')
                    continue
                target = row['target']
                if target['kind'] != kind or target['id'] != identity:
                    fail(kind, identity, path + '.target', 'ownership_mismatch', target)
                predecessor = row.get('supersedes')
                if predecessor:
                    old = previous.get(predecessor)
                    if old is None or predecessor in replaced or any(old.get(k) != row.get(k) for k in ('target', 'fact_type', 'slot')):
                        fail(kind, identity, path + '.supersedes', 'lineage_fork')
                    replaced.add(predecessor)
                if row['declaration_id'] in previous:
                    fail(kind, identity, path + '.declaration_id', 'lineage_fork')
                previous[row['declaration_id']] = row
                check(kind, identity, row, path, target, cid)
                if row.get('fact_type') == 'understanding' and row.get('operation') != 'withdraw':
                    basis = answer_basis(state, target)
                    if basis is not None:
                        try:
                            check_claim(state, target, basis, 'understanding', row.get('claim'))
                        except (DomainError, TypeError, KeyError, AttributeError):
                            fail(kind, identity, path + '.claim', 'ownership_mismatch')
            if kind == 'block':
                for i, row in enumerate(parent.get('judgments', [])):
                    if isinstance(row, dict) and 'vector' in row:
                        target = {'kind': 'block', 'id': identity, 'response_id': row.get('response_id')}
                        check_vector(kind, identity, row['vector'], f'judgments[{i}].vector', target, cid)
    for kind in sorted(DOMAIN_EPISODES):
        for identity, parent in _rows(state, kind):
            assessment = parent.get('assessment') or {}
            if 'vector' in assessment:
                check_vector(kind, identity, assessment['vector'], 'assessment.vector', {'kind': kind, 'id': identity}, _course(state, kind, parent))
            for i, declaration in enumerate(parent.get('episode_declarations', [])):
                check(kind, identity, declaration, f'episode_declarations[{i}]', {'kind': kind, 'id': identity}, _course(state, kind, parent))
    for identity, parent in _rows(state, 'review'):
        for i, row in enumerate(parent.get('ratings', [])):
            if isinstance(row, dict) and 'vector' in row:
                target = {'kind': 'attempt', 'id': parent.get('attempt_id'), 'problem_id': row.get('problem_id')}
                check_vector('review', identity, row['vector'], f'ratings[{i}].vector', target, _course(state, 'review', parent))
    def check_execution_row(identity, parent, row, path):
        episode = row.get('episode')
        scored = row.get('score_episode')
        if scored and scored != episode and parent.get('group_id'):
            first = answer_basis(state, episode)
            if first and first['parent'].get('submission', {}).get('first_episode'):
                basis = answer_basis(state, scored)
                link = basis['parent'].get('submission', {}) if basis else {}
                if (link.get('first_episode') != episode or not link.get('continues_first_attempt')
                        or link.get('plan_id') != identity or link.get('slot_index') != row.get('slot_index')
                        or basis['criterion_id'] != first['criterion_id']):
                    fail('retest_plan', identity, path + '.score_episode', 'ownership_mismatch', scored, retest=True)
                else:
                    episode = scored
            elif first and any(isinstance(issue, dict) and issue.get('episode') == episode
                               and issue.get('score_episode') == scored and issue.get('slot_index') == row.get('slot_index')
                               and issue.get('session_id') in parent.get('session_ids', []) and issue.get('session_id') != first['session_id']
                               for issue in parent['execution'].get('exceptions', [])):
                # A resumed exception can refer to a rules10 original without first_episode.
                # Verify the stored links before checking the review against the scored draft.
                from .retests import daily_score_matches
                if daily_score_matches(state, identity, parent, row.get('slot_index'), episode, scored):
                    episode = scored
                else:
                    fail('retest_plan', identity, path + '.score_episode', 'ownership_mismatch', scored, retest=True)
        check('retest_plan', identity, row, path, episode, parent.get('course_id'), retest=True)

    for identity, parent in _rows(state, 'retest_plan'):
        execution = parent.get('execution')
        if execution:
            if not isinstance(execution, dict):
                fail('retest_plan', identity, 'execution', 'invalid_shape', retest=True)
                continue
            check('retest_plan', identity, execution.get('started', {}), 'execution.started', cid=parent.get('course_id'), retest=True)
            check('retest_plan', identity, execution.get('ended'), 'execution.ended', cid=parent.get('course_id'), retest=True)
            check('retest_plan', identity, {'scope_refs': execution.get('scope_refs', [])}, 'execution', cid=parent.get('course_id'), retest=True)
            slots = set()
            for i, row in enumerate(execution.get('items', [])):
                if not isinstance(row, dict) or episode_key(row.get('episode')) is None:
                    fail('retest_plan', identity, f'execution.items[{i}]', 'invalid_shape', retest=True)
                    continue
                slot = row.get('slot_index')
                if type(slot) is not int or not 0 <= slot < len(parent.get('slots', [])) or slot in slots:
                    fail('retest_plan', identity, f'execution.items[{i}].slot_index', 'invalid_shape', retest=True)
                else:
                    slots.add(slot)
                check_execution_row(identity, parent, row, f'execution.items[{i}]')
            for i, row in enumerate(execution.get('exceptions', [])):
                if not isinstance(row, dict):
                    fail('retest_plan', identity, f'execution.exceptions[{i}]', 'invalid_shape', retest=True)
                else:
                    check_execution_row(identity, parent, row, f'execution.exceptions[{i}]')
        for i, row in enumerate(parent.get('results', [])):
            if 'episode' in row or 'credit_ref' in row:
                check('retest_plan', identity, row, f'results[{i}]', row.get('episode'), parent.get('course_id'), retest=True)
    for identity, parent in _rows(state, 'mistake'):
        seen = set()
        for i, row in enumerate(parent.get('retests', [])):
            if 'episode' in row:
                canonical = episode_key(row['episode'])
                if canonical in seen:
                    fail('mistake', identity, f'retests[{i}].episode', 'duplicate_credit', retest=True)
                seen.add(canonical)
                check('mistake', identity, row, f'retests[{i}]', row['episode'], parent.get('course_id'), retest=True)
    for kind in ('pattern', 'method_use', 'method_feedback'):
        for identity, parent in _rows(state, kind):
            for i, row in enumerate(parent.get('observations', [])):
                if isinstance(row, dict) and 'episode' in row:
                    check(kind, identity, row, f'observations[{i}]', row['episode'], parent.get('course_id'))
            for i, episode in enumerate(parent.get('episode_refs', [])):
                check(kind, identity, {}, f'episode_refs[{i}]', episode, parent.get('course_id'))
    return tuple(sorted(findings, key=lambda row: (row['object'], row['details']['path'], row['details']['reason'])))
