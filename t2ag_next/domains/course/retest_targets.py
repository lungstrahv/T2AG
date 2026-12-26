"""Frozen mistake-specific retest evidence, separate from whole-problem grades."""

from copy import deepcopy

from t2ag_next.core.model import get, require, require_student, version
from . import episode_evidence as evidence, retests
from .shared import _read, _text, _timestamp, digest


def freeze(state, request, exercise, criterion, *, daily=False):
    """Bind each goal to one actual, still unanswered variant in this plan."""
    targets = criterion.get('retest_targets')
    require(evidence.rules11() and criterion.get('target_kind') == 'exercise'
            and isinstance(targets, dict) and targets and targets.keys() <= set(criterion['problem_ids']),
            'OBJECTIVES_INVALID', 'Bind retest targets to exercise problems under rules11.')
    used = set()
    for pid, rid in exercise.get('retest_criteria', {}).items():
        previous = target(get(state, 'criterion', rid), pid)
        used.add((previous['plan_id'], previous['slot_index']))
    for pid, goal in targets.items():
        require(isinstance(goal, dict) and set(goal) == {
                    'plan_id', 'slot_index', 'mistake_id', 'step', 'condition', 'independence_required'}
                and goal['independence_required'] is True,
                'OBJECTIVES_INVALID', 'Freeze a step and its independent success condition for this cause.')
        for name in ('plan_id', 'mistake_id', 'step', 'condition'):
            _text(goal[name], name)
        plan_id, index, mid = goal['plan_id'], goal['slot_index'], goal['mistake_id']
        aid = criterion['target_id']
        plan = _read(state, request, 'retest_plan', plan_id)
        slot = retests._slot_index(plan, index)
        execution = plan.get('execution') or {}
        sid = execution.get('current_session_id') or plan.get('claimed_session_id') or plan.get('session_id')
        session = _read(state, request, 'session', sid)
        require(pid not in exercise.get('retest_criteria', {}), 'CRITERION_TOO_LATE',
                'Retain the original pre-answer retest criterion.')
        require(plan.get('status') == 'pending' and bool(plan.get('group_id')) == daily
                and session['activity_id'] == aid and session['course_id'] == plan['course_id']
                and index in retests._plan_pending_slot_indices(plan) and slot.get('mistake_id') == mid
                and (plan_id, index) not in used and not slot.get('binding')
                and not any(item['slot_index'] == index for item in execution.get('items', []))
                and (not daily or (plan_id, index) == (criterion['plan_id'], criterion['slot_index'])),
                'RETEST_BINDING', 'Use one pending slot of this plan and the original cause.')
        used.add((plan_id, index))
        require(pid not in exercise.get('presentations', {}) and pid not in exercise.get('prepared_retests', {})
                and not any(
                    any(a['problem_id'] == pid for a in get(state, 'attempt', identity)['answers'])
                    for identity in exercise['attempt_ids'])
                and not any(f.get('problem_id') == pid for message in exercise.get('received', {}).values()
                            for f in message['fragments']),
                'CRITERION_TOO_LATE', 'Keep the original pre-answer retest criterion.')
        problem = exercise['problems'][pid]
        vid = problem.get('variant_id')
        require(vid, 'RETEST_VARIANT', 'A retest target requires its own controlled variant.')
        variant = _read(state, request, 'variant', vid)
        require(variant['mistake_id'] == mid and variant['activity_id'] == aid
                and variant['problem_id'] == pid and variant['body'] == problem['text'],
                'RETEST_VARIANT', 'Freeze the actual variant of this mistake.')
        mistake = _read(state, request, 'mistake', mid)
        cause = retests.mistake_basis(state, mistake)
        require(mistake['course_id'] == plan['course_id'] and cause['active'],
                'RETEST_CAUSE_CHANGED', 'Use a current original mistake from this course.')
        source = cause['valid'][0] if cause['valid'] else mistake
        goal.update(variant_id=vid, body_sha256=digest(problem['text']), root_cause=source.get('root_cause'),
                    mistake_version=version(state, 'mistake', mid), variant_version=version(state, 'variant', vid),
                    source_episode=source.get('episode'), cause_review=source.get('judgment_ref'))
        if not daily:
            goal['authorized_review_sheet_versions'] = retests.authorized_review_sheets(state, aid, mid, vid)
            exercise.setdefault('retest_criteria', {})[pid] = request['payload']['criterion_id']
    criterion['retest_rule'] = 11


def target(criterion, pid):
    if evidence.rules11() and criterion.get('retest_rule') == 11:
        return criterion['retest_targets'].get(pid)


def bind(state, request, p, exercise, rid, link, answer, binding, old):
    """Keep the actual message separately from the accumulated proof."""
    pid = answer['problem_id']
    goal = target(get(state, 'criterion', rid), pid)
    previous = (old['parent'].get('submission') or {}) if old else {}
    if not (goal or binding or previous.get('first_episode') or
            p.get('retest_plan_id') and ('presentation_ref' in p or 'presented_at' in p)):
        return
    require(not {'criterion_id', 'session_id', 'student', 'original_text'} & answer.keys(),
            'EPISODE_REF_INVALID', 'Use the displayed criterion and attributed answer.')
    episode = {'kind': 'attempt', 'id': p['attempt_id'], 'problem_id': pid}
    plan_id = (binding or goal or previous).get('plan_id', p.get('retest_plan_id'))
    plan = _read(state, request, 'retest_plan', plan_id)
    require(p.get('retest_plan_id', plan_id) == plan_id and bool(binding) == bool(plan.get('group_id')),
            'RETEST_BINDING', 'Use the original plan and preparation path.')
    if binding or goal:
        index = (binding or goal)['slot_index']
        require(not goal or (goal['plan_id'], goal['slot_index']) == (plan_id, index),
                'RETEST_BINDING', 'Follow the plan and slot of the frozen target.')
    else:
        matches = [i for i in retests._execution_slots(plan) if
                   retests._matches_slot(state, plan, plan['slots'][i], episode, {'activity_id': p['activity_id']})]
        require(len(matches) == 1, 'RETEST_EXECUTION_SLOT', 'Identify the one displayed opening problem.')
        index = matches[0]
    first = previous.get('first_episode')
    if old:
        if binding and not first:
            # A rules10 daily item already identifies the first answer.
            # Its previous supplements need not have separately retained text.
            first = next((item['episode'] for item in plan['execution']['items'] if item['slot_index'] == index), None)
        require(first and previous.get('plan_id') == plan_id
                and previous.get('slot_index') == index and old['criterion_id'] == rid,
                'RETEST_BINDING', 'Follow the same displayed problem and rubric.')
    else:
        first = episode
        require(not any(any(a['problem_id'] == pid for a in get(state, 'attempt', aid)['answers'])
                        for aid in exercise['attempt_ids']), 'RETEST_SLOT_OCCUPIED',
                'Reference the actual earlier draft or use a separate follow-up.')
    display = binding or previous or p
    ref, shown = display.get('presentation_ref'), display.get('presented_at')
    require(p.get('presentation_ref', ref) == ref and p.get('presented_at', shown) == shown,
            'RETEST_BINDING', 'Keep the original presentation.')
    if ref is not None:
        _text(ref, 'presentation_ref')
    when = _timestamp(p['submitted_at']) if p.get('submitted_at') else None
    occurred = answer.get('occurred') or p.get('answer_occurred')
    if occurred:
        at = evidence.occurrence(occurred)
        require(when is None or evidence._instant(at['at']) == when,
                'SUBMISSION_TIME', 'Use a single actual occurrence for this answer.')
    if shown is not None:
        require(when and _timestamp(shown) <= when, 'SUBMISSION_TIME', 'Keep presentation before submission.')
    if old and when:
        prior_time = evidence._instant(old['occurred'].get('at'))
        require(not prior_time or when >= prior_time, 'SUBMISSION_TIME', 'Keep the actual order of amendments.')
    # split_message has already extracted the actual spans. A teacher can
    # attribute them but cannot supply new text or replace an attachment
    # with a transcript. Keep older, unmatched assertions unverified.
    words = answer.get('text')
    if words and not p.get('message_id'):
        if goal:
            require_student(request, exact_text=words)
        elif request['actor']['text'] != words:
            words = None
    continued = link['relation'] in ('supplement', 'replace') and (
        link.get('prior_episode') == first or previous.get('continues_first_attempt') is True)
    link.update(first_episode=deepcopy(first), continues_first_attempt=continued, original_text=words,
                plan_id=plan_id, slot_index=index, criterion_version=version(state, 'criterion', rid),
                presentation_ref=ref, presented_at=shown)


def attempt_chain(state, episode):
    """Yield latest to first, including replaced work and its prior help."""
    seen = set()
    while evidence.episode_key(episode) and episode['kind'] == 'attempt' and episode['id'] not in seen:
        basis = evidence.answer_basis(state, episode)
        if not basis:
            break
        seen.add(episode['id'])
        yield episode, basis
        link = basis['parent'].get('submission') or {}
        episode = link.get('prior_episode')


def frozen_before_answer(state, exercise, pid, rid, link):
    """A replacement cannot undo earlier receipt. Old receipts lack this proof."""
    def submissions():
        yield link
        for _, part in attempt_chain(state, link.get('prior_episode')):
            yield part['parent']['submission']

    confirmed = True
    for item in submissions():
        if not item.get('message_id'):
            continue  # Direct submission already requires a frozen criterion.
        receipt = exercise.get('received', {}).get(item['message_id'], {})
        frozen = receipt.get('frozen_criteria')
        if frozen is None:
            confirmed = None
        elif frozen.get(pid) != rid:
            return False
    return confirmed


def _hint_leaf(parent, event):
    """Follow only the declaration created by this particular hint.record."""
    leaf = None
    for row in parent.get('episode_declarations', []):
        if row['target'] != event['episode'] or row['fact_type'] != 'help_event':
            continue
        if leaf is None:
            if (row['operation'] == 'declare' and row['recorded_ref'] == event['recorded_ref']
                    and row['declaration_id'] == row['claim']['id'] == event['id']):
                leaf = row
        elif row.get('supersedes') == leaf['declaration_id']:
            leaf = row
    return leaf


def help_events(state, episode):
    """Current same-problem hints plus declarations specific to this draft chain."""
    chain = {evidence.episode_key(step): (step, part) for step, part in attempt_chain(state, episode)}
    if not chain:
        return []
    _, basis = chain[evidence.episode_key(episode)]
    exercise = get(state, 'exercise', basis['activity_id'])
    events = [{**row['claim'], 'episode': step}
              for step, part in chain.values()
              for row in evidence.active_declarations(part['parent'], step) if row['fact_type'] == 'help_event']
    for event in exercise['assistance']:
        if event['problem_id'] != episode['problem_id']:
            continue
        owner = event.get('episode')
        if not owner:
            events.append(event)
            continue
        # A later correction may own a hint visible on the earlier answer.
        # Consult the actual owner without importing its other declarations.
        owner_key = evidence.episode_key(owner)
        part = chain[owner_key][1] if owner_key in chain else evidence.answer_basis(state, owner)
        if (not part or owner.get('problem_id') != episode['problem_id']
                or part['activity_id'] != basis['activity_id'] or part['criterion_id'] != basis['criterion_id']):
            continue
        leaf = _hint_leaf(part['parent'], event)
        if leaf is None:
            events.append(event)
        elif owner_key not in chain and leaf['operation'] != 'withdraw':
            events.append({**leaf['claim'], 'episode': owner})
    for identity, contact in evidence._method_contacts(state, episode, basis).items():
        if contact['delivered_scope'] != 'none' or contact.get('prior_hint') or contact.get('selected_by') in ('teacher', 'joint'):
            events.append({'id': 'method:' + identity, 'level': contact['delivered_scope'],
                           'occurred': {'quality': 'observed', 'at': contact['delivered_at']}, **contact})
    return sorted(events, key=lambda event: (evidence._instant((event.get('occurred') or {}).get('at')) is None,
                                             evidence._instant((event.get('occurred') or {}).get('at'))))


def validate_result(state, episode, basis, rating):
    """A teacher supplies the mathematics and relevance, not the ordering or independence."""
    if 'retest_result' not in rating:
        return
    result = rating['retest_result']
    pid = episode['problem_id']
    require(target(get(state, 'criterion', basis['criterion_id']), pid) and isinstance(result, dict)
            and set(result) == {'verdict', 'completed_by', 'answer_refs', 'help', 'rationale', 'new_gaps'}
            and result['verdict'] in ('correct', 'partial', 'incorrect', 'uncertain')
            and result['completed_by'] in ('student', 'teacher', 'joint', 'unknown')
            and evidence._string(result['rationale']) and isinstance(result['answer_refs'], list)
            and isinstance(result['new_gaps'], list) and all(evidence._string(gap) for gap in result['new_gaps']),
            'OBJECTIVE_RESULTS', 'Assess the frozen retest step, its contributor and any separate new gaps.')
    proof = dict(evidence.submission_chain(state, episode, basis['parent']))
    for row in result['answer_refs']:
        require(isinstance(row, dict) and set(row) == {'episode', 'excerpt'} and evidence._string(row['excerpt'])
                and evidence.episode_key(row['episode']) and row['episode'].get('kind') == 'attempt'
                and row['episode']['problem_id'] == pid and row['episode']['id'] in proof,
                'EPISODE_REF_MISMATCH', 'Reference only retained contributions to this final draft.')
        source = proof[row['episode']['id']]
        original = source.get('submission', {}).get('original_text')
        require(source['criterion_id'] == basis['criterion_id'] and source.get('student', {}).get('role') == 'student'
                and original == source['student'].get('text') and row['excerpt'] in (original or ''),
                'EPISODE_REF_MISMATCH', 'Cite the actual student words on this exact submission.')
    events = help_events(state, episode)
    ids = {row.get('id') for row in events}
    require(isinstance(result['help'], list) and all(isinstance(row, dict) and set(row) == {'id', 'impact'}
                and evidence._string(row['id']) and row['id'] in ids
                and row['impact'] in ('key', 'prompt', 'unrelated', 'unknown') for row in result['help'])
            and len({row['id'] for row in result['help']}) == len(result['help']),
            'EPISODE_REF_MISMATCH', 'Explain the impact of actual help on this problem.')


def _facts(episode, basis, rating):
    facts = {**basis['answer'].get('episode_evidence', {}), **rating.get('episode_evidence', {})}
    for row in evidence.active_declarations(basis['parent'], episode):
        if row['fact_type'] in ('process', 'exposure', 'help_coverage', 'reliability'):
            facts[row['fact_type']] = {**facts.get(row['fact_type'], {}), **row['claim']}
    return facts


def relative(event, episode, basis):
    if event.get('episode') and event['episode'] != episode:
        # A verified relation to another draft is not a time relative to this one.
        event = {k: v for k, v in event.items() if k != 'verified_relative_to_answer'}
    return evidence._relative(event, basis)


def assess(state, episode, basis, goal, rating, vector):
    """Recompute against current evidence without altering the retained rating or vector."""
    link = basis['parent'].get('submission', {})
    # A pre-fix stored assessment may have assumed prior freezing at attribution.
    # Keep that original vector intact and check its underlying receipts anew.
    frozen = frozen_before_answer(state, get(state, 'exercise', basis['activity_id']),
                                  episode['problem_id'], basis['criterion_id'], link)
    if frozen is not True and vector['reliability']['criterion_frozen_before_answer'] != 'no':
        vector['reliability']['criterion_frozen_before_answer'] = 'no' if frozen is False else 'unknown'
    result = rating.get('retest_result', {})
    verdict = result.get('verdict', 'uncertain')
    author = result.get('completed_by', 'unknown')
    missing = []
    if verdict == 'uncertain':
        missing.append('target_verdict')
    if author == 'unknown':
        missing.append('target_contributor')
    if not link.get('presentation_ref') or not link.get('presented_at'):
        missing.append('problem_presentation')
    if goal.get('source_episode'):
        source = evidence.effective_judgment(state, goal['source_episode'])
        if (not source['effective'] or goal['cause_review'] not in
                [source['judgment_ref'], *source['equivalent_refs']]):
            missing.append('original_cause')
    refs = result.get('answer_refs', [])
    cited = [ref['episode'] for ref in refs]
    if not cited:
        missing.append('target_answer')
    assisted = author in ('teacher', 'joint')
    events = vector['help']['events']
    impacts = {row['id']: row['impact'] for row in result.get('help', [])}
    # Walk back from the last cited step. A replacement discards the earlier
    # proof, but cannot undo the learner's prior exposure to an answer.
    contributions = []
    for step, part in attempt_chain(state, episode):
        if step in cited:
            contributions.append((step, part))
        facts = _facts(step, part, rating if step == episode else {})
        mode = facts.get('process', {}).get('mode', 'unknown')
        contact = facts.get('exposure', {}).get('prior_answer_contact', 'unknown')
        if mode == 'restatement_after_reading' or contact == 'seen':
            vector['exposure']['prior_answer_contact'] = 'seen'
        if facts.get('reliability', {}).get('interference') == 'affected':
            vector['reliability']['interference'] = 'affected'
        if not contributions:
            continue
        if part['occurred'].get('quality') not in ('observed', 'reported'):
            missing.append('target_time')
        if facts.get('help_coverage', {}).get('coverage') != 'complete':
            missing.append('target_help_coverage')
        if mode == 'restatement_after_reading' or contact == 'seen':
            assisted = True
        if mode == 'unknown' or contact == 'unknown' or (mode == 'guided' and not any(
                relative(event, step, part) in ('before', 'during') for event in events)):
            missing.append('target_process')
    help_rows = []
    for event in events:
        identity = event.get('id')
        impact = impacts.get(identity, 'unknown')
        times = [{'episode': step, 'relative_to_answer': relative(event, step, part)}
                 for step, part in contributions]
        help_rows.append({'id': identity, 'impact': impact, 'timing': times,
                          'level': event['level'], 'occurred': event.get('occurred')})
        if not times or all(t['relative_to_answer'] == 'after' for t in times):
            continue
        if any(t['relative_to_answer'] == 'unknown' for t in times):
            missing.append('target_help_order')
        if impact == 'key':
            assisted = True
        elif (impact == 'unknown' or event['level'] == 'unknown'
              or (impact == 'prompt' and event['level'] in ('solution', 'solution_step'))):
            missing.append('target_help_impact')
    independent = 'unknown' if missing else 'disproved' if assisted else 'verified'
    vector['retest_target'] = {
        **deepcopy(goal), 'first_episode': deepcopy(link.get('first_episode')),
        'verdict': verdict, 'completed_by': author, 'independent': independent,
        'answer_refs': deepcopy(refs), 'help': help_rows, 'missing': list(dict.fromkeys(missing)),
        'rationale': result.get('rationale'), 'new_gaps': deepcopy(result.get('new_gaps', []))}


