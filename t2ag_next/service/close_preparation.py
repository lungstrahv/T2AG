"""Read the native activity-close basis from one immutable state snapshot."""
from copy import deepcopy

from t2ag_next.domains import support
from t2ag_next.domains.course import episode_evidence, feedback
from t2ag_next.core.journal import _ReadObjects
from t2ag_next.core.model import get, require


def _exercise_summary(state, activity_id, exercise, read, facts=None):
    if exercise is None:
        return {"kind": "source_problems", "status": "unknown", "items": []}, []
    problem_ids, reviews = support._exercise_close_basis(state, activity_id, exercise, read)
    superseded = {review.get("supersedes") for _, review in reviews}
    reviewed = {rating.get("problem_id") for _, review in reviews for rating in review.get("ratings", [])}
    if facts:
        outstanding = {row["problem_id"] for row in facts["pending"] + facts["unresolved"]}
        reviewed = {row["problem_id"] for row in facts["reviewed"]} - outstanding
    grades = {}
    for identity, review in reviews:
        if identity in superseded:
            continue
        criterion_id = review.get("criterion_id")
        # The rubric explains the grade. It is not read by close.propose.
        criterion = get(state, "criterion", criterion_id, False) if criterion_id else None
        for rating in review.get("ratings", []):
            problem_id = rating.get("problem_id")
            if facts and not any(row["review_id"] == identity and row["problem_id"] == problem_id
                                 for row in facts["reviewed"]):
                continue
            grades.setdefault(problem_id, []).append({
                "review_id": identity, "attempt_id": review["attempt_id"], "criterion_id": criterion_id,
                "verdict": rating.get("verdict"), "score": rating.get("score"),
                "max_score": (criterion or {}).get("max_scores", {}).get(problem_id),
                "independent": rating.get("independent"), "evidence_class": rating.get("evidence_class"),
            })
    items = [{"problem_id": identity, "reviewed": identity in reviewed} for identity in problem_ids]
    grade_rows = [{"problem_id": identity, "results": grades.get(identity, []),
                   "status": "recorded" if grades.get(identity) else "unknown"}
                  for identity in dict.fromkeys([*problem_ids, *grades])]
    coverage = {"kind": "source_problems", "status": "recorded" if items else "unknown", "items": items}
    if facts and 'goals' in facts:
        goals = facts['goals']
        coverage = {'kind': 'retest_goals', 'status': 'recorded' if goals else 'unknown', 'items': goals}
    if facts:
        coverage["feedback"] = facts
    return coverage, grade_rows


def _lesson_summary(state, activity_id, read, route):
    blocks = support._lesson_close_blocks(state, activity_id, read)
    items, grades = [], []
    for identity, block in blocks:
        require(block.get("activity_id") == activity_id, "CLOSE_BLOCK_STORED_INVALID",
                "Adopted lesson blocks must belong to this activity.")
        items.append({"block_id": identity, "title": block.get("teacher_title"),
                      "coverage": block.get("coverage") or "unknown",
                      "reconciled": block.get("coverage") in support.RECONCILED_COVERAGE})
        standing = {judgment["response_id"]: judgment for judgment in block.get("judgments", [])
                    if judgment.get("response_id") is not None}
        results = [{name: judgment.get(name) for name in
                    ("response_id", "criterion_id", "verdict", "score", "latest_at_gate", "evidence_class")}
                   for judgment in standing.values()]
        grades.append({"block_id": identity, "results": results, "status": "recorded" if results else "unknown"})
    checkpoints = []
    if not blocks:
        checkpoints = [identity for identity, data in support._all(state, "checkpoint")
                       if data.get("activity_id") == activity_id and data.get("status") == "confirmed"]
        for identity in checkpoints:
            read("checkpoint", identity)
    return {**({"route": route} if route else {}), "kind": "lesson_blocks" if blocks else "checkpoints", "items": items,
            "status": "recorded" if blocks or checkpoints else "unknown",
            "confirmed_checkpoint_ids": checkpoints}, grades


def _time_basis(state, activity_id):
    spans = {identity: span for identity, span in support._all(state, "timespan")
             if span.get("activity_id") == activity_id}
    corrected = {span.get("corrects") for span in spans.values() if span.get("corrects")}
    records = [{"id": identity, **{name: span.get(name) for name in
                ("session_id", "started_at", "seconds", "learning_day", "source", "corrects")},
                "quality": span.get("quality") or "unknown"}
               for identity, span in spans.items() if identity not in corrected]
    sessions = [{"id": identity, "status": session.get("status"), "started_at": session.get("started_at"),
                 "learning_day": session.get("learning_day"), "recorded_time": session.get("time"),
                 "span_ids": [row["id"] for row in records if row["session_id"] == identity]}
                for identity, session in support._all(state, "session") if session.get("activity_id") == activity_id]
    return {"spans": records, "sessions": sessions,
            "status": "recorded" if any(row["quality"] in {"exact", "estimated"} for row in records) else "unknown"}


def _original_responses(state, summaries):
    rows = []
    for summary in summaries:
        episode = summary["episode"]
        basis = episode_evidence.answer_basis(state, episode)
        if basis is None:
            continue
        answer, parent = basis["answer"], basis["parent"]
        assistance = (parent.get("assistance") or {}).get(episode.get("problem_id"))
        rows.append({"episode": episode, "answer": answer, "student": answer.get("student", parent.get("student")),
                     "recorded_assistance": assistance})
    return rows


def _closing_preferences(state, course_id, current):
    """Match learner_profile's five switches without pulling in unrelated retest gates."""
    require(isinstance(current, dict) and current.keys() <= support.CLOSE_REVIEW_SWITCHES
            and all(value in ("on", "off") for value in current.values()),
            "CLOSE_REVIEW_SWITCH", "Use a closing switch with on or off for this review.")
    student = get(state, "student", "current", False) or {}
    course = get(state, "course", course_id, False) if course_id else None
    layers = (("current", current), ("course", (course or {}).get("close_review", {})), ("student", student))
    merged = {}
    for name in sorted(support.CLOSE_REVIEW_SWITCHES):
        for source, layer in layers:
            if layer.get(name) in ("on", "off"):
                merged[name] = {"value": layer[name], "source": source}
                break
        else:
            merged[name] = {"value": "on", "source": "default"}
            if name in student:
                merged[name]["unrecognized_student_value"] = student[name]
    return merged


def prepare_close(state, activity_id, *, skip=(), preferences=None):
    """Derive a review draft and fillable proposal from current saved classroom facts."""
    tracked = _ReadObjects(state["objects"])
    proposal_state = {**state, "objects": tracked}
    activity = get(proposal_state, "activity", activity_id)
    require(not activity.get("retired"), "ACTIVITY_RETIRED", "Retired activity identity is historical.")
    require(activity["status"] in ("ongoing", "pending_close"), "ACTIVITY_STATE", "Activity is not open.")
    activity_type = activity["activity_type"]
    questions = [{"id": identity, "text": question.get("text"), "status": status,
                  "problem_id": question.get("problem_id") or (question.get("problem_ref") or {}).get("problem_id")}
                 for identity, question, status in support._close_questions(proposal_state, activity_id)]
    incomplete_keys = set(tracked.read_keys)

    def read(kind, identity):
        return get(proposal_state, kind, identity)

    # Even an incomplete close signs the current route. Freeze only its named
    # reads here, before looking up the extra blocks needed for a completed close.
    from t2ag_next.domains.course.lesson_segments import route_view
    route = route_view(proposal_state, activity_id, read) if activity_type == 'lesson' else None
    facts = feedback.close_facts(proposal_state, activity_id, activity_type, read)
    if route or facts:
        incomplete_keys = set(tracked.read_keys)
    if activity_type == "exercise":
        exercise = get(proposal_state, "exercise", activity_id, False)
        coverage, grades = _exercise_summary(state, activity_id, exercise, read, facts)
        reconciliation = {"order": "source_order"}
    else:
        coverage, grades = _lesson_summary(proposal_state, activity_id, read, route)
        if facts:
            coverage["feedback"] = facts
            exercise = read('exercise', activity_id)
            _, probe_grades = _exercise_summary(state, activity_id, exercise, read, facts)
            coverage['retest_grades'] = probe_grades
        reconciliation = ({"checkpoint_ids": coverage["confirmed_checkpoint_ids"]}
                          if coverage["kind"] == "checkpoints" else {})
    deferred = [{"block_id": identity, "title": block.get("teacher_title"), "coverage": block.get("coverage"),
                 "reason": (block.get("deferral") or {}).get("reason", (block.get("coverage_decision") or {}).get("reason")),
                 "suspended_question_ids": (block.get("deferral") or {}).get("suspended_question_ids", [])}
                for identity, block in support._all(state, "block")
                if block.get("activity_id") == activity_id and
                (block.get("status") == "deferred" or block.get("coverage") == "explicitly_deferred")]
    expected = {name: state["objects"][name]["version"] for name in sorted(tracked.read_keys)}
    incomplete_expected = {name: expected[name] for name in sorted(incomplete_keys)}
    revision = state["revision"]
    from t2ag_next.projections.progress import course_progress
    evidence = episode_evidence.activity_evidence(state, activity_id)
    resolved = [{"id": identity, "text": question.get("text"), "answers": question.get("answers", []),
                 "closed_by": question.get("closed_by")}
                for identity, question in support._all(state, "question")
                if question.get("activity_id") == activity_id and question.get("status") == "closed"]
    draft = {
        "source_revision": revision, "activity_id": activity_id, "activity_type": activity_type,
        "activity_status": activity["status"], "coverage": coverage, "grades": grades,
        "unresolved_questions": questions, "deferred_blocks": deferred, "time_basis": _time_basis(state, activity_id),
        "progress": (course_progress(state, activity['course_id'], activity_id)
                     if activity.get('course_id') and get(state, 'course', activity['course_id'], False) else None),
        "evidence": evidence, "original_responses": _original_responses(state, evidence),
        "resolved_questions": resolved,
        "expected": expected, "expected_by_outcome": {"completed": expected, "closed_incomplete": incomplete_expected},
        "submit_template": {"request_id": None, "action": "activity.close.propose",
                            "actor": {"role": "teacher", "source": None, "text": None},
                            "expected": expected,
                            "payload": {"id": activity_id, "body": None,
                                        "outcome": None, "presentation_ref": None, "reconciliation": reconciliation}},
    }
    if facts:
        draft["submit_template"]["payload"]["feedback_signature"] = facts["signature"]
    if route:
        draft["submit_template"]["payload"]["route_signature"] = support.digest(route)
    # Enrich only after freezing close.propose reads. Teacher evidence never becomes a write precondition.
    from t2ag_next.service.close_material import build_material
    from t2ag_next.service.r5i import close_supplement, enabled_items
    course_id = activity.get("course_id")
    draft["closing_preferences"] = _closing_preferences(state, course_id, {} if preferences is None else preferences)
    require(isinstance(skip, (list, tuple, set, frozenset)) and all(str(k) in tuple("123456") for k in skip),
            "CLOSE_REVIEW_SKIP", "Pause each practice by its number from 1 through 6.")
    current = {str(k): False for k in skip}
    draft["material"] = build_material(state, draft)
    extra = close_supplement(state, course_id, draft, current=current)
    if extra:
        student = get(state, "student", "current", False) or {}
        extra["active"] = sorted(enabled_items(student, course_id, current=current))
        draft["r5i"] = extra
    return deepcopy(draft)


def _closing_page(draft, size, cursor):
    """No server-side cache. Every page rechecks local permissions and both evidence sources."""
    import json
    from t2ag_next.core.digests import digest
    require(size is not None and size > 0, "CLOSE_PAGE", "Supply a positive --page-size.")
    text = json.dumps(draft, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    snapshot = digest(draft)
    start = 0
    if cursor is not None:
        stamp, _, offset = cursor.partition(".")
        require(stamp == snapshot, "CLOSE_SNAPSHOT_CHANGED", "Restart reading with the same options and no cursor.")
        require(offset.isascii() and offset.isdecimal() and len(offset) <= len(str(len(text)))
                and 0 < int(offset) < len(text), "CLOSE_PAGE", "Use the preceding next_cursor.")
        start = int(offset)
    end = min(start + size, len(text))
    return {"ok": True, "read_only": True, "activity_id": draft["activity_id"],
            "source_revision": draft["source_revision"],
            "reading_page": {"snapshot": snapshot, "start": start, "total": len(text), "text": text[start:end],
                             "next_cursor": f"{snapshot}.{end}" if end < len(text) else None}}


def read_close(argv=None):
    """Extended reader for one-time options, without changing registered command signatures."""
    import argparse
    from t2ag_next import service
    close_prepare = argparse.ArgumentParser(description="Read a closing snapshot with temporary options.")
    close_prepare.add_argument("--instance", required=True)
    close_prepare.add_argument("activity")
    close_prepare.add_argument("--skip-r5i", choices=tuple("123456"), action="append", default=[],
                               help="Pause one optional practice for this read. Repeat for more.")
    close_prepare.add_argument("--preference", metavar="NAME=on|off", action="append", default=[],
                               help="Apply an explicit closing preference for this read only.")
    close_prepare.add_argument("--page-size", type=int, help="Read the full snapshot in chunks of this many characters.")
    close_prepare.add_argument("--cursor", help="Continue with the preceding reading_page.next_cursor.")
    args = close_prepare.parse_args(argv)
    overrides = {}
    for item in args.preference:
        name, _, value = item.partition("=")
        require(name not in overrides, "CLOSE_REVIEW_SWITCH", "Give each closing preference once.")
        overrides[name] = value
    draft = service.prepare_close(args.instance, args.activity, skip=args.skip_r5i, preferences=overrides)
    if args.page_size is None and args.cursor is None:
        return draft
    return _closing_page(draft, args.page_size, args.cursor)


if __name__ == "__main__":
    import json
    import sys
    from t2ag_next.core.model import DomainError

    try:
        print(json.dumps(read_close(), ensure_ascii=False, indent=2, allow_nan=False))
    except DomainError as exc:
        print(json.dumps({"ok": False, "code": exc.code, "message": str(exc)}), file=sys.stderr)
        sys.exit(2)
