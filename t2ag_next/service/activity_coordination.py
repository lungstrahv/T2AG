"""Read-only checks on verified evidence. None of these checks grants access."""

from collections.abc import Iterable
from copy import deepcopy
from math import isfinite
from time import time

from t2ag_next.core.model import DomainError, require
from t2ag_next.domains.agent_coordination import work_status
from t2ag_next.domains.engagement_evidence import SourceCount, SourceRecord, independent_sources
from t2ag_next.service import engagement_handoff


def _valid(condition):
    require(condition, 'INVALID_REQUEST', 'Use verified coordination facts for one decision.')


def _name(value):
    return isinstance(value, str) and bool(value.strip())


def _names(values):
    return isinstance(values, list) and all(_name(v) for v in values)


def disclosure(*, recipient, proposed, contacts, protections):
    """Check a whole proposal against one actual recipient's prior contact.

    The caller identifies indirect clues and sufficient combinations. Unknown
    contact can affect delivery without establishing that help was received.
    """
    _valid(_name(recipient) and _names(proposed)
           and isinstance(contacts, list) and isinstance(protections, list))
    prior = {}
    for row in contacts:
        _valid(isinstance(row, dict) and _name(row.get('recipient')) and _name(row.get('id'))
               and row.get('state') in ('seen', 'self', 'prepared', 'unknown'))
        if row['recipient'] == recipient:
            clue, state = row['id'], row['state']
            prior[clue] = state if prior.get(clue, state) == state else 'unknown'

    offered = set(proposed)
    possible = offered | {clue for clue, state in prior.items() if state != 'prepared'}
    held = []
    for row in protections:
        _valid(isinstance(row, dict) and _name(row.get('step'))
               and type(row.get('reserved')) is bool and type(row.get('completed')) is bool
               and 'combinations' in row)
        groups = row['combinations']
        _valid(groups is None or isinstance(groups, list)
               and all(_names(group) and group for group in groups))
        if not offered or not row['reserved'] or row['completed']:
            continue
        # A prior disclosure alone must not block unrelated material.
        if groups is None or any(offered.intersection(g) and possible.issuperset(g) for g in groups):
            held.append(row['step'])
    return {'allowed': not held, 'held': held,
            'unknown': [clue for clue, state in prior.items() if state == 'unknown']}


def source_status(records: Iterable[SourceRecord]) -> SourceCount:
    """Resolve conflicting claims before counting distinct direct reactions."""
    rows = list(records)
    speakers, claims, disputed = {}, {}, set()
    for row in rows:
        origin, reader = row.get('origin'), row.get('reader')
        if not (_name(origin) and _name(reader)):
            continue  # The existing counter marks incomplete records uncertain.
        if row.get('firsthand') is True and speakers.setdefault(origin, reader) != reader:
            disputed.add(origin)
        for field in ('firsthand', 'prior_exposure'):
            fact = row.get(field)
            if type(fact) is bool and claims.setdefault((origin, reader, field), fact) != fact:
                disputed.add(origin)

    result = independent_sources(row for row in rows
                                 if not _name(row.get('origin')) or row['origin'] not in disputed)
    if disputed:
        result['uncertain'] = True
    return result


def review_status(*, version, authors, independent, receipt):
    """Keep the kind of review actually performed separate from acceptance."""
    _valid(_name(version) and _names(authors) and type(independent) is bool)
    pending = {'kind': 'pending', 'passed': False}
    if (not authors or not isinstance(receipt, dict) or receipt.get('version') != version
            or not all(_name(receipt.get(k)) for k in ('reviewer', 'source', 'method'))
            or receipt.get('inspected') is not True or receipt.get('qualified') is not True
            or type(receipt.get('passed')) is not bool or type(receipt.get('separate')) is not bool):
        return pending
    if receipt['reviewer'] in authors:
        kind = 'self'
    else:
        kind = 'independent' if receipt['separate'] else 'ordinary'
    return {'kind': kind, 'passed': receipt['passed'] and (not independent or kind == 'independent')}


def _submitted(person, task, version):
    if person is None:
        return None
    receipt = person['receipt']
    return (isinstance(receipt, dict) and receipt.get('status') == 'submitted'
            and _name(receipt.get('source')) and _name(receipt.get('event'))
            and receipt.get('task') == task and type(receipt.get('version')) in (str, int)
            and str(receipt['version']) == version
            and all(_name(person[k]) and receipt.get(k) == person[k] for k in ('actor', 'step')))


def coordination_status(grant):
    """Controller-only prerequisites. Readiness does not authorize reading a span."""
    version, items = grant['version'], grant['items']
    _valid(_name(version) and _name(grant['task']) and isinstance(grant['needs'], list)
           and isinstance(items, list) and items)
    proposed = [item['id'] for item in items]
    exposure = disclosure(recipient=grant['recipient'], proposed=proposed,
                          contacts=grant['contacts'], protections=grant['protections'])
    _valid(len(set(proposed)) == len(items))
    needs = [dict(work_status(**row), current_version=row['version'] == version)
             for row in grant['needs']]
    person = _submitted(grant['person'], grant['task'], version)
    sources, review = grant['sources'], grant['review']
    if sources is not None:
        minimum = sources['minimum']
        _valid(type(minimum) is int and minimum > 0 and isinstance(sources['records'], list))
        sources = dict(source_status(sources['records']), minimum=minimum)
    if review is not None:
        review = review_status(version=version, **review)
    ready = (all(row['ready'] and row['current_version'] for row in needs)
             and person is not False and exposure['allowed']
             and (sources is None or sources['count'] >= sources['minimum'])
             and (review is None or review['passed']))
    return dict(ready=ready, needs=needs, person=person, disclosure=exposure,
                sources=sources, review=review)


_REQUEST = {'holder', 'recipient', 'task', 'action'}
_HANDOFF = {'prepare': 'quote', 'deliver': 'return'}


def _check_group(expected, grant):
    """Check every mandate before the first snapshot, including private preparation."""
    expiry = grant['expires_at']
    _valid(all(grant[k] == expected[k] for k in _REQUEST)
           and all(_name(grant[k]) for k in ('instance_id', 'source', 'purpose'))
           and grant['active'] is True and grant['stopped'] is False
           and type(expiry) in (int, float) and isfinite(expiry) and expiry > time()
           and coordination_status(grant)['ready'])
    action = _HANDOFF[expected['action']]
    _valid(action != 'return' or len(grant['items']) == 1)
    for item in grant['items']:
        request, permit = item['request'], item['grant']
        _valid(request.keys() == engagement_handoff._REQUEST
               and all(map(_name, request.values())) and request['action'] == action
               and all(request[k] == grant[k] for k in ('holder', 'recipient', 'purpose'))
               and permit['instance_id'] == grant['instance_id']
               and engagement_handoff._permitted(request, permit))


def read_coordination(journal, request, *, current_permission):
    """Return only approved verbatim selections under a live controller-supplied mandate."""
    try:
        if not (isinstance(request, dict) and request.keys() == _REQUEST
                and all(map(_name, request.values())) and request['action'] in _HANDOFF):
            return None
        expected = request.copy()
        grant = deepcopy(current_permission())
        _valid(request == expected)
        _check_group(expected, grant)

        def current():
            live = current_permission()
            _valid(request == expected and live == grant)
            _check_group(expected, live)
            return live

        texts = []
        for index, item in enumerate(grant['items']):
            text = engagement_handoff.read_handoff(
                journal, item['request'],
                current_permission=lambda i=index: current()['items'][i]['grant'])
            if text is None:
                return None
            texts.append(text)

        # A prior item or an unshown dependency may have changed while reading
        # a later one. Recheck them together, without pinning unrelated writes.
        current()
        snapshot = journal.read_snapshot()
        current()
        for item, text in zip(grant['items'], texts):
            checked = engagement_handoff._prepare(snapshot, item['request'], item['grant'])
            if checked['items'][0]['text'] != text:
                return None
        current()
        return texts
    except (DomainError, LookupError, TypeError, ValueError, AttributeError, OverflowError,
            OSError, RuntimeError, StopIteration):
        return None
