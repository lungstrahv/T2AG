"""Course-scoped permission and event registration, under the instance writer lock."""
from __future__ import annotations

from hashlib import sha256
import re

from t2ag_next.core.instance_layout import _plain
from t2ag_next.core.model import get, parse_json, require
from t2ag_next.service import dialogue as archive

HOSTS = {"codex", "antigravity"}
EVENTS = {"begin", "sync", "break", "close", "review", "finish"}
OPS = {"consent", "grant", "suspend", "withdraw", "erase", "expire", "event"}


def _folder(store, course):
    key = sha256(archive._bytes([store.last_verification["instance_id"], course])).hexdigest()
    return _plain(store.root / ".dialogue-auto-v1" / key)


def _load(folder):
    path = _plain(folder / "control.json")
    if not path.exists():
        return {"scope": folder.name, "generation": 0, "policy": None, "limits": {}, "records": {}}
    data = parse_json(archive._read(path))
    archive._safe(data["scope"] == folder.name and type(data["generation"]) is int
                  and isinstance(data["limits"], dict) and isinstance(data["records"], dict))
    return data


def _commit(store, folder, data):
    # Publish the index before collecting orphaned bodies. Retrying cleanup
    # also removes bodies from an interrupted publication.
    archive._save(store, folder, "control.json", archive._bytes(data))
    _collect(store, folder, data)


def _collect(store, folder, data):
    keep = {item["body"] + ".json" for row in data["records"].values() for item in row["bodies"]}
    for path in folder.iterdir():
        if (re.fullmatch(r"[0-9a-f]{64}\.json", path.name) and path.name not in keep
                or path.name.startswith(".pending-")):
            _plain(path).unlink()
    store._directory_sync(folder)


def _effective(data, activity, now):
    policies = [p for p in (data["policy"], data["limits"].get(activity)) if p is not None]
    if not policies:
        return {"status": "off", "hosts": []}
    for policy in policies:
        if policy["status"] != "granted":
            return {"status": policy["status"], "hosts": []}
    hosts = HOSTS.intersection(*(p["hosts"] for p in policies))
    ends = [archive._stamp(p["expires_at"]) for p in policies if p["expires_at"]]
    until = min(ends).isoformat() if ends else None
    status = "expired" if ends and min(ends) <= now else "granted" if hosts else "off"
    return {"status": status, "hosts": sorted(hosts) if status == "granted" else [],
            "after": max(archive._stamp(p["after"]) for p in policies).isoformat(), "expires_at": until}


def _legacy(store, course, activity):
    path = archive._directory(store.root, store.last_verification["instance_id"], course, activity)
    return archive._control(path)


def _stopped(old):
    return old["status"] in {"paused", "revoked", "deleted"}


def _set_policy(data, activity, policy):
    if activity is None:
        data["policy"] = policy
    else:
        data["limits"][activity] = policy
    data["generation"] += 1


def _live(item, now):
    return not item["expires_at"] or archive._stamp(item["expires_at"]) > now


def _prune(data, activity, now, *, hosts=None, erase=False, until=None):
    for aid in list(data["records"]):
        if activity is not None and aid != activity:
            continue
        row = data["records"][aid]
        if erase or _effective(data, aid, now)["status"] == "expired":
            del data["records"][aid]
            continue
        for kind in ("events", "bodies"):
            row[kind] = [item for item in row[kind] if _live(item, now)
                         and (hosts is None or item["host"] in hosts)]
            if until:
                for item in row[kind]:
                    if not item["expires_at"] or archive._stamp(until) < archive._stamp(item["expires_at"]):
                        item["expires_at"] = until
        row.update(cursor=None, after=now.isoformat(), phase="idle")
        row.pop("host", None)
        row.pop("checked_at", None)
        row.pop("owner", None)
        row.pop("finish_receipt", None)


def _body(folder, ref):
    key = ref["body"]
    archive._safe(re.fullmatch("[0-9a-f]{64}", key))
    raw = archive._read(folder / (key + ".json"))
    archive._safe(sha256(raw).hexdigest() == key)
    return parse_json(raw)


def view(store, course, activity):
    """Read local bodies only; never discover or open a host."""
    folder = _folder(store, course)
    data = _load(folder)
    now = archive._now()
    permission = _effective(data, activity, now)
    if permission["status"] == "off" and activity not in data["records"]:
        return {}
    old = _legacy(store, course, activity)
    status = old["status"] if _stopped(old) else permission["status"]
    result = {"status": status, "segments": [], "events": [], "coverage": "verified_ranges_only",
              "gaps": ["unobserved_intervals_and_tail_unknown"]}
    if status == "granted" and activity in data["records"]:
        row = data["records"][activity]
        result["events"] = [e for e in row["events"] if e["host"] in permission["hosts"] and _live(e, now)]
        for item in row["bodies"]:
            if item["host"] in permission["hosts"] and _live(item, now):
                result["segments"].append({**_body(folder, item), "expires_at": item["expires_at"]})
    return result


def legacy_stop(store, course, activity, op):
    """Narrow existing auto authority before committing a legacy stop."""
    folder = _folder(store, course)
    data = _load(folder)
    if not data["generation"]:
        return
    status = {"pause": "suspended", "delete": "erased", "revoke": "withdrawn"}[op]
    _set_policy(data, activity, {"status": status})
    _prune(data, activity, archive._now(), erase=op != "pause")
    _commit(store, folder, data)


def _store_segment(store, folder, row, segment, after, now, until):
    # Begin and retries may cover an already registered physical message.
    seen = {}
    group = (segment["host"], segment["thread_id"], segment["source_id"])
    for ref in row["bodies"]:
        if tuple(ref["group"]) == group and _live(ref, now):
            seen.update({m["line"]: m for m in _body(folder, ref)["messages"]})
    if segment["event"] == "finish" and segment["end_line"] in seen:
        return 0
    fresh = []
    for message in segment["messages"]:
        stamp = message.get("occurred_at")
        require(stamp and after < archive._stamp(stamp) <= now, "DIALOGUE_PERMISSION",
                "Visible speech outside the verified permission interval.")
        line = message["line"]
        if line in seen:
            require(seen[line] == message, "DIALOGUE_CHANGED", "Registered speech differs at this position.")
        else:
            fresh.append(message)
    if not fresh:
        return 0
    body = {**segment, "messages": fresh, "scope": folder.name,
            "captured_at": now.isoformat(), "expires_at": until, "session_id": None}
    raw = archive._bytes(body)
    key = sha256(raw).hexdigest()
    archive._save(store, folder, key + ".json", raw)
    row["bodies"].append({"group": group, "host": group[0], "body": key, "expires_at": until})
    return len(fresh)


def _decision_interval(entries, version, activity, receipt_id):
    """Follow activity versions back from this confirmation to its last proposal."""
    confirmed_at = None
    while version:
        entry = entries[version]
        request = entry["request"]
        steps = request["payload"]["steps"] if request["action"] == "__journal_batch__" else (request,)
        for step in reversed(steps):
            if step["payload"].get("id") != activity:
                continue
            if step["action"] == "activity.close.confirm" and step["request_id"] == receipt_id:
                confirmed_at = archive._stamp(entry["timestamp"])
            elif confirmed_at and step["action"] == "activity.close.propose":
                return archive._stamp(entry["timestamp"]), confirmed_at
        previous = request["expected"].get("activity/" + activity)
        if not confirmed_at or type(previous) is not int or not 0 < previous < version:
            break
        version = previous
    return None


def _gap(host, reason):
    return {"status": "unverified", "host": host, "gaps": [reason], "tail": "unverified"}


def _event(store, folder, data, state, entries, request, now):
    from t2ag_next.service.dialogue_locator import is_current_window, locate

    course, aid, event, host = (request[k] for k in ("course_id", "activity_id", "event", "host"))
    skip = request.get("skip", [])
    require(event in EVENTS and host in HOSTS and isinstance(request.get("trigger", ""), str)
            and isinstance(skip, list) and all(type(i) is str and i in {"1", "2", "3", "4", "5", "6"} for i in skip),
            "DIALOGUE_REQUEST", "Invalid classroom event or practice item.")
    if "call" in request:
        require("trigger" not in request and event != "finish" and isinstance(request["call"], str)
                and re.fullmatch(r"[A-Za-z0-9]{16,64}", request["call"]), "DIALOGUE_REQUEST",
                "Use one teacher invocation marker or one current student statement.")
    p = _effective(data, aid, now)
    old = _legacy(store, course, aid)
    require(p["status"] == "granted" and host in p["hosts"] and not _stopped(old),
            "DIALOGUE_PERMISSION", "Automatic registration is outside the effective permission.")
    row = data["records"].setdefault(aid, {"bodies": [], "events": [], "cursor": None, "phase": "idle"})
    if not archive._scope(state, course, aid) or "1" in request.get("skip", []):
        row.update(cursor=None, after=now.isoformat(), phase="idle")
        row.pop("finish_receipt", None)
        _commit(store, folder, data)
        return {"status": "disabled", "messages": 0, "gaps": ["classroom_material_disabled"]}
    activity = get(state, "activity", aid)
    closed = activity["status"] in {"closed_incomplete", "completed"}
    require(closed == (event == "finish"), "DIALOGUE_SCOPE", "Event does not match formal activity status.")
    boundaries = [archive._stamp(p["after"])]
    for stamp in (row.get("after"), old.get("after")):
        if stamp:
            boundaries.append(archive._stamp(stamp))
    restored = archive._last_restore(state, entries, course)
    if restored:
        boundaries.append(restored)
    after = max(boundaries)
    decision = None
    if event == "finish":
        rid = activity["last_close_id"]
        receipt = get(state, "close", rid)
        require(receipt["proposal"]["activity_id"] == aid, "DIALOGUE_SCOPE", "Missing formal close.")
        decision = _decision_interval(entries, state["objects"]["close/" + rid]["version"], aid, rid)
        words = receipt["decision"]["text"]
        require(isinstance(words, str) and words.strip(), "DIALOGUE_SCOPE", "Missing attributed decision.")
        if not decision or decision[1] <= max(after, decision[0]) or request.get("trigger", words) != words:
            report = _gap(host, "formal_decision_turn_unverified")
            return {**report, "event": event, "messages": 0, "report": report}
        request = {**request, "trigger": words}
        if row.get("finish_receipt") == rid:
            for saved in reversed(row["events"]):
                if saved["event"] == "finish" and saved["report"]["status"] == "verified":
                    if (saved["host"] == host and _live(saved, now)
                            and is_current_window(host, saved["report"]["window_ref"])):
                        return {**saved["report"], "report": saved["report"],
                                "event": event, "messages": 0, "replayed": True}
                    break
    if event == "review":
        require(row["phase"] in {"close", "review"}, "DIALOGUE_SCOPE", "Register the close request first.")
    if row["phase"] in {"close", "review"}:
        require(event != "sync", "DIALOGUE_SCOPE", "Use review for updates after the close request.")
    if row["phase"] == "break" and event != "begin":
        report = _gap(host, "classroom_reentry_requires_begin")
        return {**report, "event": event, "messages": 0, "report": report}
    previous = row["cursor"]
    previous_active = previous is not None
    owner = row.get("owner")
    if previous and owner is None:
        # Previously written live cursors still identify the last verified window.
        ref = sha256(f"{previous['host']}/{previous['thread_id']}".encode()).hexdigest()[:16]
        row["owner"] = owner = {"window_ref": ref, "checked_at": row["checked_at"]}
    if previous and archive._stamp(row["checked_at"]) <= after:
        previous = None
    result = locate(request, previous, after, now, instance=store.root, owner=owner, decision=decision)
    if decision and result["segment"] and any(archive._stamp(m["occurred_at"]) > decision[1]
                                              for m in result["segment"]["messages"]):
        result = {"cursor": None, "segment": None, "report": _gap(host, "speech_after_formal_close")}
    report = dict(result["report"])
    report["gaps"] = list(report["gaps"])
    if previous_active and (previous is None or event == "begin"):
        report["gaps"].append("previous_interval_tail_unverified")
    segment = result["segment"]
    added = 0
    if segment:
        archive._safe(segment["host"] == host and result["cursor"] is not None)
        added = _store_segment(store, folder, row, {**segment, "event": event}, after, now, p["expires_at"])
    if decision and report["status"] == "verified" and not added:
        report = {**report, **_gap(host, "formal_decision_turn_unverified"), "messages": 0}
        report.pop("last_verified_line", None)
        report.pop("trigger_line", None)
    entry = {"event": event, "host": host, "report": report, "expires_at": p["expires_at"]}
    if not row["events"] or row["events"][-1] != entry:
        row["events"].append(entry)
    verified = report["status"] == "verified"
    current_window = not owner or report.get("window_ref") == owner["window_ref"]
    if verified:
        row.update(phase=event, cursor=None if event in {"break", "finish"} else result["cursor"],
                   host=host, checked_at=now.isoformat(),
                   owner={"window_ref": report["window_ref"], "checked_at": now.isoformat()})
        if decision:
            row["finish_receipt"] = rid
    elif current_window:
        row["cursor"] = None
        if event in {"break", "close"}:
            row["phase"] = event
    if event == "break" and (verified or current_window):
        row["after"] = now.isoformat()
    _commit(store, folder, data)
    return {**report, "event": event, "messages": added, "report": report}


def manage(store, state, entries, request):
    op, course = request["op"], request["course_id"]
    aid = request.get("activity_id")
    fields = {"op", "course_id", "activity_id"}
    if op == "grant":
        fields.update({"authorized", "hosts", "expires_at", "generation"})
    elif op == "event":
        fields.update({"event", "host", "trigger", "call", "skip"})
    require(op in OPS and request.keys() <= fields and isinstance(course, str)
            and ("activity_id" not in request or isinstance(aid, str) and aid)
            and (op != "event" or aid), "DIALOGUE_REQUEST", "Unexpected automatic registration fields.")
    get(state, "course", course)
    if aid is not None:
        require(get(state, "activity", aid)["course_id"] == course, "DIALOGUE_SCOPE", "Wrong course.")
    folder = _folder(store, course)
    data = _load(folder)
    now = archive._now()
    if op == "event":
        try:
            return _event(store, folder, data, state, entries, request, now)
        except OSError:
            # The replace may have succeeded before the directory flush failed.
            # Keep only bodies referenced by the actual index on disk.
            if folder.is_dir():
                _collect(store, folder, _load(folder))
            raise
    if op == "grant":
        require(request.get("authorized") is True and type(request.get("generation")) is int
                and request["generation"] == data["generation"], "DIALOGUE_STALE",
                "Obtain current consent generation and explicit permission.")
        hosts = request.get("hosts")
        until = request["expires_at"]
        require(isinstance(hosts, list) and hosts and set(hosts) <= HOSTS
                and (until is None or archive._stamp(until) > now),
                "DIALOGUE_PERMISSION", "Select allowed hosts and a future expiry or null.")
        if aid is not None:
            require(not _stopped(_legacy(store, course, aid)), "DIALOGUE_PERMISSION",
                    "The activity archive is stopped.")
        _prune(data, aid, now, hosts=hosts, until=until)
        _set_policy(data, aid, {"status": "granted", "hosts": sorted(set(hosts)),
                                "expires_at": until, "after": now.isoformat()})
    elif op in {"suspend", "withdraw", "erase"}:
        status = {"suspend": "suspended", "withdraw": "withdrawn", "erase": "erased"}[op]
        _prune(data, aid, now, erase=op != "suspend")
        _set_policy(data, aid, {"status": status})
    elif op == "expire":
        targets = list(data["records"]) if aid is None else [aid]
        for target in targets:
            if target not in data["records"]:
                continue
            row = data["records"][target]
            if _effective(data, target, now)["status"] == "expired":
                del data["records"][target]
            else:
                for kind in ("bodies", "events"):
                    row[kind] = [entry for entry in row[kind] if _live(entry, now)]
        # Retry orphan cleanup even if a previous commit removed the last index.
    if op != "consent" and (op != "expire" or data["generation"]):
        _commit(store, folder, data)
    result = _effective(data, aid, now)
    if aid is not None:
        old = _legacy(store, course, aid)
        if _stopped(old):
            result.update(status=old["status"], hosts=[])
    return {**result, "generation": data["generation"]}
