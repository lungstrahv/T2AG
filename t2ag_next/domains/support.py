"""Named support-domain transitions. This module does not perform I/O."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import re

from t2ag_next.core.digests import digest
from t2ag_next.core.model import DomainError, fields, get, put, require, require_student, require_student_decision, version
from t2ag_next.domains.common import FIXED_ZONES, _activity, _all, _course, _new, _provenance, _read, student_learning_day
from t2ag_next.domains.course import episode_evidence as episode_evidence
from t2ag_next.domains.course import feedback


DOMAIN_DECLARATION = {
    "order": 0,
    "kinds": {
        "activity", "alias", "binding", "checkpoint", "close", "completion", "course", "course_close",
        "engagement", "engagement_entry", "external", "external_use", "group", "group_assessment",
        "group_keystone_entry", "group_observation", "group_progress", "group_review", "group_triage",
        "handoff", "milestone", "praxis", "reading", "skin", "student", "study_note", "suggestion", "timespan",
    },
    "checks": {
        "routes": {"activity", "course"},
        "references": {"activity", "alias", "course"},
        "groups": {"activity", "course", "group", "group_assessment", "group_keystone_entry",
                   "group_observation", "group_progress", "group_triage", "timespan"},
        "teaching": {"activity", "course"},
        "domain_references": {"activity", "checkpoint", "completion", "course", "group", "reading", "study_note", "timespan", "student"},
        "authorization": {"activity", "course"},
        "cloud": {"activity", "course", "timespan"},
        "lifecycles": {"activity", "checkpoint", "course", "engagement", "reading", "timespan"},
        "exam_inventory": {"activity", "group", "student", "timespan"},
    },
    "check_reads": {"lifecycles": {kind: "entity" for kind in ("course", "activity", "reading", "timespan")}},
}


def question_status(state, identity):
    """Validate merge lineage without dropping the original question history."""
    original = get(state, "question", identity)
    current, seen = original, {identity}
    while current.get("status") == "merged":
        target_id = current.get("merged_into")
        if not target_id or target_id in seen:
            return "invalid_merge"
        target = get(state, "question", target_id, False)
        if not target or target.get("activity_id") != original.get("activity_id") or not any(x.get("question_id") == identity for x in target.get("merged_sources", [])):
            return "invalid_merge"
        seen.add(target_id)
        identity, current = target_id, target
    return "merged" if original.get("status") == "merged" else current.get("status")


def _evidence(p):
    fields(p, "evidence")
    require(isinstance(p["evidence"], list) and bool(p["evidence"]), "EVIDENCE_REQUIRED", "Provide actual evidence references.")


def _contributions(s, r, p):
    """Bind consumed candidates while creating the actual local result."""
    refs = p.get("contribution_refs", [])
    require(isinstance(refs, list), "CONTRIBUTION_REFS", "Contribution references must be a list.")
    for ref in refs:
        require(isinstance(ref, dict) and set(ref) == {"kind", "id", "sha256"} and ref["kind"] in ("contribution", "reading_contribution"), "CONTRIBUTION_REFS", "Use an exact candidate identity and semantic hash.")
        candidate = _read(s, r, ref["kind"], ref["id"])
        actual = candidate["envelope"]["content_sha256"] if ref["kind"] == "contribution" else candidate["payload"]["semantic_sha256"]
        require(ref["sha256"] == actual, "CONTRIBUTION_CHANGED", "Consumption must refer to the actual imported candidate.")


CLOSE_REVIEW_SWITCHES = {"lesson_actual_review", "lesson_knowledge_absorption", "lesson_student_feedback",
                         "exercise_problem_review", "exercise_knowledge_mastery"}


def reading_view(data):
    """Resolve old and current upgrade fields without rewriting retained history."""
    row = deepcopy(data)
    def target(value):
        return value.strip() if isinstance(value, str) and value.strip() not in {"", "—", "-"} else None
    old, current = target(row.get("upgraded_to_course")), target(row.get("course_id"))
    if old and current and old != current:
        row["relationship_conflict"] = {"upgraded_to_course": old, "course_id": current}
    else:
        row["upgraded_to_course"] = old or current
    return row


def _linked_courses(s, r, values):
    require(isinstance(values, list) and all(isinstance(x, str) and x.strip() for x in values)
            and len(set(values)) == len(values), "LINKED_COURSES", "Use a distinct list of actual course identities.")
    for identity in values:
        _course(s, r, identity)
    return deepcopy(values)


def method_scope(data):
    """Classify scope without promoting ambiguous imported text to authority."""
    course, reading = data.get("course_id"), data.get("reading_id")
    global_scope = data.get("scope") == "global"
    if sum(bool(x) for x in (course, reading, global_scope)) > 1:
        return {"kind": "unresolved", "reason": "conflicting_scope"}
    if course:
        return {"kind": "course", "id": course}
    if reading:
        return {"kind": "reading", "id": reading}
    if global_scope:
        return {"kind": "global"}
    path = data.get("legacy", {}).get("legacy_path", "")
    if path.endswith("/reasoning_patterns.md"):
        return {"kind": "global", "legacy": True}
    return {"kind": "unresolved", "reason": "scope_not_recorded"}


def method_available(data):
    """All retained retirement spellings are terminal for new practice."""
    return not (data.get("retired") or data.get("status") == "retired"
                or data.get("method_status") == "superseded")


def _method_context(s, r, data, *, check_course=True):
    """Resolve an actual use, including legacy uses without a stored course."""
    if data.get("anchor") and not data.get("activity_id") and not data.get("reading_id"):
        context = {"anchor": episode_evidence.scope_anchor(data["anchor"])}
        if data.get("course_id"):
            if check_course:
                _read(s, r, "course", data["course_id"])
            context["course_id"] = data["course_id"]
        return context
    require(bool(data.get("activity_id")) != bool(data.get("reading_id")),
            "METHOD_SCOPE", "Use exactly one actual course activity or reading activity.")
    if data.get("activity_id"):
        activity = _read(s, r, "activity", data["activity_id"])
        course_id = activity["course_id"]
        if check_course:
            _read(s, r, "course", course_id)
        require(data.get("course_id", course_id) == course_id, "METHOD_SCOPE", "Use belongs to its activity's course.")
        return {"activity_id": data["activity_id"], "course_id": course_id}
    require(not data.get("course_id"), "METHOD_SCOPE", "Reading use retains its reading identity.")
    _read(s, r, "reading", data["reading_id"])
    return {"reading_id": data["reading_id"]}


def _method_source_scope(s, r, kind, data):
    if kind == "review":
        return _method_source_scope(s, r, "attempt", _read(s, r, "attempt", data["attempt_id"]))
    require(not (data.get("reading_id") and (data.get("activity_id") or data.get("course_id"))),
            "METHOD_EVIDENCE_SCOPE", "Select evidence with one explicit scope; preserve conflicting imported evidence for maintainer review.")
    if data.get("activity_id"):
        activity = _read(s, r, "activity", data["activity_id"])
        course_id = activity["course_id"]
        require(data.get("course_id", course_id) == course_id, "METHOD_EVIDENCE_SCOPE", "Evidence course conflicts with its activity.")
        _read(s, r, "course", course_id)
        return {"course_id": course_id}
    if data.get("reading_id"):
        _read(s, r, "reading", data["reading_id"])
        return {"reading_id": data["reading_id"]}
    if data.get("course_id") and data.get("scope") != "global":
        _read(s, r, "course", data["course_id"])
        return {"course_id": data["course_id"]}
    raise DomainError("METHOD_EVIDENCE_SCOPE", "Unscoped or global stock is not evidence of this particular use.")


def _method_refs(s, r, refs, context, *, after_version=None):
    """Check identity, current dependencies and scope, never semantic truth."""
    allowed = {"review", "attempt", "block", "thought", "reflection", "reading_note", "study_note", "milestone", "praxis", "engagement", "engagement_entry", "reading"}
    require(isinstance(refs, list) and bool(refs), "EVIDENCE_REQUIRED", "Keep actual scoped evidence identities.")
    result = []
    for ref in refs:
        if isinstance(ref, dict) and "anchor_kind" in ref:
            result.append(episode_evidence.scope_anchor(ref))
            continue
        require(isinstance(ref, dict) and set(ref) == {"kind", "id"}
                and isinstance(ref["kind"], str) and ref["kind"] in allowed,
                "EVIDENCE_REFERENCE", "Use kind/id references to actual learning observations.")
        data = _read(s, r, ref["kind"], ref["id"])
        scope = _method_source_scope(s, r, ref["kind"], data)
        expected_scope = {"reading_id": context["reading_id"]} if context.get("reading_id") else {"course_id": context.get("course_id")}
        require(scope == expected_scope, "METHOD_EVIDENCE_SCOPE", "Evidence must belong to this reading or this use's course, including later activities.")
        number = version(s, ref["kind"], ref["id"])
        if after_version is not None:
            require(number > after_version, "METHOD_FEEDBACK_EARLY", "Feedback needs evidence recorded or revised after the actual use.")
        result.append({**ref, "version": number})
    require(len({digest(x) for x in result}) == len(result), "DUPLICATE_EVIDENCE", "One source is one observation.")
    return result


def discover_methods(state, *, course_id=None, reading_id=None, include_history=False):
    """Read-only candidates for this scope; discovery is never a use receipt."""
    require(not (course_id and reading_id), "METHOD_SCOPE", "Select one course or reading activity.")
    if course_id: get(state, "course", course_id)
    if reading_id: get(state, "reading", reading_id)
    rows = []
    from t2ag_next.domains.reflection_links import method_assessment
    for kind in ("reflection", "pattern", "keystone"):
        for identity, data in _all(state, kind):
            scope = method_scope(data)
            applies = (scope["kind"] == "global" and kind in {"pattern", "reflection"}) or \
                (scope["kind"] == "course" and scope["id"] == course_id) or \
                (scope["kind"] == "reading" and scope["id"] == reading_id)
            if applies:
                assessment = method_assessment(state, kind, identity)
                if not assessment["usable"] and not include_history:
                    continue
                # A history pointer is useful; stale advice must not reappear
                # as an unlabelled body through this older discovery entry.
                body = deepcopy(data) if assessment["usable"] else {}
                rows.append({**body, "kind": kind, "id": identity, "method_scope": scope,
                             "inspect": [kind, identity], "discovery_is_not_consumption": True,
                             "available_for_use": assessment["usable"], "method_state": assessment})
    return rows


def binding_view(data):
    """Expose imported elastic R and the older shared-ritual extension distinctly."""
    row = deepcopy(data)
    if row.get("legacy_fields", {}).get("legacy_frozen") is True:
        row["legacy_frozen"] = True
    kind = row.get("binding_type")
    if not kind:
        kind = "elastic" if row.get("group_id") and len(row.get("course_ids", [])) == 1 else "shared_ritual"
        row["compatibility"] = "imported_elastic" if kind == "elastic" else "legacy_shared_ritual_extension"
    row["binding_type"] = kind
    if kind == "elastic" and not row.get("course_id") and len(row.get("course_ids", [])) == 1:
        row["course_id"] = row["course_ids"][0]
    row["budget_weight"] = 0
    return row


def _elastic(s, r, data):
    require(not data.get("legacy_frozen"), "BINDING_FROZEN", "Frozen legacy reading evidence cannot be activated or reused.")
    fields(data, "course_id", "group_id")
    course = _course(s, r, data["course_id"])
    require(course["course_type"] in {"project", "praxis"}, "BINDING_COURSE_TYPE", "Elastic R binds one Project or Praxis course; Mastery is not R.")
    _read(s, r, "group", data["group_id"])
    require(data.get("course_ids", [data["course_id"]]) == [data["course_id"]], "BINDING_COURSE", "Elastic R has exactly one course.")


PROJECT_STEPS = {"A": ("reproducibility", "acceptance", "oral_explanation", "blind_change", "record"),
                 "B": ("metrics", "independent_trial", "record"),
                 "B-K": ("metrics", "independent_trial", "record")}


def _meaningful(value):
    return isinstance(value, str) and any(char.isalnum() for char in value)


def _verification_reference(s, r, ref, course_id):
    require(isinstance(ref, dict) and set(ref) == {"kind", "id"}, "VERIFICATION_REFERENCE", "Use exact kind/id evidence references.")
    require(ref["kind"] not in episode_evidence.GOVERNANCE_KINDS, "VERIFICATION_REFERENCE", "Governance annotations are not Project acceptance evidence.")
    data = _read(s, r, ref["kind"], ref["id"])
    owner = ref["id"] if ref["kind"] == "course" else data.get("course_id")
    if not owner and data.get("attempt_id"):
        data = _read(s, r, "attempt", data["attempt_id"])
        owner = data.get("course_id")
    if not owner and data.get("activity_id"):
        owner = _activity(s, r, data["activity_id"])["course_id"]
    require(owner is None or owner == course_id, "CROSS_COURSE_EVIDENCE", "Verification evidence explicitly owned by another course cannot pass this Project.")
    return {**ref, "version": version(s, ref["kind"], ref["id"])}


def _project_results(s, r, results, expected, course_id, waived=()):
    require(isinstance(results, dict) and set(results) == set(expected), "VERIFICATION_STEPS", "Report each frozen criterion or required step exactly once.")
    recorded = {}
    for name, row in results.items():
        require(isinstance(row, dict) and row.get("result") == ("waived" if name in waived else "pass") and _meaningful(row.get("summary")),
                "VERIFICATION_STEP_RESULT", "Every passing step needs its actual nonempty result, not a bare pass label.")
        refs = row.get("evidence_refs")
        require(isinstance(refs, list) and bool(refs), "VERIFICATION_REFERENCE", "Link each result to actual retained evidence records.")
        bound = []
        for ref in refs:
            bound.append(_verification_reference(s, r, ref, course_id))
        recorded[name] = {**deepcopy(row), "evidence_refs": bound}
    return recorded


def _capacity(s, course_id, activity_type, excluding=None):
    limit = {"lesson": 3, "exercise": 2}.get(activity_type)
    if limit:
        active = [i for i, a in _all(s, "activity") if i != excluding and a.get("course_id") == course_id
                  and a.get("activity_type") == activity_type and a.get("status") in ("ongoing", "pending_close")]
        require(len(active) < limit, "ACTIVITY_CAPACITY", f"Active {activity_type} capacity is {limit}.")


def _bound(p, proposal):
    fields(p, "body_sha256")
    require(p["body_sha256"] == digest(proposal), "BODY_CHANGED", "Decision is not bound to the current complete proposal.")


def _close_intent(request, outcome, course=False):
    # The caller chooses the action/outcome from the actual conversation.
    # Complete proposal, outcome and evidence bindings are checked by callers;
    # a phrase recognizer cannot establish permission to complete learning.
    return require_student_decision(request, error_code="CLOSE_INTENT_REQUIRED")


def _close_questions(s, activity_id):
    for identity, question in _all(s, "question"):
        if question.get("activity_id") == activity_id:
            status = question_status(s, identity)
            if status not in ("closed", "merged"):
                yield identity, question, status


def _exercise_close_basis(s, activity_id, exercise, read):
    problem_ids = exercise.get("source_order") or [
        identity for identity, problem in _all(s, "problem") if problem.get("activity_id") == activity_id
    ]
    # Explicit exercise links can cross activity boundaries. Old imports may
    # omit the review index, so also discover reviews of this activity's work.
    linked_reviews = set(exercise.get("review_ids", []))
    local_attempts = {identity for identity, attempt in _all(s, "attempt")
                      if attempt.get("activity_id") == activity_id}
    reviews = []
    for identity, review in _all(s, "review"):
        attempt_id = review.get("attempt_id")
        if identity in linked_reviews or attempt_id in local_attempts:
            review = read("review", identity)
            attempt = read("attempt", review["attempt_id"])
            if attempt.get("activity_id") == activity_id:
                reviews.append((identity, review))
    return problem_ids, reviews


def _feedback_at_close(state, request, identity, activity):
    def read(kind, item):
        return _read(state, request, kind, item)
    return feedback.close_facts(state, identity, activity["activity_type"], read)


def _lesson_close_blocks(s, activity_id, read):
    # Keep the union of adopted scopes. An unadopted draft cannot expand it.
    required_blocks = set()
    for prep_id, preparation in _all(s, "preparation"):
        if preparation.get("activity_id") == activity_id:
            read("preparation", prep_id)
            lessonmap = read("lessonmap", preparation["lessonmap_id"])
            require(lessonmap.get("activity_id") == activity_id, "PREPARATION_IDENTITY",
                    "A retained preparation must refer to this activity's map.")
            required_blocks.update(lessonmap["block_ids"])
    cursor = get(s, "cursor", activity_id, False)
    if cursor and cursor.get("block_id"):
        read("cursor", activity_id)
        if get(s, "block", cursor["block_id"], False):
            required_blocks.add(cursor["block_id"])
    required_blocks.update(identity for identity, block in _all(s, "block")
                           if block.get("activity_id") == activity_id
                           and block.get("status") in {"presented", "understood"})
    blocks = [(identity, read("block", identity)) for identity in sorted(required_blocks)]
    from t2ag_next.domains.course.lesson_segments import close_missing_items
    return close_missing_items(s, activity_id, blocks, read)


RECONCILED_COVERAGE = {"covered", "explicitly_deferred", "outside_active_lesson_boundary"}


def plan(s, r):
    action, p = r.get("action"), r.get("payload")
    fields(p, "id")
    i = p["id"]
    actor = _provenance(r)
    decision_verbs = {
        "course.create": ("create", "建立", "创建", "建课"),
        "course.activate": ("activate", "start", "启动", "激活", "开始"),
        "course.pause": ("pause", "暂停"), "course.resume": ("resume", "恢复", "继续"),
        "course.teacher": ("change", "assign", "换", "更改", "分配"),
        "activity.start": ("start", "开始", "启动"), "activity.reopen": ("reopen", "重新打开", "重新开启"),
        "group.activate": ("activate", "start", "激活", "开始", "启动"),
        "group.close": ("close", "结组", "关闭", "结束"),
    }
    if action == "student.update":
        require_student(r)
        d = _read(s, r, "student", i)
        fields(p, "declarations")
        require(isinstance(p["declarations"], dict), "INVALID_DECLARATIONS", "Declarations must be an object.")
        require("class_start_retest" not in p["declarations"], "RETEST_POLICY_ROUTE", "Set the class-start check with retest.policy.set.")
        require(not {"exercise_problem_closure", "exercise_problem_closure_decision"} & set(p["declarations"]), "EXERCISE_CLOSURE_ROUTE", "Set the per-problem hard gate with exercise.closure.set.")
        declarations = p["declarations"]
        if "teaching_mode" in declarations:
            episode_evidence.teaching_mode(declarations["teaching_mode"])
        proposed = {**d, **deepcopy(declarations)}
        if {"learning_timezone", "learning_day_cutoff"} & declarations.keys():
            cutoff = proposed.get("learning_day_cutoff", "04:00")
            require(isinstance(cutoff, str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", cutoff),
                    "CUTOFF_FORMAT", "The learning-day cutoff is a valid HH:MM time.")
            candidate = deepcopy(s)
            candidate["objects"]["student/current"]["data"] = proposed
            student_learning_day(candidate, "2000-01-01T12:00:00+00:00")
        if "exam_parameters" in declarations:
            from t2ag_next.domains.course.learning import _exam_parameters
            candidate = deepcopy(s)
            candidate["objects"]["student/current"]["data"] = proposed
            _exam_parameters(candidate, r)
        d.update(deepcopy(declarations))
        d["last_declaration"] = actor
        return [put("student", i, d)]

    if action == "teacher.register":
        fields(p, "name", "template", "overlay")
        require(isinstance(p["overlay"], dict), "INVALID_OVERLAY", "Use presentation-only overlay fields.")
        require(set(p["overlay"]) <= {"tone", "pace", "language", "display_name"}, "OVERLAY_AUTHORITY", "A teacher overlay cannot modify gates or standards.")
        return [_new(s, "teacher", i, {"name": p["name"], "template": p["template"], "overlay": p["overlay"], "identity_kind": "template_role", "provenance": actor})]

    if action == "course.create":
        fields(p, "title", "course_type")
        require(p["course_type"] in ("mastery", "project", "praxis"), "COURSE_TYPE", "Unknown course type.")
        mode = p.get("learning_mode")
        require((p["course_type"] == "mastery" and mode in ("textbook", "goal", "project")) or
                (p["course_type"] != "mastery" and mode is None), "LEARNING_MODE", "Only Mastery has a learning mode.")
        actor = require_student_decision(r, decision_verbs[action])
        d = {"title": p["title"], "course_type": p["course_type"], "learning_mode": mode,
             "source_ids": [], "status": "planned", "goal": p.get("goal"), "provenance": actor}
        if "teaching_mode" in p:
            d["teaching_mode"] = episode_evidence.teaching_mode(p["teaching_mode"])
        if p.get("teacher_id"):
            _read(s, r, "teacher", p["teacher_id"])
            d["teacher_id"] = p["teacher_id"]
        return [_new(s, "course", i, d)]

    if action == "course.definition.revise":
        d = _course(s, r, i)
        fields(p, "changes", "reason")
        require(d.get("status") in {"planned", "ongoing", "paused"}, "COURSE_TERMINAL", "A terminal course keeps its historical definition.")
        changes = p["changes"]
        require(isinstance(changes, dict) and bool(changes) and set(changes) <= {"title", "goal", "learning_mode", "teaching_mode"},
                "COURSE_DEFINITION_FIELDS", "Revise title, goal or Mastery learning mode without changing course identity, progress or type.")
        for name in {"title", "goal"} & set(changes):
            require(isinstance(changes[name], str) and bool(changes[name].strip()), "COURSE_DEFINITION_TEXT", "Keep an actual nonempty title or goal.")
        if "teaching_mode" in changes:
            episode_evidence.teaching_mode(changes["teaching_mode"])
        mode_change = "learning_mode" in changes and changes["learning_mode"] != d.get("learning_mode")
        preserved_activities = []
        if "learning_mode" in changes:
            require(d["course_type"] == "mastery" and changes["learning_mode"] in {"textbook", "goal", "project"}, "LEARNING_MODE", "Only Mastery has a learning mode.")
            if changes["learning_mode"] == "textbook" and d["status"] != "planned":
                require(bool(d.get("source_ids")), "SOURCE_REQUIRED", "Register this course's textbook before selecting active textbook progression.")
                for source_id in d["source_ids"]:
                    source = _read(s, r, "source", source_id)
                    require(i in source.get("course_ids", []), "SOURCE_COURSE", "The source must belong to this course.")
        if mode_change:
            for activity_id, activity in _all(s, "activity"):
                if activity.get("course_id") == i and "learning_mode" not in activity:
                    activity = _read(s, r, "activity", activity_id)
                    # Terminal activities can later reopen. Add only their
                    # original mode snapshot; closure state and evidence stay
                    # historical and are never recalculated by this revision.
                    activity["learning_mode"] = d.get("learning_mode")
                    preserved_activities.append(put("activity", activity_id, activity))
        require(any(d.get(name) != value for name, value in changes.items()), "COURSE_DEFINITION_UNCHANGED", "No definition field changed.")
        decision = require_student_decision(r)
        before = {name: deepcopy(d.get(name)) for name in ("title", "goal", "learning_mode", "teaching_mode")}
        d.update(deepcopy(changes))
        revision = s["revision"] + 1
        d.setdefault("definition_revisions", []).append({"revision": revision, "before": before,
            "after": {name: deepcopy(d.get(name)) for name in before}, "reason": p["reason"], "decision": decision,
            "effective_scope": "new_activities" if mode_change else "course_definition"})
        d["definition_revision"] = revision
        return [put("course", i, d)] + preserved_activities

    if action in ("course.activate", "course.pause", "course.resume", "course.teacher"):
        d = _course(s, r, i)
        if episode_evidence.rules6() and action in {"course.activate", "course.resume"}:
            from t2ag_next.domains.groups.planning import validate_start
            waiver = validate_start(s, r, course_id=i)
            if waiver:
                d["start_waiver"] = waiver
        actor = require_student_decision(r, decision_verbs[action])
        d["last_transition_decision"] = deepcopy(actor)
        if action == "course.teacher":
            fields(p, "teacher_id")
            _read(s, r, "teacher", p["teacher_id"])
            d["teacher_id"] = p["teacher_id"]
        elif action == "course.pause":
            require(d["status"] == "ongoing", "COURSE_STATE", "Only an ongoing course can be paused.")
            require(not d.get("paused"), "COURSE_STATE", "The course is already paused.")
            d["paused"] = True
            d.setdefault("pause_history", []).append({"transition": "pause", "learning_day": student_learning_day(s, p["happened_at"]) if p.get("happened_at") else None, "decision": actor})
        elif action == "course.resume":
            require(d.get("paused") is True or d.get("status") == "paused", "COURSE_STATE", "Course is not paused.")
            require(d.get("status") in ("ongoing", "paused"), "COURSE_STATE", "A terminal course cannot be resumed by a pause flag.")
            d["paused"] = False
            d["status"] = "ongoing"
            if not d.get("pause_history"):
                d["pause_history"] = [{"transition": "pause", "learning_day": None, "source": "historical_pause_start_unknown"}]
            d["pause_history"].append({"transition": "resume", "learning_day": student_learning_day(s, p["happened_at"]) if p.get("happened_at") else None, "decision": actor})
        else:
            require(d["status"] == "planned", "COURSE_STATE", "Course must be planned.")
            if d.get("learning_mode") == "textbook":
                require(bool(d["source_ids"]), "SOURCE_REQUIRED", "Register a textbook source before activation.")
            d["status"] = "ongoing"
        return [put("course", i, d)]

    if action == "activity.create":
        fields(p, "course_id", "activity_type", "title")
        c = _course(s, r, p["course_id"])
        require(p["activity_type"] in ("lesson", "exercise", "adhoc"), "ACTIVITY_TYPE", "Unknown activity type.")
        require(i.startswith(p["course_id"] + "/"), "ACTIVITY_NAMESPACE", "Activity identity must be namespaced by course.")
        d = {"course_id": p["course_id"], "activity_type": p["activity_type"], "title": p["title"], "status": "planned", "learning_mode": c.get("learning_mode")}
        require(c["status"] not in ("completed", "closed_incomplete"), "COURSE_TERMINAL", "Course is terminal.")
        return [_new(s, "activity", i, d)]

    if action in ("activity.start", "activity.route", "activity.reopen"):
        d = _activity(s, r, i)
        c = _course(s, r, d["course_id"])
        actor = require_student_decision(r, decision_verbs.get(action, ("route", "进入", "切换")))
        require(c["status"] == "ongoing" and not c.get("paused"), "COURSE_NOT_ACTIVE", "Activate or resume the course first.")
        if action != "activity.route":
            allowed = ("completed", "closed_incomplete") if action == "activity.reopen" else ("planned",)
            require(d["status"] in allowed, "ACTIVITY_STATE", "Invalid activity transition.")
            _capacity(s, d["course_id"], d["activity_type"], i)
            d["status"] = "ongoing"
            if action == "activity.reopen":
                fields(p, "reason")
                d["reopened_reason"] = p["reason"]
                d.pop("pending_close", None)
        else:
            require(d["status"] in ("ongoing", "pending_close"), "ACTIVITY_STATE", "Route only to an active activity.")
        c["current_activity_id"] = i
        return [put("activity", i, d), put("course", d["course_id"], c)]

    if action == "activity.save":
        activity = _activity(s, r, i)
        fields(p, "note_id", "body")
        cursor = get(s, "cursor", i, False)
        if cursor is not None:
            cursor = _read(s, r, "cursor", i)
        note = {"activity_id": i, "course_id": activity["course_id"], "body": p["body"],
                "pending_text": p.get("pending_text"), "saved_cursor": cursor,
                "provenance": actor, "advances_learning": False}
        if "exercise_steps" in p:
            from t2ag_next.domains.course.exercise_arrangements import check_steps
            check_steps(s, r, activity)
            note["exercise_steps"] = deepcopy(p["exercise_steps"])
        return [_new(s, "study_note", p["note_id"], note)]

    if action == "checkpoint.record":
        fields(p, "activity_id", "status", "position", "evidence")
        _activity(s, r, p["activity_id"])
        require(p["status"] in ("queued", "arrived", "pending", "confirmed", "archived"), "CHECKPOINT_STATE", "Unknown checkpoint state.")
        old = get(s, "checkpoint", i, False)
        if old:
            old = _read(s, r, "checkpoint", i)
            require(old["activity_id"] == p["activity_id"], "CHECKPOINT_IDENTITY", "Checkpoint cannot change activity.")
            transitions = {"queued": {"arrived", "archived"}, "arrived": {"pending", "archived"}, "pending": {"confirmed", "archived"}, "confirmed": {"archived"}, "archived": set()}
            require(p["status"] in transitions[old["status"]], "CHECKPOINT_STATE", "Invalid checkpoint transition.")
        else:
            require(p["status"] == "queued", "CHECKPOINT_STATE", "A new checkpoint starts queued; arrival and confirmation are distinct events.")
        if p["status"] == "confirmed":
            require_student(r)
        if old and old["status"] in ("pending", "confirmed") and p["status"] == "archived":
            fields(p, "successor_ids", "reason")
        record = {**deepcopy(p), "provenance": actor}
        if p["status"] == "confirmed" or old and (old.get("was_confirmed") or old["status"] == "confirmed"):
            record["was_confirmed"] = True
        return [put("checkpoint", i, record)]

    if action == "project.verification.plan":
        c = _course(s, r, i)
        require(c["course_type"] == "project", "COURSE_SEMANTICS", "Verification plans belong to Project courses.")
        fields(p, "milestone_id", "mode", "criteria", "external_truth", "independent_check", "failure_ladder")
        require(p["mode"] in PROJECT_STEPS, "VERIFICATION_MODE", "Use A, B or B-K.")
        require(all(_meaningful(p[name]) for name in ("external_truth", "independent_check", "failure_ladder")), "VERIFICATION_PLAN", "Retain truth source, independence measurement and failure return.")
        criteria = p["criteria"]
        require(isinstance(criteria, dict) and bool(criteria) and all(isinstance(k, str) and k and isinstance(v, dict) and _meaningful(v.get("criterion")) and type(v.get("core")) is bool for k, v in criteria.items()),
                "VERIFICATION_CRITERIA", "Freeze named decidable criteria and core/noncore classification before starting.")
        if p["mode"] == "B-K":
            require(p.get("truth_kind") in {"private_leaderboard", "fixed_seed_cv"}, "VERIFICATION_TRUTH", "Public leaderboard is process feedback, not B-K acceptance truth.")
        plans = c.setdefault("verification_plans", {})
        prior = plans.get(p["milestone_id"])
        require(not prior or prior["status"] == "planned", "VERIFICATION_PLAN_FROZEN", "Started or completed milestones cannot change their frozen mode or standards.")
        require(not any(m.get("course_id") == i and m.get("milestone_id", mid) == p["milestone_id"] for mid, m in _all(s, "milestone")), "VERIFICATION_RETROSPECTIVE", "Do not create an advance plan for an already recorded milestone.")
        if prior: fields(p, "reason")
        body = {k: deepcopy(p[k]) for k in ("milestone_id", "mode", "criteria", "external_truth", "independent_check", "failure_ladder")}
        if p.get("truth_kind"): body["truth_kind"] = p["truth_kind"]
        plans[p["milestone_id"]] = {"body": body, "plan_sha256": digest(body), "status": "planned", "provenance": actor,
                                    "revisions": [*prior.get("revisions", []), {"body": prior["body"], "reason": p["reason"]}] if prior else []}
        return [put("course", i, c)]

    if action == "project.verification.start":
        c = _course(s, r, i); fields(p, "milestone_id", "plan_sha256")
        require(c["course_type"] == "project", "COURSE_SEMANTICS", "Verification starts belong to Project courses.")
        configured = c.get("verification_plans", {}).get(p["milestone_id"])
        require(configured is not None and configured["status"] == "planned", "VERIFICATION_PLAN_REQUIRED", "Register the actual advance verification plan before starting.")
        require(configured["plan_sha256"] == p["plan_sha256"], "VERIFICATION_PLAN_CHANGED", "Start the exact recorded plan.")
        if episode_evidence.rules6():
            from t2ag_next.domains.groups.planning import validate_start
            waiver = validate_start(s, r, course_id=i, milestone_id=p["milestone_id"])
            if waiver:
                configured["start_waiver"] = waiver
        configured.update(status="in_progress", started_revision=s["revision"] + 1, started_by=actor)
        return [put("course", i, c)]

    if action == "project.verification.scope":
        c = _course(s, r, i); fields(p, "milestone_id", "plan_sha256", "waivers")
        configured = c.get("verification_plans", {}).get(p["milestone_id"])
        require(configured is not None and configured["status"] == "in_progress", "VERIFICATION_PLAN_REQUIRED", "Scope adjudication belongs to the started plan.")
        require(configured["plan_sha256"] == p["plan_sha256"], "VERIFICATION_PLAN_CHANGED", "Retain the original mode and core/noncore classification.")
        decision = require_student_decision(r, ("omit", "defer", "adjust", "裁减", "调整", "带注", "结转"))
        require(isinstance(p["waivers"], dict) and bool(p["waivers"]), "VERIFICATION_SCOPE", "Name the noncore criteria being omitted with their failed rechecks.")
        current = configured.setdefault("waivers", {})
        for criterion, waiver in p["waivers"].items():
            original = configured["body"]["criteria"].get(criterion)
            require(original is not None and original["core"] is False and criterion not in current, "VERIFICATION_CORE", "Only an explicitly noncore criterion may be waived; core criteria and ritual steps remain required.")
            fields(waiver, "reason", "failed_record_ids")
            require(_meaningful(waiver["reason"]), "VERIFICATION_SCOPE", "Retain the actual scope adjudication reason.")
            ids = waiver["failed_record_ids"]
            require(isinstance(ids, list) and len(ids) >= 2 and len(set(ids)) == len(ids), "VERIFICATION_RECHECK", "Retain both failed verification and failed recheck, not duplicate pointers.")
            refs = []
            for record_id in ids:
                failed = _read(s, r, "milestone", record_id)
                require(failed.get("course_id") == i and failed.get("milestone_id") == p["milestone_id"] and failed.get("plan_sha256") == p["plan_sha256"] and failed.get("result") == "fail" and failed.get("criterion_results", {}).get(criterion, {}).get("result") == "fail",
                        "VERIFICATION_RECHECK", "Use actual same-plan failed checks of this noncore criterion.")
                refs.append({"kind": "milestone", "id": record_id, "version": version(s, "milestone", record_id)})
            current[criterion] = {"reason": waiver["reason"], "failed_records": refs, "decision": decision}
        return [put("course", i, c)]

    if action == "milestone.record":
        require(not {"assessment", "vector", "episode_evidence", "criterion_frozen_before_answer", "episode_declarations"} & p.keys(),
                "EPISODE_REF_INVALID", "The runtime derives Project vectors from validated episode_facts and the actual verification plan.")
        fields(p, "course_id", "mode", "result", "verification")
        c = _course(s, r, p["course_id"])
        require(c["course_type"] == "project", "COURSE_SEMANTICS", "External milestone is a Project judgment.")
        require(p["mode"] in ("A", "B", "B-K"), "VERIFICATION_MODE", "Unknown verification mode.")
        require(p["result"] in ("pass", "fail", "environment_failure"), "VERIFICATION_RESULT", "Unknown result.")
        fields(p["verification"], "procedure", "artifact", "independent_check", "failure_ladder")
        _evidence(p)
        record = {**deepcopy(p), "provenance": actor}
        effects = []
        if p["result"] == "pass":
            fields(p, "milestone_id", "plan_sha256", "verified_at", "steps", "criterion_results")
            student_learning_day(s, p["verified_at"])
            configured = c.get("verification_plans", {}).get(p["milestone_id"])
            require(configured is not None and configured["status"] == "in_progress", "VERIFICATION_PLAN_REQUIRED", "A pass requires an already started advance plan, not reconstructed historical standards.")
            require(configured["plan_sha256"] == p["plan_sha256"] and configured["body"]["mode"] == p["mode"], "VERIFICATION_PLAN_CHANGED", "Verification must use the exact started mode and criteria.")
            record["steps"] = _project_results(s, r, p["steps"], PROJECT_STEPS[p["mode"]], p["course_id"])
            record["criterion_results"] = _project_results(s, r, p["criterion_results"], configured["body"]["criteria"], p["course_id"], configured.get("waivers", {}))
            if p["mode"] == "B-K":
                require(p.get("truth_kind") == configured["body"]["truth_kind"], "VERIFICATION_TRUTH", "The actual result must retain the planned private leaderboard or fixed-seed CV source.")
            record.update(verification_plan=deepcopy(configured["body"]), semantic_quality_machine_verified=False,
                          external_execution_performed=False, evidence_class="attributed_verification", scope_waivers=deepcopy(configured.get("waivers", {})))
            configured.update(status="completed", verification_record_id=i)
            effects.append(put("course", p["course_id"], c))
        if episode_evidence.rules6():
            record = episode_evidence.project_vector(s, i, record, c)
        return effects + [_new(s, "milestone", i, record)]

    if action == "praxis.record":
        fields(p, "course_id", "action_taken", "uncertainty", "governance_source")
        c = _course(s, r, p["course_id"])
        require(c["course_type"] == "praxis", "COURSE_SEMANTICS", "Real-world action belongs to a Praxis course.")
        _evidence(p)
        return [_new(s, "praxis", i, {**deepcopy(p), "provenance": actor})]

    if action == "praxis.feedback.record":
        d = _read(s, r, "praxis", i)
        require(_meaningful(p.get("feedback")), "PRAXIS_FEEDBACK", "Retain the actual nonempty feedback.")
        if p.get("occurred_at") is not None:
            student_learning_day(s, p["occurred_at"])
        if "feedback_history" not in d:
            d["feedback_history"] = ([{"feedback": deepcopy(d["feedback"]), "provenance": deepcopy(d.get("provenance"))}]
                                     if d.get("feedback") else [])
        d["feedback_history"].append({**{name: deepcopy(p[name]) for name in ("feedback", "occurred_at", "evidence") if name in p},
                                      "provenance": actor})
        d["feedback"] = p["feedback"]
        return [put("praxis", i, d)]

    if action == "completion.record":
        fields(p, "course_id", "judgment_kind", "evidence_ids")
        c = _course(s, r, p["course_id"])
        require_student(r)
        expected_kind = {"mastery": "comprehension", "project": "external_milestone", "praxis": "action_feedback"}[c["course_type"]]
        require(p["judgment_kind"] == expected_kind, "COURSE_SEMANTICS", "Completion judge cannot be substituted across course types.")
        require(bool(p["evidence_ids"]), "EVIDENCE_REQUIRED", "Completion needs evidence.")
        evidence_kind = {"mastery": "checkpoint", "project": "milestone", "praxis": "praxis"}[c["course_type"]]
        for evidence_id in p["evidence_ids"]:
            e = _read(s, r, evidence_kind, evidence_id)
            if evidence_kind == "checkpoint":
                require(e["status"] == "confirmed", "UNCONFIRMED_EVIDENCE", "Checkpoint must be confirmed.")
                a = _activity(s, r, e["activity_id"])
                require(a["course_id"] == p["course_id"], "CROSS_COURSE_EVIDENCE", "Completion evidence belongs to another course.")
            else:
                require(e["course_id"] == p["course_id"], "CROSS_COURSE_EVIDENCE", "Completion evidence belongs to another course.")
                if evidence_kind == "praxis":
                    require(_meaningful(e.get("feedback")), "PRAXIS_FEEDBACK_REQUIRED", "Append actual feedback with praxis.feedback.record before using this action as completion evidence.")
                if evidence_kind == "milestone":
                    require(e["result"] == "pass", "MILESTONE_NOT_PASSED", "Environment failure is not a pass.")
        return [_new(s, "completion", i, {**deepcopy(p), "provenance": actor})]

    if action == "activity.close.propose":
        d = _activity(s, r, i)
        fields(p, "body", "outcome", "presentation_ref", "reconciliation")
        require(d["status"] in ("ongoing", "pending_close"), "ACTIVITY_STATE", "Activity is not open.")
        require(p["outcome"] in ("completed", "closed_incomplete"), "CLOSE_OUTCOME", "Specify the actual outcome.")
        require(isinstance(p["body"], str) and p["body"].strip(), "EMPTY_REVIEW", "Present the full review.")
        for _ in _close_questions(s, i):
            require(p["outcome"] != "completed", "OPEN_QUESTIONS", "Resolve or explicitly close incomplete with open questions retained.")
        if d["activity_type"] == "exercise":
            require(p["reconciliation"].get("order") == "source_order", "EXERCISE_ORDER", "Exercise review must reconcile source order.")
        facts = _feedback_at_close(s, r, i, d)
        if facts:
            require(p.get("feedback_signature", facts["signature"]) == facts["signature"],
                    "CLOSE_FEEDBACK_CHANGED", "Rebuild the review using the current answers and judgments.")
        if p["outcome"] == "completed":
            def read(kind, identity):
                return _read(s, r, kind, identity)

            if facts:
                require(not facts["pending"] and not facts["unresolved"], "FEEDBACK_PENDING",
                        "Review each outstanding submission before completing this activity.")
                if 'goals' in facts:
                    require(facts['goals'] and all(row['reviewed'] and row['execution_status'] != 'paused'
                            and row['ending'] != 'ended_early' for row in facts['goals']),
                            'UNREVIEWED_PROBLEMS', 'Resolve all daily retest goals without treating a pause as completion.')
            if d["activity_type"] == "exercise":
                exercise = read("exercise", i)
                problem_ids, reviews = _exercise_close_basis(s, i, exercise, read)
                reviewed = {rating.get("problem_id") for _, review in reviews for rating in review.get("ratings", [])}
                if facts:
                    reviewed = {row["problem_id"] for row in facts["reviewed"]}
                if exercise.get('purpose') != 'retest':
                    require(bool(problem_ids) and set(problem_ids) <= reviewed, "UNREVIEWED_PROBLEMS", "Every source problem needs an actual review before completed.")
            else:
                blocks = _lesson_close_blocks(s, i, read)
                if blocks:
                    for bid, b in blocks:
                        require(b.get("activity_id") == i, "BLOCK_ACTIVITY_MISMATCH", "Adopted lesson blocks must belong to this activity.")
                        require(b.get("coverage") in RECONCILED_COVERAGE, "UNCOVERED_BLOCK", "Reconcile every teaching block before completed.")
                else:
                    fields(p["reconciliation"], "checkpoint_ids")
                    require(bool(p["reconciliation"]["checkpoint_ids"]), "COMPLETION_EVIDENCE", "A completed activity needs actual learning evidence.")
                    for checkpoint_id in p["reconciliation"]["checkpoint_ids"]:
                        checkpoint = _read(s, r, "checkpoint", checkpoint_id)
                        require(checkpoint["activity_id"] == i and checkpoint["status"] == "confirmed", "COMPLETION_EVIDENCE", "Completion references a confirmed checkpoint of this activity.")
        proposal = {"activity_id": i, "activity_type": d["activity_type"], "body": p["body"], "outcome": p["outcome"],
                    "presentation_ref": p["presentation_ref"], "reconciliation": p["reconciliation"]}
        if facts:
            proposal["feedback_signature"] = facts["signature"]
        from t2ag_next.domains.course.lesson_segments import route_view
        route = route_view(s, i) if d["activity_type"] == "lesson" else None
        if route:
            require(p.get("route_signature", digest(route)) == digest(route), "CLOSE_ROUTE_CHANGED", "Rebuild the closing review using the current lesson route.")
            proposal["route_signature"] = digest(route)
        d.update(status="pending_close", pending_close=proposal, pending_sha256=digest(proposal))
        return [put("activity", i, d)]

    if action in ("activity.close.confirm", "activity.close.withdraw"):
        d = _activity(s, r, i)
        require(d["status"] == "pending_close", "NO_PENDING_CLOSE", "There is no pending close.")
        require_student(r)
        _bound(p, d["pending_close"])
        proposal = d.pop("pending_close")
        d.pop("pending_sha256", None)
        signature = proposal.get("feedback_signature")
        if action.endswith("withdraw"):
            d["status"] = "ongoing"
            return [put("activity", i, d)]
        fields(p, "outcome")
        from t2ag_next.domains.course.lesson_segments import route_view
        route = route_view(s, i) if d["activity_type"] == "lesson" else None
        require(proposal.get("route_signature") is None or proposal["route_signature"] == digest(route), "CLOSE_ROUTE_CHANGED", "The lesson route or coverage changed after the closing review.")
        require(p["outcome"] == proposal["outcome"], "OUTCOME_MISMATCH", "Confirm the exact proposed result.")
        actor = _close_intent(r, proposal["outcome"])
        facts = _feedback_at_close(s, r, i, d)
        if facts:
            require(signature is None or signature == facts["signature"], "CLOSE_FEEDBACK_CHANGED",
                    "Answers or effective judgments changed. Present an updated review before closing.")
            if facts["pending"] or facts["unresolved"]:
                require(proposal["outcome"] == "closed_incomplete" and p.get("defer_feedback") == facts["signature"],
                        "FEEDBACK_PENDING", "A general close decision cannot waive feedback. Retain the specific deferral.")
                d["deferred_feedback"] = {"signature": facts["signature"], "decision": actor,
                                          "items": facts["pending"] + facts["unresolved"]}
        if proposal["outcome"] == "completed":
            # Re-evaluate completion constraints under the same writer lock: new
            # questions or blocks since presentation cannot bypass closing gates.
            plan(s, {**r, "action": "activity.close.propose", "payload": {"id": i, **proposal}})
        d["status"] = proposal["outcome"]
        d["last_close_id"] = r["request_id"]
        return [put("activity", i, d), _new(s, "close", r["request_id"], {"proposal": proposal, "decision": actor})]

    if action == "course.close.propose":
        d = _course(s, r, i)
        fields(p, "body", "outcome", "presentation_ref", "completion_ids")
        require(d["status"] == "ongoing", "COURSE_STATE", "Only an ongoing course can propose closure.")
        require(p["outcome"] in ("completed", "closed_incomplete"), "CLOSE_OUTCOME", "Specify the course outcome.")
        if p["outcome"] == "completed":
            require(bool(p["completion_ids"]), "COMPLETION_EVIDENCE", "Course completion needs type-specific completion nodes.")
            for cid in p["completion_ids"]:
                node = _read(s, r, "completion", cid)
                require(node["course_id"] == i, "CROSS_COURSE_EVIDENCE", "Completion node belongs to another course.")
            require(not any(a.get("course_id") == i and a.get("status") in ("ongoing", "pending_close") for _, a in _all(s, "activity")), "OPEN_ACTIVITIES", "Conclude ongoing activities before completing the course.")
        proposal = {"course_id": i, "body": p["body"], "outcome": p["outcome"], "presentation_ref": p["presentation_ref"], "completion_ids": p["completion_ids"]}
        d.update(pending_close=proposal, pending_sha256=digest(proposal))
        return [put("course", i, d)]

    if action in ("course.close.confirm", "course.close.withdraw"):
        d = _course(s, r, i)
        require_student(r)
        require(bool(d.get("pending_close")), "NO_PENDING_CLOSE", "There is no course close proposal.")
        _bound(p, d["pending_close"])
        proposal = d.pop("pending_close")
        d.pop("pending_sha256", None)
        if action.endswith("withdraw"):
            return [put("course", i, d)]
        fields(p, "outcome")
        require(p["outcome"] == proposal["outcome"], "OUTCOME_MISMATCH", "Confirm the exact course outcome.")
        actor = _close_intent(r, proposal["outcome"], course=True)
        if proposal["outcome"] == "completed":
            require(not any(a.get("course_id") == i and a.get("status") in ("ongoing", "pending_close") for _, a in _all(s, "activity")), "OPEN_ACTIVITIES", "An activity advanced after this proposal.")
        d["status"] = proposal["outcome"]
        return [put("course", i, d), _new(s, "course_close", r["request_id"], {"proposal": proposal, "decision": actor})]

    if action == "mood.record":
        # The learner's own words about their state, kept by date; used only to adjust pace and manner (COV-1 B2-06).
        fields(p, "text", "at")
        require_student(r, p["text"])
        d = _read(s, r, "student", i)
        d.setdefault("moods", []).append({"at": p["at"], "learning_day": student_learning_day(s, p["at"]), "text": p["text"]})
        return [put("student", i, d)]

    if action in ("knowledge.tag", "knowledge.untag", "knowledge.link", "knowledge.unlink"):
        # Knowledge notes (DEV13c-3) are their own objects; the records they point at are never rewritten.
        from t2ag_next.domains.course.knowledge import KINDS, NOTE_KIND, course_of
        fields(p, "course_id")
        _course(s, r, p["course_id"])

        def node(ref):
            require(isinstance(ref, dict) and ref.get("kind") in KINDS and isinstance(ref.get("id"), str) and ref["id"],
                    "KNOWLEDGE_TARGET", "Name a record by its kind and id.")
            data = _read(s, r, ref["kind"], ref["id"])
            owner = data.get("course_id") if ref["kind"] == "activity" else course_of(s, ref["kind"], data)
            external = ref["kind"] in {"dialogue", "reading"} or ref["kind"] == "thought" and data.get("scope") == "global"
            require(owner == p["course_id"] or external, "KNOWLEDGE_SCOPE", "Connect a record of this course or an explicit dialogue, reading or global thought source.")
            return {"kind": ref["kind"], "id": ref["id"]}
        discussion = episode_evidence.discussion_source(s, r, p)
        note = {"type": action.split(".")[1], "course_id": p["course_id"], "status": "active",
                "origin": p.get("origin", "teacher"), "provenance": actor}
        if discussion is not None:
            note["source_discussion_ref"] = discussion
        require(note["origin"] in ("teacher", "learner", "migration_tidy"), "KNOWLEDGE_ORIGIN", "Origin is teacher, learner or migration_tidy.")
        if note["type"] in ("tag", "untag"):
            fields(p, "target", "tags")
            require(isinstance(p["tags"], list) and p["tags"] and all(isinstance(x, str) and x.strip() for x in p["tags"]),
                    "KNOWLEDGE_TAGS", "Tags are a nonempty list of nonempty words.")
            note.update(target=node(p["target"]), tags=list(dict.fromkeys(x.strip() for x in p["tags"])))
        else:
            fields(p, "from", "to", "reason")
            require(isinstance(p["reason"], str) and p["reason"].strip(), "KNOWLEDGE_REASON", "Say why these two records are, or are not, related.")
            note.update({"from": node(p["from"]), "to": node(p["to"]), "reason": p["reason"].strip()})
            require(note["from"] != note["to"], "KNOWLEDGE_SELF", "A record is not linked to itself.")
        return [_new(s, NOTE_KIND, i, note)]

    if action == "knowledge.withdraw":
        from t2ag_next.domains.course.knowledge import NOTE_KIND
        fields(p, "reason")
        require(isinstance(p["reason"], str) and p["reason"].strip(), "KNOWLEDGE_REASON", "Say why the note is taken back.")
        note = _read(s, r, NOTE_KIND, i)
        require(note["status"] == "active", "KNOWLEDGE_WITHDRAWN", "This note is already withdrawn.")
        note.update(status="withdrawn", withdrawal={"reason": p["reason"], "actor": actor})
        return [put(NOTE_KIND, i, note)]

    if action == "close_review.preferences.set":
        # Course layer of the five close-review switches; learner > course > this closing (COV-1 B2-04).
        fields(p, "switches")
        require_student(r)
        c = _course(s, r, i)
        switches = p["switches"]
        require(isinstance(switches, dict) and switches and set(switches) <= CLOSE_REVIEW_SWITCHES
                and all(v in ("on", "off", "inherit") for v in switches.values()), "CLOSE_REVIEW_SWITCH",
                "Use the close-review switch names with on, off or inherit.")
        c["close_review"] = {**c.get("close_review", {}), **deepcopy(switches)}
        return [put("course", i, c)]

    if action == "time.record":
        from t2ag_next.domains.reading_progress import validate_time
        validate_time(s, r)
        fields(p, "quality")
        require(bool(p.get("activity_id") or p.get("course_id") or p.get("anchor")), "SCOPE_ANCHOR", "Time belongs to an activity, course or explicit anchor.")
        if p.get("activity_id"):
            activity = _activity(s, r, p["activity_id"])
            require(not p.get("course_id") or p["course_id"] == activity["course_id"], "SPAN_IDENTITY", "Time course must match its activity.")
        if p.get("course_id"):
            _course(s, r, p["course_id"])
        if "anchor" in p:
            episode_evidence.scope_anchor(p["anchor"])
        require(p["quality"] in ("exact", "estimated", "unknown"), "TIME_QUALITY", "Specify time quality.")
        if p["quality"] != "unknown":
            fields(p, "seconds", "started_at")
            require(isinstance(p["seconds"], (float, int)) and not isinstance(p["seconds"], bool) and p["seconds"] >= 0, "DURATION", "Duration must be nonnegative.")
            day = student_learning_day(s, p["started_at"])
        else:
            require(p.get("seconds") is None, "UNKNOWN_DURATION", "Unknown duration has no numeric seconds.")
            day = None
        if p.get("corrects"):
            old = _read(s, r, "timespan", p["corrects"])
            require(all(old.get(name) == p.get(name) for name in ("activity_id", "course_id", "anchor")), "SPAN_IDENTITY", "Correction must retain the original time attribution.")
            require(not any(span.get("corrects") == p["corrects"] for _, span in _all(s, "timespan")), "SPAN_ALREADY_CORRECTED", "Correct the latest replacement, not an already replaced historical span.")
        if p.get("session_id"):
            session = _read(s, r, "session", p["session_id"])
            require(session["activity_id"] == p.get("activity_id"), "SPAN_SESSION", "Session time must belong to this activity.")
        return [_new(s, "timespan", i, {**deepcopy(p), "learning_day": day, "provenance": actor})]

    if action in ("reading.progress.record", "reading.preferences.set"):
        from t2ag_next.domains.reading_progress import update_reading
        reading = _read(s, r, "reading", i)
        return [put("reading", i, update_reading(reading, r))]

    if action in ("reading.create", "engagement.create"):
        fields(p, "intent")
        if action == "reading.create":
            require(p.get("kind", "reading") == "reading", "READING_KIND", "Only reading is a current ActivityRecord kind.")
            used = [int(m.group(1)) for a, _ in _all(s, "reading") if (m := re.fullmatch(r"AR-?(\d+)", a))]
            number = max(used, default=0) + 1
            require(i in {f"AR{number:04d}", f"AR-{number:04d}"}, "READING_SEQUENCE", "ActivityRecord IDs are monotonic across legacy and current spellings.")
            from t2ag_next.domains.reading_sources import validate_resources
            from t2ag_next.domains.reading_notes import validate_materials
            resources = p.get("resources", [])
            validate_resources([], resources)
            reading = {"intent": p["intent"], "resources": resources, "status": "recording",
                       "kind": "reading", "provenance": actor}
            validate_materials(reading, resources)
            return [_new(s, "reading", i, reading)]
        fields(p, "governance", "governance_source")
        require(p["governance"] in ("external", "internal"), "ENGAGEMENT_GOVERNANCE", "Identify the actual governance owner.")
        linked = _linked_courses(s, r, p.get("linked_courses", []))
        return [_new(s, "engagement", i, {**deepcopy(p), "linked_courses": linked, "status": "ongoing", "provenance": actor})]

    if action == "engagement.courses.set":
        d = _read(s, r, "engagement", i)
        fields(p, "reason")
        require("linked_courses" in p, "LINKED_COURSES", "State the complete selected course list; an empty list removes the links.")
        decision = require_student_decision(r, ("link", "unlink", "associate", "remove", "关联", "取消", "移除", "调整"))
        linked = _linked_courses(s, r, p["linked_courses"])
        d.setdefault("course_link_history", []).append({"previous": deepcopy(d.get("linked_courses", [])),
            "linked_courses": linked, "reason": p["reason"], "decision": decision})
        d["linked_courses"] = linked
        return [put("engagement", i, d)]

    if action in ("reading.transition", "engagement.record"):
        kind = action.split(".")[0]
        d = _read(s, r, kind, i)
        if kind == "engagement":
            fields(p, "annotation")
            _evidence(p)
            d.setdefault("annotations", []).append({"text": p["annotation"], "evidence": p["evidence"], "provenance": actor})
        else:
            from t2ag_next.domains.reading_progress import validate_transition
            validate_transition(p)
            allowed = {"recording": {"paused", "archived", "upgraded"}, "paused": {"recording", "archived", "upgraded"}, "archived": set(), "upgraded": set()}
            require(p["status"] in allowed[d["status"]], "READING_STATE", "Invalid reading transition.")
            require_student(r)
            if p["status"] == "upgraded":
                fields(p, "course_id", "scope")
                _course(s, r, p["course_id"])
                d.update(course_id=p["course_id"], upgraded_to_course=p["course_id"], scope=p["scope"])
            d["status"] = p["status"]
        return [put(kind, i, d)]

    if action == "engagement.entry.record":
        fields(p, "engagement_id", "entry_kind", "body")
        engagement = _read(s, r, "engagement", p["engagement_id"])
        require(engagement["governance"] == "internal", "EXTERNAL_FACT_OWNERSHIP", "Externally governed facts can only be indexed or annotated here.")
        _evidence(p)
        return [_new(s, "engagement_entry", i, {**deepcopy(p), "provenance": actor})]

    if action == "group.propose":
        if episode_evidence.rules6():
            require(not {"start_prerequisites", "completed_keystone_ids"} & p.keys(), "KEYSTONE_COURSES", "Configure prerequisites with group.keystones.configure and record actual completion with group.keystone.complete.")
        fields(p, "members", "capacity", "calendar", "thresholds", "goal")
        require(isinstance(p["members"], list) and len(set(p["members"])) == len(p["members"]), "GROUP_MEMBERS", "Members must be a unique list.")
        require(isinstance(p["capacity"], int) and len(p["members"]) <= p["capacity"], "GROUP_CAPACITY", "Too many group members.")
        for member in p["members"]:
            _course(s, r, member)
        fields(p["calendar"], "frequency", "stagnation_days")
        fields(p["thresholds"], "close_condition")
        return [_new(s, "group", i, {**deepcopy(p), "status": "planned", "proposal_sha256": digest(p), "provenance": actor})]

    if action in ("group.activate", "group.close"):
        d = _read(s, r, "group", i)
        actor = require_student_decision(r, decision_verbs[action])
        if action == "group.activate" or not d.get("closure_conditions"):
            fields(p, "proposal_sha256")
            require(p["proposal_sha256"] == d["proposal_sha256"], "GROUP_PROPOSAL_CHANGED", "Confirm the current complete group proposal.")
        if action.endswith("activate"):
            require(d["status"] == "planned", "GROUP_STATE", "Group is not planned.")
            for member in d["members"]:
                c = _course(s, r, member)
                require(c["status"] == "ongoing" or c["status"] == "planned" and any(row.get("course_id") == member and row.get("requires_keystone_ids") for row in d.get("start_prerequisites", [])),
                        "GROUP_MEMBER_STATE", "Activate unrestricted courses first; declared prerequisite targets may remain planned.")
            d["status"] = "active"
        else:
            require(d["status"] == "active", "GROUP_STATE", "Only an active group can close.")
            _evidence(p)
            fields(p, "assessment_id")
            report = _read(s, r, "group_assessment", p["assessment_id"])
            require(report["group_id"] == i, "GROUP_THRESHOLD", "Assessment belongs to another group.")
            from t2ag_next.domains.groups.planning import validate_close
            validate_close(s, r, d, report)
            d.update(status="closed", close_evidence=p["evidence"], decision=actor,
                     closing_assessment_id=p["assessment_id"], closing_assessment_basis_sha256=report["basis_sha256"],
                     closing_parameter_snapshot=deepcopy(report.get("parameter_snapshot")))
            if d.get("requires_next_group_choice"):
                d["next_group_choice"] = deepcopy(p["next_group_choice"])
        return [put("group", i, d)]

    if action == "binding.create":
        fields(p, "intent")
        binding_type = p.get("binding_type", "elastic" if p.get("course_id") else "shared_ritual")
        require(binding_type in {"elastic", "shared_ritual"}, "BINDING_TYPE", "Distinguish elastic R from a shared ritual.")
        require(not p.get("legacy_frozen"), "BINDING_FROZEN", "Legacy frozen evidence cannot be copied into a new binding.")
        d = {**deepcopy(p), "binding_type": binding_type, "budget_weight": 0, "provenance": actor}
        require(p.get("budget_weight", 0) == 0, "BINDING_BUDGET", "Bindings never award group capacity or budget credit.")
        if binding_type == "elastic":
            _elastic(s, r, d)
            require(p.get("status", "idle") == "idle", "BINDING_STATE", "A new elastic R starts idle; activation is an explicit student decision.")
            d.update(course_ids=[p["course_id"]], status="idle", execution_mode="flexible")
        else:
            require(not p.get("course_id"), "BINDING_TYPE", "A shared ritual uses course_ids, not a disguised elastic owner.")
            fields(p, "course_ids")
            require(isinstance(p["course_ids"], list) and bool(p["course_ids"]) and len(set(p["course_ids"])) == len(p["course_ids"]), "BINDING_COURSE", "Shared rituals name distinct actual courses.")
            for course_id in p["course_ids"]: _course(s, r, course_id)
            d["status"] = "active"
            if "binding_type" not in p: d["compatibility"] = "legacy_shared_ritual_extension"
        return [_new(s, "binding", i, d)]

    if action == "binding.transition":
        d = binding_view(_read(s, r, "binding", i)); fields(p, "status", "reason")
        require(d["binding_type"] == "elastic", "BINDING_TYPE", "Elastic lifecycle does not relabel shared rituals as R.")
        _elastic(s, r, d)
        allowed = {"idle": {"active", "closed"}, "active": {"paused", "closed"}, "paused": {"active", "closed"}, "closed": set()}
        require(p["status"] in allowed.get(d.get("status"), set()), "BINDING_STATE", "Follow idle/active/paused/closed lifecycle; closed is historical.")
        decision = require_student_decision(r, ("activate", "resume", "pause", "close", "激活", "恢复", "暂停", "关闭"))
        d.setdefault("transitions", []).append({"from": d["status"], "to": p["status"], "reason": p["reason"], "decision": decision})
        d["status"] = p["status"]
        return [put("binding", i, d)]

    if action == "binding.retire":
        d = binding_view(_read(s, r, "binding", i))
        require_student(r)
        require(d["status"] == "active", "BINDING_STATE", "Binding is not active.")
        require(d["binding_type"] == "shared_ritual", "BINDING_TYPE", "Use binding.transition to close elastic R without replacing its lifecycle.")
        d["status"] = "retired"
        return [put("binding", i, d)]

    if action == "binding.record":
        d = binding_view(_read(s, r, "binding", i))
        if d["binding_type"] == "elastic": _elastic(s, r, d)
        require(d["status"] == "active", "BINDING_STATE", "Record execution only for an active binding.")
        fields(p, "observation", "evidence_refs")
        refs = []
        for ref in p["evidence_refs"]:
            require(ref.get("kind") in {"attempt", "review", "checkpoint", "completion", "praxis", "study_note", "milestone"},
                    "BINDING_EVIDENCE", "Binding evidence refers to actual course work, not another binding.")
            evidence = _read(s, r, ref["kind"], ref["id"])
            if ref["kind"] == "review":
                evidence = _read(s, r, "attempt", evidence["attempt_id"])
            course_id = evidence.get("course_id")
            if not course_id and evidence.get("activity_id"):
                course_id = _activity(s, r, evidence["activity_id"])["course_id"]
            require(course_id in d["course_ids"], "BINDING_EVIDENCE", "Evidence must belong to one of the linked courses.")
            refs.append({"kind": ref["kind"], "id": ref["id"], "version": version(s, ref["kind"], ref["id"])})
        d.setdefault("observations", []).append({"request_id": r["request_id"], "observation": p["observation"],
            "evidence_refs": refs, "provenance": actor, "mastery_or_budget_credit": False})
        return [put("binding", i, d)]

    if action == "group.review":
        fields(p, "group_id", "frequency_observation", "progress_observation", "judgment")
        _read(s, r, "group", p["group_id"])
        _evidence(p)
        return [_new(s, "group_review", i, {**deepcopy(p), "provenance": actor})]

    if action == "group.schedule.configure":
        d = _read(s, r, "group", i)
        fields(p, "calendar", "reason")
        allowed = {"cycle_anchor_learning_day", "cycle_length_learning_days", "cycle_count", "keystone_dwell_budget_cycles", "exam_keystones_per_quiz", "exam_keystones_per_bank_build", "exam_bank_build_cycles", "exam_quiz_cycles", "exam_final_cycle", "exam_inventory_min_papers", "exam_inventory_check_cycle"}
        proposed = p["calendar"]
        require(isinstance(proposed, dict) and bool(proposed) and set(proposed) <= allowed, "CALENDAR_FIELDS", "Use the agreed canonical calendar fields; missing values stay unknown.")
        basis = p.get("basis", "student_decision")
        if basis == "source_evidence":
            original = d.get("calendar", {}).get("legacy_fields", {})
            require(d.get("legacy") and original and p.get("source_calendar_sha256") == digest(original)
                    and all(name in original and value == original[name] for name, value in proposed.items()),
                    "CALENDAR_SOURCE_EVIDENCE", "A mechanical mapping must copy the frozen original calendar values exactly.")
        else:
            require(basis == "student_decision", "CALENDAR_BASIS", "Use a current decision or exact preserved calendar values.")
            require_student(r)
        for name, value in proposed.items():
            if value is None or value == "TBD":
                continue
            if name == "cycle_anchor_learning_day":
                require(isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) is not None, "CALENDAR_ANCHOR", "Use an explicit ISO learning date.")
                try:
                    datetime.strptime(value, "%Y-%m-%d")
                except ValueError as error:
                    raise DomainError("CALENDAR_ANCHOR", "Invalid calendar date.") from error
            elif name in ("exam_bank_build_cycles", "exam_quiz_cycles"):
                require(isinstance(value, list) and len(set(value)) == len(value) and all(type(x) is int and x > 0 for x in value), "EXAM_CYCLES", "Use explicitly agreed, distinct positive cycle numbers; an empty list means no such examinations.")
            else:
                require(type(value) is int and value > 0, "CALENDAR_PARAMETER", "An agreed count must be positive; TBD is allowed when not decided.")
        require(not any(x.get("group_id") == i and x.get("status") in ("open", "submitted", "flagged") for _, x in _all(s, "exam")), "OPEN_EXAM", "Settle the active examination before changing its calendar.")
        old = deepcopy(d.get("calendar", {}))
        if d.get("status") == "active":
            require(all(old.get(k) in (None, "TBD") or old[k] == v for k, v in proposed.items()), "GROUP_CALENDAR_FROZEN", "An active group's agreed time and scope anchors cannot silently move.")
        d.setdefault("calendar_history", []).append({"previous": old, "decision": actor, "reason": p["reason"],
                                                     "basis": basis, "source_calendar_sha256": p.get("source_calendar_sha256")})
        d["calendar"] = {**old, **deepcopy(proposed)}
        return [put("group", i, d)]

    if action == "group.keystones.configure":
        d = _read(s, r, "group", i)
        require_student(r)
        fields(p, "container_mode", "keystone_ids", "reason")
        require(p["container_mode"] in ("schedule", "progress"), "CONTAINER_MODE", "Choose schedule or progress semantics.")
        require(isinstance(p["keystone_ids"], list) and p["keystone_ids"] and len(set(p["keystone_ids"])) == len(p["keystone_ids"]), "KEYSTONE_IDS", "Use a nonempty unique milestone sequence.")
        old = d.get("keystone_ids", [])
        require(not d.get("container_mode") or d.get("container_mode") == p["container_mode"] or d.get("status") == "planned", "CONTAINER_MODE_FROZEN", "An active group retains its agreed time/scope container.")
        if old:
            require(set(old) <= set(p["keystone_ids"]), "KEYSTONE_SCOPE_SHRINK", "Do not silently shrink a frozen milestone sequence; record a separate reviewed plan change.")
        d.setdefault("keystone_change_log", [])
        if old:
            d["keystone_change_log"].append({"old": old, "new": p["keystone_ids"], "delta": len(p["keystone_ids"]) - len(old), "reason": p["reason"], "decision": actor})
            d["keystone_total_frozen"] = d.get("keystone_total_frozen", len(old)) + len(p["keystone_ids"]) - len(old)
        else:
            d["keystone_total_frozen"] = len(p["keystone_ids"])
            d["keystone_total_initial"] = len(p["keystone_ids"])
        d.update(container_mode=p["container_mode"], keystone_ids=p["keystone_ids"])
        if "keystone_courses" in p:
            mapping = p["keystone_courses"]
            require(isinstance(mapping, dict) and set(mapping) <= set(p["keystone_ids"]) and set(mapping.values()) <= set(d["members"]), "KEYSTONE_COURSES", "Milestone owners must be actual group members.")
            if episode_evidence.rules6():
                previous = d.get("keystone_courses", {})
                require(all(mapping.get(k, previous[k]) == previous[k] for k in d.get("completed_keystone_ids", []) if k in previous),
                        "KEYSTONE_BINDING_FROZEN", "A completed keystone retains its agreed course owner.")
                d["keystone_courses"] = {**previous, **deepcopy(mapping)}
            else:
                d["keystone_courses"] = deepcopy(mapping)
        if "keystone_bindings" in p:
            bindings = p["keystone_bindings"]
            require(isinstance(bindings, dict) and set(bindings) <= set(p["keystone_ids"]), "KEYSTONE_BINDINGS", "Bindings must name declared milestones.")
            for milestone_id, refs in bindings.items():
                require(isinstance(refs, list) and bool(refs), "KEYSTONE_BINDINGS", "An explicit mapping needs actual evidence identities.")
                for ref in refs:
                    require(isinstance(ref, dict) and set(ref) == {"kind", "id"} and ref["kind"] in {"checkpoint", "milestone", "praxis"}, "KEYSTONE_BINDINGS", "Map domain evidence, not arbitrary text labels.")
                    item = _read(s, r, ref["kind"], ref["id"])
                    cid = _activity(s, r, item["activity_id"])["course_id"] if ref["kind"] == "checkpoint" else item["course_id"]
                    require(cid in d["members"], "GROUP_EVIDENCE", "Mapped evidence must belong to a member course.")
            previous = d.get("keystone_bindings", {})
            require(all(bindings.get(k, v) == v for k, v in previous.items() if k in d.get("completed_keystone_ids", [])), "KEYSTONE_BINDING_FROZEN", "Completed milestone mappings cannot be rewritten.")
            d["keystone_bindings"] = {**previous, **deepcopy(bindings)}
        if episode_evidence.rules6():
            from t2ag_next.domains.groups.planning import configure_start_prerequisites
            d = configure_start_prerequisites(s, r, d, p)
        d.setdefault("completed_keystone_ids", [])
        return [put("group", i, d)]

    if action == "group.keystone.complete":
        d = _read(s, r, "group", i)
        fields(p, "keystone_id", "completion_id")
        require(p["keystone_id"] in d.get("keystone_ids", []) and p["keystone_id"] not in d.get("completed_keystone_ids", []), "KEYSTONE_SEQUENCE", "Complete an existing, unfinished group milestone.")
        completion = _read(s, r, "completion", p["completion_id"])
        require(completion["course_id"] in d["members"], "GROUP_EVIDENCE", "Milestone evidence must belong to a member course.")
        owner = d.get("keystone_courses", {}).get(p["keystone_id"])
        if episode_evidence.rules6():
            require(not owner or completion["course_id"] == owner, "GROUP_EVIDENCE", "Completion must belong to this keystone's agreed course owner.")
        evidence_kind = {"comprehension": "checkpoint", "external_milestone": "milestone", "action_feedback": "praxis"}.get(completion.get("judgment_kind"))
        require(evidence_kind is not None and bool(completion.get("evidence_ids")), "GROUP_EVIDENCE", "Completion needs its domain evidence.")
        named = set(completion["evidence_ids"])
        bindings = d.get("keystone_bindings", {}).get(p["keystone_id"])
        if bindings:
            require(all(ref["kind"] == evidence_kind and ref["id"] in named for ref in bindings), "KEYSTONE_EVIDENCE", "Completion does not cover the student-confirmed milestone mapping.")
        else:
            evidence = [_read(s, r, evidence_kind, eid) for eid in named]
            require(any(eid == p["keystone_id"] or e.get("position") == p["keystone_id"] or e.get("keystone_id") == p["keystone_id"] for eid, e in zip(named, evidence)), "KEYSTONE_EVIDENCE", "This completion has no evidence for the named milestone; an unrelated completion cannot advance it.")
        d["completed_keystone_ids"].append(p["keystone_id"])
        d.setdefault("keystone_evidence", {})[p["keystone_id"]] = p["completion_id"]
        return [put("group", i, d)]

    if action == "suggestion.propose":
        fields(p, "body", "owner", "scope")
        require(p["owner"] in ("student", "teacher"), "SUGGESTION_OWNER", "Identify the suggestion's author.")
        return [_new(s, "suggestion", i, {**deepcopy(p), "status": "proposed", "provenance": actor})]

    if action == "suggestion.decide":
        d = _read(s, r, "suggestion", i)
        require_student(r)
        fields(p, "status")
        require(d["status"] != "retired" and p["status"] in ("deferred", "adopted", "retired", "proposed"), "SUGGESTION_STATE", "Invalid suggestion transition.")
        if p["status"] == "adopted":
            fields(p, "implementation_kind", "implementation_id")
            if p["implementation_kind"] not in episode_evidence.GOVERNANCE_KINDS:
                _read(s, r, p["implementation_kind"], p["implementation_id"])
            d["implementation_ref"] = {"kind": p["implementation_kind"], "id": p["implementation_id"]}
        d.update(status=p["status"], decision=actor)
        return [put("suggestion", i, d)]

    if action in ("thought.record", "reflection.record", "pattern.record", "keystone.record"):
        kind = action.split(".")[0]
        fields(p, "body")
        if kind == "reflection":
            require("experience" not in p and "reviews" not in p, "REFLECTION_HISTORY",
                    "Append reviews through reflection.review or reflection.research after recording the reflection.")
        global_scope = p.get("scope") == "global"
        require(sum(bool(x) for x in (p.get("course_id"), p.get("reading_id"), p.get("dialogue_id"), global_scope)) == 1, "METHOD_SCOPE",
                "Use exactly one course, reading activity or explicit global scope.")
        require(not global_scope or kind in {"pattern", "reflection", "thought"}, "METHOD_SCOPE", "Keystone remains local; thoughts, patterns and reflections may be global.")
        if p.get("reading_id"):
            reading = _read(s, r, "reading", p["reading_id"])
            require(reading.get("status") in ("recording", "paused", "upgraded"), "READING_STATE",
                    "An archived reading activity cannot receive new learning content.")
        elif p.get("dialogue_id"):
            require(kind == "thought", "METHOD_SCOPE", "Dialogue-origin content is retained as a thought.")
            _read(s, r, "dialogue", p["dialogue_id"])
        elif not global_scope:
            _course(s, r, p["course_id"])
        _evidence(p)
        _contributions(s, r, p)
        if kind == "thought":
            from t2ag_next.domains.originals import capture
            p = capture(s, r)
            require_student(r, p["body"])
            # Tags and the activity link let recovery index thoughts and bring back the related ones (DEV13b-2).
            require(isinstance(p.get("tags", []), list) and all(isinstance(x, str) and x.strip() for x in p.get("tags", [])),
                    "THOUGHT_TAGS", "Tags are a list of nonempty words.")
            if p.get("activity_id"):
                require(_activity(s, r, p["activity_id"]).get("course_id") == p.get("course_id"), "THOUGHT_SCOPE", "The activity belongs to this course.")
        if kind == "pattern":
            fields(p, "counterevidence", "testable_prediction")
            require(p.get("status", "hypothesis") == "hypothesis", "PATTERN_CERTAINTY", "A newly proposed pattern remains a hypothesis.")
        if kind == "keystone":
            fields(p, "claim", "reasons", "dependencies", "review_status")
            require("private_persuasion" not in p, "PRIVATE_MATERIAL", "Private persuasion content is excluded.")
            if p.get("course_id"):
                require(len([1 for _, e in _all(s, "keystone") if e.get("course_id") == p["course_id"]]) < 3, "KEYSTONE_CAPACITY", "A course has at most three keystone nodes.")
        record = {**deepcopy(p), "provenance": actor}
        discussion = episode_evidence.discussion_source(s, r, p)
        if discussion is not None:
            record["source_discussion_ref"] = discussion
        if kind == "keystone":
            record["confirmation_status"] = "draft"
            record["chain_sha256"] = digest(p.get("steps", p["reasons"]))
        return [_new(s, kind, i, record)]

    if action == "keystone.confirm":
        node = _read(s, r, "keystone", i)
        actor = require_student_decision(r, ("confirm", "accept", "确认", "认可"))
        fields(p, "chain_sha256", "steps")
        chain = node.get("steps", node["reasons"])
        require(isinstance(chain, list) and chain, "KEYSTONE_CHAIN_PENDING", "Create a new keystone.record with numbered reasons or steps; preserve this prose record as its source.")
        require(p["chain_sha256"] == digest(chain), "KEYSTONE_CHAIN_CHANGED", "Confirm the current displayed reasoning chain.")
        confirmations = p["steps"]
        require(isinstance(confirmations, list) and len(confirmations) == len(chain)
                and {x.get("step") for x in confirmations} == set(range(1, len(chain) + 1))
                and all(isinstance(x.get("statement"), str) and x["statement"].strip() for x in confirmations),
                "KEYSTONE_STEP_CONFIRMATION", "Retain the student's actual confirmation for each numbered step.")
        node.update(confirmation_status="student_confirmed", chain_sha256=p["chain_sha256"],
                    step_confirmations=deepcopy(confirmations), confirmation=actor)
        return [put("keystone", i, node)]

    if action == "method.consume":
        episode_evidence.guard_fields(p, {'occurred', 'episode_refs'})
        require(set(p) <= {"id", "method_kind", "method_id", "effect", "activity_id", "reading_id", "course_id", "evidence", "source_refs", "next_probe", "occurred", "episode_refs", "anchor"},
                "METHOD_FIELDS", "Use only actual-use fields; lifecycle and calibration are separate actions.")
        fields(p, "method_kind", "method_id", "effect")
        require(p["method_kind"] in ("reflection", "pattern", "keystone"), "METHOD_KIND", "Unknown method source.")
        method = _read(s, r, p["method_kind"], p["method_id"])
        if p["method_kind"] == "keystone":
            require(method.get("confirmation_status") == "student_confirmed", "KEYSTONE_NOT_CONFIRMED", "A draft is not yet the student's confirmed reasoning path.")
        require(sum(bool(p.get(name)) for name in ("activity_id", "reading_id", "anchor")) == 1, "METHOD_SCOPE", "Actual use belongs to an activity, reading or open anchor.")
        scope = method_scope(method)
        require(scope["kind"] != "unresolved", "METHOD_SCOPE", "Resolve method scope before claiming use.")
        if p.get("activity_id"):
            activity = _activity(s, r, p["activity_id"])
            require(scope["kind"] == "global" or (scope["kind"] == "course" and scope["id"] == activity["course_id"]), "METHOD_SCOPE", "A local method cannot be consumed as another course's method; explicitly distill a global candidate first.")
        elif p.get("reading_id"):
            _read(s, r, "reading", p["reading_id"])
            require(scope["kind"] == "global" or (scope["kind"] == "reading" and scope["id"] == p["reading_id"]), "METHOD_SCOPE", "Use this reading's method or an explicitly global method.")
        else:
            episode_evidence.scope_anchor(p["anchor"])
            require(scope["kind"] == "global" or scope["kind"] == "course" and scope["id"] == p.get("course_id"),
                    "METHOD_SCOPE", "An anchored local method use keeps its explicit course attribution.")
        require(scope["kind"] != "global" or p["method_kind"] in {"pattern", "reflection"}, "METHOD_SCOPE", "Keystone cannot become global.")
        require(method_available(method), "METHOD_RETIRED", "Historical methods are not current practice.")
        from t2ag_next.domains.reflection_links import method_assessment
        assessment = method_assessment(s, p["method_kind"], p["method_id"])
        require(assessment["usable"], "METHOD_REVIEW_REQUIRED", "Recheck the method's changed evidence before recording new practice.")
        require(_meaningful(p["effect"]), "METHOD_EFFECT", "Record the actual effect of use, not discovery alone.")
        _evidence(p)
        # Original consumption only depended on the method and activity/reading.
        # Resolve its course from that activity; checked evidence adds its own
        # explicit course dependency without burdening legacy requests.
        context = _method_context(s, r, p, check_course="source_refs" in p)
        record = {**deepcopy(p), **context, "method_version": version(s, p["method_kind"], p["method_id"]),
                  "created_revision": s["revision"] + 1, "provenance": actor, "evidence_semantics_verified": False}
        if episode_evidence.rules5():
            if method.get('method_definition_version'):
                record['method_version'] = method['method_definition_version']
            record['occurred'] = episode_evidence._checked_occurrence(s, p.get('occurred'), context.get('course_id'))
            if 'episode_refs' in p:
                record['episode_refs'] = _method_episode_refs(s, p['episode_refs'], context)
        if "source_refs" in p:
            record["source_refs"] = _method_refs(s, r, p["source_refs"], context)
        if "next_probe" in p:
            require(isinstance(p["next_probe"], str) and bool(p["next_probe"].strip()), "METHOD_PROBE", "Describe an actual next probe.")
        return [_new(s, "method_use", i, record)]

    if action == "method.feedback.record":
        episode_evidence.guard_fields(p, {'episode_refs'})
        require(set(p) <= {"id", "method_use_id", "outcome", "observation", "source_refs", "next_probe", "episode_refs"},
                "METHOD_FIELDS", "Feedback binds one recorded use; it cannot overwrite lifecycle or provenance.")
        fields(p, "method_use_id", "outcome", "observation", "source_refs")
        use = _read(s, r, "method_use", p["method_use_id"])
        require(use.get("method_kind") in {"reflection", "pattern", "keystone"} and use.get("method_id"),
                "METHOD_USE_UNRESOLVED", "Record a new method.consume with the actual method identity, then attach feedback to that use; preserve this unresolved historical use.")
        _read(s, r, use["method_kind"], use["method_id"])
        context = _method_context(s, r, use)
        require(p["outcome"] in {"supported", "contradicted", "uncertain"}, "METHOD_FEEDBACK_OUTCOME", "Record supported, contradicted or uncertain.")
        require(isinstance(p["observation"], str) and bool(p["observation"].strip()), "METHOD_OBSERVATION", "Retain the actual later observation.")
        typed = episode_evidence.rules5() and 'episode_refs' in p
        refs = _method_refs(s, r, p["source_refs"], context, after_version=None if typed else version(s, "method_use", p["method_use_id"]))
        if "next_probe" in p:
            require(isinstance(p["next_probe"], str) and bool(p["next_probe"].strip()), "METHOD_PROBE", "Describe an actual next probe.")
        record = {**deepcopy(p), **context, "method_kind": use["method_kind"], "method_id": use["method_id"],
                  "method_version": use.get("method_version"), "source_refs": refs, "created_revision": s["revision"] + 1,
                  "provenance": actor, "evidence_semantics_verified": False}
        if typed:
            used = use.get('occurred') or {}
            require(used.get('quality') in {'observed', 'reported'} and bool(used.get('refs')),
                    'METHOD_EVIDENCE', 'Method feedback needs the actual occurrence of the linked use.')
            record['episode_refs'] = _method_episode_refs(s, p['episode_refs'], context, after=episode_evidence._instant(used.get('at')))
            require(not any(item in use.get('episode_refs', []) for item in record['episode_refs']),
                    'METHOD_EVIDENCE', 'The same original answer is not new evidence of method use.')
        return [_new(s, "method_feedback", i, record)]

    if action in ("registry.alias", "registry.retire"):
        fields(p, "kind", "target_id")
        require(p["kind"] not in episode_evidence.GOVERNANCE_KINDS, "RETIRED_KIND", "Governance records use governance actions; main registry aliases and retirement cannot mutate them.")
        d = _read(s, r, p["kind"], p["target_id"])
        if action.endswith("alias"):
            require(get(s, p["kind"], i, False) is None, "ALIAS_SHADOW", "Alias cannot shadow an actual identity.")
            return [_new(s, "alias", f"{p['kind']}/{i}", {"kind": p["kind"], "target_id": p["target_id"]})]
        fields(p, "reason", "successor_ids")
        from t2ag_next.domains.governance.contract import RETIRED_KINDS
        require(p["kind"] not in RETIRED_KINDS, "RETIRED_KIND",
                "This governance kind moved to development/governance/; its records stay as history and get no new marks.")
        for target in p["successor_ids"]:
            require(target != p["target_id"], "SELF_SUCCESSOR", "A successor must have a different identity.")
            _read(s, r, p["kind"], target)
        d.update(retired=True, retirement=deepcopy(p))
        return [put(p["kind"], p["target_id"], d)]

    if action == "handoff.create":
        fields(p, "lane", "scope", "body", "source_versions", "completion_condition")
        # Release work is development-side (REL-030 §3.3); old release handoffs stay readable.
        require(p["lane"] in ("teach", "maintain", "audit"), "LANE", "Unknown lane.")
        for object_key, v in p["source_versions"].items():
            if object_key.split("/", 1)[0] in episode_evidence.GOVERNANCE_KINDS:
                continue  # Historical governance pointers are annotations, never main-chain dependencies.
            entity = s["objects"].get(object_key)
            require(entity and entity["version"] == v, "HANDOFF_STALE", "Handoff source has changed.")
        return [_new(s, "handoff", i, {**deepcopy(p), "status": "active", "provenance": actor})]

    if action == "handoff.resolve":
        d = _read(s, r, "handoff", i)
        fields(p, "condition_evidence")
        d.update(status="resolved", condition_evidence=p["condition_evidence"])
        return [put("handoff", i, d)]

    if action == "skin.register":
        fields(p, "title", "art", "welcome")
        require(isinstance(p["art"], str) and isinstance(p["welcome"], str), "SKIN_TEXT", "Skin content is plain display text.")
        require(set(p) <= {"id", "title", "art", "welcome", "license", "private"}, "SKIN_INSTRUCTIONS", "Skin has no instruction or executable fields.")
        return [_new(s, "skin", i, deepcopy(p))]

    if action == "skin.select":
        _read(s, r, "skin", i)
        require_student(r)
        d = _read(s, r, "student", "current")
        d["skin_id"] = i
        return [put("student", "current", d)]

    if action in ("external.register", "external.consume"):
        from t2ag_next.domains.course.references import plan as reference_plan
        return reference_plan(s, r)

    raise DomainError("UNKNOWN_ACTION", f"Unknown support action: {action}")


def _method_episode_refs(state, episodes, context, *, after=None):
    require(isinstance(episodes, list) and bool(episodes), 'METHOD_EVIDENCE', 'Cite actual original answers.')
    seen = set()
    for episode in episodes:
        canonical = episode_evidence.episode_key(episode)
        basis = episode_evidence.answer_basis(state, episode)
        if isinstance(episode, dict) and "anchor_kind" in episode and basis is None:
            episode_evidence.scope_anchor(episode)
            require(after is None, 'METHOD_EVIDENCE', 'Follow-up proof needs an actual retained assessment, not an unresolved locator.')
            continue
        require(basis and context.get('course_id') and basis['course_id'] == context['course_id'] and canonical not in seen,
                'METHOD_EVIDENCE', 'Method evidence must be distinct and within the actual course scope.')
        seen.add(canonical)
        if after is not None:
            occurred = basis['occurred']
            when = episode_evidence._instant(occurred.get('at'))
            require(occurred.get('quality') in {'observed', 'reported'} and when is not None and when > after,
                    'METHOD_EVIDENCE', 'Use a later actual occurrence. Registration order alone does not establish later work.')
            current = episode_evidence.read_episode(state, episode)
            require((current['assessment'] or {}).get('effective'), 'METHOD_EVIDENCE', 'Use an actual current follow-up judgment.')
    return deepcopy(episodes)


ACTIONS = {
    "student.update", "teacher.register", "course.create", "course.definition.revise", "course.activate", "course.pause", "course.resume", "course.teacher",
    "activity.create", "activity.start", "activity.route", "activity.reopen", "activity.save", "checkpoint.record", "project.verification.plan", "project.verification.start", "project.verification.scope", "milestone.record", "praxis.record", "praxis.feedback.record", "completion.record",
    "activity.close.propose", "activity.close.confirm", "activity.close.withdraw", "time.record", "mood.record", "close_review.preferences.set",
    "knowledge.tag", "knowledge.untag", "knowledge.link", "knowledge.unlink", "knowledge.withdraw",
    "course.close.propose", "course.close.confirm", "course.close.withdraw",
    "reading.create", "reading.transition", "reading.progress.record", "reading.preferences.set",
    "engagement.create", "engagement.record", "group.propose", "group.activate", "group.close", "group.review",
    "engagement.entry.record", "engagement.courses.set",
    "binding.create", "binding.transition", "binding.retire", "binding.record", "suggestion.propose", "suggestion.decide", "thought.record", "reflection.record", "pattern.record", "keystone.record", "keystone.confirm", "method.consume", "method.feedback.record",
    "group.keystones.configure", "group.keystone.complete", "group.schedule.configure",
    "registry.alias", "registry.retire",
    "handoff.create", "handoff.resolve", "skin.register", "skin.select", "external.register", "external.consume",
}
