"""T1 references: stable peer identity, whole-source evidence and local excerpts."""
from copy import deepcopy
import hashlib
from pathlib import Path

from t2ag_next.core.model import fields, get, put, require
from t2ag_next.domains.common import _read, _new, _provenance
from t2ag_next.domains.course.continuity import _identity


def policy(data):
    mode = data.get('mode') or {'frozen_version': 'frozen', 'living_data': 'copy_on_use'}.get(data.get('kind'))
    require(mode in {'frozen', 'copy_on_use'}, 'REFERENCE_MODE', 'Resolve the reference policy before consumption.')
    return mode


def plan(state, request):
    p = request['payload']
    actor = _provenance(request)
    fields(p, 'id')
    if request['action'] == 'external.register':
        fields(p, 'identity', 'mode', 'contract', 'content_sha256')
        policy(p)
        _identity(p)
        return [_new(state, 'external', p['id'], {**deepcopy(p), 'provenance': actor})]
    fields(p, 'reference_id', 'body', 'observed_sha256', 'used_at')
    ref = _read(state, request, 'external', p['reference_id'])
    mode = policy(ref)
    excerpt_sha = hashlib.sha256(p['body'].encode('utf-8')).hexdigest()
    require(excerpt_sha == p['observed_sha256'], 'CONTENT_HASH', 'Excerpt hash does not match the retained text.')
    source_body = p.get('source_body', p['body'])
    require(isinstance(source_body, str) and p['body'] in source_body, 'EXTERNAL_EXCERPT', 'Keep the excerpt within the complete supplied source text.')
    source_sha = hashlib.sha256(source_body.encode('utf-8')).hexdigest()
    # A host may supply the hash of raw UTF-8 bytes including a BOM. Retain those
    # exact bytes as a blob rather than claiming decoded text has the same hash.
    raw_ref = p.get('source_blob')
    if raw_ref:
        fields(raw_ref, 'sha256', 'bytes')
        fields(p, 'source_file_sha256')
        require(raw_ref['sha256'] == p['source_file_sha256'], 'CONTENT_HASH', 'Raw source evidence must bind the observed source file.')
        require(raw_ref['sha256'] in {source_sha, hashlib.sha256(source_body.encode('utf-8-sig')).hexdigest()},
                'CONTENT_HASH', 'The supplied source text must match its actual UTF-8 source blob, including an optional BOM.')
        source_sha = raw_ref['sha256']
    elif p.get('source_file_sha256'):
        require(source_sha == p['source_file_sha256'], 'CONTENT_HASH', 'Whole source fingerprint differs from supplied full text.')
    pinned = ref.get('content_sha256') or ref.get('pinned_sha256')
    require(mode != 'frozen' or source_sha == pinned, 'EXTERNAL_DRIFT', 'Frozen source changed; inspect and explicitly rebind it.')
    result = {**deepcopy(p), 'identity': deepcopy(ref['identity']), 'reference_mode': mode,
              'source_file_sha256': source_sha, 'excerpt_sha256': excerpt_sha, 'provenance': actor,
              'evidence_boundary': 'attributed supplied source; host read evidence is separate'}
    if raw_ref:
        result['blob_refs'] = [deepcopy(raw_ref)]
    return [_new(state, 'external_use', p['id'], result)]


def locate(reference, explicit_path=None):
    identity = _identity(reference)
    if explicit_path is not None:
        return Path(explicit_path)
    hint = (reference.get('root_hints') or {}).get(identity['peer_system'], {})
    root = hint.get('windows_host') or hint.get('path') or hint.get('posix_host')
    require(bool(root), 'EXTERNAL_ROOT_UNAVAILABLE', 'Provide an exported source file or a current root hint.')
    return Path(root).joinpath(*identity['peer_relative_path'].split('/'))


def inspect_reference(reference, explicit_path=None):
    path = locate(reference, explicit_path)
    if not path.is_file():
        return {'available': False, 'status': 'unavailable', 'path': str(path), 'identity': _identity(reference)}
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    pinned = reference.get('content_sha256') or reference.get('pinned_sha256')
    drift = policy(reference) == 'frozen' and pinned != sha
    return {'available': True, 'status': 'drift' if drift else 'current', 'path': str(path),
            'identity': _identity(reference), 'source_file_sha256': sha, 'bytes': len(raw),
            'mode': policy(reference), 'peer_written': False, 'automatically_rebound': False}


def read_source(store, state, reference_id, path=None):
    reference = get(state, 'external', reference_id)
    report = inspect_reference(reference, path)
    require(report['available'], 'EXTERNAL_SOURCE_UNAVAILABLE', 'The named external source is unavailable.')
    require(report['status'] != 'drift', 'EXTERNAL_DRIFT', 'Inspect the changed pinned source before an explicit rebind.')
    raw = Path(report['path']).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == report['source_file_sha256'], 'EXTERNAL_DRIFT', 'Source changed during reading.')
    return {**report, 'reference_id': reference_id, 'text': raw.decode('utf-8-sig'),
            'read_only': True, 'next_action': 'Use external.consume with actual excerpt, complete source_body, used_at and separate source_file_sha256. A BOM source needs an immutable source_blob.'}
