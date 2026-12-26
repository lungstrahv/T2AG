"""A teacher's scoped, read-only pickup for one current classroom assessment."""
from copy import deepcopy

from t2ag_next.core.model import DomainError, fields, get, key, require
from t2ag_next.domains.course import daily_retest, episode_evidence as evidence, feedback, learning, retests
from t2ag_next.domains.course.shared import _context, _objects, _unclosed_questions, digest
from .state_queries import _effective_cursor, resume_versions


def _request(state):
    # Invoke the same domain gates on this snapshot. Nothing here is a write
    # request or a substitute for the caller's original expected versions.
    return {"expected": {name: row["version"] for name, row in state["objects"].items()}}


def plan_preparation(state, plan_id, index=None):
    """Report the carrier's real gates, independently of support for per-slot preparation."""
    plan = get(state, "retest_plan", plan_id)
    daily = bool(plan.get("group_id"))
    result = {"plan_id": plan_id, "route": "daily" if daily else "opening",
              "supports_per_problem": daily, "can_prepare_now": False,
              "action": "retest.problem.prepare" if daily else "criterion.create", "missing": []}
    execution = plan.get("execution") or {}
    sid = execution.get("current_session_id") or plan.get("claimed_session_id") or plan.get("session_id")
    slot = retests._slot_index(plan, index) if index is not None else {}
    if slot.get("binding"):
        result.update(binding=deepcopy(slot["binding"]), presented_at=slot.get("presented_at"),
                      action="resume" if slot.get("presented_at") else "retest.problem.present")
        return result
    request = _request(state)
    try:
        if daily:
            if not execution:
                result["missing"].append("retest.execution.start")
                return result
            daily_retest._execution(state, request, {"plan_id": plan_id, "session_id": sid})
            if index is None:
                result["missing"].append("slot_index")
            else:
                daily_retest._source(state, request, plan["course_id"], slot)
                result["can_prepare_now"] = True
        else:
            result["instruction"] = "Freeze the whole lesson probe criterion. Do not enable partial coverage automatically."
            session = get(state, "session", sid)
            aid = session["activity_id"]
            exercise = get(state, "exercise", aid, False) or {}
            if not exercise and plan.get("slots"):
                result["missing"].append("exercise")
            elif exercise and not exercise.get("problems") and plan.get("slots"):
                result["missing"].append("problems")
            if index is not None:
                for pid, rid in exercise.get("retest_criteria", {}).items():
                    target = get(state, "criterion", rid).get("retest_targets", {}).get(pid, {})
                    if (target.get("plan_id"), target.get("slot_index")) == (plan_id, index):
                        result.update(action="resume", binding={"problem_id": pid, "criterion_id": rid})
                        return result
            if not exercise or exercise.get("carrier_kind") == "lesson_probes":
                learning._require_complete_retest_slots(state, aid, exercise, list(exercise.get("problems", {})))
    except DomainError as error:
        result["missing"].append(error.code)
        result["details"] = error.details
    return result


def _stop(state, aid):
    cursor = _effective_cursor(state, get(state, "cursor", aid, False) or {})
    return {k: cursor.get(k) for k in ("block_id", "position", "waiting_for", "next_action")}


def _question_ids(state, loc):
    return [qid for qid, question in _unclosed_questions(state, loc["activity_id"], gate=True)
            if question.get("block_id") in (None, loc.get("block_id"))
            and question.get("problem_id") in (None, loc.get("problem_id"))]


def _assessment(state, episode, *, observed=None):
    if observed is None:
        observed = evidence.read_episode(state, episode)
    assessment = observed.get("assessment") or {}
    if not assessment.get("effective"):
        return None
    ref = assessment["judgment_ref"]
    basis = evidence.answer_basis(state, episode)
    rating = next(rating for candidate, rating, _, _ in evidence._judgments(state, episode, basis)
                  if candidate == ref)
    vector = observed["effective_vector"]
    result = {"episode": episode, "judgment_ref": ref, "result": vector["result"],
              "rationale": rating.get("rationale"), "independent": observed["independent"]}
    if "retest_target" in vector:
        result["retest_target"] = vector["retest_target"]
    return result


def _block_context(state, loc, spec):
    aid = loc["activity_id"]
    cursor = get(state, "cursor", aid)
    bid = cursor.get("block_id")
    require(bid and spec.get("block_id", bid) == bid, "NOT_CURRENT_BLOCK", "Use the current teaching block.")
    block = get(state, "block", bid)
    require(block.get("activity_id") == aid and block.get("status") != "planned",
            "BLOCK_ACTIVITY_MISMATCH", "Use this activity's presented block.")
    criterion = learning._block_criterion(state, bid, block)
    loc.update(block_id=bid, criterion_id=block["criterion_id"])
    start = (cursor.get("gate") or {}).get("responses_from", 0)
    answers = []
    for row in block.get("responses", [])[start:]:
        rid = row.get("response_id")
        episode = {"kind": "block", "id": bid, "response_id": rid}
        answers.append({"episode": episode, "original_text": row.get("answer"),
                        "occurred": row.get("occurred"), "blob_refs": row.get("blob_refs", []),
                        "assessment": _assessment(state, episode) if rid else None,
                        "help": [d["claim"] for d in evidence.active_declarations(block, episode)
                                 if d["fact_type"] == "help_event"]})
    prior = answers[-1] if answers else None
    pending = []
    if cursor.get("waiting_for") in learning.OPEN_GATES:
        if not prior:
            pending.append("comprehension.assess")
        elif prior["episode"]["response_id"] and not learning._gate_judgment(cursor, block):
            pending.append("comprehension.record")
    return {"body": block["body"], "block_status": block["status"], "source_refs": block.get("source_refs", []),
            "criterion": criterion, "answers": answers,
            "prior_status": "none" if not prior else "retained" if prior["episode"]["response_id"] else "unknown",
            "episode": prior["episode"] if prior else None, "assessment": prior["assessment"] if prior else None,
            "pending_actions": pending}


def _problem_choices(state, loc, spec, exercise):
    """Do not infer a slot from exercise order or the last saved attempt."""
    sid, aid = loc["session_id"], loc["activity_id"]
    choices = []
    frozen = {}
    for pid, rid in exercise.get("retest_criteria", {}).items():
        target = get(state, "criterion", rid).get("retest_targets", {}).get(pid)
        if target:
            frozen.setdefault((target["plan_id"], target["slot_index"]), []).append(pid)
    retired = feedback.replaced_members(state, exercise)
    attempts = {}
    for identity in exercise.get("attempt_ids", []):
        saved = get(state, "attempt", identity, False) or {}
        if saved.get("exam_id") or saved.get("activity_id") != aid:
            continue
        for answer in saved.get("answers", []):
            pid = answer["problem_id"]
            if (identity, pid) not in retired:
                attempts.setdefault(pid, []).append((identity, saved))
    for plan_id, plan in _objects(state, "retest_plan"):
        execution = plan.get("execution") or {}
        if (plan.get("course_id") != loc["course_id"] or plan_id != spec.get("plan_id", plan_id)
                or plan.get("status") == "invalidated"
                or (execution.get("current_session_id") or plan.get("claimed_session_id")
                    or plan.get("session_id") or sid) != sid
                or execution.get("activity_id", aid) != aid
                or execution.get("status") == "ended" and "plan_id" not in spec):
            continue
        for index in retests._execution_slots(plan):
            if spec.get("slot_index", index) != index:
                continue
            slot = plan["slots"][index]
            row = next((x for x in execution.get("items", []) if x["slot_index"] == index), {})
            pid = (slot.get("binding") or {}).get("problem_id") or (row.get("episode") or {}).get("problem_id")
            ids = [pid] if pid else frozen.get((plan_id, index), [])
            if not ids and not plan.get("group_id"):
                ids = [name for name in exercise.get("problems", {}) if
                       name not in exercise.get("prepared_retests", {}) and
                       name not in exercise.get("retest_criteria", {}) and
                       retests._matches_slot(state, plan, slot, {"kind": "attempt", "problem_id": name},
                                             {"activity_id": aid})]
            for pid in ids or [None]:
                if spec.get("problem_id", pid) != pid:
                    continue
                live = []
                for attempt_id, attempt in attempts.get(pid, []):
                    link = attempt.get("submission") or {}
                    if link.get("plan_id", plan_id) != plan_id or link.get("slot_index", index) != index:
                        continue
                    if not link.get("plan_id") and attempt.get("session_id") not in plan.get("session_ids", []):
                        continue
                    live.append(attempt_id)
                for identity in live or [None]:
                    if spec.get("attempt_id", identity) == identity:
                        choices.append({"plan_id": plan_id, "slot_index": index, "problem_id": pid,
                                        "attempt_id": identity, "execution_status": execution.get("status")})
    return choices


def _original_text(parent, answer):
    """A stored proof or review paraphrase alone cannot establish a student's words."""
    link = parent.get("submission") or {}
    student = parent.get("student") or {}
    words = link.get("original_text")
    if "original_text" not in link and link.get("relation") != "supplement":
        words = answer.get("text")
    if (student.get("role") == "student" and isinstance(words, str) and words.strip()
            and student.get("text") == words):
        return words
    return None


def _chain(state, episode):
    from t2ag_next.domains.course.retest_targets import attempt_chain
    if not episode:
        return []
    drafts = []
    for item, basis in attempt_chain(state, episode):
        link = basis["parent"].get("submission") or {}
        answer = basis["answer"]
        original = _original_text(basis["parent"], answer)
        drafts.append({"episode": item, "occurred": basis["occurred"], "relation": link.get("relation", "first"),
                       "prior_episode": link.get("prior_episode"), "blob_refs": answer.get("blob_refs", []),
                       "original_text": original, "original_text_status": "verified" if original else "unverified",
                       "continues_first_attempt": link.get("continues_first_attempt", False),
                       "message_id": link.get("message_id"), "fragment_id": link.get("fragment_id")})
    return list(reversed(drafts))


def _pending(plan, context):
    if (plan.get("execution") or {}).get("status") != "running":
        return []
    if not context.get("criterion"):
        return [context["preparation"]["action"]]
    if plan.get("group_id") and not context["presentation"]["verified"]:
        return ["retest.problem.present"]
    if not context["episode"]:
        return ["attempt.submit"]
    if not context["assessment"]:
        return ["review.record"]
    if context["plan_result"] or context["exceptions"]:
        return (["retest.execution.exception.resolve"] if
                any(item["status"] == "open" for item in context["exceptions"]) else [])
    if context["qualification_gaps"]:
        return []
    actions = []
    if context["mistake_id"] and not context["credit"]:
        actions.append("mistake.retest")
    if not context["recorded"]:
        actions.append("retest.execution.record")
    actions.append("retest.result")
    return actions


def _coverage_gap(observed, matches):
    if matches:
        return "mistake_id", "Select a mistake_id from coverage_mistake_ids for retest.result."
    # New mistakes and recurrences require both an admissible original
    # rating and an effective judgment with verified clean interference.
    if (observed["assessment"]["historical_evidence_class"] in ("polluted", "legacy_uncertain")
            or observed["effective_vector"]["reliability"]["interference"] != "clean"):
        return ("uncontaminated_answer",
                "Recheck the original review and interference evidence. If unresolved, document the actual "
                "exception with retest.execution.record and record its disposition.")
    return "mistake_id", "Identify the actual mistake. Choose mistake.record or mistake.recur as appropriate."


def _retest_context(state, loc, exercise):
    from t2ag_next.domains.course.retest_targets import help_events
    plan_id, index, pid = loc["plan_id"], loc["slot_index"], loc["problem_id"]
    plan = get(state, "retest_plan", plan_id)
    execution = plan.get("execution") or {}
    slot = plan["slots"][index]
    binding = slot.get("binding") or {}
    problem = exercise.get("problems", {}).get(pid) or {}
    aid = loc["activity_id"]
    episode = {"kind": "attempt", "id": loc["attempt_id"], "problem_id": pid} if loc["attempt_id"] else None
    basis = evidence.answer_basis(state, episode) if episode else None
    criterion_id = (basis["criterion_id"] if basis else binding.get("criterion_id")
                    or exercise.get("retest_criteria", {}).get(pid) or exercise.get("criterion_id"))
    criterion = get(state, "criterion", criterion_id, False) if criterion_id and pid else None
    if criterion and (criterion.get("target_id") != aid or pid not in criterion.get("problem_ids", [])):
        criterion = None
    loc["criterion_id"] = criterion_id if criterion else None
    rubric = None
    if criterion:
        rubric = {"rubric": criterion["rubric"], "max_score": criterion["max_scores"][pid]}
        for name in ("objectives", "subparts", "retest_targets"):
            if pid in criterion.get(name, {}):
                rubric[name] = {pid: criterion[name][pid]}
    view = retests.execution_view(state, plan_id)
    item = next((r for r in view["slot_details"] if r["slot_index"] == index), {})
    score = item.get("score_episode") or episode
    observed = evidence.read_episode(state, score) if score else None
    score_assessment = _assessment(state, score, observed=observed) if score else None
    drafts = _chain(state, episode)
    first = drafts[0]["episode"] if drafts else None
    presentation = (exercise.get("presentations", {}).get(pid) if plan.get("group_id") else
                    (get(state, "attempt", first["id"]).get("submission") if first else None)) or {}
    shown = {k: presentation.get(k) for k in ("presentation_ref", "presented_at", "criterion_version")}
    shown["verified"] = bool(shown["presentation_ref"] and shown["presented_at"])
    mid = slot.get("mistake_id")
    mistake = get(state, "mistake", mid) if mid else {}
    source = {"kind": "mistake", "id": mid} if mid else {"kind": "checkpoint", "id": slot["checkpoint_id"]}
    current = score_assessment if score == episode else _assessment(state, episode) if episode else None
    preparation = plan_preparation(state, plan_id, index)
    if not plan.get("group_id") and criterion:
        preparation.update(action="resume", binding={"problem_id": pid, "criterion_id": criterion_id})
    context = {
        "preparation": preparation, "presentation": shown,
        "execution_status": execution.get("status"), "goal": slot.get("goal"),
        "body": problem.get("text"), "criterion": rubric, "source_refs": [source],
        "variant_id": problem.get("variant_id"), "mistake_id": mid, "root_cause": mistake.get("root_cause"),
        "cause_basis": retests.mistake_basis(state, mistake) if mid else None,
        "answers": drafts, "first_episode": first, "episode": episode, "score_episode": score,
        "prior_status": "retained" if drafts else "none" if pid else "unknown",
        "help": help_events(state, episode) if episode else
                [e for e in exercise.get("assistance", []) if e["problem_id"] == pid],
        "assessment": current, "score_assessment": score_assessment,
        "judgment_ref": (score_assessment or {}).get("judgment_ref"),
        "recorded": any(r["slot_index"] == index for r in execution.get("items", [])),
        "plan_result": item.get("plan_result"), "credit": item.get("credit"),
        "exceptions": [x for x in execution.get("exceptions", []) if x["slot_index"] == index],
        "qualification_gaps": [],
        "remaining_assessment_slots": view["remaining_assessment_slots"],
        "slots_without_result": view["slots_without_result"],
    }
    if rubric and pid in rubric.get("retest_targets", {}):
        context["retest_target"] = rubric["retest_targets"][pid]
    if mid and score and not context["credit"]:
        context["credit"] = next((row for row in retests.credits_for_episode(state, score)
                                  if row and row["mistake_id"] == mid), None)
    if mid and mistake.get("status") == "aged":
        context["review_sheet_ids"] = retests.eligible_review_sheet_ids(
            state, aid, mid, context["variant_id"], episode=score or episode, criterion_id=loc["criterion_id"])
        if not context["review_sheet_ids"] and not context["credit"]:
            context["qualification_gaps"].append("review_sheet_id")
    if mid and score_assessment and not context["credit"]:
        status = retests._observed_credit(observed)
        gaps = [*context["qualification_gaps"], *status["missing"], *status["reasons"]]
        if not context["cause_basis"]["active"]:
            gaps.append("cause_changed")
        context["qualification_gaps"] = list(dict.fromkeys(gaps))
        if gaps and not context["exceptions"]:
            context["next_action"] = "Recheck these facts or explicitly document the exception and its disposition."
    if not mid and score_assessment and score_assessment["result"]["verdict"] in ("incorrect", "partial"):
        # A coverage error supplies evidence for retest.result only. The slot
        # keeps its checkpoint as source and never earns a mistake credit.
        ref = context["judgment_ref"]
        matches = sorted(identity for identity, owner in _objects(state, "mistake")
                         if owner.get("course_id") == loc["course_id"] and any(
                             (origin.get("review_id"), origin.get("problem_id")) == (ref["id"], pid)
                             for origin in [owner, *owner.get("recurrences", [])]))
        context["coverage_mistake_ids"] = matches
        context["coverage_mistake_id"] = matches[0] if len(matches) == 1 else None
        if not context["plan_result"] and len(matches) != 1:
            gap, instruction = _coverage_gap(observed, matches)
            context["qualification_gaps"].append(gap)
            if not context["exceptions"] and context["execution_status"] == "running":
                context["next_action"] = instruction
    context["pending_actions"] = _pending(plan, context)
    return context


def _basis(state, loc, context):
    aid = loc["activity_id"]
    versions = resume_versions(state, loc["course_id"], aid, loc["session_id"],
                               [loc.get("block_id")], context["open_question_ids"])
    versions = {name: v for name, v in versions.items() if not name.startswith("retest_plan/")}

    def bind(kind, identity):
        if identity:
            name = key(kind, identity)
            if name in state["objects"]:
                versions[name] = state["objects"][name]["version"]

    bind("student", "current")
    bind("criterion", loc.get("criterion_id"))
    if loc["intent"] == "retest":
        bind("retest_plan", loc["plan_id"])
        bind("variant", context["variant_id"])
        for ref in context["source_refs"]:
            bind(ref["kind"], ref["id"])
        for identity in context.get("coverage_mistake_ids", []):
            bind("mistake", identity)
        for row in context["answers"]:
            bind("attempt", row["episode"]["id"])
        for field in ("assessment", "score_assessment"):
            if context[field]:
                bind("attempt", context[field]["episode"]["id"])
                bind("review", context[field]["judgment_ref"]["id"])
        cause = context.get("cause_basis") or {}
        for row in cause.get("valid", []) + cause.get("invalid", []):
            bind("attempt", row["episode"]["id"])
            bind("review", row["judgment_ref"]["id"])
            bind("review", (row.get("current_ref") or {}).get("id"))
        for sheet in context.get("review_sheet_ids", []):
            bind("aged_review", sheet)
    ref = {**loc, "source_revision": state["revision"], "basis_expected": versions}
    # Detect an edited or accidentally truncated handoff. This is never an
    # authorization token. All live object and domain checks still apply.
    return {**ref, "basis_digest": digest(ref)}


def assessment_context(state, spec, *, instance_id):
    """Locate by course and intent, or bind teacher-supplied steps to a retained basis."""
    require(isinstance(spec, dict) and spec.get("audience") == "teacher",
            "TEACHER_REQUIRED", "This query is scoped to a teacher assessment.")
    draft = "basis_ref" in spec
    if draft:
        fields(spec, "request_id", "steps")
        require(set(spec) <= {"audience", "basis_ref", "request_id", "steps"} and isinstance(spec["basis_ref"], dict),
                "INVALID_PAYLOAD", "Use only the original basis_ref, attributed steps and stable parent ID.")
    selector = spec.get("basis_ref", spec)
    fields(selector, "course_id", "intent")
    cid, intent = selector["course_id"], selector["intent"]
    require(intent in ("comprehension", "retest"), "INVALID_PAYLOAD", "Use comprehension or retest.")
    allowed = {"course_id", "intent", "activity_id", "session_id"}
    allowed.update({"block_id"} if intent == "comprehension" else {"plan_id", "slot_index", "problem_id", "attempt_id"})
    allowed.update({"instance_id", "criterion_id", "source_revision", "basis_expected", "basis_digest"}
                   if draft else {"audience"})
    require(set(selector) <= allowed, "INVALID_PAYLOAD", f"Use only selectors for {intent}.")
    if "slot_index" in selector:
        require(type(selector["slot_index"]) is int, "RETEST_EXECUTION_SLOT", "Use an integer slot_index.")
    if draft:
        fields(selector, "instance_id", "activity_id", "session_id", "source_revision", "basis_expected")
        require(selector["instance_id"] == instance_id, "JOURNAL_IDENTITY", "Use this instance's original basis.")
        require(selector.get("basis_digest") == digest({k: v for k, v in selector.items() if k != "basis_digest"}),
                "INVALID_EXPECTED", "The assessment reference was edited. Recover the original unaltered reference.")
        require(type(selector["source_revision"]) is int and 0 <= selector["source_revision"] <= state["revision"]
                and isinstance(selector["basis_expected"], dict), "INVALID_EXPECTED", "Retain the original snapshot.")
    course = get(state, "course", cid)
    aid = course.get("current_activity_id")
    access = daily_retest.method_context(state, cid)
    require(access["reason"] != "exam_restricted", "EXAM_ISOLATION", "Assessment recovery excludes restricted exams.")
    base = {"read_only": True, "audience": "teacher", "source_revision": state["revision"],
            "persistence": "not_submitted", "delivery_authorization": "not_granted", "candidate_batch": None}
    if draft:
        # Let preflight report all changed dependencies before following a stale cursor.
        expected = selector["basis_expected"]
        if any(state["objects"].get(name, {}).get("version") != number for name, number in expected.items()):
            from .submission_preflight import preflight_submission
            return {**base, **preflight_submission(state, {"request_id": spec["request_id"], "steps": spec["steps"],
                    "source_revision": selector["source_revision"], "basis_expected": expected})}
    require(access["allowed"] and aid and selector.get("activity_id", aid) == aid,
            "ACTIVITY_NOT_ONGOING", "Use the current course activity.")
    sessions = [sid for sid, session in _objects(state, "session") if session.get("status") == "active"
                and session.get("activity_id") == aid and session.get("course_id") == cid]
    require(len(sessions) == 1 and selector.get("session_id", sessions[0]) == sessions[0],
            "SESSION_CLOSED", "Use the current active classroom session.")
    sid = sessions[0]
    loc = {"instance_id": instance_id, "course_id": cid, "intent": intent, "activity_id": aid, "session_id": sid}
    if intent == "comprehension":
        _context(state, _request(state), sid)
        context = _block_context(state, loc, selector)
    else:
        retests._execution_context(state, _request(state), sid, allow_pending_close=True)
        exercise = get(state, "exercise", aid, False) or {}
        choices = _problem_choices(state, loc, selector, exercise)
        if len(choices) != 1:
            return {**base, "ok": False, "candidates": choices, "basis_ref": None,
                    "next_action": "Identify one current plan, slot, problem and draft before grading."}
        loc.update({k: v for k, v in choices[0].items() if k != "execution_status"})
        context = _retest_context(state, loc, exercise)
    context.update(stop=_stop(state, aid), open_question_ids=_question_ids(state, loc))
    basis = _basis(state, loc, context)
    result = {**base, "ok": True, "basis_ref": basis, "context": {**loc, **context}}
    if draft:
        from .assessment_draft import draft_assessment
        require(all(k in selector and selector[k] == value for k, value in loc.items()),
                "EPISODE_REF_MISMATCH", "Recover this question and its retained criterion again.")
        require(selector["basis_expected"] == basis["basis_expected"],
                "INVALID_EXPECTED", "Keep only the original scoped assessment basis.")
        result.update(draft_assessment(state, spec, result["context"]))
    return result
