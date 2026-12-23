"""Teacher's read-only originals for one preparation, independent of optional leads."""

from collections import defaultdict
from copy import deepcopy
import re

from t2ag_next.core.model import require
from t2ag_next.domains.course import episode_evidence, knowledge
from t2ag_next.service.r5i import _reachable, _valid_row


_LOCAL = ("block", "exercise", "problem", "attempt", "question", "study_note", "checkpoint")
_WRITINGS = ("thought", "reflection")


def _pointer(row):
    return {key: row[key] for key in ("kind", "id", "version")}


def _identity(ref):
    if isinstance(ref, dict) and all(isinstance(ref.get(k), str) and ref[k].strip() for k in ("kind", "id")):
        return ref["kind"], ref["id"]
    return None


def _legacy_scope(state, row, course, aid):
    """Check both migration locators. A lesson number alone cannot establish its course."""
    legacy = row["data"].get("legacy")
    path = legacy.get("legacy_path") if isinstance(legacy, dict) else None
    matched = False
    for value in (path, row["id"]):
        if not isinstance(value, str) or not re.match(r"(?:main/)?40_course/", value):
            continue
        parts = value.removeprefix("main/").split("/")
        if parts[1] != course or ".." in parts:
            return "conflict"
        if len(parts) >= 5 and parts[2] in ("lessons", "exercises"):
            if (len(parts) != 5 or not re.fullmatch(parts[2][:-1] + r"\d+", parts[3])
                    or not parts[4] or f"{course}/{parts[3]}" != aid):
                return "conflict"
            matched = True
    if matched and knowledge.legacy_activity(state, course, row["id"], row["data"]) == aid:
        return "candidate"
    return None


def _scope(state, draft, course, gaps):
    """Only directly owned objects and an unassigned pool of *this* course's writings."""
    aid = draft["activity_id"]
    adopted = {item.get("block_id") for item in draft["coverage"]["items"]}
    local, pool, notes, indirect, candidates = {}, {}, {}, {}, {}
    for name, row in state["objects"].items():
        kind = row["kind"]
        if kind not in (*_LOCAL, *_WRITINGS, "activity", "criterion", "review", "knowledge_note"):
            continue
        key, data = (kind, row["id"]), row["data"]
        owner = row["id"] if kind == "activity" else data.get("activity_id")
        if (not _valid_row(name, row) or data.get("course_id", course) != course
                or data.get("scope") == "global" or data.get("reading_id") or data.get("dialogue_id")
                or (kind in (*_WRITINGS, "knowledge_note") and (not course or data.get("course_id") != course))
                or (kind == "exercise" and row["id"] != owner)
                or (kind == "activity" and data.get("activity_id", owner) != owner)):
            if owner == aid:
                gaps.append({"reason": "out_of_scope", "kind": kind, "id": row["id"]})
            continue
        if kind in _WRITINGS:
            legacy = _legacy_scope(state, row, course, aid)
            if legacy == "conflict":
                if owner == aid:
                    gaps.append({"reason": "legacy_scope_conflict", **_pointer(row)})
                continue
            if owner is None and legacy == "candidate":
                candidates[key] = row
        if kind in ("review", "criterion"):
            indirect[key] = row
        elif (kind == "knowledge_note" and owner in (None, aid) and data.get("status") == "active"
              and data.get("type") in ("link", "unlink")):
            notes[key] = row
        elif kind in _WRITINGS and owner is None:
            pool[key] = row
        elif owner == aid and kind != "knowledge_note":
            if (kind == "block" and row["id"] not in adopted and data.get("status") == "planned"
                    and not data.get("responses") and not data.get("presented_in")):
                continue  # An unadopted draft is not part of the lesson.
            local[key] = row
    for key, row in indirect.items():
        data = row["data"]
        target = (("attempt", data.get("attempt_id")) if key[0] == "review"
                  else (data.get("target_kind"), data.get("target_id")))
        if target[0] in ("attempt", "block", "exercise") and target in local and data.get("activity_id", aid) == aid:
            local[key] = row
    return local, pool, notes, candidates


def _citations(row):
    """Free prose, titles and shared tags never assign a record to this activity."""
    data = row["data"]
    for field in ("evidence", "source_refs"):
        refs = data.get(field)
        if isinstance(refs, list):
            for ref in refs:
                if _identity(ref):
                    yield "evidence", None, ref
    reviews = data.get("reviews")
    if row["kind"] == "reflection" and isinstance(reviews, list):
        for index, review in enumerate(reviews):
            refs = review.get("source_refs") if isinstance(review, dict) else None
            for ref in refs if isinstance(refs, list) and refs else [None]:
                yield "review", index, ref


def _link(state, available, ref, target, relation, review_index):
    source = _identity(ref)
    row = available.get(source)
    number = ref.get("version") if source else None
    current = row["version"] if row else None
    if not source:
        status = "invalid_reference"
    elif not row:
        status = "out_of_scope" if "/".join(source) in state["objects"] else "missing"
    elif number is None:
        status = "unversioned"
    elif (type(number) is not int or not 0 < number <= current
          or (relation == "review" and number >= target["version"])):
        status = "invalid_version"
    else:
        status = "current" if number == current else "stale"
    kind, identity = source or (None, None)
    return {"relation": relation, "review_index": review_index, "status": status,
            "source": {"kind": kind, "id": identity, "version": number, "current_version": current},
            "target": _pointer(target)}


def _linked(state, local, pool, notes, gaps):
    """Expose all matching observations, including competing and historical ones.

    A citation locates its object only. It does not bind a particular answer,
    establish the truth of an observation, or replace R5I's dependency rules.
    """
    available = {**local, **pool}
    links, neighbors = [], defaultdict(set)
    for key, row in sorted(available.items()):
        if key[0] not in _WRITINGS:
            continue
        for relation, index, ref in _citations(row):
            link = _link(state, available, ref, row, relation, index)
            links.append(link)
            source = _identity(ref)
            if source in available and link["status"] != "invalid_version":
                neighbors[source].add(key)
                neighbors[key].add(source)
    pairs = {key: tuple(_identity(row["data"].get(field)) for field in ("from", "to"))
             for key, row in sorted(notes.items())}
    for key, (left, right) in pairs.items():
        data = notes[key]["data"]
        if left in available and right in available and data["type"] == "link" and data.get("reason"):
            neighbors[left].add(right)
            neighbors[right].add(left)

    selected = _reachable(local, neighbors)
    rows = {key: available[key] for key in sorted(selected)}
    hits = {"direct": {key for key in local if key[0] == "reflection"},
            "review": set(), "evidence": set(), "knowledge": set()}
    related = []
    for link in links:
        source, target = _identity(link["source"]), _identity(link["target"])
        if target not in selected and source not in selected:
            continue
        if link["status"] != "current" and (link["status"] != "unversioned" or link["relation"] == "review"):
            gaps.append({"reason": link["status"], **link})
        if target in selected:
            related.append(link)
            if source in selected and target[0] == "reflection" and link["status"] != "invalid_version":
                hits[link["relation"]].add(target)
    for key, pair in pairs.items():
        note = notes[key]
        data = note["data"]
        if all(node in selected for node in pair):
            rows[key] = note
            if data["type"] == "link":
                hits["knowledge"].update(node for node in pair if node[0] == "reflection")
        elif any(node in selected for node in pair) and data["type"] == "link":
            gaps.append({"reason": "unresolved_knowledge_link", **_pointer(note)})
    return rows, related, {k: [_pointer(rows[n]) for n in sorted(nodes)] for k, nodes in hits.items()}


def _episodes(state, draft, rows, gaps):
    # Use the same resolver as grading. Raw answers, declarations, original
    # judgments and superseded reviews remain in items, including withdrawals.
    result = []
    members = {episode_evidence.episode_key(e["episode"]) for e in draft["evidence"]
               if _identity(e["episode"]) in rows}
    for summary in draft["evidence"]:
        episode = summary["episode"]
        parent = rows.get(_identity(episode))
        if not parent:
            continue
        basis = episode_evidence.answer_basis(state, episode)
        record = episode_evidence.read_episode(state, episode)
        vector = record["effective_vector"] or {}
        help_info = vector.get("help", {"coverage": "unknown", "events": []})
        relation = basis["answer"].get("relates_to")
        if relation and episode_evidence.episode_key(relation["episode"]) not in members:
            gaps.append({"reason": "followup_source_not_in_activity", "episode": episode,
                         "source": relation["episode"]})
        result.append({"episode": episode, "version": parent["version"], "occurred": basis["occurred"],
                       "session_id": basis["session_id"], "assessment": record["assessment"],
                       "independent": record["independent"], "help": help_info,
                       "relates_to": relation, "result": vector.get("result"),
                       "process": vector.get("process"), "exposure": vector.get("exposure"),
                       "pending": record["pending"], "evidence_refs": record["evidence_refs"]})
        if basis["answer"].get("blob_refs"):
            gaps.append({"reason": "attachment_not_read", "episode": episode})
        for issue in record["pending"]:
            gaps.append({"reason": issue, "episode": episode})
    return result


def _openings(state, draft, course):
    """Use the announced route only. The teacher's private planning fields stay private."""
    for entry in draft["time_basis"]["sessions"]:
        row = state["objects"][f"session/{entry['id']}"]
        data = row["data"]
        original = data.get("opening")
        if not original or data.get("course_id", course) != course or not data.get("opening_presented"):
            continue
        opening = {k: original[k] for k in ("overview", "knowledge_tree") if k in original}
        route = original.get("skeleton")
        if route:
            opening["skeleton"] = {k: route[k] for k in ("selected_route", "rationale", "origins", "deferred")
                                   if k in route}
        yield {**_pointer(row), "opening": opening}


def _groups(rows, aid, episodes, gaps):
    """Index only explicit prompt memberships. A block can contain several questions."""
    groups = {}
    exercise = rows.get(("exercise", aid))
    if exercise:
        data = exercise["data"]
        for pid in dict.fromkeys([*data.get("source_order", []), *data.get("problems", {})]):
            groups["problem", pid] = {**_pointer(exercise), "problem_id": pid}
            if pid not in data.get("problems", {}) and ("problem", pid) not in rows:
                gaps.append({"reason": "missing_prompt", "problem_id": pid})
    for key, row in rows.items():
        if key[0] == "block":
            groups[key] = _pointer(row)
        elif key[0] == "problem":
            groups[key] = {**_pointer(row), "problem_id": key[1]}
    groups = {key: {"prompt": prompt, "episodes": [], "questions": [], "notes": []}
              for key, prompt in groups.items()}
    assigned_notes = set()
    for key, group in groups.items():
        if key[0] != "block":
            continue
        for supplement in rows[key]["data"].get("supplements", []):
            note = supplement.get("source_note")
            if not note:
                continue
            source = rows.get(("study_note", note["id"]))
            if source and source["version"] == note["version"] and source["data"].get("body") == supplement["body"]:
                group["notes"].append(_pointer(source))
                assigned_notes.add(note["id"])
            else:
                gaps.append({"reason": "supplement_source_mismatch", "prompt": group["prompt"], "source": note})
    for record in episodes:
        episode = record["episode"]
        key = ("problem", episode["problem_id"]) if episode["kind"] == "attempt" else _identity(episode)
        if key in groups:
            groups[key]["episodes"].append(episode)
        else:
            gaps.append({"reason": "missing_prompt", "episode": episode})
    unassigned = []
    for (kind, identity), row in rows.items():
        if kind in _WRITINGS or (kind == "study_note" and identity not in assigned_notes):
            unassigned.append(_pointer(row))  # A citation alone is not an assignment.
        elif kind == "question":
            data = row["data"]
            pid = data.get("problem_id") or (data.get("problem_ref") or {}).get("problem_id")
            targets = [("problem", pid)] if pid else []
            targets.extend(("block", q["block_id"]) for q in [data, *data.get("answers", [])]
                           if isinstance(q, dict) and q.get("block_id"))
            for target in dict.fromkeys(targets):
                if target in groups:
                    groups[target]["questions"].append(_pointer(row))
                else:
                    gaps.append({"reason": "missing_prompt", "question": _pointer(row), "target": list(target)})
            if not any(target in groups for target in targets):
                unassigned.append(_pointer(row))
    return list(groups.values()), unassigned


def build_material(state, draft):
    """Return a detached, untruncated snapshot. Revision order is *not* turn order."""
    require(state["revision"] == draft["source_revision"], "STALE_VERSION",
            "Prepare the review and its originals from the same revision.")
    aid = draft["activity_id"]
    course = state["objects"][f"activity/{aid}"]["data"].get("course_id")
    gaps = []
    local, pool, notes, candidates = _scope(state, draft, course, gaps)
    rows, links, hits = _linked(state, local, pool, notes, gaps)
    # A path can bring back its own record for inspection, never expand the graph.
    legacy = [{**_pointer(row), "status": "legacy_path_unverified"} for _, row in sorted(candidates.items())]
    rows.update(candidates)
    episodes = _episodes(state, draft, rows, gaps)
    groups, unassigned = _groups(rows, aid, episodes, gaps)
    items = [{**_pointer(row), "data": row["data"]} for row in rows.values()]
    items.sort(key=lambda row: (row["version"], row["kind"], row["id"]))
    return deepcopy({"source_revision": state["revision"], "activity_id": aid, "course_id": course,
                     "items": items, "item_order": "last_saved_revision", "turn_order": "unknown",
                     "openings": list(_openings(state, draft, course)),
                     "episodes": episodes, "groups": groups, "unassigned": unassigned,
                     "links": links, "reflection_hits": hits, "legacy_candidates": legacy, "gaps": gaps})
