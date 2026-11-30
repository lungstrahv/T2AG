"""Metadata-only resource and legacy-file catalogs for the instance reading surface."""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
from t2ag_next.projections.ar_sidecar import is_valid_ar_sidecar_relpath, scan_ar_sidecars
from t2ag_next.projections.view_locale import domain_guide, encode_md_link_target, localized, translate as _t, path as _p

_PROVENANCE_FIELDS = ('source_namespace', 'snapshot_id', 'blob_sha256')


def is_preserved_user_sidecar(rel_path, *, state=None):
    """Return True iff rel_path is a contracted user sidecar (e.g. AR-NNNN.annotation.md) that notebook refresh must never delete or overwrite."""
    return is_valid_ar_sidecar_relpath(rel_path, state=state)


def preserved_user_sidecars(instance_root, state, *, language=None):
    """Return valid preserved user sidecars keyed by entity ID without mutating state."""
    return scan_ar_sidecars(instance_root, state, language=language)['valid']


def _text(value):
    return (
        str(value if value is not None else '')
        .replace('&', '&amp;')
        .replace('<', '&lt;')
        .replace('>', '&gt;')
        .replace('|', '&#124;')
        .replace('\r', '')
        .replace('\n', '<br>')
        .replace('[', '【')
        .replace(']', '】')
        .replace('`', '&#96;')
    )


def _filename(title, identity):
    stem = re.sub(r'[^\w\-]+', '-', str(title), flags=re.UNICODE).strip('-_')[:70] or 'resource'
    return 'source-' + stem + '-' + hashlib.sha256(str(identity).encode('utf-8')).hexdigest()[:10]


def _group_name(label, identity):
    """Readable stable group name, including for case-distinct identifiers."""
    stem = re.sub(r'[^\w\-]+', '-', str(label), flags=re.UNICODE).strip('-_')[:70] or 'group'
    return stem + '-' + hashlib.sha256(str(identity).encode('utf-8')).hexdigest()[:10]


def _link(label, target, page):
    return '[' + _text(label) + '](' + encode_md_link_target(target, page) + ')'


def _footer():
    # No revision in page text (a page changes only when its content does); legacy-map.json keeps it as machine metadata.
    return '\n---\n\n' + _t('> 派生目录 · 可重新生成。仅核对元数据及文件存在性，未全量校验原件内容。') + '\n'


def _references(value, field='data'):
    if isinstance(value, dict):
        if isinstance(value.get('legacy_path'), str):
            yield value['legacy_path'], field + '.legacy_path', {
                name: value[name] for name in _PROVENANCE_FIELDS if name in value}
        for name, item in value.items():
            yield from _references(item, field + '.' + str(name))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _references(item, f'{field}[{index}]')


@localized()
def build_files(store, state, view_paths, *, view_root=None, resource_dir='resources', history_dir='history',
                original_view_paths=None, language=None, layout_language=None):
    """Return relative UTF-8 text files without reading blobs or changing any state.

    ``store.root`` is the logical instance; ``store.path`` is its physical store.
    ``view_paths`` and returned filenames are relative to ``view_root`` (the
    logical root by default). JSON blob paths stay relative to the instance root.
    Object references describe provenance only, never semantic coverage.
    ``original_view_paths`` is keyed by legacy-file object ID, not old path:
    separately retained snapshots may share one old path.
    """
    root = Path(store.root)
    physical = Path(store.path)
    reading_root = Path(view_root) if view_root is not None else root
    for directory in (resource_dir, history_dir):
        if (not directory or '\\' in directory or ':' in directory or PurePosixPath(directory).is_absolute()
                or any(part in {'', '.', '..'} for part in directory.split('/'))):
            raise ValueError('Catalog directories must be relative paths without traversal.')
    resource_home = resource_dir + '/README.md'
    history_home = history_dir + '/README.md'
    revision = state['revision']
    objects = sorted(state['objects'].values(), key=lambda e: (e['kind'], e['id']))
    files = {}
    original_view_paths = original_view_paths or {}

    def blob_info(sha):
        if not isinstance(sha, str) or not re.fullmatch(r'[0-9a-f]{64}', sha):
            return None, False
        path = physical / 'blobs' / sha
        return os.path.relpath(path, root).replace('\\', '/'), path.is_file()

    def blob_link(blob_path, page):
        # A legacy flat notebook lives under derived/notebook, whereas the
        # organized reading surface lives at the logical root. Keep machine
        # metadata rooted at the instance while resolving display links here.
        target = os.path.relpath(root / blob_path, reading_root).replace('\\', '/')
        return _link(blob_path, target, page)

    originals = defaultdict(list)
    for obj in objects:
        if obj['kind'] == 'legacy_file':
            originals[obj['data'].get('legacy_path')].append(obj)
    reverse = defaultdict(dict)
    unresolved = defaultdict(list)
    for obj in objects:
        if obj['kind'] == 'legacy_file':
            continue
        for old_path, field, provenance in _references(obj['data']):
            identity = (obj['kind'], obj['id'])
            base = {
                'kind': obj['kind'], 'id': obj['id'], 'version': obj.get('version'),
                'view_path': view_paths.get(identity)}
            candidates = [candidate for candidate in originals.get(old_path, [])
                          if all(candidate['data'].get(name) == value for name, value in provenance.items())]
            if len(candidates) != 1:
                unresolved[old_path].append({**base, 'legacy_path': old_path,
                    'reference_fields': [field], 'provided_provenance': provenance,
                    'reason': 'multiple_source_candidates' if len(candidates) > 1 else 'no_matching_source',
                    'candidate_legacy_object_ids': [candidate['id'] for candidate in candidates]})
                continue
            record = reverse[candidates[0]['id']].setdefault(identity, {
                **base, 'reference_fields': [], 'reference_matches': []})
            record['reference_fields'].append(field)
            record['reference_matches'].append({'field': field, 'provided_provenance': provenance,
                'basis': 'provided_provenance_unique' if provenance else 'path_only_unique'})

    resource_index = _t('# 教材与资源\n\n') + domain_guide('70_资料')
    resource_index += _t('具名页连接资源身份与保留证据；未复制或执行原件。导出须显式执行 evidence 命令。\n\n')
    resource_groups = defaultdict(list)
    group_guide_keys = {}
    course_objects = {obj['id']: obj['data'] for obj in objects if obj['kind'] == 'course'}
    for obj in objects:
        if obj['kind'] != 'source':
            continue
        data, identity = obj['data'], obj['id']
        title = data.get('title') or identity
        name = _filename(title, identity)
        sha = data.get('blob_sha256') or data.get('legacy', {}).get('blob_sha256')
        blob_path, exists = blob_info(sha)
        course_ids = set(data.get('course_ids') or [])
        if data.get('course_id'):
            course_ids.add(data['course_id'])
        course_ids.update(o['id'] for o in objects if o['kind'] == 'course' and identity in o['data'].get('source_ids', []))
        if len(course_ids) == 1:
            course_id = next(iter(course_ids))
            course_title = course_objects.get(course_id, {}).get('title') or course_id
            label = _t('课程 · ') + course_title + _t('（') + course_id + _t('）')
            group = _p('课程_') + _group_name(course_id + '_' + course_title, course_id)
            guide_key = '70_资料/课程_*'
        elif course_ids:
            label = _t('共享资料')
            group = _p('共享资料')
            guide_key = '70_资料/共享资料'
        else:
            label = _t('未归属资料')
            group = _p('未归属资料')
            guide_key = '70_资料/未归属资料'
        group_home = resource_dir + '/' + group + '/README.md'
        group_guide_keys[group_home] = guide_key
        page = resource_dir + '/' + group + '/' + name + '.md'
        courses = [_link(c, view_paths[('course', c)], page) if ('course', c) in view_paths else _text(c) for c in sorted(course_ids)]
        ext_raw = str(data.get('format') or '').lower().lstrip('.')
        old_name = str(data.get('legacy', {}).get('legacy_path') or '')
        old_extension = PurePosixPath(old_name).suffix.lstrip('.').lower()
        fmt_display = ext_raw or old_extension or '—'
        body = '# ' + _text(title) + '\n\n'
        body += _t('- 稳定 source id：') + f'{_text(identity)}' + _t('\n- 关联课程：') + (_t('、').join(courses) or _t('未登记')) + '\n'
        body += _t('- 原件 SHA-256：') + _text(sha or _t('未登记')) + '\n'
        body += _t('- 保留证据位置：') + (blob_link(blob_path, page) if blob_path else _t('未登记或无有效内容标识')) + '\n'
        body += _t('- 文件存在：') + (_t('是') if exists else _t('否或未登记')) + '\n\n'
        if blob_path:
            extension = old_extension if old_extension else ext_raw
            extension = extension if re.fullmatch(r'[a-z0-9]{1,12}', extension) else 'bin'
            body += _t('从已安装运行时执行，显式传入此实例；输出使用新的具名文件路径：\n\n')
            body += f'```text\npython -m t2ag_next --instance "{root}" evidence {sha} --output "{name}.{extension}"\n```\n\n'
        body += _t('原件保留不等于本会话已经读过教材，也不代表课程掌握或现行功能已验收。\n\n')
        body += _link(label, group_home, page) + ' · ' + _link(_t('资源目录'), resource_home, page) + '\n' + _footer()
        files[page] = body
        resource_groups[(group_home, label)].append((page, title, fmt_display, exists, sha))
    resource_index += _t('单课资料按已登记课程关系归属；多课资料只保留一个共享入口；未登记关系的资料留在未归属，不从文件名推断书籍或课程。\n\n')
    if resource_groups:
        resource_index += _t('| 资料分组 | 资料数量 | 目录入口 |\n') + '|---|---|---|\n'
    for (page, label), rows in sorted(resource_groups.items()):
        body = '# ' + _text(label) + '\n\n' + domain_guide(group_guide_keys[page])
        body += _link(_t('全部资料'), resource_home, page) + '\n\n'
        body += _t('| 资料名称 | 类型 | 本地原件 | 短指纹 | 详情与核验页 |\n') + '|---|---|---|---|---|\n'
        for target, title, fmt_display, exists, sha in rows:
            short_sha = f'`{sha[:10]}`' if isinstance(sha, str) and len(sha) >= 10 else '—'
            exists_label = _t('是') if exists else _t('否或未登记')
            fmt_cell = f'`{_text(fmt_display)}`' if fmt_display != '—' else '—'
            body += (
                f'| {_link(title, target, page)} | {fmt_cell} | {exists_label} '
                f'| {short_sha} | {_link(_t("查看详情与导出命令"), target, page)} |\n'
            )
        files[page] = body + _footer()
        resource_index += f'| {_text(label)} | {len(rows)}' + _t(' 项资料') + f' | {_link(label, page, resource_home)} |\n'
    if not resource_groups:
        resource_index += _t('暂无已登记内容。\n')
    files[resource_home] = resource_index + _footer()

    records = []
    groups = defaultdict(list)
    metadata_fields = ('legacy_path', 'source_namespace', 'snapshot_id', 'blob_sha256', 'bytes', 'classification', 'authority', 'preservation_role')
    for obj in objects:
        if obj['kind'] != 'legacy_file':
            continue
        data = obj['data']
        record = {field: data.get(field) for field in metadata_fields}
        path = record['legacy_path']
        record['legacy_object_id'] = obj['id']
        record['original_view_path'] = original_view_paths.get(obj['id'])
        record['blob_path'], record['blob_exists'] = blob_info(record['blob_sha256'])
        record['object_references'] = list(reverse.get(obj['id'], {}).values())
        record['path_reference_unresolved'] = unresolved.get(path, [])
        record['mapping_status'] = 'provenance_references_present' if record['object_references'] else 'original_preserved_only'
        records.append(record)
        parts = PurePosixPath(path or '').parts
        group = 'main/' + parts[1] if len(parts) > 1 and parts[0] == 'main' else (parts[0] if len(parts) > 1 else _p('根目录文件'))
        if group == 'main/40_course' and len(parts) > 2:
            group += '/' + parts[2]
        groups[group].append(record)

    files[history_dir + '/legacy-map.json'] = json.dumps({
        'schema': 't2ag.legacy-file-map.v1', 'revision': revision,
        'path_bases': {'blob_path': 'instance_root', 'object_references.view_path': 'view_root',
                       'path_reference_unresolved.view_path': 'view_root', 'original_view_path': 'view_root'},
        'view_root': os.path.relpath(reading_root, root).replace('\\', '/'),
        'verification': 'metadata_and_file_existence_only',
        'meaning': 'Preserved originals and provenance references do not establish current functional parity.',
        'path_reference_unresolved': [ref for refs in unresolved.values() for ref in refs],
        'files': records}, ensure_ascii=False, indent=2) + '\n'
    history = _t('# 旧版迁移档案与来源对应\n\n') + domain_guide('_旧版迁移档案')
    history += _t('用于查阅迁入原件和旧路径对应；不是完整备份，日常课堂记录仍归各自课程。\n\n')
    explanation = (_t('每条旧文件均保留登记；结构化对象引用仅说明来源关系。**原文保留不等于当前功能已接通；仅原件保留也不等于功能遗漏。**引用按同节点已提供的来源命名空间、快照及 SHA 匹配；仅路径唯一时标 path_only_unique，无法消歧的路径引用单独标记，不算精确来源。\n\n'))
    history += explanation
    history += _link(_t('完整机器映射表'), history_dir + '/legacy-map.json', history_home) + ' · ' + f'{len(records)}' + _t(' 个旧文件\n\n')
    course_tables = []
    history_rows = []
    for group, rows in sorted(groups.items()):
        group_label = _t('根目录文件') if group == _p('根目录文件') else group
        course_group = group.startswith('main/40_course/')
        if course_group:
            course_id = group.removeprefix('main/40_course/')
            page = history_dir + '/main-40_course/' + _group_name(course_id, course_id) + '.md'
        else:
            group_stem = re.sub(r'[^\w-]+', '-', group).strip('-')
            # main domains already have numbered, stable old path names. Other
            # roots need a suffix to avoid aliases after filename sanitizing.
            if not group.startswith('main/'):
                group_stem = _group_name(group, group)
            page = history_dir + '/' + group_stem + '.md'
        body = '# ' + _text(group_label) + _t(' 对应表\n\n') + explanation
        body += _t('| 旧路径 | namespace / snapshot | SHA-256 / 字节 | 分类 / authority | 保留证据位置 | 对象来源引用 / 当前页 |\n')
        body += '|---|---|---|---|---|---|\n'
        for row in rows:
            references = []
            for ref in row['object_references']:
                label = ref['kind'] + '/' + ref['id'] + ' @v' + str(ref['version'])
                rendered = _link(label, ref['view_path'], page) if ref['view_path'] else _text(label)
                bases = ', '.join(sorted({match['basis'] for match in ref['reference_matches']}))
                references.append(rendered + '<br>' + _text(', '.join(ref['reference_fields'])) + '<br>' + _text(bases))
            if not references:
                references.append(_t('仅原件保留；无已消歧对象来源引用（不等于功能遗漏）'))
            for ref in row['path_reference_unresolved']:
                label = ref['kind'] + '/' + ref['id']
                rendered = _link(label, ref['view_path'], page) if ref['view_path'] else _text(label)
                references.append(_t('未消歧路径引用（非精确来源）：') + rendered + '<br>'
                                  + _text(', '.join(ref['reference_fields'])) + '<br>' + _text(ref['reason']))
            blob = blob_link(row['blob_path'], page) if row['blob_path'] else _t('无有效内容标识')
            blob += '<br>' + (_t('存在（未全量哈希）') if row['blob_exists'] else _t('未找到'))
            old_path = _text(row['legacy_path'])
            if row['original_view_path']:
                old_path += '<br>' + _link(_t('阅读保留原件'), row['original_view_path'], page)
            if row['preservation_role'] == 'post_import_snapshot':
                old_path += _t('<br>补存历史快照（不替换当前进度）')
            cells = [old_path, _text(row['source_namespace']) + '<br>' + _text(row['snapshot_id']),
                     _text(row['blob_sha256']) + '<br>' + _text(row['bytes']),
                     _text(row['classification']) + '<br>' + _text(row['authority']), blob,
                     '<br><br>'.join(references)]
            body += '| ' + ' | '.join(cells) + ' |\n'
        body += '\n' + _link(_t('历史目录'), history_home, page) + '\n' + _footer()
        files[page] = body
        if course_group:
            course_tables.append((group, page, len(rows)))
        else:
            history_rows.append((group_label, page, len(rows)))
    if course_tables:
        page = history_dir + '/main-40_course/README.md'
        body = _t('# 课程历史来源对应\n\n') + domain_guide('_旧版迁移档案/main-40_course') + explanation
        body += _t('按原件实际旧路径中的课程分表；旧课程归属不是当前进度或资料身份的推断。\n\n')
        body += _t('| 课程代号（旧路径） | 旧文件数 | 对应表入口 |\n') + '|---|---|---|\n'
        for group, target, count in course_tables:
            short_course = group.removeprefix('main/40_course/')
            body += f'| `{_text(short_course)}` | {count}' + _t(' 个文件') + f' | {_link(short_course, target, page)} |\n'
        files[page] = body + '\n' + _link(_t('历史目录'), history_home, page) + '\n' + _footer()
        history_rows.append((_t('main/40_course · 按课程'), page, sum(count for _, _, count in course_tables)))
    if history_rows:
        history += _t('| 来源分组 | 旧文件数 | 对应表入口 |\n') + '|---|---|---|\n'
        for group_label, target, count in history_rows:
            history += f'| {_text(group_label)} | {count}' + _t(' 个文件') + f' | {_link(group_label, target, history_home)} |\n'
    files[history_home] = history + _footer()
    return files
