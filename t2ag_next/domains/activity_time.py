"""Read-only native reporting and explicitly permitted personal time.

The trusted caller checks source evidence and supplies permitted goal aliases.
Aliases are references, not time ownership or formal course recognition. This
module neither reads source prose nor infers work from a reservation or plan.
"""
from datetime import datetime, timedelta
import json
from math import isfinite

from t2ag_next.core.model import DomainError, require


def _date(value):
    require(isinstance(value, str), "INVALID_TIME", "Give an ISO time with a timezone.")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise DomainError("INVALID_TIME", "Invalid ISO time.") from error
    require(result.utcoffset() is not None, "INVALID_TIME", "Time needs a timezone.")
    return result


def _seconds(value):
    return type(value) in (int, float) and isfinite(value) and value >= 0


def _data(state, kind, identity):
    if not isinstance(identity, str) or not identity.strip():
        return None
    entity = state.get("objects", {}).get(kind + "/" + identity)
    return entity["data"] if entity else None


def effective_timespans(state):
    """Current native reports, inheriting a session only when omitted.

    The last report supplies its duration and native scope. A correction may
    explicitly reassign (or clear) its session; superseded reports cannot keep
    covering that previous session. Older corrections that omitted session_id
    inherit the most recent explicit value on their single native chain.
    Stored reports are never rewritten by this projection.
    """
    spans = {name[len("timespan/"):]: entity["data"]
             for name, entity in state.get("objects", {}).items() if name.startswith("timespan/")}
    successors = {}
    for identity, span in spans.items():
        if span.get("corrects"):
            successors.setdefault(span["corrects"], []).append(identity)
    result = {}
    for identity, span in spans.items():
        if identity in successors:
            continue
        current, seen = span, {identity}
        report = dict(span)
        while "session_id" not in current and current.get("corrects"):
            parent_id = current["corrects"]
            parent = spans.get(parent_id)
            if (parent_id in seen or parent is None or len(successors[parent_id]) != 1
                    or any(parent.get(name) != current.get(name) for name in ("activity_id", "course_id", "anchor"))):
                break
            seen.add(parent_id)
            current = parent
        if "session_id" in current:
            report["session_id"] = current["session_id"]
        result[identity] = report
    return result


def session_time_gaps(state, activity_ids=None, *, as_of=None):
    """Closed native sessions without a time report, with no inferred date.

    The activity owner may call this for its own activities. It is not used by
    ``work_time``: a permission-bound selection must not inspect other sessions.
    A later attributed time report resolves the session gap. Only its effective
    correction owner counts; superseded session ownership does not survive.
    """
    objects = state.get("objects", {})
    attributed = set()
    for span in effective_timespans(state).values():
        if as_of is not None and span.get("learning_day") and span["learning_day"] > as_of:
            continue
        session_id = span.get("session_id")
        session = _data(state, "session", session_id)
        if session and session.get("activity_id") == span.get("activity_id"):
            attributed.add(session_id)
    result = {}
    for name, entity in objects.items():
        if not name.startswith("session/"):
            continue
        session, identity = entity["data"], entity["id"]
        activity_id = session.get("activity_id")
        if (session.get("status") != "closed" or identity in attributed
                or activity_ids is not None and activity_id not in activity_ids):
            continue
        activity = _data(state, "activity", activity_id)
        if not activity or not activity.get("course_id"):
            continue
        day = session.get("learning_day")
        if as_of is not None and day is not None and day > as_of:
            continue
        result[identity] = {"activity_id": activity_id, "course_id": activity["course_id"],
                            "learning_day": day,
                            "quality": "unknown" if session.get("time", {}).get("quality") == "unknown"
                            else "unreported"}
    return result


def _owner(state, span):
    """Inspect only native attribution and neutral source identities."""
    activity_id, course_id = span.get("activity_id"), span.get("course_id")
    if activity_id:
        activity = _data(state, "activity", activity_id)
        if not activity or not activity.get("course_id"):
            return False
        if course_id and course_id != activity["course_id"]:
            return False
        course_id = activity["course_id"]
    if course_id and _data(state, "course", course_id) is None:
        return False
    if span.get("session_id"):
        session = _data(state, "session", span["session_id"])
        if not session or not activity_id or session.get("activity_id") != activity_id:
            return False
    anchor = span.get("anchor")
    if anchor is None:
        return bool(activity_id or course_id)
    if not isinstance(anchor, dict) or not all(isinstance(anchor.get(k), str) and anchor[k].strip()
                                               for k in ("anchor_kind", "anchor_id")):
        return False
    if anchor["anchor_kind"] != "reading":
        return True  # Existing open locators do not confer course recognition.
    if activity_id or course_id or span.get("session_id"):
        return False
    reading = _data(state, "reading", anchor["anchor_id"])
    if reading is None:
        return False
    resources = reading.get("resources", [])
    bid, did = anchor.get("book_id"), anchor.get("document_id")
    books = [r for r in resources if isinstance(r, dict) and r.get("role") == "book"]
    if not bid and not did:
        return not books  # Legacy unstructured ARs retain their attribution.
    book = next((r for r in books if r.get("identity") == bid), None)
    if not book or not did:
        return False
    return any(isinstance(d, dict) and d.get("identity") == did
               for d in book.get("documents", [])) or any(
        isinstance(d, dict) and d.get("role") == "document" and d.get("book_id") == bid
        and d.get("identity") == did for d in resources)


def _interval(state, span, as_of):
    if span.get("quality") not in ("exact", "estimated") or not _seconds(span.get("seconds")):
        return None
    if not _owner(state, span):
        return None
    try:
        seconds = span["seconds"]
        if span.get("started_at") is not None:
            start = _date(span["started_at"])
            end = start + timedelta(seconds=seconds)
            if span.get("ended_at") is not None and _date(span["ended_at"]) != end:
                return None
        elif span.get("ended_at") is not None:
            end = _date(span["ended_at"])
            start = end - timedelta(seconds=seconds)
        else:
            return None
    except (DomainError, OverflowError):
        return None
    return (start, end) if as_of is None or end <= as_of else None


def _overlaps(intervals):
    conflicts = set()
    items = list(intervals.items())
    for n, (left, (start, end)) in enumerate(items):
        for right, (other_start, other_end) in items[n + 1:]:
            if max(start, other_start) < min(end, other_end):
                conflicts.update((left, right))
    return conflicts


def native_time_conflicts(state, spans):
    """Conflicting reports inside each native responsibility, never added.

    Course budgets retain their separate course attribution. They are not a
    cross-course personal total; that requires permission-bound ``work_time``,
    which compares all selected occurrences regardless of native scope.
    """
    groups = {}
    for identity, span in spans.items():
        interval = _interval(state, span, None)
        if interval is None:
            continue
        if span.get("activity_id"):
            owner = ("activity", span["activity_id"])
        else:
            owner = ("scope", json.dumps({name: span[name] for name in ("course_id", "anchor") if name in span},
                                         sort_keys=True, ensure_ascii=False))
        groups.setdefault(owner, {})[identity] = interval
    return set().union(*(_overlaps(intervals) for intervals in groups.values())) if groups else set()


def work_time(state, refs, *, as_of):
    """Count completed permitted occurrences once, with uncertainty retained.

    Missing/stale evidence or conflicting intervals makes the complete total
    unknown. ``known_seconds`` still reports valid non-conflicting coverage.
    An empty selection means no actual evidence, not a proven zero duration.
    ``by_goal`` values are seconds or None; they must never be summed to obtain
    personal time. Internal ``used_ids`` is for the trusted verification side.
    """
    observed = _date(as_of)
    require(isinstance(state, dict) and isinstance(refs, list), "INVALID_PAYLOAD", "Use a state and a list of references.")
    goals, permitted, bad = set(), {}, set()
    for ref in refs:
        require(isinstance(ref, dict) and isinstance(ref.get("id"), str) and bool(ref["id"].strip())
                and type(ref.get("version")) is int and ref["version"] > 0
                and isinstance(ref.get("goals"), list)
                and all(isinstance(g, str) and g.strip() for g in ref["goals"]),
                "INVALID_PAYLOAD", "Each reference needs an ID, version and goal aliases.")
        identity = ref["id"]
        goals.update(ref["goals"])
        entity = state.get("objects", {}).get("timespan/" + identity)
        if not entity or entity["version"] != ref["version"]:
            bad.update(ref["goals"])
            # Keep a separate flag even when this reference has no goal alias.
            permitted.setdefault(identity, {"valid": False, "goals": set()})
            permitted[identity]["valid"] = False
        else:
            permitted.setdefault(identity, {"valid": True, "goals": set()})
        permitted[identity]["goals"].update(ref["goals"])

    # Only neutral correction metadata is inspected outside permitted spans.
    successors = {}
    for key, entity in state.get("objects", {}).items():
        if key.startswith("timespan/") and entity["data"].get("corrects"):
            successors.setdefault(entity["data"]["corrects"], []).append(key[len("timespan/"):])
    effective, incomplete = {}, not refs
    for identity, ref in permitted.items():
        current, seen = identity, set()
        valid = ref["valid"]
        while current in successors:
            if current in seen or len(successors[current]) != 1:
                valid = False
                break
            seen.add(current)
            current = successors[current][0]
            # No permission is inferred from a correction pointer.
            if current not in permitted or not permitted[current]["valid"]:
                valid = False
                break
        if not valid:
            incomplete = True
            bad.update(ref["goals"])
            continue
        effective.setdefault(current, set()).update(ref["goals"])

    intervals = {}
    for identity, aliases in effective.items():
        span = _data(state, "timespan", identity)
        interval = _interval(state, span, observed)
        if interval is None:
            incomplete = True
            bad.update(aliases)
        else:
            intervals[identity] = interval
    conflicts = _overlaps(intervals)
    for identity in conflicts:
        bad.update(effective[identity])
    incomplete = incomplete or bool(conflicts)
    used = sorted(set(intervals) - conflicts)
    known = sum(_data(state, "timespan", i)["seconds"] for i in used)
    estimated = any(_data(state, "timespan", i)["quality"] == "estimated" for i in used)
    return {"seconds": None if incomplete else known,
            "quality": "unknown" if incomplete else "estimated" if estimated else "exact",
            "known_seconds": known,
            "by_goal": {g: None if g in bad else sum(_data(state, "timespan", i)["seconds"]
                        for i in used if g in effective[i]) for g in sorted(goals)},
            "used_ids": used}


def reservation_use(*, reserved, elapsed, actual, released):
    """Separate reserved opportunity, elapsed window and evidenced actual work."""
    require(_seconds(reserved) and _seconds(elapsed) and elapsed <= reserved
            and (actual is None or _seconds(actual) and actual <= elapsed)
            and type(released) is bool, "INVALID_PAYLOAD", "Use nonnegative window durations and an explicit release.")
    return {"reserved": reserved, "elapsed": elapsed, "actual": actual,
            "reusable": reserved - elapsed if released else 0}
