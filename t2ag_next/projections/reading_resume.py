"""Minimal, read-only AR selection, opt-in excerpts and field-only save receipts."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import re

from t2ag_next.core.model import DomainError, key, require, version
from t2ag_next.domains.reading_notes import note_members, validate_materials
from t2ag_next.domains.reading_sources import books, documents, resolve_selected, validate_resources, verify_file


_AGREEMENT_REQUEST = {"reading_id", "book_id", "document_id", "history_index", "recipient", "purpose"}
_AGREEMENT_GRANT = _AGREEMENT_REQUEST | {"instance_id", "source", "sha256", "active"}


def _agreement_permitted(grant, request):
    if (not isinstance(grant, dict) or grant.keys() != _AGREEMENT_GRANT
            or not isinstance(request, dict) or request.keys() != _AGREEMENT_REQUEST):
        return False
    labels = ("instance_id", "reading_id", "book_id", "document_id", "source", "sha256")
    return (grant["active"] is True and grant["recipient"] == "current"
            and grant["purpose"] == "resume_reading"
            and type(grant["history_index"]) is int and grant["history_index"] >= 0
            and type(request["history_index"]) is int
            and all(request[k] == grant[k] for k in _AGREEMENT_REQUEST)
            and all(isinstance(grant[k], str) and grant[k].strip() for k in labels)
            and re.fullmatch(r"[0-9a-f]{64}", grant["sha256"]) is not None)


def read_agreement(snapshot, grant, request) -> str | None:
    """Retrieve one whole statement for the current reader, never infer a pending task.

    The trusted caller supplies a fresh Journal snapshot and independent current
    permission. Do not use get(state, ...), which copies the entire history.
    """
    if not _agreement_permitted(grant, request):
        return None
    rid, bid, did = grant["reading_id"], grant["book_id"], grant["document_id"]
    try:
        basis, state = snapshot["basis"], snapshot["state"]
        if (basis["instance_id"] != grant["instance_id"] or type(basis["revision"]) is not int
                or type(state["revision"]) is not int or basis["revision"] != state["revision"]):
            return None
        obj = state["objects"][key("reading", rid)]
        reading = obj["data"]
        inactive = ("retired", "history_only", "migration_requires_reconciliation")
        if (obj["kind"] != "reading" or obj["id"] != rid
                or any(reading.get(name) for name in inactive)
                or reading["status"] != "recording"):
            return None
        book = reading["books"][bid]
        if (any(book.get(name) for name in inactive) or book["status"] != "reading"
                or book["current_document_id"] != did
                or not book["documents"][did]["stop"]):
            return None
        resolve_selected(reading, bid, did)
        history = reading["reading_history"]
        if not isinstance(history, list):
            return None
        member = history[grant["history_index"]]
        p = member["payload"]
        if (member["action"] != "reading.progress.record"
                or (p["id"], p["book_id"], p["document_id"]) != (rid, bid, did)
                or not (p.get("stop") or p.get("ranges"))):
            return None
        actor = member["actor"]
        if actor["role"] != "student" or actor["source"] != grant["source"]:
            return None
        text = actor["text"]
        if (not isinstance(text, str) or not text.strip()
                or sha256(text.encode("utf-8")).hexdigest() != grant["sha256"]):
            return None
        return text
    except (DomainError, KeyError, IndexError, TypeError, UnicodeEncodeError):
        return None


def _neutral_stop(stop):
    # Only coordinates validated at progress entry belong in candidate lists.
    fields = ("page", "printed_page", "chapter", "section", "paragraph", "position", "edge")
    return {k: stop[k] for k in fields if stop and k in stop} or None


def _select(state, reading_id, book_id):
    readings = {o["id"]: o["data"] for o in state["objects"].values() if o["kind"] == "reading"}
    numbers = [int(m[1]) for rid in readings if (m := re.fullmatch(r"AR-?(\d+)", rid))]
    result = {"next_reading_id": f"AR{max(numbers, default=0) + 1:04d}", "versions": {}}
    if reading_id in readings:
        result["versions"][key("reading", reading_id)] = version(state, "reading", reading_id)
        result.update(reading_id=reading_id, reading_status=readings[reading_id]["status"])
    choices = []
    active = []
    list_all = book_id == "*"
    title = book_id.strip().casefold() if book_id is not None else None
    for rid, reading in readings.items():
        if reading_id is not None and rid != reading_id:
            continue
        if (list_all or reading_id is None) and reading["status"] not in ("recording", "paused"):
            continue
        for bid, book in books(reading).items():
            if book_id is not None and not list_all and bid != book_id and book["title"].strip().casefold() != title:
                continue
            progress = reading.get("books", {}).get(bid, {})
            did = progress.get("current_document_id")
            stop = progress.get("documents", {}).get(did, {}).get("stop")
            candidate = {"reading_id": rid, "book_id": bid, "title": book["title"], "edition": book["edition"],
                         "document_id": did, "stop": _neutral_stop(stop),
                         "reading_status": reading["status"], "book_status": progress.get("status", "registered")}
            choices.append(candidate)
            if reading["status"] == "recording" and candidate["book_status"] == "reading":
                active.append(candidate)
    # A title may match several editions or another book's ID. Do not use
    # activity to break ties when the reader named a book.
    if book_id is None and active:
        choices = active
    if list_all or len(choices) != 1 or not (active or book_id is not None):
        missing = (book_id is not None and not list_all) or (reading_id is not None and reading_id not in readings)
        result.update(status="choose_book" if choices else "not_found" if missing else "empty", candidates=choices)
        return result, None
    result.update(choices[0])
    rid = result["reading_id"]
    result["versions"][key("reading", rid)] = version(state, "reading", rid)
    student = version(state, "student", "current")
    if student is not None:
        result["versions"]["student/current"] = student
    return result, readings[rid]


# A coordinate with no edge covers its unit in a reported range. For a stop
# without an edge, the end of that unit is unknown. Never order encoded labels.
_EDGES = {"start": 0, "before": 0, "before_heading": 0, "after_heading": 1, "after": 2, "end": 2}


def _before(left, right, left_edge, right_edge):
    if not left or not right:
        return False
    a = _EDGES.get(left.get("edge"), left_edge)
    b = _EDGES.get(right.get("edge"), right_edge)
    fields = ("page", "printed_page", "chapter", "section", "position", "paragraph")
    for index, field in enumerate(fields):
        x, y = left.get(field), right.get(field)
        if x == y:
            continue
        if x is None or y is None:
            # Only a common, coarser unit can contain a more precise point.
            coarse = left if x is None else right
            if not set(coarse).intersection(fields[:index]) or set(coarse).intersection(fields[index:]):
                return False
            return a == 0 if x is None else b == 2
        return type(x) is type(y) is int and x < y and field != "position"
    return a <= b


def _covered(progress, start, end, strict):
    if not _before(start, end, 0, 2):
        return False
    if strict and not _before(end, progress.get("stop"), 2, 0):
        return False
    return any(_before(r["start"], start, 0, 0) and _before(end, r["end"], 2, 2)
               for r in progress.get("ranges", []))


def _note_visibility(progress, point, strict, preview):
    """A reaction establishes its own trigger, never a whole page or interval."""
    if strict:
        return "full" if _covered(progress, point, point, True) else None
    stop = progress.get("stop")
    if preview or not stop or point == stop:
        return "full"
    if _before(point, stop, 2, 0):
        return "full" if _covered(progress, point, point, False) else "reaction_only"
    # A paragraph number cannot be compared to a section number on that page.
    # Do not expand a quotation or supplement across the unknown boundary.
    if (point.get("page") is not None and point["page"] == stop.get("page")
            and not _before(stop, point, 0, 0)
            and ("paragraph" in point and "section" in stop or "section" in point and "paragraph" in stop)):
        return "reaction_only"
    return None


def _notes(state, reading, result, progress, chapter, section, preview):
    members = note_members(state, result["reading_id"], result["book_id"], result["document_id"],
                           chapter=chapter, section=section)
    # Checkpoints may sort keys lexically. A later confirmation must win even
    # for N9 then N10 in the same transaction.
    order = {identity: i for i, identity in enumerate(reading.get("note_ids", []) + reading.get("supplement_ids", []))}
    rows = sorted(members, key=lambda pair: order.get(pair[0], len(order)))
    visible = {}
    for identity, row in rows:
        if row.get("supplements"):
            continue
        visibility = _note_visibility(progress, row["location"], result["no_lookahead"], preview)
        if visibility is None:
            continue
        fields = ("location", "reaction", "body", "occurred_at", "chapter", "section")
        item = {"id": identity, **{k: deepcopy(row[k]) for k in fields if k in row}}
        if visibility == "reaction_only":
            item["visibility"] = visibility
        item["supplements"] = []
        visible[identity] = item
        result["versions"][key("reading_note", identity)] = version(state, "reading_note", identity)
    for identity, row in rows:
        target = visible.get(row.get("supplements", identity))
        if target is None or row["location"] != target["location"] or target.get("visibility") == "reaction_only":
            continue
        status = row.get("quote_status")
        if row.get("supplements"):
            fields = ("body", "occurred_at", "quote_status")
            target["supplements"].append({"id": identity, **{k: deepcopy(row[k]) for k in fields if k in row}})
        if status == "confirmed":
            target.update(quote_status=status, quote=row["quote"], quote_note_id=identity)
        elif status and target.get("quote_status") != "confirmed":
            target["quote_status"] = status
    return list(visible.values())


def _material(reading, result, progress, identity):
    if result["source"]["status"] != "verified":
        return {"material_status": "source_required"}
    resources = reading["resources"]
    sources = [r for r in resources if isinstance(r, dict) and r.get("role") in ("book", "document")]
    items = [r for r in resources if isinstance(r, dict) and r.get("role") == "material"
             and isinstance(r.get("identity"), str)
             and (r.get("book_id"), r.get("document_id")) == (result["book_id"], result["document_id"])]
    # A historical role was free-form. Check the requested record and any
    # proposed replacement against today's shape, ownership and provenance.
    valid = []
    for candidate in items:
        if candidate["identity"] != identity and candidate.get("replaces") != identity:
            continue
        try:
            validate_resources([r for r in resources if r is not candidate], [candidate])
            validate_materials({"resources": sources + items}, [candidate])
        except DomainError:
            continue
        valid.append(candidate)
    item = next((r for r in valid if r["identity"] == identity), None)
    if item is None:
        if any(r["identity"] == identity and isinstance(r.get("source_sha256"), str)
               and r["source_sha256"] != result["source"]["sha256"] for r in items):
            return {"material_status": "source_changed"}
        return {"material_status": "not_found"}
    if any(r.get("replaces") == identity for r in valid):
        return {"material_status": "replaced"}
    extent = item["range"]
    covered = _covered(progress, extent["start"], extent["end"], result["no_lookahead"])
    if not covered and (result["preview"] != "on_demand" or not _before(extent["start"], extent["end"], 0, 2)):
        return {"material_status": "outside_range"}
    # Titles, explanations and other attached JSON can refer outside this excerpt.
    return {"material_status": "available" if covered else "preview",
            "material": {k: deepcopy(item[k]) for k in ("identity", "kind", "range", "body", "replaces") if k in item}}


def _next_action(view, source_supplied):
    """Explain the effective mode without authorizing retrieval or changing state."""
    if view["reading_status"] != "recording" or view["book_status"] != "reading":
        return "report_status_and_saved_position_only"
    if not view["stop"]:
        return "report_no_saved_stop"
    if source_supplied and view["source"]["status"] != "verified":
        return "report_stop_saved_mode_and_source_problem_only"
    if view["mode"] == "ask":
        return "report_stop_then_wait_for_reader_question"
    if view["no_lookahead"]:
        return "report_stop_without_looking_ahead"
    if view["mode"] == "headings":
        if not view["document"].get("sha256"):
            return "report_stop_saved_mode_and_source_problem_only"
        return "verify_original_then_show_section_headings_only"
    return "continue_from_stop"


def resume(state, reading_id=None, *, book_id=None, document_id=None, no_lookahead=False,
           preview=None, source=None, notes=False, chapter=None, section=None, material=None):
    """Select by AR, book edition and document. No implicit source I/O or writes."""
    require(preview in (None, "off", "on_demand"), "READING_PREFERENCES", "Use off or on_demand.")
    result, reading = _select(state, reading_id, book_id)
    if reading is None:
        result["next_action"] = {"empty": "report_no_available_books", "choose_book": "choose_book",
                                 "not_found": "report_selection_not_found"}[result["status"]]
        return result
    bid = result["book_id"]
    book = reading.get("books", {}).get(bid, {})
    prefs = book.get("preferences", {})
    preferences = {"mode": prefs.get("mode", "continue"), "preview": prefs.get("preview", "off")}
    available = documents(reading, bid)
    if document_id is None:
        document_id = book.get("current_document_id")
        if document_id is None and len(available) == 1:
            document_id = next(iter(available))
    doc = available.get(document_id)
    progress = book.get("documents", {}).get(document_id, {}) if doc else {}
    result.update(status="selected", preferences=preferences, document_id=document_id if doc else None,
                  stop=_neutral_stop(progress.get("stop")), next=progress.get("next"),
                  mode=progress.get("next") or preferences["mode"], no_lookahead=no_lookahead,
                  preview="off" if no_lookahead else preview or preferences["preview"])
    if doc is None:
        result.update(status="not_found" if document_id is not None else "choose_document",
                      document_ids=list(available),
                      next_action="report_selection_not_found" if document_id is not None else
                                  "choose_document" if available else "report_no_registered_documents")
        return result
    result["document"] = {k: doc[k] for k in ("medium", "locator", "sha256", "page_count") if k in doc}
    result["source"] = verify_file(doc, source) if source is not None else {"status": "unverified"}
    if result["reading_status"] == "recording" and result["book_status"] == "paused":
        # A location query gets the same view. Only the reader can supply
        # the intent and attribution needed to turn this hint into a write.
        result["next_action"] = "if_explicitly_resuming_book_resume_only_this_book_otherwise_report_stop"
        result["resume_if_requested"] = {
            "action": "reading.progress.record",
            "payload": {"id": result["reading_id"], "book_id": bid, "status": "reading"},
        }
    else:
        result["next_action"] = _next_action(result, source is not None)
    if notes:
        result["notes"] = ([] if source is not None and result["source"]["status"] != "verified" else
                           _notes(state, reading, result, progress, chapter, section, preview == "on_demand"))
    if material is not None:
        result.update(_material(reading, result, progress, material))
    return result


# Only known target names may reach the caller. In particular, an extension
# silently discarded by an older writer must not turn into a verified field.
READING_FIELDS = {
    "reading.create": {"id", "kind", "intent", "resources"},
    "reading.resources.append": {"id", "reading_id", "resources"},
    "reading.transition": {"id", "status", "course_id", "scope"},
    "reading.note.record": {"id", "reading_id", "book_id", "document_id", "location", "reaction", "body",
                            "evidence", "utterance", "supplements", "quote", "quote_status", "reply",
                            "chapter", "section", "occurred_at"},
    "reading.progress.record": {"id", "book_id", "document_id", "stop", "next", "ranges", "status"},
    "reading.preferences.set": {"id", "book_id", "mode", "preview"},
    "time.record": {"id", "quality", "started_at", "seconds", "anchor", "corrects"},
}


def _check(step, saved):
    action, p = step["action"], step["payload"]
    check = {"request_id": step["request_id"], "verified": [], "unverified": []}
    if action not in READING_FIELDS:
        check["unverified"].append("unsupported_action")
        return check
    check["action"] = action
    target = READING_FIELDS[action]
    checks = {}
    rid = p["reading_id"] if action in ("reading.resources.append", "reading.note.record") else p["id"]
    ar = saved.get(("reading", rid), {})
    actual = ar
    actor = None
    if action == "reading.note.record":
        actual = saved.get(("reading_note", p["id"]), {})
        actor = actual.get("attribution", {})
        links = "supplement_ids" if "supplements" in p else "note_ids"
        checks["linked"] = p["id"] in ar.get(links, [])
    elif action == "time.record":
        actual = saved.get(("timespan", p["id"]), {})
        actor = actual.get("provenance", {})
    elif action in ("reading.progress.record", "reading.preferences.set"):
        book = ar.get("books", {}).get(p["book_id"], {})
        history = next((r for r in reversed(ar.get("reading_history", []))
                        if r["action"] == action and r["payload"] == p), {})
        actor = history.get("actor", {})
        checks.update(book_id=bool(book), history=bool(history))
        if action == "reading.preferences.set":
            actual = book.get("preferences", {})
        else:
            doc = book.get("documents", {}).get(p.get("document_id"), {})
            if "document_id" in p:
                checks["document_id"] = bool(doc) if "stop" in p or p.get("ranges") else bool(history)
            if "stop" in p:
                checks.update(current_document_id=book.get("current_document_id") == p["document_id"],
                              next="next" in doc and doc["next"] == p.get("next"))
            if "ranges" in p:
                ranges = p["ranges"]
                checks["ranges"] = not ranges or doc.get("ranges", [])[-len(ranges):] == ranges
            actual = {**doc, "status": book.get("status")}
    elif action in ("reading.create", "reading.resources.append"):
        if action == "reading.create":
            actor = ar.get("provenance", {})
        else:
            # Append's payload id identifies the operation, not a stored object.
            checks["reading_id"] = bool(ar)
        if "resources" in p:
            resources = p["resources"]
            stored = ar.get("resources", [])
            checks["resources"] = "resources" in ar and (stored[:len(resources)] == resources
                if action == "reading.create" else all(item in stored for item in resources))
    if action != "reading.resources.append":
        checks["id"] = bool(ar if action.startswith("reading.") and action != "reading.note.record" else actual)
    if actor is not None:
        for name in ("role", "text", "source"):
            checks[f"actor.{name}"] = name in actor and actor[name] == step.get("actor", {}).get(name)
    for name in sorted((p.keys() & target) - {"id"}):
        if name not in checks:
            checks[name] = name in actual and actual[name] == p[name]
    if p.keys() - target:
        checks["unsupported_fields"] = False
    for name, matched in checks.items():
        check["verified" if matched else "unverified"].append(name)
    return check


def compact_receipt(result, request=None):
    """Compare submitted fields against the committed effects, including lookup."""
    if not result.get("ok"):
        return compact_error(result)
    request = request or result.get("request") or {}
    saved = {(e["kind"], e["id"]): e["data"] for e in result["effects"]
             if e["kind"] in ("reading", "reading_note", "timespan")}
    versions = {key(kind, identity): result["revision"] for kind, identity in saved}
    steps = request["payload"]["steps"] if request.get("action") == "__journal_batch__" else request.get("steps", [request])
    checks = [_check(step, saved) for step in steps] if request and request.get("request_id") == result["request_id"] else []
    verified = bool(checks) and not any(c["unverified"] for c in checks)
    receipt = {"ok": True, "persistence": "committed", "request_id": result["request_id"],
               "revision": result["revision"], "replayed": result["replayed"], "versions": versions,
               "verified": verified, "checks": checks}
    if result.get("stream") in ("transactions", "governance"):
        receipt["stream"] = result["stream"]
    if not verified:
        receipt["next_action"] = "Keep the original request ID. Verify missing fields without resubmitting."
    return receipt


def compact_error(result):
    """Keep the actionable code and original parent ID. Never relay exception text."""
    persistence = result.get("persistence")
    if persistence not in ("committed", "rejected"):
        persistence = "unknown"
    code = result.get("code")
    if not isinstance(code, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,79}", code):
        code = "OPERATION_FAILED"
    details = result.get("details")
    details = details if isinstance(details, dict) else {}
    disposition = result.get("disposition") or {}
    identity = result.get("request_id") or disposition.get("request_id") or details.get("request_id")
    error = {"ok": False, "code": code, "persistence": persistence}
    if isinstance(identity, str):
        error["request_id"] = identity
    if type(details.get("step_index")) is int:
        error["step_index"] = details["step_index"]
    if result.get("stream") in ("transactions", "governance"):
        error["stream"] = result["stream"]
    if persistence != "rejected" or code == "REQUEST_ID_REUSED":
        error["next_action"] = "Look up the original request or batch ID before any write. Do not duplicate a commit."
    else:
        error["next_action"] = "No changes committed by this attempt. Check the rejected input and current versions."
    return error
