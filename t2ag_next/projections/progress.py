"""Separate physical source position, adopted activity coverage and course progress."""
from copy import deepcopy

from t2ag_next.core.digests import digest
from t2ag_next.core.model import DomainError, get, require
from t2ag_next.domains import support


def _rows(state, kind):
    return ((row['id'], row['data']) for row in state['objects'].values() if row['kind'] == kind)


def _percent(done, total):
    return round(100 * done / total, 2) if total else None


def _activity(state, identity, data):
    if data.get('activity_type') == 'exercise':
        exercise = get(state, 'exercise', identity, False)
        if exercise is None:
            return {'id': identity, 'unit': 'source_problems', 'total': None,
                    'assessed': 0, 'percent': None, 'status': data.get('status')}, []
        problems, reviews = support._exercise_close_basis(
            state, identity, exercise, lambda kind, key: get(state, kind, key))
        assessed = {rating.get('problem_id') for _, review in reviews for rating in review.get('ratings', [])}
        done = len(set(problems) & assessed)
        return {'id': identity, 'unit': 'source_problems', 'total': len(problems),
                'assessed': done, 'percent': _percent(done, len(problems)), 'status': data.get('status')}, []
    blocks = support._lesson_close_blocks(state, identity, lambda kind, key: get(state, kind, key))
    require(all(block.get('activity_id') == identity for _, block in blocks),
            'CLOSE_BLOCK_STORED_INVALID', 'Adopted lesson blocks must belong to this activity.')
    counts = {name: sum(block.get('coverage') == name for _, block in blocks)
              for name in ('covered', 'explicitly_deferred', 'outside_active_lesson_boundary')}
    from t2ag_next.domains.course.lesson_segments import route_view
    route = route_view(state, identity)
    if route:
        active_total = route['total'] - route['outside_boundary']
        result = {'id': identity, 'unit': 'route_items', 'total': route['total'],
                  'covered': route['covered'], 'deferred': route['deferred'],
                  'outside_boundary': route['outside_boundary'],
                  'unaccounted': route['total'] - route['covered'] - route['deferred'] - route['outside_boundary'],
                  'unprepared': route['unprepared'],
                  'prepared': sum(row['status'] == 'prepared' for row in route['items']),
                  'presented': sum(row['status'] == 'presented' for row in route['items']),
                  'percent': _percent(route['covered'], active_total), 'status': data.get('status')}
        return result, [(bid, get(state, 'block', bid)) for bid, block in blocks if not block.get('route_item_id')]
    total = len(blocks)
    active_total = total - counts['outside_active_lesson_boundary']
    result = {'id': identity, 'unit': 'adopted_blocks', 'total': total,
              'covered': counts['covered'], 'deferred': counts['explicitly_deferred'],
              'outside_boundary': counts['outside_active_lesson_boundary'],
              'unaccounted': total - sum(counts.values()),
              'percent': _percent(counts['covered'], active_total), 'status': data.get('status')}
    return result, blocks


def _task_progress(state, activity):
    cursor = get(state, 'cursor', activity['id'], False) or {}
    mapping = cursor.get('cloud_anchor', {}).get('mapping', {})
    if activity['unit'] in {'adopted_blocks', 'route_items'}:
        completed = activity['covered']
        total = activity['total'] - activity['outside_boundary']
    elif activity['unit'] == 'source_problems':
        completed, total = activity['assessed'], activity['total']
    else:
        completed, total = None, None
    return {'unit': activity['unit'], 'completed': completed, 'total': total or None,
            'percent': activity['percent'], 'position': cursor.get('position'),
            'block_id': cursor.get('block_id') or mapping.get('block_id'),
            'problem_id': cursor.get('problem_id') or mapping.get('problem_id')}


def _pdf_position(state, activity_id, activity):
    cursor = get(state, 'cursor', activity_id, False) or {}
    block = get(state, 'block', cursor['block_id'], False) if cursor.get('block_id') else None
    current = []
    seen = set()
    for ref in (block or {}).get('source_refs', []):
        page = get(state, 'page', ref['page_id'], False) if ref.get('page_id') else None
        if not page:
            continue
        identity = (page.get('source_id'), page.get('pdf_page_index'))
        if identity in seen:
            continue
        seen.add(identity)
        current.append({'source_id': identity[0], 'pdf_page_index': identity[1],
                        'printed_page_label': page.get('printed_page_label')})
    scope_id = activity.get('scope_id')
    scope = get(state, 'scope', scope_id, False) if scope_id else None
    pages = {}
    for page_id in (scope or {}).get('page_ids', []):
        page = get(state, 'page', page_id, False)
        if page and type(page.get('pdf_page_index')) is int:
            pages.setdefault(page['source_id'], set()).add(page['pdf_page_index'])
    ranges = [{'source_id': source, 'first_pdf_page': min(indices), 'last_pdf_page': max(indices),
               'selected_page_count': len(indices)} for source, indices in sorted(pages.items())]
    return {'current': current, 'scope_id': scope_id, 'scope_ranges': ranges}


def course_progress(state, course_id, activity_id=None):
    """One snapshot, shared close basis; no writes or inferred course denominator.

    Activity percent describes coverage/assessment, never mastery or a permission
    to close. Deferred blocks remain separate even when close reconciliation is
    complete. PDF bounds are positions of selected pages, not covered intervals.
    """
    # This read-only summary is bound to revision, not a mutation template.
    # Do not turn every historical coverage item into a recovery request's
    # expected-version dependency through a tracking dict owned by its caller.
    state = {**state, 'objects': dict(state['objects'])}
    course = get(state, 'course', course_id)
    activity_id = activity_id or course.get('current_activity_id')
    activities = {identity: data for identity, data in _rows(state, 'activity')
                  if data.get('course_id') == course_id and not data.get('retired')}
    all_blocks = {}
    selected = None
    unresolved = []
    for identity, activity in activities.items():
        if identity != activity_id and activity.get('activity_type') == 'exercise':
            continue  # Historical exercise assessments do not contribute block coverage.
        try:
            summary, blocks = _activity(state, identity, activity)
        except DomainError as error:
            # A damaged historical link remains visible to maintenance. It does
            # not block recovery of an unrelated healthy activity or fabricate
            # coverage from a block belonging to someone else.
            unresolved.append({'activity_id': identity, 'code': error.code})
            summary, blocks = {'id': identity, 'unit': 'unknown', 'percent': None,
                               'status': activity.get('status'), 'integrity': 'unresolved'}, []
        all_blocks.update(blocks)
        if identity == activity_id:
            selected = summary
    if selected and course.get('course_type', 'mastery') == 'mastery':
        selected['task_progress'] = _task_progress(state, selected)
    completed_segments = {data.get('segment_id') for _, data in _rows(state, 'learning_segment')
                          if data.get('course_id') == course_id and data.get('completed_at')}
    completed_segments.discard(None)
    structure = get(state, 'learning_structure', course_id, False) or {}
    basis = structure.get('progress_basis') or {}
    segments = structure.get('segments', [])
    segment_ids = [segment.get('segment_id') for segment in segments]
    denominator = basis.get('segment_ids')
    confirmation = basis.get('student_confirmation')
    structure_version = (state['objects'].get(f'learning_structure/{course_id}') or {}).get('version', 0)
    confirmed = (basis.get('scope') == 'whole_course' and basis.get('unit') == 'segment'
                 and isinstance(denominator, list) and bool(denominator)
                 and all(isinstance(value, str) and value for value in denominator)
                 and len(set(denominator)) == len(denominator)
                 and set(denominator) == set(segment_ids)
                 and basis.get('segments_sha256') == digest(segments)
                 and type(basis.get('structure_version')) is int
                 and 0 < basis['structure_version'] <= structure_version
                 and isinstance(confirmation, dict) and confirmation.get('role') == 'student'
                 and all(isinstance(confirmation.get(key), str) and confirmation[key].strip()
                         for key in ('source', 'text')))
    counts = {'covered_blocks': sum(data.get('coverage') == 'covered' for data in all_blocks.values()),
              'adopted_blocks': len(all_blocks), 'completed_segments': len(completed_segments),
              'completed_activities': sum(data.get('status') == 'completed' for data in activities.values()),
              'confirmed_checkpoints': sum(data.get('status') == 'confirmed' and
                  (data.get('course_id') == course_id or data.get('activity_id') in activities)
                  for _, data in _rows(state, 'checkpoint')),
              'completion_records': sum(data.get('course_id') == course_id for _, data in _rows(state, 'completion'))}
    done = len(completed_segments & set(denominator)) if confirmed else None
    overall = {'id': course_id, 'status': course.get('status'), 'cumulative': counts,
               'coverage_complete': not unresolved, 'unresolved_activities': unresolved,
               'unit': 'segment' if confirmed else None, 'completed': done,
               'total': len(denominator) if confirmed else None,
               'percent': _percent(done, len(denominator)) if confirmed else None,
               'basis_version': basis.get('structure_version') if confirmed else None}
    physical = _pdf_position(state, activity_id, activities[activity_id]) if activity_id in activities else {
        'current': [], 'scope_id': None, 'scope_ranges': []}
    return deepcopy({'schema_version': 1, 'revision': state['revision'],
                     'pdf_position': physical, 'activity': selected, 'course': overall})


def progress_markdown(progress, language='en'):
    """Readable three-track summary; distinct facts keep distinct labels."""
    zh = language == 'zh'
    choose = lambda cn, en: cn if zh else en
    unknown = choose('未知', 'unknown')
    physical, activity, course = progress['pdf_position'], progress['activity'], progress['course']
    pages = ', '.join(str(row['pdf_page_index']) +
                      (choose('（书内 ', ' (printed ') + str(row['printed_page_label']) + ')'
                       if row.get('printed_page_label') is not None else '')
                      for row in physical['current']) or unknown
    scope = '; '.join(f"{row['first_pdf_page']}–{row['last_pdf_page']} " +
                      choose(f"（选定 {row['selected_page_count']} 页）", f"({row['selected_page_count']} selected)")
                      for row in physical['scope_ranges']) or unknown
    rows = [choose('PDF 物理页：', 'Physical PDF pages: ') + pages,
            choose('当前范围：', 'Current scope: ') + scope]
    if activity:
        task = activity.get('task_progress')
        if activity['unit'] in {'adopted_blocks', 'route_items'}:
            rows.append(choose('活动覆盖：', 'Activity coverage: ') +
                        choose(f"已覆盖 {activity['covered']}；暂缓 {activity['deferred']}；范围外 {activity['outside_boundary']}；未交代 {activity['unaccounted']}",
                               f"covered {activity['covered']}; deferred {activity['deferred']}; outside boundary {activity['outside_boundary']}; unaccounted {activity['unaccounted']}"))
            if activity['unit'] == 'route_items':
                rows.append(choose(f"逐段准备：尚未备课 {activity['unprepared']}；已备待讲 {activity['prepared']}；已讲待确认 {activity['presented']}",
                                   f"Segment preparation: not prepared {activity['unprepared']}; prepared {activity['prepared']}; presented, awaiting confirmation {activity['presented']}"))
        elif activity['unit'] == 'source_problems' and not task:
            rows.append(choose('活动答评：', 'Activity assessment: ') +
                        f"{activity['assessed']} / {activity['total'] if activity['total'] is not None else unknown}")
        elif activity['unit'] != 'source_problems':
            rows.append(choose('活动覆盖依据待核', 'Activity coverage basis needs review'))
        if task:
            amount = (f"{task['completed']} / {task['total']} ({task['percent']}%)" if task['total'] is not None
                      else choose('活动范围未确定', 'Activity scope undetermined'))
            position = task['position'] or task['block_id'] or task['problem_id'] or unknown
            label = (choose('答评任务进度：', 'Assessment task progress: ') if task['unit'] == 'source_problems'
                     else choose('任务进度：', 'Task progress: '))
            rows.append(label + amount +
                        choose(' · 当前位置：', ' · Current position: ') + str(position))
    amount = (f"{course['completed']} / {course['total']} ({course['percent']}%)" if course['total'] else
              choose('未确认全课分母；完成率未知', 'Whole-course denominator unconfirmed; percentage unknown'))
    rows.append(choose('课程分段进度：', 'Course segment progress: ') + amount)
    counts = course['cumulative']
    rows.append(choose(f"累计：已覆盖 {counts['covered_blocks']} 块，已完成 {counts['completed_segments']} 段、{counts['completed_activities']} 个活动。",
                       f"Cumulative: {counts['covered_blocks']} covered blocks, {counts['completed_segments']} completed segments, {counts['completed_activities']} completed activities."))
    if not course['coverage_complete']:
        rows.append(choose('历史活动覆盖依据不完整，累计覆盖只含可核部分。',
                           'Historical activity coverage is incomplete; cumulative coverage includes only verified links.'))
    return '\n'.join('- ' + row for row in rows) + '\n\n'
