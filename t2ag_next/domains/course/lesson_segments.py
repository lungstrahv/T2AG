"""Whole-lesson source routes, separate from prepared and presented prose.

Routes are attributed teaching plans. Their source assertions and current-session
delivery are checked; the program does not claim to have read a page itself.
Legacy maps without route_items keep their original interpretation.
"""
from copy import deepcopy

from t2ag_next.core.digests import digest
from t2ag_next.core.model import fields, get, key, put, require


def _learning():
    from . import learning
    return learning


def current_map(state, activity_id, read=None):
    read = read or (lambda kind, identity: get(state, kind, identity))
    activity = read("activity", activity_id)
    if not activity.get("preparation_id"):
        return None, None
    prep = read("preparation", activity["preparation_id"])
    return prep["lessonmap_id"], read("lessonmap", prep["lessonmap_id"])


def _probe_map(state, activity_id):
    """A missing legacy link belongs to the existing readiness diagnosis."""
    objects = dict(state["objects"])
    activity = (objects.get(key("activity", activity_id)) or {}).get("data", {})
    prep_id = activity.get("preparation_id")
    prep = (objects.get(key("preparation", prep_id)) or {}).get("data", {}) if prep_id else {}
    map_id = prep.get("lessonmap_id")
    lessonmap = (objects.get(key("lessonmap", map_id)) or {}).get("data") if map_id else None
    return map_id, lessonmap


def _source_revision(state, request, activity_id, item_id, revision):
    """Check a teacher's explicit replacement against immutable old origins."""
    names = {"previous_lessonmap_id", "previous_item_sha256", "replaced_block_ids",
             "replacement_block_ids", "source_refs", "reason", "review_reference"}
    require(isinstance(revision, dict) and set(revision) == names, "ROUTE_SOURCE_REVISION",
            "Bind the old map/item and exact old/new bodies, reviewed sources and reason.")
    learn = _learning()
    for name in ("reason", "review_reference"):
        learn._text(revision[name], name)
    previous = get(state, "lessonmap", revision["previous_lessonmap_id"])
    require(previous.get("activity_id") == activity_id, "ROUTE_SOURCE_REVISION", "A correction stays in its original lesson.")
    old = next((row for row in previous.get("route_items", []) if row["item_id"] == item_id), None)
    require(old is not None and revision["previous_item_sha256"] == digest(old), "ROUTE_SOURCE_REVISION",
            "A source correction names the exact previous route item, not a later or unrelated draft.")
    for name in ("replaced_block_ids", "replacement_block_ids"):
        ids = revision[name]
        require(isinstance(ids, list) and ids and all(isinstance(value, str) and value for value in ids)
                and len(ids) == len(set(ids)), "ROUTE_SOURCE_REVISION", "List distinct actual old and replacement body identities.")
    removed, added = set(revision["replaced_block_ids"]), set(revision["replacement_block_ids"])
    require(removed <= set(old["block_ids"]) and not added & set(old["block_ids"]), "ROUTE_SOURCE_REVISION",
            "Replace actual old bodies with distinct new ones; never reclassify the same body as new.")
    refs = learn._list(revision["source_refs"], "source_refs")
    require(all(isinstance(ref, dict) and isinstance(ref.get("page_id"), str) for ref in refs),
            "ROUTE_SOURCE_REVISION", "Retain the reviewed replacement source references.")
    new_pages = {ref["page_id"] for ref in refs}
    for block_id in removed:
        original = learn._read(state, request, "block", block_id)
        require(original.get("activity_id") == activity_id, "BLOCK_ACTIVITY_MISMATCH", "Retain this activity's actual original body.")
        old_pages = {ref["page_id"] for ref in original["source_refs"]}
        changed = old_pages - new_pages
        require(changed, "ROUTE_SOURCE_REVISION", "A source replacement must have an actual changed page origin.")
        for old_page_id in changed:
            linked = False
            for page_id in new_pages:
                page = get(state, "page", page_id)
                seen = set()
                while page.get("supersedes_page_id") and page_id not in seen:
                    seen.add(page_id)
                    page_id = page["supersedes_page_id"]
                    if page_id == old_page_id:
                        linked = True
                        break
                    page = get(state, "page", page_id)
                if linked:
                    break
            require(linked, "ROUTE_SOURCE_REVISION", "Each withdrawn source page needs its actual page-revision successor.")
    for block_id in added:
        replacement = learn._read(state, request, "block", block_id)
        require(replacement.get("activity_id") == activity_id
                and {ref["page_id"] for ref in replacement["source_refs"]} <= new_pages,
                "ROUTE_SOURCE_REVISION", "The replacement body must use the reviewed new source.")
        learn._block_criterion(state, block_id, replacement)
    return old


def source_replacement(lessonmap, block_id):
    """Pure positive lookup used only after the route correction is validated."""
    return any(block_id in revision["replaced_block_ids"]
               for item in lessonmap.get("route_items", []) for revision in item.get("source_revisions", []))


def _route_shape(state, request, payload, scope):
    learn = _learning()
    rows = learn._list(payload["route_items"], "route_items")
    ids, bound, pages, normalized = [], [], set(), []
    for item in rows:
        fields(item, "item_id", "title", "source_refs", "block_ids")
        require(set(item) <= {"item_id", "title", "source_refs", "block_ids", "prerequisites", "preparation_complete", "source_revisions"},
                "ROUTE_FIELDS", "A route item has its stable identity, topic, sources, prerequisites and prepared blocks.")
        for name in ("item_id", "title"):
            learn._text(item[name], name)
        require(item["item_id"] not in ids, "ROUTE_DUPLICATE", "Route item identities must be distinct.")
        prerequisites = item.get("prerequisites", [])
        require(isinstance(prerequisites, list) and all(isinstance(identity, str) for identity in prerequisites)
                and len(prerequisites) == len(set(prerequisites))
                and all(identity in ids for identity in prerequisites), "ROUTE_PREREQUISITE",
                "Every prerequisite must be an earlier named route item.")
        refs = learn._list(item["source_refs"], "source_refs")
        for ref in refs:
            fields(ref, "page_id", "source_excerpt", "locator")
            require(ref["page_id"] in scope["page_ids"], "BLOCK_OUTSIDE_SCOPE", "Route sources belong to this exact Scope.")
            page = learn._page_current(state, request, ref["page_id"])
            source = get(state, "source", page["source_id"])
            activity = get(state, "activity", payload["activity_id"])
            require(source.get("purpose") not in {"exam_paper", "exam_solution"}, "ASSESSMENT_ISOLATION",
                    "Exam material does not enter a teaching route.")
            require(activity["course_id"] in source["course_ids"], "SOURCE_COURSE_MISMATCH", "Route sources belong to this course.")
            learn._text(ref["source_excerpt"], "source_excerpt")
            learn._text(ref["locator"], "locator")
            require(ref["source_excerpt"] in page["verified_text"], "EXCERPT_MISMATCH", "Route excerpts must occur in the actual page.")
            learn._source_facts(ref, page)
            pages.add(ref["page_id"])
        block_ids = learn._list(item["block_ids"], "block_ids", nonempty=False)
        require(all(isinstance(identity, str) and identity for identity in block_ids)
                and len(set(block_ids)) == len(block_ids), "DUPLICATE_BLOCK", "A topic's prepared blocks are distinct.")
        item_pages = {ref["page_id"] for ref in refs}
        for block_id in block_ids:
            block = learn._read(state, request, "block", block_id)
            require(block["activity_id"] == payload["activity_id"], "BLOCK_ACTIVITY_MISMATCH", "A route cannot adopt another lesson's body.")
            require({ref["page_id"] for ref in block["source_refs"]} <= item_pages,
                    "ROUTE_BLOCK_SOURCE", "A prepared body must fit the sources of its route topic.")
            learn._block_criterion(state, block_id, block)
        revisions = item.get("source_revisions", [])
        require(isinstance(revisions, list), "ROUTE_SOURCE_REVISION", "Source correction history is an ordered list.")
        for revision in revisions:
            _source_revision(state, request, payload["activity_id"], item["item_id"], revision)
        if revisions:
            latest = revisions[-1]
            require(latest["source_refs"] == refs and set(latest["replacement_block_ids"]) <= set(block_ids),
                    "ROUTE_SOURCE_REVISION", "Keep the current correction's reviewed origins and replacement bodies attached.")
        ids.append(item["item_id"])
        bound.extend(block_ids)
        complete = item.get("preparation_complete", bool(block_ids))
        require(type(complete) is bool and (not complete or bool(block_ids)), "ROUTE_PREPARATION_STATE",
                "An unprepared topic cannot claim all its teaching segments are prepared.")
        normalized.append({**deepcopy(item), "prerequisites": deepcopy(prerequisites), "preparation_complete": complete})
    require(pages == set(scope["page_ids"]), "MAP_COVERAGE", "The route must cover all selected pages without invented body blocks.")
    require(len(bound) == len(set(bound)) and bound == payload["block_ids"], "ROUTE_BLOCK_BINDING",
            "Every prepared block belongs to one route item, in teaching order.")
    require(bool(bound), "ROUTE_FIRST_SEGMENT", "Prepare at least the first teaching segment and its criterion.")
    require(bool(normalized[0]["block_ids"]), "ROUTE_FIRST_SEGMENT", "The first route topic needs its first prepared segment.")
    return normalized


def map_create(state, request, payload):
    learn = _learning()
    fields(payload, "lessonmap_id", "activity_id", "scope_id", "block_ids", "route_items")
    require(learn.episode_evidence.rules10(), "RULE_VERSION_REQUIRED", "Segmented routes require rules10.")
    learn._teacher(request)
    learn._new(state, "lessonmap", payload["lessonmap_id"])
    scope = get(state, "scope", payload["scope_id"])
    require(scope["activity_id"] == payload["activity_id"], "SCOPE_ACTIVITY_MISMATCH", "Route and Scope belong to one lesson.")
    route = _route_shape(state, request, payload, scope)
    data = {name: deepcopy(payload[name]) for name in ("activity_id", "scope_id", "block_ids")}
    data.update(page_ids=deepcopy(scope["page_ids"]), route_items=route,
                route_evidence="attributed_source_plan", route_status="awaiting_current_session_read")
    if "sequence_rationale" in payload:
        data["sequence_rationale"] = learn._text(payload["sequence_rationale"], "sequence_rationale")
    return [put("lessonmap", payload["lessonmap_id"], data)]


def adoption_signature(lessonmap):
    # Adding an associated prepared body does not change the source route.
    return digest([{name: row[name] for name in ("item_id", "title", "source_refs", "prerequisites")}
                   for row in lessonmap["route_items"]])


def adopt_route(state, request, session_id, session):
    """Called only after session.opening's full current-session source check."""
    _, candidate = _probe_map(state, session["activity_id"])
    if not candidate or "route_items" not in candidate:
        return
    _, lessonmap = current_map(state, session["activity_id"])
    if lessonmap and "route_items" in lessonmap:
        session["route_adoption"] = {"route_sha256": adoption_signature(lessonmap),
            "scope_id": session["scope_id"], "scan_id": session["scan_id"],
            "session_id": session_id, "teacher": deepcopy(request["actor"])}


def require_adopted(state, session_id, session, lessonmap, block_id):
    if "route_items" not in lessonmap:
        return
    adopted = session.get("route_adoption") or {}
    require(adopted.get("route_sha256") == adoption_signature(lessonmap)
            and adopted.get("session_id") == session_id and adopted.get("scan_id") == session.get("scan_id")
            and adopted.get("scope_id") == session.get("scope_id"), "ROUTE_ADOPTION_REQUIRED",
            "Show and adopt the full source route after this session's actual whole-Scope reading.")
    view = route_view(state, session["activity_id"])
    target = next((row for row in view["items"] if block_id in row["block_ids"]), None)
    require(target is not None, "BLOCK_OUTSIDE_SCOPE", "The body must belong to an adopted route topic.")
    for row in view["items"]:
        if row["item_id"] == target["item_id"]:
            break
        require(row["reconciled"], "ROUTE_PREDECESSOR_PENDING", "Resolve or explicitly defer the earlier route topic before moving past it.")


def _replacement(state, request, old_map, new_map):
    """Keep every unfinished topic and every published explanation traceable."""
    if "route_items" not in old_map:
        return
    require("route_items" in new_map, "ROUTE_HISTORY", "A new map cannot erase this lesson's segmented route.")
    old = {row["item_id"]: row for row in old_map["route_items"]}
    new = {row["item_id"]: row for row in new_map["route_items"]}
    require(set(old) <= set(new), "ROUTE_HISTORY", "Retain all earlier route topics, including those not yet prepared.")
    learn = _learning()
    locked = []
    retired = set()
    for identity, item in old.items():
        successor = new[identity]
        before = item.get("source_revisions", [])
        after = successor.get("source_revisions", [])
        require(after[:len(before)] == before and len(after) in {len(before), len(before) + 1},
                "ROUTE_SOURCE_REVISION", "Retain source revision history and add at most this one reviewed correction.")
        removed = set(item["block_ids"]) - set(successor["block_ids"])
        corrected = len(after) == len(before) + 1
        if corrected:
            revision = after[-1]
            prior = _source_revision(state, request, new_map["activity_id"], identity, revision)
            current_id, _ = _probe_map(state, new_map["activity_id"])
            require(revision["previous_lessonmap_id"] == current_id and prior == item and revision["source_refs"] == successor["source_refs"]
                    and set(revision["replaced_block_ids"]) == removed,
                    "ROUTE_SOURCE_REVISION", "The correction must account for exactly the detached bodies of the currently adopted item.")
            require(not any(row["kind"] == "session" and row["data"].get("activity_id") == new_map["activity_id"]
                            and row["data"].get("status") == "active" for row in state["objects"].values()),
                    "ACTIVE_SESSION", "Close the old technical session before adopting a changed source Scope.")
            for bid in revision["replacement_block_ids"]:
                block = learn._read(state, request, "block", bid)
                require(block.get("status") == "planned" and not block.get("presented_in") and not block.get("responses"),
                        "ROUTE_SOURCE_REVISION", "A newly prepared replacement has not already been taught or answered.")
            retired.update(removed)
        else:
            require(not removed, "ROUTE_HISTORY", "Do not detach a previously adopted body without an explicit source correction.")
        published = any(learn._read(state, request, "block", bid).get("status") != "planned" for bid in item["block_ids"])
        if published:
            locked.append(identity)
            require(corrected or all(item.get(name) == successor.get(name) for name in ("title", "source_refs", "prerequisites")),
                    "ROUTE_PUBLISHED_CHANGED", "Correct published content through its retained correction path; do not rewrite its route origin.")
    new_locked = [row["item_id"] for row in new_map["route_items"] if row["item_id"] in locked]
    require(new_locked == locked, "ROUTE_PUBLISHED_CHANGED", "Retain the order of already published topics.")
    require([bid for bid in new_map["block_ids"] if bid in old_map["block_ids"]] == [bid for bid in old_map["block_ids"] if bid not in retired],
            "ROUTE_HISTORY", "Do not reorder previously adopted prepared bodies.")


def validate_replacement(state, request, activity, new_map):
    if not activity.get("preparation_id"):
        return
    _, candidate = _probe_map(state, new_map["activity_id"])
    if not candidate or "route_items" not in candidate:
        return
    old_map_id, old = current_map(state, new_map["activity_id"])
    _replacement(state, request, old, new_map)
    if "route_items" in old and old != new_map:
        before = {item["item_id"]: item for item in old["route_items"]}
        activity.setdefault("route_revisions", []).append({
            "previous_preparation_id": activity["preparation_id"], "previous_lessonmap_id": old_map_id,
            "previous_route_sha256": adoption_signature(old), "route_sha256": adoption_signature(new_map),
            "changed_item_ids": [item["item_id"] for item in new_map["route_items"] if before.get(item["item_id"]) != item],
            "teacher": deepcopy(request["actor"]), "revision": state["revision"] + 1})


def prepare_next(state, request, payload):
    """Use the same existing atomic validators, adding one route-bound segment."""
    learn = _learning()
    required = {"session_id", "lessonmap_id", "preparation_id", "after_block_id", "reason", "block", "criterion", "route_item_id"}
    fields(payload, *sorted(required))
    require(set(payload) <= required | {"route_items", "route_item_complete"}, "CONTINUATION_FIELDS", "Only route association and future route revisions extend continuation.")
    learn._teacher(request)
    session, activity, course = learn._context(state, request, payload["session_id"])
    require(learn._textbook(course, activity), "TEXTBOOK_LESSON_REQUIRED", "Prepare a textbook lesson segment.")
    require(not any(ticket.get("session_id") == payload["session_id"] and ticket.get("purpose") == "next_block"
                    and ticket.get("status") == "issued" for _, ticket in learn._objects(state, "ticket")),
            "TICKET_ALREADY_ISSUED", "A continuation cannot replace an unused permission's exact body.")
    previous = get(state, "preparation", session["preparation_id"])
    old = get(state, "lessonmap", previous["lessonmap_id"])
    require("route_items" in old, "ROUTE_REQUIRED", "Use ordinary continuation for a legacy whole-lesson map.")
    require(payload["after_block_id"] in old["block_ids"], "CONTINUATION_ANCHOR", "Keep an adopted predecessor block.")
    learn._text(payload["reason"], "reason")
    block, criterion = payload["block"], payload["criterion"]
    require(isinstance(block, dict) and set(block) <= {"block_id", "teacher_title", "source_role", "source_refs", "body", "teaching_arrangement"},
            "CONTINUATION_BLOCK", "Supply one new inline body for this lesson.")
    fields(block, "block_id", "teacher_title", "source_role", "source_refs", "body")
    require(block["source_role"] != "teacher_generated", "SUPPLEMENT_OPT_IN_REQUIRED", "Extra practice retains its explicit opt-in route.")
    require(isinstance(criterion, dict) and set(criterion) == {"criterion_id", "rubric"}, "CONTINUATION_CRITERION", "Supply its own new understanding criterion.")
    route = deepcopy(payload.get("route_items", old["route_items"]))
    target = next((item for item in route if item.get("item_id") == payload["route_item_id"]), None)
    require(target is not None, "ROUTE_ITEM_REQUIRED", "Bind the body to a named route topic.")
    target["block_ids"].append(block["block_id"])
    target["preparation_complete"] = payload.get("route_item_complete", True)
    block_ids = [bid for item in route for bid in item["block_ids"]]
    require(block_ids.index(block["block_id"]) == block_ids.index(payload["after_block_id"]) + 1,
            "CONTINUATION_ANCHOR", "Insert the new body immediately after its named prepared predecessor.")
    working = {**state, "objects": dict(state["objects"])}
    local_request = {**request, "expected": dict(request.get("expected", {}))}
    effects = {}

    def stage(rows):
        for effect in rows:
            name = key(effect["kind"], effect["id"])
            existing = state["objects"].get(name)
            current_version = existing["version"] if existing else state["revision"]
            working["objects"][name] = {"kind": effect["kind"], "id": effect["id"],
                                       "version": current_version, "data": deepcopy(effect["data"])}
            if existing is None:
                local_request["expected"][name] = current_version
            effects[name] = effect

    stage(learn._block_create(working, local_request, {**block, "activity_id": session["activity_id"]}))
    stage(learn._criterion_create(working, local_request, {**criterion, "target_kind": "block", "target_id": block["block_id"]}))
    stage(map_create(working, local_request, {"lessonmap_id": payload["lessonmap_id"], "activity_id": session["activity_id"],
          "scope_id": session["scope_id"], "block_ids": block_ids, "route_items": route, "sequence_rationale": payload["reason"]}))
    new_map = get(working, "lessonmap", payload["lessonmap_id"])
    _replacement(working, local_request, old, new_map)
    rows = learn._prepare(working, local_request, {"preparation_id": payload["preparation_id"], "activity_id": session["activity_id"],
        "scope_id": session["scope_id"], "lessonmap_id": payload["lessonmap_id"], "receipts": deepcopy(previous["receipts"])}, reuse_receipts=True)
    rows[0]["data"]["continuation"] = {"session_id": payload["session_id"], "previous_preparation_id": session["preparation_id"],
        "previous_lessonmap_id": previous["lessonmap_id"], "added_block_id": block["block_id"], "route_item_id": payload["route_item_id"],
        "after_block_id": payload["after_block_id"], "reason": payload["reason"]}
    stage(rows)
    session["preparation_id"] = payload["preparation_id"]
    if adoption_signature(old) != adoption_signature(new_map):
        session.pop("route_adoption", None)
    stage([put("session", payload["session_id"], session)])
    return list(effects.values())


def route_view(state, activity_id, read=None):
    """Shared denominator for recovery, progress, exports and activity close."""
    # Absence of the new route is a legacy compatibility probe, not a new
    # mutation dependency for unrelated group/exercise or old close actions.
    _, candidate = _probe_map(state, activity_id)
    if not candidate or "route_items" not in candidate:
        return None
    read = read or (lambda kind, identity: get(state, kind, identity))
    map_id, lessonmap = current_map(state, activity_id, read)
    activity = read("activity", activity_id)
    decisions = activity.get("route_decisions", {})
    items = []
    for item in lessonmap["route_items"]:
        blocks = [read("block", bid) for bid in item["block_ids"]]
        complete = item["preparation_complete"]
        covered = bool(blocks) and complete and all(block.get("coverage") == "covered" for block in blocks)
        decision = decisions.get(item["item_id"], {})
        if decision.get("route_item_sha256") != digest({name: item[name] for name in ("item_id", "title", "source_refs", "prerequisites")}):
            decision = {}
        if covered:
            coverage = "covered"
        elif decision:
            coverage = decision["coverage"]
        elif blocks and complete and all(block.get("coverage") in {"covered", "explicitly_deferred", "outside_active_lesson_boundary"} for block in blocks):
            coverage = "explicitly_deferred"
        else:
            coverage = "uncovered"
        presented = [bid for bid, block in zip(item["block_ids"], blocks)
                     if block.get("presented_in") or block.get("status") in {"presented", "understood", "feeling_recorded", "deferred"}]
        status = ("understood" if covered else "deferred" if coverage == "explicitly_deferred" else
                  "outside_boundary" if coverage == "outside_active_lesson_boundary" else
                  "partially_understood" if blocks and not complete and all(block.get("coverage") == "covered" for block in blocks) else
                  "presented" if presented else "prepared" if blocks else "unprepared")
        items.append({**deepcopy(item), "coverage": coverage, "status": status, "presented_block_ids": presented,
                      "understood_block_ids": [bid for bid, block in zip(item["block_ids"], blocks) if block.get("coverage") == "covered"],
                      "unprepared_remainder": not complete,
                      "reconciled": coverage in {"covered", "explicitly_deferred", "outside_active_lesson_boundary"},
                      "decision": deepcopy(decision) or None})
        history = _historical_blocks(item, read)
        if history:
            items[-1]["historical_blocks"] = history
    return {"lessonmap_id": map_id, "route_sha256": adoption_signature(lessonmap), "total": len(items),
            "covered": sum(row["coverage"] == "covered" for row in items),
            "deferred": sum(row["coverage"] == "explicitly_deferred" for row in items),
            "outside_boundary": sum(row["coverage"] == "outside_active_lesson_boundary" for row in items),
            "unprepared": sum(row["status"] == "unprepared" for row in items), "items": items,
            **({"historical_feedback_pending": [row for item in items for row in item.get("historical_blocks", [])
                                                 if row["pending_response_ids"] or row["awaiting_answer"]]}
               if any(item.get("source_revisions") for item in items) else {})}


def _historical_blocks(item, read):
    result, seen = [], set()
    for revision in item.get("source_revisions", []):
        for block_id in revision["replaced_block_ids"]:
            if block_id in seen:
                continue
            seen.add(block_id)
            block = read("block", block_id)
            judged = {row.get("response_id") for row in block.get("judgments", [])}
            pending = [row["response_id"] for row in block.get("responses", []) if row["response_id"] not in judged]
            presented = bool(block.get("presented_in"))
            result.append({"block_id": block_id, "criterion_id": block.get("criterion_id"),
                           "body_sha256": block["body_sha256"], "source_refs": deepcopy(block["source_refs"]),
                           "status": block["status"], "coverage": block.get("coverage"),
                           "pending_response_ids": pending,
                           "awaiting_answer": presented and not block.get("responses") and block.get("coverage") not in
                               {"covered", "explicitly_deferred", "outside_active_lesson_boundary"},
                           "replacement_block_ids": deepcopy(revision["replacement_block_ids"]),
                           "previous_lessonmap_id": revision["previous_lessonmap_id"]})
    return result


def close_missing_items(state, activity_id, blocks, read):
    route = route_view(state, activity_id, read)
    if not route:
        return blocks
    historical = {row["block_id"]: row for item in route["items"] for row in item.get("historical_blocks", [])}
    adjusted = []
    for block_id, block in blocks:
        history = historical.get(block_id)
        if history:
            # The immutable original is neither retaught nor marked understood.
            # Its answered feedback remains a separate, visible obligation.
            pending = bool(history["pending_response_ids"] or history["awaiting_answer"])
            block = {**block, "original_coverage": block.get("coverage"),
                     "coverage": "uncovered" if pending else "outside_active_lesson_boundary",
                     "source_revision": deepcopy(history)}
        adjusted.append((block_id, block))
    # Actual body blocks retain their real criteria and judgments. These rows
    # are route obligations only; no fictitious block objects are written.
    missing = [("route:" + item["item_id"], {"activity_id": activity_id, "teacher_title": item["title"],
                "route_item_id": item["item_id"], "coverage": item["coverage"], "status": item["status"]})
               for item in route["items"] if not item["block_ids"] or not item["preparation_complete"]]
    return adjusted + missing


def coverage_decide(state, request, payload):
    learn = _learning()
    fields(payload, "activity_id", "route_item_id", "coverage", "reason")
    student = learn.require_student(request)
    activity, _ = learn._course_activity(state, request, payload["activity_id"])
    route = route_view(state, payload["activity_id"])
    item = next((row for row in (route or {}).get("items", []) if row["item_id"] == payload["route_item_id"]), None)
    require(item is not None, "ROUTE_ITEM_REQUIRED", "Name a route topic of this lesson.")
    require(payload["coverage"] in {"explicitly_deferred", "outside_active_lesson_boundary"}, "INVALID_COVERAGE", "Only actual teaching and understanding establish covered.")
    require(item["coverage"] != "covered", "COVERAGE_HISTORY", "Preserve completed coverage.")
    learn._text(payload["reason"], "reason")
    decision = {"coverage": payload["coverage"], "reason": payload["reason"], "student": student,
                "route_item_sha256": digest({name: item[name] for name in ("item_id", "title", "source_refs", "prerequisites")})}
    activity.setdefault("route_decisions", {})[payload["route_item_id"]] = decision
    effects = [put("activity", payload["activity_id"], activity)]
    for bid in item["block_ids"]:
        block = learn._read(state, request, "block", bid)
        if block.get("coverage") != "covered":
            block.update(coverage=payload["coverage"], coverage_decision=deepcopy(decision))
            effects.append(put("block", bid, block))
    return effects


def route_markdown(state, activity_id, language="en"):
    route = route_view(state, activity_id)
    if not route:
        return ""
    zh = language == "zh"
    text = "## 本讲路线与准备状态\n\n" if zh else "## Lesson route and preparation\n\n"
    labels = {"unprepared": "尚未备课" if zh else "not prepared", "prepared": "已备待讲" if zh else "prepared, not presented",
              "presented": "已讲待确认" if zh else "presented, awaiting confirmation", "understood": "理解已确认" if zh else "understanding confirmed",
              "partially_understood": "已讲部分理解已确认，余段尚未备课" if zh else "presented segments understood; remainder not prepared",
              "deferred": "明确暂缓" if zh else "explicitly deferred", "outside_boundary": "明确在范围外" if zh else "explicitly outside boundary"}
    for row in route["items"]:
        text += "- " + row["title"] + " · " + labels[row["status"]] + "\n"
        for history in row.get("historical_blocks", []):
            pending = history["pending_response_ids"]
            label = ("旧稿原答待评：" if zh else "Original answer still awaits feedback: ") if pending else (
                "旧稿等待作答或明确处理：" if zh else "Original presentation awaits an answer or explicit handling: ") if history["awaiting_answer"] else (
                "旧稿与原评阅保留：" if zh else "Original body and judgments retained: ")
            text += "  - " + label + history["block_id"] + (" (" + ", ".join(pending) + ")" if pending else "") + "\n"
    return text + "\n"


def context_page_ids(state, request, session):
    """Feedback on a shown segment checks that segment and its prerequisites.

    New teaching, legacy lessons and uncertain provenance retain the whole-Scope
    check. The narrower path cannot issue or consume any delivery permission.
    """
    scope = get(state, "scope", session["scope_id"])
    full = scope["page_ids"]
    if request.get("action") not in {"comprehension.submit", "comprehension.record", "comprehension.assess", "comprehension.correct"}:
        return full
    _, candidate = _probe_map(state, session["activity_id"])
    if not candidate or "route_items" not in candidate:
        return full
    _, lessonmap = current_map(state, session["activity_id"])
    payload = request.get("payload", {})
    cursor = get(state, "cursor", session["activity_id"], False) or {}
    block_id = payload.get("block_id")
    if not block_id or cursor.get("block_id") != block_id:
        return full
    block = _learning()._read(state, request, "block", block_id)
    adopted = session.get("route_adoption") or {}
    if not (block.get("presented_in") and block.get("activity_id") == session["activity_id"]
            and adopted.get("route_sha256") == adoption_signature(lessonmap)
            and adopted.get("scan_id") == session.get("scan_id")
            and adopted.get("session_id") == payload.get("session_id")
            and adopted.get("scope_id") == session.get("scope_id")):
        return full
    by_id = {item["item_id"]: item for item in lessonmap["route_items"]}
    target = next((item for item in by_id.values() if block_id in item["block_ids"]), None)
    if target is None:
        return full
    pending, visited = [target["item_id"]], set()
    pages = {ref["page_id"] for ref in block["source_refs"]}
    while pending:
        identity = pending.pop()
        if identity in visited:
            continue
        item = by_id.get(identity)
        if item is None:
            return full
        visited.add(identity)
        pages.update(ref["page_id"] for ref in item["source_refs"])
        pending.extend(item["prerequisites"])
    return [page for page in full if page in pages] if pages and pages <= set(full) else full
