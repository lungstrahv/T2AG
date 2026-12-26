"""Optional teacher pointers. Never infer chronology, permission or mastery."""

from collections import defaultdict

from t2ag_next.core.model import version
from t2ag_next.domains.originals import thought_original_issue
from t2ag_next.domains.reflection_links import (
    _RELATIONS, _THREAD_KINDS, _bindings, _mapping, _reachable, _thread_edges, _thread_nodes, _valid_row,
)


# The remaining steps use the existing read, inspect and attributed actions.
# A preference can only narrow or restore what ships in this edition.
AVAILABLE = frozenset("123456")


def enabled_items(student, course_id, *, current=None):
    """Resolve each switch separately. A pause belongs only to the caller."""
    prefs = _mapping(student.get("r5i_preferences"))
    local = _mapping(prefs.get("courses")).get(course_id) if course_id else None
    layers = (_mapping(current), _mapping(local), _mapping(prefs.get("global")))
    return {key for key in AVAILABLE
            if next((layer[key] for layer in layers if isinstance(layer.get(key), bool)), True)}


def _pointer(state, kind, identity):
    return {"kind": kind, "id": identity, "version": version(state, kind, identity)}


def thread_map(state, course_id, *, activity_id=None):
    """Find related pointers in either direction, but pass rechecks only downstream via needs."""
    return _project_threads(state, _thread_nodes(state, course_id), activity_id)


def _visible_threads(state, nodes, activity_id, gaps=None):
    """Use exactly the same bound groups and activity visibility for both reports."""
    omissions = []
    edges = list(_thread_edges(state, nodes, gaps=gaps, omissions=omissions))
    neighbors, dependents = defaultdict(set), defaultdict(set)
    for source, target, relation, _, _ in edges:
        neighbors[source].add(target)
        neighbors[target].add(source)
        if relation == "needs":
            dependents[source].add(target)
    # An unexplained omission can lead back to the activity where its
    # source was recorded. Keep it separate from the current bound edges.
    for target, source, _, _, _ in omissions:
        neighbors[source].add(target)
        neighbors[target].add(source)
        dependents[source].add(target)

    selected = nodes
    if activity_id is not None:
        seeds = (key for key, row in nodes.items() if key == ("activity", activity_id)
                 or row["data"].get("activity_id") == activity_id)
        selected = _reachable(seeds, neighbors)
        edges = [edge for edge in edges if edge[1] in selected]
        omissions = [item for item in omissions if item[0] in selected]
    reflections = [key for key in nodes if key[0] == "reflection" and key in selected]
    return reflections, edges, dependents, omissions


def _impact(state, reflections, edges, dependents, changed):
    affected = _reachable(changed, dependents)
    # A lead is a place to look, never a reason to invalidate its own dependents.
    leads = {target for source, target, relation, _, _ in edges
             if relation in ("via", "trial") and source in affected and target not in affected}
    return {
        "recheck": [_pointer(state, *key) for key in reflections if key in affected],
        "leads": [_pointer(state, *key) for key in reflections if key in leads],
    }


def original_impact(state, course_id, changed, *, activity_id=None):
    """Project a caller's identified source changes without altering the stored graph."""
    nodes = _thread_nodes(state, course_id)
    reflections, edges, dependents, _ = _visible_threads(state, nodes, activity_id)
    return _impact(state, reflections, edges, dependents, {key for key in changed if key in nodes})


def _project_threads(state, nodes, activity_id):
    gaps = []
    reflections, edges, dependents, omissions = _visible_threads(state, nodes, activity_id, gaps)
    if not reflections:
        return {}
    changed = {target for source, target, relation, _, number in edges
               if relation == "needs" and nodes[source]["version"] != number}
    changed.update(target for target, *_ in omissions)
    recheck = _reachable(changed, dependents)
    # An original can change without a new version of the thought quoting it.
    # Only check thoughts already cited on the visible graph.
    cited = dict.fromkeys(source for source, *_ in edges if source[0] == "thought")
    issues = {key: reason for key in cited if (reason := thought_original_issue(state, nodes[key]["data"]))}
    extra = {}
    if issues:
        impact = _impact(state, reflections, edges, dependents, issues)
        recheck.update((p["kind"], p["id"]) for p in impact["recheck"])
        extra = {"original_issues": [{"thought": _pointer(state, *key), "reason": reason}
                                    for key, reason in issues.items()], "original_impact": impact}
    selected = set(reflections)
    unverified = [{"target": _pointer(state, *target), "review_index": index}
                  for target, index in gaps if target in selected]
    return {
        "reflections": [_pointer(state, *key) for key in reflections],
        **({"unverified_bindings": unverified} if unverified else {}),
        **({"omitted_dependencies": [
            {"target": _pointer(state, *target), "review_index": review_index, "source_index": source_index,
             "source": {"kind": source[0], "id": source[1], "version": number,
                        "current_version": nodes[source]["version"]}}
            for target, source, number, review_index, source_index in omissions]} if omissions else {}),
        "edges": [{"relation": relation, "review_index": index, "target": _pointer(state, *target),
                   "source": {"kind": source[0], "id": source[1], "version": number,
                              "current_version": nodes[source]["version"]}}
                  for source, target, relation, index, number in edges],
        "recheck": [_pointer(state, *key) for key in reflections if key in recheck],
        **extra,
    }


def _material(state, draft):
    activity_id = draft["activity_id"]
    # Keep student and teacher text in the original objects. In particular, a
    # saved note may be a later transcript, not an event at its save revision.
    notes = [_pointer(state, "study_note", row["id"]) for row in state["objects"].values()
             if row["kind"] == "study_note" and row["data"].get("activity_id") == activity_id]
    questions = [_pointer(state, "question", q["id"])
                 for group in ("unresolved_questions", "resolved_questions") for q in draft[group]]
    prompts = []
    if draft["activity_type"] == "exercise":
        if version(state, "exercise", activity_id) is not None:
            prompts.append(_pointer(state, "exercise", activity_id))
    else:
        prompts = [_pointer(state, "block", row["block_id"]) for row in draft["coverage"]["items"]]
    responses = []
    for original in draft["original_responses"]:
        episode = original["episode"]
        responses.append({**episode, "version": version(state, episode["kind"], episode["id"])})
    return {"prompts": prompts, "responses": responses, "questions": questions, "notes": notes,
            "turn_order": "unknown", "missing": [key for key, values in (
                ("prompts", prompts), ("responses", responses), ("notes", notes)) if not values]}


def _related_reviews(state, nodes, activity_id):
    """Find candidates by explicit object reference, never by nearby text.

    A review can cite several objects or a whole block. The reader still
    checks the particular member, version and all competing observations.
    """
    for key, row in state["objects"].items():
        if _mapping(row).get("kind") != "reflection" or not _valid_row(key, row):
            continue
        data = row["data"]
        # Ordinary global leads remain available outside the course thread map.
        if data.get("scope") == "global":
            if any(data.get(k) for k in ("course_id", "activity_id", "reading_id", "dialogue_id")):
                continue
        elif ("reflection", row["id"]) not in nodes:
            continue
        reviews = data.get("reviews")
        if not isinstance(reviews, list):
            continue
        matches = []
        for review in reviews:
            refs = _mapping(review).get("source_refs")
            if not isinstance(refs, list):
                continue
            for ref in refs:
                if not isinstance(ref, dict):
                    continue
                kind, identity = ref.get("kind"), ref.get("id")
                if (kind not in ("attempt", "block", "study_note", "question", "exercise")
                        or not isinstance(identity, str)):
                    continue
                source = nodes.get((kind, identity))
                if source and source["data"].get("activity_id") == activity_id:
                    number = ref.get("version")
                    if number is not None and (type(number) is not int or not 0 < number <= source["version"]):
                        continue
                    matches.append({"kind": kind, "id": identity, "version": number,
                                    "current_version": source["version"]})
        if matches:
            yield {**_pointer(state, "reflection", row["id"]), "check_sources": matches}


def close_supplement(state, course_id, draft, *, current=None):
    """Separate teacher-only leads from the evidence used to propose closure."""
    student = state["objects"].get("student/current", {}).get("data", {})
    active = enabled_items(student, course_id, current=current)
    result = {}
    if "1" in active:
        result["material"] = _material(state, draft)
    if "2" in active:
        nodes = _thread_nodes(state, course_id)
        # A recorded assistance level alone does not cover intervening turns.
        result["reconsider"] = {
            "help_to_check": [e["episode"] for e in draft["evidence"] if e["help_coverage"] != "complete"],
            "review_candidates": list(_related_reviews(state, nodes, draft["activity_id"])),
        }
        threads = _project_threads(state, nodes, draft["activity_id"])
        if threads:
            result["reconsider"]["thread_map"] = threads
    return result
