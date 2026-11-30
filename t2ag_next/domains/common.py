"""Pure shared reads, identity checks and learning-day calculation for domains."""
from copy import deepcopy
from datetime import datetime, timedelta

from t2ag_next.core.model import fields, get, key, put, require, version


def _read(s, r, kind, identity):
    data = get(s, kind, identity)
    require(r.get("expected", {}).get(key(kind, identity)) == version(s, kind, identity),
            "STALE_OBJECT", f"Read dependency needs its current version: {kind}/{identity}")
    return data

def _new(s, kind, identity, data):
    require(get(s, kind, identity, False) is None, "IDENTITY_EXISTS", f"Identity cannot be reused: {kind}/{identity}")
    return put(kind, identity, data)

def _all(s, kind):
    # Constraints are evaluated against the current locked state, not an old client count.
    return [(e["id"], e["data"]) for e in s["objects"].values() if e["kind"] == kind]

def _provenance(r):
    a = r.get("actor", {})
    fields(a, "role", "source", "text")
    return deepcopy(a)

# Zones without daylight saving, for hosts without a time-zone database (Windows without tzdata).
FIXED_ZONES = {"Asia/Singapore": 8, "Asia/Shanghai": 8, "Asia/Hong_Kong": 8, "Asia/Taipei": 8, "Asia/Kuala_Lumpur": 8,
               "Asia/Tokyo": 9, "Asia/Seoul": 9, "UTC": 0, "Etc/UTC": 0}

def student_learning_day(state, timestamp):
    """The learning day in the student's own time zone and day cutoff (DEV13b-1 review F1).

    Without a stored learning_timezone the timestamp's own offset is used, as before. The stored day is part of the
    recorded effect, so replay never recomputes it on a host with different time-zone data.
    """
    dt = timestamp if isinstance(timestamp, datetime) else datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
    require(dt.tzinfo is not None, "TIMEZONE_REQUIRED", "Learning time needs an explicit timezone.")
    student = get(state, "student", "current", False) or {}
    zone = student.get("learning_timezone")
    if zone:
        try:
            from zoneinfo import ZoneInfo
            tz = ZoneInfo(zone)
        except Exception:
            require(zone in FIXED_ZONES, "TIMEZONE_UNKNOWN", "No time-zone data for the learner's zone on this host.")
            from datetime import timezone
            tz = timezone(timedelta(hours=FIXED_ZONES[zone]), zone)
        dt = dt.astimezone(tz)
    cutoff = str(student.get("learning_day_cutoff") or "04:00")
    hours, _, minutes = cutoff.partition(":")
    require(hours.isdigit() and (not minutes or minutes.isdigit()), "CUTOFF_FORMAT", "The learning-day cutoff is HH:MM.")
    return (dt.replace(tzinfo=None) - timedelta(hours=int(hours), minutes=int(minutes or 0))).date().isoformat()

def _course(s, r, identity):
    data = _read(s, r, "course", identity)
    require(not data.get("retired"), "COURSE_RETIRED", "Retired course identity is historical.")
    return data

def _activity(s, r, identity):
    data = _read(s, r, "activity", identity)
    require(not data.get("retired"), "ACTIVITY_RETIRED", "Retired activity identity is historical.")
    return data
