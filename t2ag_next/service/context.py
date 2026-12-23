"""Shared recovery envelope and one-snapshot entry routing."""
from copy import deepcopy

from t2ag_next.core.model import get, require
from .context_maintain import maintenance_context
from .context_teach import teaching_context
from .state_queries import _entities


ENTRY_LANES = {"entry.teach": "teach", "entry.maintain": "maintain", "entry.audit": "audit"}


class _ContextObjects(dict):
    def __init__(self, objects):
        super().__init__(objects)
        self.used = set()

    def get(self, name, default=None):
        if name in self:
            self.used.add(name)
        return super().get(name, default)

    def __getitem__(self, name):
        result = super().__getitem__(name)
        self.used.add(name)
        return result


def context(instance, *, entry, session_lane=None, scope=None, session_id=None, level="critical", language=None,
            exercise_mode=None, personal_task=None, current_mandate=None):
    from t2ag_next.service import Journal

    store = Journal(instance)
    if entry == "entry.teach":
        state = store.read_state()
    else:
        with store._lock():
            state = display_snapshot_locked(store, store._read_locked()[0])
    result = context_from_snapshot(state, entry=entry, session_lane=session_lane, scope=scope,
                                   session_id=session_id, level=level,
                                   verification=getattr(store, "last_verification", {}), language=language,
                                   exercise_mode=exercise_mode)
    # The ordinary recovery snapshot grants no access. Only an active teaching
    # controller may request an applicable practice for one specified decision.
    if (entry == "entry.teach" and session_lane == "teach" and personal_task and current_mandate
            and exercise_mode is None and result["course"].get("teacher_id")
            and result["compounding"]["cue_policy"] == "actionable_candidates"):
        from .personal import read_for_task
        request = {"scope": {"kind": "course", "id": result["course"]["id"]},
                   "recipient": result["course"]["teacher_id"], "purpose": "teach",
                   "operation": "use", "task": personal_task}
        practices = read_for_task(instance, request, current_mandate=current_mandate,
                                  only=("agreement", "method"))
        if practices:
            from .state_queries import _size
            result["personal_practices"] = practices
            result.pop("size", None)
            _size(result)
    return result


def context_from_snapshot(state, *, entry, session_lane=None, scope=None, session_id=None, level="critical",
                          verification=None, language=None, exercise_mode=None):
    require(entry in ENTRY_LANES, "ENTRY_REQUIRED", "Choose entry.teach, entry.maintain or entry.audit; release work is development-side.")
    require(session_lane in ("teach", "maintain", "audit"), "LANE_REQUIRED", "Declare session_lane independently from the entry axis.")
    require(level in ("critical", "L0", "L1", "L2"), "CONTEXT_LEVEL", "Unknown context level.")
    state["objects"] = _ContextObjects(state["objects"])
    lane = session_lane
    result = {"entry": entry, "lane": lane, "revision": state["revision"], "scope": scope, "level": level,
              "authority": "single_journal_snapshot", "recovery_settled": True,
              "warnings": []}
    if "stream_revisions" in state:
        result.update(authority="per_stream_read_snapshots", stream_revisions=state["stream_revisions"])
    result["verification"] = deepcopy(verification or {"scope": "unreported", "full_asset_audit_pending": True})
    from t2ag_next.domains.planning import first_run
    result["first_run"] = first_run(state)
    if level in {"critical", "L0"}:
        for field in ("changed_assets_rehashed", "legacy_assets_without_complete_metadata"):
            values = result["verification"].pop(field, None)
            if values is not None:
                result["verification"][field + "_count"] = len(values)
        result["verification"]["details_command"] = "verification"
    result["handoffs"] = []
    for identity, h in _entities(state, "handoff").items():
        if h.get("status") != "active" or h.get("lane") != lane or h.get("scope") != scope:
            continue
        stale = any(state["objects"].get(k, {}).get("version") != v for k, v in h.get("source_versions", {}).items())
        result["handoffs"].append({"id": identity, **h, "source_stale": stale})
    student = get(state, "student", "current", False) or {}
    preference_keys = {"language", "teaching_language", "learning_language", "exercise_hint_gate", "preferences", "presentation_preferences", "collaboration_preferences", "domain_tiers", "skin_id", "migration_status", "lesson_tree_display_mode", "lesson_actual_review", "exercise_problem_review", "exercise_knowledge_mastery", "lesson_knowledge_absorption", "lesson_student_feedback"}
    result["preferences"] = {k: v for k, v in student.items() if k in preference_keys}
    from t2ag_next.core.localization import resolve_language
    result["display_language"] = resolve_language(state, language)
    if level in ("L1", "L2"):
        result["profile"] = student
    elif student.get("legacy_profile_body"):
        result["profile_evidence"] = {"kind": "student", "id": "current", "available_in": "L1 or inspect student current", "mapping_status": student.get("migration_status")}
    if student.get("skin_id"):
        result["skin_display"] = {"untrusted_display_only": True, **get(state, "skin", student["skin_id"])}
    if entry != "entry.teach":
        return maintenance_context(state, result, scope, level)
    return teaching_context(state, result, student, scope, session_id, level, exercise_mode=exercise_mode)


def display_snapshot_locked(store, main_state):
    """Explicit maintenance/read view; never a planner or a global revision."""
    from t2ag_next.core.journal import Journal
    from t2ag_next.core.instance_layout import registered_stream_paths
    streams = registered_stream_paths(store.root, include_missing=True)
    if "governance" not in streams:
        return main_state
    governance = Journal(store.root, stream="governance")._read_locked()[0]
    # Governance views select governance history; personal journal stays on main.
    return {**main_state, "objects": {**main_state["objects"], **governance["objects"]},
            "stream_revisions": {"transactions": main_state["revision"], "governance": governance["revision"]}}
