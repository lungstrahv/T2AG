"""Read-only queries for a single state snapshot."""
from copy import deepcopy
from datetime import datetime
import json
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from t2ag_next.core.model import get, require
from t2ag_next.domains import support
from t2ag_next.domains.course import attribution


def _entities(state, kind):
    return {e["id"]: deepcopy(e["data"]) for e in state["objects"].values() if e["kind"] == kind}


def resolve(state, kind, identity):
    item = get(state, kind, identity, False)
    if item is not None:
        return identity, item
    alias = get(state, "alias", f"{kind}/{identity}", False)
    require(alias is not None and alias["kind"] == kind, "NOT_FOUND", f"Missing {kind}: {identity}")
    return alias["target_id"], get(state, kind, alias["target_id"])


def working_set(state, *, scope=None, limit=12):
    """Discover unfinished work from its owners; this view grants no authority."""
    # Evolution/ADR records moved to development/governance/ (REL-030 §3.3): old ones stay in
    # the governance index, but they are no longer unfinished work an instance can advance.
    pending = {"issue": {"open"}, "suggestion": {"proposed", "deferred"}}
    rows, historical = [], []
    for obj in state["objects"].values():
        kind, data = obj["kind"], obj["data"]
        legacy_claim = kind == "issue" and data.get("status") == "legacy_resolution_claim"
        if not legacy_claim and data.get("status") not in pending.get(kind, set()):
            continue
        if scope is not None and scope not in (data.get("scope"), data.get("course_id")):
            continue
        body = next((data.get(k) for k in ("title", "problem", "body") if isinstance(data.get(k), str) and data[k]), "")
        summary = " ".join(body.split())
        target = historical if legacy_claim else rows
        target.append({"kind": kind, "id": obj["id"], "status": data["status"],
                     "summary": summary[:160], "summary_truncated": len(summary) > 160,
                     "version": obj["version"], "inspect": [kind, obj["id"]]})
    # Old unresolved decisions must not disappear behind more recent activity.
    rows.sort(key=lambda row: (row["version"], row["kind"], row["id"]))
    historical.sort(key=lambda row: (row["version"], row["kind"], row["id"]))
    selected = rows if limit is None else rows[:limit]
    old_selected = historical if limit is None else historical[:limit]
    return {"items": selected, "total": len(rows), "omitted": len(rows)-len(selected),
            "historical_review": old_selected, "historical_total": len(historical),
            "historical_omitted": len(historical)-len(old_selected),
            "historical_meaning": "Legacy closure text may contain unfinished parts; preserved claims are neither current authorization nor verified resolution.",
            "more": "context with --level L1 (all kinds); read problemlog (issues only)", "not_authorization": True}


def related_activities(state, course_id):
    """Return explicit relationships, never infer ownership or learning progress."""
    result = []
    for obj in state["objects"].values():
        if obj["kind"] == "reading":
            data = support.reading_view(obj["data"])
            conflict = data.get("relationship_conflict")
            related = (course_id in conflict.values() if conflict else data.get("upgraded_to_course") == course_id) or course_id in data.get("linked_courses", [])
            if related:
                result.append({"kind": "reading", "id": obj["id"], "status": data.get("status"),
                               "relationship": "unresolved_upgrade" if conflict else "upgraded_to_course" if data.get("upgraded_to_course") == course_id else "linked_course",
                               "inspect": ["reading", obj["id"]],
                               "relationship_conflict": conflict})
        elif obj["kind"] == "engagement" and course_id in obj["data"].get("linked_courses", []):
            result.append({"kind": "engagement", "id": obj["id"], "status": obj["data"].get("status"),
                           "relationship": "linked_course", "inspect": ["engagement", obj["id"]]})
    return sorted(result, key=lambda row: (row["kind"], row["id"]))


def _group_display_day(student):
    name=student.get("learning_timezone")
    if isinstance(name,str) and name:
        try:
            day=datetime.now(ZoneInfo(name)).date().isoformat()
            return day,{"as_of":day,"timezone":name,"source":"student.learning_timezone","timezone_status":"known"}
        except (ZoneInfoNotFoundError,ValueError):
            pass
    day=datetime.now().astimezone().date().isoformat()
    return day,{"as_of":day,"timezone":name or "unknown","source":"system_local_date_fallback",
                "timezone_status":"unavailable" if name else "unknown"}


def _has_identified_response(cursor, block):
    """Older reading snapshots can retain answer text without a response identity."""
    responses = block.get("responses", [])
    start = (cursor.get("gate") or {}).get("responses_from", 0)
    return len(responses) > start and bool(responses[-1].get("response_id"))


def _effective_cursor(state, cursor):
    """Resolve the current gate from its block without rewriting the saved stop."""
    from t2ag_next.domains.course.learning import OPEN_GATES, _gate_judgment

    result = deepcopy(cursor)
    refs = [attribution.effective_evidence_ref(state, ref) for ref in cursor.get("evidence_refs", [])]
    if "evidence_refs" in cursor:
        result["evidence_refs"] = refs
    if cursor.get("waiting_for") in OPEN_GATES and cursor.get("block_id"):
        block = get(state, "block", cursor["block_id"], False)
        if block is not None:
            # A new gate can inherit the old cursor, and submit writes only the block.
            identified = _has_identified_response(cursor, block)
            judgment = _gate_judgment(cursor, block) if identified else None
            if judgment:
                result["judgement"] = judgment
            else:
                result.pop("judgement", None)
                if identified:
                    result["next_action"] = "judge_response"
            return result
    judgment = result.get("judgement")
    if judgment:
        block_id = judgment.get("vector", {}).get("episode", {}).get("id")
        if block_id and block_id != cursor.get("block_id"):
            result.pop("judgement")
            return result
        ref = next((ref for ref in refs if ref.get("response_id") == judgment.get("response_id")
                    and (not block_id or ref.get("block_id") == block_id)), None)
        if ref and ref.get("recovery"):
            judgment.update(recovery=deepcopy(ref["recovery"]), evidence_class="retrospective_evaluation", independent=False)
    return result


def resume_versions(state, course_id, activity_id, session_id, block_ids, question_ids=()):
    """Versions for the live course, teaching route, and active gate."""
    keys = {("course", course_id)}
    if activity_id:
        activity = get(state, "activity", activity_id)
        keys.update((kind, activity_id) for kind in ("activity", "cursor", "exercise"))
        scope_id = activity.get("scope_id")
        preparation_id = activity.get("preparation_id")
        keys.update({("scope", scope_id), ("preparation", preparation_id)})
        preparation = get(state, "preparation", preparation_id, False) if preparation_id else {}
        preparation = preparation or {}
        keys.add(("lessonmap", preparation.get("lessonmap_id")))
        scope = get(state, "scope", scope_id, False) if scope_id else {}
        scope = scope or {}
        for page_id in scope.get("page_ids", []):
            page = get(state, "page", page_id)
            source_id = page["source_id"]
            keys.update({("page", page_id), ("source", source_id),
                         ("page_head", f"{source_id}/{page['pdf_page_index']}")})
    session = (get(state, "session", session_id, False) or {}) if session_id else {}
    if session.get("status") == "active" and session.get("activity_id") == activity_id:
        keys.update({("session", session_id), ("scan", session.get("scan_id"))})
        keys.update(("ticket", row["id"]) for row in state["objects"].values()
                    if row["kind"] == "ticket" and row["data"].get("session_id") == session_id
                    and row["data"].get("status") == "issued")
    for block_id in filter(None, block_ids):
        block = get(state, "block", block_id, False) or {}
        keys.update({("block", block_id), ("criterion", block.get("criterion_id"))})
    keys.update(("question", question_id) for question_id in question_ids)
    objects = state["objects"]
    for row in objects.values():
        data = row["data"]
        if data.get("course_id") == course_id and (
                row["kind"] == "retest_plan"
                and ((data.get("execution") or {}).get("status") in {"running", "paused"}
                     or data.get("group_id") and data.get("status") == "pending")):
            keys.add(("retest_plan", row["id"]))
    names = sorted(f"{kind}/{identity}" for kind, identity in keys if identity)
    return {name: objects[name]["version"] for name in names if name in objects}


def _size(value, state=None):
    if value.get("level") in ("critical", "L0"):
        # Omit only archival representations, never the current prompt, response,
        # judgment, uncertainty or complete pending confirmation. Originals stay
        # addressable in the same immutable snapshot by their stable identities.
        archived = {"legacy", "legacy_fields", "legacy_progress", "progress_evidence", "ledger_evidence", "legacy_lifecycle", "original_body", "pending_evidence"}
        for field, kind in (("course", "course"), ("current_activity", "activity")):
            obj = value.get(field)
            if isinstance(obj, dict):
                removed = sorted(archived & set(obj))
                value[field] = {k: v for k, v in obj.items() if k not in archived}
                if removed:
                    value[field]["archival_evidence"] = {"inspect": [kind, obj["id"]], "fields": removed}
        cursor = value.get("cursor")
        if isinstance(cursor, dict):
            archives = {"legacy", "legacy_activity_position", "legacy_body_next_action", "legacy_current_section"}
            value["cursor"] = {k: v for k, v in cursor.items() if k not in archives}
            if archives & set(cursor):
                value["cursor"]["archival_evidence"] = {"inspect": ["cursor", value["current_activity"]["id"]], "fields": sorted(archives & set(cursor))}
        # Presentation is loaded once for its version before teaching. It need
        # not accompany every progress save, close decision or reconnect.
        presentation = (
            ("teacher", "teacher", value.get("course", {}).get("teacher_id")),
            ("teacher_overlay", "teacher_overlay", value.get("course", {}).get("teacher_overlay_id")),
            ("shared_teacher_overlay", "teacher_overlay", "current" if value.get("shared_teacher_overlay") else None),
            ("skin_display", "skin", value.get("preferences", {}).get("skin_id")),
        )
        for field, kind, identity in presentation:
            obj = value.get(field)
            if identity and isinstance(obj, dict):
                retained = {"name", "display_name", "identity_kind", "language", "tone", "pace",
                            "untrusted_display_only", "attributed_preferences_not_machine_enforcement", "precedence"}
                value[field] = {k: v for k, v in obj.items() if k in retained}
                value[field].update(inspect=[kind, identity], full_content="L1 or inspect; read once per version before teaching")
        if value.get("pending_close"):
            for field in ("cursor", "current_activity"):
                obj = value.get(field)
                if isinstance(obj, dict) and obj.get("pending_body") == value["pending_close"]:
                    obj.pop("pending_body")
                    obj["pending_body_ref"] = "context.pending_close"
    if state is not None:
        used = set(state["objects"].used)
        for field, kind in (("open_questions", "question"), ("answered_questions", "question"), ("suggestions", "suggestion"), ("handoffs", "handoff")):
            used.update(f"{kind}/{row['id']}" for row in value.get(field, []))
        used.update(f"{row['kind']}/{row['id']}" for row in value.get("methods", []))
        used.update(f"{row['kind']}/{row['id']}" for row in value.get("working_set", {}).get("items", []))
        used.update(f"{row['kind']}/{row['id']}" for row in value.get("working_set", {}).get("historical_review", []))
        used.update(f"{row['kind']}/{row['id']}" for row in value.get("related_activities", []))
        used.update(f"checkpoint/{identity}" for identity in value.get("checkpoints", {}))
        used.update(value.get("history", {}))
        value["versions"] = {k: state["objects"][k]["version"] for k in sorted(used) if k in state["objects"]}
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True)
    value["size"] = {"characters_before_size_field": len(encoded), "utf8_bytes_before_size_field": len(encoded.encode())}
    return value
