"""Teaching recovery and current-session source readiness."""
from copy import deepcopy

from t2ag_next.core.model import DomainError, get, require
from t2ag_next.domains import compounding, support
from t2ag_next.domains.course import learning
from t2ag_next.domains.groups import planning as groups
from .navigation import build_chat_delivery_floor, lesson_stage
from .state_queries import _effective_cursor, _entities, _group_display_day, _size, related_activities, resolve, working_set


def _evidence_details_on_demand(value):
    """Keep original answers/judgments; new vector details have their own reader."""
    if isinstance(value, dict):
        return {key: _evidence_details_on_demand(item) for key, item in value.items()
                if key not in {'vector', 'episode_declarations', 'episode_evidence'}}
    if isinstance(value, list):
        return [_evidence_details_on_demand(item) for item in value]
    return value


def teaching_readiness(state, session_id, activity_id):
    """Validate the current source closure from one immutable read snapshot."""
    errors = []
    def fetch(kind, identity):
        obj = get(state, kind, identity, False) if identity else None
        if obj is None:
            errors.append(f"missing {kind}: {identity}")
        return obj or {}
    session = fetch("session", session_id)
    activity = fetch("activity", activity_id)
    if session.get("status") != "active" or session.get("readiness") != "ready" or session.get("activity_id") != activity_id:
        errors.append("session is not active and ready for this activity")
    scope_id, prep_id = activity.get("scope_id"), activity.get("preparation_id")
    scope, prep = fetch("scope", scope_id), fetch("preparation", prep_id)
    scan = fetch("scan", session.get("scan_id"))
    lm = fetch("lessonmap", prep.get("lessonmap_id"))
    if not (scope_id and prep_id and session.get("scope_id") == scope_id and session.get("preparation_id") == prep_id
            and scope.get("activity_id") == prep.get("activity_id") == lm.get("activity_id") == activity_id
            and prep.get("scope_id") == lm.get("scope_id") == scan.get("scope_id") == scope_id
            and scan.get("session_id") == session_id):
        errors.append("session, preparation, map, Scope and scan identities disagree")
    ids = scope.get("page_ids", [])
    deliveries, receipts = scan.get("deliveries", []), prep.get("receipts", [])
    if not ids or set(lm.get("page_ids", [])) != set(ids) or {d.get("page_id") for d in deliveries} != set(ids) or {d.get("page_id") for d in receipts} != set(ids):
        errors.append("Scope page coverage is incomplete")
    for delivery in deliveries:
        page = fetch("page", delivery.get("page_id"))
        source = fetch("source", page.get("source_id"))
        try:
            learning.validate_current_page(state, delivery.get("page_id"))
        except DomainError as error:
            errors.append(error.message)
        page_head = fetch("page_head", f"{page.get('source_id')}/{page.get('pdf_page_index')}")
        if page_head.get("page_id") != delivery.get("page_id"):
            errors.append("verified page version changed after Scope preparation")
        if delivery.get("session_id") != session_id or delivery.get("source_document_sha256") != source.get("content_sha256"):
            errors.append("page delivery identity differs")
        if delivery.get("form") == "verified_text":
            if page.get("layout_critical") is not False or delivery.get("content") != page.get("verified_text"):
                errors.append("verified text delivery is incomplete or layout-sensitive")
        elif delivery.get("form") == "render_png":
            if not page.get("render_blob_sha256") or delivery.get("blob_sha256") != page.get("render_blob_sha256") or delivery.get("whole_page") is not True:
                errors.append("whole-page image evidence differs")
        elif delivery.get("form") == "pdf_direct":
            if delivery.get("whole_page") is not True:
                errors.append("whole PDF page delivery required")
        else:
            errors.append("unknown page delivery form")
    return {"ready": not errors, "errors": errors}


def teaching_context(state, result, student, scope, session_id, level, *, exercise_mode=None):
    require(scope is not None, "SCOPE_REQUIRED", "Teaching recovery needs a course identity.")
    course_id, course = resolve(state, "course", scope)
    result["course"] = {"id": course_id, **course}
    from t2ag_next.projections.progress import course_progress
    result["progress"] = course_progress(state, course_id)
    from t2ag_next.projections.views import teaching_rules
    active_rules = teaching_rules(state, {'id': course_id})
    if active_rules:
        result['active_rules'] = [{'id': row['id'], 'wake': row.get('wake'),
                                   'inspect': ['inspect', 'rule', row['id']]} for row in active_rules]
    result["compounding"] = compounding.recovery(state, course_id=course_id,
                                               limit=compounding.DEFAULT_LIMIT if level in ("critical", "L0") else None)
    result["related_activities"] = related_activities(state, course_id)
    result["working_set"] = working_set(state, scope=course_id, limit=12 if level in ("critical", "L0") else None)
    result["groups"] = []
    group_day,group_date_basis = _group_display_day(student)
    for identity, group in _entities(state, "group").items():
        if group.get("status") == "active" and course_id in group.get("members", []):
            parameter_plan = groups.plan_view(group, group_day)
            parameter_plan["display_date_basis"] = deepcopy(group_date_basis)
            calendar = {k: v for k, v in group.get("calendar", {}).items()
                        if k not in {"body", "legacy", "legacy_fields", "tables"}}
            result["groups"].append({"id": identity, "status": "active",
                "calendar": calendar, "time_plan": parameter_plan["current"]["time_plan"],
                "frequency_plan": parameter_plan["current"]["frequency_plan"], "parameter_plan": parameter_plan,
                "closing_condition_count": len(group.get("closure_conditions", [])),
                "plan_and_review_available_in": "inspect group " + identity})
    result["bindings"] = []
    for identity, binding in _entities(state, "binding").items():
        if binding.get("status") == "active" and course_id in binding.get("course_ids", []):
            observations = binding.get("observations", [])
            result["bindings"].append({"id": identity, "course_ids": binding["course_ids"],
                "intent": binding.get("intent"), "ritual_anchor": binding.get("ritual_anchor"),
                "budget_weight": 0, "latest_observation": observations[-1] if observations else None,
                "history_available_in": "inspect binding " + identity})
    if course.get("teacher_id"):
        result["teacher"] = get(state, "teacher", course["teacher_id"])
    if course.get("teacher_overlay_id"):
        result["teacher_overlay"] = {"attributed_preferences_not_machine_enforcement": True,
                                     **get(state, "teacher_overlay", course["teacher_overlay_id"])}
        # A course's own overlay overrides the shared one; the shared fixed rules still apply (DEV11 review F7).
        shared = get(state, "teacher_overlay", "current", False)
        if shared is not None and "course_id" not in shared and course["teacher_overlay_id"] != "current":
            result["shared_teacher_overlay"] = {"attributed_preferences_not_machine_enforcement": True, **shared,
                "precedence": "course teacher_overlay overrides these preferences; non_overridable rules always apply"}
    if course.get("status") == "planned":
        result.update(learning_ready=False, waiting_for="course_activation", current_activity=None)
        return _size(result, state)
    activity_id = course.get("current_activity_id")
    if not activity_id and course.get("status") == "ongoing" and course.get("course_type") in {"project", "praxis"}:
        kind = course["course_type"]
        result.update(learning_ready=False, current_activity=None,
                      waiting_for=f"{kind}_work",
                      course_work={"kind": kind, "read": ["read", "course", course_id],
                                   "action": "project.verification.plan" if kind == "project" else "praxis.record"})
        if course.get("uncertainties"):
            result.update(recovery_settled=False, waiting_for="clarify_conflict",
                          uncertainties=deepcopy(course["uncertainties"]))
        elif course.get("paused"):
            result["waiting_for"] = "resume_course"
        return _size(result, state)
    require(bool(activity_id), "NO_FRONT_ACTIVITY", "No unambiguous current activity; select a named activity.")
    activity = get(state, "activity", activity_id)
    require(activity.get("course_id") == course_id, "ROUTE_CONFLICT", "Course and current activity disagree.")
    cursor = _effective_cursor(state, get(state, "cursor", activity_id, False) or {})
    activity_learning_mode = activity.get("learning_mode",course.get("learning_mode"))
    result["effective_activity_learning_mode"] = activity_learning_mode
    from t2ag_next.domains.course.lesson_segments import route_view
    route = route_view(state, activity_id)
    if route:
        result["lesson_route"] = route
    result.update(current_activity={"id": activity_id, **activity}, cursor=cursor,
                  waiting_for=cursor.get("waiting_for", "activity_start"), learning_ready=False)
    uncertainties = course.get("uncertainties", []) + activity.get("uncertainties", []) + cursor.get("uncertainties", [])
    result["uncertainties"] = uncertainties
    if uncertainties:
        result.update(recovery_settled=False, waiting_for="clarify_conflict")
    elif course.get("status") == "paused" or course.get("paused"):
        result["waiting_for"] = "resume_course"
    elif course.get("status") != "ongoing":
        result["waiting_for"] = "course_closed" if course.get("status") in ("completed", "closed_incomplete") else "clarify_course_state"
    elif activity.get("status") == "pending_close":
        result["waiting_for"] = "confirm_close"
        result["pending_close"] = activity.get("pending_close") or cursor.get("pending_body")
        result["pending_sha256"] = activity.get("pending_sha256")
        if not result["pending_close"]:
            result.update(recovery_settled=False, waiting_for="recover_missing_close_body")
    elif activity.get("status") != "ongoing":
        result["waiting_for"] = "select_or_reopen_activity"
    elif activity_learning_mode != "textbook":
        result["learning_ready"] = True
    else:
        readiness = teaching_readiness(state, session_id, activity_id)
        ready = readiness["ready"]
        # Session shape is deliberately checked, never inferred from a historical
        # scan, a preparation snapshot or a caller's assertion of readiness.
        result["learning_ready"] = ready
        result["source_readiness"] = readiness
        if not ready:
            result["warnings"].append("Current-session source consumption must be established before textbook teaching.")
    if cursor.get("cloud_anchor",{}).get("status") == "pending_mapping":
        result.update(learning_ready=False,cloud_anchor=deepcopy(cursor["cloud_anchor"]))
        result["warnings"].append("The reported cloud position needs exact local mapping; the cursor retains its unfinished local gate.")
    saved_block = get(state, "block", cursor["block_id"], False) if cursor.get("block_id") else None
    if saved_block and saved_block.get("responses"):
        response = saved_block["responses"][-1]
        judgement = next((j for j in reversed(saved_block.get("judgments", [])) if response.get("response_id") is not None and j.get("response_id") == response["response_id"]), None)
        result["saved_response"] = {"block_id": cursor["block_id"], "response": deepcopy(response),
                                    "judgement": deepcopy(judgement),
                                    "meaning": "Saved learner evidence; not current-session source reading or permission to advance."}
    if result["learning_ready"] and cursor.get("block_id"):
        block = get(state, "block", cursor["block_id"], False)
        if block is None and cursor.get("legacy") and cursor.get("requires_current_session_revalidation"):
            # An imported logical checkpoint is a saved position, not an
            # already prepared teaching body in this runtime.
            result["current_anchor"] = {"id": cursor["block_id"], "position": cursor.get("position"),
                                        "kind": "legacy_saved_position", "requires_preparation": True}
            result.update(learning_ready=False, waiting_for="prepare_saved_position")
        else:
            require(block is not None, "RESUME_BLOCK_STORED_INVALID", f"Missing retained cursor block: {cursor['block_id']}")
            result["current_block"] = {"id": cursor["block_id"], **block}
            if block.get("criterion_id"):
                result["current_criterion"] = {"id": block["criterion_id"], **get(state, "criterion", block["criterion_id"])}
    questions = [(qid, q) for qid, q in _entities(state, "question").items()
                 if q.get("course_id") == course_id or q.get("activity_id") == activity_id]
    result["open_questions"] = [{"id": qid, **q} for qid, q in questions if support.question_status(state, qid) not in ("closed", "answered", "merged")]
    from t2ag_next.domains.course.retests import execution_view
    snapshot = {**state, 'objects': dict(state['objects'])}
    session = get(snapshot, 'session', session_id, False) if session_id else None
    actual_class = (session or {}).get('class_session_id') or session_id
    execution_rows = []
    historical_exception_count = historical_plan_count = 0
    for plan_id, plan in _entities(snapshot, 'retest_plan').items():
        if plan.get('course_id') != course_id:
            continue
        execution = plan.get('execution') or {}
        opened = [row for row in execution.get('exceptions', []) if row.get('status') == 'open']
        relevant = (plan.get('group_id') and plan.get('status') == 'pending'
                    or execution.get('status') in {'running', 'paused'}
                    or actual_class and execution.get('class_session_id') == actual_class
                    or session_id and session_id in plan.get('session_ids', []))
        if opened and not relevant:
            historical_exception_count += len(opened)
            historical_plan_count += 1
        if relevant:
            view = execution_view(snapshot, plan_id)
            execution_rows.append({key: deepcopy(view[key]) for key in (
                'plan_id', 'class_session_id', 'status', 'planned_count', 'answered_count',
                'assessed_count', 'credit_counts', 'next_position')})
            if plan.get('group_id'):
                execution_rows[-1].update(group_id=plan['group_id'], activity_id=execution.get('activity_id'),
                                          pending_slots=view['pending_slots'],
                                          status=execution.get('status', plan['status']),
                                          unissued_slots=view.get('unissued_slots', view['pending_slots']))
                if 'score' in view:
                    execution_rows[-1]['score'] = {k: v for k, v in view['score'].items() if k != 'slot_scores'}
            if view.get('changed_cause_slots'):
                execution_rows[-1]['changed_cause_slots'] = view['changed_cause_slots']
            execution_rows[-1]['open_exception_ids'] = [row['id'] for row in view['open_exceptions']]
            execution_rows[-1]['inspect'] = ['inspect', 'retest_plan', plan_id]
    if execution_rows:
        result['retest_executions'] = execution_rows
    if historical_exception_count:
        result['retained_retest_exceptions'] = {'count': historical_exception_count,
            'plans': historical_plan_count, 'read': ['read', 'retest-executions', course_id]}
    result['learning_evidence'] = {'read': ['read', 'learning-evidence', activity_id],
                                   'historical_judgments_retained': True}
    result["answered_questions"] = [{"id": qid, "status": "answered", "title": q.get("title"), "inspect": ["question", qid]}
                                    for qid, q in questions if q.get("status") == "answered"]
    notes = [e for e in state["objects"].values() if e["kind"] == "study_note" and e["data"].get("activity_id") == activity_id]
    if notes:
        latest = max(notes, key=lambda e: e["version"])
        result["saved_note"] = {"id": latest["id"], **get(state, "study_note", latest["id"])}
    result["suggestions"] = [{"id": sid, **d} for sid, d in _entities(state, "suggestion").items()
                             if d.get("scope") == course_id and d.get("status") in ("proposed", "deferred")]
    if level in ("critical", "L0") or result["compounding"]["cue_policy"] == "pointers_only_during_independent_work":
        result["methods"] = deepcopy(result["compounding"]["methods"]["items"])
    else:
        result["methods"] = support.discover_methods(state, course_id=course_id)
    if level in ("L1", "L2"):
        result["checkpoints"] = {cid: c for cid, c in _entities(state, "checkpoint").items() if c.get("activity_id") == activity_id or c.get("course_id") == course_id}
        result["source_manifest"] = [{"id": sid, **get(state, "source", sid)} for sid in course.get("source_ids", [])]
    if level == "L2":
        from t2ag_next.domains.course.course_methods import PRIVATE_KINDS
        result["history"] = {k: v for k, v in state["objects"].items()
                             if v["kind"] not in PRIVATE_KINDS
                             and (v["data"].get("course_id") == course_id or v["data"].get("activity_id") == activity_id)}
        if not result["learning_ready"] and activity_learning_mode == "textbook":
            result["history"] = {k: v for k, v in result["history"].items() if v["kind"] not in ("page", "block", "source", "scan")}
    if level in ("critical", "L0"):
        for field in ('current_block', 'saved_response'):
            if field in result:
                result[field] = _evidence_details_on_demand(result[field])
        for name in ("methods", "suggestions"):
            result[name] = [{k: v for k, v in row.items() if k in {"id", "kind", "status", "scope", "course_id", "reading_id", "title", "testable_prediction", "claim", "owner", "confirmation_status", "method_scope", "inspect", "discovery_is_not_consumption", "available_for_use", "unavailable_reason", "truncated_fields"}}
                            for row in result[name]]
    from .navigation import attach_exercise, for_teaching
    attach_exercise(state, activity_id, result, mode=exercise_mode)
    if 'gate_navigation' not in result:
        result['gate_navigation'] = for_teaching(state, activity_id, session_id, result['waiting_for'],
                                                 learning_ready=result['learning_ready'])
    if result['gate_navigation']['gate'] == 'G.presentation':
        # Issuing a ticket preserves the saved stop. Only this session can act on it.
        result['waiting_for'] = 'ready'
        cursor.update(waiting_for='ready', next_action='deliver_authorized_block')
    return _size(result, state)
