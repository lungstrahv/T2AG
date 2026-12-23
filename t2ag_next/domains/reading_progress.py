"""Student-reported reading progress, durable preferences and reading time anchors."""
from copy import deepcopy
from datetime import datetime
from math import isfinite

from t2ag_next.core.model import DomainError, fields, require, require_student, version
from t2ag_next.domains.common import _read


_MODES = ("continue", "ask", "headings")


def _recording(reading):
    require(reading.get("status") == "recording", "READING_STATE",
            "Resume the reading activity before recording new reading facts.")


def _preferences(book_state, payload):
    require(set(payload) <= {"id", "book_id", "mode", "preview"} and ("mode" in payload or "preview" in payload),
            "READING_PREFERENCES", "Specify the book's lasting mode or preview preference.")
    if "mode" in payload:
        require(payload["mode"] in _MODES, "READING_PREFERENCES", "Use continue, ask or headings.")
        book_state["preferences"]["mode"] = payload["mode"]
    if "preview" in payload:
        require(payload["preview"] in ("off", "on_demand"), "READING_PREFERENCES", "Use off or on_demand.")
        book_state["preferences"]["preview"] = payload["preview"]


def _validate_range(interval, book, document):
    from t2ag_next.domains.reading_sources import validate_location

    require(isinstance(interval, dict) and set(interval) == {"start", "end"},
            "READING_PROGRESS", "Each reported interval needs start and end positions.")
    start, end = interval["start"], interval["end"]
    validate_location(start, book, document)
    validate_location(end, book, document)
    # Compare only shared numeric coordinates. A new page can restart paragraph numbering.
    for field in ("page", "printed_page", "chapter", "section", "paragraph"):
        left, right = start.get(field), end.get(field)
        if left != right:
            if isinstance(left, int) and isinstance(right, int):
                require(left < right, "READING_PROGRESS", "A reading interval cannot run backwards.")
            break


def _progress(book_state, payload, book, document):
    from t2ag_next.domains.reading_sources import validate_location

    require(set(payload) <= {"id", "book_id", "document_id", "stop", "next", "ranges", "status"},
            "READING_PROGRESS", "Record a stop, reported intervals or a single-book status.")
    ranges = payload.get("ranges", [])
    require(isinstance(ranges, list) and ("stop" in payload or ranges or "status" in payload),
            "READING_PROGRESS", "Give a stop, nonempty ranges or a book status.")
    require("next" not in payload or ("stop" in payload and payload["next"] in _MODES),
            "READING_PROGRESS", "A next action belongs to the stop being recorded.")
    if book_state["status"] == "paused":
        require(payload.get("status") == "reading", "READING_STATE", "Explicitly resume this book first.")
    if "status" in payload:
        require(payload["status"] in ("reading", "paused"), "READING_STATE",
                "Choose reading or paused for a single book.")
        require("stop" in payload or ranges or payload["status"] != book_state["status"],
                "READING_STATE", "This book already has that status.")
        book_state["status"] = payload["status"]
    if "stop" not in payload and not ranges:
        return

    fields(payload, "document_id")
    if book_state["status"] == "registered":
        book_state["status"] = "reading"
    document_id = payload["document_id"]
    progress = book_state["documents"].setdefault(document_id, {"stop": None, "next": None, "ranges": []})
    for interval in ranges:
        _validate_range(interval, book, document)
    progress["ranges"].extend(deepcopy(ranges))
    if "stop" in payload:
        validate_location(payload["stop"], book, document)
        progress["stop"] = deepcopy(payload["stop"])
        progress["next"] = payload.get("next")
        book_state["current_document_id"] = document_id


def update_reading(reading, request):
    """Return a new AR body, retaining the attributed statements outside the resume fields."""
    from t2ag_next.domains.reading_sources import resolve

    _recording(reading)
    actor = require_student(request)
    require(isinstance(actor["source"], str) and actor["source"].strip(),
            "MISSING_FIELD", "Retain the source of the student's statement.")
    payload = request.get("payload")
    fields(payload, "id", "book_id")
    if "document_id" in payload:
        fields(payload, "document_id")
    book_id = payload["book_id"]
    book, document = resolve(reading, book_id, payload.get("document_id"))
    result = deepcopy(reading)
    book_state = result.setdefault("books", {}).setdefault(book_id, {
        "status": "registered", "current_document_id": None,
        "preferences": {"mode": "continue", "preview": "off"}, "documents": {},
    })
    action = request.get("action")
    if action == "reading.preferences.set":
        _preferences(book_state, payload)
    else:
        require(action == "reading.progress.record", "READING_PROGRESS", "Use a reading progress action.")
        _progress(book_state, payload, book, document)
    result.setdefault("reading_history", []).append({
        "action": action, "payload": deepcopy(payload), "actor": actor,
    })
    return result


def validate_transition(payload):
    """Keep whole-activity transitions independent of the book being read."""
    fields(payload, "id")
    allowed = {"id", "status"}
    if payload.get("status") == "upgraded":
        allowed.update(("course_id", "scope"))
    require(set(payload) <= allowed, "READING_TRANSITION_FIELDS",
            "Use reading.progress.record for book progress and reading.preferences.set for preferences.")
    fields(payload, "status")
    require(isinstance(payload["status"], str), "READING_STATE", "Specify a reading activity status.")


def validate_time(state, request):
    """Bind a reading timespan before common time.record and correction checks."""
    payload = request["payload"]
    anchor = payload.get("anchor")
    if not isinstance(anchor, dict) or anchor.get("anchor_kind") != "reading":
        return

    from t2ag_next.domains.reading_sources import books, resolve

    fields(anchor, "anchor_id")
    require(not {"course_id", "activity_id", "session_id", "reading_id", "book_id", "document_id"}.intersection(payload)
            and set(anchor) <= {"anchor_kind", "anchor_id", "book_id", "document_id"},
            "SPAN_IDENTITY", "A reading span has a single owner, specified in its reading anchor.")
    reading = _read(state, request, "reading", anchor["anchor_id"])
    _recording(reading)
    if version(state, "student", "current") is not None:
        _read(state, request, "student", "current")
    if "book_id" in anchor or "document_id" in anchor or books(reading):
        fields(anchor, "book_id", "document_id")
        resolve(reading, anchor["book_id"], anchor["document_id"])
    elif payload.get("quality") == "unknown":
        return  # Retain the old unknown-duration rules for unstructured ARs.
    fields(payload, "quality", "seconds", "started_at")
    require(payload["quality"] in ("estimated", "exact"), "TIME_QUALITY",
            "Record a reading span only when its duration and start are known.")
    seconds = payload["seconds"]
    require((type(seconds) is int or (type(seconds) is float and isfinite(seconds))) and seconds > 0,
            "DURATION", "Reading duration must be positive seconds.")
    start = payload["started_at"]
    require(isinstance(start, str), "READING_DATE", "Give an ISO start with a timezone.")
    try:
        parsed = datetime.fromisoformat(start.replace("Z", "+00:00"))
    except ValueError as error:
        raise DomainError("READING_DATE", "Invalid reading start time.") from error
    require(parsed.tzinfo is not None, "TIMEZONE_REQUIRED", "Reading time needs an explicit timezone.")
