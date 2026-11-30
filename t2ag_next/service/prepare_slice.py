"""Small, read-only preparation packets for delegated work."""
from t2ag_next.core.model import get, require


_KINDS = {
    'lesson_block': 'block', 'block': 'block', 'lesson': 'activity',
    'problem': 'exercise', 'course': 'course', 'project': 'course',
    'milestone': 'milestone', 'praxis': 'praxis', 'engagement': 'engagement',
    'reading': 'reading',
}


def prepare_slice(state, anchor):
    kind, identity = anchor.get('anchor_kind'), anchor.get('anchor_id')
    require(isinstance(kind, str) and kind and isinstance(identity, str) and identity,
            'READ_IDENTITY', 'Name the preparation anchor kind and identity.')
    owner_kind = _KINDS.get(kind)
    fields = ('anchor_kind', 'anchor_id', 'sub_ref', 'mode_tag')
    # Preserve routing metadata without echoing arbitrary extension payloads.
    safe_anchor = {field: anchor[field] for field in fields if isinstance(anchor.get(field), str)
                   and (field != 'mode_tag' or len(anchor[field].encode('utf-8')) <= 200)}
    target = get(state, owner_kind, identity, False) if owner_kind else None
    pointer = ['inspect', owner_kind, identity] if owner_kind else ['read', 'slice', f'{kind}/{identity}']
    result = {
        'schema': 't2ag.prepare-slice.v1',
        'revision': state['revision'],
        'anchor': safe_anchor,
        'status': 'available' if target else 'unavailable' if owner_kind else 'no_specialized_view',
        'read': pointer,
        'task': 'Prepare only for the named target. Use current verified source evidence.',
        'constraints': ['Keep answers and later solution steps out of independent work.',
                        'A preparation slice grants no permission and proves no source reading.'],
    }
    if target:
        row = {field: target[field] for field in ('status', 'activity_id', 'course_id', 'scope_id')
               if isinstance(target.get(field), str)}
        problem_id = safe_anchor.get('sub_ref')
        problem = target.get('problems', {}).get(problem_id, {}) if kind == 'problem' else target
        if kind == 'problem':
            result['status'] = 'available' if problem else 'unavailable'
            if problem:
                row['problem_id'] = problem_id
                if problem.get('page_id'):
                    row['page_ids'] = [problem['page_id']]
                for field, limit in (('text', 2000), ('locator', 200)):
                    value = problem.get(field)
                    if isinstance(value, str) and len(value.encode('utf-8')) <= limit:
                        row[field] = value
                # Longer original problems remain intact at the precise owner/sub_ref.
                if 'text' in problem and 'text' not in row:
                    row['text_read'] = pointer
        refs = [ref['page_id'] for ref in problem.get('source_refs', []) if ref.get('page_id')]
        if refs:
            row['page_ids'] = list(dict.fromkeys(refs))[:8]
            row['omitted_pages'] = max(0, len(set(refs)) - 8)
        title = problem.get('teacher_title') or problem.get('title')
        if isinstance(title, str) and len(title.encode('utf-8')) <= 200:
            row['title'] = title
        result['target'] = row
    return result
