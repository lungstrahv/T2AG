"""Scoped, read-only compounding cues; discovery never certifies use or mastery."""
from __future__ import annotations

from copy import deepcopy

from t2ag_next.domains import support
from t2ag_next.domains.course import episode_evidence as episode_evidence
from t2ag_next.core.model import get, require


DEFAULT_LIMIT = 6
TEXT_LIMIT = 240


def _refs(values):
    return [deepcopy(row) if 'anchor_kind' in row else {k: deepcopy(row[k]) for k in ('kind', 'id', 'version') if k in row}
            for row in values if isinstance(row, dict) and (row.get('anchor_kind') and row.get('anchor_id') or row.get('kind') and row.get('id'))]


def running_retests(entities, course_id):
    """A saved future or paused plan is a reminder, not an active test."""
    for entity in entities:
        if (entity['kind'] == 'retest_plan' and entity['data'].get('course_id') == course_id
                and (entity['data'].get('execution') or {}).get('status') == 'running'):
            yield entity['id']


def _independent_state(state, course_id, touch):
    owner = get(state, "course", course_id) if course_id else {}
    objects = {(e["kind"], e["id"]): e for e in state["objects"].values()}
    aid = owner.get("current_activity_id") if course_id else None
    activity = objects.get(("activity", aid), {}).get("data", {})
    ongoing = aid and activity.get("status") in {"ongoing", "pending_close"}
    independent = bool(ongoing and activity.get("activity_type") in {"exercise", "exam"})
    if ongoing and activity.get("activity_type") == "lesson" and ("exercise", aid) in objects:
        carrier = objects["exercise", aid]["data"]
        touch("exercise", aid)
        reviews = []
        for identity in carrier.get("review_ids", []):
            touch("review", identity)
            review = objects.get(("review", identity), {}).get("data", {})
            if not review.get("history_only") and not review.get("migration_requires_reconciliation"):
                reviews.append((identity, review))
        superseded = {review.get("supersedes") for _, review in reviews}
        completed_problems, reviewed_attempts = set(), set()
        for identity, review in reviews:
            if identity in superseded:
                continue
            attempt_id = review.get("attempt_id")
            touch("attempt", attempt_id)
            attempt = objects.get(("attempt", attempt_id), {}).get("data", {})
            if attempt.get("activity_id") == aid and not attempt.get("history_only") and not attempt.get("migration_requires_reconciliation"):
                reviewed_attempts.add(attempt_id)
                completed_problems.update(row.get("problem_id") for row in review.get("ratings", []))
        independent = bool(set(carrier.get("problems", {})) - completed_problems
                           or set(carrier.get("attempt_ids", [])) - reviewed_attempts)
    for identity in running_retests(objects.values(), course_id):
        touch('retest_plan', identity)
        independent = True
    return independent


def independent_work(state, course_id):
    """Read only task/evidence state; never discover methods or return content."""
    return _independent_state(state, course_id, lambda kind, identity: None)


def recovery(state, *, course_id=None, reading_id=None, limit=DEFAULT_LIMIT):
    """Use one existing snapshot. Selection is by explicit ownership, not keywords."""
    require(bool(course_id) != bool(reading_id), "METHOD_SCOPE", "Select exactly one course or reading activity.")
    require(limit is None or type(limit) is int and limit > 0, "CONTEXT_LIMIT", "Use a positive limit or full expansion.")
    scope_kind, scope_id = ("course", course_id) if course_id else ("reading", reading_id)
    owner = get(state, scope_kind, scope_id)
    # Scanning values does not register every unrelated object as a dependency.
    objects = {(e["kind"], e["id"]): e for e in state["objects"].values()}
    selected = {(scope_kind, scope_id)}

    def touch(kind, identity):
        if (kind, identity) in objects:
            selected.add((kind, identity))

    def same_scope(data):
        if reading_id:
            return data.get("reading_id") == reading_id and not data.get("course_id") and not data.get("activity_id")
        if data.get("reading_id"):
            return False
        activity = objects.get(("activity", data.get("activity_id")), {}).get("data", {})
        declared, actual = data.get("course_id"), activity.get("course_id")
        if declared and actual and declared != actual:
            return False
        return (declared or actual) == course_id

    retest_objects = [e for e in objects.values() if course_id and e["kind"] == "retest_plan"
                      and e["data"].get("course_id") == course_id and e["data"].get("status") in {"pending", "paused"}]
    aid = owner.get("current_activity_id") if course_id else None
    independent = _independent_state(state, course_id, touch)
    suppressed = independent
    if aid:
        touch("activity", aid)
    if independent and ("exercise", aid) in objects:
        touch("exercise", aid)
    expansion = ["compounding", scope_kind, scope_id, "--full"]

    def text_fields(row, source, names):
        if suppressed:
            return
        for name in names:
            value = source.get(name)
            if isinstance(value, str) and value:
                row[name] = value if limit is None else value[:TEXT_LIMIT]
                if row[name] != value:
                    row.setdefault("truncated_fields", []).append(name)

    def reference_fields(row, source):
        refs = _refs(source.get("source_refs", []))
        row["source_refs"] = refs if limit is None else refs[:DEFAULT_LIMIT]
        row["source_ref_count"] = len(refs)
        row["source_refs_omitted"] = len(refs) - len(row["source_refs"])

    def packet(rows):
        chosen = rows if limit is None else rows[:limit]
        for row in chosen:
            touch(*row["inspect"])
            if row.get("activity_id"):
                touch("activity", row["activity_id"])
            if row.get("method_kind") and row.get("method_id"):
                touch(row["method_kind"], row["method_id"])
            if row.get("latest_feedback"):
                touch("method_feedback", row["latest_feedback"]["id"])
        return {"items": chosen, "total": len(rows), "omitted": len(rows)-len(chosen), "more": expansion}

    methods = []
    discovered = support.discover_methods(state, course_id=course_id, reading_id=reading_id)
    discovered_ids = {(row["kind"], row["id"]) for row in discovered}
    discovered.sort(key=lambda row: (row["method_scope"]["kind"] == "global", row["kind"], row["id"]))
    for method in discovered:
        row = {k: deepcopy(method[k]) for k in ("id", "kind", "status", "method_status", "confirmation_status", "course_id", "reading_id", "scope", "method_scope", "inspect") if k in method}
        usable = method["kind"] != "keystone" or method.get("confirmation_status") == "student_confirmed"
        row.update(available_for_use=usable, discovery_is_not_consumption=True,
                   interpretation="Recorded candidate or attributed observation; not a factual learner label or certified mastery.")
        if not usable:
            row["unavailable_reason"] = "keystone_requires_confirmation"
        else:
            text_fields(row, method, ("title", "body", "claim", "testable_prediction", "next_probe"))
            training = method.get("method") if isinstance(method.get("method"), dict) else method
            text_fields(row, training, ("trigger", "stop_signal", "replacement_action", "training_plan", "next_probe"))
            if not any(row.get(k) for k in ("trigger", "replacement_action", "next_probe")):
                row["cue_status"] = "inspect_original; structured_training_not_recorded" if not suppressed else "withheld_during_independent_work"
        methods.append(row)

    feedback = {}
    for entity in objects.values():
        if entity["kind"] == "method_feedback" and same_scope(entity["data"]):
            feedback.setdefault(entity["data"].get("method_use_id"), []).append(entity)
    uses, calibration = [], []
    use_objects = sorted((e for e in objects.values() if e["kind"] == "method_use" and same_scope(e["data"])),
                         key=lambda e: (e["data"].get("created_revision", e["version"]), e["id"]), reverse=True)
    for entity in use_objects:
        data, identity = entity["data"], entity["id"]
        row = {"id": identity, "kind": "method_use", "inspect": ["method_use", identity]}
        row.update({k: deepcopy(data[k]) for k in ("method_kind", "method_id", "method_version", "activity_id", "course_id", "reading_id") if k in data})
        method = objects.get((data.get("method_kind"), data.get("method_id")), {}).get("data")
        row["method_available_now"] = bool(method and (data.get("method_kind"), data.get("method_id")) in discovered_ids and support.method_available(method)
            and (data.get("method_kind") != "keystone" or method.get("confirmation_status") == "student_confirmed"))
        reference_fields(row, data)
        row["source_refs_status"] = "recorded" if row["source_refs"] else "unknown_legacy_or_not_recorded"
        text_fields(row, data, ("effect", "next_probe"))
        if not row["method_available_now"] and "next_probe" in row:
            row.pop("next_probe")
            row["next_probe_withheld"] = "method_unavailable; inspect historical record"
        actual = sorted(feedback.get(identity, []), key=lambda e: (e["data"].get("created_revision", e["version"]), e["id"]))
        row["feedback_count"] = len(actual)
        outcome = None
        if actual:
            latest, latest_data = actual[-1], actual[-1]["data"]
            outcome = latest_data.get("outcome")
            summary = {"id": latest["id"], "outcome": outcome,
                       "inspect": ["method_feedback", latest["id"]], "evidence_semantics_verified": False}
            if latest_data.get('episode_refs') and not suppressed:
                summary['current_evidence'] = []
                for episode in latest_data['episode_refs']:
                    observed = episode_evidence.read_episode(state, episode)
                    vector = observed['effective_vector']
                    summary['current_evidence'].append({'episode': deepcopy(episode), 'independent': observed['independent'],
                                                        'verdict': vector['result']['verdict'] if vector else None,
                                                        'pending': observed['pending']})
            if not suppressed and method and data.get('method_kind') == 'pattern' and method.get('method_status') in {'reinforced', 'automatic'} and method.get('method_definition_version'):
                from t2ag_next.domains.planning import _method_witnesses

                review = (method.get('method_reviews') or [{}])[-1]
                summary['current_review_support'] = bool(_method_witnesses(state, method, method['method_status'], review.get('goal'),
                                                                          identity=data.get('method_id')))
            reference_fields(summary, latest_data)
            text_fields(summary, latest_data, ("observation", "next_probe"))
            if not row["method_available_now"] and "next_probe" in summary:
                summary.pop("next_probe")
                summary["next_probe_withheld"] = "method_unavailable; inspect historical record"
            row["latest_feedback"] = summary
        row["calibration_state"] = {"supported": "observed_support", "contradicted": "review_needed", "uncertain": "uncertain"}.get(outcome, "awaiting_evidence")
        row["automatic_status_change"] = False
        uses.append(row)
        if outcome != "supported":
            calibration.append(deepcopy(row))
    # Old unresolved applications must not disappear behind repeated recent uses.
    calibration.reverse()

    retests = []
    if course_id:
        for entity in sorted(retest_objects, key=lambda e: (e["version"], e["id"]), reverse=True):
            data = entity["data"]
            settled = {row.get("slot_index") for row in data.get("results", [])}
            retests.append({"kind": "retest_plan", "id": entity["id"], "status": data["status"],
                            "unfinished_slot_count": sum(i not in settled for i in range(len(data.get("slots", [])))),
                            "inspect": ["retest_plan", entity["id"]], "next_entry": ["action", "retest.resume" if data["status"] == "paused" else "retest.result"]})
        mistakes = [e for e in objects.values() if e["kind"] == "mistake" and e["data"].get("course_id") == course_id
                    and e["data"].get("status") in {"active", "aged", "maintenance"}]
        mistakes.sort(key=lambda e: (not bool(e["data"].get("pending_settlement")), {"active": 0, "aged": 1, "maintenance": 2}[e["data"]["status"]], e["id"]))
        for entity in mistakes:
            data = entity["data"]
            last = data.get("retests", [])[-1] if data.get("retests") else {}
            retests.append({"kind": "mistake", "id": entity["id"], "status": data["status"],
                            "pending_settlement": bool(data.get("pending_settlement")),
                            "requires_reconciliation": bool(data.get("migration_requires_reconciliation")),
                            "last_retest_at": last.get("happened_at"), "last_result": last.get("result"),
                            "due": "not_evaluated", "inspect": ["mistake", entity["id"]],
                            "next_entry": ["action", "retest.plan"], "meaning": "Reminder only; spacing, source safety and permission remain enforced by the actual action."})
    project_evidence = []
    candidates = sorted((e for e in objects.values() if e["kind"] == "milestone" and e["data"].get("course_id") == course_id
                         and e["data"].get("assessment")), key=lambda item: (item["version"], item["id"]), reverse=True)
    for entity in candidates[:limit]:
        episode = {"kind": "milestone", "id": entity["id"]}
        current = episode_evidence.read_episode(state, episode)
        vector = current["effective_vector"] or {}
        project_evidence.append({"episode": episode, "inspect": ["milestone", entity["id"]],
            "verdict": vector.get("result", {}).get("verdict"), "independent": current["independent"],
            "help_coverage": vector.get("help", {}).get("coverage", "unknown"), "pending": current["pending"]})
        selected.add(("milestone", entity["id"]))
    result = {"schema": "t2ag.compounding.v1", "revision": state["revision"], "scope": {"kind": scope_kind, "id": scope_id},
              "project_evidence": project_evidence,
              "read_only": True, "selection_basis": "explicit_scope_and_evidence_links", "discovery_is_not_consumption": True,
              "cue_policy": "pointers_only_during_independent_work" if suppressed else "actionable_candidates",
              "learning_gate_changed": False, "expansion": expansion,
              "methods": packet(methods), "uses": packet(uses), "calibration": packet(calibration), "retests": packet(retests)}
    for kind, identity in selected:
        get(state, kind, identity)
    result["versions"] = {f"{kind}/{identity}": objects[kind, identity]["version"] for kind, identity in sorted(selected)}
    return result


DOMAIN_DECLARATION = {
    "kinds": {"keystone", "method_feedback", "method_use", "pattern", "reflection", "thought"},
    "checks": {
        "domain_references": {"keystone", "method_feedback", "method_use", "pattern", "reflection"},
    },
}
