"""Bounded classroom views. Call each with a fresh snapshot at the point of display."""
from __future__ import annotations

from copy import deepcopy

from t2ag_next.core.model import fields, get, key, require, version
from t2ag_next.domains.course import course_methods as methods


def public_receipt(receipt):
    """Retain recovery coordinates, never use a write or a replay as a reader.

    A batch request contains all submitted payloads and attribution text. Even
    an explicit audit of the request must not re-deliver any method this way.
    """
    if not receipt or not any(e.get("kind") in methods.PRIVATE_KINDS for e in receipt.get("effects", ())):
        return receipt
    result = dict(receipt)
    result.pop("request", None)
    result["effects"] = [
        {**effect, "data": {"restricted": True}} if effect.get("kind") in methods.PRIVATE_KINDS else effect
        for effect in receipt["effects"]
    ]
    return result


def _packet(state, cid, status, **values):
    return {"course_id": cid, "revision": state["revision"], "read_only": True, "status": status, **values}


def _versions(state, payload, context, *selected):
    """Return only the version coordinates for this course, decision and selected results."""
    cid, sid = payload["course_id"], payload.get("session_id")
    pairs = [("course", cid), ("classroom_preferences", cid), ("session", sid),
             ("classroom_intent", sid), ("activity", context.get("activity_id")),
             ("retest_plan", context.get("plan_id")), *selected]
    return {key(kind, identity): number for kind, identity in pairs
            if identity and (number := version(state, kind, identity)) is not None}


def _method_view(state, row, payload, channel):
    data = row["data"]
    summary = {"id": row["id"], "version": row["version"], "title": data["title"]}
    if channel in ("summary", "preview", "candidates") or payload.get("scope") == "name":
        return summary
    active = methods.usable_parts(state, data)
    recheck = sorted(set(data["parts"]) - active)
    wanted = payload.get("part_ids")
    if wanted is not None:
        methods._strings(wanted, "part_ids", nonempty=True)
        active &= set(wanted)
    # Include source pointers, never raw answer bodies, rubrics, or previews of later problems.
    view = {**summary, "episode": data["episode"], "origin_version": data["origin_version"],
            "route": data["route"], "revision": len(data["history"]),
            "teacher_parts": [part for key, part in data["parts"].items() if key in active],
            "recheck": recheck}
    if wanted is not None:
        view["recheck"] = sorted(set(recheck) & set(wanted))
        view.pop("route")
    if payload["purpose"] == "history":
        view["history"] = [{"revision": item["revision"], "version": item["version"],
                            "reason": item["reason"], "retire": item["retire"],
                            "changes": [{**part, "historical_only": part["id"] not in active or
                                         data["parts"][part["id"]]["revision"] != item["revision"]}
                                        for part in item["parts"].values() if wanted is None or part["id"] in wanted]}
                           for item in data["history"]]
    return deepcopy(view)


def _current_request(state, p):
    """A read has no durable ticket. New requests cite their current decision snapshot."""
    number = p.get("revision")
    if (type(number) is not int or not 0 < number <= state["revision"] or p.get("stopped") is not False):
        return False
    # A different course's update does not cancel a request. An exam boundary
    # or later intent does, even after the exam or a subsequent resume.
    cid, sid = p["course_id"], p.get("session_id")
    for row in state["objects"].values():
        if row["version"] <= number:
            continue
        if row["kind"] == "exam":
            return False
        if row["data"].get("course_id") != cid:
            continue
        if row["kind"] in ("session", "classroom_intent") and (not sid or row["id"] == sid):
            return False
        if row["kind"] == "activity" and row["data"].get("status") == "ongoing":
            return False
    actor = p.get("actor")
    if not isinstance(actor, dict) or any(not isinstance(actor.get(k), str) or not actor[k].strip()
                                          for k in ("source", "text")):
        return False
    if p["purpose"] in ("recall", "history", "contact"):
        if actor.get("role") != "student":
            return False
        choices = get(state, "classroom_intent", sid, False) if sid else None
        return not any(actor["source"] in item.get("cancelled_sources", ())
                       for item in (choices or {}).get("items", {}).values())
    if p["purpose"] == "prepare" and actor.get("role") == "teacher":
        from t2ag_next.domains.compounding import independent_work
        return not independent_work(state, p["course_id"])
    return False


def query_methods(state, payload):
    """Find only the requested method. Never accept a cached result as input."""
    fields(payload, "course_id", "purpose")
    cid = payload["course_id"]
    if not payload.get("session_id"):
        active = [row["id"] for row in state["objects"].values() if row["kind"] == "session"
                  and row["data"].get("course_id") == cid and row["data"].get("status") == "active"]
        if len(active) > 1:
            return _packet(state, cid, "restricted", reason="unverified_context")
        if active:
            payload = {**payload, "session_id": active[0]}
    channel = payload.get("channel", "body")
    require(channel in ("summary", "preview", "candidates", "body", "assistant", "cache", "replay"),
            "METHOD_CHANNEL", "Choose a supported method delivery surface.")
    context = methods.method_context(state, cid, session_id=payload.get("session_id"),
                                     problem_id=payload.get("problem_id"))
    if not context["allowed"]:
        return _packet(state, cid, "restricted", reason=context.get("reason"))
    if payload.get("activity_id", context.get("activity_id")) != context.get("activity_id"):
        return _packet(state, cid, "restricted", reason="activity_changed")
    if not _current_request(state, payload):
        return _packet(state, cid, "restricted", reason="current_request_required")
    if payload["purpose"] == "contact":
        fields(payload, "method_use_id")
        data = get(state, "course_method_use", payload["method_use_id"], False)
        if (not data or data["course_id"] != cid or data["activity_id"] != context.get("activity_id")
                or data["problem_id"] != payload.get("problem_id")):
            return _packet(state, cid, "not_found")
        info = {key: value for key, value in data.items()
                if key not in ("teacher", "permission", "application_teacher", "application_permission")}
        if channel in ("summary", "preview", "candidates"):
            info = {"id": data["id"], "used": data["used"]}
        return _packet(state, cid, "found", contact=info,
                       expected=_versions(state, payload, context, ("course_method_use", data["id"])))

    identity = payload.get("method_id")
    clue = payload.get("clue")
    require((identity is None or isinstance(identity, str) and identity.strip())
            and (clue is None or isinstance(clue, str) and clue.strip()) and (identity or clue),
            "METHOD_CLUE", "Supply the learner's clue or a chosen method identity.")
    candidates = []
    for row in state["objects"].values():
        if row["kind"] != "course_method" or row["data"]["course_id"] != cid:
            continue
        data = row["data"]
        if identity and row["id"] != identity:
            continue
        if clue and clue.strip().casefold() not in (data["title"] + " " + data["route"]).casefold():
            continue
        if data["status"] == "active":
            candidates.append(row)
    if not candidates:
        return _packet(state, cid, "not_found")
    if len(candidates) > 1:
        choices = [_method_view(state, row, payload, "candidates") for row in candidates]
        return _packet(state, cid, "clarify", candidates=choices, expected=_versions(state, payload, context))
    row = candidates[0]
    if "method_version" in payload and payload["method_version"] != row["version"]:
        return _packet(state, cid, "recheck", reason="method_changed")
    view = _method_view(state, row, payload, channel)
    return _packet(state, cid, "found", method=view,
                   expected=_versions(state, payload, context, ("course_method", row["id"])))


def query_classroom(state, payload):
    """Default-safe handoff status. Check a received draft without retaining or echoing it."""
    from t2ag_next.core.digests import digest
    fields(payload, "course_id", "session_id")
    cid, sid, pid = payload["course_id"], payload["session_id"], payload.get("problem_id")
    context = methods.method_context(state, cid, session_id=sid, problem_id=pid)
    if not context["allowed"]:
        if context.get("reason") == "stopped":
            return _packet(state, cid, "restricted", reason="stopped", expected=_versions(state, payload, context))
        return _packet(state, cid, "restricted", reason=context.get("reason"))
    choices = methods.preferences(state, cid)
    choice = methods.intent(state, cid, sid, pid)
    permitted = methods.teacher_participation(state, cid, sid, pid)
    action = "wait" if choice.get("mode") == "thinking" else "join" if permitted else "independent"
    if choice.get("mode") in ("grade_only", "self_correct"):
        action = choice["mode"]
    result = _packet(state, cid, "available", choices=choices, participation=action,
                     background="available" if choices["background"] else "teacher",
                     expected=_versions(state, payload, context),
                     automatic_display=False)
    if "task_id" not in payload:
        if not choices["background"] or payload.get("cross_turn") is False or payload.get("private_preview") is False:
            result["background"] = "teacher"
        return result
    task = get(state, "classroom_handoff", payload["task_id"], False)
    if (not task or task["course_id"] != cid or task["session_id"] != sid
            or task.get("problem_id") != pid or task["activity_id"] != context["activity_id"]):
        return _packet(state, cid, "not_found")
    status = methods.handoff_status(state, task)
    result["expected"].update(_versions(state, payload, context, ("classroom_handoff", task["id"])))
    result["handoff"] = {"status": status, "next_action": methods.next_action(state, task)}
    if "draft" in payload and status in ("dispatched", "completed", "returned"):
        draft = payload["draft"]
        expected = ["task_id", "target_id", "assignee", "source", "body", "criterion", "verification"]
        ready = (isinstance(draft, dict) and
                 all(isinstance(draft.get(k), str) and draft[k].strip() for k in expected)
                 and draft["task_id"] == task["id"] and draft["target_id"] == task["target_id"]
                 and draft["assignee"] == task["assignee"]
                 and (task["target_kind"] != "problem" or all(isinstance(draft.get(k), str) and draft[k].strip()
                      for k in ("self_solution", "scoring", "duplication_check"))))
        if ready and (status != "returned" or task["draft_digest"] == digest(draft)):
            result["handoff"]["draft_digest"] = digest(draft)
        else:
            result["handoff"]["incomplete_or_changed"] = True
    return result
