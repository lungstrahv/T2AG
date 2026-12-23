"""Read-only estimates and responsibility from caller-verified host receipts.

The caller verifies permissions, actual origins, order and acceptance evidence.
No helper dispatches work, authenticates a receipt or transfers signing rights.
"""
from math import isfinite

from t2ag_next.core.model import require


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _seconds(value):
    return type(value) in (int, float) and isfinite(value) and value >= 0


def compare_preparation(*, personal, checks, review, capacity, limit, occupied=0,
                        early=True, exclusive=False, after_person=False):
    """Estimate two independent checks and their review; seconds, not actuals.

    Position counts include the responsible executor. ``after_person`` delays
    only review; ``early=False`` delays all preparation until personal delivery.
    A predicted personal finish is never proof that the person submitted.
    """
    require(_seconds(personal) and isinstance(checks, list) and len(checks) == 2
            and all(_seconds(value) for value in checks) and _seconds(review),
            "INVALID_PAYLOAD", "Supply personal, two checks and review in nonnegative seconds.")
    require(all(type(value) is int and value >= 0 for value in (capacity, limit, occupied))
            and all(type(value) is bool for value in (early, exclusive, after_person)),
            "INVALID_PAYLOAD", "Use nonnegative position counts and explicit boolean conditions.")
    effort = sum(checks) + review
    available = max(0, min(capacity, limit) - occupied)
    if not available:
        return {"mode": "unavailable", "ready": None, "together": None,
                "wait": None, "effort": effort}
    parallel = available >= 2 and not exclusive
    checked = (0 if early else personal) + (max(checks) if parallel else sum(checks))
    ready = max(checked, personal if after_person else 0) + review
    together = max(personal, ready)
    return {"mode": "parallel" if parallel else "serial", "ready": ready,
            "together": together, "wait": together - personal, "effort": effort}


def work_status(*, task, version, owner, assignee, events, connected=True):
    """Replay one appointment, deduplicating actual (origin, event) receipts.

    ``accepted`` is already verified acceptance evidence, including a verified
    preassignment trigger. A read receipt alone is never that evidence.
    Offline/ambiguous results keep prior verified facts, but cannot release a
    delivery. ``occupied`` is the last verified occupancy, not a live probe.
    """
    require(all(_text(value) for value in (task, version, owner, assignee))
            and isinstance(events, list) and type(connected) is bool,
            "INVALID_PAYLOAD", "Supply one task, version, appointment and ordered receipt list.")
    kinds = {"sent", "received", "read", "accepted", "started", "stop_requested",
             "completed", "returned", "declined", "stopped"}
    selected, identities, conflicts = [], {}, set()
    for row in events:
        require(isinstance(row, dict) and all(_text(row.get(key)) for key in
                ("task", "version", "origin", "event", "actor", "kind")),
                "INVALID_PAYLOAD", "Each receipt needs task, version, origin, event, actor and kind.")
        if row["task"] != task or row["version"] != version:
            continue
        actors = (owner, assignee) if row["kind"] in ("sent", "stop_requested") else (assignee,)
        if row["actor"] not in actors:
            continue
        require(row["kind"] in kinds, "INVALID_PAYLOAD", "Use a supported coordination receipt kind.")
        identity = (row["origin"], row["event"])
        fact = (row["actor"], row["kind"])
        if identity in identities:
            if identities[identity] != fact:
                conflicts.add(identity)
            continue
        identities[identity] = fact
        selected.append(row)

    stage, last_event = "planned", None
    accepted = completed = returned = declined = stopping = occupied = False
    uncertain = bool(conflicts)
    delivery_rank = {"planned": 0, "sent": 1, "received": 2, "read": 3}
    for row in selected:
        identity = (row["origin"], row["event"])
        if identity in conflicts:
            continue
        kind = row["kind"]
        last_event = {"origin": row["origin"], "event": row["event"]}
        if kind in delivery_rank:
            if stage in delivery_rank and delivery_rank[kind] > delivery_rank[stage]:
                stage = kind
        elif kind == "stop_requested":
            stopping = True
            stage = kind
        elif kind == "stopped":
            stopping, occupied, stage = True, False, kind
        elif kind == "completed":
            occupied = False  # Actual execution ended, even after a stop request.
            if accepted and not declined and not returned:
                completed = True
            if not (returned or declined):
                stage = kind
        elif kind == "declined":
            declined, stage = True, kind  # Return of responsibility is not proof of stopping.
        elif kind == "returned":
            if accepted and completed and not declined:
                returned, stage = True, kind
            else:
                uncertain = True  # A report cannot invent a formal handback.
        elif kind == "accepted":
            if returned or declined or stopping:
                uncertain = True
            else:
                accepted = True
                if stage in delivery_rank:
                    stage = kind
        elif kind == "started":
            occupied = True  # Even an unauthorized late start consumes a real position.
            if completed or returned or declined or stopping:
                uncertain = True
            stage = kind

    ready = accepted and completed and returned and not (declined or stopping or uncertain)
    responsible = assignee if accepted and not (returned or declined) else owner
    return {"stage": stage if connected and not uncertain else "unknown",
            "last_verified_stage": stage, "responsible": responsible,
            "occupied": occupied, "ready": bool(ready and connected),
            "last_event": last_event, "stopping": stopping,
            "uncertain": uncertain or not connected}


def observed_effort(rows):
    """Sum unique observed execution, never waiting or estimated preparation.

    A known duration resolves an unknown copy of the same receipt. Conflicting
    known durations invalidate only that receipt; all other known work remains.
    No rows means missing coverage, rather than evidenced zero consumption.
    """
    require(isinstance(rows, list), "INVALID_PAYLOAD", "Supply observed execution rows.")
    grouped = {}
    for row in rows:
        require(isinstance(row, dict) and _text(row.get("id")) and "seconds" in row
                and (row["seconds"] is None or _seconds(row["seconds"])),
                "INVALID_PAYLOAD", "Each observed row needs an ID and known seconds or None.")
        values = grouped.setdefault(row["id"], set())
        if row["seconds"] is not None:
            values.add(row["seconds"])
    known = {identity: next(iter(values)) for identity, values in grouped.items() if len(values) == 1}
    unknown = sorted(identity for identity, values in grouped.items() if not values)
    conflicts = sorted(identity for identity, values in grouped.items() if len(values) > 1)
    total = sum(known.values())
    return {"known_seconds": total, "seconds": total if rows and not (unknown or conflicts) else None,
            "known_ids": sorted(known), "unknown_ids": unknown, "conflicting_ids": conflicts}
