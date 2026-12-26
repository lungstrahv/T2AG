"""Learner-owned inquiries and exact, directed evidence dependencies.

This module never discovers other activities. Callers supply exact references;
selection is not permission. Private sources stay in their original rows.
"""
from copy import copy, deepcopy
import hashlib
import re

from t2ag_next.core.digests import digest
from t2ag_next.core.model import DomainError, require, require_student


INQUIRY_TYPES = {"inquiry", "judgment", "method", "transfer"}
_RELATIONS = {"via", "needs", "trial", "counter"}
_BASE = {"kind", "id", "version"}
_SPAN = {"field", "start", "end", "sha256"}
_READING = {"reading_id", "book_id", "document_id", "edition", "document_sha256"}
_SELECTORS = {"entry_id", "problem_id"}
_REF_FIELDS = _BASE | _SPAN | _READING | _SELECTORS
_STATUSES = {"active", "paused", "ended", "revoked", "withdrawn"}
_ACTORS = {"student", "teacher", "joint", "external", "unknown"}
_POINTER_KINDS = {"personal", "dialogue", "reading_note", "thought", "question", "attempt", "reflection",
                  "pattern", "keystone", "study_note", "block", "exercise", "review", "milestone", "praxis",
                  "engagement_entry", "reading", "engagement", "course", "source", "page"}


def reminder_allows(record, request, mandate):
    """Honor the learner's revisit choice within an already authorized read.

    The host's live mandate identifies the actual trigger. A saved permission
    alone is never a reason to reopen a question, and C never starts a worker.
    """
    data = record.get("data", record)
    if data.get("type") != "inquiry":
        return True
    trigger = mandate.get("inquiry") if isinstance(mandate, dict) else None
    if (not isinstance(trigger, dict) or not {"id", "trigger", "source"} <= trigger.keys()
            or not trigger.keys() <= {"id", "trigger", "source", "eligible_new_evidence"}
            or trigger.get("id") != record.get("id") or not _text(trigger.get("source"))):
        return False
    choice = data.get("reminder", "B")
    event = trigger.get("trigger")
    if choice == "C":
        return event == "commission" and request.get("operation") == "research"
    if request.get("operation") in {"search", "research"}:
        return False
    return (event == "learner" or choice == "B" and event == "opportunity"
            and trigger.get("eligible_new_evidence") is True)


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _row(state, ref, records):
    if ref["kind"] == "personal":
        return records.get(ref["id"])
    return state.get("objects", {}).get(f'{ref["kind"]}/{ref["id"]}')


def _personal_version(records, identity):
    lookup = getattr(records, "version", None)
    if lookup:
        return lookup(identity)
    row = records.get(identity)
    return row.get("version") if row else None


def _available(data):
    return (isinstance(data, dict) and not data.get("retired")
            and not data.get("history_only") and not data.get("migration_requires_reconciliation")
            and data.get("status") not in {"retired", "withdrawn", "revoked", "ended", "paused", "deleted"})


def _shape(ref):
    require(isinstance(ref, dict) and set(ref) <= _REF_FIELDS
            and all(_text(ref.get(k)) for k in ("kind", "id"))
            and type(ref.get("version")) is int and ref["version"] > 0,
            "PERSONAL_REFERENCE", "Use an exact kind, identity and committed version.")
    # Personal/governance and arbitrary OS objects are not a generic source API.
    require(ref["kind"] in _POINTER_KINDS,
            "PERSONAL_REFERENCE", "Use a saved learning original or personal item.")
    if ref["kind"] == "personal":
        require(set(ref) == {"kind", "id", "version"}, "PERSONAL_REFERENCE",
                "A private item is referenced by identity and version, without copying a content fingerprint.")
    present = _SPAN.intersection(ref)
    require(not present or present == _SPAN, "PERSONAL_SPAN", "Bind field, half-open bounds and SHA-256 together.")
    if present:
        require(_text(ref["field"]) and type(ref["start"]) is int and type(ref["end"]) is int
                and 0 <= ref["start"] < ref["end"]
                and isinstance(ref["sha256"], str) and re.fullmatch("[0-9a-f]{64}", ref["sha256"]),
                "PERSONAL_SPAN", "Select Unicode code-point half-open bounds and the exact text digest.")
    for name in _SELECTORS.intersection(ref):
        require(_text(ref[name]), "PERSONAL_REFERENCE", "Name the original entry or answer.")
    require(not _SELECTORS.issubset(ref), "PERSONAL_REFERENCE", "Select one original member.")


def _member(data, ref):
    if "entry_id" in ref:
        require(ref["kind"] == "dialogue", "PERSONAL_REFERENCE", "An entry belongs to a dialogue.")
        members = [e for e in data.get("entries", []) if e.get("entry_id") == ref["entry_id"]]
    elif "problem_id" in ref:
        require(ref["kind"] == "attempt", "PERSONAL_REFERENCE", "An answer belongs to an attempt.")
        members = [e for e in data.get("answers", []) if e.get("problem_id") == ref["problem_id"]]
    else:
        return data
    require(len(members) == 1, "PERSONAL_REFERENCE", "The selected original member is missing or ambiguous.")
    return members[0]


def _reading_binding(state, data, ref):
    if ref["kind"] != "reading_note" or not data.get("book_id"):
        require(not _READING.intersection(ref), "PERSONAL_REFERENCE", "Book bindings belong to a structured reading note.")
        return
    require(_READING.issubset(ref), "PERSONAL_READING_SOURCE", "Bind the reading, edition and source document fingerprint.")
    require(all(data.get(k) == ref[k] for k in ("reading_id", "book_id", "document_id")),
            "PERSONAL_READING_SOURCE", "The note belongs to another reading source.")
    from t2ag_next.domains.reading_sources import resolve_selected
    owner = state.get("objects", {}).get("reading/" + data["reading_id"])
    require(owner is not None, "PERSONAL_READING_SOURCE", "The reading source is missing.")
    book, document = resolve_selected(owner["data"], ref["book_id"], ref["document_id"])
    require(book.get("edition") == ref["edition"] and document.get("sha256") == ref["document_sha256"],
            "PERSONAL_READING_SOURCE", "The cited book edition or document changed.")


def _selected(data, ref):
    member = _member(data, ref)
    field = ref.get("field", "text" if ref["kind"] == "personal" else "body")
    kind = ref["kind"]
    # Pointers can name judgments, works and delivered artifacts without
    # opening their bodies. This separate disclosure whitelist cannot expose
    # a prepared block, an exam key, a teacher draft or an arbitrary field.
    if kind == "personal":
        permitted = data.get("type") not in {"permission", "collaboration"} and field == "text"
    elif kind == "dialogue":
        permitted = "entry_id" in ref and field == "body" and member.get("actor", {}).get("role") == "student"
    elif kind == "reading_note":
        permitted = (data.get("attribution", {}).get("role") == "student"
                     and (field == "body" or field == "quote" and data.get("quote_status") == "confirmed"))
    elif kind == "thought":
        permitted = field == "body" and data.get("provenance", {}).get("role") == "student"
    elif kind == "question":
        permitted = field == "text" and data.get("student", {}).get("role") == "student"
    elif kind == "attempt":
        permitted = ("problem_id" in ref and field == "text" and not data.get("exam_id")
                     and data.get("student", {}).get("role") == "student")
    else:
        permitted = False
    require(permitted, "PERSONAL_DISCLOSURE_FIELD", "This reference is a versioned pointer only; its body is not disclosed by the personal entry.")
    text = member.get(field)
    require(isinstance(text, str), "PERSONAL_SPAN", "The selected field is not saved text.")
    if _SPAN.issubset(ref):
        require(ref["end"] <= len(text), "PERSONAL_SPAN", "The selected bounds exceed the original field.")
        text = text[ref["start"]:ref["end"]]
        require(_hash(text) == ref["sha256"], "PERSONAL_SPAN_CHANGED", "The selected original text changed.")
    return text


def validate_reference(state, ref, records):
    """Return a detached exact reference. This does not authorize disclosure."""
    _shape(ref)
    if ref["kind"] == "personal":
        require(_personal_version(records, ref["id"]) == ref["version"],
                "PERSONAL_SOURCE_VERSION", "The private source is missing or changed; do not read its new body.")
    row = _row(state, ref, records)
    require(isinstance(row, dict) and row.get("version") == ref["version"],
            "PERSONAL_SOURCE_VERSION", "The referenced source is missing or is no longer at that version.")
    data = row.get("data")
    require(_available(data), "PERSONAL_SOURCE_UNAVAILABLE", "The referenced source is unavailable for new use.")
    if ref["kind"] == "personal":
        from t2ag_next.domains.student.decisions import active
        require(active(data), "PERSONAL_SOURCE_UNAVAILABLE", "The private source is outside its active period.")
        return deepcopy(ref)
    _reading_binding(state, data, ref)
    if _SPAN.intersection(ref):
        _selected(data, ref)
    else:
        _member(data, ref)
    return deepcopy(ref)


def select_reference(state, ref, records):
    """Select permitted text only after the caller checks its live permission.

    Ordinary originals require an explicit span. A personal permission may
    select its complete text; it never selects the private source's actor text.
    """
    checked = validate_reference(state, ref, records)
    require(checked["kind"] == "personal" or _SPAN.issubset(checked),
            "PERSONAL_SPAN_REQUIRED", "Disclosure of an activity original needs an exact selected span.")
    return _selected(_row(state, checked, records)["data"], checked)


def _bound_reference(state, request, ref, records):
    checked = validate_reference(state, ref, records)
    expected = request.get("expected", {})
    require(expected.get(f'{checked["kind"]}/{checked["id"]}') == checked["version"],
            "STALE_OBJECT", "Include the cited original's current version in expected.")
    return checked


def _sources(state, request, values, records, *, previous=None):
    require(isinstance(values, list), "PERSONAL_SOURCES", "Sources must be explicit directed relationships.")
    if previous is not None and values == previous:
        # Editing this item is allowed even when its old basis was withdrawn.
        # Keep the old pins, so editing cannot silently revive that basis.
        return deepcopy(previous)
    result, seen = [], set()
    for source in values:
        require(isinstance(source, dict) and set(source) <= {"relation", "ref", "permission_id", "permission_version"}
                and source.get("relation") in _RELATIONS and isinstance(source.get("ref"), dict),
                "PERSONAL_SOURCES", "Keep via, needs, trial and counter relationships distinct.")
        ref = _bound_reference(state, request, source["ref"], records)
        key = digest([source["relation"], ref])
        require(key not in seen, "PERSONAL_SOURCES", "Do not count a duplicate source twice.")
        seen.add(key)
        row = {"relation": source["relation"], "ref": ref}
        permissions = {"permission_id", "permission_version"}.intersection(source)
        require(not permissions or permissions == {"permission_id", "permission_version"},
                "PERSONAL_PERMISSION_BINDING", "Bind a permission identity and its exact version together.")
        if permissions:
            pid, number = source["permission_id"], source["permission_version"]
            require(_text(pid) and type(number) is int and number > 0,
                    "PERSONAL_PERMISSION_BINDING", "Use an exact saved permission.")
            permission = records.get(pid)
            require(permission and permission["version"] == number
                    and request.get("expected", {}).get("personal/" + pid) == number,
                    "PERSONAL_PERMISSION_BINDING", "The source permission is missing or changed.")
            from t2ag_next.domains.student.decisions import permission_current
            require(permission_current(state, permission, records) and permission["data"].get("target") == ref,
                    "PERSONAL_PERMISSION_BINDING", "The source permission is not current for this exact original.")
            row.update(permission_id=pid, permission_version=number)
        result.append(row)
    return result


def _cycle(identity, sources, records, visited=None):
    visited = set() if visited is None else visited
    for source in sources:
        ref = source.get("ref", {})
        if source.get("relation") != "needs" or ref.get("kind") != "personal":
            continue
        other = ref["id"]
        require(other != identity, "PERSONAL_DEPENDENCY_CYCLE", "A judgment cannot depend on itself or its descendants.")
        if other in visited:
            continue
        visited.add(other)
        if _personal_version(records, other) != ref.get("version"):
            continue
        row = records.get(other)
        if row:
            _cycle(identity, row["data"].get("sources", []), records, visited)


def plan_item(state, request, records):
    """Plan one private item. The caller supplies lifecycle and provenance."""
    payload = request["payload"]
    kind = payload.get("type")
    require(kind in INQUIRY_TYPES, "PERSONAL_TYPE", "Unsupported inquiry item type.")
    require_student(request)
    allowed = {"id", "op", "type", "text", "origin", "sources", "reminder", "hypotheses", "claimant", "starts_at", "expires_at",
               "recalled_by", "selected_by", "executed_by", "help_order", "effect", "outcome"}
    require(set(payload) <= allowed, "PERSONAL_ITEM_FIELDS", "Keep source quotations and summaries in their original rows; cite them by reference.")
    require(_text(payload.get("text")) or isinstance(payload.get("origin"), dict),
            "PERSONAL_ITEM_TEXT", "Retain this item's own statement or refer to the existing original question.")
    previous = records.get(payload["id"])
    old = previous["data"] if previous else {}
    data = {"type": kind, "sources": _sources(state, request, payload.get("sources", old.get("sources", [])), records,
                                              previous=old.get("sources") if previous else None)}
    for field in ("starts_at", "expires_at"):
        if field in payload:
            data[field] = payload[field]
    if "text" in payload:
        require(_text(payload["text"]), "PERSONAL_ITEM_TEXT", "Retain this item's own actual statement.")
        data["text"] = payload["text"]
    if "origin" in payload:
        if payload["origin"] is not None:
            data["origin"] = (_bound_reference(state, request, payload["origin"], records)
                              if payload["origin"] != old.get("origin") else deepcopy(old["origin"]))
    elif "origin" in old:
        data["origin"] = deepcopy(old["origin"])
    if "claimant" in payload:
        claimant = payload["claimant"]
        require(isinstance(claimant, dict) and set(claimant) <= {"role", "source", "id"}
                and claimant.get("role") in _ACTORS and _text(claimant.get("source"))
                and ("id" not in claimant or _text(claimant["id"])),
                "PERSONAL_CLAIMANT", "Distinguish the original speaker from the learner saving this item.")
        data["claimant"] = deepcopy(claimant)
    if kind == "inquiry":
        reminder = payload.get("reminder", previous["data"].get("reminder", "B") if previous else "B")
        require(reminder in {"A", "B", "C"}, "PERSONAL_REMINDER",
                "Choose A wait for the learner, B revisit on an authorized opportunity, or C explicitly commissioned research.")
        data["reminder"] = reminder
        hypotheses = payload.get("hypotheses", old.get("hypotheses", []))
        require(isinstance(hypotheses, list), "PERSONAL_HYPOTHESES", "Keep guesses separately identifiable.")
        data["hypotheses"] = []
        old_hypotheses = {h["id"]: h for h in old.get("hypotheses", [])}
        seen = set()
        for hypothesis in hypotheses:
            require(isinstance(hypothesis, dict) and set(hypothesis) <= {"id", "text", "status", "sources"}
                    and _text(hypothesis.get("id")) and _text(hypothesis.get("text"))
                    and hypothesis.get("status", "active") in _STATUSES
                    and hypothesis["id"] not in seen,
                    "PERSONAL_HYPOTHESES", "Each guess needs its own identity, statement and lifecycle.")
            seen.add(hypothesis["id"])
            old_guess = old_hypotheses.get(hypothesis["id"], {})
            data["hypotheses"].append({"id": hypothesis["id"], "text": hypothesis["text"],
                "status": hypothesis.get("status", "active"),
                "sources": _sources(state, request, hypothesis.get("sources", old_guess.get("sources", [])), records,
                                    previous=old_guess.get("sources") if old_guess else None)})
        if previous:
            require({h["id"] for h in previous["data"].get("hypotheses", [])} <= seen,
                    "PERSONAL_HYPOTHESIS_HISTORY", "Pause or end an existing guess explicitly rather than dropping it.")
    else:
        require(not {"reminder", "hypotheses"}.intersection(payload), "PERSONAL_ITEM_FIELDS", "Reminder choices belong to an inquiry.")
    transfer_fields = {"recalled_by", "selected_by", "executed_by", "help_order", "effect", "outcome"}
    require(kind == "transfer" or not transfer_fields.intersection(payload),
            "PERSONAL_ITEM_FIELDS", "Method migration observations belong to a transfer item.")
    if kind == "transfer":
        for field in ("recalled_by", "selected_by", "executed_by"):
            require(payload.get(field) in _ACTORS, "PERSONAL_TRANSFER", "Record separately who recalled, chose and executed the method.")
            data[field] = payload[field]
        require(isinstance(payload.get("help_order"), list), "PERSONAL_TRANSFER", "Keep the actual help sequence, or an empty list if unknown.")
        data["help_order"] = []
        for event in payload["help_order"]:
            require(isinstance(event, dict) and set(event) == {"actor", "action"}
                    and event["actor"] in _ACTORS and _text(event["action"]),
                    "PERSONAL_TRANSFER", "Each help step identifies its actor and action without copying source text.")
            data["help_order"].append(deepcopy(event))
        require(_text(payload.get("effect")) and payload.get("outcome") in {"helpful", "unhelpful", "not_applicable", "uncertain"},
                "PERSONAL_TRANSFER", "Keep observed effect and non-use distinct from an independence judgment.")
        data.update(effect=payload["effect"], outcome=payload["outcome"], independence="not_inferred")
    _cycle(payload["id"], data["sources"], records)
    return data


def _method_reference_issue(state, ref, authorize):
    """Carry legacy method validity across an explicit personal needs edge.

    Owner review may use the existing complete method assessment. Recipient
    review first narrows it to explicitly permitted originals; the old course
    graph must not become a new route to unrelated teaching material.
    """
    from t2ag_next.domains.reflection_links import method_assessment, relation_marker

    if authorize is None:
        return None if method_assessment(state, ref["kind"], ref["id"])["usable"] else "dependency_requires_review"
    originals = state.get("objects", {})
    selected = {}
    pending = [(ref["kind"], ref["id"])]
    visited = set()

    def scope_header(kind, identity):
        key = f"{kind}/{identity}"
        if key in selected:
            return
        row = originals.get(key)
        if row:
            # Only membership needed by the old local graph, never the
            # course's preferences, drafts or other learning content.
            data = {"course_id": row["data"].get("course_id")} if kind == "activity" else {}
            selected[key] = {**row, "data": data}

    while pending:
        kind, identity = pending.pop()
        key = f"{kind}/{identity}"
        if key in visited:
            continue
        visited.add(key)
        row = originals.get(key)
        if not row:
            return "source_unavailable"
        selected[key] = row
        data = row["data"]
        if data.get("course_id"):
            scope_header("course", data["course_id"])
        if data.get("activity_id"):
            scope_header("activity", data["activity_id"])
        reviews = data.get("reviews", [])
        reviews = reviews if isinstance(reviews, list) else []
        needs = next((review for review in reversed(reviews) if isinstance(review, dict)
                      and relation_marker(review.get("observation")) == "needs"), {})
        sources = list(needs.get("source_refs", []))
        if kind == "pattern":
            sources.extend(data.get("method_evidence", []))
        if kind == "thought":
            from t2ag_next.domains.originals import thought_binding
            binding = thought_binding(data)
            if binding:
                sources.append({k: binding[k] for k in ("kind", "id", "version") if k in binding})
        for source in sources:
            if (not isinstance(source, dict) or set(source) != {"kind", "id", "version"}
                    or not all(_text(source.get(k)) for k in ("kind", "id"))
                    or type(source.get("version")) is not int or source["version"] <= 0):
                return "dependency_requires_review"
            if kind == "pattern" and (source["kind"], source["id"]) == (kind, identity):
                continue  # Prior self-version is the pattern's admission history.
            # This happens before looking up even the source's current version.
            if not authorize(source):
                return "source_not_authorized"
            other = originals.get(f'{source["kind"]}/{source["id"]}')
            if not other or other.get("version") != source["version"]:
                return "source_changed"
            pending.append((source["kind"], source["id"]))
    narrow = copy(state)
    narrow["objects"] = selected
    assessment = method_assessment(narrow, ref["kind"], ref["id"], restricted=True)
    return None if assessment["usable"] else "dependency_requires_review"


def _reference_issue(state, ref, records, *, authorize=None):
    try:
        _shape(ref)
        if ref["kind"] == "personal" and _personal_version(records, ref["id"]) != ref["version"]:
            return "source_changed"
        row = _row(state, ref, records)
        if not row or not _available(row.get("data")):
            return "source_unavailable"
        data = row["data"]
        if ref["kind"] == "personal":
            from t2ag_next.domains.student.decisions import active
            return None if active(data) else "source_unavailable"
        if row.get("version") != ref["version"]:
            return "source_changed"
        _reading_binding(state, data, ref)
        if _SPAN.issubset(ref):
            _selected(data, ref)
            return None
        if ref["kind"] in {"reflection", "pattern", "keystone"}:
            return _method_reference_issue(state, ref, authorize)
        return None
    except (DomainError, KeyError, TypeError, ValueError):
        return "source_changed"


def assess_item(state, record, records, *, authorize=None, _seen=None):
    """Assess only directed needs, checking authorization before each source read.

    The optional callback is supplied by the trusted recipient-facing caller.
    The result has pointers and reasons, never source text or discovered counts.
    """
    data = record.get("data", record)
    reasons, affected, required = [], [], []
    if data.get("status", "active") != "active":
        reasons.append("item_inactive")
    elif "status" in data:
        from t2ag_next.domains.student.decisions import active
        if not active(data):
            reasons.append("item_outside_period")
    seen = set() if _seen is None else set(_seen)
    identity = record.get("id")
    if identity:
        if identity in seen:
            return {"usable": False, "pending_reasons": ["dependency_cycle"], "affected_refs": [], "required_permissions": []}
        seen.add(identity)
    for source in data.get("sources", []):
        if source.get("relation") != "needs":
            continue
        ref = source.get("ref", {})
        # Do not touch a source, even its metadata, until disclosure is allowed.
        if authorize is not None and not authorize(ref, source):
            reasons.append("source_not_authorized")
            affected.append(deepcopy(ref))
            required.append(deepcopy(ref))
            continue
        pid = source.get("permission_id")
        if pid:
            permission = records.get(pid)
            from t2ag_next.domains.student.decisions import permission_current
            if (not permission or permission.get("version") != source.get("permission_version")
                    or not permission_current(state, permission, records)
                    or permission["data"].get("target") != ref):
                reasons.append("source_permission_changed")
                affected.append(deepcopy(ref))
                continue
        def authorize_legacy(original):
            return any(candidate.get("relation") == "needs" and candidate.get("ref") == original
                       and authorize(original, candidate) for candidate in data.get("sources", []))

        issue = _reference_issue(state, ref, records, authorize=authorize_legacy if authorize is not None else None)
        if issue:
            reasons.append(issue)
            affected.append(deepcopy(ref))
            if issue == "source_not_authorized":
                required.append(deepcopy(ref))
            continue
        if ref.get("kind") == "personal":
            original = records.get(ref["id"])
            if original and original["data"].get("type") in INQUIRY_TYPES:
                assessment = assess_item(state, original, records, authorize=authorize, _seen=seen)
                if not assessment["usable"]:
                    reasons.append("dependency_requires_review")
                    affected.append(deepcopy(ref))
                    required.extend(assessment.get("required_permissions", []))
    hypotheses = []
    for hypothesis in data.get("hypotheses", []):
        assessment = assess_item(state, {"data": hypothesis}, records, authorize=authorize, _seen=seen)
        hypotheses.append({"id": hypothesis["id"], **assessment})
    return {"usable": not reasons, "pending_reasons": sorted(set(reasons)),
            "affected_refs": affected, "required_permissions": required,
            **({"hypotheses": hypotheses} if hypotheses else {})}
