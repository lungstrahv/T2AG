"""Resolve display language without changing a learner's saved preferences."""
from t2ag_next.core.model import require


def resolve_language(state=None, language=None, *, default='zh'):
    """Explicit display override, then instance preference, then stated fallback.

    Teaching language and the language of preserved source material are separate
    contracts. No normalization or translation of their saved values happens here.
    """
    require(default in {'zh', 'en'}, 'LANGUAGE', 'Display language must be zh or en.')
    if language is not None:
        require(isinstance(language, str) and language in {'zh', 'en'},
                'LANGUAGE', 'Display language must be zh or en.')
        return {'language': language, 'source': 'explicit'}
    if state is not None:
        student = state.get('objects', {}).get('student/current', {}).get('data', {})
        selected = student.get('language')
        if selected is not None:
            require(isinstance(selected, str) and selected in {'zh', 'en'},
                    'LANGUAGE', 'The instance display language must be zh or en.')
            return {'language': selected, 'source': 'student'}
        return {'language': default, 'source': 'legacy_default'}
    return {'language': default, 'source': 'static_default'}
