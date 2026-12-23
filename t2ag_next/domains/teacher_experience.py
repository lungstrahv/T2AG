"""Append one teacher judgment with its own versioned evidence and conditions."""
from collections import defaultdict
from copy import deepcopy

from t2ag_next.core.model import fields, put, require, require_student
from t2ag_next.domains.common import _activity, _course, _provenance, _read
from t2ag_next.domains.experience_terms import VOCAB_VERSION, term_index
from t2ag_next.domains.reflection_links import _mapping, _reachable, _thread_edges, _thread_nodes
from t2ag_next.domains.support import method_available


ACTIONS = {"reflection.research"}
DOMAIN_DECLARATION = {"order": 15, "kinds": set()}

_REQUIRED = ("status", "question", "claim", "limits", "alternative", "revisit", "conditions")
_OPTIONAL = {"help_order", "evidence_for", "evidence_against", "feedback_id", "feedback_scope"}
_NEEDS = "[r5i:needs]\n"


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _sources(state, request, course_id, target, sources):
    """Bind the same whole groups the reader accepts, without binding unrelated rows."""
    nodes = _thread_nodes(state, course_id)
    require(target in nodes, "METHOD_SCOPE", "The reflection needs a course-local activity or course.")
    require(isinstance(sources, list) and sources, "EVIDENCE_REQUIRED", "Cite the evidence for this judgment.")
    dependents = defaultdict(set)
    for source, owner, relation, _, _ in _thread_edges(state, nodes):
        if relation == "needs":
            dependents[source].add(owner)
    forbidden = _reachable([target], dependents)
    bound, originals = [], {}
    for ref in sources:
        require(isinstance(ref, dict) and set(ref) == {"kind", "id"} and all(map(_text, ref.values())),
                "EVIDENCE_REFERENCE", "Use only kind and id for each original source.")
        key = ref["kind"], ref["id"]
        require(key in nodes, "METHOD_SCOPE", "Cite only materials belonging to the reflection's course.")
        require(key not in originals, "DUPLICATE_EVIDENCE", "Cite each original only once.")
        require(key not in forbidden, "RESEARCH_CYCLE", "A judgment cannot depend on itself or its dependents.")
        number = nodes[key]["version"]
        # A batch stages all changes at one revision. Such a source cannot be
        # located as an earlier, independently committed version by the graph.
        require(number <= state["revision"], "RESEARCH_SOURCE_PENDING",
                "Commit the original source first, then cite its saved version in reflection.research.")
        originals[key] = _read(state, request, *key)
        bound.append({**ref, "version": number})
    for key in [target, *originals]:
        data = nodes[key]["data"]
        require(method_available(data), "METHOD_RETIRED", "Use current materials for a new research review.")
        if data.get("activity_id") is not None:
            _activity(state, request, data["activity_id"])
    return bound, originals


def _conditions(state, request, course_id, conditions):
    require(isinstance(conditions, list), "RESEARCH_CONDITION", "Supply alternatives or an empty condition list.")
    codes = set()
    for group in conditions:
        fields(group, "actor", "status", "all")
        require(set(group) <= {"actor", "status", "all", "none", "prefer"}
                and group["actor"] in ("teacher", "student", "author", "task")
                and group["status"] in ("planned", "requested", "observed", "reported") and group["all"],
                "RESEARCH_CONDITION", "Each alternative needs a perspective, status and required terms.")
        seen = set()
        for field in ("all", "none", "prefer"):
            terms = group.get(field, [])
            require(isinstance(terms, list) and all(map(_text, terms)) and len(set(terms)) == len(terms)
                    and seen.isdisjoint(terms), "RESEARCH_CONDITION",
                    "Within one alternative put each term in exactly one list.")
            seen.update(terms)
        codes.update(seen)

    index = term_index(state, course_id)
    versions = {}
    for code in sorted(codes):
        term = index.get(code)
        require(term and term["status"] == "active" and term["relations_valid"], "RESEARCH_TERM",
                "Use active terms with current relations from the course vocabulary.")
        versions[code] = term["version"]
        versions.update(term.get("relation_versions", {}))
    for code in versions:
        if code.startswith("X"):
            _read(state, request, "experience_term", code)
    return versions


def _validate_evidence(experience, originals):
    for field in ("evidence_for", "evidence_against"):
        indices = experience.get(field, [])
        require(isinstance(indices, list) and all(type(i) is int and 0 <= i < len(originals) for i in indices)
                and len(set(indices)) == len(indices), "RESEARCH_EVIDENCE",
                "Link each evidence index once to a source in the current review, starting at zero.")
    if "feedback_id" in experience or "feedback_scope" in experience:
        identity = experience.get("feedback_id")
        require(_text(identity) and experience.get("feedback_scope") == "similar_decision"
                and ("thought", identity) in originals, "RESEARCH_FEEDBACK",
                "A reminder needs a cited student thought and explicit permission for a similar decision.")
        thought = originals["thought", identity]
        actor = thought.get("provenance")
        require(_text(thought.get("body")) and _text(_mapping(actor).get("source")),
                "RESEARCH_FEEDBACK", "Retain the original student words and source.")
        require_student({"actor": actor}, thought["body"])


def plan(state, request):
    require(request.get("action") in ACTIONS, "UNKNOWN_ACTION", "Use reflection.research for a structured review.")
    payload = request["payload"]
    fields(payload, "id", "observation", "source_refs", "experience")
    observation = payload["observation"]
    require(set(payload) == {"id", "observation", "source_refs", "experience"}
            and _text(observation) and "[r5i:" not in observation, "RESEARCH_REVIEW",
            "Explain the judgment or change. The program supplies the complete dependency marker.")
    reviewer = _provenance(request)
    require(reviewer["role"] == "teacher" and _text(reviewer["source"]) and _text(reviewer["text"]),
            "RESEARCH_TEACHER", "Attribute the judgment to its teacher and retain the source.")
    experience = deepcopy(payload["experience"])
    fields(experience, *_REQUIRED)
    require(set(experience) <= set(_REQUIRED) | _OPTIONAL
            and experience["status"] in ("open", "provisional", "parked", "settled", "withdrawn")
            and all(_text(experience[name]) for name in _REQUIRED if name != "conditions")
            and ("help_order" not in experience or _text(experience["help_order"])), "RESEARCH_REVIEW",
            "Give the complete judgment and limits. Versions and schema are assigned when saving.")

    target = "reflection", payload["id"]
    reflection = _read(state, request, *target)
    course_id = reflection.get("course_id")
    require(_text(course_id), "METHOD_SCOPE", "Research applies to a single course reflection.")
    _course(state, request, course_id)
    refs, originals = _sources(state, request, course_id, target, payload["source_refs"])
    _validate_evidence(experience, originals)
    versions = _conditions(state, request, course_id, experience["conditions"])
    experience.update(schema=1, vocab_version=VOCAB_VERSION, term_versions=versions, revision=state["revision"] + 1)

    reviews = reflection.setdefault("reviews", [])
    require(isinstance(reviews, list), "REFLECTION_HISTORY", "Check the existing review history before appending.")
    previous = next((row for row in reversed(reviews) if isinstance(_mapping(row).get("experience"), dict)), None)
    if (previous and previous["experience"].get("status") in ("parked", "settled", "withdrawn")
            and experience["status"] in ("open", "provisional")):
        require(previous.get("observation", "").removeprefix(_NEEDS).strip() != observation.strip(), "RESEARCH_REOPEN",
                "Identify the new evidence or explain why this judgment is being reopened.")
    reviews.append({"reviewer": reviewer, "observation": _NEEDS + observation,
                    "source_refs": refs, "experience": experience})
    return [put(*target, reflection)]
