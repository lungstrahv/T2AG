"""Course-local method lineage, reported contact and classroom choices.

The ordinary pattern-calibration ledger (method_use) is a different contract.
Nothing here advances the cursor, awards credit, issues a hint, or opens an exam.
"""
from __future__ import annotations

from copy import deepcopy

from t2ag_next.core.model import DomainError, fields, get, put, require, require_student_decision, version
from t2ag_next.domains.course.shared import _list, _new, _read, _teacher, _text, _timestamp

ACTIONS = frozenset({
    "course_method.save", "course_method.revise", "course_method.withdraw",
    "method_use.record", "method_use.apply",
    "classroom.preferences", "classroom.intent", "classroom.handoff",
})
DOMAIN_DECLARATION = {
    "order": 740,
    "kinds": {"course_method", "course_method_use", "classroom_preferences", "classroom_intent",
              "classroom_handoff"},
    "checks": {
        "domain_references": {"course_method", "course_method_use", "classroom_preferences",
                              "classroom_intent", "classroom_handoff"},
    },
}
PRIVATE_KINDS = frozenset(DOMAIN_DECLARATION["kinds"])
DEFAULTS = {"assistant": False, "background": True, "save_methods": False}
STOPS = ("independent", "thinking", "grade_only", "self_correct", "stop_all")


def preferences(state, course_id):
    data = get(state, "classroom_preferences", course_id, False) or {}
    return {key: data.get(key, default) for key, default in DEFAULTS.items()}


def intent(state, course_id, session_id, problem_id):
    """One problem's guidance does not bind the next. A full stop applies to the session."""
    if not session_id:
        return {}
    data = get(state, "classroom_intent", session_id, False) or {}
    if data.get("course_id") != course_id:
        return {}
    if data.get("stopped"):
        return {"mode": "stop_all"}
    return data.get("items", {}).get(problem_id, {})


def teacher_participation(state, course_id, session_id, problem_id):
    """Override only the participation choice. Preserve all other hint and exam gates."""
    mode = intent(state, course_id, session_id, problem_id).get("mode")
    if mode in STOPS:
        return False
    if mode in ("together", "solution") or preferences(state, course_id)["assistant"]:
        return True
    return None


def _keys(payload, required, optional=()):
    fields(payload, *required)
    require(set(payload) <= set(required) | set(optional), "METHOD_FIELDS",
            "Use only the fields for this classroom operation.")


def _preferences(state, request, p):
    _keys(p, ["course_id"], DEFAULTS)
    updates = {k: p[k] for k in DEFAULTS if k in p}
    require(updates and all(type(v) is bool for v in updates.values()), "CLASSROOM_CHOICE",
            "Set at least one of assistant, background and save_methods explicitly.")
    cid = p["course_id"]
    data = _read(state, request, "classroom_preferences", cid, False) or {"course_id": cid, "decisions": {}}
    decision = require_student_decision(request)
    for name, value in updates.items():
        data[name] = value
        data["decisions"][name] = {"value": value, "decision": decision, "revision": state["revision"] + 1}
    if updates.get("background") is False:
        data["last_background_stop"] = state["revision"] + 1
    return [put("classroom_preferences", cid, data)]


def _intent(state, request, p):
    _keys(p, ["course_id", "session_id", "mode"], ["problem_id", "request_source"])
    mode = p["mode"]
    require(mode in (*STOPS, "default", "together", "solution", "resume", "stop_recall"),
            "CLASSROOM_CHOICE", "Declare the learner's current choice for this problem.")
    sid = p["session_id"]
    session = _read(state, request, "session", sid)
    require(session.get("course_id") == p["course_id"] and session.get("status") == "active",
            "CLASSROOM_SESSION", "This choice belongs to the active session in this course.")
    data = _read(state, request, "classroom_intent", sid, False) or {
        "course_id": p["course_id"], "session_id": sid, "items": {}}
    decision = require_student_decision(request)
    if mode in ("stop_all", "resume"):
        data["stopped"] = mode == "stop_all"
        data["session_choice"] = decision
        if data["stopped"]:
            data["items"] = {}
            data["last_stop"] = state["revision"] + 1
    else:
        pid = _text(p.get("problem_id"), "problem_id")
        require(not data.get("stopped"), "CLASSROOM_STOPPED", "Resume the session before adding one-off help.")
        if mode in ("together", "solution"):
            context = method_context(state, p["course_id"], session_id=sid, problem_id=pid)
            require(context["allowed"], "METHOD_CONTEXT", "Help applies to the current, available problem only.")
        item = data["items"].setdefault(pid, {})
        if mode == "stop_recall":
            item["stop_recall"] = decision
            if "request_source" in p:
                item.setdefault("cancelled_sources", []).append(_text(p["request_source"], "request_source"))
        else:
            item.update(mode=mode, decision=decision)
    return [put("classroom_intent", sid, data)]


def plan(state, request):
    fields(request, "action", "payload")
    action, p = request["action"], request["payload"]
    require(action in ACTIONS, "UNKNOWN_ACTION", "Unknown classroom action.")
    fields(p, "course_id")
    course = _read(state, request, "course", p["course_id"])
    require(not course.get("retired"), "COURSE_RETIRED", "Use an available course.")
    try:
        if action == "classroom.preferences":
            return _preferences(state, request, p)
        if action == "classroom.intent":
            return _intent(state, request, p)
        if action == "classroom.handoff":
            return _handoff(state, request, p)
        if action.startswith("course_method."):
            return _method(state, request, p)
        return _use(state, request, p)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise DomainError("INVALID_PAYLOAD", "Malformed classroom method request.") from exc


def _permit_save(state, request, p):
    """A lesson presentation choice is never evidence of permission to retain a method."""
    cid = p["course_id"]
    require(p.get("save", True) is True, "METHOD_SAVE_DECLINED", "Do not retain this item or a search copy.")
    preference = _read(state, request, "classroom_preferences", cid, False) or {}
    if "permission" in p:
        declaration = p["permission"]
        _keys(declaration, ["course_id", "method_id", "save", "actor"])
        require(declaration["course_id"] == cid and declaration["method_id"] == p["method_id"]
                and declaration["save"] is True, "METHOD_SAVE_PERMISSION", "Bind permission to this course and method.")
        return {"scope": "this_action", "decision": require_student_decision(
            {"actor": declaration["actor"], "action": request["action"]})}
    require(preference.get("save_methods") is True, "METHOD_SAVE_PERMISSION",
            "No applicable permission to retain methods. Do not create an index or substitute record.")
    return {"scope": "same_course", **preference["decisions"]["save_methods"]}


def _basis(state, cid, source, *, pending=False):
    """Validate one original and, only if required, its still-effective judgment."""
    from .episode_evidence import answer_basis, effective_judgment
    _keys(source, ["episode"], ["judgment_ref"])
    episode = source["episode"]
    _keys(episode, ["kind", "id", "problem_id"])
    require(episode["kind"] == "attempt", "METHOD_SOURCE", "Cite the submitted answer by problem.")
    basis = answer_basis(state, episode)
    require(basis and basis["course_id"] == cid and not basis["parent"].get("exam_id")
            and not basis["parent"].get("history_only") and not basis["parent"].get("migration_requires_reconciliation")
            and (basis["parent"].get("student") or {}).get("role") == "student",
            "METHOD_SOURCE", "Use this learner's actual course-local answer.")
    number = version(state, "attempt", episode["id"])
    require(number <= state["revision"], "METHOD_RECEIPT", "Obtain the original answer receipt first.")
    if "judgment_ref" in source:
        ref = source["judgment_ref"]
        observed = effective_judgment(state, episode)
        current = observed["judgment_ref"]
        if not (observed["effective"] and ref in [current, *observed["equivalent_refs"]]):
            if pending:
                return None
            raise DomainError("METHOD_JUDGMENT", "The cited member's judgment needs rechecking.")
        require(version(state, "review", ref["id"]) <= state["revision"], "METHOD_RECEIPT",
                "Obtain the judgment receipt first.")
    return basis


def _strings(values, name, nonempty=False):
    _list(values, name, nonempty)
    for value in values:
        _text(value, name)
    require(len(values) == len(set(values)), "METHOD_FIELDS", "Use distinct references.")
    return values


def _parts(state, data, p, number):
    """Patch only named claims. Bind dependencies to reviewed claim versions.

    Replacing a claim preserves all still-valid evidence unless explicitly
    released. Replacing its premise cannot silently approve a downstream tip.
    """
    current = data["parts"]
    supplied = _list(p.get("parts", []), "parts", False)
    retire = _strings(p.get("retire", []), "retire")
    require(supplied or retire, "METHOD_CHANGE", "Give an actual change or reuse the existing method.")
    changed = {}
    for part in supplied:
        _keys(part, ["id", "kind", "text", "basis"], ["needs", "release"])
        ident = _text(part["id"], "part.id")
        _text(part["text"], "part.text")
        require(ident not in changed and ident not in retire and part["kind"] in
                ("key_step", "condition", "limit", "addition", "suggestion"), "METHOD_PART",
                "Give distinct teacher contributions and identify each one's purpose.")
        old = current.get(ident, {})
        refs = _list(part["basis"], "basis")
        for source in refs:
            _basis(state, data["course_id"], source)
        release = _list(part.get("release", []), "release", False)
        require(all(ref in old.get("basis", []) for ref in release), "METHOD_SOURCE",
                "Release only previously attached evidence.")
        retained = [ref for ref in old.get("basis", []) if ref not in release
                    and _basis(state, data["course_id"], ref, pending=True)]
        for source in refs:
            if source not in retained:
                retained.append(source)
        needs = _strings(part.get("needs", []), "needs")
        require(part["kind"] != "suggestion" or needs, "METHOD_PART",
                "Name the conclusions on which a recommendation depends.")
        changed[ident] = {"id": ident, "kind": part["kind"], "text": part["text"],
                          "basis": retained, "needs": needs, "revision": number}
    for ident in retire:
        require(ident in current, "METHOD_PART", "Retire only existing claims.")
        del current[ident]
    previous = {ident: current.get(ident) for ident in changed}
    current.update(changed)
    for part in changed.values():
        require(all(key in current for key in part["needs"]), "METHOD_PART", "The cited premise is absent.")
        part["needs"] = {key: current[key]["revision"] for key in part["needs"]}
        require(previous[part["id"]] is None or
                {**previous[part["id"]], "revision": number} != part, "METHOD_CHANGE",
                "Reuse unchanged claims without creating a new revision.")
    active = usable_parts(state, data)
    require(set(changed) <= active, "METHOD_DEPENDENCY", "Recheck stale or circular dependencies.")
    return changed, retire


def usable_parts(state, data):
    """Fixed point over explicit necessities only. Unrelated evidence survives."""
    parts = data["parts"]
    candidates = {key for key, part in parts.items()
                  if all(_basis(state, data["course_id"], ref, pending=True) for ref in part["basis"])}
    accepted = set()
    while candidates:
        ready = {key for key in candidates if all(dep in accepted and parts[dep]["revision"] == number
                 for dep, number in parts[key]["needs"].items())}
        if not ready:
            break
        candidates -= ready
        accepted |= ready
    return accepted


def _method(state, request, p):
    action, cid = request["action"], p["course_id"]
    base = ["course_id", "method_id"]
    fields(p, *base)
    mid = p["method_id"]
    if action == "course_method.withdraw":
        _keys(p, base + ["reason"])
        data = _read(state, request, "course_method", mid)
        require(data["course_id"] == cid and data["status"] == "active", "METHOD_INACTIVE",
                "Withdraw an active method in this course.")
        decision = (require_student_decision(request) if request["actor"]["role"] == "student"
                    else _teacher(request))
        data.update(status="withdrawn", withdrawal={"reason": _text(p["reason"], "reason"), "actor": decision})
        return [put("course_method", mid, data)]

    teacher = _teacher(request)
    permission = _permit_save(state, request, p)
    if action == "course_method.save":
        _keys(p, base + ["title", "episode", "route", "parts"], ["save", "permission"])
        _new(state, "course_method", mid)
        basis = _basis(state, cid, {"episode": p["episode"]})
        route = _text(p["route"], "route")
        require(route in (basis["answer"].get("text") or ""), "METHOD_ROUTE",
                "Quote this learner's original route. Label teacher additions separately.")
        require(not any(row["kind"] == "course_method" and row["data"]["course_id"] == cid
                        and row["data"]["route"].strip() == route.strip()
                        for row in state["objects"].values()),
                "METHOD_DUPLICATE", "Reuse the existing route or revise it with new evidence.")
        data = {"id": mid, "course_id": cid, "title": _text(p["title"], "title"), "status": "active",
                "scope": "same_course", "episode": p["episode"], "route": route,
                "origin_version": version(state, "attempt", p["episode"]["id"]), "parts": {}, "history": []}
    else:
        _keys(p, base + ["reason"], ["save", "permission", "parts", "retire"])
        _text(p["reason"], "reason")
        data = _read(state, request, "course_method", mid)
        require(data["course_id"] == cid and data["status"] == "active", "METHOD_INACTIVE",
                "Revise an active method in the same course.")
    number = len(data["history"]) + 1
    changed, retired = _parts(state, data, p, number)
    if number == 1:
        require({"key_step", "condition", "limit"} <= {part["kind"] for part in changed.values()},
                "METHOD_PART", "Identify the key step, conditions and known limits in the initial record.")
    data["history"].append({"revision": number, "version": state["revision"] + 1,
                            "reason": p.get("reason"), "teacher": teacher, "permission": permission,
                            "parts": deepcopy(changed), "retire": retired})
    return [put("course_method", mid, data)]


def method_context(state, course_id, *, session_id=None, problem_id=None):
    """One access boundary shared by delivery, work pickup and contact recording."""
    from .daily_retest import method_context as current_context
    context = current_context(state, course_id, session_id=session_id, problem_id=problem_id)
    if not isinstance(context, dict) or not isinstance(context.get("exam_ids"), list):
        return {"allowed": False, "reason": "unverified_context"}
    if context.get("allowed") is not True or context["exam_ids"]:
        return {"allowed": False, "reason": context.get("reason") or "exam_restricted"}
    if intent(state, course_id, session_id, problem_id).get("mode") == "stop_all":
        return {"allowed": False, "reason": "stopped"}
    return context


def _answer(state, data, attempt_id):
    source = {"episode": {"kind": "attempt", "id": attempt_id, "problem_id": data["problem_id"]}}
    basis = _basis(state, data["course_id"], source)
    require(basis["activity_id"] == data["activity_id"], "METHOD_SOURCE",
            "Name an answer to this actual problem in this activity.")
    return basis


def _application(state, data, p):
    require(not data["used"], "METHOD_ALREADY_USED", "This application is already recorded.")
    require(data.get("attempt_id", p["attempt_id"]) == p["attempt_id"], "METHOD_SOURCE",
            "A contact linked to one answer must not be transferred to another.")
    basis = _answer(state, data, p["attempt_id"])
    occurred = basis["occurred"]
    if data.get("delivered_at") and occurred.get("at") and occurred.get("quality") in ("observed", "reported"):
        require(_timestamp(data["delivered_at"]) <= _timestamp(occurred["at"]), "METHOD_TIMING",
                "An after-answer review cannot count as prior use in that answer.")
    require(p["performed_by"] in ("student", "teacher", "joint", "unknown"),
            "METHOD_ATTRIBUTION", "Identify who actually carried out the application.")
    data.update(used=True, applied_to=p["attempt_id"], performed_by=p["performed_by"],
                application_evidence=_text(p["application_evidence"], "application_evidence"))


def _use(state, request, p):
    teacher = _teacher(request)
    cid = p["course_id"]
    application = ["attempt_id", "performed_by", "application_evidence"]
    if request["action"] == "method_use.apply":
        _keys(p, ["id", "course_id", *application], ["save", "permission"])
        data = _read(state, request, "course_method_use", p["id"])
        require(data["course_id"] == cid, "METHOD_SCOPE", "Apply only this course's contact record.")
        data["application_permission"] = _permit_save(state, request, {**p, "method_id": data["method_id"]})
        _application(state, data, p)
        data["application_teacher"] = teacher
        return [put("course_method_use", p["id"], data)]

    _keys(p, ["id", "course_id", "method_id", "method_version", "activity_id", "session_id",
              "problem_id", "requested_by", "selected_by", "delivered_steps", "used", "evidence"],
          ["prior_hint", "delivered_at", "delivered_scope", "located_by", "narrowed_by", "part_ids",
           "save", "permission", *application])
    _new(state, "course_method_use", p["id"])
    permission = _permit_save(state, request, p)
    method = _read(state, request, "course_method", p["method_id"])
    require(method["course_id"] == cid and method["status"] == "active"
            and type(p["method_version"]) is int and p["method_version"] <= state["revision"]
            and version(state, "course_method", p["method_id"]) == p["method_version"],
            "METHOD_VERSION", "Recheck the named active course method and its version.")
    context = method_context(state, cid, session_id=p["session_id"], problem_id=p["problem_id"])
    require(context["allowed"] and context["activity_id"] == p["activity_id"], "METHOD_CONTEXT",
            "Verify this problem and the current activity before recording contact.")
    actors = ("teacher", "student", "joint", "unknown")
    require(all(p.get(name, "unknown") in actors for name in
                ("requested_by", "selected_by", "located_by", "narrowed_by"))
            and type(p["used"]) is bool and (p.get("prior_hint") is None or type(p["prior_hint"]) is bool),
            "METHOD_ATTRIBUTION", "Separate request, choice, prior hints and actual use.")
    _text(p["evidence"], "evidence")
    scope = p.get("delivered_scope", "unknown")
    require(scope in ("name", "general", "condition", "solution_step", "unknown", "none"),
            "METHOD_SCOPE", "Identify what was actually shown.")
    direct = scope == "none"
    steps = _strings(p["delivered_steps"], "delivered_steps", not direct)
    parts = _strings(p.get("part_ids", []), "part_ids")
    active = usable_parts(state, method)
    require(set(parts) <= active and (parts or scope in ("name", "none") or len(active) == len(method["parts"])),
            "METHOD_DEPENDENCY",
            "Do not present a withdrawn or disputed conclusion as a current method.")
    if direct:
        require(p["used"] and not steps and not parts and p.get("delivered_at") is None,
                "METHOD_USE_REQUIRED", "A search or an unused draft is not student contact.")
    else:
        fields(p, "delivered_at")
        _timestamp(p["delivered_at"])
    data = {name: p.get(name, "unknown") for name in ("requested_by", "selected_by", "located_by", "narrowed_by")}
    data.update({key: p[key] for key in ("id", "course_id", "method_id", "method_version", "activity_id",
                                        "session_id", "problem_id", "delivered_steps", "evidence")})
    data.update(prior_hint=p.get("prior_hint"), delivered_at=p.get("delivered_at"), delivered_scope=scope,
                part_ids=parts, teacher=teacher, permission=permission, used=False,
                plan_id=context.get("plan_id"), slot_index=context.get("slot_index"))
    if p.get("attempt_id"):
        _answer(state, data, p["attempt_id"])
        data["attempt_id"] = p["attempt_id"]
    if p["used"]:
        fields(p, *application)
        _application(state, data, p)
    else:
        require(not {"performed_by", "application_evidence"}.intersection(p), "METHOD_ATTRIBUTION",
                "Record performance only after actual application.")
    return [put("course_method_use", p["id"], data)]


def _handoff_target(state, task, context):
    """At most one target. Reuse prepared work and never replace a presented item."""
    aid, pid, target = task["activity_id"], task.get("problem_id"), task["target_id"]
    require(context["allowed"] and context.get("activity_id") == aid,
            "CLASSROOM_SESSION", "Recheck this activity and session.")
    if task["target_kind"] == "segment":
        from .lesson_segments import route_view
        route = route_view(state, aid)
        session = get(state, "session", task["session_id"])
        require(not pid and not task.get("plan_id") and route
                and (session.get("route_adoption") or {}).get("route_sha256") == route["route_sha256"],
                "HANDOFF_TARGET", "Use the adopted route for this lesson.")
        pending = next((row for row in route["items"] if not row["reconciled"]
                        and (row["unprepared_remainder"] or row["status"] == "prepared")), None)
        require(pending and pending["item_id"] == target, "HANDOFF_TARGET",
                "Prepare or check the next segment of this route only.")
        return
    require(task["target_kind"] == "problem" and pid and pid != target, "HANDOFF_TARGET",
            "Prepare only the next independent problem.")
    exercise = get(state, "exercise", aid)
    require(target not in exercise.get("presentations", {}), "HANDOFF_TARGET",
            "Reuse the already presented item.")
    if context.get("plan_id"):
        require(task.get("plan_id") == context["plan_id"], "HANDOFF_TARGET", "Use the active plan.")
        plan = get(state, "retest_plan", context["plan_id"])
        run = plan.get("execution", {})
        require(run.get("status") == "running" and run.get("current_session_id") == task["session_id"],
                "HANDOFF_TARGET", "Only roll forward within this running group.")
        slot = task.get("target_slot")
        require(type(slot) is int and 0 <= slot < len(plan["slots"]) and slot != context.get("slot_index")
                and plan["slots"][slot].get("binding", {}).get("problem_id", target) == target
                and not any(item.get("slot_index") == slot for item in exercise.get("presentations", {}).values()
                            if item.get("plan_id") == task["plan_id"]),
                "HANDOFF_TARGET", "Identify the next unpresented plan slot.")
    else:
        order = exercise.get("teaching_sequence", [])
        require(not task.get("plan_id") and pid in order and order[order.index(pid) + 1:][:1] == [target],
                "HANDOFF_TARGET", "Use the next problem in the current teaching order.")


def _check_draft_sources(state, task):
    for source in task.get("basis", []):
        _basis(state, task["course_id"], source)
    for ref in task.get("method_refs", []):
        _keys(ref, ["id", "version", "part_ids"])
        data = get(state, "course_method", ref["id"])
        parts = set(_strings(ref["part_ids"], "part_ids", True))
        # A revision to a different suggestion cannot invalidate this task.
        # Every claimed premise must still be the version that was reviewed.
        bound = [entry["revision"] for entry in data["history"] if entry["version"] == ref["version"]]
        require(data["course_id"] == task["course_id"] and data["status"] == "active"
                and len(bound) == 1 and parts <= usable_parts(state, data)
                and all(data["parts"][key]["revision"] <= bound[0] for key in parts),
                "METHOD_DEPENDENCY", "This draft depends on a changed or disputed method.")


def handoff_status(state, task):
    """An old appointment cannot be revived by re-enabling background work."""
    if task["status"] == "takeover":
        return task["status"]
    sid, cid = task["session_id"], task["course_id"]
    prefs = get(state, "classroom_preferences", cid, False) or {}
    choices = get(state, "classroom_intent", sid, False) or {}
    if task["target_kind"] == "problem":
        exercise = get(state, "exercise", task["activity_id"], False) or {}
        if task["target_id"] in exercise.get("presentations", {}):
            return "fulfilled"
    else:
        from .lesson_segments import route_view
        route = route_view(state, task["activity_id"])
        if route and any(item["item_id"] == task["target_id"] and
                         set(item["presented_block_ids"]) - set(task["prior_presentations"])
                         for item in route["items"]):
            return "fulfilled"
    if (not prefs.get("background", True) or prefs.get("last_background_stop", 0) >= task["dispatched"]
            or choices.get("last_stop", 0) >= task["dispatched"]
            or any(row["kind"] == "exam" and row["version"] > task["dispatched"]
                   for row in state["objects"].values())):
        return "cancelled"
    try:
        context = method_context(state, cid, session_id=sid, problem_id=task.get("problem_id"))
        _handoff_target(state, task, context)
        _check_draft_sources(state, task)
    except DomainError:
        return "recheck"
    return task["status"]


def next_action(state, task):
    from .feedback import obligations
    status = handoff_status(state, task)
    if status in ("cancelled", "recheck", "takeover", "fulfilled"):
        return status
    due = obligations(state, task["activity_id"])
    if due["pending"] or due["unresolved"]:
        return "feedback_first"
    return {"dispatched": "fetch_or_take_over", "completed": "fetch_or_take_over",
            "returned": "teacher_review", "accepted": "check_submission"}[status]


def _handoff(state, request, p):
    """The ledger keeps appointment/receipt metadata only. No draft, key or rubric."""
    teacher = _teacher(request)
    base = ["id", "course_id", "event"]
    fields(p, *base)
    event, identity, cid = p["event"], p["id"], p["course_id"]
    if event == "dispatch":
        _keys(p, base + ["activity_id", "session_id", "assignee", "target_kind", "target_id",
                         "cross_turn", "private_preview", "independent"],
              ["problem_id", "plan_id", "target_slot", "basis", "method_refs"])
        _new(state, "classroom_handoff", identity)
        sid = p["session_id"]
        _text(p["target_id"], "target_id")
        _text(p["assignee"], "assignee")
        require(all(p[k] is True for k in ("cross_turn", "private_preview", "independent")),
                "HANDOFF_UNAVAILABLE", "Prepare on demand if the host or the task cannot be delegated safely.")
        require(preferences(state, cid)["background"], "HANDOFF_UNAVAILABLE", "Background work is disabled.")
        context = method_context(state, cid, session_id=sid, problem_id=p.get("problem_id"))
        _handoff_target(state, p, context)
        _check_draft_sources(state, p)
        for row in state["objects"].values():
            existing = row["data"]
            if row["kind"] != "classroom_handoff" or existing["session_id"] != sid:
                continue
            status = handoff_status(state, existing)
            require(status in ("takeover", "cancelled", "fulfilled") or
                    (status == "accepted" and not existing.get("plan_id")
                     and existing["target_kind"] == "problem" and existing["target_id"] == p.get("problem_id")),
                    "HANDOFF_OCCUPIED", "Pick up or take over the existing task before starting another.")
        data = {k: v for k, v in p.items() if k != "event"}
        if p["target_kind"] == "segment":
            from .lesson_segments import route_view
            data["prior_presentations"] = next(row["presented_block_ids"]
                for row in route_view(state, p["activity_id"])["items"] if row["item_id"] == p["target_id"])
        data.update(dispatched=state["revision"] + 1, status="dispatched", teacher=teacher)
    else:
        data = _read(state, request, "classroom_handoff", identity)
        status = handoff_status(state, data)
        require(data["course_id"] == cid and status not in ("takeover", "accepted", "fulfilled")
                and (data["status"] != "accepted" or event == "takeover"),
                "HANDOFF_CLOSED", "Ignore late returns and retain the adopted work.")
        if event == "takeover":
            _keys(p, base)
            data.update(status="takeover", taken_over_by=teacher)
        else:
            require(status in ("dispatched", "completed", "returned"),
                    "HANDOFF_CLOSED", "The appointment is cancelled or its evidence has changed.")
            if event == "completed":
                _keys(p, base)
                require(status == "dispatched", "HANDOFF_ORDER", "A completion signal cannot replace a draft.")
            elif event == "returned":
                _keys(p, base + ["draft_digest"])
                fingerprint = _text(p["draft_digest"], "draft_digest")
                require(status in ("dispatched", "completed") and len(fingerprint) == 64
                        and all(c in "0123456789abcdef" for c in fingerprint), "HANDOFF_ORDER",
                        "Use the receipt for the complete draft from this appointment.")
                data["draft_digest"] = fingerprint
            elif event == "accepted":
                _keys(p, base + ["draft_digest", "review", "exposure", "purpose"])
                require(status == "returned" and data["draft_digest"] == p["draft_digest"],
                        "HANDOFF_ORDER", "Review the actual returned version before adopting it.")
                require(next_action(state, data) == "teacher_review", "HANDOFF_FEEDBACK",
                        "First address the current submission.")
                require(p["exposure"] in ("none", "direction_given", "unknown")
                        and p["purpose"] in ("independent", "assisted")
                        and (p["exposure"] == "none" or p["purpose"] == "assisted"), "HANDOFF_EXPOSURE",
                        "A previously shown direction cannot test independent discovery.")
                data.update(review=_text(p["review"], "review"), exposure=p["exposure"],
                            purpose=p["purpose"], reviewed_by=teacher)
            else:
                raise DomainError("HANDOFF_ORDER", "Unknown handoff transition.")
            data["status"] = event
    return [put("classroom_handoff", identity, data)]
