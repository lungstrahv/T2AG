"""Resolve a named, already committed utterance without host or archive I/O."""
from hashlib import sha256

from t2ag_next.core.model import DomainError, get, key, require, version
from t2ag_next.domains.common import _read


_MEMBERS = {"attempt": "problem_id", "block": "response_id", "dialogue": "entry_id"}
_BASE = {"kind", "id", "version", "role"}


def first_difference(expected, actual):
    """Return a zero-based Unicode code-point offset, including a missing suffix."""
    for index, (left, right) in enumerate(zip(expected, actual)):
        if left != right:
            return index
    return None if len(expected) == len(actual) else min(len(expected), len(actual))


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _selector(ref):
    require(isinstance(ref, dict) and _BASE <= ref.keys() and _text(ref["id"])
            and ref["kind"] in ("question", "attempt", "block", "dialogue")
            and type(ref["version"]) is int and ref["version"] > 0
            and ref["role"] in ("student", "teacher"),
            "ORIGINAL_SELECTOR", "Name a specific source, version and attributed role.")
    field = _MEMBERS.get(ref["kind"])
    if ref["kind"] == "question" and "answer_index" in ref:
        field = "answer_index"
        require(type(ref[field]) is int and ref[field] >= 0,
                "ORIGINAL_MEMBER", "Use a zero-based answer index.")
    elif field:
        require(_text(ref.get(field)), "ORIGINAL_MEMBER", "Name the exact source member.")
    allowed = _BASE | {"start", "end", "sha256"}
    if field:
        allowed.add(field)
    require(ref.keys() <= allowed, "ORIGINAL_SELECTOR", "Unsupported source selector fields.")


def _available(data):
    require(isinstance(data, dict) and not data.get("retired") and data.get("status") != "retired"
            and not data.get("history_only") and not data.get("migration_requires_reconciliation"),
            "ORIGINAL_UNAVAILABLE", "The source or its scope is unavailable.")


def _load(state, request, kind, identity):
    if request is None:
        data = get(state, kind, identity, False)
    else:
        expected = request.get("expected")
        require(isinstance(expected, dict) and type(expected.get(key(kind, identity))) is int,
                "ORIGINAL_VERSION", "Provide current versions for the source and scope.")
        try:
            data = _read(state, request, kind, identity)
        except DomainError as error:
            raise DomainError("ORIGINAL_VERSION", "The source or scope is missing or stale.") from error
    _available(data)
    return data


def _scoped_source(state, request, scope, ref):
    kind, identity = ref["kind"], ref["id"]
    if kind == "dialogue":
        require(scope == {"dialogue_id": identity}, "ORIGINAL_SCOPE", "Use the same saved dialogue.")
    else:
        require(isinstance(scope, dict) and set(scope) in ({"course_id"}, {"course_id", "activity_id"})
                and all(map(_text, scope.values())), "ORIGINAL_SCOPE", "Use a single course scope.")
    # Ordered batch steps see staged objects at base revision + 1.
    require(ref["version"] <= state["revision"] and version(state, kind, identity) == ref["version"],
            "ORIGINAL_VERSION", "Use the current, previously committed source version.")
    data = _load(state, request, kind, identity)
    if kind != "dialogue":
        aid = data.get("activity_id")
        require(_text(aid) and scope.get("activity_id", aid) == aid,
                "ORIGINAL_SCOPE", "The source must belong to the selected activity.")
        activity = _load(state, request, "activity", aid)
        require(activity.get("course_id") == scope["course_id"],
                "ORIGINAL_SCOPE", "The source must belong to the selected course.")
        _load(state, request, "course", scope["course_id"])
    return data


def _one(rows, ref):
    field = _MEMBERS[ref["kind"]]
    require(isinstance(rows, list), "ORIGINAL_MEMBER", "The selected member is missing.")
    matches = [row for row in rows if isinstance(row, dict) and row.get(field) == ref[field]]
    require(len(matches) == 1, "ORIGINAL_MEMBER", "The selected member is missing or ambiguous.")
    _available(matches[0])
    return matches[0]


def _utterance(data, ref):
    kind = ref["kind"]
    if kind == "dialogue":
        row = _one(data.get("entries"), ref)
        text, actor, role = row.get("body"), row.get("actor"), ref["role"]
    elif kind == "block":
        row = _one(data.get("responses"), ref)
        text, actor, role = row.get("answer"), row.get("student"), "student"
    elif kind == "attempt":
        row = _one(data.get("answers"), ref)
        text, actor, role = row.get("text"), data.get("student"), "student"
    elif "answer_index" in ref:
        answers, index = data.get("answers"), ref["answer_index"]
        require(isinstance(answers, list) and index < len(answers) and isinstance(answers[index], dict),
                "ORIGINAL_MEMBER", "No saved answer at the selected index.")
        _available(answers[index])
        text, actor, role = answers[index].get("text"), answers[index].get("teacher"), "teacher"
    else:
        text, actor, role = data.get("text"), data.get("student"), "student"
    require(_text(text), "ORIGINAL_TEXT", "The selected member has no original text.")
    require(isinstance(actor, dict) and actor.get("role") == ref["role"] == role
            and _text(actor.get("source")) and _text(actor.get("text")),
            "ORIGINAL_ROLE", "The attributed speaker is missing or different.")
    # A teacher's action description and a single submission covering several
    # problems are not necessarily verbatim copies of an individual answer.
    if role == "student" and kind in ("question", "block", "dialogue"):
        require(actor["text"] == text, "ORIGINAL_ROLE", "The retained attribution is inconsistent.")
    return text


def resolve(state, scope, original, *, request=None):
    """Return selected text and a flat binding, hashing the whole member before slicing."""
    _selector(original)
    full = _utterance(_scoped_source(state, request, scope, original), original)
    return select_text(full, original)


def thought_binding(data):
    """Identify a structured quotation without resolving its source text."""
    binding = data.get("original")
    # Historic free-form source notes have no structured binding to replay.
    if not isinstance(binding, dict) or ("sha256" not in binding and not {"kind", "id", "version"} <= binding.keys()):
        return None
    return binding


def thought_original_issue(state, data):
    """Replay an explicit student quotation against the same learning snapshot."""
    binding = thought_binding(data)
    if binding is None:
        return None
    scope = {"course_id": data["course_id"]}
    if data.get("activity_id"):
        scope["activity_id"] = data["activity_id"]
    try:
        words, current = resolve(state, scope, binding)
    except DomainError as error:
        return error.code
    if binding != current:
        return "ORIGINAL_BINDING_MISMATCH"
    if data.get("body") != words:
        return "ORIGINAL_BODY_MISMATCH"
    actor = data.get("provenance")
    if (not isinstance(actor, dict) or actor.get("role") != "student" or current.get("role") != "student"
            or actor.get("text") != words or not isinstance(actor.get("source"), str)
            or not actor["source"].strip()):
        return "ORIGINAL_ATTRIBUTION_MISMATCH"
    return None


def select_text(full, original):
    """Apply a validated pointer's code-point range and hash its complete source field."""
    start, end = original.get("start", 0), original.get("end", len(full))
    require(("start" in original) == ("end" in original)
            and type(start) is int and type(end) is int and 0 <= start < end <= len(full),
            "ORIGINAL_RANGE", "Use a nonempty half-open range in Unicode code points.")
    digest = sha256(full.encode("utf-8")).hexdigest()
    require(original.get("sha256", digest) == digest,
            "ORIGINAL_DIGEST", "The complete source field has changed.")
    return full[start:end], {**original, "start": start, "end": end, "sha256": digest}


def _candidate(state, request, scope):
    """A single explicit question clue can prompt a comparison, never a verified claim."""
    payload = request["payload"]
    evidence = payload["evidence"]
    if (set(scope) != {"course_id", "activity_id"} or not all(map(_text, scope.values()))
            or len(evidence) != 1 or not _text(payload["body"])):
        return payload
    ref = evidence[0]
    # Journal tracks named reads. Do not introduce any missing version dependency.
    if (not isinstance(ref, dict) or set(ref) != {"kind", "id", "version"} or ref["kind"] != "question"
            or not _text(ref["id"]) or type(ref["version"]) is not int
            or request["expected"].get(key("question", ref["id"])) != ref["version"]):
        return payload
    try:
        text, _ = resolve(state, scope, {**ref, "role": "student"}, request=request)
    except DomainError:
        return payload
    difference = first_difference(text, payload["body"])
    check = ({"status": "candidate_equal"} if difference is None else
             {"status": "candidate_differs", "first_difference": difference})
    return {**payload, "original_check": check}


def capture(state, request):
    """Return the thought payload with the program's own comparison, if applicable."""
    payload = request["payload"]
    require("original_check" not in payload, "ORIGINAL_RESERVED", "Original checks are computed by the program.")
    scope = {k: payload[k] for k in ("course_id", "activity_id", "dialogue_id") if k in payload}
    if "original" not in payload:
        return _candidate(state, request, scope)
    text, binding = resolve(state, scope, payload["original"], request=request)
    require(binding["role"] == request["actor"]["role"] == "student" and _text(request["actor"]["source"]),
            "ORIGINAL_ROLE", "Only the student's own words can be recorded as a thought.")
    for value in (payload["body"], request["actor"]["text"]):
        require(_text(value), "ORIGINAL_TEXT", "Retain nonempty student text.")
        difference = first_difference(text, value)
        if difference is not None:
            raise DomainError("ORIGINAL_MISMATCH", "The statement differs from the selected original.",
                              {"first_difference": difference})
    return {**payload, "original": binding, "original_check": {"status": "matched"}}
