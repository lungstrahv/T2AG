"""Explicit private review snapshots of selected learning records.

Reuses the normal notebook renderer and owned projection publisher. This is not
the public/source-only Lite projection, an installable instance or a sync path.
"""
from copy import deepcopy
import json
from pathlib import Path

from t2ag_next.projections import distribution_projection as publication
from t2ag_next.projections import views
from t2ag_next.core.journal import Journal
from t2ag_next.core.localization import resolve_language
from t2ag_next.core.model import get, require
from t2ag_next.core.digests import digest


SELECTION_KINDS = {"course", "reading", "engagement", "group", "binding", "reflection", "pattern", "keystone", "external"}
PRIMARY_KINDS = {"course", "reading", "engagement", "group", "binding"}
EXCLUDED_KINDS = {"student", "legacy_file", "migration", "reconciliation", "bridge", "cloud_baseline", "rule_contract", "reference_contract", "external"}


def _selection(state, selection):
    require(isinstance(selection, dict) and bool(selection) and set(selection) <= SELECTION_KINDS,
            "PRIVATE_REVIEW_SCOPE", "Select named course/reading/engagement/group/binding/method/external records explicitly.")
    result = {}
    for kind, ids in selection.items():
        require(isinstance(ids, list) and all(isinstance(i, str) and bool(i.strip()) for i in ids) and len(ids) == len(set(ids)),
                "PRIVATE_REVIEW_SCOPE", "Selection entries are distinct existing identities.")
        for ident in ids: get(state, kind, ident)
        result[kind] = sorted(ids)
    require(any(result.values()), "PRIVATE_REVIEW_SCOPE", "An empty selection does not imply all personal data.")
    return result


def selected_state(state, selection):
    """Explicit owners plus their own records; references do not expand scope."""
    selected = _selection(state, selection)
    selected_keys = {f"{kind}/{ident}" for kind, ids in selected.items() for ident in ids}
    courses = set(selected.get("course", [])); readings = set(selected.get("reading", []))
    engagements = set(selected.get("engagement", [])); groups = set(selected.get("group", []))
    bindings = set(selected.get("binding", [])); externals = set(selected.get("external", []))
    activities = {e["id"] for e in state["objects"].values() if e["kind"] == "activity" and e["data"].get("course_id") in courses}
    objects = {}
    for name, entity in state["objects"].items():
        kind, data = entity["kind"], entity["data"]
        include = name in selected_keys
        if not include and kind not in PRIMARY_KINDS | EXCLUDED_KINDS:
            include = (data.get("course_id") in courses or data.get("activity_id") in activities
                       or data.get("reading_id") in readings or data.get("engagement_id") in engagements
                       or data.get("group_id") in groups or data.get("binding_id") in bindings
                       or data.get("external_id") in externals)
            if kind == "cursor": include = entity["id"] in activities
            if kind == "reading_context": include = entity["id"] in readings
            if kind in {"reading_contribution", "reading_receipt"}:
                include = data.get("payload", {}).get("target_activity_record_id") in readings
            if kind == "source": include = bool(courses.intersection(data.get("course_ids", [])))
        if include: objects[name] = deepcopy(entity)
    # Review ownership is through the actual attempt, not a redundant course_id.
    # Follow this one named learning edge, not arbitrary outgoing references.
    attempts = {e["id"] for e in objects.values() if e["kind"] == "attempt"}
    for name, entity in state["objects"].items():
        if entity["kind"] == "review" and entity["data"].get("attempt_id") in attempts:
            objects[name] = deepcopy(entity)
    criterion_ids = {e["data"].get("criterion_id") for e in objects.values() if e["data"].get("criterion_id")}
    targets = {e["id"] for e in objects.values() if e["kind"] in {"activity", "exercise", "block", "exam"}}
    for name, entity in state["objects"].items():
        if entity["kind"] == "criterion" and entity["id"] in criterion_ids and entity["data"].get("target_id") in targets:
            objects[name] = deepcopy(entity)
    return {"revision": state["revision"], "objects": objects}, selected


def review_files(store, state, selection, *, language=None):
    """Build private readable files from one snapshot, without writing source."""
    display = resolve_language(state, language)
    lang = display["language"]
    sliced, selected = selected_state(state, selection)
    files = views.notebook_files(store, sliced, language=lang, layout_language=lang)
    def header(zh, en):
        label = en if lang == "en" else zh
        note = "Read-only selected evidence" if lang == "en" else "只读所选证据"
        return f"# {label}\n\n> {note} · revision {sliced['revision']}\n\n"
    # Explicitly selected cross-course methods need no Course object to be read.
    for kind in ("reflection", "pattern", "keystone", "external"):
        if selected.get(kind):
            rows = [{"id": ident, **get(sliced, kind, ident)} for ident in selected[kind]]
            files[f"selected-{kind}.md"] = header("所选 " + kind, "Selected " + kind) + views._json(rows)
            files["README.md"] += f"\n- [Selected {kind}](selected-{kind}.md)\n"
    # The normal course page owns body rendering; this supplement exposes the
    # actual answer/judgment evidence needed for a private teaching review.
    evidence = []
    for e in sliced["objects"].values():
        if e["kind"] == "block":
            evidence.append({"kind": "block", "id": e["id"], "data": {k: deepcopy(e["data"].get(k)) for k in ("activity_id", "status", "responses", "judgments", "feelings", "coverage", "source_refs")}})
        elif e["kind"] in {"exercise", "attempt", "review", "criterion", "study_note", "mistake", "checkpoint", "completion", "milestone", "praxis"}:
            evidence.append({"kind": e["kind"], "id": e["id"], "data": deepcopy(e["data"])})
    explanation = ("These are saved facts within the selected scope. Historical permission does not grant current permission. Read the course pages for the teaching body.\n\n" if lang == "en" else "以下为所选范围的已存事实；历史许可不会变成当前许可。教学正文见课程页。\n\n")
    files["learning-evidence.md"] = header("所选回答与判断", "Selected answers and judgments") + explanation + views._json(evidence)
    intro = ("# Private learning review\n\n"
             "> Contains personal learning content for this explicitly selected private review. This is not a public Lite projection, release package or running instance. There is no reverse synchronization; editing this projection does not update the source.\n\n"
             "[Answers and judgments](learning-evidence.md) · [Export scope](SCOPE.json)\n\n" if lang == "en" else
             "# 私有学习审查投影 / Private review\n\n"
                          "> 含个人学习内容，仅供此明确范围的私有复核。不是公共 Lite、发行包或运行实例。无反向同步；修改投影不会更新来源。\n\n"
                          "[实际回答与判断](learning-evidence.md) · [导出范围](SCOPE.json)\n\n")
    files["README.md"] = intro + files["README.md"]
    scope = {"schema": "t2ag.private_review.v1", "mode": "private_review", "authority": False, "reverse_sync": False,
             "private_learning_data": True, "public_distribution": False, "source_revision": state["revision"],
             "selection": selected, "selected_objects": {name: {"version": e["version"], "sha256": digest(e["data"])} for name, e in sorted(sliced["objects"].items())},
             "exclusions": ["unselected owner records", "whole transaction log", "student profile", "binary/textbook assets", "host configuration and credentials", "executable tools", "raw migration archive"],
             "reference_policy": "References outside this selection remain references and are not expanded.",
             "historical_permissions_active": False}
    scope["display_language"] = display
    files["SCOPE.json"] = json.dumps(scope, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    files["READ_ONLY.json"] = json.dumps({k: scope[k] for k in ("mode", "authority", "reverse_sync", "private_learning_data", "public_distribution", "source_revision")}, sort_keys=True) + "\n"
    return {name: body.encode("utf-8") for name, body in files.items()}


def private_review_projection(instance, destination, selection, *, write=False, language=None):
    """Check by default; explicit write publishes a retained, owned generation."""
    root = publication._plain(instance)
    store = Journal(root)
    require(root.is_dir() and store.log_path.is_file(), "PRIVATE_REVIEW_INSTANCE", "Read an existing initialized instance; never initialize a projection source.")
    publication._plain(store.log_path)
    lock = publication._plain(root / ".writer.lock")
    require(lock.is_file() and lock.stat().st_size > 0, "PRIVATE_REVIEW_INSTANCE", "The source must already own its nonempty Journal lock; review must not create one.")
    # Validate destination before reading/rendering any private body.
    publication._target(destination, root)

    def build():
        return review_files(store, store.read_state(), selection, language=language)

    files = build()
    result = publication._project(root, destination, files, "private_review", build, write)
    result.update(mode="private_review", private_learning_data=True, public_distribution=False,
                  reverse_sync=False, selection=deepcopy(selection), entry=str(Path(destination).absolute() / "README.md"))
    return result
