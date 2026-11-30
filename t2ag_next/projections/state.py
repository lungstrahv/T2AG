"""Derived state snapshots and their explicit refresh."""
import json
import os
import tempfile

from t2ag_next.core.journal import Journal
from t2ag_next.domains.course import continuity


def projection(state):
    from t2ag_next.service.state_queries import _effective_cursor, _entities

    courses = _entities(state, "course")
    activities = _entities(state, "activity")
    spans = _entities(state, "timespan")
    corrected = {x["corrects"] for x in spans.values() if x.get("corrects")}
    stats = {}
    for sid, span in spans.items():
        if sid in corrected:
            continue
        item = stats.setdefault(span["activity_id"], {"exact_seconds": 0, "estimated_seconds": 0, "unknown_spans": 0})
        if span["quality"] == "unknown":
            item["unknown_spans"] += 1
        else:
            item[span["quality"] + "_seconds"] += span["seconds"]
    return {"revision": state["revision"], "courses": courses, "activities": activities, "cursors": {i: _effective_cursor(state, c) for i, c in _entities(state, "cursor").items()},
            "teachers": _entities(state, "teacher"), "time_statistics": stats,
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
