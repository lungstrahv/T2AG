"""Compact saved lesson dependencies, independent of optional review practices."""
from copy import deepcopy

from t2ag_next.core.journal import _ReadObjects
from t2ag_next.core.model import get, require
from t2ag_next.domains import support


def prepare_dependencies(state, activity_id):
    """Read one supplied snapshot; grant no permission and claim no source consumption.

    Versions describe this query's basis, not an action's expected-version contract.
    The formal closing selector owns adopted-block membership, including old Scopes.
    """
    tracked = _ReadObjects(state['objects'])
    snapshot = {**state, 'objects': tracked}

    def read(kind, identity):
        return get(snapshot, kind, identity)

    activity = read('activity', activity_id)
    require(activity['activity_type'] in ('lesson', 'adhoc'), 'ACTIVITY_TYPE',
            'Preparation dependencies describe a lesson or adhoc activity.')
    course_id = activity['course_id']
    blocks, pages, sources, source_data, gaps = [], {}, {}, {}, []
    if get(snapshot, 'course', course_id, False) is None:
        gaps.append({'code': 'NOT_FOUND', 'kind': 'course', 'id': course_id})
    adopted = support._lesson_close_blocks(snapshot, activity_id, read)
    # Follow only the retained preparations/maps selected above, never every Scope.
    scope_ids = {tracked[name]['data']['scope_id'] for name in tuple(tracked.read_keys)
                 if name.startswith(('preparation/', 'lessonmap/'))
                 and tracked[name]['data'].get('scope_id')}
    if activity.get('scope_id'):
        scope_ids.add(activity['scope_id'])
    for scope_id in sorted(scope_ids):
        if get(snapshot, 'scope', scope_id, False) is None:
            gaps.append({'code': 'NOT_FOUND', 'kind': 'scope', 'id': scope_id})
    for identity, block in adopted:
        require(block.get('activity_id') == activity_id, 'CLOSE_BLOCK_STORED_INVALID',
                'Adopted lesson blocks must belong to this activity.')
        coverage = block.get('coverage') or 'unknown'
        reconciled = coverage in support.RECONCILED_COVERAGE
        refs = [{name: ref[name] for name in ('page_id', 'locator') if name in ref}
                for ref in block.get('source_refs', [])]
        blocks.append({'id': identity, 'title': block.get('teacher_title'),
                       'status': block.get('status'), 'coverage': coverage,
                       'reconciled': reconciled, 'source_refs': refs})
        if not reconciled:
            gaps.append({'code': 'UNCOVERED_BLOCK', 'block_id': identity})
        for ref in refs:
            page_id = ref.get('page_id')
            if not page_id or page_id in pages:
                continue
            page = get(snapshot, 'page', page_id, False)
            if page is None:
                pages[page_id] = {'id': page_id}
                gaps.append({'code': 'NOT_FOUND', 'kind': 'page', 'id': page_id})
                continue
            source_id = page['source_id']
            head_id = f"{source_id}/{page['pdf_page_index']}"
            head = get(snapshot, 'page_head', head_id, False)
            if head is None:
                gaps.append({'code': 'NOT_FOUND', 'kind': 'page_head', 'id': head_id})
            current_page_id = head.get('page_id') if head else None
            pages[page_id] = {'id': page_id, 'source_id': source_id,
                              'pdf_page_index': page['pdf_page_index'],
                              'printed_page_label': page.get('printed_page_label'),
                              'current_page_id': current_page_id}
            if current_page_id != page_id:
                gaps.append({'code': 'PAGE_SUPERSEDED', 'page_id': page_id,
                             'current_page_id': current_page_id})
            if source_id not in sources:
                source = get(snapshot, 'source', source_id, False)
                source_data[source_id] = source
                sources[source_id] = ({'id': source_id, **{name: source.get(name) for name in
                                                        ('title', 'source_version')}}
                                      if source else {'id': source_id})
                if source is None:
                    gaps.append({'code': 'NOT_FOUND', 'kind': 'source', 'id': source_id})
                elif course_id not in source.get('course_ids', []):
                    gaps.append({'code': 'SOURCE_COURSE_MISMATCH', 'source_id': source_id})
            else:
                source = source_data[source_id]
            if page.get('migration_requires_reconciliation') or (source or {}).get('migration_requires_reconciliation'):
                gaps.append({'code': 'MIGRATION_RECONCILIATION_REQUIRED', 'page_id': page_id})
            if source and (page.get('verification', {}).get('status') != 'verified'
                           or page.get('verification', {}).get('source_document_sha256') != source.get('content_sha256')):
                gaps.append({'code': 'UNVERIFIED_PAGE', 'page_id': page_id})
    return deepcopy({
        'ok': True, 'read_only': True, 'revision': state['revision'],
        'activity': {'id': activity_id, 'course_id': course_id, 'status': activity['status']},
        'blocks': blocks, 'pages': list(pages.values()), 'sources': list(sources.values()),
        'dependencies': {name: tracked[name]['version'] for name in sorted(tracked.read_keys)},
        'gaps': gaps,
        'constraints': ['Dependency versions are query evidence, not general write preconditions or permission.',
                        'This view does not prove current-session source reading or replace closing review.'],
    })
