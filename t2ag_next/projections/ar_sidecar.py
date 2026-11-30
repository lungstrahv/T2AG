"""Validated AR long-form Markdown sidecar scanner and protected writer (P-0091)."""
from __future__ import annotations

from collections.abc import Mapping
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
from types import SimpleNamespace

from t2ag_next.core.journal import Journal
from t2ag_next.core.localization import resolve_language
from t2ag_next.core.model import DomainError, get, require

AR_ANNOTATION_RE = re.compile(r'^AR-\d{4}\.annotation\.md$')
AR_ID_RE = re.compile(r'^AR-\d{4}$')
AR_DIR_RE = re.compile(r'^(AR-\d{4})(?:_.*)?$')

AR_DOMAIN_ROOTS = ('10_学生/活动记录_AR', '10_student/activity_records_AR')
_AR_SUBTYPES = {
    '10_学生/活动记录_AR': '阅读',
    '10_student/activity_records_AR': 'reading',
}
_AR_RECORDS_DIRS = frozenset({'记录', 'records'})
_AR_MONTHLY_FILE_RE = re.compile(r'^(?:\d{4}-\d{2}|未标日期|undated)\.md$')


def _is_linked(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        return bool(path.exists() and (getattr(path.lstat(), 'st_file_attributes', 0) & 0x400))
    except OSError:
        return True


def _safe_rel_posix(rel_path: str | PurePosixPath | Path) -> str | None:
    if isinstance(rel_path, Path):
        if rel_path.is_absolute():
            return None
        raw = rel_path.as_posix()
    elif isinstance(rel_path, PurePosixPath):
        if rel_path.is_absolute():
            return None
        raw = rel_path.as_posix()
    elif isinstance(rel_path, str):
        raw = rel_path
    else:
        return None
    if not raw or raw.startswith('/') or ':' in raw or '\\' in raw or '\x00' in raw:
        return None
    parts = raw.split('/')
    if any(part in {'', '.', '..'} for part in parts):
        return None
    return raw


def parse_ar_sidecar_relpath(rel_path: str | PurePosixPath | Path, *, state: Mapping | None = None) -> dict:
    """Validate relative path structure, folder-to-ID match, and optional state registration."""
    rel_posix = _safe_rel_posix(rel_path)
    if rel_posix is None:
        return {'ok': False, 'ar_id': None, 'path': None, 'reason': 'unsafe_path'}
    parts = rel_posix.split('/')
    root_prefix = '/'.join(parts[:2]) if len(parts) >= 2 else ''
    if root_prefix not in _AR_SUBTYPES:
        return {'ok': False, 'ar_id': None, 'path': rel_posix, 'reason': 'outside_ar_domain'}
    filename = parts[-1]
    if not AR_ANNOTATION_RE.fullmatch(filename):
        return {'ok': False, 'ar_id': None, 'path': rel_posix, 'reason': 'invalid_filename'}
    file_ar_id = filename[:7]
    rest = parts[2:-1]
    subtype = _AR_SUBTYPES[root_prefix]
    if not (len(rest) == 1 or (len(rest) == 2 and rest[0] == subtype)):
        return {'ok': False, 'ar_id': file_ar_id, 'path': rel_posix, 'reason': 'invalid_parent_depth'}
    parent_dir = rest[-1]
    dir_match = AR_DIR_RE.fullmatch(parent_dir)
    if dir_match is None:
        return {'ok': False, 'ar_id': file_ar_id, 'path': rel_posix, 'reason': 'invalid_parent_dir'}
    dir_ar_id = dir_match.group(1)
    if dir_ar_id != file_ar_id:
        return {'ok': False, 'ar_id': file_ar_id, 'path': rel_posix, 'reason': 'id_mismatch'}
    if state is not None:
        objects = state.get('objects', {}) if isinstance(state, Mapping) else {}
        obj = objects.get(f'reading/{file_ar_id}') if isinstance(objects, Mapping) else None
        if not isinstance(obj, Mapping) or obj.get('kind') != 'reading':
            return {'ok': False, 'ar_id': file_ar_id, 'path': rel_posix, 'reason': 'unregistered_reading'}
    return {'ok': True, 'ar_id': file_ar_id, 'path': rel_posix, 'reason': None}


def is_valid_ar_sidecar_relpath(rel_path: str | PurePosixPath | Path, *, state: Mapping | None = None) -> bool:
    """Return True iff rel_path is a valid AR-NNNN.annotation.md sidecar path."""
    return bool(parse_ar_sidecar_relpath(rel_path, state=state)['ok'])


def _is_managed_ar_view(rel_posix: str) -> bool:
    parts = rel_posix.split('/')
    if len(parts) < 3:
        return False
    root_prefix = '/'.join(parts[:2])
    subtype = _AR_SUBTYPES.get(root_prefix)
    if subtype is None:
        return False
    tail = parts[2:]
    if tail == ['README.md']:
        return True
    if tail == [subtype, 'README.md']:
        return True
    if len(tail) == 2 and tail[1] == 'README.md' and tail[0] != subtype:
        return True
    if len(tail) == 3 and tail[0] == subtype and tail[2] == 'README.md':
        return True
    if len(tail) == 3 and tail[1] in _AR_RECORDS_DIRS and _AR_MONTHLY_FILE_RE.fullmatch(tail[2]):
        return True
    if len(tail) == 4 and tail[0] == subtype and tail[2] in _AR_RECORDS_DIRS and _AR_MONTHLY_FILE_RE.fullmatch(tail[3]):
        return True
    return False


def _finding_message(reason: str, rel_posix: str, ar_id: str | None, lang: str) -> str:
    if lang == 'zh':
        messages = {
            'invalid_filename': f'非法的 AR 附属文件命名（仅允许 AR-NNNN.annotation.md）：{rel_posix}',
            'invalid_parent_depth': f'AR 注解文件必须直接置于对应 AR-NNNN_* 目录内：{rel_posix}',
            'invalid_parent_dir': f'AR 注解文件所在目录未匹配 AR-NNNN_* 命名规范：{rel_posix}',
            'id_mismatch': f'AR 注解文件前缀 ID 与所属目录不一致：{rel_posix}',
            'unregistered_reading': f'孤儿 AR 注解文件：reading/{ar_id} 未在账本状态中登记：{rel_posix}',
            'linked_path': f'禁止读取或写入符号链接/重解析点路径下的 AR 文件：{rel_posix}',
            'outside_ar_domain': f'AR 注解文件位于合法 AR 目录之外：{rel_posix}',
            'unsafe_path': f'非法的 AR 相对路径：{rel_posix}',
        }
    else:
        messages = {
            'invalid_filename': f'Invalid AR sidecar filename (expected AR-NNNN.annotation.md): {rel_posix}',
            'invalid_parent_depth': f'AR annotation sidecar must reside directly inside its AR-NNNN_* folder: {rel_posix}',
            'invalid_parent_dir': f'Parent folder does not match AR-NNNN_* naming rule: {rel_posix}',
            'id_mismatch': f'AR annotation sidecar ID does not match parent AR folder ID: {rel_posix}',
            'unregistered_reading': f'Orphan AR sidecar: reading/{ar_id} is not registered in state: {rel_posix}',
            'linked_path': f'Refusing linked or reparse path inside AR directory: {rel_posix}',
            'outside_ar_domain': f'AR sidecar is outside legal AR roots: {rel_posix}',
            'unsafe_path': f'Unsafe AR relative path: {rel_posix}',
        }
    return messages.get(reason, f'Invalid AR sidecar ({reason}): {rel_posix}')


def _resolve_view_root(instance_root: Path) -> Path:
    if (instance_root / '_store').exists() or (instance_root / '10_学生').exists() or (instance_root / '10_student').exists():
        return instance_root
    derived = instance_root / 'derived' / 'notebook'
    if derived.exists():
        return derived
    return instance_root


def _walk_ar_files(base_dir: Path, view_root: Path, findings: list[dict], lang: str):
    if _is_linked(base_dir):
        rel_posix = base_dir.relative_to(view_root).as_posix()
        findings.append({
            'code': 'AR_SIDECAR_INVALID',
            'status': 'FAIL',
            'path': rel_posix,
            'message': _finding_message('linked_path', rel_posix, None, lang),
        })
        return
    if not base_dir.is_dir():
        return
    for entry in sorted(base_dir.iterdir(), key=lambda item: item.name):
        rel_posix = entry.relative_to(view_root).as_posix()
        if _is_linked(entry):
            findings.append({
                'code': 'AR_SIDECAR_INVALID',
                'status': 'FAIL',
                'path': rel_posix,
                'message': _finding_message('linked_path', rel_posix, None, lang),
            })
            continue
        if entry.is_dir():
            yield from _walk_ar_files(entry, view_root, findings, lang)
        elif entry.is_file():
            yield entry, rel_posix


def scan_ar_sidecars(instance_root: str | Path, state: Mapping | None, language: str | None = None) -> dict:
    """Read-only scan of AR directories for valid AR-NNNN.annotation.md sidecars and invalid leftovers."""
    root = Path(instance_root)
    safe_state = state if isinstance(state, Mapping) else {'objects': {}}
    lang = resolve_language(safe_state, language)['language']
    view_root = _resolve_view_root(root)
    valid: dict[str, list[dict]] = {}
    findings: list[dict] = []

    if not view_root.exists():
        return {'valid': valid, 'findings': findings}
    if _is_linked(view_root):
        findings.append({
            'code': 'AR_SIDECAR_INVALID',
            'status': 'FAIL',
            'path': '.',
            'message': _finding_message('linked_path', '.', None, lang),
        })
        return {'valid': valid, 'findings': findings}

    for ar_root_rel in AR_DOMAIN_ROOTS:
        top_dir = view_root / ar_root_rel.split('/')[0]
        if not top_dir.exists() and not top_dir.is_symlink():
            continue
        if _is_linked(top_dir):
            rel_posix = top_dir.relative_to(view_root).as_posix()
            findings.append({
                'code': 'AR_SIDECAR_INVALID',
                'status': 'FAIL',
                'path': rel_posix,
                'message': _finding_message('linked_path', rel_posix, None, lang),
            })
            continue
        ar_dir = view_root / ar_root_rel
        if not ar_dir.exists() and not ar_dir.is_symlink():
            continue
        for entry, rel_posix in _walk_ar_files(ar_dir, view_root, findings, lang):
            if _is_managed_ar_view(rel_posix):
                continue
            parsed = parse_ar_sidecar_relpath(rel_posix, state=safe_state)
            if parsed['ok']:
                raw = entry.read_bytes()
                valid.setdefault(parsed['ar_id'], []).append({
                    'path': rel_posix,
                    'name': entry.name,
                    'bytes': len(raw),
                    'sha256': hashlib.sha256(raw).hexdigest(),
                })
            else:
                findings.append({
                    'code': 'AR_SIDECAR_INVALID',
                    'status': 'FAIL',
                    'path': rel_posix,
                    'message': _finding_message(parsed['reason'], rel_posix, parsed['ar_id'], lang),
                })

    return {'valid': valid, 'findings': findings}


def write_ar_annotation(
    instance_root: str | Path,
    ar_id: str,
    content: str,
    *,
    language: str | None = None,
    overwrite: bool = False,
) -> dict:
    """Safely write <AR dir>/<ar_id>.annotation.md without touching the journal or symlinks."""
    if not isinstance(ar_id, str) or '/' in ar_id or '\\' in ar_id or '..' in ar_id or ':' in ar_id or '\x00' in ar_id:
        raise DomainError('AR_SIDECAR_INVALID', 'Invalid AR identifier for sidecar annotation.', {'ar_id': ar_id})
    require(bool(AR_ID_RE.fullmatch(ar_id)), 'AR_SIDECAR_INVALID',
            f'AR sidecar requires an AR-NNNN reading ID, got: {ar_id}', )
    require(isinstance(content, str), 'INVALID_PAYLOAD', 'AR annotation content must be a string.')

    root = Path(instance_root)
    for ancestor in (root, *root.parents):
        require(not ancestor.is_symlink() and not (ancestor.exists() and getattr(ancestor.lstat(), 'st_file_attributes', 0) & 0x400),
                'VIEW_PATH', 'Do not access AR sidecars through linked or reparse paths.')

    store = Journal(root)
    with store._lock():
        main_state = store._read_locked()[0]
        get(main_state, 'reading', ar_id)

        from t2ag_next.service.context import display_snapshot_locked
        from t2ag_next.projections.view_locale import notebook_root
        from t2ag_next.projections.views import notebook_paths

        state = display_snapshot_locked(store, main_state)
        reader = SimpleNamespace(
            root=store.root,
            path=store.path,
            read_blob=lambda sha: store._verify_blob(sha, return_bytes=True),
        )
        paths = notebook_paths(reader, state)
        require(('reading', ar_id) in paths, 'NOT_FOUND', f'Missing reading path for {ar_id}.')
        ar_dir_rel = PurePosixPath(paths[('reading', ar_id)]).parent.as_posix()
        sidecar_rel = f'{ar_dir_rel}/{ar_id}.annotation.md'
        parsed = parse_ar_sidecar_relpath(sidecar_rel, state=main_state)
        require(parsed['ok'], 'AR_SIDECAR_INVALID',
                f'Resolved AR sidecar path failed contract validation: {sidecar_rel}')

        view_root = notebook_root(store)
        target = view_root / sidecar_rel
        for path in (target, *target.parents):
            require(not path.is_symlink() and not (path.exists() and getattr(path.lstat(), 'st_file_attributes', 0) & 0x400),
                    'VIEW_PATH', 'Do not write AR sidecars through linked or reparse paths.')

        resolved_root = view_root.resolve()
        resolved_parent = target.parent.resolve() if target.parent.exists() else (view_root / ar_dir_rel).resolve()
        try:
            resolved_parent.relative_to(resolved_root)
        except ValueError as error:
            raise DomainError('AR_SIDECAR_INVALID', 'AR sidecar target escapes the instance reading root.') from error

        if target.exists():
            require(target.is_file(), 'AR_SIDECAR_INVALID', f'AR sidecar target is not a regular file: {sidecar_rel}')
            if not overwrite:
                raise DomainError(
                    'AR_SIDECAR_EXISTS',
                    f'AR annotation sidecar already exists: {sidecar_rel}',
                    {'ar_id': ar_id, 'path': sidecar_rel},
                )
            existed = True
        else:
            existed = False

        target.parent.mkdir(parents=True, exist_ok=True)
        for path in (target.parent, *target.parent.parents):
            require(not path.is_symlink() and not (path.exists() and getattr(path.lstat(), 'st_file_attributes', 0) & 0x400),
                    'VIEW_PATH', 'Do not write AR sidecars through linked or reparse paths.')

        raw_bytes = content.encode('utf-8')
        fd, temporary = tempfile.mkstemp(prefix='.ar-sidecar-', dir=target.parent)
        try:
            with os.fdopen(fd, 'wb') as handle:
                handle.write(raw_bytes)
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

        return {
            'ok': True,
            'ar_id': ar_id,
            'path': sidecar_rel,
            'absolute_path': str(target),
            'bytes': len(raw_bytes),
            'sha256': hashlib.sha256(raw_bytes).hexdigest(),
            'overwritten': existed,
            'authority': False,
            'display_language': resolve_language(main_state, language),
        }
