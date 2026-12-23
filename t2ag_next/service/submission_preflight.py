"""Read-only ordered submission diagnostics; never a receipt or permission.

Named dependencies come from the same snapshot used for the simulation. A
matching source_revision explicitly binds omitted versions to that snapshot;
without it, suggestions are returned for the caller to verify, not adopted.
The committing journal still owns locks, collection checks, assets and replay.
"""
from copy import deepcopy

from t2ag_next.core.journal import Journal, _ReadObjects, _canonical
from t2ag_next.core.model import DomainError, key, require
from .execute import dispatch
from .registry import ACTION_OWNERS


# These are input diagnostics for the affected public entry points, not a
# second domain validator. Remaining semantic conditions run through dispatch.
_REQUIRED = {
    "session.start": ("session_id", "activity_id"),
    "scan.record": ("scan_id", "session_id", "scope_id", "deliveries"),
    "retest.plan": ("plan_id", "as_of"),
    "attempt.submit": ("attempt_id", "activity_id"),
    "review.record": ("review_id", "attempt_id", "criterion_id", "ratings"),
    "attempt.receive": ("activity_id", "message_id", "submitted_at", "fragments"),
}
_ALLOWED = frozenset({
    "student.update", "activity.create", "activity.start", "session.start", "session.class.bind",
    "page.register", "scope.create", "block.create", "criterion.create", "lessonmap.create",
    "preparation.create", "lesson.prepare_next", "scan.record", "session.opening",
    "ticket.issue", "block.present", "exercise.configure", "problem.add", "exercise.sequence",
    "retest.plan", "retest.decide", "retest.problem.prepare", "retest.problem.present",
    "retest.execution.start", "retest.execution.end",
    "attempt.receive", "attempt.submit", "review.record",
})
_DELIVERY_FIELDS = ("page_id", "form", "host_reference", "session_id",
                    "source_document_sha256", "printed_page_label")


def _missing(payload, names, path):
    return [{"code": "MISSING_FIELD", "field": f"{path}.{name}",
             "message": f"Required field: {name}"} for name in names
            if name not in payload or payload[name] is None or payload[name] == ""]


def _required(action, payload):
    if action == "retest.plan":
        return (("plan_id", "course_id", "group_id", "goals", "as_of")
                if "goals" in payload or "group_id" in payload
                else ("plan_id", "session_id", "as_of", "seed"))
    if action == "attempt.submit":
        return (("attempt_id", "activity_id", "message_id", "fragment_id", "problem_id")
                if payload.get("message_id") else ("attempt_id", "activity_id", "answers"))
    return _REQUIRED.get(action, ())


def _diagnose(step):
    gaps = []
    if not isinstance(step, dict):
        return [{"code": "INVALID_REQUEST", "message": "Each step must be an object."}]
    if not isinstance(step.get("action"), str) or step["action"] not in ACTION_OWNERS:
        gaps.append({"code": "UNKNOWN_ACTION", "field": "action", "message": "Use a registered public action."})
    elif step["action"] not in _ALLOWED:
        gaps.append({"code": "PREFLIGHT_ACTION", "field": "action",
                     "message": "This preflight supports classroom preparation and submission only; method retrieval and collaboration use their dedicated current-context boundary."})
    payload, actor = step.get("payload"), step.get("actor")
    if not isinstance(payload, dict):
        gaps.append({"code": "INVALID_PAYLOAD", "field": "payload",
                     "message": "Supply an object; nested JSON text is not implicitly decoded."})
    else:
        action = step.get("action") if isinstance(step.get("action"), str) else None
        gaps.extend(_missing(payload, _required(action, payload), "payload"))
        if step.get("action") == "scan.record" and isinstance(payload.get("deliveries"), list):
            for index, delivery in enumerate(payload["deliveries"]):
                path = f"payload.deliveries[{index}]"
                if not isinstance(delivery, dict):
                    gaps.append({"code": "INVALID_PAYLOAD", "field": path, "message": "A delivery must be an object."})
                    continue
                gaps.extend(_missing(delivery, _DELIVERY_FIELDS, path))
                if delivery.get("form") == "whole_page_image":
                    gaps.append({"code": "SCAN_FORM", "field": path + ".form",
                                 "message": "Use render_png for the stored whole-page PNG.", "candidate": "render_png"})
                if "image_blob_sha256" in delivery:
                    gaps.append({"code": "SCAN_RENDER", "field": path + ".image_blob_sha256",
                                 "message": "The public field is blob_sha256; verify it against the current page.",
                                 "candidate_field": "blob_sha256"})
                if delivery.get("form") == "render_png":
                    gaps.extend(_missing(delivery, ("blob_sha256", "whole_page"), path))
    if not isinstance(actor, dict) or actor.get("role") not in {"student", "teacher", "system", "external"}:
        gaps.append({"code": "INVALID_ACTOR", "field": "actor.role", "message": "Attribute the actual actor."})
    elif not all(isinstance(actor.get(name), str) for name in ("source", "text")):
        gaps.append({"code": "INVALID_ACTOR", "field": "actor", "message": "Actor source and text must be strings."})
    return gaps


def preflight_submission(state, spec):
    """Simulate ordered public steps on one snapshot and collect actionable gaps.

    spec: request_id, steps [{request_id?,action,payload,actor}],
    basis_expected?, source_revision?. Output candidate_batch is usable with
    execute_batch only after the caller has verified this plan's actual basis.
    No source reading, delivery, student decision or examination permit is made.
    """
    require(isinstance(spec, dict), "INVALID_PAYLOAD", "Supply a preflight specification object.")
    require(set(spec) <= {"request_id", "steps", "basis_expected", "source_revision"},
            "INVALID_PAYLOAD", "Use request_id, steps, basis_expected and optional source_revision.")
    parent = spec.get("request_id")
    require(isinstance(parent, str) and bool(parent.strip()) and not parent.startswith("__journal_"),
            "INVALID_REQUEST", "Provide a stable nonreserved parent request_id.")
    steps = spec.get("steps")
    require(isinstance(steps, list) and bool(steps), "BATCH_INVALID", "Supply nonempty ordered steps.")
    basis = spec.get("basis_expected", {})
    require(isinstance(basis, dict) and all(isinstance(name, str) and "/" in name and type(number) is int
            and number >= 0 for name, number in basis.items()), "INVALID_EXPECTED", "Supply explicit object versions.")
    if "source_revision" in spec:
        require(type(spec["source_revision"]) is int and spec["source_revision"] >= 0,
                "INVALID_EXPECTED", "source_revision must identify the original read snapshot.")
    initial = state["objects"]
    changed = [{"object": name, "expected": number, "actual": initial.get(name, {}).get("version"),
                "impact": "Recheck the decision that used this object; its version is not refreshed."}
               for name, number in basis.items() if initial.get(name, {}).get("version") != number]
    working = deepcopy(state)
    working["objects"] = tracked = _ReadObjects(working["objects"])
    versions = {name: row["version"] for name, row in initial.items()}
    dependencies, staged, results, gaps, blocked, planned, seen = set(basis), {}, [], [], [], [], set()
    revision = state["revision"] + 1
    stopped = bool(changed)
    for index, original in enumerate(steps):
        row = {"step_index": index, "action": original.get("action") if isinstance(original, dict) else None}
        diagnostics = _diagnose(original)
        step = deepcopy(original) if isinstance(original, dict) else {}
        identity = step.setdefault("request_id", f"{parent}/{index + 1}")
        if not isinstance(identity, str) or not identity.strip() or identity == parent or identity in seen:
            diagnostics.append({"code": "BATCH_INVALID", "field": "request_id", "message": "Step request IDs must be distinct."})
        elif identity.startswith("__journal_"):
            diagnostics.append({"code": "RESERVED_REQUEST", "field": "request_id", "message": "The initialization prefix is reserved."})
        else:
            seen.add(identity)
        if set(step) - {"request_id", "action", "payload", "actor"}:
            diagnostics.append({"code": "BATCH_INVALID", "message": "Steps accept only request_id, action, payload and actor."})
        if diagnostics:
            gaps.extend({"step_index": index, **gap} for gap in diagnostics)
            row.update(status="failed", diagnostics=diagnostics, unchecked=["domain semantics and downstream dependencies"])
            stopped = True
        elif stopped:
            blocked.append(index)
            row.update(status="blocked", reason="An earlier step or changed basis prevents ordered simulation.",
                       unchecked=["domain semantics and downstream dependencies"])
        else:
            tracked.read_keys.clear()
            child = {**step, "expected": {**versions, **staged}}
            try:
                Journal._validate_request(None, child)
                if step["action"] == "attempt.submit" and step["payload"].get("message_id"):
                    payload = step["payload"]
                    name = key("exercise", payload["activity_id"])
                    dependencies.add(name)
                    exercise = initial.get(name, {}).get("data", {})
                    require(payload["message_id"] in exercise.get("received", {}),
                            "PREFLIGHT_RECEIPT_REQUIRED", "Save attempt.receive and obtain its actual receipt before preflighting a fragment submission.")
                before = _canonical(working)
                effects = dispatch(working, child)
                require(_canonical(working) == before, "PLANNER_MUTATED_STATE", "A planner changed the read-only snapshot.")
                names = Journal._validate_effects(None, effects)
                read = tracked.read_keys | names
                dependencies.update(read - staged.keys())
                row.update(status="passed", dependencies={name: initial[name]["version"]
                           for name in sorted(read) if name in initial and name not in staged},
                           effects=[key(effect["kind"], effect["id"]) for effect in effects])
                Journal._apply_effects(working, effects, revision)
                working["revision"] = state["revision"]
                staged.update(dict.fromkeys(names, revision))
                planned.append(step)
            except DomainError as error:
                dependencies.update(tracked.read_keys - staged.keys())
                gap = {"step_index": index, **error.as_dict()}
                gaps.append(gap)
                row.update(status="failed", diagnostics=[gap], unchecked=["checks after the reported domain failure"])
                stopped = True
        results.append(row)
    required = {name: initial[name]["version"] for name in sorted(dependencies) if name in initial}
    missing = {name: number for name, number in required.items() if name not in basis}
    autofill = spec.get("source_revision") == state["revision"]
    if missing and not autofill:
        gaps.append({"code": "VERSION_REQUIRED", "objects": missing,
                     "message": "Verify these snapshot versions or supply the matching original source_revision."})
    expected = {**basis, **(missing if autofill else {})}
    ok = not (gaps or changed or blocked)
    return {"ok": ok, "read_only": True, "source_revision": state["revision"],
            "candidate_batch": {"request_id": parent, "expected": expected, "steps": planned} if ok else None,
            "dependencies": required, "required_expected": missing, "auto_filled_expected": missing if autofill else {},
            "gaps": gaps, "changed": changed, "blocked": blocked, "results": results,
            "persistence": "not_submitted", "delivery_authorization": "not_granted",
            "unchecked": ["actual source consumption and delivery", "asset availability and durability",
                          "request replay and parent identity", "collection constraints and versions under commit lock"],
            "receipt_requirement": "When a domain requires a committed source/answer/review receipt, submit it separately first. Provisional simulation versions are not committed receipts.",
            "next_action": "Verify the draft, then submit through the normal journal; unknown results use the original parent request."}
