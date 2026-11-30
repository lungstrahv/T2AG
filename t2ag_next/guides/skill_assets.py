"""Read the public skill headers and selected bilingual Markdown bodies."""

from copy import deepcopy
import json
import re

from t2ag_next import PACKAGE_ROOT
from t2ag_next.core.model import DomainError, require


_ROOT = PACKAGE_ROOT.parent
_SKILLS = (
    ('core', 'first-plan'), ('core', 'resume-source'), ('core', 'feedback-save'),
    ('core', 'practice-hint'), ('core', 'save-close'), ('core', 'exam'),
    ('core', 'retest'), ('meta', 'repair'), ('core', 'methods'),
    ('core', 'project-verify'), ('ordinary', 'reading-practice'), ('core', 'source-ocr'),
    ('core', 'anchor-contract'), ('meta', 'governance-history'),
)
SKILL_DOCS = ('docs/skills/README.md', *(f'docs/skills/{level}/{name}.md' for level, name in _SKILLS))
_SECTION = re.compile(r'^### ([A-Za-z0-9/-]+)\s*$', re.MULTILINE)


def _invalid(path):
    return DomainError('SKILL_ASSET', f'Malformed skill asset: {path.name}')


def _localized_pair(value):
    return isinstance(value, dict) and set(value) == {'zh', 'en'} and all(
        isinstance(text, str) and bool(text.strip()) for text in value.values())


def _unique_strings(values):
    return isinstance(values, list) and all(isinstance(item, str) and item for item in values) and len(values) == len(set(values))


def _parse_header(stream, path):
    opening, line, closing = (stream.readline().strip() for _ in range(3))
    if (opening, closing) != ('---', '---'):
        raise _invalid(path)
    try:
        header = json.loads(line, object_pairs_hook=_unique_object)
    except ValueError as exc:
        raise _invalid(path) from exc
    name = path.stem
    require(isinstance(header, dict) and header.get('name') == name and header.get('id') == 'builtin/' + name
            and header.get('protection') == path.parent.name
            and _localized_pair(header.get('title')) and _localized_pair(header.get('protection_reason'))
            and header.get('entry') in ('entry.teach', 'entry.maintain') and header.get('lane') in ('teach', 'maintain', 'audit')
            and type(header.get('workflow')) is bool and isinstance(header.get('steps'), list)
            and isinstance(header.get('on_failure'), list), 'SKILL_ASSET', f'Malformed skill header: {path.name}')
    for step in header['steps']:
        require(isinstance(step, dict) and isinstance(step.get('id'), str) and re.fullmatch(r'[A-Za-z0-9-]+', step['id'])
                and all(_unique_strings(step.get(key)) for key in ('actions', 'commands', 'clauses', 'gates')),
                'SKILL_ASSET', f'Malformed skill step: {path.name}')
    step_ids = [step['id'] for step in header['steps']]
    require(bool(step_ids) and _unique_strings(step_ids) and all(
        isinstance(row, dict) and isinstance(row.get('when'), str) and row.get('return_to') in (*step_ids, 'stop')
        for row in header['on_failure']), 'SKILL_ASSET', f'Malformed skill flow: {path.name}')
    return header


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def _read(name, *, body=False):
    path = next((_ROOT / f'docs/skills/{level}/{item}.md' for level, item in _SKILLS if name == item), None)
    if path is None:
        raise DomainError('SKILL_NOT_FOUND', f'Unknown skill: {name}')
    try:
        with path.open(encoding='utf-8-sig', newline=None) as stream:
            header = _parse_header(stream, path)
            return header, stream.read() if body else None
    except FileNotFoundError as exc:
        raise DomainError('SKILL_ASSET', f'Missing skill asset: {path.name}') from exc
    except (OSError, UnicodeError) as exc:
        raise _invalid(path) from exc


def headers():
    """Read only the front matter in the explicit public inventory."""
    return [_read(name)[0] for _, name in _SKILLS]


def load(name, language):
    header, body = _read(name, body=True)
    languages = re.split(r'^## (zh|en)\s*$', body, flags=re.MULTILINE)
    require(len(languages) == 5 and set(languages[1::2]) == {'zh', 'en'},
            'SKILL_ASSET', f'Expected one body per language: {name}')
    localized = dict(zip(languages[1::2], languages[2::2]))[language]
    fragments = _SECTION.split(localized)
    sections = dict(zip(fragments[1::2], fragments[2::2]))
    required = {'start', 'done', 'stop', 'checks', *(f'step/{row["id"]}' for row in header['steps'])}
    require(len(sections) == len(fragments[1::2]) and required <= sections.keys(),
            'SKILL_ASSET', f'Missing or repeated skill section: {name}')
    prose = {key: value.partition('<!-- t2ag-pointers -->')[0].strip() for key, value in sections.items()}
    require(all(prose[key] for key in required), 'SKILL_ASSET', f'Empty skill section: {name}')
    steps = [{**row, 'text': prose[f'step/{row["id"]}']} for row in header['steps']]
    failures = [{**row, **({'text': prose[f'failure/{i}']} if f'failure/{i}' in prose else {})}
                for i, row in enumerate(header['on_failure'])]
    return deepcopy({**header, **{key: prose[key] for key in ('start', 'done', 'stop', 'checks')},
                     'steps': steps, 'on_failure': failures})
