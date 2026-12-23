"""Read preselected internal engagement spans under a separate, live mandate."""
from collections.abc import Sequence
from copy import deepcopy
from math import isfinite
from time import time

from t2ag_next.core.model import DomainError, key
from t2ag_next.domains import originals


_ASSIGNMENT = {"engagement_id", "holder", "role", "purpose"}
_REQUEST = _ASSIGNMENT | {"recipient", "action"}
_LABELS = ("engagement_id", "entry_id", "entry_kind", "role", "source", "sha256")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _live(row, request, fields):
    expiry = row["expires_at"]
    return (row["active"] is True and _text(row["source"])
            and type(expiry) in (int, float) and isfinite(expiry) and expiry > time()
            and all(row[k] == request[k] for k in fields))


def _permitted(request, grant):
    items, required = grant["items"], grant["required"]
    if not (_text(grant["instance_id"])
            and _live(grant["assignment"], request, _ASSIGNMENT)
            and _live(grant["permission"], request, _REQUEST)
            and isinstance(items, list) and items and isinstance(required, list)):
        return False
    if request["action"] in ("quote", "return") and len(items) != 1:
        return False
    return (all(ref["engagement_id"] == request["engagement_id"] for ref in items)
            and all(all(_text(ref[k]) for k in _LABELS)
                    and all(type(ref[k]) is int for k in ("version", "start", "end"))
                    and ref["version"] > 0 and 0 <= ref["start"] < ref["end"]
                    for ref in items + required))


def _row(state, kind, identity):
    row = state["objects"][key(kind, identity)]
    if (row["kind"] != kind or row["id"] != identity
            or type(row["version"]) is not int or not 0 < row["version"] <= state["revision"]):
        raise ValueError
    originals._available(row["data"])
    return row


def _status(state, identity):
    owner = _row(state, "engagement", identity)["data"]
    if owner["governance"] != "internal" or owner["status"] not in ("ongoing", "active", "paused"):
        raise ValueError
    return owner["status"]


def _select(state, ref):
    row = _row(state, "engagement_entry", ref["entry_id"])
    entry = row["data"]
    if (row["version"] != ref["version"]
            or any(entry[k] != ref[k] for k in ("engagement_id", "entry_kind"))
            or any(entry["provenance"][k] != ref[k] for k in ("role", "source"))):
        raise ValueError
    return originals.select_text(entry["body"], ref)[0]


def _prepare(snapshot, request, grant):
    state, basis = snapshot["state"], snapshot["basis"]
    if (basis["instance_id"] != grant["instance_id"] or type(state["revision"]) is not int
            or type(basis["revision"]) is not int or basis["revision"] != state["revision"]):
        raise ValueError
    status = _status(state, request["engagement_id"])
    # The controller selects only the authorized stopping point for a paused
    # engagement. Its free-form entry_kind is not a lifecycle instruction.
    if status == "paused" and request["action"] != "resume":
        raise ValueError
    for ref in grant["required"]:
        _status(state, ref["engagement_id"])
        _select(state, ref)
    return {"status": status, "items": [
        {"id": ref["entry_id"], "text": _select(state, ref)} for ref in grant["items"]]}


def _deliver(prepared, action, terms):
    if action == "resume":
        return prepared
    if action in ("quote", "return"):
        return prepared["items"][0]["text"]
    scored = [(sum(term in item["text"] for term in terms), item) for item in prepared["items"]]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for score, item in scored[:8] if score]


def read_handoff(journal, request, *, current_permission, terms=()):
    """The caller independently verifies identity, assignment, evidence and allowed spans."""
    try:
        if not (isinstance(request, dict) and request.keys() == _REQUEST
                and all(map(_text, request.values()))):
            return None
        expected = request.copy()
        action = expected["action"]
        if action not in ("resume", "quote", "return", "recall"):
            return None
        if action in ("resume", "recall") and expected["holder"] != expected["recipient"]:
            return None
        if action == "recall":
            if not (isinstance(terms, Sequence) and not isinstance(terms, str)
                    and terms and all(map(_text, terms))):
                return None
            terms = frozenset(terms)

        # As for reading excerpts, bracket each snapshot with live checks.
        # The final snapshot is a cutoff, not an atomic cross-system transaction.
        grant = prepared = None
        for _ in range(3):
            before = current_permission()
            if request != expected or not _permitted(expected, before):
                return None
            if grant is None:
                grant = deepcopy(before)
            elif before != grant:
                return None
            snapshot = journal.read_snapshot()
            after = current_permission()
            if request != expected or any(live != grant or not _permitted(expected, live) for live in (before, after)):
                return None
            checked = _prepare(snapshot, expected, grant)
            if prepared is not None and checked != prepared:
                return None
            prepared = checked
        result = _deliver(prepared, action, terms)
        return result if request == expected and after == grant and _permitted(expected, after) else None
    except (DomainError, LookupError, TypeError, ValueError, AttributeError, OverflowError,
            OSError, RuntimeError, StopIteration):
        return None
