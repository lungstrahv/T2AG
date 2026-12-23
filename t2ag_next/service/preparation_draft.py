"""Plan attributed textbook preparation against one snapshot, without saving."""
from copy import deepcopy

from t2ag_next.core.journal import Journal, _ReadObjects
from t2ag_next.core.model import DomainError, fields, get, key, require, version
from t2ag_next.domains.course.shared import _list, _text, _textbook

from .batch_dispatch import _attach_step
from .execute import dispatch


_ACTIONS = frozenset({
    "page.register", "scope.create", "block.create", "criterion.create",
    "lessonmap.create", "preparation.create",
})


def draft_batch(state, request_id, steps, *, basis_expected=None):
    """Plan ordered (action, payload, actor) triples. Only act --batch commits."""
    require(isinstance(request_id, str) and bool(request_id.strip()),
            "INVALID_REQUEST", "A stable request_id is required.")
    require(not request_id.startswith("__journal_"), "RESERVED_REQUEST",
            "The journal initialization identity is reserved.")
    initial = state["objects"]
    versions = {name: row["version"] for name, row in initial.items()}
    basis = {} if basis_expected is None else basis_expected
    require(isinstance(basis, dict), "INVALID_EXPECTED", "Provide object versions in basis_expected.")
    for name, number in basis.items():
        require(isinstance(name, str) and "/" in name and type(number) is int and number >= 0,
                "INVALID_EXPECTED", "Expected versions use kind/id keys and nonnegative integers.")
        require(versions.get(name) == number, "STALE_VERSION", f"Object version no longer matches: {name}")

    # As in batch_dispatch, each planner sees all prior effects at the one
    # prospective commit revision. Keep these provisional versions local.
    tracked = _ReadObjects(initial)
    working = {**state, "objects": tracked}
    revision = state["revision"] + 1
    dependencies = set(basis)
    planned = []
    for index, (action, payload, actor) in enumerate(steps):
        try:
            require(isinstance(action, str) and action in _ACTIONS,
                    "BATCH_INVALID", "Only textbook preparation actions can be drafted here.")
            require(isinstance(actor, dict) and actor.get("role") == "teacher",
                    "TEACHER_REQUIRED", "Attribute each preparation step to the teacher.")
            require(all(isinstance(actor.get(k), str) and actor[k].strip() for k in ("source", "text")),
                    "INVALID_ACTOR", "Provide actual teacher attribution.")
            step = {"request_id": f"{request_id}/{index + 1}", "action": action,
                    "payload": deepcopy(payload), "actor": deepcopy(actor)}
            effects = dispatch(working, {**step, "expected": versions})
            Journal._apply_effects(working, effects, revision)
            working["revision"] = state["revision"]
            for effect in effects:
                name = key(effect["kind"], effect["id"])
                dependencies.add(name)
                versions[name] = revision
            planned.append(step)
        except DomainError as error:
            _attach_step(error, request_id, index)
            raise
    require(planned, "BATCH_INVALID", "A batch needs at least one step.")
    dependencies.update(tracked.read_keys)
    expected = {name: initial[name]["version"] for name in sorted(dependencies) if name in initial}
    return {"request_id": request_id, "expected": expected, "steps": planned}


def _source_ref(state, ref):
    fields(ref, "page_id")
    require(set(ref) <= {"page_id", "source_excerpt", "source_span", "locator", "source_facts"},
            "INVALID_PAYLOAD", "Provide the exact page, passage, locator and optional source facts.")
    if "source_span" not in ref:
        fields(ref, "source_excerpt", "locator")
        return ref
    span = ref["source_span"]
    text = get(state, "page", ref["page_id"])["verified_text"]
    require("source_excerpt" not in ref and isinstance(span, list) and len(span) == 2
            and all(type(i) is int for i in span) and 0 <= span[0] < span[1] <= len(text),
            "EXCERPT_MISMATCH", "Use one exact source_excerpt or a zero-based [start, end) source_span.")
    start, end = span
    expanded = {k: v for k, v in ref.items() if k != "source_span"}
    expanded.setdefault("locator", f"verified_text[{start}:{end}]")
    expanded["source_excerpt"] = text[start:end]
    return expanded


def _receipt(state, receipt):
    fields(receipt, "page_id", "reference")
    _text(receipt["reference"], "preparation reference")
    require(set(receipt) <= {"page_id", "reference", "verified_text_sha256",
                             "source_document_sha256", "edition_check"},
            "INVALID_PAYLOAD", "Supply the page preparation receipt and actual edition observations.")
    page = get(state, "page", receipt["page_id"])
    source = get(state, "source", page["source_id"])
    # Explicit assertions win, even when stale. The preparation planner will
    # compare them with the current page and validate any required image check.
    return {"verified_text_sha256": page["verified_text_sha256"],
            "source_document_sha256": source["content_sha256"], **receipt}


def _lesson_basis(state, spec):
    activity_id = spec["activity_id"]
    activity = get(state, "activity", activity_id)
    require(_textbook(get(state, "course", activity["course_id"]), activity),
            "TEXTBOOK_LESSON_REQUIRED", "Draft a textbook Mastery lesson.")
    require(activity.get("status") in ("planned", "ongoing") and not activity.get("retired"),
            "ACTIVITY_STATE", "Draft preparation only for a planned or ongoing lesson.")
    if any(row["kind"] == "session" and row["data"].get("activity_id") == activity_id
           and row["data"].get("status") == "active" for row in state["objects"].values()):
        if activity.get("scope_id") == spec["scope_id"]:
            raise DomainError("ACTIVE_SESSION", "Use lesson.prepare_next to extend this active session's unchanged Scope.")
        raise DomainError("ACTIVE_SESSION", "Change Scope after the authorized session close, "
                          "or use the regular atomic session transition with actual authorization.")
    supplied = spec.get("basis_expected", {})
    require(isinstance(supplied, dict), "INVALID_EXPECTED", "Provide object versions in basis_expected.")
    basis = dict(supplied)
    # First preparation is needed before session.start. For planned lessons
    # activity.start itself changes the activity version bound by the planner.
    if activity["status"] == "ongoing" and activity.get("preparation_id"):
        # session.start writes the cursor even if it leaves the activity alone.
        # A missing object cannot be pinned by an expected version of zero.
        current = version(state, "cursor", activity_id)
        require(current is not None, "ACTIVITY_STATE",
                "No cursor can guard this replacement before the first session. Use the regular preparation flow.")
        basis.setdefault(key("cursor", activity_id), current)
    return basis


def draft_preparation(state, spec):
    """Expand ordered teacher-authored blocks for an existing textbook Scope."""
    required = ("request_id", "actor", "activity_id", "scope_id", "lessonmap_id",
                "preparation_id", "blocks", "receipts")
    fields(spec, *required)
    require(set(spec) <= {*required, "basis_expected", "sequence_rationale", "lessonmap_actor", "route_items", "existing_block_ids"},
            "INVALID_PAYLOAD", "Supply only textbook preparation fields.")
    basis = _lesson_basis(state, spec)
    actor, activity_id = spec["actor"], spec["activity_id"]

    steps, block_ids = [], []
    existing = _list(spec.get("existing_block_ids", []), "existing_block_ids", nonempty=False)
    require(all(isinstance(identity, str) and identity for identity in existing), "ROUTE_BLOCK_BINDING", "Retained block identities are nonempty strings.")
    require(not existing or "route_items" in spec, "ROUTE_REQUIRED", "Retained bodies are rebound only through an explicit complete source route.")
    for block in _list(spec["blocks"], "blocks", nonempty=not existing):
        fields(block, "block_id", "source_refs", "criterion")
        require(set(block) <= {"block_id", "teacher_title", "source_role", "body", "actor",
                               "source_refs", "teaching_arrangement", "criterion"},
                "INVALID_PAYLOAD", "Provide one new block with its own criterion.")
        criterion = block["criterion"]
        fields(criterion, "criterion_id", "rubric")
        require(set(criterion) <= {"criterion_id", "rubric", "actor"}, "INVALID_PAYLOAD",
                "The criterion target is the enclosing block.")
        payload = {k: v for k, v in block.items() if k not in {"criterion", "actor"}}
        payload["activity_id"] = activity_id
        payload["source_refs"] = [_source_ref(state, ref) for ref in _list(block["source_refs"], "source_refs")]
        steps.append(("block.create", payload, block.get("actor", actor)))
        target = {"target_kind": "block", "target_id": block["block_id"],
                  "criterion_id": criterion["criterion_id"], "rubric": criterion["rubric"]}
        steps.append(("criterion.create", target, criterion.get("actor", actor)))
        block_ids.append(block["block_id"])

    identity = {k: spec[k] for k in ("activity_id", "scope_id", "lessonmap_id")}
    lessonmap = {**identity, "block_ids": block_ids}
    if "route_items" in spec:
        lessonmap["route_items"] = [
            {**deepcopy(item), "source_refs": [_source_ref(state, ref) for ref in item.get("source_refs", [])]}
            for item in _list(spec["route_items"], "route_items")]
        routed = [bid for item in lessonmap["route_items"] for bid in item.get("block_ids", [])]
        require(len(existing) == len(set(existing)) and not set(existing) & set(block_ids)
                and set(routed) == set(existing) | set(block_ids), "ROUTE_BLOCK_BINDING",
                "Name each retained body and each new body exactly once in the full route.")
        lessonmap["block_ids"] = routed
    if "sequence_rationale" in spec:
        lessonmap["sequence_rationale"] = spec["sequence_rationale"]
    steps.append(("lessonmap.create", lessonmap, spec.get("lessonmap_actor", actor)))
    receipts = [_receipt(state, receipt) for receipt in _list(spec["receipts"], "receipts")]
    steps.append(("preparation.create", {**identity, "preparation_id": spec["preparation_id"],
                                         "receipts": receipts}, actor))
    batch = draft_batch(state, spec["request_id"], steps, basis_expected=basis)
    return {"ok": True, "read_only": True, "source_revision": state["revision"], "batch": batch}
