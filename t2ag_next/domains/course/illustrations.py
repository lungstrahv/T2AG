"""Source-owned teaching substitutes with retained TeX and HTML sources.

The planner performs no I/O, rendering or source scanning. Explicit export reads
retained sources and creates a new directory; it never overwrites the originals.
"""
from copy import deepcopy
import hashlib
from pathlib import Path
import re

from t2ag_next.core.model import fields, get, put, require
from t2ag_next.domains.common import _read, _provenance


ACTIONS = {'illustration.record'}
ENTITY_KINDS = {'illustration'}
FORMATS = ('tex', 'html')


def _text(value, name):
    require(isinstance(value, str) and bool(value.strip()) and '\0' not in value,
            'ILLUSTRATION_TEXT', f'{name} needs explicit nonempty text.')
    return value


def _format(state, request, value):
    require(isinstance(value, dict), 'ILLUSTRATION_FORMAT', 'Each source is a complete body or an immutable blob reference.')
    if 'body' in value:
        require(set(value) == {'body'}, 'ILLUSTRATION_FORMAT', 'Do not mix a body with another source identity.')
        body = _text(value['body'], 'format body')
        raw = body.encode('utf-8')
        return {'body': body, 'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}
    require(set(value) <= {'blob_ref', 'legacy_file_id'} and 'blob_ref' in value,
            'ILLUSTRATION_FORMAT', 'Use blob_ref plus optional exact legacy_file_id.')
    blob = value['blob_ref']
    require(isinstance(blob, dict) and set(blob) == {'sha256', 'bytes'}
            and isinstance(blob['sha256'], str) and re.fullmatch(r'[0-9a-f]{64}', blob['sha256'])
            and type(blob['bytes']) is int and blob['bytes'] > 0,
            'ILLUSTRATION_BLOB', 'Bind immutable source bytes with their SHA-256 and positive byte count.')
    result = {'blob_ref': deepcopy(blob)}
    if 'legacy_file_id' in value:
        old = _read(state, request, 'legacy_file', value['legacy_file_id'])
        require(old.get('blob_sha256') == blob['sha256'] and old.get('bytes') == blob['bytes'],
                'ILLUSTRATION_LEGACY', 'The selected archived source must match its complete retained bytes.')
        result['legacy_file_id'] = value['legacy_file_id']
    return result


def plan(state, request):
    require(request.get('action') == 'illustration.record', 'UNKNOWN_ACTION', 'Use illustration.record.')
    p = request['payload']; fields(p, 'id', 'source_id', 'label', 'source_refs', 'formats')
    require(not any(k in p for k in ('activity_id', 'lesson_id', 'course_id', 'scan_id')),
            'ILLUSTRATION_OWNER', 'An illustration belongs to a source document; lessons hold references only.')
    actor = _provenance(request)
    require(actor['role'] in {'teacher', 'system'}, 'TEACHER_REQUIRED', 'Retain the illustrator attribution.')
    source = _read(state, request, 'source', p['source_id'])
    _text(p['label'], 'figure label')
    page_index = p.get('pdf_page_index')
    if page_index is not None:
        require(type(page_index) is int and type(source.get('page_count')) is int and 1 <= page_index <= source['page_count'],
                'ILLUSTRATION_PAGE', 'Use the original document\'s one-based PDF page index.')
    refs = p['source_refs']
    require(isinstance(refs, list) and bool(refs), 'ILLUSTRATION_REFERENCES', 'Explain the actual source evidence for this teaching substitute.')
    for ref in refs:
        require(isinstance(ref, dict) and set(ref) == {'kind', 'id', 'note'}
                and ref['kind'] in {'source', 'page', 'legacy_file'}, 'ILLUSTRATION_REFERENCES', 'Use exact source/page/legacy_file identities and an explanatory note.')
        _text(ref['note'], 'source explanation')
        evidence = _read(state, request, ref['kind'], ref['id'])
        if ref['kind'] == 'source':
            require(ref['id'] == p['source_id'], 'ILLUSTRATION_SOURCE', 'Source evidence belongs to this document.')
        if ref['kind'] == 'page':
            require(evidence.get('source_id') == p['source_id'] and (page_index is None or evidence.get('pdf_page_index') == page_index),
                    'ILLUSTRATION_SOURCE', 'The page evidence belongs to the named document and page.')
    supplied = p['formats']
    require(isinstance(supplied, dict) and set(supplied) <= set(FORMATS),
            'ILLUSTRATION_FORMAT', 'Retain only TeX/TikZ and HTML/SVG sources; PDF is not an output.')
    formats = {name: _format(state, request, value) for name, value in supplied.items()}
    previous = get(state, 'illustration', p['id'], False)
    if previous is not None:
        previous = _read(state, request, 'illustration', p['id'])
        require(previous['status'] == 'draft', 'ILLUSTRATION_IMMUTABLE', 'A complete source pair is retained; corrections use a new illustration identity.')
        require(previous['source_id'] == p['source_id'] and previous.get('pdf_page_index') == page_index
                and previous['label'] == p['label'] and previous['source_refs'] == refs
                and p.get('name', previous['name']) == previous['name'], 'ILLUSTRATION_IDENTITY', 'Completing a draft retains its original document attribution.')
        require(all(name not in previous['formats'] or previous['formats'][name] == value for name, value in formats.items()),
                'ILLUSTRATION_IMMUTABLE', 'Add missing formats without replacing an already retained source.')
        formats = {**previous['formats'], **formats}
    missing = [name for name in FORMATS if name not in formats]
    status = p.get('status', 'draft' if missing else 'complete')
    require(status in {'draft', 'complete'} and (status != 'complete' or not missing),
            'ILLUSTRATION_INCOMPLETE', 'Both TeX and HTML are required for complete; keep missing items as an explicit draft.')
    name = p.get('name', previous['name'] if previous else 'illustration-' + hashlib.sha256(p['id'].encode()).hexdigest()[:12])
    require(isinstance(name, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,119}', name)
            and name.upper() not in {'CON', 'PRN', 'AUX', 'NUL', *('COM' + str(n) for n in range(1, 10)), *('LPT' + str(n) for n in range(1, 10))},
            'ILLUSTRATION_NAME', 'Use a safe source filename stem, such as 1_1_1_venn_diagram.')
    record = {'source_id': p['source_id'], 'pdf_page_index': page_index, 'label': p['label'], 'name': name,
        'source_refs': deepcopy(refs), 'formats': formats, 'status': status, 'missing_formats': missing,
        'owner_kind': 'source_document', 'role': 'teaching_substitute', 'original_image_claim': False,
        'scan_evidence': False, 'pdf_generated': False, 'semantic_fidelity_machine_verified': False,
        'provenance': actor, 'format_history': [*previous.get('format_history', []), previous['provenance']] if previous else []}
    blobs = [value['blob_ref'] for value in formats.values() if 'blob_ref' in value]
    if blobs: record['blob_refs'] = deepcopy(blobs)
    return [put('illustration', p['id'], record)]


def source_bytes(store, state, identity):
    record = get(state, 'illustration', identity)
    result = {}
    for name, value in record['formats'].items():
        if 'body' in value:
            raw = value['body'].encode('utf-8')
            require(hashlib.sha256(raw).hexdigest() == value['sha256'], 'ILLUSTRATION_SOURCE_CHANGED', 'Retained source text changed.')
        else:
            raw = store.read_blob(value['blob_ref']['sha256'])
            require(len(raw) == value['blob_ref']['bytes'], 'ILLUSTRATION_SOURCE_CHANGED', 'Retained source byte count changed.')
        result[name] = raw
    return result


def view(store, state, identity, *, include_sources=False):
    """Small navigation by default; full source is expanded only on explicit read."""
    record = get(state, 'illustration', identity)
    result = {k: deepcopy(v) for k, v in record.items() if k not in {'formats', 'blob_refs', 'format_history'}}
    result.update(id=identity, available_formats=list(record['formats']), authority=False,
        student_open_format='html', automatic_execution=False, meaning='Teaching substitute; does not replace the original image, layout-critical page delivery, or scan evidence.')
    if include_sources:
        result['sources'] = {name: raw.decode('utf-8-sig') for name, raw in source_bytes(store, state, identity).items()}
    return result


def export_sources(store, state, identity, destination):
    """Write only available source formats to a new directory, never PDF/compiled output."""
    record = get(state, 'illustration', identity)
    sources = source_bytes(store, state, identity)
    target = Path(destination)
    require(not target.exists() and not target.is_symlink(), 'ILLUSTRATION_EXPORT_EXISTS', 'Export requires a new directory; existing sources are never overwritten.')
    target.mkdir(parents=True, exist_ok=False)
    files = {}
    for name, raw in sources.items():
        path = target / (record['name'] + '.' + name)
        with path.open('xb') as handle: handle.write(raw)
        files[name] = str(path.absolute())
    return {'id': identity, 'status': record['status'], 'missing_formats': record['missing_formats'],
            'files': files, 'authority': False, 'compiled': False, 'scan_evidence': False}


DOMAIN_DECLARATION = {
    "order": 12,
    "kinds": ENTITY_KINDS,
    "checks": {
        "domain_references": ENTITY_KINDS,
    },
}
