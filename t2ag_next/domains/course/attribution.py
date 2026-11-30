"""Retained provenance corrections for already recorded comprehension evidence.

This action changes evidence classification, never grades, criteria or gates.
The immutable criterion and original journal records remain untouched.
"""
from copy import deepcopy

from t2ag_next.domains.course.shared import _new, _read, _teacher, _text, _timestamp
from t2ag_next.core.model import DomainError, fields, get, put, require


ACTIONS = frozenset({"comprehension.attribute_retrospective"})


def effective_evidence_ref(state, reference):
    """Resolve a historical response pointer without rewriting its cursor.

    Read consumers should use this for cursor evidence_refs and judgments.
    A response keeps its current classification even after the gate moved on.
    """
    result = deepcopy(reference)
    if not isinstance(result, dict) or not result.get("block_id") or not result.get("response_id"):
        return result
    block = get(state, "block", result["block_id"], False) or {}
    response = next((r for r in block.get("responses", [])
                     if r.get("response_id") == result["response_id"]), {})
    if response.get("recovery"):
        result.update(recovery=deepcopy(response["recovery"]),
                      evidence_class="retrospective_evaluation", independent=False)
    return result


def _attribute(state, request, p):
    required = {"attribution_id", "block_id", "response_id", "reason", "answer_reference",
                "presentation_reference", "criterion_recorded_at", "presentation_recorded_at",
                "evaluated_at", "attributed_at"}
    fields(p, *sorted(required))
    require(set(p) <= required | {"answered_at", "answer_recorded_at"}, "ATTRIBUTION_FIELDS",
            "Only retained evidence provenance can be attributed; grades and gate changes are not accepted.")
    teacher = _teacher(request)
    for name in required:
        _text(p[name], name)
    block = _read(state, request, "block", p["block_id"])
    require(block.get("criterion_id") and block.get("presented_in"), "ATTRIBUTION_EVIDENCE_REQUIRED",
            "Attribute an existing presented block with its recorded criterion and judgments.")
    criterion = _read(state, request, "criterion", block["criterion_id"], False)
    require(criterion is not None and criterion.get("target_kind") == "block" and criterion.get("target_id") == p["block_id"],
            "BLOCK_CRITERION_STORED_INVALID", "The retained criterion must belong to this exact block.")
    responses = [r for r in block.get("responses", []) if r.get("response_id") == p["response_id"]]
    judgments = [j for j in block.get("judgments", []) if j.get("response_id") == p["response_id"]]
    require(len(responses) == 1 and bool(judgments), "ATTRIBUTION_EVIDENCE_REQUIRED",
            "Preserve one existing original response and its actual recorded judgments.")
    require(all(j.get("criterion_id") == block["criterion_id"] for j in judgments),
            "BLOCK_CRITERION_STORED_INVALID", "All attributed judgments must use the retained criterion.")
    require(not responses[0].get("recovery") and not any(j.get("recovery") for j in judgments),
            "ATTRIBUTION_EXISTS", "This evidence already has retrospective provenance; retain that attribution.")
    _new(state, "evidence_attribution", p["attribution_id"])
    times = {name: _timestamp(p[name]) for name in
             ("criterion_recorded_at", "presentation_recorded_at", "evaluated_at", "attributed_at")}
    require(times["evaluated_at"] >= max(times["criterion_recorded_at"], times["presentation_recorded_at"])
            and times["attributed_at"] >= times["evaluated_at"], "ATTRIBUTION_TIME_ORDER",
            "Keep the actual criterion, presentation, evaluation and later correction order.")
    for name in ("answered_at", "answer_recorded_at"):
        if p.get(name) is not None:
            value = _timestamp(p[name])
            require(value <= times["attributed_at"], "ATTRIBUTION_TIME_ORDER",
                    "The correction cannot precede the answer or its retained evidence.")
            if name == "answered_at":
                require(value <= times["criterion_recorded_at"], "ATTRIBUTION_TIME_ORDER",
                        "This action records a criterion created after the original answer.")
    recovery = {"action": request["action"], "request_id": request.get("request_id"),
                "attribution_id": p["attribution_id"], "criterion_id": block["criterion_id"],
                "response_id": p["response_id"], "presentation_session_id": block["presented_in"],
                "criterion_timing": "retrospectively_attributed_after_answer",
                "frozen_before_response": False, "evidence_class": "retrospective_evaluation", "independent": False,
                "answered_at": p.get("answered_at"), "answer_time_basis": "reported" if p.get("answered_at") else "unknown",
                "answer_recorded_at": p.get("answer_recorded_at"),
                **{name: p[name] for name in required - {"attribution_id", "block_id", "response_id"}}}
    attribution = {"activity_id": block["activity_id"], "block_id": p["block_id"],
                   "criterion_id": block["criterion_id"], "response_id": p["response_id"],
                   "recovery": deepcopy(recovery), "teacher": teacher,
                   "evidence_class": "retrospective_evaluation", "independent": False}
    block.setdefault("evidence_attribution_ids", []).append(p["attribution_id"])
    for evidence in responses + judgments:
        evidence.update(recovery=deepcopy(recovery), evidence_class="retrospective_evaluation", independent=False)
    return [put("evidence_attribution", p["attribution_id"], attribution), put("block", p["block_id"], block)]


def plan(state, request):
    fields(request, "action", "payload")
    require(request["action"] in ACTIONS, "UNKNOWN_ACTION", "Unknown evidence attribution action.")
    require(isinstance(request["payload"], dict), "INVALID_PAYLOAD", "Payload must be an object.")
    try:
        return _attribute(state, request, request["payload"])
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise DomainError("INVALID_PAYLOAD", "Malformed evidence attribution request.", {"reason": str(exc)}) from exc


DOMAIN_DECLARATION = {
    "order": 13,
    "kinds": {"evidence_attribution"},
    "checks": {
        "domain_references": {"evidence_attribution"},
    },
}
