"""Private learner choices. A setting, a mandate and an observation have different owners."""
from copy import deepcopy
from math import isfinite
from time import time

from t2ag_next.core.model import DomainError, require, require_student_decision
from t2ag_next.domains.student import inquiry


_STATEMENTS = {"goal", "agreement", "progress", "observation", "experience"}
TYPES = _STATEMENTS | {"collaboration", "permission"} | inquiry.INQUIRY_TYPES
_TRANSITIONS = {
    "active": {"pause": "paused", "end": "ended", "revoke": "revoked"},
    "paused": {"resume": "active", "end": "ended", "revoke": "revoked"},
    "ended": {}, "revoked": {},
}
OPERATIONS = ("use", "quote", "research", "handoff", "search")


def label(value):
    return isinstance(value, str) and bool(value.strip())


def valid_scope(scope):
    return (isinstance(scope, dict) and scope.keys() == {"kind", "id"}
            and scope["kind"] in ("course", "reading", "engagement") and label(scope["id"]))


def instant(value):
    return type(value) in (float, int) and isfinite(value)


def active(data):
    now = time()
    return (data["status"] == "active"
            and (data.get("starts_at") is None or data["starts_at"] <= now)
            and (data.get("expires_at") is None or now < data["expires_at"]))


def _check(ok):
    require(ok, "PERSONAL_DECISION", "Provide one complete, attributed learner choice in its own scope.")


def _binding(records, ref, expected_type):
    if not (isinstance(ref, dict) and ref.keys() == {"kind", "id", "version"}
            and ref["kind"] == "personal" and label(ref["id"]) and type(ref["version"]) is int):
        return None
    if hasattr(records, "version") and records.version(ref["id"]) != ref["version"]:
        return None
    row = records.get(ref["id"])
    if row and row["version"] == ref["version"] and row["data"]["type"] == expected_type:
        return row
    return None


def _policy_allows(records, data):
    # Direct, item-specific decisions remain distinct from collaboration defaults.
    if "policy" not in data:
        return True
    policy = _binding(records, data["policy"], "collaboration")
    if not policy or not active(policy["data"]):
        return False
    mode = policy["data"]["mode"]
    if mode == "deep":
        return True
    if mode != "limited" or data["operation"] != "use" or data["onward"]:
        return False
    if data["recipient"] == "coordinator":
        return data["purpose"] == "coordinate" and data["target_type"] in ("progress", "agreement", "observation")
    return data["purpose"] == "teach" and data["target_type"] in ("agreement", "method")


def _same_work(first, second):
    return all(first[k] == second[k] for k in ("target", "scope", "purpose", "task"))


def assigned_to_scope(state, scope, recipient):
    """Check the recorded assignment. Actual host duties still require a live mandate."""
    kind, identity = scope["kind"], scope["id"]
    obj = state["objects"].get(f"{kind}/{identity}")
    if not obj or obj["kind"] != kind or obj["id"] != identity:
        return False
    data = obj["data"]
    if any(data.get(k) for k in ("retired", "paused", "history_only", "migration_requires_reconciliation")):
        return False
    if kind == "course":
        teacher = data.get("teacher_id")
        return data.get("status") == "ongoing" and (recipient == "coordinator" or
            (label(teacher) and recipient in ("assigned", teacher) and f"teacher/{teacher}" in state["objects"]))
    if kind == "reading":
        return data.get("status") == "recording"
    return data.get("status") in ("ongoing", "active") and data.get("governance") == "internal"


def _has_upstream(state, records, data):
    row = _binding(records, data.get("parent"), "permission")
    if not row:
        return False
    grant = row["data"]
    return (grant.get("operation") == "use" and grant.get("onward") is True
            and "parent" not in grant and _same_work(grant, data)
            and permission_current(state, row, records)
            and assigned_to_scope(state, grant["scope"], grant["recipient"]))


def permission_current(state, row, records):
    """Check the student's terms, before reading the target. Does not attest a live mandate."""
    data = row["data"]
    if (data["type"] != "permission" or data["effect"] != "allow" or not active(data)
            or not _policy_allows(records, data)):
        return False
    if data.get("operation") == "handoff":
        return _has_upstream(state, records, data)
    return "parent" not in data


def _permission(state, data, records):
    required = {"target", "scope", "purpose", "task", "recipient", "operation"}
    _check(required <= data.keys() <= required | {"type", "policy", "parent", "onward", "effect", "role",
                                                 "starts_at", "expires_at", "field"})
    _check(valid_scope(data["scope"]) and data["operation"] in (*OPERATIONS, "consult")
           and all(label(data[k]) for k in ("purpose", "task", "recipient"))
           and data.setdefault("field", "text") == "text"
           and data.setdefault("effect", "allow") in ("allow", "deny")
           and type(data.setdefault("onward", False)) is bool)
    # Courses have a recorded teacher assignment. A reading or practice has
    # no such office: a transferable grant must name the actual responsibility.
    if "role" in data or (data["recipient"] == "assigned" and data["scope"]["kind"] != "course"):
        _check(label(data.get("role")))
    # A denial is not conditional on a collaboration policy or an upstream grant.
    if data["effect"] == "deny":
        _check(not ({"policy", "parent"} & data.keys()) and not data["onward"])
    elif data["operation"] == "handoff":
        _check(_has_upstream(state, records, data))
    else:
        _check("parent" not in data)
    if data["onward"]:
        _check(data["operation"] == "use")
    ref = data["target"] = inquiry.validate_reference(state, data["target"], records)
    if ref["kind"] == "personal":
        source = records[ref["id"]]["data"]
        _check(source["type"] not in ("permission", "collaboration") and label(source.get("text")))
        if source["type"] in ("agreement", "progress", "observation"):
            _check(source["scope"] == data["scope"] and source["task"] == data["task"])
        data["target_type"] = source["type"]
    else:
        _check(data["operation"] in ("quote", "consult") and {"field", "start", "end", "sha256"} <= ref.keys())
        data["target_type"] = "excerpt"
    _check(_policy_allows(records, data))
    return data


def _statement(state, data, records):
    kind = data["type"]
    allowed = {"type", "text", "starts_at", "expires_at"}
    if kind == "goal":
        allowed |= {"origin"}
        if "origin" in data:
            data["origin"] = inquiry.validate_reference(state, data["origin"], records)
    if kind in ("agreement", "progress", "observation"):
        allowed |= {"scope", "task"}
        _check(valid_scope(data.get("scope")) and label(data.get("task")))
    _check(data.keys() <= allowed and (label(data.get("text")) or ("text" not in data and "origin" in data)))
    return data


def _save(state, request, records, old):
    payload = request["payload"]
    kind = payload.get("type")
    _check(label(kind) and kind in TYPES)
    _check(not old or (old["type"] == kind and old["status"] in ("active", "paused")))
    data = {k: deepcopy(v) for k, v in payload.items() if k not in ("id", "op")}
    start, end = data.get("starts_at"), data.get("expires_at")
    _check((start is None or instant(start)) and (end is None or instant(end))
           and (start is None or end is None or start < end))
    if kind in inquiry.INQUIRY_TYPES:
        data = inquiry.plan_item(state, request, records)
    elif kind == "collaboration":
        _check(data.keys() <= {"type", "mode", "starts_at", "expires_at"}
               and data.get("mode") in ("separate", "limited", "deep"))
        _check(not any(i != payload["id"] and records[i]["data"]["status"] in ("active", "paused")
                       for i in records.ids_of_type("collaboration")))
    elif kind == "permission":
        data = _permission(state, data, records)
        _check(data.get("parent", {}).get("id") != payload["id"])
    else:
        data = _statement(state, data, records)
    # Rewording a paused item does not restart it. Never retain earlier versions in this row.
    data["status"] = old["status"] if old else "active"
    return data


def _avoid_copies(data, actor, records):
    """Catch verbatim duplication in linked rows. Semantic scope is still checked by the host."""
    refs = [data.get("target"), data.get("origin")]
    statements = [actor["text"], actor["source"]]
    if data["type"] == "transfer":
        statements.extend([data["effect"], *(step["action"] for step in data["help_order"])])
    for item in [data] + data.get("hypotheses", []):
        refs.extend(s["ref"] for s in item.get("sources", []))
        statements.append(item.get("text"))
    for ref in refs:
        if not ref or ref["kind"] != "personal" or records.version(ref["id"]) != ref["version"]:
            continue
        original = records[ref["id"]]["data"].get("text")
        if original:
            require(not any(original in text for text in statements if text), "PERSONAL_SOURCE_COPY",
                    "Keep the linked statement at its source. Attribute only this separate decision.")


def plan(state, request, records):
    """Run under the private store lock. Only this item's authorized statement is retained."""
    actor = require_student_decision(request)
    _check(request["actor"].keys() == {"role", "source", "text"} and label(actor["source"]))
    payload = request["payload"]
    identity, op = payload["id"], payload["op"]
    if op == "delete":
        # The journal checks the owner and version. A lost or damaged current
        # body must not force recovery of the material before it can be erased.
        _check(identity in records and payload.keys() == {"id", "op"})
        return None
    row = records.get(identity)
    old = row["data"] if row else None
    if op == "save":
        data = _save(state, request, records, old)
        _avoid_copies(data, actor, records)
        if data["type"] == "permission":
            # Its full structured terms and attribution are retained. Repeating
            # an utterance containing the private rationale would outlive its target.
            actor.pop("text")
        return {**data, "actor": actor}
    _check(old is not None and payload.keys() == {"id", "op"})
    allowed = _TRANSITIONS[old["status"]]
    _check(op in allowed)
    if op == "resume" and old["type"] == "permission" and old["operation"] == "handoff" and old["effect"] == "allow":
        _check(_has_upstream(state, records, old))
    # A stop must never depend on being able to open the old source again.
    # Keep the attributed choice and its locator, not a second copy of the source.
    actor.pop("text")
    return {**old, "status": allowed[op], "last_decision": {**actor, "operation": op}}


def owner_item(state, row, records):
    data = row["data"]
    kind = data["type"]
    usable = active(data)
    assessment = {}
    if kind in inquiry.INQUIRY_TYPES:
        assessment = inquiry.assess_item(state, row, records)
        usable = usable and assessment["usable"]
    if kind == "permission":
        # This is a view of the student's terms, not an assertion of actual use.
        ref = data["target"]
        if ref["kind"] == "personal":
            target = records.get(ref["id"])
            current = bool(target and target["version"] == ref["version"] and active(target["data"]))
            if current and target["data"]["type"] in inquiry.INQUIRY_TYPES:
                current = inquiry.assess_item(state, target, records)["usable"]
        else:
            try:
                current = bool(inquiry.validate_reference(state, ref, records))
            except DomainError:
                current = False
        usable = current and permission_current(state, row, records)
        assessment = {"target_current": current, "mandate": "not_checked", "actual_use": "unknown"}
        if data["effect"] == "deny":
            assessment["restriction_active"] = active(data)
    operations = list(_TRANSITIONS[data["status"]])
    if operations:
        operations.insert(0, "save")
    return {**deepcopy(row), "assessment": {**assessment, "usable": usable},
            "operations": operations + ["delete"]}
