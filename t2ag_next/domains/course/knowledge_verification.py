"""Uncached verification evidence for one knowledge point in one snapshot."""

from copy import deepcopy
from itertools import combinations

from t2ag_next.core.digests import digest
from t2ag_next.core.model import get, require

from . import episode_evidence as evidence


def _ordered_unique(values):
    unique = {}
    for value in values:
        unique.setdefault(digest(value), value)
    return list(unique.values())


def _references(episode):
    ref = {'kind': episode['kind'], 'id': episode['id']}
    if episode['kind'] in evidence.DOMAIN_EPISODES:
        return ref
    if episode['kind'] == 'attempt':
        ref['member'] = {'problem_id': episode['problem_id']}
    else:
        ref['member'] = {'response_id': episode['response_id']}
    return ref


def _actual_map(state, episode, basis):
    parent, answer = basis['parent'], basis['answer']
    exercise = get(state, 'exercise', basis['activity_id'], False) if basis.get('activity_id') and episode['kind'] == 'attempt' else None
    problem = (exercise or {}).get('problems', {}).get(episode.get('problem_id'), {})
    explicit = []
    for row in (answer, problem, parent if episode['kind'] == 'block' or episode['kind'] in evidence.DOMAIN_EPISODES else {}):
        explicit.extend(row.get('knowledge_keys', []))
        if row.get('knowledge_key'):
            explicit.append(row['knowledge_key'])
    if explicit:
        return _ordered_unique(explicit)
    checkpoints = set(problem.get('coverage_checkpoint_ids', []))
    if episode['kind'] == 'block':
        checkpoints.update(identity for identity, cp in evidence._rows(state, 'checkpoint')
                           if cp.get('block_id') == episode['id'] and cp.get('status') == 'confirmed')
    mapped = []
    structure = get(state, 'learning_structure', basis['course_id'], False) or {}
    for segment in structure.get('segments', []):
        keys = segment.get('knowledge_keys', [])
        for checkpoint in checkpoints & set(segment.get('checkpoint_ids', [])):
            if explicit_map := segment.get('checkpoint_knowledge', {}).get(checkpoint):
                mapped.extend(explicit_map)
            elif len(keys) == 1:
                mapped.extend(keys)
    if mapped:
        return _ordered_unique(mapped)
    tagged = {}
    ref = _references(episode)
    target = {'kind': episode['kind'], 'id': episode['id']}
    for _, note in evidence._rows(state, 'knowledge_note'):
        if note.get('course_id') != basis['course_id'] or note.get('status') != 'active' or note.get('target') != target:
            continue
        # A block note is block-wide. An attempt note cannot silently label every problem of a mixed submission.
        if episode['kind'] == 'attempt' and len(parent.get('answers', [])) != 1:
            continue
        for tag in note.get('tags', []):
            tagged[tag] = note.get('type') == 'tag'
    for declaration in evidence.active_declarations(parent, episode):
        if declaration['fact_type'] == 'knowledge_link':
            tagged[declaration['claim']['knowledge_key']] = True
    if found := [key for key, active in tagged.items() if active]:
        return found
    return [{'activity_id': basis['activity_id'], **ref}]


def _candidates(state, course_id, anchor):
    for kind, field, selector in (('attempt', 'answers', 'problem_id'), ('block', 'responses', 'response_id')):
        for identity, parent in sorted(evidence._rows(state, kind)):
            if evidence._course(state, kind, parent) != course_id:
                continue
            for row in parent.get(field, []):
                episode = {'kind': kind, 'id': identity, selector: row.get(selector)}
                basis = evidence.answer_basis(state, episode)
                if basis is None or anchor not in _actual_map(state, episode, basis):
                    continue
                yield evidence.read_episode(state, episode), basis

    for kind in sorted(evidence.DOMAIN_EPISODES):
        for identity, parent in sorted(evidence._rows(state, kind)):
            if not parent.get('assessment') or evidence._course(state, kind, parent) != course_id:
                continue
            episode = {'kind': kind, 'id': identity}
            basis = evidence.answer_basis(state, episode)
            if basis and anchor in _actual_map(state, episode, basis):
                yield evidence.read_episode(state, episode), basis


def _dimension():
    return {'status': 'unknown', 'counts': {}, 'evidence_refs': [], 'counterevidence_refs': [],
            'time_range': None, 'pending': [], 'observations': []}


def _time(basis):
    when = basis['occurred']
    return evidence._instant(when.get('at')) if when.get('quality') in {'observed', 'reported'} else None


def _append(dimension, label, observation, refs, when=None, *, negative=False):
    dimension['counts'][label] = dimension['counts'].get(label, 0) + 1
    dimension['observations'].append(observation)
    dimension['counterevidence_refs' if negative else 'evidence_refs'].extend(refs)
    if when is not None:
        value = when.isoformat()
        times = dimension['time_range'] or [value, value]
        dimension['time_range'] = [min((*times, value), key=evidence._instant), max((*times, value), key=evidence._instant)]


def _matches(row, criteria):
    return (('verdict' not in criteria or row['verdict'] == criteria['verdict'])
            and ('independent' not in criteria or row['independent'] == ('verified' if criteria['independent'] else 'disproved'))
            and ('exposure_kinds' not in criteria or row['exposure'] in criteria['exposure_kinds'])
            and all(row['understanding'][ability]['status'] == 'verified' for ability in criteria.get('understanding', ())))


def _goal(goal, active):
    if goal is None:
        return None
    require(isinstance(goal, dict) and goal.get('policy_ref') is not None and isinstance(goal.get('criteria'), dict),
            'EPISODE_REF_INVALID', 'An explicit verification goal requires its policy and criteria.')
    criteria = goal['criteria']
    require(bool(criteria) and set(criteria) <= {'min_witnesses', 'verdict', 'independent', 'exposure_kinds', 'understanding', 'pair'}
            and type(criteria.get('min_witnesses', 1)) is int and criteria.get('min_witnesses', 1) > 0,
            'EPISODE_REF_INVALID', 'Use explicit verification criteria and a positive witness count.')
    witness = [row for row in active if _matches(row, criteria)]
    wanted = criteria.get('min_witnesses', 1)
    selected = []
    if 'pair' in criteria:
        pair = criteria['pair']
        require(isinstance(pair, dict) and isinstance(pair.get('earlier'), dict) and isinstance(pair.get('later'), dict)
                and type(pair.get('min_interval_seconds')) is int and pair['min_interval_seconds'] >= 0,
                'EPISODE_REF_INVALID', 'A delayed goal requires two role conditions and a real interval threshold.')
        for first, later in combinations((row for row in active if row['time'] is not None), 2):
            if _matches(first, pair['earlier']) and _matches(later, pair['later']) and _matches(later, criteria) and (
                    later['time'] - first['time']).total_seconds() >= pair['min_interval_seconds']:
                selected.append([first, later])
    else:
        selected = [[row] for row in witness]
    met = len({digest(group[-1]['episode']) for group in selected}) >= wanted
    unresolved = any(row['independent'] == 'unknown' or row['exposure'] == 'unknown' or
                     'pair' in criteria and row['time'] is None for row in active)
    return {'policy_ref': deepcopy(goal['policy_ref']), 'criteria': deepcopy(criteria),
            'status': 'met' if met else 'unknown' if unresolved or not active else 'not_met',
            'witness_refs': [[ref for row in group for ref in row['refs']] for group in selected],
            'counterevidence_refs': _ordered_unique(ref for row in active if row['verdict'] in {'incorrect', 'partial'} for ref in row['refs']),
            'pending': ['joint_witness_missing'] if not met else []}


def knowledge_verification(state, course_id, anchor, goal=None, *, snapshot=None):
    """Return six proof dimensions and optional goal evaluation over one evidence set."""
    if snapshot is None:
        basis = {'basis': 'state_only', 'revision': state['revision'], 'instance_id': None,
                 'head_sha256': None, 'state_sha256': digest(state)}
    else:
        require(isinstance(snapshot, dict) and snapshot.get('revision') == state['revision'] and
                snapshot.get('state_sha256') == digest(state) and snapshot.get('instance_id') and snapshot.get('head_sha256'),
                'EPISODE_REF_MISMATCH', 'Verification must use the same journal read basis as the evidence.')
        basis = deepcopy(snapshot)
    dimensions = {name: _dimension() for name in ('understanding', 'independent_completion', 'transfer', 'retention',
                                                   'stability', 'reliability_coverage')}
    active = []
    for observed, answer in _candidates(state, course_id, anchor):
        episode, refs = observed['episode'], observed['evidence_refs']
        vector = observed['effective_vector']
        when = _time(answer)
        if not vector or not (observed['assessment'] or {}).get('effective'):
            dimensions['reliability_coverage']['pending'].append({'episode': episode, 'reasons': observed['pending']})
            continue
        verdict, exposure = vector['result']['verdict'], vector['exposure']['kind']
        independent = observed['independent']
        row = {'episode': episode, 'verdict': verdict, 'exposure': exposure, 'independent': independent,
               'refs': refs, 'occurred_at': when.isoformat() if when else None}
        active.append({**row, 'time': when, 'understanding': vector['understanding']})
        for ability, detail in vector['understanding'].items():
            if detail['status'] == 'unknown':
                dimensions['understanding']['pending'].append({'episode': episode, 'ability': ability})
            else:
                _append(dimensions['understanding'], f'{ability}/{detail["status"]}',
                        {**row, 'ability': ability, 'status': detail['status']}, refs + detail.get('evidence_refs', []), when,
                        negative=detail['status'] == 'failed')
        _append(dimensions['independent_completion'], f'{independent}/{verdict}/{exposure}', row, refs, when,
                negative=verdict in {'incorrect', 'partial'})
        if exposure in {'near_variant', 'far_transfer'}:
            _append(dimensions['transfer'], f'{exposure}/{independent}/{verdict}',
                    {**row, 'lineage': vector['exposure']['lineage_refs']}, refs + vector['exposure']['lineage_refs'], when,
                    negative=verdict in {'incorrect', 'partial'})
        elif exposure == 'unknown':
            dimensions['transfer']['pending'].append({'episode': episode, 'reason': 'lineage_unknown'})
        _append(dimensions['stability'], verdict, row, refs, when, negative=verdict in {'incorrect', 'partial'})
        reliability = vector['reliability']
        _append(dimensions['reliability_coverage'], reliability['completeness'], {**row, 'reliability': reliability}, refs, when,
                negative=reliability['interference'] == 'affected')
        if observed['pending'] or when is None:
            dimensions['reliability_coverage']['pending'].append({'episode': episode, 'reasons': observed['pending'] +
                                                                  (['time_unknown'] if when is None else [])})
    active.sort(key=lambda row: (row['time'] is None, row['time'].isoformat() if row['time'] else '', digest(row['episode'])))
    timed = sorted((row for row in active if row['time'] is not None), key=lambda row: row['time'])
    for earlier, later in combinations(timed, 2):
        interval = (later['time'] - earlier['time']).total_seconds()
        if interval <= 0:
            continue
        _append(dimensions['retention'], f'{earlier["verdict"]}/{later["verdict"]}',
                {'earlier': earlier['episode'], 'later': later['episode'], 'interval_seconds': interval,
                 'earlier_verdict': earlier['verdict'], 'later_verdict': later['verdict']},
                earlier['refs'] + later['refs'], later['time'], negative=later['verdict'] in {'incorrect', 'partial'})
    if len(timed) != len(active):
        dimensions['retention']['pending'].append({'reason': 'actual_time_missing'})
    for dimension in dimensions.values():
        for key in ('evidence_refs', 'counterevidence_refs'):
            dimension[key] = _ordered_unique(dimension[key])
        if dimension['observations']:
            dimension['status'] = 'mixed' if dimension['counterevidence_refs'] and dimension['evidence_refs'] else 'observed'
    return {'schema_version': 1, 'course_id': course_id, 'anchor': deepcopy(anchor), 'snapshot': basis,
            'dimensions': dimensions, 'goal': _goal(goal, timed + [row for row in active if row['time'] is None])}
