"""Pure course-local membership, versioned teacher links and reachability."""

def _mapping(value):
    return value if isinstance(value, dict) else {}


_THREAD_KINDS = ("activity", "block", "question", "study_note", "attempt", "exercise", "reflection", "thought")
_RELATIONS = {f"[r5i:{name}]": name for name in ("via", "needs", "trial")}


def _valid_row(key, row):
    identity, number = row.get("id"), row.get("version")
    return (isinstance(identity, str) and identity.strip() and key == f"{row['kind']}/{identity}"
            and type(number) is int and number > 0 and isinstance(row.get("data"), dict))


def _thread_nodes(state, course_id):
    """Only local objects, with agreement between course and activity ownership."""
    objects = state["objects"]
    course = _mapping(objects.get(f"course/{course_id}"))
    if (not isinstance(course_id, str) or not course_id.strip() or course.get("kind") != "course"
            or not _valid_row(f"course/{course_id}", course)):
        return {}
    nodes = {}
    for key, row in objects.items():
        kind = _mapping(row).get("kind")
        if kind not in _THREAD_KINDS or not _valid_row(key, row):
            continue
        identity, data = row["id"], row["data"]
        if (data.get("scope") == "global" or data.get("reading_id") or data.get("dialogue_id")
                or data.get("course_id", course_id) != course_id):
            continue
        if kind in ("activity", "reflection", "thought") and data.get("course_id") != course_id:
            continue
        if kind == "activity" and data.get("activity_id", identity) != identity:
            continue
        if kind == "exercise" and data.get("activity_id") != identity:
            continue
        nodes[kind, identity] = row
    # The activity itself need not precede its children in the snapshot.
    for key, row in list(nodes.items()):
        aid = row["data"].get("activity_id")
        if key[0] == "activity" or (key[0] in ("reflection", "thought") and aid is None):
            continue
        if not isinstance(aid, str) or ("activity", aid) not in nodes:
            del nodes[key]
    return nodes


def relation_marker(text):
    if isinstance(text, str):
        first, _, reason = text.partition("\n")
        if reason.strip():
            return _RELATIONS.get(first.removesuffix("\r"))
    return None


def _bindings(review, nodes, *, outside=None):
    """Accept a whole bound group or none. Never infer links from free text."""
    refs = review.get("source_refs")
    reviewer = _mapping(review.get("reviewer"))
    if (not isinstance(refs, list) or reviewer.get("role") not in ("teacher", "student", "system", "external")
            or not all(isinstance(reviewer.get(k), str) and reviewer[k] for k in ("source", "text"))):
        return {}
    bound = {}
    for ref in refs:
        if not isinstance(ref, dict) or set(ref) != {"kind", "id", "version"}:
            return {}
        source = ref["kind"], ref["id"]
        number = ref["version"]
        if (not all(isinstance(x, str) for x in source) or source in bound
                or type(number) is not int or number <= 0):
            return {}
        if source not in nodes:
            if outside is None or source[0] not in _THREAD_KINDS:
                return {}
            outside.add(source)
        elif number > nodes[source]["version"]:
            return {}
        bound[source] = number
    return bound


def _withdrawals(review):
    """Only leading, standalone teacher declarations followed by a reason can release a source."""
    if review["reviewer"]["role"] != "teacher":
        return set()
    markers = set()
    lines = review["observation"].split("\n")[1:]
    for position, line in enumerate(lines):
        line = line.removesuffix("\r")
        if line.startswith("[withdraw"):
            markers.add(line)
        else:
            return markers if any(part.strip() and not part.lstrip().startswith("[withdraw")
                                  for part in lines[position:]) else set()
    return set()


def _omitted_needs(reviews, groups, outside_scope):
    # Keep each source's last explicit position across repeated partial replacements.
    # Unknown membership in a restricted snapshot can only withhold a recommendation.
    positions = {}
    possible = {}
    latest = {}
    for index, (relation, bound) in groups.items():
        if relation != "needs":
            continue
        released = _withdrawals(reviews[index])
        if index in outside_scope:
            unknown = outside_scope[index]
            # Whenever the earlier group belongs, a later verified append with
            # the same (or fewer) unknown members also belongs. It can then
            # renew a listed source or explicitly withdraw its exact position.
            possible = {marker: point for marker, point in possible.items()
                        if not (unknown <= point[1] and (point[0] in bound or marker in released))}
            possible.update({f"[withdraw {index}/{j}]": (source, unknown) for j, source in enumerate(bound)})
            continue
        latest = bound
        if released:
            positions = {source: point for source, point in positions.items()
                         if f"[withdraw {point[1]}/{point[2]}]" not in released}
        if possible:
            possible = {marker: point for marker, point in possible.items()
                        if point[0] not in bound and marker not in released}
        for j, (source, version) in enumerate(bound.items()):
            positions[source] = (version, index, j)
    return [(source, *point) for source, point in positions.items() if source not in latest], bool(possible)


def _thread_edges(state, nodes, *, targets=None, gaps=None, omissions=None, scope_gaps=None):
    """Check just the requested owners. Their dependencies still use the full local scope."""
    lookup = getattr(state, "_append_lookup", None)
    origins = lookup("reviews") if lookup else None
    owners = nodes if targets is None else targets
    for target in owners:
        if target not in nodes or target[0] != "reflection":
            continue
        row = nodes[target]
        reviews = row["data"].get("reviews")
        if not isinstance(reviews, list):
            continue
        groups, outside_scope = {}, {}
        for index, review in enumerate(reviews):
            relation = relation_marker(_mapping(review).get("observation"))
            if not relation:
                continue
            outside = set() if scope_gaps is not None and relation == "needs" else None
            bound = _bindings(review, nodes, outside=outside)
            # A self-dependency is stale as soon as the review is appended.
            # Skip the whole group without displacing the last usable one.
            if not bound or (relation == "needs" and target in bound):
                continue
            if outside:
                outside_scope[index] = outside
            groups[index] = relation, bound
        if not groups:
            continue
        if origins:
            refs = {i: {f"{k}/{identity}": v for (k, identity), v in bound.items()}
                    for i, (_, bound) in groups.items()}
            written = origins(f"reflection/{target[1]}", row["version"], reviews, refs)
        else:
            # Standalone research snapshots already carry the append revision.
            # An ordinary unverified review must not inherit the target's latest version.
            written = {i: _mapping(reviews[i].get("experience")).get("revision") for i in groups}
        for index, (_, bound) in list(groups.items()):
            version = written.get(index)
            if type(version) is not int or not max(bound.values()) < version <= row["version"]:
                del groups[index]
                if index in outside_scope:
                    # Missing membership cannot turn unverifiable history into
                    # positive clearance for a restricted recipient.
                    scope_gaps.add(target)
                elif gaps is not None:
                    gaps.append((target, index))
        if omissions is not None or scope_gaps is not None:
            missing, uncertain = _omitted_needs(reviews, groups, outside_scope)
            if omissions is not None:
                omissions.extend((target, *entry) for entry in missing)
            if uncertain:
                scope_gaps.add(target)
        for index in outside_scope:
            groups.pop(index, None)
        last_needs = next((i for i in reversed(groups) if groups[i][0] == "needs"), None)
        for index, (relation, bound) in groups.items():
            if relation != "needs" or index == last_needs:
                for source, number in bound.items():
                    yield source, target, relation, index, number


def _reachable(seeds, links):
    reached = set(seeds)
    pending = list(reached)
    while pending:
        for other in links.get(pending.pop(), ()):
            if other not in reached:
                reached.add(other)
                pending.append(other)
    return reached


def method_assessment(state, kind, identity, *, restricted=False):
    """One current-practice test shared by discovery, use and recommendation.

    Historical rows remain inspectable. Only explicit substantive dependencies
    cause a source correction to invalidate another method; tags and via/trial
    links never become evidence by being near a method.
    """
    row = state.get("objects", {}).get(f"{kind}/{identity}")
    if not row:
        return {"usable": False, "status": "historical", "pending_reasons": ["method_missing"]}
    data = _mapping(row.get("data"))
    local_graphs = {}
    seen = set()

    def local_graph(course_id):
        if course_id not in local_graphs:
            nodes = _thread_nodes(state, course_id)
            incoming, gaps, omissions = {}, [], []
            scope_gaps = set() if restricted else None
            for source, target, relation, _, number in _thread_edges(
                    state, nodes, gaps=gaps, omissions=omissions, scope_gaps=scope_gaps):
                if relation == "needs":
                    incoming.setdefault(target, []).append((source, number))
            unverified = {target for target, _ in gaps} | (scope_gaps or set())
            local_graphs[course_id] = nodes, incoming, unverified, {entry[0] for entry in omissions}
        return local_graphs[course_id]

    def inspect(key):
        if key in seen:
            return {"dependency_cycle"}
        seen.add(key)
        source_row = state.get("objects", {}).get(f"{key[0]}/{key[1]}")
        if not source_row:
            seen.remove(key)
            return {"source_unavailable"}
        value = _mapping(source_row.get("data"))
        reasons = set()
        if (value.get("retired") or value.get("status") in {"retired", "withdrawn", "rejected", "revoked"}
                or value.get("method_status") == "superseded"):
            reasons.add("method_inactive")
        if value.get("history_only") or value.get("migration_requires_reconciliation"):
            reasons.add("record_requires_reconciliation")
        reviews = value.get("reviews", [])
        reviews = reviews if isinstance(reviews, list) else []
        # Only a reflection with actual directed local links needs its course
        # graph. A pattern supported by named reviews must not acquire an
        # unrelated course-wide read dependency merely to check those reviews.
        has_needs = any(relation_marker(_mapping(review).get("observation")) == "needs" for review in reviews)
        nodes, incoming, unverified, omitted = (local_graph(value["course_id"])
                                                if key[0] == "reflection" and value.get("course_id") and has_needs
                                                else ({}, {}, set(), set()))
        structured = [(n, review) for n, review in enumerate(reviews)
                      if isinstance(_mapping(review).get("experience"), dict)]
        if structured:
            number, review = structured[-1]
            experience = review["experience"]
            if experience.get("status") in {"parked", "withdrawn"}:
                reasons.add("research_inactive")
            if number != len(reviews) - 1:
                reasons.add("later_correction_requires_review")
            if experience.get("schema") != 1 or experience.get("vocab_version") != 1:
                reasons.add("condition_definition_unverified")
            versions = experience.get("term_versions")
            if not isinstance(versions, dict):
                reasons.add("condition_definition_unverified")
            elif value.get("course_id"):
                from t2ag_next.domains.experience_terms import term_index
                index = term_index(state, value["course_id"])
                if any(code not in index or index[code].get("version") != version
                       or index[code].get("status") != "active" or not index[code].get("relations_valid", True)
                       for code, version in versions.items()):
                    reasons.add("term_definition_changed")
        # Global and reading-scoped legacy reflections have no course thread
        # graph. Their explicitly marked last needs group still pins sources.
        if key not in nodes:
            needs = next((review for review in reversed(reviews)
                          if relation_marker(_mapping(review).get("observation")) == "needs"), None)
            for ref in _mapping(needs).get("source_refs", []):
                if not isinstance(ref, dict) or set(ref) != {"kind", "id", "version"}:
                    reasons.add("dependency_binding_unverified")
                    continue
                source = state.get("objects", {}).get(f'{ref["kind"]}/{ref["id"]}')
                if not source or source.get("version") != ref["version"] or inspect((ref["kind"], ref["id"])):
                    reasons.add("dependency_requires_review")
        if key[0] == "pattern":
            for ref in value.get("method_evidence", []):
                if not isinstance(ref, dict) or set(ref) != {"kind", "id", "version"}:
                    reasons.add("dependency_binding_unverified")
                    continue
                source_key = ref["kind"], ref["id"]
                # Converting an existing pattern cites its own pre-definition
                # version as admission history, not a self-dependency.
                if source_key == key:
                    continue
                source = state.get("objects", {}).get(f'{ref["kind"]}/{ref["id"]}')
                if not source or source.get("version") != ref["version"] or inspect(source_key):
                    reasons.add("dependency_requires_review")
        if key in unverified:
            reasons.add("dependency_binding_unverified")
        if key in omitted:
            reasons.add("dependency_omitted")
        for source, number in incoming.get(key, []):
            source_data = nodes[source]["data"]
            if nodes[source]["version"] != number:
                reasons.add("dependency_requires_review")
            if source[0] == "thought":
                from t2ag_next.domains.originals import thought_original_issue
                if thought_original_issue(state, source_data):
                    reasons.add("dependency_requires_review")
            if inspect(source):
                reasons.add("dependency_requires_review")
        seen.remove(key)
        return reasons

    reasons = inspect((kind, identity))
    inactive = bool(reasons & {"method_inactive", "research_inactive"})
    return {"usable": not reasons, "status": "historical" if inactive else "pending_review" if reasons else "current",
            "pending_reasons": sorted(reasons)}
