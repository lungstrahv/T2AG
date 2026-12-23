"""The local owner's private entry and the distinct, mandate-bound teaching read."""
from collections import defaultdict, deque
from copy import deepcopy
import re
from time import time
from unicodedata import normalize

from t2ag_next.core.continuity_store import change_private, read_private
from t2ag_next.core.model import DomainError, require
from t2ag_next.domains import compounding
from t2ag_next.domains.student import decisions, inquiry


def change(instance, request):
    return change_private(instance, request, decisions.plan)


def _owner_original(state, records, reference):
    """Return the named question or judgment to its owner, without opening neighboring items."""
    ref = inquiry.validate_reference(state, reference, records)
    kind = ref["kind"]
    if "start" in ref or kind == "personal":
        return {"reference": ref, "text": inquiry.select_reference(state, ref, records)}
    data = state["objects"][f"{kind}/{ref['id']}"]["data"]
    if kind == "dialogue" and "entry_id" in ref:
        member = next(e for e in data["entries"] if e["entry_id"] == ref["entry_id"])
        return {"reference": ref, "text": member["body"], "follow_up": "inquiry.append"}
    if kind == "reflection":
        from t2ag_next.domains.reflection_links import method_assessment
        return {"reference": ref, "text": data["body"], "reviews": deepcopy(data.get("reviews", [])),
                "assessment": method_assessment(state, kind, ref["id"]), "correct": "reflection.review"}
    if kind == "question":
        return {"reference": ref, "text": data["text"], "status": data["status"]}
    if kind == "course" and decisions.label(data.get("goal")):
        return {"reference": ref, "text": data["goal"], "correct": "course.definition.revise"}
    raise DomainError("PERSONAL_SPAN_REQUIRED", "Select the exact original and the authorized passage.")


def _personal_links(data):
    """Report only opaque references, never the selected evidence or a hypothesis label."""
    for name in ("origin", "target", "parent", "policy"):
        ref = data.get(name, {})
        if ref.get("kind") == "personal":
            yield {"id": ref["id"], "version": ref["version"], "relation": name}
    for index, item in enumerate([data] + data.get("hypotheses", [])):
        for source in item.get("sources", []):
            ref = source["ref"]
            detail = {"relation": source["relation"]}
            if index:
                detail["hypothesis_number"] = index
            if ref["kind"] == "personal":
                yield {"id": ref["id"], "version": ref["version"], **detail}
            if "permission_id" in source:
                yield {"id": source["permission_id"], "version": source["permission_version"],
                       "permission": True, **detail}


def _wording(value):
    return " ".join(normalize("NFC", value).split())


def _strings(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, str):
        yield _wording(value)


def _erase_scope(state, records, identity):
    """Owner-only dry run on one locked snapshot. Never store a deletion index or source text."""
    entity = state["objects"].get("personal/" + identity)
    require(entity is not None, "PERSONAL_NOT_FOUND", "Select a saved personal item.")
    rows = dict(records)
    remaining = rows.copy()
    root = remaining.pop(identity, None)
    terms = {}
    if root:
        data = root["data"]
        terms = {"statement": [data.get("text")], "attribution": [data.get("actor", {}).get("text")],
                 "hypothesis": [h["text"] for h in data.get("hypotheses", [])]}
        if data["type"] == "transfer":
            terms["observation"] = [data["effect"], *(step["action"] for step in data["help_order"])]
        terms = {name: [_wording(t) for t in phrases if decisions.label(t)] for name, phrases in terms.items()}

    incoming, links, matches = defaultdict(list), {}, {}
    for other, row in remaining.items():
        links[other] = list(_personal_links(row["data"]))
        for link in links[other]:
            incoming[link["id"]].append(other)
        if terms:
            fields = list(_strings(row["data"]))
            found = [name for name, phrases in terms.items() if any(t in f for t in phrases for f in fields)]
            if found:
                matches[other] = found

    # Even historical pointers and non-essential links deserve inspection.
    # Only the normal dependency evaluator can decide whether use must stop.
    depth = {identity: 0}
    queue = deque([identity])
    while queue:
        source = queue.popleft()
        for other in incoming[source]:
            if other not in depth:
                depth[other] = depth[source] + 1
                queue.append(other)
    items = []
    for other, row in remaining.items():
        if other not in depth and other not in matches:
            continue
        data = row["data"]
        related = [link for link in links[other] if link["id"] in depth]
        before = decisions.owner_item(state, row, rows)["assessment"]
        after = decisions.owner_item(state, row, remaining)["assessment"]
        needs = [s for s in data.get("sources", []) if s["relation"] == "needs"]
        other_basis = any((s["ref"]["kind"] != "personal" or s["ref"]["id"] not in depth)
                          and s.get("permission_id") not in depth for s in needs)
        pending = [n for n, h in enumerate(after.get("hypotheses", []), 1) if not h["usable"]]
        items.append({"id": other, "version": row["version"], "type": data["type"],
                      "depth": depth.get(other), "links": related, "possible_copies": matches.get(other, []),
                      "usable_now": before["usable"], "usable_without_target": after["usable"],
                      "other_basis_to_check": other_basis, "pending_hypotheses_without_target": pending})
    return {"read_only": True, "status": "review" if root else "tombstoned",
            "target": {"id": identity, "version": entity["version"]}, "items": items,
            "wording_check": "current_personal_items" if root else "unavailable_after_deletion",
            "review": ["Check paraphrases, partial quotations and coincidental matches with the owner.",
                       "Keep independent decisions. Reassess remaining evidence before reusing affected conclusions.",
                       "Original activity records, host history and delivered copies require separate review."],
            "action": "Explain irreversible effects once. Process only approved items by version and recheck "
                      "before deleting the source. Verify each erasure receipt and remaining links separately."}


def owner_view(instance, **query):
    """An explicit learner read, not a projection or an agent-supplied identity."""
    filters = {"id", "type", "status", "recipient", "scope"}
    require(query.keys() == {"reference"} or
            (query.keys() == {"erase_scope"} and isinstance(query["erase_scope"], str)
             and re.fullmatch("[0-9a-f]{32}", query["erase_scope"])) or
            (query.keys() <= filters and all(decisions.valid_scope(v) if k == "scope" else decisions.label(v)
                                              for k, v in query.items())),
            "PERSONAL_QUERY", "Select learner items, a single exact reference, or one erase_scope identity.")

    def read(state, records):
        if "student/current" not in state["objects"]:
            return {"status": "student_missing", "items": []}
        if "erase_scope" in query:
            return _erase_scope(state, records, query["erase_scope"])
        if "reference" in query:
            return _owner_original(state, records, query["reference"])
        ids = records.ids_of_type(query["type"]) if "type" in query else records
        items = []
        for identity in ids:
            if identity != query.get("id", identity):
                continue
            row = records[identity]
            if all(k == "id" or row["data"].get(k) == v for k, v in query.items()):
                items.append(decisions.owner_item(state, row, records))
        return {"status": "available", "items": items, "owner": "student/current",
                "scope": "personal_decisions_only", "change": "personal.change",
                "other_activity_originals": "by_explicit_reference"}

    return read_private(instance, read)


_ROUTE = {"recipient", "scope", "purpose", "task", "operation"}


def _live(request, mandate):
    return (isinstance(mandate, dict) and all(mandate.get(k) == v for k, v in request.items())
            and request.get("step") == mandate.get("step") and mandate.get("stopped", False) is False
            and decisions.label(mandate.get("source")) and decisions.label(mandate.get("instance_id"))
            and mandate.get("active") is True and mandate.get("independent") is False
            and decisions.instant(mandate.get("expires_at")) and mandate["expires_at"] > time())


def _assigned(state, scope, recipient):
    if recipient == "assigned" or not decisions.assigned_to_scope(state, scope, recipient):
        return False
    if scope["kind"] != "course":
        return True
    identity = scope["id"]
    return not (compounding.independent_work(state, identity)
                or any(row["kind"] == "exam" and row["data"].get("course_id") == identity
                       and row["data"].get("status") in ("open", "submitted", "flagged")
                       for row in state["objects"].values()))


def _matches(data, request, role):
    recipient = request["recipient"]
    return (all(data[k] == request[k] for k in _ROUTE - {"recipient"})
            and ("role" not in data or data["role"] == role or data["effect"] == "deny" and not role)
            and (data["recipient"] == recipient
                 or (data["recipient"] == "assigned" and recipient != "coordinator")))


def _overlaps(first, second):
    if first["kind"] == "personal" or second["kind"] == "personal":
        return first == second
    return (all(first.get(k) == second.get(k) for k in ("kind", "id", "version", "entry_id", "problem_id", "field"))
            and first["start"] < second["end"] and second["start"] < first["end"])


def _allows(state, records, grants, row, request, mandate):
    data = row["data"]
    if not (_matches(data, request, mandate.get("role")) and decisions.permission_current(state, row, records)):
        return False
    for other in grants.values():
        terms = other["data"]
        if (terms["effect"] == "deny" and decisions.active(terms) and _matches(terms, request, mandate.get("role"))
                and _overlaps(terms["target"], data["target"])):
            return False
    if request["operation"] == "handoff":
        # Even older rows must have a valid upstream *and* a verified actual sender.
        parent = grants.get(data.get("parent", {}).get("id"))
        via = mandate.get("via")
        if not (parent and decisions.label(via) and _assigned(state, request["scope"], via)
                and _allows(state, records, grants, parent, {**request, "recipient": via, "operation": "use"},
                            {**mandate, "role": mandate.get("via_role")})):
            return False
    return True


def _permitted_items(state, records, request, mandate, only):
    if ("student/current" not in state["objects"] or records.instance_id != mandate["instance_id"]
            or not _assigned(state, request["scope"], request["recipient"])):
        return []
    # A learner's current instruction replaces this one step. Do not fetch any history.
    if "exception" in mandate:
        choice = mandate["exception"]
        if (request["operation"] == "use" and request["purpose"] == "teach"
                and isinstance(choice, dict) and choice.get("role") == "student"
                and decisions.label(choice.get("source")) and decisions.label(choice.get("text"))
                and "step" in request and choice.get("step") == request["step"]):
            return [(None, choice["text"])]
        return []

    # Only grant terms can be opened to decide access. A target is fetched by
    # its *authorized* id after scope, assignment, purpose and version checks.
    grants = {i: records[i] for i in records.ids_of_type("permission")}

    def authorize(ref, source):
        permission = grants.get(source.get("permission_id"))
        if (not permission or permission["version"] != source.get("permission_version")
                or permission["data"]["target"] != ref):
            return False
        route = request
        if permission["data"]["operation"] == "consult":
            # Checking a premise does not grant delivery of the original.
            if mandate.get("consult") is not True:
                return False
            route = {**request, "operation": "consult"}
        return (_allows(state, records, grants, permission, route, mandate)
                and state["objects"].get(f"{ref['kind']}/{ref['id']}", {}).get("version") == ref["version"])

    result = []
    for row in grants.values():
        terms = row["data"]
        if (only is not None and terms["target_type"] not in only
                or not _allows(state, records, grants, row, request, mandate)):
            continue
        ref = terms["target"]
        entity = state["objects"].get(f"{ref['kind']}/{ref['id']}")
        if not entity or entity["version"] != ref["version"]:
            continue
        if ref["kind"] == "personal":
            target = records.get(ref["id"])
            if not target or not decisions.active(target["data"]):
                continue
            if not inquiry.reminder_allows(target, request, mandate):
                continue
            if target["data"]["type"] in inquiry.INQUIRY_TYPES:
                status = inquiry.assess_item(state, target, records, authorize=authorize)
                if not status["usable"]:
                    continue
            text = target["data"]["text"]
        else:
            try:
                text = inquiry.select_reference(state, ref, records)
            except DomainError:
                continue
        if decisions.label(text):
            # Keep fingerprints of the basis only in this call. Equal visible
            # text under a changed grant must not pass a delivery recheck.
            result.append(((row["id"], row["version"]), text))
    return result


def read_for_task(instance, request, *, current_mandate, only=None):
    """Use a controller-verified live assignment in addition to stored learner terms.

    Absence, refusal and changed authority have the same output. Return no
    identifiers, explanations, history, candidate counts or reusable tickets.
    The final locked read is a cutoff, not an atomic transfer to another host.
    """
    try:
        if not (isinstance(request, dict) and _ROUTE <= request.keys() <= _ROUTE | {"step"}
                and decisions.valid_scope(request["scope"]) and request["operation"] in decisions.OPERATIONS
                and all(decisions.label(v) for k, v in request.items() if k != "scope")
                and request["recipient"] != "assigned"):
            return []
        expected = deepcopy(request)
        live = None
        prepared = None
        for phase in range(3):
            # Revalidate the host separately, before each locked read. The
            # callback may itself observe a withdrawal or change of teacher.
            current = deepcopy(current_mandate())
            if (request != expected or not _live(expected, current)
                    or phase and current != live):
                return []
            live = current
            selected = read_private(instance, lambda state, records:
                                    _permitted_items(state, records, expected, live, only))
            if (prepared is not None and selected != prepared
                    or request != expected or not _live(expected, live)):
                return []
            prepared = selected
        return [{"text": text} for text in dict.fromkeys(text for _, text in prepared)]
    except (DomainError, LookupError, TypeError, ValueError, AttributeError, OverflowError,
            OSError, RuntimeError, StopIteration):
        return []
