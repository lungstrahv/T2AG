"""Shared course evidence, identity and session reads for pure action planners."""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import math

from t2ag_next.core.model import DomainError, fields, get, key, require, require_student_decision, version


IMMUTABLE_KINDS = frozenset({"source", "page", "scope", "lessonmap", "preparation", "scan", "criterion", "attempt", "review", "exam_selection", "ocr_raw", "ocr_correction", "ocr_verification"})

def digest(value):
    raw = value.encode("utf-8") if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()

def _text(value, name):
    require(isinstance(value, str) and bool(value.strip()), "INVALID_TEXT", f"Nonempty text required: {name}")
    return value

def _list(value, name, nonempty=True):
    require(isinstance(value, list) and (not nonempty or bool(value)), "INVALID_LIST", f"A list is required: {name}")
    return value

def _number(value, name, minimum=0):
    require(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= minimum, "INVALID_NUMBER", f"Invalid {name}")

def _read(state, request, kind, ident, required=True):
    data = get(state, kind, ident, required=required)
    if data is not None:
        require(not data.get("migration_requires_reconciliation"), "MIGRATION_RECONCILIATION_REQUIRED", f"Resolve the preserved legacy uncertainties before changing {key(kind, ident)}.")
    if data is not None and kind not in IMMUTABLE_KINDS:
        require(request.get("expected", {}).get(key(kind, ident)) == version(state, kind, ident), "STALE_OBJECT", f"Expected current version of {key(kind, ident)}")
    return data

def _new(state, kind, ident):
    key(kind, ident)
    require(get(state, kind, ident, required=False) is None, "ID_EXISTS", f"Identity cannot be reused: {key(kind, ident)}")

def _teacher(request):
    actor = request.get("actor", {})
    require(isinstance(actor, dict) and actor.get("role") in {"teacher", "system"}, "TEACHER_REQUIRED", "An attributed teacher judgment is required.")
    fields(actor, "source", "text")
    _text(actor["text"], "actor.text")
    return deepcopy(actor)

def _student_choice(request, verbs):
    """The caller interprets the actual input into the named domain action.

    Retain that attribution. The legacy verbs argument is neither an
    acceptance vocabulary nor a general intent classifier.
    """
    return require_student_decision(request, verbs, error_code="UNBOUND_DECISION")

def _course_activity(state, request, ident):
    activity = _read(state, request, "activity", ident)
    fields(activity, "course_id", "activity_type", "status")
    course = _read(state, request, "course", activity["course_id"])
    return activity, course

def _textbook(course, activity):
    return course.get("course_type") == "mastery" and activity.get("learning_mode", course.get("learning_mode")) == "textbook" and activity.get("activity_type") == "lesson"

def _context(state, request, session_id, ready=True, *, allow_pending_cloud=False, allow_pending_close=False):
    session = _read(state, request, "session", session_id)
    require(session.get("status") == "active", "SESSION_CLOSED", "A current active session is required.")
    activity, course = _course_activity(state, request, session["activity_id"])
    require(course.get("status") == "ongoing" and not course.get("paused") and not course.get("retired"), "COURSE_NOT_ONGOING", "Resume an ongoing course explicitly before teaching.")
    require(activity.get("status") == "ongoing" or (allow_pending_close and
            activity.get("activity_type") in ("exercise", "lesson") and activity.get("status") == "pending_close"),
            "ACTIVITY_NOT_ONGOING", "The activity must be ongoing.")
    if ready:
        require(session.get("readiness") == "ready", "SOURCE_SCAN_REQUIRED", "Current-session source delivery is incomplete.")
        # Opening is a prerequisite of legacy cursor recovery. Read the cursor
        # as a version-bound dependency here without granting permission to
        # modify an unresolved migration cursor; teaching actions use _cursor.
        cursor = get(state, "cursor", session["activity_id"], required=False) or {}
        if cursor:
            require(request.get("expected", {}).get(key("cursor", session["activity_id"])) == version(state, "cursor", session["activity_id"]),
                    "STALE_OBJECT", "Expected current version of the session cursor.")
        require(allow_pending_cloud or cursor.get("cloud_anchor", {}).get("status") != "pending_mapping",
                "CLOUD_ANCHOR_PENDING", "Map the saved cloud position to this activity before continuing teaching.")
        if _textbook(course, activity):
            require(activity.get("scope_id") == session.get("scope_id") and activity.get("preparation_id") == session.get("preparation_id"), "SOURCE_CHANGED", "Preparation or Scope changed after session start.")
            scan = get(state, "scan", session.get("scan_id", "missing"))
            require(scan["session_id"] == session_id and scan["scope_id"] == session["scope_id"], "SCAN_SESSION_MISMATCH", "Historical scans cannot authorize this session.")
            from .lesson_segments import context_page_ids
            for page_id in context_page_ids(state, request, session):
                _page_current(state, request, page_id)
    return session, activity, course

def _objects(state, kind):
    return [(v["id"], deepcopy(v["data"])) for v in state.get("objects", {}).values() if v.get("kind") == kind]

def _question_mark(q):
    """How often a question was reopened or had another merged into it; a rise means the learner raised it again."""
    return len(q.get("reopenings", [])) + len(q.get("merged_sources", []))

def held_questions(state, activity_id):
    """Questions that stay open but hold no gate, with the block holding each: suspended with a deferred block (DEV13c-1
    ◆d) or carried past a block the teacher moved on from (DEV13c-1b ◆6). One reopened, or with another question merged
    into it, after it was held counts at the current gate again (◆7); records without marks (dev17) keep holding it."""
    held = {}
    for bid, b in _objects(state, "block"):
        if b.get("activity_id") != activity_id:
            continue
        deferral = b.get("deferral") or {}
        records = [("suspended", deferral, "suspended_question_ids")] if "revisit" not in deferral else []
        records += [("carried", record, "carried_question_ids") for record in [b.get("proceed") or {}] + b.get("proceed_history", [])]
        for held_as, record, field in records:
            marks = record.get("question_marks")
            for qid in record.get(field, []):
                q = get(state, "question", qid, False)
                if marks is not None and q is not None and _question_mark(q) > marks.get(qid, 0):
                    continue
                held[qid] = {"block_id": bid, "held_as": held_as}
    return held

def _suspended_question_ids(state, activity_id):
    return set(held_questions(state, activity_id))

def _unclosed_questions(state, activity_id, gate=False):
    suspended = _suspended_question_ids(state, activity_id) if gate else set()
    return [(i, q) for i, q in _objects(state, "question") if q.get("activity_id") == activity_id and q.get("status") not in {"closed", "merged"} and i not in suspended]

def _page_current(state, request, page_id):
    page = get(state, "page", page_id)
    require(not page.get("migration_requires_reconciliation"), "MIGRATION_RECONCILIATION_REQUIRED", "This legacy page has unresolved source or text evidence.")
    source = get(state, "source", page["source_id"])
    require(not source.get("migration_requires_reconciliation"), "MIGRATION_RECONCILIATION_REQUIRED", "Reconcile the source identity before using its pages.")
    require(page.get("verification", {}).get("status") == "verified" and page["verification"].get("source_document_sha256") == source.get("content_sha256"), "UNVERIFIED_PAGE", "Only a source-bound verified page may be prepared or taught.")
    require(digest(page.get("verified_text", "")) == page.get("verified_text_sha256"),
            "PAGE_TEXT_STORED_INVALID", "Verified page text no longer matches its immutable hash.")
    head = _read(state, request, "page_head", f"{page['source_id']}/{page['pdf_page_index']}", False)
    require(head is not None and head["page_id"] == page_id, "PAGE_SUPERSEDED", "A verified current page head is required; reconcile or prepare the corrected revision.")
    return page

def _class_anchor(session_id, session):
    return session.get("class_session_id", session_id)

def _standing_judgment(judgments, response_id):
    """An answer's standing judgment is its last one: a correction appends and never rewrites."""
    return next((j for j in reversed(judgments) if j.get("response_id") == response_id), None)

def _timestamp(value):
    try: result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, TypeError, AttributeError): raise DomainError("INVALID_TIME", "Use an ISO timestamp with timezone.")
    require(result.tzinfo is not None, "INVALID_TIME", "A timezone is required.")
    return result
