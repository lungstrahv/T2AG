"""Private classroom excerpts. Only teacher events and explicit imports collect.

Run with python -m t2ag_next.service.dialogue --instance DIR REQUEST.json
or use - for a UTF-8 JSON request on stdin.
The local operator attests permission and boundaries. This is neither an
authentication service nor an authority to change the student's records.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import zlib

from t2ag_next.core.instance_layout import _plain
from t2ag_next.core.journal import Journal
from t2ag_next.core.model import DomainError, get, parse_json, require
from t2ag_next.service.dialogue_sources import _extract_authorized
from t2ag_next.service.r5i import enabled_items

_BASIC = {"course_id", "activity_id", "op"}
_SOURCE = {"authorized", "scope_confirmed", "host", "thread_id", "source", "start_line", "end_line",
           "sha256", "expires_at", "generation", "session_id"}
_ERRORS = (OSError, EOFError, TypeError, ValueError, KeyError, AttributeError, IndexError, OverflowError,
           RecursionError, zlib.error)


def _now():
    return datetime.now(timezone.utc)


def _stamp(value):
    stamp = datetime.fromisoformat(value)
    require(stamp.tzinfo is not None, "DIALOGUE_EXPIRY", "A timezone is required.")
    return stamp


def _live(entry):
    return entry["expires_at"] is None or _stamp(entry["expires_at"]) > _now()


def _bytes(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")


def _safe(test):
    require(test, "DIALOGUE_STORAGE", "Cannot verify private archive.")


def _existing_store(instance):
    store = Journal(instance)
    lock = _plain(store.root / ".writer.lock")
    _safe(store.log_path.is_file() and lock.is_file() and lock.stat().st_size > 0)
    return store


def _directory(root, identity, course, activity):
    scope = sha256(_bytes([identity, course, activity])).hexdigest()
    return _plain(root / ".dialogue-v1" / scope)


def _read(path):
    _plain(path)
    _safe(path.is_file() and path.stat().st_nlink == 1)
    return path.read_bytes()


def _control(folder):
    path = _plain(folder / "control.json")
    if not path.exists():
        return {"scope": folder.name, "status": "off", "generation": 0, "entries": []}
    data = parse_json(_read(path))
    _safe(data["scope"] == folder.name and type(data["generation"]) is int
          and data["status"] in ("available", "off", "paused", "revoked", "deleted", "expired")
          and isinstance(data["entries"], list))
    for entry in data["entries"]:
        _safe(re.fullmatch("[0-9a-f]{64}", entry["id"]) and re.fullmatch("[0-9a-f]{64}", entry["body"]))
    return data


def _save(store, folder, name, raw):
    for path in (folder.parent, folder):
        _plain(path).mkdir(mode=0o700, exist_ok=True)
    destination = _plain(folder / name)
    with tempfile.NamedTemporaryFile(dir=folder, prefix=".pending-", delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(tmp, destination)
            store._directory_sync(folder)
        finally:
            stream.close()
            tmp.unlink(missing_ok=True)


def _commit(store, folder, control):
    # Revoke authority before removing data. A repeated deletion also clears
    # unreferenced files interrupted between publication and cleanup.
    _save(store, folder, "control.json", _bytes(control))
    keep = {e["id"] + ".json" for e in control["entries"]}
    for path in folder.iterdir():
        if path.name.startswith(".pending-") or (
                re.fullmatch(r"[a-f0-9]{64}\.json", path.name) and path.name not in keep):
            _plain(path).unlink()
    store._directory_sync(folder)


def _scope(state, course, activity):
    get(state, "course", course)
    row = get(state, "activity", activity)
    require(row.get("course_id") == course, "DIALOGUE_SCOPE", "Course and activity do not agree.")
    student = get(state, "student", "current")
    return not row.get("retired") and "1" in enabled_items(student, course)


def _status(control):
    if control["status"] == "available" and not any(_live(e) for e in control["entries"]):
        return "expired"
    return control["status"]


def _ordered(segments):
    """Respect physical position even if wall clocks disagree within a file."""
    groups = defaultdict(list)
    for segment in segments:
        groups[segment["host"], segment["thread_id"], segment["source_id"]].append(segment)
    sources = []
    for (host, thread, source), spans in groups.items():
        # A manual repair can straddle a previously registered automatic turn.
        intervals = []
        for start, end in sorted((s["start_line"], s["end_line"]) for s in spans):
            if intervals and start <= intervals[-1]["end_line"]:
                intervals[-1]["end_line"] = max(intervals[-1]["end_line"], end)
            else:
                intervals.append({"start_line": start, "end_line": end})
        gaps = [{"start_line": a["end_line"] + 1, "end_line": b["start_line"] - 1}
                for a, b in zip(intervals, intervals[1:]) if a["end_line"] + 1 < b["start_line"]]
        sources.append({"source_id": source, "host": host, "thread_id": thread,
                        "start": "unverified", "tail": "unverified", "last_checked_line": intervals[-1]["end_line"],
                        "selected_ranges": intervals, "unverified_ranges": gaps})
        spans.sort(key=lambda s: s["messages"][0]["line"])
        if any(a["messages"][-1]["line"] >= b["messages"][0]["line"] for a, b in zip(spans, spans[1:])):
            # Preserve the original range and hash on each reading fragment.
            spans[:] = sorted(({**s, "messages": [m], "reading_fragment": True}
                               for s in spans for m in s["messages"]), key=lambda s: s["messages"][0]["line"])
    # Merge already ordered files by the next known timestamp only. Never
    # infer chronology from import order when a source lacks timestamps.
    ordered = []
    queues = [list(reversed(group)) for group in groups.values()]
    order = "physical_lines_then_reported_times"
    while queues:
        heads = [q[-1]["messages"][0]["occurred_at"] for q in queues]
        if all(heads):
            selected = min(range(len(queues)), key=lambda i: _stamp(heads[i]))
        else:
            order = "physical_lines_only_cross_file_order_unknown"
            selected = 0
        ordered.append(queues[selected].pop())
        if not queues[selected]:
            del queues[selected]
    return {"segments": ordered, "sources": sources, "order": order}


def _view(folder):
    control = _control(folder)
    if control["status"] == "off":
        return {"status": "disabled", "segments": []}
    result = {"status": _status(control), "segments": [], "coverage": "unknown"}
    if result["status"] != "available":
        return result
    result.update(coverage="selected_ranges_only", unavailable_segments=[])
    for entry in control["entries"]:
        if not _live(entry):
            result["unavailable_segments"].append("expired")
            continue
        try:
            raw = _read(folder / (entry["id"] + ".json"))
            _safe(sha256(raw).hexdigest() == entry["body"])
            segment = parse_json(raw)
            _safe(segment["scope"] == folder.name and segment["expires_at"] == entry["expires_at"])
            result["segments"].append(segment)
        except (DomainError, *_ERRORS):
            result["unavailable_segments"].append("unverified")
    if not result["segments"]:
        result["status"] = "unavailable"
    else:
        result.update(_ordered(result["segments"]))
    return result


def _combined(manual, automatic):
    """One reading copy per source position, even after a manual gap repair."""
    if not automatic:
        return manual
    result = {**manual, "automatic": {k: v for k, v in automatic.items() if k != "segments"}}
    spans = automatic["segments"] + manual["segments"]
    if not spans:
        if manual["status"] == "disabled":
            result["status"] = "unavailable" if automatic["status"] == "granted" else automatic["status"]
        return result
    positions = {}
    conflicts = set()
    selected = []
    for span in spans:
        messages = []
        for item in span["messages"]:
            key = (span["host"], span["thread_id"], span["source_id"], item["line"])
            speech = (item["role"], item["text"], item["occurred_at"], item.get("step_index"))
            if key not in positions:
                positions[key] = speech
                messages.append(item)
            elif positions[key] != speech:
                conflicts.add(key)
        if messages:
            selected.append({**span, "messages": messages})
    if conflicts:
        # A changed source is not a correction. Keep unrelated windows usable.
        affected = {key[:3] for key in conflicts}
        selected = [s for s in selected if (s["host"], s["thread_id"], s["source_id"]) not in affected]
        result.setdefault("unavailable_segments", []).append("conflicting_source_versions")
    result.update(_ordered(selected), status="available" if selected else "unavailable",
                  coverage="verified_ranges_only")
    return result


def read_dialogue(instance, course_id, activity_id, *, state=None, instance_id=None):
    """Read local copies only. Never use stale preparation state as permission."""
    try:
        store = _existing_store(instance)
        auto = _plain(store.root / ".dialogue-auto-v1").exists()
        if not auto and (not _plain(store.root / ".dialogue-v1").exists()
                         or instance_id and not _directory(store.root, instance_id, course_id, activity_id).exists()):
            return {"status": "disabled", "segments": []}
        with store._lock():
            actual = store._read_locked()[0]
            identity = store.last_verification["instance_id"]
            _safe((state is None or state == actual) and (not instance_id or instance_id == identity))
            if not _scope(actual, course_id, activity_id):
                return {"status": "disabled", "segments": []}
            manual = _view(_directory(store.root, identity, course_id, activity_id))
            if not auto:
                return manual
            from t2ag_next.service.dialogue_consent import view
            return _combined(manual, view(store, course_id, activity_id))
    except (DomainError, *_ERRORS):
        return {"status": "unavailable", "segments": []}


def _register(store, folder, control, request, segment):
    require(segment["messages"], "DIALOGUE_EMPTY", "No verified speech in range.")
    require(request.get("sha256") == segment["sha256"],
            "DIALOGUE_CHANGED", "Selected bytes changed. Verify the range again.")
    group = sha256(_bytes([segment["host"], segment["thread_id"]])).hexdigest()
    start, end = segment["start_line"], segment["end_line"]
    entry = {"group": group, "source": segment["source_id"], "start": start, "end": end,
             "digest": segment["sha256"], "session_id": request.get("session_id"),
             "expires_at": request.get("expires_at")}
    # A split/rotated file can contain an earlier prefix. Refuse an ambiguous
    # overlap across files; never coalesce repeated words within a file.
    events = {sha256(_bytes([m["role"], m["text"], m["occurred_at"], m.get("step_index")])).hexdigest()
              for m in segment["messages"] if m["occurred_at"] or "step_index" in m}
    identity = sha256(_bytes([folder.name, entry])).hexdigest()
    for old in control["entries"]:
        if old["id"] == identity:
            _safe(_live(old) and sha256(_read(folder / (identity + ".json"))).hexdigest() == old["body"])
            return True
        if old["group"] == group:
            disjoint = (end < old["start"] or start > old["end"]) if old["source"] == entry["source"] else (
                old["digest"] != entry["digest"] and events.isdisjoint(old["events"]))
            require(disjoint,
                    "DIALOGUE_OVERLAP", "Repeated or overlapping range. Verify a disjoint interval.")
    _safe(_live(entry))
    raw = _bytes({**segment, "scope": folder.name, "captured_at": _now().isoformat(),
                  "expires_at": entry["expires_at"], "session_id": entry["session_id"]})
    _save(store, folder, identity + ".json", raw)
    control["entries"].append({**entry, "id": identity, "body": sha256(raw).hexdigest(), "events": sorted(events)})
    control["status"] = "available"
    _commit(store, folder, control)
    return False


def _last_restore(state, entries, course):
    """Follow student version pointers, never replay or search the classroom log."""
    version = state["objects"]["student/current"]["version"]
    while version:
        current = entries[version]
        previous = current["request"]["expected"].get("student/current")
        require(type(previous) is int and 0 <= previous < version, "DIALOGUE_PERMISSION",
                "Cannot verify past classroom material preferences.")
        earlier = entries[previous]
        students = [effect["data"] for effect in earlier["effects"]
                    if effect["kind"] == "student" and effect["id"] == "current"]
        require(len(students) == 1 and _stamp(earlier["timestamp"]) <= _stamp(current["timestamp"]),
                "DIALOGUE_PERMISSION", "Cannot verify past student settings or their order.")
        # A batch keeps only its final effect. A disable followed by restore
        # inside that same commit must still bound any subsequent backfill.
        steps = (current["request"]["payload"]["steps"]
                 if current["request"]["action"] == "__journal_batch__" else ())
        suspended = any(step["action"] == "student.update"
                        and step["payload"].get("id") == "current"
                        and "1" not in enabled_items(step["payload"]["declarations"], course)
                        for step in steps)
        if suspended or "1" not in enabled_items(students[0], course):
            return _stamp(current["timestamp"])
        version = previous
    return None


def _select(state, entries, request, control):
    if request["op"] == "import":
        require(type(request.get("generation", 0)) is int and request.get("generation", 0) == control["generation"],
                "DIALOGUE_STALE", "Permission changed. Review and authorize a new preview.")
        require(isinstance(request.get("sha256"), str) and re.fullmatch("[a-f0-9]{64}", request["sha256"]),
                "DIALOGUE_CHANGED", "Use the verified preview digest.")
    if "session_id" in request:
        require(get(state, "session", request["session_id"]).get("activity_id") == request["activity_id"],
                "DIALOGUE_SCOPE", "Session does not belong to this activity.")
    if request.get("expires_at") is not None:
        require(_live(request), "DIALOGUE_EXPIRY", "Permission expired.")
    after = _last_restore(state, entries, request["course_id"])
    if "after" in control:
        resumed = _stamp(control["after"])
        after = max(after, resumed) if after else resumed
    segment = _extract_authorized(request)
    if after:
        now = _now()
        require(all(m["occurred_at"] and after < _stamp(m["occurred_at"]) <= now for m in segment["messages"]),
                "DIALOGUE_PAUSE", "Only verifiable speech after renewed permission can be added.")
    return segment


def _manage(store, state, entries, request):
    op = request["op"]
    allowed = _SOURCE if op in ("import", "preview") else {"authorized"} if op == "resume" else set()
    require(request.keys() <= _BASIC | allowed
            and op in ("import", "preview", "status", "resume", "pause", "delete", "revoke", "purge"),
            "DIALOGUE_REQUEST", "Unknown operation or unexpected fields.")
    course, activity = request["course_id"], request["activity_id"]
    enabled = _scope(state, course, activity)
    folder = _directory(store.root, store.last_verification["instance_id"], course, activity)
    control = _control(folder)
    changed = False
    extra = {}
    if op in ("import", "preview"):
        require(enabled and request.get("authorized") is True and request.get("scope_confirmed") is True
                and control["status"] not in ("paused", "revoked", "deleted"),
                "DIALOGUE_PERMISSION", "Permission or scope missing, paused or revoked.")
        segment = _select(state, entries, request, control)
        if op == "preview":
            return {"status": "preview", "generation": control["generation"], "sha256": segment["sha256"],
                    "positions": [{"line": m["line"], "role": m["role"]} for m in segment["messages"]],
                    "excluded_lines": segment["excluded_lines"], "gaps": segment["gaps"],
                    "coverage": segment["coverage"], "tail": segment["tail"]}
        replayed = _register(store, folder, control, request, segment)
        extra = {"replayed": replayed, "sha256": segment["sha256"], "messages": len(segment["messages"]),
                 "gaps": segment["gaps"], "tail": segment["tail"]}
    elif op in ("delete", "revoke"):
        control.update(status="deleted" if op == "delete" else "revoked", entries=[])
        changed = True
    elif op == "purge":
        control["entries"] = [entry for entry in control["entries"] if _live(entry)]
        control["status"] = _status(control)
        changed = True
    elif op == "pause" and control["status"] != "paused":
        control["status"] = "paused"
        changed = True
    elif op == "resume":
        require(enabled and request.get("authorized") is True and control["status"] in ("paused", "revoked", "deleted"),
                "DIALOGUE_PERMISSION", "Explicitly authorize a stopped archive before resuming.")
        control.update(status="available" if control["entries"] else "off", after=_now().isoformat())
        changed = True
    if changed:
        if op in ("pause", "revoke", "delete") and _plain(store.root / ".dialogue-auto-v1").exists():
            from t2ag_next.service.dialogue_consent import legacy_stop
            legacy_stop(store, course, activity, op)
        control["generation"] += 1
        _commit(store, folder, control)
    return {"status": _status(control), "generation": control["generation"], "enabled": enabled,
            "segment_count": len(control["entries"]), **extra}


def manage_dialogue(instance, request):
    """Serialize permission changes, teacher events and explicit imports with instance writers."""
    try:
        require(isinstance(request, dict) and {"op", "course_id"} <= request.keys(),
                "DIALOGUE_REQUEST", "Operation and course required.")
        store = _existing_store(instance)
        with store._lock():
            state, entries, _, _ = store._read_locked()
            if request["op"] in ("consent", "grant", "suspend", "withdraw", "erase", "expire", "event"):
                from t2ag_next.service.dialogue_consent import manage
                return manage(store, state, entries, request)
            require(_BASIC <= request.keys(), "DIALOGUE_REQUEST", "Activity required.")
            return _manage(store, state, entries, request)
    except DomainError as exc:
        if exc.code.startswith("DIALOGUE_"):
            raise
        raise DomainError("DIALOGUE_SCOPE", "Cannot verify instance, activity or archive.") from None
    except _ERRORS:
        raise DomainError("DIALOGUE_UNAVAILABLE", "Check the request, source and local archive.") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True)
    parser.add_argument("request", type=Path)
    args = parser.parse_args()
    try:
        payload = sys.stdin.buffer.read() if args.request == Path("-") else _read(args.request.absolute())
        result = manage_dialogue(args.instance, parse_json(payload))
    except (DomainError, *_ERRORS) as exc:
        code = exc.code if isinstance(exc, DomainError) and exc.code.startswith("DIALOGUE_") else "DIALOGUE_REQUEST"
        print(json.dumps({"ok": False, "code": code}))
        return 1
    print(json.dumps({"ok": True, **result}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
