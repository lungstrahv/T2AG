"""A course's knowledge network (DEV13c-3), derived read-only from saved records and separate knowledge notes.

Edges come from four sources: fields the records already carry, references written in their bodies, tags two
records share, and links the teacher noted with a reason. Notes live in their own objects; no original record
is ever rewritten. The same state always gives the same network and the same order."""
from __future__ import annotations

from copy import deepcopy
import re

from t2ag_next.core.model import get, require

KINDS = ('thought', 'reflection', 'pattern', 'keystone', 'mistake', 'question', 'checkpoint', 'block', 'attempt', 'review', 'activity', 'reading', 'dialogue', 'milestone')
# Records a teacher brings back in full; the others are the structure a walk passes through.
CONTENT = ('thought', 'pattern', 'keystone', 'mistake', 'question', 'reflection')
SOURCE_RANK = {'link': 0, 'field': 1, 'reference': 2, 'tag': 3}
NOTE_KIND = 'knowledge_note'
NOTE_TYPES = ('tag', 'untag', 'link', 'unlink')
RESUME_LIMIT = 8

# A citation may carry its course prefix (COURSE/Q-0022); letters or digits just before it mean another word.
_EDGE = r'(?<![A-Za-z0-9_-])'
_END = r'(?![A-Za-z0-9])'
_REFERENCES = (
    ('reflection', re.compile(_EDGE + r'(REFL-[A-Za-z0-9]+-\d+)' + _END)),
    ('attempt_path', re.compile(_EDGE + r'((?:exercise|lesson)\d+)/attempts/(AT\d+)' + _END)),
    ('attempt', re.compile(_EDGE + r'(AT\d+)' + _END)),
    ('question', re.compile(_EDGE + r'(Q-\d+)' + _END)),
    ('mistake', re.compile(_EDGE + r'(M-\d+)' + _END)),
    ('keystone', re.compile(_EDGE + r'(K-\d+)' + _END)),
    ('activity', re.compile(_EDGE + r'((?:lesson|exercise)\d+)' + _END)),
)
_LEGACY_ACTIVITY = re.compile(r'/(?:lessons|exercises)/((?:lesson|exercise)\d*)/')


def _all(state, kind):
    return {e['id']: e for e in state['objects'].values() if e['kind'] == kind}


def course_of(state, kind, data):
    """The course a record belongs to, by its own field or through its activity (reviews through their attempt)."""
    if data.get('course_id'):
        return data['course_id']
    activity_id = data.get('activity_id')
    if not activity_id and kind == 'review' and data.get('attempt_id'):
        attempt = get(state, 'attempt', data['attempt_id'], False) or {}
        if attempt.get('course_id'):
            return attempt['course_id']
        activity_id = attempt.get('activity_id')
    if activity_id:
        return (get(state, 'activity', activity_id, False) or {}).get('course_id')
    return None


def text_of(kind, data):
    """The record's own words, as saved."""
    if kind == 'question':
        return str(data.get('text') or data.get('original_body') or '')
    if kind == 'keystone':
        return '\n\n'.join(str(x) for x in (data.get('claim'), data.get('body') or data.get('original_body')) if x)
    if kind == 'mistake':
        if data.get('original_body'):
            return str(data['original_body'])
        return '\n\n'.join(str(x) for x in (data.get('knowledge_key'), data.get('root_cause')) if x)
    return str(data.get('body') or data.get('original_body') or '')


def title_of(kind, ident, data):
    if data.get('title'):
        return str(data['title'])
    if kind == 'mistake' and data.get('knowledge_key'):
        return str(data['knowledge_key'])
    if kind == 'block' and data.get('teacher_title'):
        return str(data['teacher_title'])
    first = next((line.strip('# ').strip() for line in text_of(kind, data).splitlines() if line.strip()), '')
    return first[:80] or ident


def own_tags(kind, data):
    """Tags saved on the record itself, or the legacy "索引标签：" line of a migrated body."""
    if isinstance(data.get('tags'), list):
        return list(dict.fromkeys(str(x).strip() for x in data['tags'] if str(x).strip()))
    match = re.search(r'索引标签[:：]\s*([^\n]+)', str(data.get('body') or data.get('original_body') or ''))
    return list(dict.fromkeys(x.strip() for x in re.split(r'[、,，;；]', match.group(1)) if x.strip())) if match else []


def references(state, course_id, text):
    """Identities cited in a body; returns (resolved [(kind, id, token)], unresolved [token]). Nothing is guessed."""
    resolved, unresolved, taken = [], [], []
    attempts = {i for i, e in _all(state, 'attempt').items() if course_of(state, 'attempt', e['data']) == course_id}
    for label, pattern in _REFERENCES:
        for match in pattern.finditer(text):
            span = match.span()
            if any(a <= span[0] < b for a, b in taken):
                continue
            token = match.group(0)
            before = text[:span[0]]
            if re.search(r'://\S*$', before):
                taken.append(span)  # inside a web address, not a citation; no shorter pattern may match inside it either
                continue
            prefix = re.search(r'([A-Za-z0-9_-]+)/$', before)
            if prefix and prefix.group(1) != course_id and get(state, 'course', prefix.group(1), False) is not None:
                if prefix.group(1) + '/' + token not in unresolved:
                    unresolved.append(prefix.group(1) + '/' + token)
                taken.append(span)
                continue
            if label == 'attempt_path':
                kind, ident = 'attempt', f'{course_id}/{match.group(1)}/{match.group(2)}'
            elif label == 'attempt':
                found = sorted(i for i in attempts if i.endswith('/' + token))
                kind, ident = 'attempt', found[0] if len(found) == 1 else None
            elif label == 'reflection':
                reflection = get(state, 'reflection', token, False)
                kind, ident = 'reflection', token if reflection is not None and reflection.get('course_id') == course_id else None
            else:
                kind, ident = label, f'{course_id}/{token}'
            if label == 'attempt_path':
                taken.append(span)
            if ident and get(state, kind, ident, False) is not None:
                # One record cited twice (path form and bare number) is one citation.
                if not any((k, i) == (kind, ident) for k, i, _ in resolved):
                    resolved.append((kind, ident, token))
            elif token not in unresolved:
                unresolved.append(token)
    return resolved, unresolved


def legacy_activity(state, course_id, ident, data):
    """The activity a migrated record's old path names (lessons/lesson01/...), if that activity exists here."""
    legacy = data.get('legacy') if isinstance(data.get('legacy'), dict) else {}
    for text in (legacy.get('legacy_path'), ident):
        match = _LEGACY_ACTIVITY.search(str(text or ''))
        if match:
            activity_id = f'{course_id}/{match.group(1)}'
            if get(state, 'activity', activity_id, False) is not None:
                return activity_id
    return None


def notes(state, course_id):
    """Active knowledge notes of this course, oldest first."""
    rows = [(e['version'], i, e['data']) for i, e in _all(state, NOTE_KIND).items()
            if e['data'].get('course_id') == course_id and e['data'].get('status') == 'active']
    return [(i, d) for _, i, d in sorted(rows)]


def _field_refs(kind, data):
    """(target kind, target id, field) pairs a record carries already."""
    out = []
    for name, target in (('activity_id', 'activity'), ('block_id', 'block'), ('review_id', 'review'),
                         ('original_attempt_id', 'attempt'), ('attempt_id', 'attempt')):
        if kind != 'activity' and isinstance(data.get(name), str) and data[name]:
            out.append((target, data[name], name))
    if kind == 'pattern':
        for ref in data.get('method_evidence') or []:
            if isinstance(ref, dict) and ref.get('kind') and ref.get('id'):
                out.append((ref['kind'], ref['id'], 'method_evidence'))
        for review in data.get('pattern_reviews') or []:
            for ref in review.get('source_refs') or []:
                if isinstance(ref, dict) and ref.get('kind') and ref.get('id'):
                    out.append((ref['kind'], ref['id'], 'pattern_reviews.source_refs'))
    if kind == 'keystone':
        for ref in data.get('dependencies') or []:
            if isinstance(ref, dict) and ref.get('kind') and ref.get('id'):
                out.append((ref['kind'], ref['id'], 'dependencies'))
            elif isinstance(ref, str) and ref:
                out.append(('keystone', ref, 'dependencies'))
    return out


def graph(state, course_id):
    """Nodes, effective tags and edges of one course; every edge names its source and reason."""
    nodes = {}
    for kind in KINDS:
        for ident, entry in _all(state, kind).items():
            data = entry['data']
            if (data.get('course_id') if kind == 'activity' else course_of(state, kind, data)) == course_id:
                nodes[(kind, ident)] = {'data': data, 'version': entry['version']}
    active = notes(state, course_id)
    for _, note in active:
        for field in ('target', 'from', 'to'):
            ref = note.get(field) or {}
            kind, ident = ref.get('kind'), ref.get('id')
            if kind not in KINDS or not ident:
                continue
            entry = state['objects'].get(f'{kind}/{ident}')
            if entry and (kind in {'dialogue', 'reading'} or kind == 'thought' and entry['data'].get('scope') == 'global'):
                nodes[(kind, ident)] = {'data': entry['data'], 'version': entry['version']}
    tags = {node: own_tags(node[0], value['data']) for node, value in nodes.items()}
    for _, note in active:
        target = (note['target']['kind'], note['target']['id']) if note.get('target') else None
        if target in nodes and note['type'] == 'tag':
            tags[target] += [t for t in note['tags'] if t not in tags[target]]
        elif target in nodes and note['type'] == 'untag':
            tags[target] = [t for t in tags[target] if t not in note['tags']]
    edges = []

    def add(a, b, source, reason):
        if a != b and a in nodes and b in nodes:
            edges.append({'a': a, 'b': b, 'source': source, 'reason': reason})

    for node, value in sorted(nodes.items()):
        kind, ident = node
        data = value['data']
        for target_kind, target_id, name in _field_refs(kind, data):
            add(node, (target_kind, target_id), 'field', f'{kind}.{name}')
        if kind in CONTENT:
            for target_kind, target_id, token in references(state, course_id, text_of(kind, data))[0]:
                add(node, (target_kind, target_id), 'reference', f'{kind} body cites {token}')
            if not data.get('activity_id'):
                activity_id = legacy_activity(state, course_id, ident, data)
                if activity_id:
                    add(node, ('activity', activity_id), 'field', f'{kind} legacy path')
    by_tag = {}
    for node, names in sorted(tags.items()):
        for name in names:
            by_tag.setdefault(name, []).append(node)
    for name, members in sorted(by_tag.items()):
        for n, a in enumerate(members):
            for b in members[n + 1:]:
                add(a, b, 'tag', f'shared tag {name}')
    cut = set()
    for _, note in active:
        pair = ((note['from']['kind'], note['from']['id']), (note['to']['kind'], note['to']['id'])) if note['type'] in ('link', 'unlink') else None
        if note['type'] == 'link':
            add(pair[0], pair[1], 'link', 'teacher note: ' + note['reason'])
        elif note['type'] == 'unlink':
            cut.add(frozenset(pair))
    edges = [e for e in edges if e['source'] == 'link' or frozenset((e['a'], e['b'])) not in cut]
    return {'nodes': nodes, 'tags': {n: t for n, t in tags.items() if t}, 'edges': edges, 'by_tag': by_tag}


def walk(network, start, hops=2):
    """Nodes within `hops` of `start`, nearest first; at one distance, teacher links before fields, references and tags, newer first."""
    adjacent = {}
    for edge in network['edges']:
        adjacent.setdefault(edge['a'], []).append((edge['b'], edge))
        adjacent.setdefault(edge['b'], []).append((edge['a'], edge))
    seen, frontier, reached = {start}, [start], {}
    for distance in range(1, hops + 1):
        found = {}
        for here in sorted(frontier):
            for there, edge in adjacent.get(here, []):
                if there in seen:
                    continue
                candidate = (SOURCE_RANK[edge['source']], here, edge['reason'])
                if there not in found or candidate < found[there][0]:
                    found[there] = (candidate, here, edge)
        for there, (_, here, edge) in found.items():
            reason = edge['reason'] if distance == 1 else f"{edge['reason']} (via {here[0]} {here[1]})"
            reached[there] = {'kind': there[0], 'id': there[1], 'distance': distance, 'source': edge['source'], 'reason': reason}
        seen.update(found)
        frontier = list(found)
    return sorted(reached.values(), key=lambda r: (r['distance'], SOURCE_RANK[r['source']],
                                                   -network['nodes'][(r['kind'], r['id'])]['version'], r['kind'], r['id']))


def around(state, kind, ident, hops=2):
    """Read-only: what lies around one record of a course (the `knowledge around` command)."""
    data = get(state, kind, ident)
    course_id = data.get('course_id') if kind == 'activity' else course_of(state, kind, data)
    require(kind in KINDS and course_id is not None, 'KNOWLEDGE_NODE', 'Start from a record that belongs to a course.')
    network = graph(state, course_id)
    rows = walk(network, (kind, ident), hops)
    for row in rows:
        node = network['nodes'][(row['kind'], row['id'])]
        row['title'] = title_of(row['kind'], row['id'], node['data'])
        row['tags'] = network['tags'].get((row['kind'], row['id']), [])
    return {'course_id': course_id, 'start': {'kind': kind, 'id': ident, 'tags': network['tags'].get((kind, ident), [])},
            'related': rows, 'read_only': True}


COURSE_WIDE_LIMIT = 3
_OPEN_MISTAKE = {'active': 0, 'aged': 1, 'maintenance': 2}


def for_resume(state, course_id, start, limit=RESUME_LIMIT, *, independent=False):
    """Up to `limit` records the walk reaches from the current teaching point, in full, each with why it is related.
    During independent work (an ongoing exercise or exam) only pointers are given, as in compounding recovery;
    an unconfirmed keystone is never given in full. Reflections are already in full on recovery, so not repeated.
    A few course-wide pointers (keystones, open mistakes) follow, ordered like the retest list."""
    network = graph(state, course_id)
    rows = walk(network, start) if start in network['nodes'] else []
    rows = [r for r in rows if r['kind'] in CONTENT and r['kind'] != 'reflection']
    listed = {(r['kind'], r['id']) for r in rows}
    full = []
    for row in rows[:limit]:
        data = network['nodes'][(row['kind'], row['id'])]['data']
        item = dict(row)
        if independent:
            # A derived title is the body's first line and tags can name the approach, so both are withheld.
            item['withheld'] = 'independent_work'
            if data.get('title'):
                item['title'] = str(data['title'])
            full.append(item)
            continue
        item['title'] = title_of(row['kind'], row['id'], data)
        item['tags'] = network['tags'].get((row['kind'], row['id']), [])
        if row['kind'] == 'keystone' and data.get('confirmation_status') != 'student_confirmed':
            item['withheld'] = 'keystone_requires_confirmation'
        else:
            item['body'] = text_of(row['kind'], data)
        full.append(item)
    rest = [{'kind': r['kind'], 'id': r['id'], 'reason': r['reason']} for r in rows[limit:]]
    keystones, mistakes = [], []
    for (kind, ident), node in network['nodes'].items():
        data = node['data']
        if (kind, ident) in listed:
            continue
        if kind == 'keystone':
            keystones.append({'kind': kind, 'id': ident, 'reason': 'keystone of this course',
                              'confirmed': data.get('confirmation_status') == 'student_confirmed'})
        elif kind == 'mistake' and data.get('status') in _OPEN_MISTAKE:
            mistakes.append(((not data.get('pending_settlement'), _OPEN_MISTAKE[data['status']], -node['version'], ident),
                             {'kind': kind, 'id': ident, 'reason': 'open mistake of this course', 'status': data['status']}))
    keystones.sort(key=lambda r: (not r['confirmed'], -network['nodes'][(r['kind'], r['id'])]['version'], r['id']))
    course_wide = (keystones + [row for _, row in sorted(mistakes, key=lambda pair: pair[0])])[:COURSE_WIDE_LIMIT]
    return {'start': {'kind': start[0], 'id': start[1]} if start else None, 'related': full, 'not_shown': rest, 'limit': limit,
            'course_wide': course_wide, 'body_policy': 'pointers_only_during_independent_work' if independent else 'related_in_full',
            'use': ('Bring these in when the current block touches them; open others with knowledge around <kind> <id> or inspect. '
                    'related is what the walk from the start reached; course_wide is only a pointer list, not related to this block.')}


def _label(network, node, independent=False):
    data = network['nodes'][node]['data']
    # During independent work a derived title is the body's first line, so only a saved title is shown.
    title = (str(data['title']) if data.get('title') else '') if independent and node[0] != 'block' else title_of(node[0], node[1], data)
    return f"{node[0]} {node[1]}" + (f": {title[:40]}" if title else '')


def network_view(state, course_id, center, *, up=3, down=1, independent=False, full_for=(), require_center=False):
    """DEV13c-5 ◆c-2: a character graph around `center`. Up: what it cites or rests on (field and reference edges
    leaving it), `up` hops; down: what cites it, `down` hops; shared tags and teacher links are side branches. The
    related records of each node in `full_for` (the two-hop walk in every direction, no limit) are given in full; the rest are titles with why.
    During independent work only titles; an unconfirmed keystone is never given in full."""
    network = graph(state, course_id)
    require(not require_center or (center is not None and tuple(center) in network['nodes']), 'KNOWLEDGE_NODE', 'Start from a record of this course.')
    out, into, side = {}, {}, {}
    for edge in network['edges']:
        if edge['source'] in ('field', 'reference'):
            out.setdefault(edge['a'], []).append((edge['b'], edge))
            into.setdefault(edge['b'], []).append((edge['a'], edge))
        else:
            side.setdefault(edge['a'], []).append((edge['b'], edge))
            side.setdefault(edge['b'], []).append((edge['a'], edge))

    def layers(start, links, hops):
        seen, frontier, rows = {start}, [start], []
        for distance in range(1, hops + 1):
            found = []
            for here in sorted(frontier):
                for there, edge in sorted(links.get(here, []), key=lambda pair: pair[0]):
                    if there not in seen:
                        seen.add(there); found.append((there, edge))
            if not found:
                break
            rows.append(found)
            frontier = [n for n, _ in found]
        return rows

    lines, nodes = [], []
    if center in network['nodes']:
        upper = layers(center, out, up)
        lower = layers(center, into, down)
        for distance in range(len(upper), 0, -1):
            lines.append(f"up{distance}  " + "  ".join(f"[{_label(network, n, independent)}]" for n, _ in upper[distance - 1]))
            nodes += [{'kind': n[0], 'id': n[1], 'layer': distance, 'reason': e['reason']} for n, e in upper[distance - 1]]
        branch = [f"[{_label(network, n, independent)}] ({e['reason']})" for n, e in sorted(side.get(center, []), key=lambda pair: pair[0])]
        lines.append(f"  ★[{_label(network, center, independent)}]" + ("  ── " + "  ".join(branch) if branch else ""))
        nodes += [{'kind': n[0], 'id': n[1], 'layer': 0, 'reason': e['reason']} for n, e in sorted(side.get(center, []), key=lambda pair: pair[0])]
        for distance in range(1, len(lower) + 1):
            lines.append(f"down{distance}  " + "  ".join(f"[{_label(network, n, independent)}]" for n, _ in lower[distance - 1]))
            nodes += [{'kind': n[0], 'id': n[1], 'layer': -distance, 'reason': e['reason']} for n, e in lower[distance - 1]]
    full, done = [], set()
    for here in full_for:
        here = tuple(here)
        if here not in network['nodes']:
            continue
        for row in walk(network, here, 2):
            node = (row['kind'], row['id'])
            if node in done or node[0] not in CONTENT:
                continue
            done.add(node)
            data = network['nodes'][node]['data']
            item = {'kind': node[0], 'id': node[1], 'for': {'kind': here[0], 'id': here[1]}, 'reason': row['reason'], 'distance': row['distance'],
                    'title': (str(data['title']) if data.get('title') else None) if independent else title_of(node[0], node[1], data)}
            if independent:
                item['withheld'] = 'independent_work'
            elif node[0] == 'keystone' and data.get('confirmation_status') != 'student_confirmed':
                item['withheld'] = 'keystone_requires_confirmation'
            else:
                item['tags'] = network['tags'].get(node, [])
                item['body'] = text_of(node[0], data)
            full.append(item)
    return {'center': {'kind': center[0], 'id': center[1]} if center else None, 'up': up, 'down': down,
            'graph': "\n".join(lines), 'nodes': nodes, 'full_for_blocks': [i for k, i in full_for if k == 'block'],
            'full_for': [{'kind': k, 'id': i} for k, i in full_for], 'related_in_full': full,
            'body_policy': 'pointers_only_during_independent_work' if independent else 'current_and_two_previous_blocks_in_full',
            'more': f"knowledge network {course_id} --up <n> --down <n> [--block <id>] widens the graph on the learner's request; knowledge around <kind> <id> opens any record."}


def legacy_thoughts(state, course_id):
    """What the network derives for each migrated thought: tags, cited records, the activity its old path names.
    Read-only; shown to the learner for confirmation, corrected only through knowledge notes."""
    network = graph(state, course_id)
    rows = []
    for (kind, ident), node in sorted(network['nodes'].items()):
        data = node['data']
        if kind != 'thought' or not data.get('legacy'):
            continue
        resolved, unresolved = references(state, course_id, text_of(kind, data))
        activity_id = data.get('activity_id') or legacy_activity(state, course_id, ident, data)
        via = sorted({(get(state, k, i, False) or {}).get('activity_id') for k, i, _ in resolved if k in ('attempt', 'question', 'mistake')} - {None})
        if not activity_id and len(via) == 1:
            activity_source, activity_id = 'cited records', via[0]
        else:
            activity_source = 'own field' if data.get('activity_id') else 'legacy path' if activity_id else None
        rows.append({'id': ident, 'title': title_of(kind, ident, data), 'tags': network['tags'].get((kind, ident), []),
                     'cites': [{'kind': k, 'id': i, 'token': t} for k, i, t in resolved], 'unresolved': unresolved,
                     'activity_id': activity_id, 'activity_source': activity_source,
                     'activities_of_cited_records': via if len(via) > 1 else []})
    return rows


def course_summary(state, course_id):
    """For the reading page: tags with their records, teacher links, and the migrated-thought derivation."""
    network = graph(state, course_id)
    by_tag = {name: [{'kind': k, 'id': i, 'title': title_of(k, i, network['nodes'][(k, i)]['data'])} for k, i in members]
              for name, members in sorted(network['by_tag'].items())}
    links = [deepcopy(e) for e in network['edges'] if e['source'] == 'link']
    return {'by_tag': by_tag, 'links': links, 'legacy_thoughts': legacy_thoughts(state, course_id),
            'edge_counts': {s: sum(1 for e in network['edges'] if e['source'] == s) for s in SOURCE_RANK}}


DOMAIN_DECLARATION = {
    "kinds": {"knowledge_note"},
    "checks": {
        "domain_references": {"knowledge_note"},
    },
}
