"""Narrow, evidence-bound recovery of imported carriers for future learning.

Historical answers, grades, help and permissions are never rewritten. Recovery
does not start an activity, present content or count a new success. A current
student decision may issue one normal ticket to present the exact saved body
again, after normal session preparation. Unrecognized semantics stay unresolved.
"""
from copy import deepcopy
from datetime import date
import re

from t2ag_next.core.model import fields, get, key, put, require, require_student_decision
from t2ag_next.core.digests import digest
from t2ag_next.domains.common import _read, _new


ACTIONS = {"migration.exercise.recover", "migration.mistake.recover", "migration.cursor.recover",
           "migration.cursor.map", "migration.cursor.restate", "migration.cursor.resume_comprehension",
           "migration.question.recover"}
EXERCISE_REASON = "historical_exercise_help_and_criterion_require_reconciliation"
MISTAKE_REASON = "knowledge_cycle_retest_dates_require_domain_reconciliation"
CURSOR_REASON = "narrative_cursor_requires_reconciliation_with_body_and_checkpoint_table"
QUESTION_REASON = "question_activity_reference_unresolved"


def _date(value):
    require(isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value), "RECOVERY_DATE", "Use an exact preserved ISO learning date.")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        require(False, "RECOVERY_DATE", "Invalid preserved learning date.")
    return parsed.isoformat()


def _begin(state, request, kind, identity, required_fields):
    p = request["payload"]
    fields(p, "id", "target_sha256", "evidence_refs")
    actor = request.get("actor", {})
    require(actor.get("role") in {"teacher", "student"}, "RECOVERY_ATTRIBUTION", "Keep the actual recovery interpreter's attribution.")
    fields(actor, "source", "text")
    target = _read(state, request, kind, identity)
    require(target.get("legacy") is not None and bool(target.get("uncertainties")), "RECOVERY_NOT_PENDING", "Only a preserved, unresolved imported object uses this recovery route.")
    require(p["target_sha256"] == digest(target), "RECOVERY_TARGET_CHANGED", "Re-read the complete current object before recovering it.")
    refs = p["evidence_refs"]
    require(isinstance(refs, list) and len(refs) == len(required_fields), "RECOVERY_EVIDENCE", "Bind all required preserved fields once.")
    require({r.get("field") for r in refs if isinstance(r, dict)} == set(required_fields), "RECOVERY_EVIDENCE", "Do not substitute another field for the required original evidence.")
    for ref in refs:
        require(isinstance(ref, dict) and set(ref) == {"kind", "id", "field", "value_sha256"}, "RECOVERY_EVIDENCE", "Use exact kind/id/field/value_sha256 evidence references.")
        require(ref["kind"] == kind and ref["id"] == identity and ref["field"] in target and ref["value_sha256"] == digest(target[ref["field"]]), "RECOVERY_EVIDENCE_CHANGED", "Recovery binds the target's own preserved source fields.")
    require(get(state, "migration_recovery", p["id"], False) is None, "IDENTITY_EXISTS", "Use a distinct recovery receipt identity.")
    return target, {"target_kind": kind, "target_id": identity, "before_sha256": digest(target), "evidence_refs": deepcopy(refs), "actor": deepcopy(actor), "historical_regrading": False, "future_permission": "none"}


def _finish(state, p, kind, identity, target, receipt, resolved):
    require(set(resolved) <= set(target["uncertainties"]), "RECOVERY_REASON", "Resolve only the known supported ambiguity.")
    target["uncertainties"] = [r for r in target["uncertainties"] if r not in resolved]
    target["migration_requires_reconciliation"] = bool(target["uncertainties"])
    target["migration_state"] = "needs_resolution" if target["uncertainties"] else "recovered_for_future_use"
    target.setdefault("recovery_ids", []).append(p["id"])
    receipt.update(resolved=list(resolved), remaining=deepcopy(target["uncertainties"]), after_sha256=digest(target))
    return [put(kind, identity, target), _new(state, "migration_recovery", p["id"], receipt)]


def _exercise(state, request, p):
    fields(p, "exercise_id")
    identity = p["exercise_id"]
    target, receipt = _begin(state, request, "exercise", identity, ("legacy_fields", "original_body", "problems"))
    require(EXERCISE_REASON in target["uncertainties"], "RECOVERY_REASON", "This action handles unmapped historical help and criterion only.")
    activity = _read(state, request, "activity", target["activity_id"])
    require(activity["course_id"] == target["course_id"], "RECOVERY_COURSE", "The carrier still belongs to its original activity and course.")
    problems = target.get("problems")
    require(isinstance(problems, dict) and bool(problems), "RECOVERY_PROBLEMS", "Recover actual preserved questions, not an empty carrier.")
    source_order, supplemental, sequence = target.get("source_order", []), target.get("supplemental_ids", []), target.get("teaching_sequence", [])
    require(all(isinstance(v,list) and all(isinstance(i,str) for i in v) for v in (source_order,supplemental,sequence)), "RECOVERY_ORDER", "Preserved order must contain explicit question identities.")
    require(len(source_order) == len(set(source_order)) and len(sequence) == len(set(sequence)) and set(source_order).isdisjoint(supplemental) and set(source_order) | set(supplemental) == set(problems) == set(sequence), "RECOVERY_ORDER", "Original and teaching order must completely identify the preserved questions.")
    require(not target.get("criterion_id"), "RECOVERY_CRITERION", "Do not replace an already installed new-system criterion.")
    require(not target.get("assistance"), "RECOVERY_HELP_CHANGED", "Do not overwrite a mapped or newly recorded help history.")
    for pid, problem in problems.items():
        require(isinstance(problem.get("text"), str) and bool(problem["text"].strip()), "RECOVERY_PROBLEMS", "The full preserved question must remain readable.")
    for kind, ids in (("attempt", target.get("attempt_ids", [])), ("review", target.get("review_ids", []))):
        for ident in ids:
            old = _read(state, request, kind, ident)
            require(old.get("history_only") is True, "RECOVERY_NEW_WORK", "A carrier with new-system judgments cannot be reset as a legacy import.")
    target["assistance"] = [{"problem_id": pid, "level": "legacy_unknown", "evidence_class": "legacy_uncertain", "polluted": False,
        "content": "Historical help was not mapped; this question cannot certify new independent mastery.", "evidence_refs": deepcopy(receipt["evidence_refs"])} for pid in problems]
    target.update(assistance_status="historical_help_unknown_explicitly_carried", future_criterion_required=True)
    receipt.update(consumer="criterion.create then new attempt.submit/review.record; activity lifecycle remains unchanged", historical_question_ids=list(problems), old_activity_status=activity["status"])
    return _finish(state, p, "exercise", identity, target, receipt, [EXERCISE_REASON])


def _mistake(state, request, p):
    fields(p, "mistake_id")
    from t2ag_next.domains.course import learning
    require(getattr(learning, "LEGACY_CYCLE_BASELINE_VERSION", None) == 1, "RECOVERY_CONSUMER_PENDING", "The learning consumer must support preserved cycle counters and learning-date gates before this ambiguity can be cleared.")
    identity = p["mistake_id"]
    target, receipt = _begin(state, request, "mistake", identity, ("legacy_fields", "legacy_retest_rows", "original_body"))
    require(MISTAKE_REASON in target["uncertainties"], "RECOVERY_REASON", "This action maps preserved cycle counters and dates only.")
    require(not target.get("retests") and not target.get("pending_settlement") and not target.get("legacy_cycle_baseline"), "RECOVERY_NEW_WORK", "Do not reset a knowledge point after new-system retesting begins.")
    f = target["legacy_fields"]
    require(isinstance(f,dict), "RECOVERY_FIELDS", "Keep recognized preserved key/value fields.")
    if not target.get("activity_id"):
        # Older entries may retain only an Exercise unit/subproblem locator.
        # A unique actual historical answer can bind that locator to its carrier.
        source = re.fullmatch(r"Exercise\s+([A-Za-z0-9_-]+)\s*/\s*(Q\d+(?:\(\d+\))?)", f.get("来源", ""))
        require(source is not None, "RECOVERY_ORIGIN_UNKNOWN", "The missing original activity needs an exact supported Exercise locator.")
        locator = source[1] + "-" + source[2]
        locator_pattern = re.compile(r"(?<![A-Za-z0-9_-])" + re.escape(locator) + r"(?![A-Za-z0-9_-]|\s*[（(]|\.\d)")
        matches = [e for e in state["objects"].values() if e["kind"] == "attempt" and e["data"].get("history_only") is True
            and locator_pattern.search(e["data"].get("original_body", "")) and e["data"].get("activity_id")]
        candidates = []
        for e in matches:
            a = _read(state, request, "activity", e["data"]["activity_id"])
            if a["course_id"] == target["course_id"]: candidates.append(e)
        require(len(candidates) == 1, "RECOVERY_ORIGIN_AMBIGUOUS", "The original locator must identify one historical answer in this course; never select by recency.")
        fields(p, "origin_evidence")
        ref = p["origin_evidence"]; candidate = candidates[0]
        old = _read(state, request, "attempt", candidate["id"])
        require(ref == {"kind":"attempt", "id":candidate["id"], "field":"original_body", "value_sha256":digest(old["original_body"]), "locator":locator}, "RECOVERY_ORIGIN_EVIDENCE", "Bind the exact unique preserved answer locator without regrading that answer.")
        target["activity_id"] = old["activity_id"]
        receipt["origin_evidence"] = deepcopy(ref)
    activity = _read(state, request, "activity", target["activity_id"])
    require(activity["course_id"] == target["course_id"], "RECOVERY_COURSE", "The original knowledge-point course must agree.")
    fields(f, "当前周期", "当前周期摘要", "状态", "陈年连续正确", "下次允许复测", "首次日期")
    require(all(isinstance(f[name],str) for name in ("当前周期摘要","状态","陈年连续正确","下次允许复测","首次日期")), "RECOVERY_FIELDS", "Unrecognized legacy field types remain unresolved.")
    require(f["状态"] == target["status"] and target["status"] in {"active", "aged", "maintenance"}, "RECOVERY_STATUS", "Keep the actual recorded state; recovery does not promote or reopen it.")
    require(re.fullmatch(r"[1-9]\d*", str(f["当前周期"])) is not None and str(f["当前周期"]) == str(target["cycle"]), "RECOVERY_CYCLE", "Preserved cycle identities conflict.")
    m = re.fullmatch(r"尝试\s*(\d+)/6\s*[｜|]\s*独立正确\s*(\d+)/3\s*[｜|]\s*失败\s*(\d+)\s*[｜|]\s*错后连续正确\s*(\d+)/2", f["当前周期摘要"].strip())
    require(m is not None, "RECOVERY_CYCLE_SUMMARY", "The exact historical counter form is not recognized; retain the uncertainty.")
    attempts, successes, failures, streak = map(int, m.groups())
    require(0 <= successes + failures <= attempts <= 6 and 0 <= streak <= successes, "RECOVERY_CYCLE_CONFLICT", "Historical counters are internally inconsistent.")
    aged = re.fullmatch(r"(\d+)/2", f["陈年连续正确"].strip())
    require(aged is not None and int(aged[1]) <= 2, "RECOVERY_AGED_COUNT", "Keep the explicit aged-review streak.")
    rows = target["legacy_retest_rows"]
    require(isinstance(rows, list), "RECOVERY_RETEST_ROWS", "Preserve actual historical rows.")
    current = []
    for row in rows:
        fields(row, "周期", "日期", "结果", "探针/变式", "提示", "判定依据")
        _date(row["日期"])
        require(row["结果"] in {"✓", "✔", "✗", "×", "△"}, "RECOVERY_RESULT", "An unrecognized legacy result remains unresolved.")
        if str(row["周期"]) == str(f["当前周期"]): current.append(row)
    require(len(current) == attempts, "RECOVERY_CYCLE_CONFLICT", "Counter and preserved current-cycle row count must agree.")
    require(sum(r["结果"] in {"✓", "✔"} for r in current) >= successes and sum(r["结果"] in {"✗", "×"} for r in current) <= failures, "RECOVERY_CYCLE_CONFLICT", "Do not manufacture successes or erase explicit failures from old rows.")
    first = _date(f["首次日期"])
    last = max([first] + [r["日期"] for r in rows])
    due = f["下次允许复测"].strip()
    absolute = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:（[^\n]*）|\([^\n]*\))?", due)
    if absolute:
        target["recovery_not_before"] = _date(absolute[1])
        require(target["recovery_not_before"] >= last, "RECOVERY_DATE_CONFLICT", "The next allowed date precedes preserved history.")
    else:
        relative = re.fullmatch(r"累计\s*(\d+)\s*个后续学习日后", due)
        require(relative is not None and int(relative[1]) > 0, "RECOVERY_DUE_UNKNOWN", "Unknown timing remains blocked; do not substitute elapsed days for learning dates.")
        target.update(recovery_learning_date_anchor=last, recovery_min_subsequent_learning_dates=int(relative[1]))
    baseline = {"attempts": attempts, "successes": successes, "failures": failures, "independent_streak": streak,
        "aged_success_streak": int(aged[1]), "cycle": int(f["当前周期"]), "status": target["status"], "last_learning_date": last,
        "cycle_start": 0, "evidence_refs": deepcopy(receipt["evidence_refs"]), "interpretation": "preserved_declared_counters_not_regraded_answers"}
    target.update(legacy_cycle_baseline=baseline, legacy_cycle_baseline_active=True, cycle=int(f["当前周期"]), cycle_start=0, cycle_attempts=attempts, cycle_successes=successes,
        failed_retests=failures, independent_streak=streak, aged_success_streak=int(aged[1]), recurrences=[])
    receipt.update(consumer="learning retest scheduling and new formal results; old rows remain historical only", baseline=deepcopy(baseline))
    return _finish(state, p, "mistake", identity, target, receipt, [MISTAKE_REASON])


def _cursor(state, request, p):
    fields(p, "activity_id", "block_id", "body_sha256", "body_evidence", "session_id", "ticket_id")
    identity = p["activity_id"]
    target, receipt = _begin(state, request, "cursor", identity, ("legacy_activity_position", "legacy_current_section", "legacy_body_next_action"))
    require(CURSOR_REASON in target["uncertainties"], "RECOVERY_REASON", "This action binds the exact preserved pending body, not a new future curriculum choice.")
    activity = _read(state, request, "activity", identity)
    require(activity["status"] == "ongoing", "RECOVERY_ACTIVITY", "Pending close and terminal activities use their own closing review.")
    block = _read(state, request, "block", p["block_id"])
    require(block["activity_id"] == identity and block["status"] == "planned" and not block.get("responses") and not block.get("judgments"), "RECOVERY_BLOCK", "Use a fresh normally prepared block of this activity; never rewrite an already answered block.")
    from t2ag_next.domains.course.learning import digest as text_digest
    require(p["body_sha256"] == block["body_sha256"] == text_digest(block["body"]), "RECOVERY_BODY_CHANGED", "Bind the complete actual body to be presented again.")
    ref = p["body_evidence"]
    require(isinstance(ref, dict) and set(ref) == {"kind", "id", "field", "value_sha256", "excerpt"}, "RECOVERY_BODY_EVIDENCE", "Bind the pending body to preserved full activity text.")
    require(ref["kind"] == "activity" and ref["id"] == identity and ref["field"] in {"original_body", "pending_body"}, "RECOVERY_BODY_EVIDENCE", "Use this activity's preserved body, not a teacher title or unrelated source.")
    original = activity.get(ref["field"])
    require(isinstance(original, str) and ref["value_sha256"] == digest(original) and ref["excerpt"] == block["body"] and block["body"] in original, "RECOVERY_BODY_EVIDENCE", "The complete repeated block must actually occur in preserved text.")
    student = require_student_decision(request, ("恢复", "呈现", "重讲", "继续", "restore", "present", "explain", "repeat", "continue"), error_code="RECOVERY_STUDENT_SCOPE")
    target.update(block_id=p["block_id"], waiting_for="authorization", next_action="represent_recovered_body", pending_body=block["body"],
        body_sha256=block["body_sha256"], historical_permissions_active=False, current_session_scan=None, requires_current_session_revalidation=True)
    receipt.update(consumer="block.present consumes the new current-session ticket without asking the same decision twice", body_evidence=deepcopy(ref), student=student, position_preserved=target.get("position"),
        future_permission={"ticket_id":p["ticket_id"], "session_id":p["session_id"], "block_id":p["block_id"], "body_sha256":p["body_sha256"], "scope":"present_this_saved_body_again_only"})
    effects = _finish(state, p, "cursor", identity, target, receipt, [CURSOR_REASON])
    working = deepcopy(state)
    for effect in effects:
        name = key(effect["kind"],effect["id"]); old = working["objects"].get(name)
        working["objects"][name] = {"kind":effect["kind"],"id":effect["id"],"version":old["version"] if old else state["revision"],"data":deepcopy(effect["data"])}
    from t2ag_next.domains.course import learning
    ticket_request = {**request, "action":"ticket.issue", "actor":student, "payload":{name:p[name] for name in ("session_id","ticket_id","block_id","body_sha256")}}
    # The same attributed words and existing gate implementation apply to both
    # operations. Any source/readiness/previous-gate failure commits neither.
    return effects + learning.plan(working,ticket_request)


def _cursor_map(state, request, p):
    """Map a literal saved stop with a plain resume route; grant no permission.

    Elaborated next-step narratives, such as the conflicting AIF record, do not
    use this route. The interpreter remains responsible for the source meaning;
    hashes bind evidence and do not authenticate a semantic judgment.
    """
    fields(p, "activity_id")
    identity = p["activity_id"]
    target, receipt = _begin(state, request, "cursor", identity,
        ("legacy_activity_position", "legacy_current_section", "legacy_body_next_action"))
    require(CURSOR_REASON in target["uncertainties"], "RECOVERY_REASON", "Map the known narrative cursor ambiguity only.")
    activity = _read(state, request, "activity", identity)
    course = _read(state, request, "course", activity["course_id"])
    require(course.get("current_activity_id") == identity and activity["status"] == "ongoing", "RECOVERY_ROUTE", "Keep the actual current, unfinished activity.")
    route = re.fullmatch(r"resume\s+(lesson|exercise):([A-Za-z0-9_-]+)(?:；以结构化 next_action_\* 字段为准。)?",
                        target["legacy_body_next_action"].strip())
    next_action = target.get("next_action", {})
    require(route is not None and isinstance(next_action, dict) and next_action.get("kind") == "resume"
            and next_action.get("activity_type") == route[1] and next_action.get("activity_id") == route[2]
            and identity == activity["course_id"] + "/" + route[2], "RECOVERY_ROUTE_CONFLICT",
            "Only a plain matching resume route can be mapped; conflicting or elaborated next steps remain unresolved.")
    current = target["legacy_current_section"]
    stops = re.findall(r"^-\s*\*\*精确停顿点\*\*[：:]\s*(.+)$", current, re.M)
    require(len(stops) <= 1, "RECOVERY_POSITION", "Preserved stopping point must be unique.")
    position = stops[0] if stops else target["legacy_activity_position"]
    live_block = get(state, "block", target["block_id"], False) if target.get("block_id") else None
    require(isinstance(position, str) and bool(position.strip()) and not target.get("pending_body")
            and live_block is None, "RECOVERY_POSITION", "Keep the imported checkpoint anchor, but do not replace a prepared or pending teaching body.")
    target.update(position=position, waiting_for="resume", historical_permissions_active=False,
                  current_session_scan=None, requires_current_session_revalidation=True)
    receipt.update(consumer="context recovery; normal session preparation and actual learning decisions still apply",
                   position_field="legacy_current_section" if stops else "legacy_activity_position",
                   course_status_preserved=course["status"], activity_status_preserved=activity["status"],
                   evidence_interpretation="literal_saved_stop_and_matching_plain_resume_route")
    return _finish(state, p, "cursor", identity, target, receipt, [CURSOR_REASON])


def _cursor_restate(state, request, p):
    """Join a mapped historical position to a new explanation, never an old event.

    The old body may be absent. The interpreter explains how the newly prepared
    block resumes that position; the receipt binds this attribution, not its
    semantic truth. All ordinary current-session source and permission checks
    still run, with the same actual student decision issuing the one ticket.
    """
    fields(p, "id", "activity_id", "target_sha256", "block_id", "body_sha256", "session_id", "ticket_id", "reason")
    from t2ag_next.domains.course import learning
    identity = p["activity_id"]
    target = _read(state, request, "cursor", identity)
    require(target.get("legacy") and not target.get("uncertainties")
            and not target.get("migration_requires_reconciliation"), "RECOVERY_POSITION_UNRESOLVED",
            "Map the saved position and resolve its conflicts before preparing a new restatement.")
    require(target.get("requires_current_session_revalidation") is True
            and isinstance(target.get("position"), str) and bool(target["position"].strip()),
            "RECOVERY_POSITION", "Use a preserved position that still requires current-session preparation.")
    require(p["target_sha256"] == digest(target), "RECOVERY_TARGET_CHANGED", "Bind the complete current saved cursor.")
    previous = target.get("block_id")
    require(not previous or get(state, "block", previous, False) is None, "RECOVERY_LIVE_BLOCK",
            "An existing teaching block keeps its actual unanswered gates; do not replace it through migration.")
    require(not target.get("pending_body"), "RECOVERY_BODY_EXISTS", "An exact saved body uses its own recovery route.")
    activity = _read(state, request, "activity", identity)
    course = _read(state, request, "course", activity["course_id"])
    require(course.get("current_activity_id") == identity and activity.get("status") == "ongoing",
            "RECOVERY_ROUTE", "Restate only the current unfinished activity.")
    block = _read(state, request, "block", p["block_id"])
    require(block.get("activity_id") == identity and block.get("status") == "planned"
            and not block.get("responses") and not block.get("judgments")
            and block.get("coverage") == "uncovered", "RECOVERY_BLOCK", "Use a fresh, uncovered normally prepared block.")
    require(p["body_sha256"] == block["body_sha256"] == learning.digest(block["body"]),
            "RECOVERY_BODY_CHANGED", "Bind the complete new explanation.")
    learning._text(p["reason"], "restatement reason")
    student = require_student_decision(request, ("恢复", "重讲", "继续", "resume", "restate", "continue"), error_code="RECOVERY_STUDENT_SCOPE")
    receipt = {"target_kind": "cursor", "target_id": identity, "before_sha256": digest(target),
        "preserved_cursor": deepcopy(target), "interpretation": "new_restatement_at_saved_position",
        "reason": p["reason"], "student": student, "historical_regrading": False,
        "historical_body_recreated": False, "block_id": p["block_id"], "body_sha256": p["body_sha256"],
        "future_permission": {"session_id": p["session_id"], "ticket_id": p["ticket_id"], "scope": "present_this_new_restatement_only"}}
    block["restatement"] = {"recovery_id": p["id"], "saved_position": target["position"],
        "historical_block_id": previous, "body_origin": "new_restatement", "reason": p["reason"]}
    target.update(block_id=p["block_id"], waiting_for="authorization", next_action="present_new_restatement",
        historical_permissions_active=False, current_session_scan=None, requires_current_session_revalidation=True)
    target.setdefault("recovery_ids", []).append(p["id"])
    receipt["after_sha256"] = digest(target)
    effects = [put("cursor", identity, target), put("block", p["block_id"], block),
               _new(state, "migration_recovery", p["id"], receipt)]
    working = deepcopy(state)
    for effect in effects:
        name = key(effect["kind"], effect["id"]); old = working["objects"].get(name)
        working["objects"][name] = {"kind": effect["kind"], "id": effect["id"],
            "version": old["version"] if old else state["revision"], "data": deepcopy(effect["data"])}
    ticket_request = {**request, "action": "ticket.issue", "actor": student,
        "payload": {name: p[name] for name in ("session_id", "ticket_id", "block_id", "body_sha256")}}
    return effects + learning.plan(working, ticket_request)


def _cursor_resume_comprehension(state, request, p):
    """Restore an evidenced old presentation, without replaying a permission.

    This handles the imported canon's explicit pending-comprehension stop. It
    neither emits the body again nor imports a checkpoint ownership claim. The
    ordinary assessment action must retain the actual answer and its source;
    a rubric frozen now is not claimed to predate that historical presentation.
    """
    fields(p, "id", "activity_id", "session_id", "block_id", "criterion_id",
           "target_sha256", "evidence_refs", "body_sha256", "body_evidence",
           "teaching_event_id", "question_evidence")
    from t2ag_next.domains.course import learning
    teacher = learning._teacher(request)
    identity = p["activity_id"]
    target = _read(state, request, "cursor", identity)
    require(target.get("legacy") and target.get("uncertainties") == []
            and not target.get("migration_requires_reconciliation")
            and target.get("waiting_for") == "resume"
            and target.get("requires_current_session_revalidation") is True,
            "RECOVERY_RESUME_STATE", "Only an unambiguous imported resume stop uses this action.")
    require(p["target_sha256"] == digest(target), "RECOVERY_TARGET_CHANGED", "Bind the complete saved cursor.")
    names = {"legacy_activity_position", "legacy_current_section", "legacy_body_next_action"}
    refs = p["evidence_refs"]
    require(isinstance(refs, list) and len(refs) == len(names)
            and all(isinstance(r, dict) and set(r) == {"kind", "id", "field", "value_sha256"} for r in refs)
            and {r["field"] for r in refs} == names, "RECOVERY_EVIDENCE", "Bind the three original cursor fields once.")
    for ref in refs:
        require(ref["kind"] == "cursor" and ref["id"] == identity and ref["field"] in target
                and ref["value_sha256"] == digest(target[ref["field"]]),
                "RECOVERY_EVIDENCE_CHANGED", "Original cursor evidence differs.")
    previous = target.get("block_id")
    old_block = get(state, "block", previous, False) if isinstance(previous, str) and previous else None
    require(isinstance(previous, str) and bool(previous) and not target.get("pending_body")
            and (old_block is None or (previous == p["block_id"] and old_block.get("status") == "planned")),
            "RECOVERY_LIVE_BLOCK", "Keep any actual teaching block or pending body on its existing route.")
    session, activity, course = learning._context(state, request, p["session_id"])
    require(session["activity_id"] == identity and course.get("current_activity_id") == identity
            and learning._textbook(course, activity), "RECOVERY_ROUTE", "Resume the current textbook lesson only.")
    require(activity.get("opening_confirmed") or session.get("opening_presented"),
            "OPENING_REQUIRED", "Show the current lesson route before resuming its interaction.")
    checkpoint = _read(state, request, "checkpoint", previous)
    require(checkpoint.get("authority") == "legacy_claim_preserved" and checkpoint.get("status") == "pending"
            and checkpoint.get("course_id") == activity["course_id"]
            and checkpoint.get("activity_id") in {None, identity},
            "RECOVERY_CHECKPOINT", "Keep the pending historical checkpoint, including an unresolved owner, unchanged.")
    block = learning._read(state, request, "block", p["block_id"])
    require(block.get("activity_id") == identity and block.get("status") == "planned"
            and block.get("coverage") == "uncovered" and not block.get("responses")
            and not block.get("judgments") and not block.get("feelings"),
            "RECOVERY_BLOCK", "Use a fresh planned block; existing answers and gates cannot be replaced.")
    require(p["body_sha256"] == block["body_sha256"] == learning.digest(block["body"]),
            "RECOVERY_BODY_CHANGED", "Bind the complete original explanation.")
    body_ref = p["body_evidence"]
    require(isinstance(body_ref, dict) and set(body_ref) == {"kind", "id", "field", "value_sha256", "excerpt"}
            and body_ref["kind"] == "teaching_log" and body_ref["id"] == identity and body_ref["field"] == "body",
            "RECOVERY_BODY_EVIDENCE", "Use this lesson's preserved teaching log.")
    log = _read(state, request, "teaching_log", identity)
    require(log.get("activity_id") == identity and log.get("course_id") == activity["course_id"]
            and isinstance(log.get("body"), str) and body_ref["value_sha256"] == digest(log["body"])
            and body_ref["excerpt"] == block["body"] and block["body"] in log["body"],
            "RECOVERY_BODY_EVIDENCE", "The complete original block must occur in the preserved log.")
    event = _read(state, request, "teaching_event", p["teaching_event_id"])
    for record in (log, event, checkpoint):
        require(all(target["legacy"].get(name) and record.get("legacy", {}).get(name) == target["legacy"][name]
                    for name in ("snapshot_id", "source_namespace")),
                "RECOVERY_LEGACY_SOURCE", "Cursor, checkpoint and presentation must share the preserved import provenance.")
    original = event.get("data", {})
    saved_sequences = re.findall(r"已呈现（正典seq([1-9]\d*)），理解确认pending", target["legacy_current_section"])
    require(event.get("activity_id") == identity and event.get("course_id") == activity["course_id"]
            and type(event.get("sequence")) is int and saved_sequences == [str(event["sequence"])]
            and original.get("seq") == event["sequence"] and bool(original.get("block_id"))
            and original.get("content_sha256") == block["body_sha256"],
            "RECOVERY_PRESENTATION", "Bind the exact canon event explicitly pending in the saved cursor.")
    headers = list(re.finditer(r"(?m)^## " + re.escape(original["block_id"])
        + r"\n\n> seq " + str(event["sequence"]) + r" · [^\n]+\n\n", log["body"]))
    require(len(headers) == 1, "RECOVERY_BODY_EVIDENCE", "The original canon section must be identified exactly once.")
    section = re.split(r"(?m)^## ", log["body"][headers[0].end():], maxsplit=1)[0]
    require(section in {block["body"], block["body"] + "\n"},
            "RECOVERY_BODY_EVIDENCE", "Use the complete identified canon section, including its original line endings.")
    question_ref = p["question_evidence"]
    require(isinstance(question_ref, dict) and set(question_ref) == {"kind", "id", "field", "value_sha256", "excerpt"}
            and question_ref["kind"] == "cursor" and question_ref["id"] == identity and question_ref["field"] == "position",
            "RECOVERY_QUESTION", "Bind the original comprehension question in the saved stop.")
    question = question_ref["excerpt"]
    require(isinstance(question, str) and bool(question.strip()) and isinstance(target.get("position"), str)
            and question_ref["value_sha256"] == digest(target["position"])
            and previous in target["position"] and question in target["position"]
            and question in target["legacy_current_section"] and question in target["legacy_body_next_action"],
            "RECOVERY_QUESTION", "A new or substituted question cannot recover an old answer.")
    require(re.findall(r"当前理解确认：(.+?) 尚未收到作答", target["position"]) == [question],
            "RECOVERY_QUESTION", "Recover the complete original pending question, not an arbitrary substring.")
    criterion = get(state, "criterion", p["criterion_id"])
    require(block.get("criterion_id") == p["criterion_id"] and criterion.get("target_kind") == "block"
            and criterion.get("target_id") == p["block_id"] and criterion.get("question") == question,
            "RECOVERY_CRITERION", "Freeze the current rubric for this exact retained question before recovery.")
    scope = get(state, "scope", session["scope_id"])
    prep = get(state, "preparation", session["preparation_id"])
    lessonmap = get(state, "lessonmap", prep["lessonmap_id"])
    require(p["block_id"] in lessonmap["block_ids"], "BLOCK_OUTSIDE_SCOPE", "Prepare the recovered block in the current map.")
    pages = original.get("page_refs")
    require(isinstance(pages, list) and bool(pages) and all(isinstance(page, dict) for page in pages)
            and len({page.get("asset_id") for page in pages}) == len(pages)
            and {page.get("asset_id") for page in pages} == {ref["page_id"] for ref in block["source_refs"]}
            and {page.get("asset_id") for page in pages} <= set(scope["page_ids"]),
            "RECOVERY_SOURCE", "The recovered block must use the actual emitted pages within the prepared Scope.")
    for ref in pages:
        page = learning._page_current(state, request, ref["asset_id"])
        source = get(state, "source", page["source_id"])
        require(ref.get("verification_status") == "verified" and str(ref.get("pdf_page_index")) == str(page["pdf_page_index"])
                and ref.get("source_document_sha256") == source["content_sha256"]
                and ref.get("verified_text_sha256") == page["verified_text_sha256"],
                "RECOVERY_SOURCE", "Old emission evidence must match the current source and verified page.")
    require(not any(e["kind"] == "ticket" and e["data"].get("activity_id") == identity
                    and e["data"].get("purpose") == "next_block" and e["data"].get("status") == "issued"
                    for e in state["objects"].values()),
            "RECOVERY_TICKET_PENDING", "An outstanding next-block ticket needs its own resolution.")
    receipt = {"target_kind": "cursor", "target_id": identity, "before_sha256": digest(target),
        "preserved_cursor": deepcopy(target), "evidence_refs": deepcopy(refs), "actor": teacher,
        "body_evidence": deepcopy(body_ref), "question_evidence": deepcopy(question_ref),
        "teaching_event_id": p["teaching_event_id"], "teaching_event_sha256": digest(event),
        "historical_checkpoint_id": previous, "preserved_checkpoint": deepcopy(checkpoint),
        "checkpoint_mapping_changed": False, "historical_regrading": False, "future_permission": "none",
        "block_id": p["block_id"], "session_id": p["session_id"], "criterion_id": p["criterion_id"],
        "criterion_origin": "current_rubric_for_retained_question", "historical_criterion_unknown": True,
        "new_presentation": False,
        "consumer": "comprehension.assess retains the actual answer attribution; the block's one confirmation gate still needs its feeling and questions requests"}
    block.update(status="presented", resumed_in=p["session_id"], comprehension_question=question,
        recovered_presentation={"recovery_id": p["id"], "teaching_event_id": p["teaching_event_id"],
            "historical_block_id": original["block_id"], "historical_checkpoint_id": previous,
            "origin": "preserved_legacy_presentation", "new_presentation": False})
    target.update(block_id=p["block_id"], position=block["teacher_title"], waiting_for="confirmation",
        gate={"responses_from": len(block.get("responses", [])), "judgments_from": len(block.get("judgments", [])), "feelings_from": len(block.get("feelings", []))},
        pending_body=None, next_action="student_response", body_sha256=block["body_sha256"],
        historical_permissions_active=False, current_session_scan=session["scan_id"], requires_current_session_revalidation=False)
    target.setdefault("recovery_ids", []).append(p["id"])
    receipt["after_sha256"] = digest(target)
    return [put("cursor", identity, target), put("block", p["block_id"], block),
            _new(state, "migration_recovery", p["id"], receipt)]


def _question(state, request, p):
    """Restore provenance, without turning a question into a new exercise."""
    fields(p, "question_id", "origin_evidence")
    identity = p["question_id"]
    target, receipt = _begin(state, request, "question", identity, ("legacy_fields", "original_body"))
    require(QUESTION_REASON in target["uncertainties"] and not target.get("activity_id"), "RECOVERY_REASON", "Only restore a missing historical activity reference.")
    f = target["legacy_fields"]
    cid = target["course_id"]
    record = f.get("完整记录", "")
    attempt_path = re.search(r"exercises/(exercise\d+)/attempts/(AT\d+)/attempt\.md", record)
    lesson_path = re.search(r"(?:lessons/)?(lesson\d+)/\1\.md", record)
    locator = None
    if attempt_path:
        origin_kind, origin_id = "attempt", cid + "/" + attempt_path[1] + "/" + attempt_path[2]
        locator = attempt_path[0]
    elif lesson_path:
        origin_kind, origin_id = "activity", cid + "/" + lesson_path[1]
        locator = lesson_path[0]
    else:
        source = re.fullmatch(r"Exercise\s+([A-Za-z0-9_-]+)\s*/\s*(Q\d+(?:\(\d+\))?)", f.get("来源", ""))
        require(source is not None, "RECOVERY_ORIGIN_UNKNOWN", "A question needs an explicit record path or exact Exercise locator.")
        locator = source[1] + "-" + source[2]
        pattern = re.compile(r"(?<![A-Za-z0-9_-])" + re.escape(locator) + r"(?![A-Za-z0-9_-]|\s*[（(]|\.\d)")
        matches = []
        for e in state["objects"].values():
            if e["kind"] != "attempt" or not e["data"].get("history_only") or not pattern.search(e["data"].get("original_body", "")):
                continue
            activity = _read(state, request, "activity", e["data"]["activity_id"])
            if activity["course_id"] == cid:
                matches.append(e["id"])
        require(len(matches) == 1, "RECOVERY_ORIGIN_AMBIGUOUS", "The exact locator must identify one preserved answer in this course.")
        origin_kind, origin_id = "attempt", matches[0]
    original = _read(state, request, origin_kind, origin_id)
    require(isinstance(original.get("original_body"), str) and bool(original["original_body"]), "RECOVERY_ORIGIN_EVIDENCE", "Keep the full preserved destination record.")
    ref = {"kind": origin_kind, "id": origin_id, "field": "original_body", "value_sha256": digest(original["original_body"]), "locator": locator}
    require(p["origin_evidence"] == ref, "RECOVERY_ORIGIN_EVIDENCE", "Bind the identified historical destination, not a selected substitute.")
    aid = original["activity_id"] if origin_kind == "attempt" else origin_id
    if origin_kind == "attempt":
        require(original.get("history_only") is True, "RECOVERY_ORIGIN_EVIDENCE", "Use preserved historical work.")
    activity = _read(state, request, "activity", aid)
    require(activity["course_id"] == cid, "RECOVERY_COURSE", "Question and referenced activity must belong to the same course.")
    target["activity_id"] = aid
    receipt.update(origin_evidence=deepcopy(ref), consumer="question history and existing activity question views",
                   status_preserved=target["status"], historical_question_only=True)
    return _finish(state, p, "question", identity, target, receipt, [QUESTION_REASON])


def plan(state, request):
    action = request["action"]
    require(action in ACTIONS, "UNKNOWN_ACTION", "Unknown named migration recovery action.")
    return {"migration.exercise.recover": _exercise, "migration.mistake.recover": _mistake,
            "migration.cursor.recover": _cursor, "migration.cursor.map": _cursor_map,
            "migration.cursor.restate": _cursor_restate,
            "migration.cursor.resume_comprehension": _cursor_resume_comprehension,
            "migration.question.recover": _question}[action](state, request, request["payload"])


DOMAIN_DECLARATION = {
    "order": 8,
    "kinds": {"migration_recovery"},
    "checks": {
        "domain_references": {"migration_recovery"},
    },
}
