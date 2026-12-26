"""Course-local, read-only teacher discovery. A pointer never certifies adoption."""
from __future__ import annotations

from copy import copy, deepcopy

from t2ag_next.core.model import get, require
from t2ag_next.domains.compounding import independent_work, running_retests
from t2ag_next.domains.course.episode_evidence import read_episode
from t2ag_next.domains.course.exercise_arrangements import permits_discussion
from t2ag_next.domains.course.knowledge import notes, own_tags
from t2ag_next.domains.experience_terms import term_index, term_view
from t2ag_next.domains.originals import thought_binding
from t2ag_next.domains.reflection_links import _reachable, _thread_nodes, method_assessment
from t2ag_next.domains.support import method_available
from t2ag_next.service.r5i import _project_threads, enabled_items


_ACTORS = {"teacher", "student", "author", "task"}
_STATES = {"planned", "requested", "observed", "reported"}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _pointer(row):
    return {"kind": row["kind"], "id": row["id"], "version": row["version"]}


def _scoped(state, course_id):
    """Resolve actual ownership, never a declared course across another activity."""
    return _thread_nodes(state, course_id)


def _packet(state, course_id, status, reason):
    return {"schema": "t2ag.teacher_experience.v1", "status": status, "reason": reason,
            "course_id": course_id, "revision": state["revision"], "read_only": True,
            "candidates": [], "coverage": {}, "discovery_is_not_use": True,
            "authorization": "agent_attributed; not host authentication"}


def _frames(report, index):
    require(isinstance(report, dict), "EXPERIENCE_REPORT", "Report must be an object.")
    require(all(_text(report.get(key)) for key in ("goal", "decision", "help", "reserved")),
            "EXPERIENCE_REPORT", "Describe the goal, decision, planned help and reserved part.")
    frames = report.get("frames")
    require(isinstance(frames, list) and bool(frames), "EXPERIENCE_REPORT", "Supply at least one related action group.")
    for frame in frames:
        require(isinstance(frame, dict) and isinstance(frame.get("actor"), str) and frame["actor"] in _ACTORS
                and isinstance(frame.get("status"), str) and frame["status"] in _STATES,
                "EXPERIENCE_FRAME", "Identify each group's actor and status.")
        require(_text(frame.get("object")) and _text(frame.get("basis")),
                "EXPERIENCE_FRAME", "Each group needs its object and current basis.")
        for field in ("terms", "absent"):
            values = frame.get(field, [])
            require(isinstance(values, list) and all(isinstance(code, str) and code in index for code in values)
                    and len(values) == len(set(values)), "EXPERIENCE_TERM", "Use distinct known terms.")
        require(not (set(frame.get("terms", [])) & set(frame.get("absent", []))),
                "EXPERIENCE_FRAME", "A term cannot be both present and explicitly absent.")
    for frame in frames:
        require(not (set(_closure(frame.get("terms", []), index)) & set(frame.get("absent", []))),
                "EXPERIENCE_FRAME", "Inferred present terms conflict with explicit absence.")
    return frames


def _closure(codes, index):
    """Alias is course-local equivalence; is_a goes only from child to parent."""
    paths = {code: [] for code in codes if index[code].get("status") == "active"
             and index[code].get("relations_valid", True)}
    pending = list(paths)
    reverse_alias = {}
    for code, term in index.items():
        if term.get("status") != "active" or not term.get("relations_valid", True):
            continue
        for relation in term.get("relations", []):
            if relation.get("kind") == "alias":
                reverse_alias.setdefault(relation.get("target"), []).append(code)
    while pending:
        code = pending.pop()
        term = index[code]
        links = [(r.get("target"), r.get("kind")) for r in term.get("relations", [])
                 if r.get("kind") in {"alias", "is_a"}]
        links.extend((target, "alias") for target in reverse_alias.get(code, []))
        for target, relation in links:
            if target not in index or target in paths:
                continue
            other = index[target]
            if other.get("status") != "active" or not other.get("relations_valid", True):
                continue
            paths[target] = paths[code] + [{"source": code, "target": target, "relation": relation}]
            pending.append(target)
    return paths


def _match(condition, frames, index):
    trials = []
    for number, frame in enumerate(frames):
        if frame["actor"] != condition.get("actor") or frame["status"] != condition.get("status"):
            continue
        paths = _closure(frame.get("terms", []), index)
        absent = set(frame.get("absent", []))
        required, forbidden = condition.get("all", []), condition.get("none", [])
        missing = [code for code in required if code not in paths and code not in absent]
        missing += [code for code in forbidden if code not in absent and code not in paths]
        excluded = [code for code in required if code in absent] + [code for code in forbidden if code in paths]
        relation_clues = [{"source": code, **deepcopy(relation)}
                         for code in frame.get("terms", []) for relation in index[code].get("relations", [])
                         if relation.get("kind") in {"related", "part_of"} and relation.get("target") in required
                         and index[code].get("relations_valid", True)]
        # Matching only a speaker and tense is not a reason to reveal a claim.
        # Keep genuinely incomplete conjunctions, explicit exclusions and known
        # relation clues, but do not turn every unmentioned term into a lead.
        relevant = (set(required + forbidden + condition.get("prefer", [])) & (set(paths) | absent)
                    or relation_clues or set(required) & set(frame.get("terms", [])))
        if not relevant:
            continue
        status = "not_matched" if excluded else "pending" if missing else "matched"
        trials.append({"frame_index": number, "status": status, "missing": missing, "excluded": excluded,
                       "matched": [code for code in required if code in paths],
                       "explicitly_absent": [code for code in forbidden if code in absent],
                       "preferred": [code for code in condition.get("prefer", []) if code in paths],
                       "relation_clues": relation_clues,
                       "paths": {code: paths[code] for code in required if code in paths}})
    return {"status": "matched" if any(t["status"] == "matched" for t in trials) else
            "pending" if any(t["status"] == "pending" for t in trials) else "not_matched", "frames": trials}


def _source_packet(refs, rows):
    result, problems = [], []
    seen = set()
    for number, ref in enumerate(refs):
        identity = ref.get("kind"), ref.get("id")
        if identity in seen:
            continue
        seen.add(identity)
        row = rows.get((ref.get("kind"), ref.get("id")))
        if row is None:
            # Do not disclose identifiers for a source that is no longer visible.
            problems.append("source_unavailable_in_scope")
            continue
        item = {**_pointer(row), "source_index": number, "bound_version": ref.get("version"), "verification": "pointer_only"}
        item["version_changed"] = row["version"] != ref.get("version")
        if item["version_changed"]:
            problems.append("source_version_changed")
        if (row["data"].get("migration_requires_reconciliation") or not method_available(row["data"])
                or row["data"].get("status") in {"retired", "withdrawn", "rejected"}):
            problems.append("source_requires_reconciliation")
        _, structured = _research(row) if row["kind"] == "reflection" else (None, None)
        if structured and structured["experience"].get("status") in {"parked", "withdrawn"}:
            problems.append("source_research_inactive")
        result.append(item)
    return result, problems



def _reviews(data):
    value = data.get("reviews", [])
    return value if isinstance(value, list) else []


def _review_gap(data):
    value = data.get("reviews", [])
    return sum(not isinstance(row, dict) for row in value) if isinstance(value, list) else 1


def _discussion_allowed(state, payload, activity):
    """The learner's current intent is attributed. Only the graded work is stored."""
    declaration = payload["discussion"]
    course_id, aid = payload["course_id"], payload["activity_id"]
    if (payload["purpose"] != "teaching" or payload["mode"] != "explain"
            or activity.get("activity_type") != "exercise" or activity.get("status") != "ongoing"
            or not isinstance(declaration, dict)
            or set(declaration) != {"problem_id", "attempt_id", "review_id", "revision", "basis"}
            or not all(_text(declaration[k]) for k in ("problem_id", "attempt_id", "review_id"))
            or type(declaration["revision"]) is not int or declaration["revision"] != state["revision"]
            or declaration["basis"] not in ("learner_requested", "agreed_explanation")
            or any(running_retests(state["objects"].values(), course_id))):
        return False

    pid, attempt_id, review_id = declaration["problem_id"], declaration["attempt_id"], declaration["review_id"]
    exercise = get(state, "exercise", aid, False) or {}
    if (exercise.get("course_id") != course_id or exercise.get("activity_id") != aid
            or pid not in exercise.get("problems", {}) or review_id not in exercise.get("review_ids", [])):
        return False
    # Submissions are appended in order. A retry on this problem immediately
    # displaces its earlier grade, even before the retry receives a grade.
    for identity in reversed(exercise.get("attempt_ids", [])):
        attempt = get(state, "attempt", identity, False)
        if not attempt or attempt.get("activity_id") != aid:
            return False
        answer = next((a for a in attempt.get("answers", []) if a.get("problem_id") == pid), None)
        if answer:
            if identity != attempt_id or not (_text(answer.get("text")) or answer.get("blob_refs")):
                return False
            break
    else:
        return False

    review = get(state, "review", review_id, False) or {}
    criterion_id = attempt.get("criterion_id")
    if (attempt.get("exam_id") or review.get("attempt_id") != attempt_id or not _text(criterion_id)
            or (attempt.get("student") or {}).get("role") != "student"
            or (review.get("teacher") or {}).get("role") not in ("teacher", "system")
            or review.get("criterion_id") != criterion_id
            or any(row["kind"] == "review" and row["data"].get("supersedes") == review_id
                   for row in state["objects"].values())):
        return False
    # A later criterion may apply to a different set of questions.
    criterion = get(state, "criterion", criterion_id, False) or {}
    if not (criterion.get("target_kind") == "exercise" and criterion.get("target_id") == aid
            and pid in criterion.get("problem_ids", [])
            and not any(data.get("history_only") or data.get("migration_requires_reconciliation")
                        for data in (activity, exercise, attempt, review, criterion))
            and any(r.get("problem_id") == pid and r.get("verdict") in ("correct", "incorrect", "partial", "uncertain")
                    and type(r.get("score")) in (int, float) for r in review.get("ratings", []))):
        return False
    # A retained rating can still be withdrawn or conflict with another live judgment.
    episode = {"kind": "attempt", "id": attempt_id, "problem_id": pid}
    assessment = read_episode(state, episode)["assessment"] or {}
    # A current declaration cannot displace a step still reserved for the learner.
    return bool(assessment.get("effective") and assessment["judgment_ref"]["id"] == review_id
                and permits_discussion(state, aid, attempt_id, pid, assessment))


def _discussion_history(rows, aid):
    """Exclude the entire active exercise and judgments derived from it.

    A pointer opens an object, so check all its citations, including older
    reviews and links that do not propagate ordinary grade corrections.
    """
    restricted = {("activity", aid), ("exercise", aid)}
    dependents = {}
    for target, row in rows.items():
        data = row["data"]
        if data.get("activity_id") == aid:
            restricted.add(target)
        if row["kind"] not in ("reflection", "thought"):
            continue
        # Course-level thoughts can still quote an answer from the current exercise.
        original = thought_binding(data) if row["kind"] == "thought" else None
        for record in [data, *_reviews(data)]:
            if not isinstance(record, dict):
                continue
            groups = [record.get("source_refs"), record.get("evidence")]
            if record is data and original is not None:
                groups.append([original])
            for refs in groups:
                if not isinstance(refs, list):
                    continue
                for ref in refs:
                    if not isinstance(ref, dict):
                        continue
                    source = ref.get("kind"), ref.get("id")
                    if not all(map(_text, source)) or source not in rows:
                        restricted.add(target)
                    else:
                        dependents.setdefault(source, set()).add(target)
    hidden = _reachable(restricted, dependents)
    return {key: row for key, row in rows.items() if key not in hidden}


def _keywords(row, keywords, tags):
    """Corrections are searched before the older summary; snippets are pointers."""
    data = row["data"]
    fields = []
    for n, review in reversed(list(enumerate(_reviews(data)))):
        if not isinstance(review, dict):
            continue
        fields.append((["reviews", n, "observation"], review.get("observation", "")))
        experience = review.get("experience")
        if isinstance(experience, dict):
            fields.extend((["reviews", n, "experience", key], experience.get(key, ""))
                          for key in ("question", "claim", "limits", "alternative", "revisit", "help_order"))
    fields.extend(([key], data.get(key, "")) for key in ("body", "original_body", "title"))
    fields.extend((["effective_tags", tag], tag) for tag in tags)
    return [{"keyword": word, "path": path} for word in keywords for path, value in fields
            if isinstance(value, str) and word.casefold() in value.casefold()]


def _research(row):
    reviews = _reviews(row["data"])
    found = [(n, review) for n, review in enumerate(reviews) if isinstance(review, dict) and isinstance(review.get("experience"), dict)]
    return found[-1] if found else (None, None)


def _correction(state, payload, rows, result):
    targets = payload.get("target_refs")
    require(isinstance(targets, list) and bool(targets), "EXPERIENCE_TARGET", "Correction requires explicit source targets.")
    seen = set()
    malformed = 0
    for target in targets:
        require(isinstance(target, dict) and set(target) == {"kind", "id"}
                and _text(target.get("kind")) and _text(target.get("id")),
                "EXPERIENCE_TARGET", "Use kind/id source targets.")
        identity = target["kind"], target["id"]
        if identity not in rows:
            return _packet(state, payload["course_id"], "blocked", "target_unavailable_in_course")
        if identity in seen:
            continue
        seen.add(identity)
        row = rows[identity]
        reviews = _reviews(row["data"])
        malformed += _review_gap(row["data"])
        result["candidates"].append({**_pointer(row), "match": "targeted_correction", "recommendation": False,
            "verification": "pointer_only", "inspect": ["inspect", *identity],
            "corrections": [{**_pointer(row), "review_index": n, "path": ["reviews", n]}
                            for n, old in enumerate(reviews) if isinstance(old, dict)],
            "help_order": "unknown; inspect original event sequence", "source_event": _pointer(row)})
    result["status"], result["reason"] = ("partial" if malformed else "complete"), "targeted_correction_only"
    result["coverage"] = {"target_count": len(seen), "other_materials_searched": False, "malformed_legacy_reviews": malformed}
    return result


def query_experience(state, payload):
    """Match reported actions against all eligible conditions before presenting results.

    Current authorization is an attributed declaration, never a grant overriding
    saved restrictions. No writes, feedback consumption or background work occur.
    """
    require(isinstance(payload, dict), "EXPERIENCE_QUERY", "Query must be an object.")
    course_id = payload.get("course_id")
    require(_text(course_id), "EXPERIENCE_QUERY", "Select one course.")
    purpose, mode = payload.get("purpose"), payload.get("mode")
    require(isinstance(purpose, str) and purpose in {"teaching", "research", "correction"}, "EXPERIENCE_PURPOSE", "Select a supported query purpose.")
    require(isinstance(mode, str) and mode in {"explain", "hint", "check", "pause", "independent", "refuse", "position_only", "research", "correction"},
            "EXPERIENCE_MODE", "Select a supported current mode.")
    result = _packet(state, course_id, "blocked", "not_authorized")
    if payload.get("authorized") is not True:
        return result
    if mode in {"pause", "independent", "refuse", "position_only", "check"}:
        result.update(status="skipped", reason={"pause": "paused", "independent": "independent_work", "refuse": "history_refused",
                      "position_only": "position_only", "check": "self_contained_check"}[mode])
        return result
    require((purpose == "correction") == (mode == "correction") and (purpose == "research") == (mode == "research"),
            "EXPERIENCE_MODE", "Purpose and current mode must agree.")
    course = get(state, "course", course_id)
    if course.get("paused") or course.get("status") == "paused" or course.get("retired"):
        result["reason"] = "course_unavailable"
        return result
    switches = payload.get("switches", {})
    require(isinstance(switches, dict) and all(isinstance(k, str) and k in "123456" and len(k) == 1
            and type(v) is bool for k, v in switches.items()),
            "EXPERIENCE_SWITCH", "Current switches use the six numbered boolean values.")
    active = enabled_items(get(state, "student", "current", False) or {}, course_id, current=switches)
    if purpose != "correction" and ("5" if purpose == "teaching" else "3") not in active:
        result["reason"] = "optional_study_disabled"
        return result
    report = payload.get("report")
    if purpose != "correction" and report is None:
        result.update(status="unreported", reason="next_step_not_reported")
        return result
    current = course.get("current_activity_id")
    requested = payload.get("activity_id")
    if requested is not None:
        require(_text(requested), "EXPERIENCE_QUERY", "Activity identity must be text.")
        if current and current != requested:
            result["reason"] = "current_activity_mismatch"
            return result
        activity = get(state, "activity", requested, False)
        if not activity or activity.get("course_id") != course_id:
            result["reason"] = "activity_unavailable_in_course"
            return result
    if current:
        activity = get(state, "activity", current, False)
        if not activity or activity.get("course_id") != course_id:
            result["reason"] = "current_activity_unavailable"
            return result
        if (get(state, "cursor", current, False) or {}).get("waiting_for") in {"thinking", "paused"}:
            result["reason"] = "saved_wait"
            return result
    discussion = "discussion" in payload
    if discussion:
        if (not current or requested != current or course.get("status") != "ongoing"
                or not _discussion_allowed(state, payload, activity)):
            result["reason"] = "independent_work"
            return result
        result["discussion_scope"] = {**payload["discussion"], "activity_id": current, "single_decision": True}
    elif independent_work(state, course_id):
        result["reason"] = "independent_work"
        return result
    if purpose == "correction":
        targets = payload.get("target_refs")
        require(isinstance(targets, list) and bool(targets), "EXPERIENCE_TARGET", "Correction requires explicit source targets.")
        subset = {f"course/{course_id}": state["objects"][f"course/{course_id}"]}
        for target in targets:
            require(isinstance(target, dict) and set(target) == {"kind", "id"} and all(_text(v) for v in target.values()),
                    "EXPERIENCE_TARGET", "Use kind/id source targets.")
            key = f'{target["kind"]}/{target["id"]}'
            row = state["objects"].get(key)
            if row:
                subset[key] = row
                aid = row["data"].get("activity_id")
                if aid and f"activity/{aid}" in state["objects"]:
                    subset[f"activity/{aid}"] = state["objects"][f"activity/{aid}"]
        return _correction(state, payload, _scoped({"objects": subset}, course_id), result)
    rows = _scoped(state, course_id)
    # Course-specific relations can reveal examples and their rationale.
    # Discuss with the same general vocabulary visible during exercise work.
    index = term_view(state)["terms"] if discussion else term_index(state, course_id)
    frames = _frames(report, index)
    report_term_recheck = sorted({code for frame in frames for code in frame.get("terms", [])
                                 if index[code].get("status") != "active" or not index[code].get("relations_valid", True)})
    keywords = payload.get("keywords", [])
    require(isinstance(keywords, list) and all(_text(k) for k in keywords), "EXPERIENCE_KEYWORDS", "Keywords must be text clues.")
    if discussion:
        keywords = []
    counts = {"conditions_evaluated": 0, "structured_records": 0, "legacy_unclassified": 0,
              "pending_records": 0, "inactive_records": 0, "records_checked": 0, "malformed_legacy_reviews": 0}
    effective_tags = {identity: own_tags(row["kind"], row["data"]) for identity, row in rows.items()} if keywords else {}
    for _, note in notes(state, course_id) if keywords else ():
        target = note.get("target", {})
        identity = target.get("kind"), target.get("id")
        if identity not in effective_tags or note.get("type") not in {"tag", "untag"}:
            continue
        tags = note.get("tags", [])
        if note["type"] == "tag":
            effective_tags[identity] = list(dict.fromkeys(effective_tags[identity] + tags))
        else:
            effective_tags[identity] = [tag for tag in effective_tags[identity] if tag not in tags]
    # A stored feedback original is not a second, ungoverned reminder channel.
    feedback_ids = {review["experience"].get("feedback_id") for row in rows.values() if row["kind"] == "reflection"
                    for review in _reviews(row["data"])
                    if isinstance(review, dict) and isinstance(review.get("experience"), dict)
                    and review["experience"].get("schema") == 1
                    and review["experience"].get("feedback_scope") == "similar_decision"
                    and _text(review["experience"].get("feedback_id"))}
    if discussion:
        # Even an excluded judgment can identify a protected feedback original.
        rows = _discussion_history(rows, current)
        # Keep the journal lookup that verifies ordinary review positions, but
        # constrain all subsequent original, method and vocabulary checks to
        # the history admitted for this one discussion.
        history_objects = {f"{kind}/{identity}": row for (kind, identity), row in rows.items()}
        history_objects[f"course/{course_id}"] = state["objects"][f"course/{course_id}"]
        state = copy(state)
        state["objects"] = history_objects
    # Resolve originals only after excluding current exercise material and its dependents.
    graph = _project_threads(state, rows, None)
    omitted = {(item["target"]["kind"], item["target"]["id"]) for item in graph.get("omitted_dependencies", [])}
    pending_by_record = {}
    for pointer in graph.get("recheck", []):
        identity = pointer["kind"], pointer["id"]
        pending_by_record[identity] = {"dependency_omitted" if identity in omitted else "dependency_requires_review"}
    for identity, row in sorted(rows.items()):
        if row["kind"] not in {"reflection", "thought"}:
            continue
        counts["records_checked"] += 1
        counts["malformed_legacy_reviews"] += _review_gap(row["data"])
        review_index, review = _research(row) if row["kind"] == "reflection" else (None, None)
        clues = _keywords(row, keywords, effective_tags[identity]) if keywords else []
        if review is None:
            counts["legacy_unclassified"] += 1
            if purpose == "teaching" and row["kind"] == "thought" and row["id"] in feedback_ids:
                continue
            if clues or purpose == "research":
                result["candidates"].append({**_pointer(row), "match": "text_clue" if clues else "unclassified",
                    "recommendation": False, "clues": clues, "verification": "pointer_only",
                    "inspect": ["inspect", *identity], "corrections": [{**_pointer(row), "review_index": n}
                    for n, old in enumerate(_reviews(row["data"])) if isinstance(old, dict)],
                    "help_order": "unknown; inspect original event sequence", "source_event": _pointer(row)})
            continue
        counts["structured_records"] += 1
        experience = review["experience"]
        conditions = experience.get("conditions", [])
        trials = []
        stale = []
        for code, number in experience.get("term_versions", {}).items():
            term = index.get(code)
            if not term or term.get("status") != "active" or term.get("version") != number or not term.get("relations_valid", True):
                stale.append("term_definition_changed")
        if (experience.get("schema") != 1 or experience.get("vocab_version") != 1
                or not isinstance(experience.get("term_versions"), dict)):
            stale.append("condition_definition_unverified")
        if not conditions:
            counts["legacy_unclassified"] += 1
        for n, condition in enumerate(conditions):
            counts["conditions_evaluated"] += 1
            used = condition.get("all", []) + condition.get("none", []) + condition.get("prefer", [])
            if (not condition.get("all") or any(code not in index for code in used)
                    or any(code not in experience.get("term_versions", {}) for code in used)):
                stale.append("condition_definition_unverified")
                continue
            trials.append({"condition_index": n, **_match(condition, frames, index)})
        refs, source_problems = _source_packet(review.get("source_refs", []), rows)
        if discussion and not refs:
            source_problems.append("source_unavailable_in_scope")
        stale.extend(source_problems)
        reviews = _reviews(row["data"])
        if review_index != len(reviews) - 1:
            stale.append("later_correction_requires_review")
        stale.extend(pending_by_record.get(identity, ()))
        if not method_available(row["data"]) or row["data"].get("migration_requires_reconciliation"):
            stale.append("record_requires_reconciliation")
        stale.extend(method_assessment(state, row["kind"], row["id"], restricted=discussion)["pending_reasons"])
        matched = any(t["status"] == "matched" for t in trials)
        inactive = experience.get("status") in {"parked", "withdrawn"}
        cited_feedback = {p["id"] for p in refs if p["kind"] == "thought" and p["id"] in feedback_ids}
        allowed_feedback = (purpose == "teaching" and "5" in active and "6" in active and matched
                            and not stale and not inactive and experience.get("feedback_scope") == "similar_decision")
        if purpose == "teaching" and cited_feedback and (not allowed_feedback or cited_feedback != {experience.get("feedback_id")}):
            stale.append("feedback_not_authorized_for_current_decision")
        if inactive:
            stale.append("research_inactive")
        if stale:
            pending_by_record[identity] = set(stale)
        if inactive:
            counts["inactive_records"] += 1
        matched = any(t["status"] == "matched" for t in trials)
        pending = any(t["status"] == "pending" for t in trials)
        if not (matched or pending or clues or purpose == "research"):
            continue
        recommendation = matched and not stale and not inactive
        candidate = {**_pointer(row), "review_index": review_index, "match": "condition" if matched else
                     "pending_condition" if pending else "text_clue" if clues else "research_inventory",
                     "recommendation": recommendation, "research_status": experience.get("status"),
                     "condition_version": {**_pointer(row), "review_index": review_index},
                     "conditions": trials, "clues": clues, "pending_reasons": sorted(set(stale)),
                     "claim": experience.get("claim"), "limits": experience.get("limits"),
                     "source_refs": refs, "verification": "pointer_only", "inspect": ["inspect", *identity],
                     "evidence_for": [deepcopy(p) for p in refs if p["source_index"] in experience.get("evidence_for", [])],
                     "evidence_against": [deepcopy(p) for p in refs if p["source_index"] in experience.get("evidence_against", [])],
                     "help_order": {"status": "reported_not_verified", "description": experience["help_order"]}
                     if experience.get("help_order") else {"status": "unknown"},
                     "corrections": [{**_pointer(row), "review_index": n} for n in range(review_index + 1, len(reviews))],
                     "source_events": [deepcopy(p) for p in refs],
                     "deduplication": "object pointers grouped; event identity across different records remains unverified"}
        result["candidates"].append(candidate)
    dependents = {}
    for edge in graph.get("edges", []):
        if edge["relation"] == "needs":
            source, target = edge["source"], edge["target"]
            dependents.setdefault((source["kind"], source["id"]), set()).add((target["kind"], target["id"]))
    pending = list(pending_by_record)
    while pending:
        for target in dependents.get(pending.pop(), ()):
            if target not in pending_by_record:
                pending_by_record[target] = {"dependency_requires_review"}
                pending.append(target)
            else:
                pending_by_record[target].add("dependency_requires_review")
    counts["pending_records"] = len(pending_by_record)
    # Visibility is a separate closure from general staleness. A dependent
    # already pending for another reason must still inherit this restriction.
    restricted = {identity for identity, reasons in pending_by_record.items()
                  if "source_unavailable_in_scope" in reasons}
    pending_restrictions = list(restricted)
    while pending_restrictions:
        for target in dependents.get(pending_restrictions.pop(), ()):
            if target not in restricted:
                restricted.add(target)
                pending_restrictions.append(target)
    feedback = {}
    for candidate in result["candidates"]:
        identity = candidate["kind"], candidate["id"]
        if identity in pending_by_record:
            candidate["pending_reasons"] = sorted(pending_by_record[identity])
            candidate["recommendation"] = False
        if identity in restricted or (purpose == "teaching" and (identity in pending_by_record or candidate.get("research_status") in {"parked", "withdrawn"})):
            # Retain only the position needed to inspect a relevant old result.
            for name in ("claim", "limits", "help_order", "evidence_for", "evidence_against", "source_events", "source_refs"):
                candidate.pop(name, None)
        if "review_index" not in candidate:
            continue
        row = rows[identity]
        experience = row["data"]["reviews"][candidate["review_index"]]["experience"]
        feedback_id = experience.get("feedback_id")
        original = rows.get(("thought", feedback_id))
        if purpose == "teaching" and "5" in active and candidate["recommendation"] and "6" in active and experience.get("feedback_scope") == "similar_decision" and original:
            provenance = original["data"].get("provenance", {})
            if provenance.get("role") == "student" and any(p["kind"] == "thought" and p["id"] == feedback_id for p in candidate.get("source_refs", [])):
                grouped = feedback.setdefault(feedback_id, {**_pointer(original), "verification": "pointer_only", "via": [],
                    "meaning": "One contextual reminder for this decision; no long-term preference or effect claim."})
                grouped["via"].append(_pointer(row))
    result["feedback_reminders"] = list(feedback.values())
    pending_conditions = {(c["kind"], c["id"]) for c in result["candidates"] if c["match"] == "pending_condition"}
    if discussion:
        # A withheld partial match still counts as unresolved. A stale record
        # with an incomplete condition is a single pending judgment.
        counts["pending_records"] = len(pending_by_record.keys() | pending_conditions)
        # Keep the exact historical judgment and its evidence addressable.
        # Unstructured prose may itself include material for another problem.
        result["candidates"] = [
            {**_pointer(c), "review_index": c["review_index"], "match": "condition", "recommendation": True,
             "conditions": [t for t in c["conditions"] if t["status"] == "matched"],
             "source_refs": c["source_refs"], "verification": "pointer_only"}
            for c in result["candidates"] if c["recommendation"]]
    # Distinct source objects can contain the same utterance: never report these
    # pointer counts as independent attempts or independent supporting events.
    result["coverage"] = {**counts, "all_scoped_conditions_evaluated": True,
        "report_terms_requiring_review": report_term_recheck,
        "free_text_exhaustive": False, "unclassified_without_clues_may_be_missed": True,
        "out_of_scope": "not searched; no counts disclosed", "not_expanded": "original bodies and linked activity content"}
    gap = (counts["legacy_unclassified"] or counts["malformed_legacy_reviews"] or counts["pending_records"]
           or pending_conditions or report_term_recheck)
    result.update(status="partial" if gap else "complete", reason="coverage_gaps" if gap else
                  "conditions_matched" if any(c["recommendation"] for c in result["candidates"]) else "no_condition_matched")
    return result
