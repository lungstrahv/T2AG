"""Derived state snapshots and their explicit refresh."""
import json
import os
import tempfile
from copy import deepcopy

from t2ag_next.core.journal import Journal
from t2ag_next.domains.course import continuity
from t2ag_next.domains.activity_time import effective_timespans, native_time_conflicts, session_time_gaps


def projection(state):
    from t2ag_next.service.state_queries import _effective_cursor, _entities

    courses = _entities(state, "course")
    activities = _entities(state, "activity")
    spans = effective_timespans(state)
    conflicting = native_time_conflicts(state, spans)
    def empty():
        return {"exact_seconds": 0, "estimated_seconds": 0, "unknown_spans": 0,
                "source_span_ids": [], "unknown_session_ids": [], "unreported_session_ids": [],
                "conflicting_span_ids": []}

    # Preserve activity-keyed callers. Other native scopes stay separate, so a
    # reading that helps a course is not silently recognized as course time.
    stats = {identity: empty() for identity in activities}
    other_stats = {}
    for sid, span in spans.items():
        if span.get("activity_id"):
            item = stats.setdefault(span["activity_id"], empty())
        else:
            scope = {name: deepcopy(span[name]) for name in ("course_id", "anchor") if name in span}
            scope_key = json.dumps(scope, sort_keys=True, ensure_ascii=False)
            item = other_stats.setdefault(scope_key, {"scope": scope, **empty()})
        item["source_span_ids"].append(sid)
        if sid in conflicting:
            item["conflicting_span_ids"].append(sid)
        elif span["quality"] == "unknown":
            item["unknown_spans"] += 1
        else:
            item[span["quality"] + "_seconds"] += span["seconds"]
    for sid, gap in session_time_gaps(state, activities).items():
        stats[gap["activity_id"]][gap["quality"] + "_session_ids"].append(sid)
    for item in [*stats.values(), *other_stats.values()]:
        known = item["exact_seconds"] + item["estimated_seconds"]
        item["conflicting_span_ids"].sort()
        missing = item["unknown_spans"] or item["unknown_session_ids"] or item["unreported_session_ids"] or item["conflicting_span_ids"]
        reported = bool(item["source_span_ids"])
        item.update(known_seconds=known, seconds=None if missing or not reported else known,
                    quality="unknown" if missing else "unreported" if not reported else
                    "estimated" if any(spans[identity]["quality"] == "estimated" for identity in item["source_span_ids"]) else "exact")
    return {"revision": state["revision"], "courses": courses, "activities": activities, "cursors": {i: _effective_cursor(state, c) for i, c in _entities(state, "cursor").items()},
            "teachers": _entities(state, "teacher"), "time_statistics": stats,
            "other_time_statistics": [other_stats[name] for name in sorted(other_stats)],
            "reading": _entities(state, "reading"), "engagements": _entities(state, "engagement"),
            "groups": _entities(state, "group"), "bindings": _entities(state, "binding"),
            "methods": {k: _entities(state, k) for k in ("reflection", "pattern", "keystone", "method_use", "method_feedback")},
            "rules": _entities(state, "rule"), "external": _entities(state, "external"),
            "history_index": continuity.history_index(state)}


def refresh(instance, write=False):
    store = Journal(instance)
    with store._lock():
        expected = projection(store._read_locked()[0])
        path = store.root / "derived" / "state.json"
        actual = None
        if path.exists():
            try:
                actual = json.loads(path.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                pass
        changed = expected != actual
        if changed and write:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(prefix="state-", dir=path.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                    json.dump(expected, f, ensure_ascii=False, sort_keys=True, indent=2)
                    f.write("\n")
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(temporary, path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
        return {"ok": True, "changed": changed, "written": changed and write, "revision": expected["revision"], "authority": False}
