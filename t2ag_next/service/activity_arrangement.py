"""One person's finite window comparison and its read-only, permission-bound entry."""

from copy import deepcopy
from datetime import datetime
from itertools import permutations
from math import isfinite
from time import time

from t2ag_next.core.model import DomainError, key, require
from t2ag_next.domains import originals, reading_sources
from t2ag_next.domains.activity_time import work_time


def _valid(condition):
    require(condition, 'INVALID_REQUEST', 'Use one window and at most three supported steps.')


def _instant(value):
    _valid(isinstance(value, str))
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
        _valid(result.tzinfo is not None and result.utcoffset() is not None)
        return result
    except ValueError:
        _valid(False)


def _number(value):
    return type(value) in (int, float) and isfinite(value)


def _name(value):
    return isinstance(value, str) and bool(value.strip()) and value.isprintable()


def _schedules(steps, edges, durations=None):
    """Earliest placement is sufficient for each of the at most six orders."""
    durations = durations or {}
    for order in permutations(steps):
        positions = {step['id']: n for n, step in enumerate(order)}
        if any(positions[a] >= positions[b] for a, b in edges):
            continue
        schedule, at = [], 0
        for step in order:
            begin = max(at, step['window'][0])
            at = begin + durations.get(step['id'], step['seconds'])
            if at > step['window'][1]:
                break
            schedule.append({'id': step['id'], 'start': begin, 'end': at})
        else:
            yield schedule


def _gap(steps, edges):
    # A longer indivisible task is the useful diagnostic when a fixed meeting
    # splits the window. Test its attainable duration with every other task kept.
    for step in sorted(steps, key=lambda row: -row['seconds']):
        if step['state'] != 'ready':
            continue  # An unreleased reservation cannot be shortened.
        identity = step['id']
        shortened = list(_schedules(steps, edges, {identity: 0}))
        if not shortened:
            continue
        rows = {row['id']: row for row in steps}
        longest = 0
        for schedule in shortened:
            position = next(n for n, row in enumerate(schedule) if row['id'] == identity)
            limit = step['window'][1]
            # Place the suffix as late as its windows allow, leaving the exact
            # continuous gap after the earliest feasible prefix.
            suffix_start = float('inf')
            for item in reversed(schedule[position + 1:]):
                row = rows[item['id']]
                suffix_start = min(suffix_start, row['window'][1]) - row['seconds']
            limit = min(limit, suffix_start)
            longest = max(longest, limit - schedule[position]['start'])
        return {'id': identity, 'required': step['seconds'], 'longest': longest}
    return None


def compare_window(*, start, end, steps, before=(), protections=(), preferences=()):
    """Compare authorized facts, without changing commitments or qualification.

    All work is consecutive and performed by this person. ``before`` orders two
    steps only while both remain scheduled; it is not a completion prerequisite.
    A reserved protection persists if its first step is paused or cancelled,
    unless this instance has an explicit exception. Unknown necessary work does
    not create free time. Caller owns material meaning and the student's intent.
    """
    begin, finish = _instant(start), _instant(end)
    total = (finish - begin).total_seconds()
    _valid(total > 0 and isinstance(steps, (list, tuple)) and len(steps) <= 3)
    rows = {}
    for step in steps:
        _valid(isinstance(step, dict) and {'id', 'seconds'} <= step.keys()
               and step.keys() <= {'id', 'seconds', 'window', 'state', 'goals', 'committed'})
        identity, seconds = step['id'], step['seconds']
        _valid(_name(identity) and identity not in rows and type(seconds) is int and seconds > 0
               and step.get('state', 'ready') in ('ready', 'paused', 'cancelled', 'unknown')
               and type(step.get('committed', False)) is bool)
        if 'goals' in step:
            _valid(isinstance(step['goals'], (list, tuple)) and all(_name(g) for g in step['goals']))
        window = step.get('window', [0, total])
        _valid(isinstance(window, (list, tuple)) and len(window) == 2
               and all(_number(v) for v in window) and window[0] <= window[1])
        rows[identity] = dict(step, state=step.get('state', 'ready'),
                              window=[max(0, window[0]), min(total, window[1])])

    _valid(isinstance(before, (list, tuple)) and isinstance(protections, (list, tuple))
           and isinstance(preferences, (list, tuple)))
    edges = set()
    for pair in before:
        _valid(isinstance(pair, (list, tuple)) and len(pair) == 2
               and all(_name(v) and v in rows for v in pair) and pair[0] != pair[1])
        edges.add(tuple(pair))
    protected = set()
    for protection in protections:
        _valid(isinstance(protection, dict) and {'first', 'later', 'impact', 'reserved'} <= protection.keys()
               and protection.keys() <= {'first', 'later', 'impact', 'reserved', 'exception'})
        first, later = protection['first'], protection['later']
        _valid(_name(first) and _name(later) and first in rows and later in rows and first != later
               and protection['impact'] in ('reveals', 'unknown', 'clear')
               and type(protection['reserved']) is bool and type(protection.get('exception', False)) is bool)
        if protection['reserved'] and protection['impact'] != 'clear' and not protection.get('exception', False):
            protected.add((first, later))

    preferred, paused_until = [], {}
    for preference in preferences:
        _valid(isinstance(preference, dict) and {'step', 'kind', 'basis'} <= preference.keys()
               and preference.keys() <= {'step', 'kind', 'basis', 'until', 'active'})
        identity = preference['step']
        _valid(_name(identity) and identity in rows and preference['kind'] in ('prefer', 'pause')
               and preference['basis'] in ('student', 'observation')
               and type(preference.get('active', True)) is bool)
        until = _instant(preference['until']) if 'until' in preference else None
        if (preference['basis'] != 'student' or not preference.get('active', True)
                or (until is not None and until <= begin)):
            continue
        expires = (until - begin).total_seconds() if until is not None else None
        if preference['kind'] == 'pause':
            paused_until[identity] = max(paused_until.get(identity, 0), total if expires is None else expires)
        else:
            preferred.append((identity, expires))

    for identity, expires in paused_until.items():
        row = rows[identity]
        if expires >= total or (row.get('committed') and expires + row['seconds'] > row['window'][1]):
            row['state'] = 'paused'
        elif row['state'] == 'ready':
            row['window'][0] = max(row['window'][0], expires)

    # A unilateral stop removes the work, not the independent reservation.
    # It occupies time but cannot satisfy a protected first step.
    held = {identity: row for identity, row in rows.items()
            if row.get('committed') and row['state'] in ('paused', 'cancelled')}
    needed = {identity: row for identity, row in rows.items()
              if ('goals' not in row or row['goals'] or row.get('committed', False))
              and row['state'] not in ('paused', 'cancelled')}
    if any(row['state'] == 'unknown' for row in needed.values()):
        return {'outcome': 'partial', 'schedule': [], 'reason': 'unknown_state'}
    if not needed and not held:
        return {'outcome': 'empty', 'schedule': [], 'reason': 'no_pending'}
    # Do not circumvent the student's retained opportunity by omitting its step.
    if any(later in needed and first not in needed for first, later in protected):
        return {'outcome': 'conflict', 'schedule': [], 'reason': 'no_feasible_order'}
    protected = {(a, b) for a, b in protected if a in needed and b in needed}
    edges = {(a, b) for a, b in edges if a in needed and b in needed} | protected
    active = list(needed.values()) + list(held.values())
    choices = list(_schedules(active, edges))
    if not choices:
        result = {'outcome': 'conflict', 'schedule': [],
                  'reason': 'unreleased_commitment' if held else 'no_feasible_order'}
        gap = _gap(active, edges)
        if gap is not None:
            result['gap'] = gap
        return result

    def preference_score(schedule):
        # Observations never act as student decisions. Priority is a tie breaker
        # among complete feasible schedules, not permission to abandon a task.
        return sum(n if expires is None or row['start'] < expires else len(schedule)
                   for n, row in enumerate(schedule) for identity, expires in preferred
                   if row['id'] == identity)

    if held:
        choices = [[item for item in schedule if item['id'] not in held] for schedule in choices]
        return {'outcome': 'partial', 'schedule': min(choices, key=preference_score),
                'reason': 'unreleased_commitment'}
    return {'outcome': 'ready', 'schedule': min(choices, key=preference_score),
            'reason': 'protected_order' if protected else 'feasible'}


def _permitted(request, grant):
    if not (isinstance(grant, dict)
            and grant.keys() == {'holder', 'intent', 'instance_id', 'source', 'active', 'expires_at', 'inputs'}
            and grant['active'] is True
            and grant['holder'] == request['holder'] and grant['intent'] == request['intent']
            and _name(grant['instance_id']) and _name(grant['source'])
            and _number(grant['expires_at']) and grant['expires_at'] > time()
            and isinstance(grant['inputs'], dict)):
        return False
    inputs = grant['inputs']
    if request['intent'] == 'position':
        return (inputs.keys() == {'reading_id', 'book_id', 'document_id'}
                and all(map(_name, inputs.values())))
    return (inputs.keys() == {'window', 'refs', 'as_of', 'versions'}
            and isinstance(inputs['window'], dict) and isinstance(inputs['refs'], list)
            and isinstance(inputs['versions'], dict) and bool(inputs['versions'])
            and all(_name(name) and type(version) is int and version > 0
                    for name, version in inputs['versions'].items()))


def _current(state, name):
    row = state['objects'][name]
    if (key(row['kind'], row['id']) != name or type(row['version']) is not int
            or not 0 < row['version'] <= state['revision']):
        raise ValueError
    originals._available(row['data'])
    return row


def _position(state, reading_id, book_id, document_id):
    # A paused reader may ask for a bookmark without resuming either activity.
    reading = _current(state, key('reading', reading_id))['data']
    progress = reading['books'][book_id]
    originals._available(progress)
    if (reading['status'] not in ('recording', 'paused')
            or progress['status'] not in ('reading', 'paused')
            or progress['current_document_id'] != document_id):
        raise ValueError
    book, document = reading_sources.resolve_selected(reading, book_id, document_id)
    stop = progress['documents'][document_id]['stop']
    reading_sources.validate_location(stop, book, document)
    return {'stop': stop.copy()}


def _prepare(snapshot, grant):
    state, basis = snapshot['state'], snapshot['basis']
    if (basis['instance_id'] != grant['instance_id'] or type(basis['revision']) is not int
            or type(state['revision']) is not int or basis['revision'] != state['revision']):
        raise ValueError
    inputs = grant['inputs']
    if grant['intent'] == 'position':
        return _position(state, **inputs)
    for name, version in inputs['versions'].items():
        if _current(state, name)['version'] != version:
            raise ValueError
    result = compare_window(**inputs['window'])
    # With no time evidence requested there is no correction chain to inspect.
    refs = inputs['refs']
    actual = work_time(state if refs else {}, refs, as_of=inputs['as_of'])
    result['time'] = {k: actual[k] for k in ('seconds', 'quality', 'known_seconds', 'by_goal')}
    return result


def read_arrangement(journal, request, *, current_permission):
    """Read a bookmark or compare one window for the verified holder.

    The trusted caller independently checks role, scope and intent and supplies
    only permitted facts, including public step and goal aliases. No request
    field grants access or establishes a preference or qualification.
    """
    try:
        if not (isinstance(request, dict) and request.keys() == {'holder', 'intent'}
                and _name(request['holder']) and request['intent'] in ('position', 'arrange')):
            return None
        expected = request.copy()
        grant = prepared = None
        # Match the excerpt and handoff cutoffs. Unrelated journal writes do
        # not invalidate a stable result under the same live authorization.
        for _ in range(3):
            before = current_permission()
            if request != expected or not _permitted(expected, before):
                return None
            if grant is None:
                grant = deepcopy(before)
            elif before != grant:
                return None
            snapshot = journal.read_snapshot()
            after = current_permission()
            if request != expected or any(live != grant or not _permitted(expected, live)
                                          for live in (before, after)):
                return None
            checked = _prepare(snapshot, grant)
            if prepared is not None and checked != prepared:
                return None
            prepared = checked
        return prepared if request == expected and after == grant and _permitted(expected, after) else None
    except (DomainError, LookupError, TypeError, ValueError, AttributeError, OverflowError,
            OSError, RuntimeError, StopIteration):
        return None
