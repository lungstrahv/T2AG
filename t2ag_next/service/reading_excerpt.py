"""Return one independently authorized reading-note span for a learner's own correction."""
from copy import copy
import re

from t2ag_next.core.model import DomainError, key
from t2ag_next.domains import originals, reading_notes, reading_sources
from t2ag_next.domains.course import episode_evidence, exercise_arrangements, exercise_continuation
from t2ag_next.projections.reading_resume import _covered


_REQUEST = {"reading_id", "book_id", "document_id", "note_id", "course_id", "activity_id",
            "problem_id", "attempt_id", "recipient", "purpose", "action"}
_LABELS = _REQUEST | {"instance_id", "authority", "grant_source", "edition", "document_sha256",
                      "utterance_source", "field", "sha256", "review_id"}
_GRANT = _LABELS | {"active", "note_version", "start", "end"}


def _permitted(request, grant):
    return (isinstance(request, dict) and request.keys() == _REQUEST
            and isinstance(grant, dict) and grant.keys() == _GRANT
            and grant["active"] is True and grant["authority"] == "student"
            and grant["recipient"] == "self" and grant["purpose"] == "exercise_self_check"
            and grant["action"] == "quote" and grant["field"] == "body"
            and all(isinstance(grant[k], str) and grant[k].strip() for k in _LABELS)
            and all(re.fullmatch("[0-9a-f]{64}", grant[k]) for k in ("sha256", "document_sha256"))
            and all(request[k] == grant[k] for k in _REQUEST)
            and all(type(grant[k]) is int for k in ("note_version", "start", "end"))
            and grant["note_version"] > 0 and 0 <= grant["start"] < grant["end"])


def _pick(data, *names):
    return {k: data[k] for k in names if k in data}


def _assessment_view(state, grant, attempt):
    """Narrow objects before domain get() copies them. Keep the whole review chain."""
    pid, attempt_id = grant["problem_id"], grant["attempt_id"]
    objects = state["objects"].copy()

    def select(kind, identity, *names):
        name = key(kind, identity)
        row = objects[name]
        data = _pick(row["data"], "history_only", "migration_requires_reconciliation", *names)
        objects[name] = {**row, "data": data}
        return data

    select("course", grant["course_id"], "status")
    select("activity", grant["activity_id"], "course_id")
    episode = {"kind": "attempt", "id": attempt_id, "problem_id": pid}
    member = select("attempt", attempt_id, "activity_id", "criterion_id", "retired", "status")
    member["answers"] = [{"problem_id": pid}]
    member["episode_declarations"] = [
        _pick(d, "target", "declaration_id", "fact_type", "operation", "supersedes", "claim")
        for d in attempt.get("episode_declarations", []) if d["target"] == episode]
    select("criterion", attempt["criterion_id"], "target_kind", "target_id", "problem_ids")
    for rid, review in episode_evidence._rows(state, "review"):
        if review.get("attempt_id") != attempt_id:
            continue
        row = select("review", rid, "attempt_id", "criterion_id", "supersedes")
        if row["criterion_id"] != attempt["criterion_id"]:
            return None
        row["teacher"] = _pick(review.get("teacher") or {}, "role")
        row["ratings"] = [_pick(r, "problem_id", "score", "verdict")
                          for r in review["ratings"] if r["problem_id"] == pid]
    # Ordinary reflection reviews rely on this snapshot's journal-bound
    # append lookup. A plain dict would fall back to research-only metadata.
    view = copy(state)
    view["objects"] = objects
    return view


def _correction(state, grant):
    aid, cid = grant["activity_id"], grant["course_id"]
    pid, attempt_id = grant["problem_id"], grant["attempt_id"]
    activity = state["objects"][key("activity", aid)]["data"]
    course = state["objects"][key("course", cid)]["data"]
    exercise = state["objects"][key("exercise", aid)]["data"]
    if (activity["course_id"] != cid or course["current_activity_id"] != aid
            or activity["activity_type"] != "exercise" or activity["status"] != "ongoing"
            or exercise["activity_id"] != aid or exercise["course_id"] != cid
            or activity.get("retired") or exercise.get("retired")
            or exercise_continuation._historical(course, activity, exercise)
            or any(exam.get("status") in ("open", "submitted", "flagged")
                   and (exam.get("course_id") == cid or exam.get("activity_id") == aid)
                   for _, exam in episode_evidence._rows(state, "exam"))):
        return None
    objects = state["objects"].copy()
    cursor = key("cursor", aid)
    if cursor in objects:
        objects[cursor] = {"data": _pick(objects[cursor]["data"], "waiting_for", "cloud_anchor", "uncertainties"),
                           "kind": "cursor"}
    if exercise_continuation._restrictions({"objects": objects}, aid, course, activity, None):
        return None
    allowed = {(attempt_id, pid)}
    latest, _ = exercise_continuation._latest(state, aid, exercise, allowed)
    if pid not in latest:
        return None
    _, attempt, answer = latest[pid]
    if sum(a["problem_id"] == pid for a in attempt["answers"]) != 1:
        return None
    view = _assessment_view(state, grant, attempt)
    if view is None:
        return None
    episode = {"kind": "attempt", "id": attempt_id, "problem_id": pid}
    record = episode_evidence.read_episode(view, episode)
    item = exercise_continuation._classify(view, exercise, pid, latest[pid], record, has_review=True)
    if item["status"] != "reviewed" or item["review_id"] != grant["review_id"]:
        return None
    # The original-word verifier requires the actor's text. A shared submission
    # stores it only for the entire attempt. Leave such quotations unverified
    # without blocking steps that do not depend on a quotation of this answer.
    if len(attempt["answers"]) == 1:
        member = view["objects"][key("attempt", attempt_id)]["data"]
        member.update(student=attempt["student"], answers=[answer])
    steps = exercise_arrangements.derive_steps(view, aid, cid, [item], allowed=allowed)
    corrections = [s["note_id"] for s in steps if s["kind"] == "self_correct" and s["status"] == "active"]
    if len(corrections) == 1 and not any(s["kind"] == "discussion" for s in steps):
        return corrections[0], item["criterion_id"]
    return None


def _prepare(snapshot, grant):
    state, basis = snapshot["state"], snapshot["basis"]
    if (basis["instance_id"] != grant["instance_id"] or type(basis["revision"]) is not int
            or type(state["revision"]) is not int or basis["revision"] != state["revision"]
            or grant["note_version"] > state["revision"]):
        return None
    correction = _correction(state, grant)
    if not correction:
        return None
    rid, bid, did, nid = (grant[k] for k in ("reading_id", "book_id", "document_id", "note_id"))
    owner = state["objects"][key("reading", rid)]
    reading = owner["data"]
    originals._available(reading)
    progress = reading["books"][bid]
    originals._available(progress)
    if (owner["kind"] != "reading" or owner["id"] != rid
            or reading["status"] != "recording" or progress["status"] != "reading"
            or progress["current_document_id"] != did or not progress["documents"][did]["stop"]
            or not isinstance(reading["note_ids"], list)
            or reading["note_ids"].count(nid) != 1):
        return None
    book, document = reading_sources.resolve_selected(reading, bid, did)
    if book["edition"] != grant["edition"] or document["sha256"] != grant["document_sha256"]:
        return None
    row = state["objects"][key("reading_note", nid)]
    note = row["data"]
    originals._available(note)
    if (row["id"] != nid or row["kind"] != "reading_note" or row["version"] != grant["note_version"]
            or any(note[k] != grant[k] for k in ("reading_id", "book_id", "document_id"))
            or "supplements" in note or note["reaction"] not in reading_notes.REACTIONS):
        return None
    point = note["location"]
    reading_sources.validate_location(point, book, document)
    if (not _covered(progress["documents"][did], point, point, True)
            or note["attribution"]["role"] != "student"
            or note["attribution"]["source"] != grant["utterance_source"]):
        return None
    reading_notes._utterance({"actor": note["attribution"]}, note)
    words, _ = originals.select_text(note["body"], grant)
    return correction, words


def read_excerpt(journal, request, *, current_permission) -> str | None:
    """The trusted caller supplies live permission separately. Never replay a prepared result."""
    try:
        grant = prepared = None
        # Prepare, recheck, and check delivery against a fresh journal read.
        # Each read has independent permission checks on both sides. The last
        # such snapshot is the cutoff, not an atomic cross-system transaction.
        for _ in range(3):
            before = current_permission()
            if not _permitted(request, before):
                return None
            if grant is None:
                grant = before.copy()
            elif before != grant:
                return None
            snapshot = journal.read_snapshot()
            after = current_permission()
            if any(not _permitted(request, live) or live != grant for live in (before, after)):
                return None
            checked = _prepare(snapshot, grant)
            if checked is None or (prepared is not None and checked != prepared):
                return None
            prepared = checked
        return prepared[1] if _permitted(request, after) and after == grant else None
    except (DomainError, KeyError, IndexError, TypeError, ValueError, AttributeError, OSError):
        return None
