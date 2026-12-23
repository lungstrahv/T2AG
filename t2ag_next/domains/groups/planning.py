"""Course-group observations and evidence-derived evaluation.

Frequency and stagnation are separate outcomes. Unknown time and missing anchors
remain unknown; neither is turned into a learner failure or a mastery judgment.
"""
from copy import deepcopy
from datetime import date as calendar_date, datetime, timedelta
import math

from t2ag_next.core.model import DomainError, fields, get, put, require, require_student, require_student_decision, version
from t2ag_next.core.digests import digest
from t2ag_next.domains.common import _read, _new, _all, student_learning_day
from t2ag_next.domains.course.episode_evidence import rules6, scope_anchor
from t2ag_next.domains.activity_time import effective_timespans, native_time_conflicts, session_time_gaps

ACTIONS = {"group.plan.revise", "group.thresholds.configure", "group.observation.record", "group.assess", "group.triage", "group.scope.change", "group.keystone.enter",
           "group.time_plan.configure", "group.frequency.configure", "group.closure.configure", "group.condition.record"}
ENTITY_KINDS = {"group_condition_evidence"}
CONDITION_KINDS = {"course_outcome", "artifact", "debt_disposition", "group_review"}


def _keystone_course(group, keystone_id):
    return group.get("keystone_courses", {}).get(keystone_id) or (
        group["members"][0] if len(group["members"]) == 1 else None
    )


def configure_start_prerequisites(state, request, group, payload):
    """Validate the rules against the group's proposed keystone mapping."""
    configured = "start_prerequisites" in payload
    rules = payload.get("start_prerequisites", group.get("start_prerequisites", []))
    if configured:
        require_student(request)
    require(isinstance(rules, list), "GROUP_START_PREREQUISITES", "Use a list of start prerequisites.")
    declared = set(group.get("keystone_ids", []))
    targets = set()
    for rule in rules:
        require(isinstance(rule, dict) and set(rule) <= {"course_id", "milestone_id", "requires_keystone_ids"},
                "GROUP_START_PREREQUISITES", "Specify the target course, optional milestone, and prerequisite keystones.")
        course_id, milestone_id = rule.get("course_id"), rule.get("milestone_id")
        required = rule.get("requires_keystone_ids")
        require(isinstance(course_id, str) and course_id in group["members"],
                "GROUP_START_PREREQUISITES", "The target course must be a member of this group.")
        if "milestone_id" in rule:
            require(isinstance(milestone_id, str) and bool(milestone_id.strip()),
                    "GROUP_START_PREREQUISITES", "Use a nonempty milestone identity.")
            if milestone_id in declared:
                require(_keystone_course(group, milestone_id) == course_id,
                        "GROUP_START_PREREQUISITES", "A target group keystone must belong to the target course.")
        require(isinstance(required, list) and bool(required) and all(isinstance(k, str) and k in declared for k in required)
                and len(required) == len(set(required)),
                "GROUP_START_PREREQUISITES", "Declare unique prerequisite keystones in this group.")
        require(all(_keystone_course(group, k) in group["members"] and _keystone_course(group, k) != course_id for k in required),
                "GROUP_START_PREREQUISITES", "Each prerequisite keystone needs an explicit owner in another member course.")
        target = (course_id, milestone_id)
        require(target not in targets, "GROUP_START_PREREQUISITES", "Use one rule per course or milestone target.")
        targets.add(target)
    if configured:
        group = {**group, "start_prerequisites": deepcopy(rules)}
    return group


def validate_start(state, request, *, course_id, milestone_id=None):
    """Check the applicable locked group state and return an attributed waiver."""
    payload = request["payload"]
    if request["action"] == "group.keystone.enter":
        group_id = payload["group_id"]
        groups = [(group_id, get(state, "group", group_id))]
    else:
        groups = sorted((i, group) for i, group in _all(state, "group")
                        if group.get("status") in ("planned", "active") and course_id in group["members"])
    missing = []
    for group_id, group in groups:
        required = {k for rule in group.get("start_prerequisites", [])
                    if rule["course_id"] == course_id and rule.get("milestone_id") in (None, milestone_id)
                    for k in rule["requires_keystone_ids"]}
        if required:
            group = _read(state, request, "group", group_id)
            unmet = sorted(required.difference(group.get("completed_keystone_ids", [])))
            if unmet:
                missing.append({"group_id": group_id, "keystone_ids": unmet})
    if not missing:
        return None
    details = {"course_id": course_id, "missing": missing}
    if milestone_id is not None:
        details["milestone_id"] = milestone_id
    quote = payload.get("student_waiver_quote")
    if not isinstance(quote, str) or not quote.strip() or request["actor"].get("role") != "student":
        raise DomainError("GROUP_START_PREREQUISITES", "Complete the named prerequisites or retain the student's informed waiver.", details)
    decision = require_student(request, exact_text=quote)
    return {**details, "student_waiver_quote": quote, "decision": decision}


def _agreement(group, request, payload):
    """A frozen historical fact needs evidence, not another student decision."""
    fields(payload, "basis", "reason")
    if payload["basis"] == "student_decision":
        return {"basis": payload["basis"], "decision": require_student_decision(request, ("configure", "agree", "adopt", "同意", "采用"))}
    require(payload["basis"] == "source_evidence" and group.get("legacy"),
            "GROUP_PLAN_BASIS", "Use a current decision or this migrated group's frozen evidence.")
    refs = payload.get("source_refs")
    require(isinstance(refs, list) and bool(refs), "GROUP_PLAN_EVIDENCE", "Historical mapping needs preserved source excerpts.")
    for ref in refs:
        fields(ref, "field", "value_sha256", "excerpt")
        value = group
        for part in ref["field"].split("."):
            require(isinstance(value, dict) and part in value, "GROUP_PLAN_EVIDENCE", "The preserved source field is missing.")
            value = value[part]
        require(isinstance(value, str) and ref["value_sha256"] == digest(value)
                and isinstance(ref["excerpt"], str) and bool(ref["excerpt"].strip()) and ref["excerpt"] in value,
                "GROUP_PLAN_EVIDENCE", "The excerpt must match this frozen group's source and hash.")
    return {"basis": "source_evidence", "source_refs": deepcopy(refs),
            "legacy": deepcopy(group["legacy"]), "mapping_actor": deepcopy(request["actor"]),
            "interpretation": "agent_attributed; source identity verified, semantic interpretation not machine certified"}


def _seconds(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _validate_time(group, plan):
    required = {"period", "week_starts_on", "course_weekly_seconds", "daily_total_max_seconds",
                "course_daily_seconds", "other_daily_seconds"}
    require(isinstance(plan, dict) and set(plan) == required, "GROUP_TIME_PLAN", "Specify weekly course budgets and daily allocations separately from member capacity.")
    require(plan["period"] == "calendar_week" and type(plan["week_starts_on"]) is int
            and 0 <= plan["week_starts_on"] <= 6, "GROUP_TIME_PLAN", "Calendar weeks need an explicit weekday anchor (Monday=0).")
    for name in ("course_weekly_seconds", "course_daily_seconds"):
        require(isinstance(plan[name], dict) and set(plan[name]) == set(group["members"])
                and all(_seconds(v) for v in plan[name].values()), "GROUP_TIME_PLAN", "Every member needs its own nonnegative time budget.")
    require(_seconds(plan["daily_total_max_seconds"]) and plan["daily_total_max_seconds"] > 0,
            "GROUP_TIME_PLAN", "The daily total maximum must be positive.")
    require(isinstance(plan["other_daily_seconds"], dict)
            and all(isinstance(k, str) and k.strip() and _seconds(v) for k, v in plan["other_daily_seconds"].items()),
            "GROUP_TIME_PLAN", "Name any non-course daily allocations, such as review.")
    require(sum(plan["course_daily_seconds"].values()) + sum(plan["other_daily_seconds"].values()) <= plan["daily_total_max_seconds"],
            "GROUP_TIME_PLAN", "Daily allocations cannot exceed the agreed total.")


def _configure_time(group, request, payload):
    fields(payload, "time_plan")
    plan = payload["time_plan"]
    _validate_time(group, plan)
    require(not group.get("time_plan") or group["time_plan"] == plan,
            "GROUP_TIME_PLAN_FROZEN", "Keep the agreed plan; a changed agreement needs its own explicit transition.")
    group.update(time_plan=deepcopy(plan), time_plan_agreement=_agreement(group, request, payload))
    return group


PARAMETERS = ("time_plan", "frequency_plan", "evaluation_thresholds", "closure_conditions", "requires_next_group_choice")


def _frequency(group):
    value = group.get("frequency_plan") or group.get("evaluation_thresholds", {})
    return {name: deepcopy(value[name]) for name in ("count_unit", "minimum_per_cycle") if name in value}


def _parameter_snapshot(group):
    return {name: deepcopy(group.get(name)) for name in PARAMETERS} | {"frequency_plan": _frequency(group)}


def _day(value, state=None):
    """An ISO date as given, or a timestamp's learning day in the learner's own zone and cutoff (DEV13c-5 #6)."""
    if isinstance(value, str) and len(value) == 10:
        try:
            return calendar_date.fromisoformat(value).isoformat()
        except ValueError as error:
            raise DomainError("GROUP_DATE", "Use an actual ISO date or timestamp.") from error
    return student_learning_day(state or {"objects": {}}, value)


def _frequency_for_cycle(group, number):
    value = deepcopy(group.get("plan_baseline", {}).get("frequency_plan", _frequency(group)))
    revision = 0
    for row in group.get("plan_revisions", []):
        if "frequency_plan" in row["changes"] and row["effective"]["frequency_cycle"] <= number:
            value = deepcopy(row["changes"]["frequency_plan"])
            revision = row["revision"]
    return value, revision


def _time_for_day(group, day):
    value = deepcopy(group.get("plan_baseline", {}).get("time_plan", group.get("time_plan")))
    revision = 0
    for row in group.get("plan_revisions", []):
        if "time_plan" in row["changes"] and row["effective"]["time_plan_week_start"] <= day:
            value = deepcopy(row["changes"]["time_plan"])
            revision = row["revision"]
    return value, revision


def plan_view(group, as_of, cycle_id=None, state=None):
    """Effective and pending agreements; reading never rewrites group history."""
    day = _day(as_of, state)
    cycles = group.get("cycle_ledger", {}).get("cycles", [])
    selected = next((row for row in cycles if row["id"] == cycle_id), None) if cycle_id else next(
        (row for row in cycles if row["start_learning_day"] <= day and (not row["end_learning_day"] or day <= row["end_learning_day"])), None)
    require(cycle_id is None or selected is not None, "GROUP_CYCLE", "The requested stable cycle does not exist.")
    number = selected["number"] if selected else 1 if cycles and day < cycles[0]["start_learning_day"] else len(cycles) + 1
    current = _parameter_snapshot(group)
    current["time_plan"], _ = _time_for_day(group, day)
    current["frequency_plan"], _ = _frequency_for_cycle(group, number)
    if selected:
        current["frequency_plan"] = deepcopy(selected["frequency_plan"])
    pending = []
    for row in group.get("plan_revisions", []):
        if "time_plan" in row["changes"] and row["effective"]["time_plan_week_start"] > day:
            pending.append({"revision": row["revision"], "parameter": "time_plan", "effective_from": row["effective"]["time_plan_week_start"], "value": deepcopy(row["changes"]["time_plan"])})
        if "frequency_plan" in row["changes"] and row["effective"]["frequency_cycle"] > number:
            pending.append({"revision": row["revision"], "parameter": "frequency_plan", "effective_from": row["effective"]["frequency_cycle_id"], "value": deepcopy(row["changes"]["frequency_plan"])})
    pending = list({(row["parameter"], row["effective_from"]): row for row in pending}.values())
    return {"current": current, "pending": pending,
            "anchors": {"cycle_id": selected["id"] if selected else None, "cycle_number": number,
                        "start_learning_day": selected["start_learning_day"] if selected else None,
                        "week_starts_on": (current["time_plan"] or {}).get("week_starts_on")},
            "revision": group.get("plan_revision", 0)}


def _span_course(span, activities):
    if span.get("activity_id"):
        return activities.get(span["activity_id"], {}).get("course_id")
    return span.get("course_id")


def _member_spans(state, group):
    activities = {i: a for i, a in _all(state, "activity") if a.get("course_id") in group["members"]}
    return activities, {i: span for i, span in effective_timespans(state).items()
                        if _span_course(span, activities) in group["members"]}


def _cycle_ledger(state, group_id, group, as_of):
    """Freeze closed intervals; late facts amend counts inside those intervals.

    Only assess/revise persist this small ledger. A plain read may project its
    next boundaries but cannot change any boundary already persisted.
    """
    ledger = deepcopy(group.get("cycle_ledger", {"schema": 1, "cycles": []}))
    calendar = group.get("calendar", {})
    anchor, length = calendar.get("cycle_anchor_learning_day"), calendar.get("cycle_length_learning_days")
    if not anchor or anchor == "TBD" or type(length) is not int or length <= 0:
        return ledger
    day = _day(as_of, state)
    ledger["recorded_through"] = max(day, ledger.get("recorded_through", day))
    _, spans = _member_spans(state, group)
    dates = sorted({row["learning_day"] for row in spans.values() if row.get("learning_day")
                    and anchor <= row["learning_day"] <= day and row.get("quality") in ("exact", "estimated")})
    cycles = ledger["cycles"]
    for row in cycles:
        if row["end_learning_day"]:
            row["learning_dates"] = sorted(set(row["learning_dates"]) | {d for d in dates if row["start_learning_day"] <= d <= row["end_learning_day"]})
    remaining_start = cycles[-1]["start_learning_day"] if cycles and not cycles[-1]["end_learning_day"] else (
        (calendar_date.fromisoformat(cycles[-1]["end_learning_day"]) + timedelta(days=1)).isoformat() if cycles else anchor)
    remaining = [d for d in dates if d >= remaining_start]
    while remaining:
        if cycles and not cycles[-1]["end_learning_day"]:
            row = cycles[-1]
        else:
            number = len(cycles) + 1
            frequency, revision = _frequency_for_cycle(group, number)
            row = {"id": f"{group_id}/cycle/{number}", "number": number, "start_learning_day": remaining_start,
                   "end_learning_day": None, "learning_dates": [], "frequency_plan": frequency, "frequency_revision": revision}
            cycles.append(row)
        # A date assigned before a correction keeps its cycle ownership. If an
        # open cycle loses a fact, do not let its previously assigned later date
        # move into another cycle when replacement facts arrive.
        if len(remaining) < length:
            row["learning_dates"] = sorted(set(row["learning_dates"]) | set(remaining))
            break
        boundary = max(remaining[length - 1], max(row["learning_dates"], default=remaining[length - 1]))
        row["end_learning_day"] = boundary
        row["learning_dates"] = sorted(set(row["learning_dates"]) | {d for d in remaining if d <= boundary})
        remaining_start = (calendar_date.fromisoformat(boundary) + timedelta(days=1)).isoformat()
        remaining = [d for d in remaining if d > boundary]
    return ledger


def _validate_frequency(group, frequency):
    require(isinstance(frequency, dict) and set(frequency) == {"count_unit", "minimum_per_cycle"}
            and frequency["count_unit"] in ("sessions", "learning_days"),
            "GROUP_FREQUENCY_PLAN", "Name the count unit and only members with agreed cycle minima.")
    minima = frequency["minimum_per_cycle"]
    require(isinstance(minima, dict) and bool(minima) and set(minima) <= set(group["members"])
            and all(type(v) is int and v >= 0 for v in minima.values()),
            "GROUP_FREQUENCY_PLAN", "Unknown member frequency is omitted, never filled with zero.")


def _validate_thresholds(group, limits):
    required = {"count_unit", "minimum_per_cycle", "minimum_frequency_attainment", "time_budget_seconds", "maximum_time_deviation", "maximum_start_failure_days", "minimum_major_adjustments"}
    require(isinstance(limits, dict) and set(limits) == required, "GROUP_THRESHOLDS", "Specify all four measurable closing criteria and the frequency unit.")
    _validate_frequency(group, {name: limits[name] for name in ("count_unit", "minimum_per_cycle")})
    require(set(limits["minimum_per_cycle"]) == set(group["members"]), "GROUP_THRESHOLDS", "Frequency minima must cover every member.")
    for name in ("minimum_frequency_attainment", "time_budget_seconds", "maximum_time_deviation"):
        require(_seconds(limits[name]), "GROUP_THRESHOLDS", "Threshold values must be finite nonnegative numbers.")
    require(limits["time_budget_seconds"] > 0 and limits["minimum_frequency_attainment"] <= 1, "GROUP_THRESHOLDS", "Use a positive time budget and an attainment ratio in [0,1].")
    require(all(type(limits[k]) is int and limits[k] >= 0 for k in ("maximum_start_failure_days", "minimum_major_adjustments")), "GROUP_THRESHOLDS", "Failure/adjustment limits are nonnegative integers.")


def _validate_closure(group, conditions, next_choice):
    require(isinstance(conditions, list) and bool(conditions), "GROUP_CLOSURE_PLAN", "Keep complete explicit closing criteria.")
    require(type(next_choice) is bool, "GROUP_CLOSURE_PLAN", "State whether the agreement requires a next-group choice.")
    identities = set()
    for condition in conditions:
        fields(condition, "id", "kind", "description")
        require(condition["id"] not in identities and condition["kind"] in CONDITION_KINDS, "GROUP_CLOSURE_PLAN", "Conditions need unique names and supported evidence types.")
        identities.add(condition["id"])
        if condition["kind"] in ("course_outcome", "artifact") or condition.get("course_id"):
            require(condition.get("course_id") in group["members"], "GROUP_CLOSURE_PLAN", "A course condition belongs to a declared member.")


def _revise_plan(state, request, group, payload):
    fields(payload, "changes", "reason", "as_of")
    require(group.get("status") in ("planned", "active"), "GROUP_STATE", "A closed group's agreement is historical.")
    changes = deepcopy(payload["changes"])
    require(isinstance(changes, dict) and bool(changes) and set(changes) <= set(PARAMETERS), "GROUP_PLAN_FIELDS", "Revise time, frequency, thresholds or closing conditions; use scope change for milestones.")
    effective = payload.get("effective", {})
    defaults = {"frequency": "next_cycle", "time_plan": "next_week", "closure": "next_assessment"}
    require(isinstance(effective, dict) and set(effective) <= set(defaults) and all(value == defaults[name] for name, value in effective.items()),
            "GROUP_EFFECTIVE_UNSUPPORTED", "This version supports the next unstarted cycle, next full week and next assessment; immediate or retrospective changes need a defined allocation policy.")
    decision = require_student_decision(request)
    day = _day(payload["as_of"], state)
    _, spans = _member_spans(state, group)
    last_observed = max([group.get("cycle_ledger", {}).get("recorded_through", day)]
                        + [row["learning_day"] for row in spans.values() if row.get("learning_day")]
                        + [_day(row["as_of"], state) for row in group.get("plan_revisions", [])])
    require(day >= last_observed, "GROUP_REVISION_RETROSPECTIVE", "Revise against the latest recorded learning and agreement date; past facts keep their original terms.")
    baseline = _parameter_snapshot(group)
    before = deepcopy(baseline)
    for previous in group.get("plan_revisions", []):
        before.update(deepcopy(previous["changes"]))
    if "time_plan" in changes:
        _validate_time(group, changes["time_plan"])
        original = before.get("time_plan")
        require(not original or original["week_starts_on"] == changes["time_plan"]["week_starts_on"], "GROUP_WEEK_ANCHOR", "Keep the existing week boundary so historical budgets retain their meaning.")
    if "evaluation_thresholds" in changes:
        _validate_thresholds(group, changes["evaluation_thresholds"])
        frequency = {name: deepcopy(changes["evaluation_thresholds"][name]) for name in ("count_unit", "minimum_per_cycle")}
        require("frequency_plan" not in changes or changes["frequency_plan"] == frequency, "GROUP_FREQUENCY_CONFLICT", "Frequency fields in thresholds and the separate plan must agree.")
        if frequency != _frequency_for_cycle(group, len(group.get("cycle_ledger", {}).get("cycles", [])) + 1)[0]:
            changes["frequency_plan"] = frequency
    if "frequency_plan" in changes:
        _validate_frequency(group, changes["frequency_plan"])
    if {"closure_conditions", "requires_next_group_choice"} & set(changes):
        _validate_closure(group, changes.get("closure_conditions", group.get("closure_conditions")), changes.get("requires_next_group_choice", group.get("requires_next_group_choice", False)))
    require(any(before.get(name) != value for name, value in changes.items()), "GROUP_PLAN_UNCHANGED", "No agreement parameter changed.")
    group.setdefault("plan_baseline", baseline)
    group["cycle_ledger"] = _cycle_ledger(state, payload["group_id"], group, payload["as_of"])
    cycles = group["cycle_ledger"]["cycles"]
    next_cycle = len(cycles) + 1
    if "frequency_plan" in changes:
        calendar = group.get("calendar", {})
        require(calendar.get("cycle_anchor_learning_day") not in (None, "TBD") and type(calendar.get("cycle_length_learning_days")) is int and calendar["cycle_length_learning_days"] > 0,
                "GROUP_CYCLE_UNRESOLVED", "Agree the cycle anchor and length before scheduling a frequency revision.")
    week_start = None
    if "time_plan" in changes:
        dt = calendar_date.fromisoformat(day)
        week_start = dt - timedelta(days=(dt.weekday() - changes["time_plan"]["week_starts_on"]) % 7)
        # A calendar week has already started even if no learning time was
        # recorded. The supported next_week decision must never take effect
        # earlier merely because this group has no timespans yet.
        week_start += timedelta(days=7)
        week_start = week_start.isoformat()
    revision = state["revision"] + 1
    row = {"revision": revision, "as_of": payload["as_of"], "reason": payload["reason"], "decision": decision,
           "before": before, "changes": changes,
           "effective": {"frequency_cycle": next_cycle, "frequency_cycle_id": f"{payload['group_id']}/cycle/{next_cycle}", "time_plan_week_start": week_start, "closure": "next_assessment"}}
    # Future time/frequency values live in their dated records. Raw current
    # fields are never overwritten with not-yet-effective promises.
    for name in ("evaluation_thresholds", "closure_conditions", "requires_next_group_choice"):
        if name in changes:
            group[name] = deepcopy(changes[name])
    if {"closure_conditions", "requires_next_group_choice"} & set(changes):
        group["closure_plan_sha256"] = digest({"conditions": group["closure_conditions"], "requires_next_group_choice": group.get("requires_next_group_choice", False)})
    group.setdefault("plan_revisions", []).append(row)
    group["plan_revision"] = revision
    row["after"] = plan_view(group, payload["as_of"], state=state)
    return [put("group", payload["group_id"], group)]


def _time_budget(group, activities, spans, as_of, session_gaps=None, conflicting=None):
    session_gaps = session_gaps or {}
    conflicting = conflicting or set()
    plan, plan_revision = _time_for_day(group, as_of)
    if not plan:
        return {"status": "not_configured", "reason": "Member capacity is not a time budget."}
    known, unknown = [], []
    for identity, span in spans.items():
        if span.get("learning_day") and span["learning_day"] > as_of:
            continue
        if identity in conflicting:
            continue
        if span.get("quality") not in ("exact", "estimated") or not span.get("learning_day"):
            unknown.append(identity)
        else:
            known.append((identity, span))
    days, weeks = {}, {}
    for identity, span in known:
        day = span["learning_day"]
        course = _span_course(span, activities)
        dt = calendar_date.fromisoformat(day)
        week = (dt - timedelta(days=(dt.weekday() - plan["week_starts_on"]) % 7)).isoformat()
        days.setdefault(day, {})[course] = days.get(day, {}).get(course, 0) + span["seconds"]
        weeks.setdefault(week, {})[course] = weeks.get(week, {}).get(course, 0) + span["seconds"]

    def missing_courses(period, weekly=False):
        missing = set()
        rows = [spans[identity] for identity in [*unknown, *conflicting]] + list(session_gaps.values())
        for row in rows:
            day = row.get("learning_day")
            if weekly and day:
                dt = calendar_date.fromisoformat(day)
                day = (dt - timedelta(days=(dt.weekday() - plan["week_starts_on"]) % 7)).isoformat()
            if day is None or day == period:
                missing.add(_span_course(row, activities))
        return missing

    def course_rows(actual, budget, missing):
        rows = []
        for cid, seconds in budget.items():
            known = cid in actual and cid not in missing
            row = {"course_id": cid, "actual_seconds": actual[cid] if known else None,
                   "budget_seconds": seconds,
                   "difference_seconds": actual[cid] - seconds if known else None}
            if not known:
                row["reported_seconds"] = actual.get(cid, 0)
            rows.append(row)
        return rows

    def week_row(week, actual):
        budget, revision = _time_for_day(group, week)
        return {"week_start": week, "courses": course_rows(actual, budget["course_weekly_seconds"], missing_courses(week, True)) if budget else [],
                "plan_revision": revision, "time_plan": budget}

    def day_row(day, actual):
        budget, revision = _time_for_day(group, day)
        missing = missing_courses(day)
        total = None if missing else sum(actual.values())
        return {"learning_day": day, "courses": course_rows(actual, budget["course_daily_seconds"], missing) if budget else [],
                "course_actual_seconds": total, "reported_course_seconds": sum(actual.values()),
                "total_max_seconds": budget["daily_total_max_seconds"] if budget else None,
                "other_allocations_seconds": deepcopy(budget["other_daily_seconds"]) if budget else None,
                "other_actual_seconds": None, "total_actual_seconds": total if budget and not budget["other_daily_seconds"] else None,
                "course_time_exceeds_total_max": total > budget["daily_total_max_seconds"] if total is not None and budget else None,
                "plan_revision": revision, "time_plan": budget}

    # An explicitly dated unknown session is visible even when it produced no
    # timespan. Undated gaps stay undated; no date is borrowed from a budget.
    for gap in [*session_gaps.values(), *(spans[identity] for identity in conflicting)]:
        day = gap.get("learning_day")
        if day:
            dt = calendar_date.fromisoformat(day)
            week = (dt - timedelta(days=(dt.weekday() - plan["week_starts_on"]) % 7)).isoformat()
            days.setdefault(day, {})
            weeks.setdefault(week, {})
    return {"status": "partial_unknown_time" if unknown or session_gaps or conflicting else "observed" if known else "unreported", "unit": "seconds", "plan_revision": plan_revision,
            "period": "calendar_week", "week_starts_on": plan["week_starts_on"],
            "unknown_span_ids": unknown, "source_span_ids": [identity for identity, _ in known],
            "conflicting_span_ids": sorted(conflicting),
            "unknown_session_ids": sorted(identity for identity, gap in session_gaps.items() if gap["quality"] == "unknown"),
            "unreported_session_ids": sorted(identity for identity, gap in session_gaps.items() if gap["quality"] == "unreported"),
            "reported_seconds": sum(span["seconds"] for _, span in known),
            "actual_seconds": None if unknown or session_gaps or conflicting or not known else sum(span["seconds"] for _, span in known),
            "weeks": [week_row(week, actual) for week, actual in sorted(weeks.items())],
            "days": [day_row(day, actual) for day, actual in sorted(days.items())],
            "interpretation": "Reported time and missing session reports are separate. Overlapping reports within one native responsibility are not added. Course allocations are not a cross-course personal total; use authorized work_time for that. Only explicitly known learning dates are located. Unknown time is not zero. Budgets neither establish available windows nor alter mastery or block saving."}


def _evidence_course(state, kind, item):
    if item.get("course_id"):
        return item["course_id"]
    if item.get("activity_id"):
        return get(state, "activity", item["activity_id"])["course_id"]
    return None


def _debts(state, group, condition):
    courses = [condition["course_id"]] if condition.get("course_id") else group["members"]
    return {kind + "/" + identity: item for kind in ("mistake", "exam", "exam_debt")
            for identity, item in _all(state, kind) if _evidence_course(state, kind, item) in courses}


def _condition_record(state, request, group, payload):
    fields(payload, "id", "condition_id", "verdict", "rationale", "evidence_refs")
    condition = next((c for c in group.get("closure_conditions", []) if c["id"] == payload["condition_id"]), None)
    require(condition is not None, "GROUP_CONDITION", "Name a condition in the frozen closing plan.")
    require(payload["verdict"] in ("met", "not_met", "unknown"), "GROUP_CONDITION_VERDICT", "A condition judgment must preserve uncertainty.")
    refs = payload["evidence_refs"]
    require(isinstance(refs, list) and (bool(refs) or condition["kind"] == "debt_disposition"),
            "GROUP_CONDITION_EVIDENCE", "Cite actual persisted evidence for this judgment.")
    allowed = {"course_outcome": {"completion", "checkpoint", "milestone", "praxis"},
               "artifact": {"source"}, "debt_disposition": {"mistake", "exam", "exam_debt"}, "group_review": {"group_review"}}[condition["kind"]]
    bound, data = [], []
    for ref in refs:
        fields(ref, "kind", "id")
        require(ref["kind"] in allowed, "GROUP_CONDITION_EVIDENCE", "Use domain evidence appropriate to this condition.")
        item = _read(state, request, ref["kind"], ref["id"])
        cid = condition.get("course_id")
        if ref["kind"] == "source":
            require(cid in item.get("course_ids", []), "GROUP_CONDITION_SCOPE", "Artifact evidence must belong to the named course.")
            require(bool(item.get("content")) or bool(item.get("blob_sha256")), "GROUP_CONDITION_EVIDENCE", "A title alone is not artifact evidence.")
        elif ref["kind"] == "group_review":
            require(item.get("group_id") == payload["group_id"], "GROUP_CONDITION_SCOPE", "Review belongs to a different group.")
        else:
            require(_evidence_course(state, ref["kind"], item) in ([cid] if cid else group["members"]),
                    "GROUP_CONDITION_SCOPE", "Evidence belongs to a different course.")
        if payload["verdict"] == "met" and condition["kind"] == "course_outcome":
            if ref["kind"] == "checkpoint":
                require(item.get("status") == "confirmed", "GROUP_CONDITION_EVIDENCE", "Queued or pending knowledge is not completion.")
            if ref["kind"] == "milestone":
                require(item.get("result") == "pass", "GROUP_CONDITION_EVIDENCE", "A failed or unavailable external check is not completion.")
        if payload["verdict"] == "met" and ref["kind"] == "group_review":
            judgment = item.get("judgment", {})
            require(isinstance(judgment, dict) and judgment.get("phase") == "final" and judgment.get("verdict") == "met",
                    "GROUP_FINAL_REVIEW", "The group review must explicitly be a final, satisfied assessment.")
        bound.append({"kind": ref["kind"], "id": ref["id"], "version": version(state, ref["kind"], ref["id"]), "data_sha256": digest(item)})
        data.append((ref, item))
    decision = deepcopy(request["actor"])
    if condition["kind"] == "debt_disposition" and payload["verdict"] == "met":
        require({ref["kind"] + "/" + ref["id"] for ref in bound} == set(_debts(state, group, condition)),
                "GROUP_DEBT_COVERAGE", "Disposition must cover all existing debts in the declared member scope.")
        dispositions = payload.get("dispositions", [])
        require(isinstance(dispositions, list) and len(dispositions) == len(bound), "GROUP_DEBT_DISPOSITION", "Record the disposition of each cited debt.")
        choices = {(x.get("kind"), x.get("id")): x for x in dispositions}
        require(set(choices) == {(ref["kind"], ref["id"]) for ref, _ in data}, "GROUP_DEBT_DISPOSITION", "Debt dispositions must cover the exact evidence set.")
        for ref, item in data:
            row = choices[(ref["kind"], ref["id"])]
            if row.get("choice") == "closed":
                require(item.get("status") == "closed"
                        or (ref["kind"] == "exam" and item.get("settlement") in ("settled", "monitoring_only"))
                        or (ref["kind"] == "exam_debt" and item.get("status") == "settled"),
                        "GROUP_DEBT_OPEN", "A closed disposition needs an actual closed or settled domain record.")
            else:
                require(row.get("choice") in ("carry_forward", "waived"), "GROUP_DEBT_DISPOSITION", "Keep an explicit carry-forward or waiver decision.")
                fields(row, "reason", "destination")
                decision = require_student_decision(request, ("waive", "carry", "defer", "豁免", "顺延", "保留"))
    record = {**deepcopy(payload), "evidence_refs": bound, "closure_plan_sha256": group["closure_plan_sha256"],
              "decision": decision, "semantic_judgment": "agent_attributed; program verifies referenced evidence and versions, not semantic truth or host identity"}
    if condition["kind"] == "debt_disposition":
        record["debt_scope_sha256"] = digest(_debts(state, group, condition))
    group.setdefault("condition_evidence_ids", {})[condition["id"]] = payload["id"]
    return [put("group", payload["group_id"], group), _new(state, "group_condition_evidence", payload["id"], record)]


def _closure_assessment(state, group_id, group, as_of, basis, time_budget):
    rows, records, evidence = [], {}, {}
    for condition in group["closure_conditions"]:
        record_id = group.get("condition_evidence_ids", {}).get(condition["id"])
        record = get(state, "group_condition_evidence", record_id) if record_id else None
        status = "unknown"
        reason = "condition_evidence_missing"
        if record:
            records[record_id] = record
            fresh = record.get("closure_plan_sha256") == group["closure_plan_sha256"]
            for ref in record["evidence_refs"]:
                item = get(state, ref["kind"], ref["id"], required=False)
                evidence[ref["kind"] + "/" + ref["id"]] = item
                fresh &= item is not None and version(state, ref["kind"], ref["id"]) == ref["version"] and digest(item) == ref["data_sha256"]
            if condition["kind"] == "debt_disposition":
                debts = _debts(state, group, condition)
                evidence.update(debts)
                fresh &= record.get("debt_scope_sha256") == digest(debts)
            status = record["verdict"] if fresh else "unknown"
            reason = "attributed_judgment_on_current_evidence" if fresh else "condition_evidence_changed"
        rows.append({"id": condition["id"], "kind": condition["kind"], "description": condition["description"],
                     "status": status, "reason": reason, "record_id": record_id})
    basis.update(condition_records=records, condition_evidence=evidence)
    return {"group_id": group_id, "as_of": as_of, "basis_sha256": digest(basis),
            "closure_plan_sha256": group["closure_plan_sha256"], "closure_conditions": rows,
            "status": "met" if all(row["status"] == "met" for row in rows) else "unknown" if any(row["status"] == "unknown" for row in rows) else "not_met",
            "unresolved": [row["id"] for row in rows if row["status"] == "unknown"],
            "time_budget": time_budget, "frequency": [], "stagnation": [], "threshold_results": {},
            "interpretation": "Explicit frozen closing criteria take precedence. Judgment is attributed; evidence identity and freshness are checked. Generic numeric thresholds are not substituted."}


def validate_close(state, request, group, report):
    """Hook for support.group.close; no second confirmation action is created."""
    if group.get("closure_conditions"):
        fields(request["payload"], "closure_plan_sha256")
        require(request["payload"]["closure_plan_sha256"] == group["closure_plan_sha256"],
                "GROUP_CLOSURE_CHANGED", "Close against the complete current closing plan.")
    if group.get("requires_next_group_choice"):
        fields(request["payload"], "next_group_choice")
        choice = request["payload"]["next_group_choice"]
        require(isinstance(choice, dict) and choice.get("kind") in ("group", "none", "later"),
                "GROUP_NEXT_CHOICE", "Preserve the actual next-group choice or an explicit choice of none.")
        if choice["kind"] == "group":
            require(choice.get("id") != request["payload"]["id"], "GROUP_NEXT_CHOICE", "The next group is a different group.")
            _read(state, request, "group", choice.get("id"))
        else:
            fields(choice, "reason")
    fresh = assessment(state, request["payload"]["id"], report["as_of"])
    require(report["group_id"] == request["payload"]["id"] and report["basis_sha256"] == fresh["basis_sha256"] and fresh["status"] == "met",
            "GROUP_THRESHOLD", "Closing needs the complete fresh assessment of this group's actual criteria.")
    return fresh


def _with_closing_observations(process, closing):
    if closing is None:
        return process
    # Closing criteria do not replace independent operating observations.
    closing.update(process_status=process["status"], process_unresolved=process["unresolved"])
    for name in ("frequency", "frequency_plan", "stagnation", "threshold_results", "learning_dates", "source_span_ids", "complete_cycles", "stagnation_scope", "parameter_snapshot", "cycle_ledger", "time_reporting"):
        if name in process:
            closing[name] = process[name]
    return closing


def _active_dates(course, dates):
    history = course.get("pause_history", [])
    if any(not row.get("learning_day") for row in history):
        return None
    if not history:
        return None if course.get("paused") or course.get("status") == "paused" else dates
    if [row["learning_day"] for row in history] != sorted(row["learning_day"] for row in history):
        return None
    active = []
    for day in dates:
        paused = False
        for row in history:
            if row["learning_day"] > day:
                break
            paused = row["transition"] == "pause"
        if not paused:
            active.append(day)
    return active


def assessment(state, group_id, as_of):
    return _assessment(state, group_id, get(state, "group", group_id), as_of)


def _assessment(state, group_id, group, as_of):
    date = _day(as_of, state)
    calendar, limits = group.get("calendar", {}), group.get("evaluation_thresholds", {})
    frequency = plan_view(group, as_of, state=state)["current"]["frequency_plan"]
    unresolved = []
    anchor = calendar.get("cycle_anchor_learning_day")
    length = calendar.get("cycle_length_learning_days")
    if not isinstance(anchor, str) or anchor == "TBD" or type(length) is not int or length <= 0:
        unresolved.append("cycle_anchor_or_length_not_agreed")
    if not limits and not group.get("closure_conditions"):
        unresolved.append("evaluation_thresholds_not_agreed")
    if not frequency:
        unresolved.append("frequency_minima_not_agreed")
    activities, spans = _member_spans(state, group)
    session_gaps = session_time_gaps(state, activities, as_of=date)
    conflicting = native_time_conflicts(state, {i: span for i, span in spans.items()
                                               if not span.get("learning_day") or span["learning_day"] <= date})
    known = {i: span for i, span in spans.items() if span.get("learning_day") and span["learning_day"] <= date and span.get("quality") in ("exact", "estimated")}
    if any(span.get("quality") == "unknown" for span in spans.values()):
        unresolved.append("unknown_time_spans_not_counted_as_zero")
    if session_gaps:
        unresolved.append("missing_session_time_not_counted_as_zero")
    if conflicting:
        unresolved.append("overlapping_time_reports_not_added")
    if anchor and anchor != "TBD":
        known = {i: span for i, span in known.items() if span["learning_day"] >= anchor}
    days = sorted({span["learning_day"] for span in known.values()})
    observations = {i: obs for i, obs in _all(state, "group_observation") if obs.get("group_id") == group_id and obs["learning_day"] <= date and (not anchor or anchor == "TBD" or obs["learning_day"] >= anchor)}
    courses = {course_id: get(state, "course", course_id) for course_id in group["members"]}
    entries = {i: entry for i, entry in _all(state, "group_keystone_entry") if entry.get("group_id") == group_id}
    basis = {"group": group, "courses": courses, "activities": activities, "timespans": spans, "session_time_gaps": session_gaps, "observations": observations, "milestone_entries": entries}
    # Completion records are progress evidence, not a substitute for frequency.
    all_progress = {i: obj for i, obj in _all(state, "group_progress") if obj.get("group_id") == group_id}
    progress = {i: obj for i, obj in all_progress.items() if obj["learning_day"] <= date}
    basis["progress"] = all_progress
    time_budget = _time_budget(group, activities, spans, date, session_gaps, conflicting)
    closing = _closure_assessment(state, group_id, group, as_of, basis, time_budget) if group.get("closure_conditions") else None
    ledger = _cycle_ledger(state, group_id, group, as_of)
    result = {"group_id": group_id, "as_of": as_of, "basis_sha256": digest(basis), "unresolved": unresolved,
              "learning_dates": days, "source_span_ids": sorted(known), "frequency": [], "stagnation": [], "threshold_results": {}, "status": "unknown", "time_budget": time_budget,
              "time_reporting": {"session_gaps": session_gaps, "conflicting_span_ids": sorted(conflicting),
                                 "interpretation": "Closed member sessions only. Unknown dates remain unlocated; no gap is inferred from a budget. Native overlaps are not added; course budgets are not a personal total."},
              "frequency_plan": {name: deepcopy(frequency[name]) for name in ("count_unit", "minimum_per_cycle") if name in frequency},
              "parameter_snapshot": {**plan_view(group, as_of, state=state), "calendar": deepcopy(calendar), "cycle_ledger": deepcopy(ledger)}, "cycle_ledger": ledger}
    if "cycle_anchor_or_length_not_agreed" in unresolved:
        return _with_closing_observations(result, closing)
    completed = [row for row in ledger["cycles"] if row["end_learning_day"] and row["end_learning_day"] <= date]
    complete_cycles = len(completed)
    counts = {}
    for cycle_record in completed:
        cycle = cycle_record["number"] - 1
        cycle_days = {day for day in days if cycle_record["start_learning_day"] <= day <= cycle_record["end_learning_day"]}
        frequency = cycle_record["frequency_plan"]
        counts[cycle + 1] = {}
        for course_id, minimum in frequency.get("minimum_per_cycle", {}).items():
            course = get(state, "course", course_id)
            active_dates = _active_dates(course, sorted(cycle_days))
            if active_dates is None:
                result["unresolved"].append(f"historical_pause_interval_not_established:{course_id}")
                result["frequency"].append({"cycle": cycle + 1, "course_id": course_id, "status": "pause_interval_unknown", "grade_effect": "none"})
                continue
            if len(active_dates) != len(cycle_days):
                status = "paused_excluded" if not active_dates else "partial_pause_cycle"
                if active_dates:
                    result["unresolved"].append(f"partial_pause_cycle_minimum_not_agreed:{course_id}:{cycle+1}")
                result["frequency"].append({"cycle": cycle + 1, "course_id": course_id, "status": status, "grade_effect": "none"})
                continue
            selected = [span for span in known.values() if span["learning_day"] in cycle_days and _span_course(span, activities) == course_id]
            if frequency["count_unit"] == "learning_days":
                actual = len({span["learning_day"] for span in selected})
            else:
                if any(not span.get("session_id") for span in selected):
                    result["unresolved"].append(f"session_identity_missing:{course_id}:{cycle+1}")
                actual = len({span["session_id"] for span in selected if span.get("session_id")})
            available = any(obs.get("kind") == "available_but_not_done" and obs.get("course_id") == course_id and obs["learning_day"] in cycle_days for obs in observations.values())
            status = "met" if actual >= minimum else "breach" if available else "needs_capacity_triage"
            counts[cycle + 1][course_id] = status
            result["frequency"].append({"cycle": cycle + 1, "cycle_id": cycle_record["id"], "frequency_revision": cycle_record["frequency_revision"], "count_unit": frequency["count_unit"], "course_id": course_id, "actual": actual, "minimum": minimum, "status": status,
                "grade_effect": "frequency_only" if status == "breach" else "none", "emergency_review": status == "breach" and counts.get(cycle, {}).get(course_id) == "breach"})
    measured = [row for row in result["frequency"] if row["status"] in ("met", "breach")]
    if any(row["status"] == "needs_capacity_triage" for row in result["frequency"]):
        result["unresolved"].append("frequency_shortfall_cause_not_attributed")
    attainment = sum(row["status"] == "met" for row in measured) / len(measured) if measured else None
    tests = {}
    if limits:
        total_seconds = sum(span["seconds"] for span in known.values())
        time_unknown = conflicting or session_gaps or any(span.get("quality") == "unknown" for span in spans.values())
        deviation = None if time_unknown else abs(total_seconds - limits["time_budget_seconds"]) / limits["time_budget_seconds"]
        failed_dates = {obs["learning_day"] for obs in observations.values() if obs["kind"] == "start_failure"}
        adjustments = [obs for obs in observations.values() if obs["kind"] == "major_adjustment"]
        values = {"frequency_attainment": attainment, "time_budget_deviation": deviation, "start_failure_days": len(failed_dates), "major_adjustments": len(adjustments)}
        tests = {"frequency_attainment": attainment is not None and attainment >= limits["minimum_frequency_attainment"],
                 "time_budget_deviation": None if deviation is None else deviation <= limits["maximum_time_deviation"],
                 "start_failure_days": len(failed_dates) <= limits["maximum_start_failure_days"],
                 "major_adjustments": len(adjustments) >= limits["minimum_major_adjustments"]}
        result["threshold_results"] = {name: {"actual": values[name], "met": met} for name, met in tests.items()}
    result["complete_cycles"] = complete_cycles
    if not complete_cycles:
        result["unresolved"].append("no_complete_learning_cycle")
    budget = calendar.get("keystone_dwell_budget_cycles") if group.get("container_mode", "progress") == "progress" else 2
    if type(budget) is not int or budget <= 0:
        result["stagnation_scope"] = {"status": "unknown", "reason": "keystone_dwell_budget_not_agreed"}
    elif complete_cycles >= budget:
        current = next((kid for kid in group.get("keystone_ids", []) if kid not in group.get("completed_keystone_ids", [])), None)
        course_id = _keystone_course(group, current) if current else None
        if current is None or course_id is None:
            result["stagnation_scope"] = {"status": "unknown", "reason": "current_milestone_or_member_not_mapped"}
        else:
            entry = entries.get(group_id + "/" + current)
            first = group.get("keystone_ids", [None])[0] == current
            entered = entry["learning_day"] if entry else anchor if first else None
            eligible = [day for day in days if entered and entered <= day]
            if entered is None:
                result["stagnation_scope"] = {"status": "unknown", "reason": "current_milestone_entry_date_unknown", "keystone_id": current}
                eligible = []
            recent = set(eligible[-budget*length:])
            course = get(state, "course", course_id)
            active_dates = _active_dates(course, eligible)
            if active_dates is None:
                result["stagnation_scope"] = {"status": "unknown", "reason": "historical_pause_interval_not_established", "course_id": course_id}
                eligible = []
            else:
                eligible = active_dates
            recent = set(eligible[-budget*length:])
            if len(eligible) >= budget*length and not course.get("paused") and course.get("status") != "paused" and not any(x.get("course_id") == course_id and x.get("keystone_id") == current and x["learning_day"] in recent for x in progress.values()):
                result["stagnation"].append({"course_id": course_id, "keystone_id": current, "budget_cycles": budget, "status": "triage_needed", "grade_effect": "none", "choices": ["stuck", "no_time", "no_statement"]})
    result["status"] = "unknown" if result["unresolved"] else ("met" if all(tests.values()) else "not_met") if tests else "observed"
    return _with_closing_observations(result, closing)


NAVIGATION_LIMIT = 12


def rhythm_navigation(state, *, as_of, course_id=None, group_id=None):
    """Summarize current group rhythm without touching the assessment ledger."""
    day = _day(as_of, state)
    active = sorted((i, group) for i, group in _all(state, "group") if group.get("status") == "active")
    selected = [(i, group) for i, group in active
                if (group_id is None or i == group_id) and (course_id is None or course_id in group["members"])]
    overlaps = {}
    visible_courses = {member for _, group in selected for member in group["members"] if course_id is None or member == course_id}
    for identity, group in active:
        for member in sorted(visible_courses.intersection(group["members"])):
            overlaps.setdefault(member, []).append(identity)
    overlapping = [{"course_id": member, "group_ids": identities[:NAVIGATION_LIMIT]}
                   for member, identities in sorted(overlaps.items()) if len(identities) > 1]
    truncated = (len(selected) > NAVIGATION_LIMIT or len(overlapping) > NAVIGATION_LIMIT
                 or any(len(identities) > NAVIGATION_LIMIT for identities in overlaps.values()))
    rows = []
    for identity, group in selected[:NAVIGATION_LIMIT]:
        report = assessment(state, identity, day)
        gaps = [{k: item[k] for k in ("course_id", "cycle_id", "count_unit", "minimum", "actual", "status")}
                for item in report["frequency"]
                if item["cycle"] == report["complete_cycles"] and item["status"] in ("breach", "needs_capacity_triage")
                and (course_id is None or item["course_id"] == course_id)]
        stagnation = [{k: item[k] for k in ("course_id", "keystone_id", "budget_cycles", "status")}
                      for item in report["stagnation"] if course_id is None or item["course_id"] == course_id]
        current = next((k for k in group.get("keystone_ids", []) if k not in group.get("completed_keystone_ids", [])), None)
        current_owner = _keystone_course(group, current) if current else None
        next_entries = []
        for member in group["members"]:
            if course_id is not None and member != course_id:
                continue
            course = get(state, "course", member)
            entry = {"course_id": member}
            if course.get("status") == "planned":
                entry["action"] = "course.activate"
            elif course.get("status") == "paused" or course.get("paused"):
                entry["action"] = "course.resume"
            elif course.get("status") == "ongoing":
                if member == current_owner and get(state, "group_keystone_entry", identity + "/" + current, False) is None:
                    entry.update(action="group.keystone.enter", keystone_id=current)
                else:
                    entry["action"] = "resume"
            else:
                continue
            next_entries.append(entry)
        truncated |= len(gaps) > NAVIGATION_LIMIT or len(next_entries) > NAVIGATION_LIMIT
        rows.append({"group_id": identity, "frequency_gaps": gaps[:NAVIGATION_LIMIT], "stagnation": stagnation,
                     "next_entries": next_entries[:NAVIGATION_LIMIT]})
    return {"as_of": as_of, "course_id": course_id, "group_id": group_id,
            "groups": rows, "overlapping_groups": overlapping[:NAVIGATION_LIMIT], "truncated": truncated}


def plan(state, request):
    action, p = request["action"], request["payload"]
    fields(p, "group_id")
    group = _read(state, request, "group", p["group_id"])
    if action == "group.plan.revise":
        return _revise_plan(state, request, group, p)
    if action in {"group.time_plan.configure", "group.frequency.configure", "group.closure.configure", "group.thresholds.configure"}:
        require(group.get("status") != "closed", "GROUP_STATE", "A closed group's agreement is historical.")
        require(not group.get("plan_revisions"), "GROUP_PLAN_USE_REVISE", "Use the revision action to retain effective times and existing history.")
    if action == "group.time_plan.configure":
        group = _configure_time(group, request, p)
        return [put("group", p["group_id"], group)]
    if action == "group.frequency.configure":
        fields(p, "frequency_plan")
        frequency = p["frequency_plan"]
        _validate_frequency(group, frequency)
        require(not group.get("frequency_plan") or group["frequency_plan"] == frequency,
                "GROUP_FREQUENCY_FROZEN", "Keep the agreed frequency plan rather than lowering it after results.")
        group.update(frequency_plan=deepcopy(frequency), frequency_agreement=_agreement(group, request, p))
        return [put("group", p["group_id"], group)]
    if action == "group.closure.configure":
        fields(p, "conditions", "requires_next_group_choice")
        _validate_closure(group, p["conditions"], p["requires_next_group_choice"])
        plan_hash = digest({"conditions": p["conditions"], "requires_next_group_choice": p["requires_next_group_choice"]})
        require(not group.get("closure_conditions") or group.get("closure_plan_sha256") == plan_hash,
                "GROUP_CLOSURE_FROZEN", "Do not replace frozen criteria after observing results.")
        group.update(closure_conditions=deepcopy(p["conditions"]), requires_next_group_choice=p["requires_next_group_choice"],
                     closure_plan_sha256=plan_hash, closure_agreement=_agreement(group, request, p))
        return [put("group", p["group_id"], group)]
    if action == "group.condition.record":
        return _condition_record(state, request, group, p)
    if action == "group.keystone.enter":
        fields(p, "keystone_id", "happened_at", "evidence")
        current = next((kid for kid in group.get("keystone_ids", []) if kid not in group.get("completed_keystone_ids", [])), None)
        require(p["keystone_id"] == current, "GROUP_PROGRESS_SCOPE", "Enter the actual next unfinished milestone.")
        expected_course = _keystone_course(group, current)
        entry = deepcopy(p)
        if rules6():
            require(expected_course is not None and bool(p.get("activity_id") or p.get("course_id") or p.get("anchor")),
                    "GROUP_PROGRESS_SCOPE", "Milestone entry needs an agreed owner and an activity, course or anchor.")
            if "course_id" in p:
                require(p["course_id"] == expected_course, "GROUP_PROGRESS_SCOPE", "Milestone entry belongs to its agreed member.")
            if "anchor" in p:
                anchor = scope_anchor(p["anchor"])
                if anchor["anchor_kind"] == "course":
                    require(anchor["anchor_id"] == expected_course, "GROUP_PROGRESS_SCOPE", "The course anchor must match the agreed member.")
            entry["course_id"] = expected_course
            entry.pop("start_waiver", None)
            waiver = validate_start(state, request, course_id=expected_course, milestone_id=current)
            if waiver:
                entry["start_waiver"] = waiver
        else:
            fields(p, "activity_id")
        if p.get("activity_id"):
            activity = _read(state, request, "activity", p["activity_id"])
            require(activity["course_id"] == expected_course and activity["status"] == "ongoing",
                    "GROUP_PROGRESS_SCOPE", "Milestone entry needs its active member activity.")
        else:
            course = _read(state, request, "course", expected_course)
            require(course["status"] == "ongoing", "GROUP_PROGRESS_SCOPE", "Milestone entry needs its ongoing member course.")
        require(bool(p["evidence"]), "GROUP_PROGRESS_SCOPE", "Milestone entry needs an actual observation.")
        entry.update(learning_day=student_learning_day(state, p["happened_at"]), actor=deepcopy(request["actor"]))
        return [_new(state, "group_keystone_entry", p["group_id"] + "/" + current, entry)]
    if action == "group.thresholds.configure":
        require_student(request)
        fields(p, "thresholds", "reason")
        limits = p["thresholds"]
        _validate_thresholds(group, limits)
        require(group.get("status") == "planned" or not group.get("evaluation_thresholds"), "GROUP_THRESHOLDS_FROZEN", "Thresholds cannot be lowered after an active group has been evaluated against them.")
        group.update(evaluation_thresholds=deepcopy(limits), threshold_decision=deepcopy(request["actor"]))
        return [put("group", p["group_id"], group)]
    if action == "group.observation.record":
        fields(p, "id", "course_id", "kind", "happened_at", "evidence")
        require(p["course_id"] in group["members"] and p["kind"] in ("available_but_not_done", "start_failure", "major_adjustment", "progress"), "GROUP_OBSERVATION", "Observation must describe a member and named outcome.")
        require(bool(p["evidence"]), "EVIDENCE_REQUIRED", "Preserve actual observation evidence.")
        require_student(request)
        data = {**deepcopy(p), "learning_day": student_learning_day(state, p["happened_at"]), "decision": deepcopy(request["actor"])}
        if p["kind"] == "progress":
            fields(p, "keystone_id")
            require(p["keystone_id"] in group.get("keystone_ids", []), "GROUP_PROGRESS_SCOPE", "Progress names an actual group milestone.")
            if p.get("completion_id"):
                completion = _read(state, request, "completion", p["completion_id"])
                require(completion["course_id"] == p["course_id"], "GROUP_EVIDENCE", "Progress needs actual member completion evidence.")
                evidence_kind = {"comprehension": "checkpoint", "external_milestone": "milestone", "action_feedback": "praxis"}.get(completion.get("judgment_kind"))
                require(evidence_kind is not None, "GROUP_EVIDENCE", "Unknown completion evidence kind.")
                refs = [(evidence_kind, identity) for identity in completion["evidence_ids"]]
            else:
                fields(p, "checkpoint_id")
                refs = [("checkpoint", p["checkpoint_id"])]
            matched = False
            bindings = group.get("keystone_bindings", {}).get(p["keystone_id"], [])
            for evidence_kind, identity in refs:
                item = _read(state, request, evidence_kind, identity)
                if evidence_kind == "checkpoint":
                    require(item["status"] == "confirmed", "GROUP_EVIDENCE", "Progress checkpoints must be actually confirmed.")
                    activity = _read(state, request, "activity", item["activity_id"])
                    require(activity["course_id"] == p["course_id"], "GROUP_EVIDENCE", "Checkpoint belongs to a different member.")
                matched |= identity == p["keystone_id"] or item.get("position") == p["keystone_id"] or item.get("keystone_id") == p["keystone_id"] or {"kind": evidence_kind, "id": identity} in bindings
            require(matched, "GROUP_PROGRESS_SCOPE", "An unrelated completion cannot hide the current milestone's stagnation.")
            return [_new(state, "group_progress", p["id"], data)]
        return [_new(state, "group_observation", p["id"], data)]
    if action == "group.assess":
        fields(p, "id", "as_of")
        ledger = _cycle_ledger(state, p["group_id"], group, p["as_of"])
        rows = []
        if ledger != group.get("cycle_ledger") and group.get("status") != "closed":
            group["cycle_ledger"] = ledger
            rows.append(put("group", p["group_id"], group))
        # Only the local group changes. Keep the original snapshot's named reads.
        result = _assessment(state, p["group_id"], group, p["as_of"])
        return rows + [_new(state, "group_assessment", p["id"], result)]
    if action == "group.triage":
        fields(p, "id", "assessment_id", "course_id", "choice")
        decision = require_student(request)
        report = _read(state, request, "group_assessment", p["assessment_id"])
        fresh = assessment(state, p["group_id"], report["as_of"])
        require(report["basis_sha256"] == fresh["basis_sha256"], "STALE_TRIAGE", "The evidence changed after this stagnation assessment.")
        require(not any(x.get("group_id") == p["group_id"] and x.get("course_id") == p["course_id"] and x.get("basis_sha256") == report["basis_sha256"] for _, x in _all(state, "group_triage")), "TRIAGE_ALREADY_RECORDED", "This evidence window already has an attributed triage answer.")
        require(report["group_id"] == p["group_id"] and any(x["course_id"] == p["course_id"] for x in fresh["stagnation"]), "TRIAGE_SCOPE", "This course must have the current actual stagnation observation.")
        require(p["choice"] in ("stuck", "no_time", "no_statement"), "TRIAGE_CHOICE", "Triage preserves the student's actual answer.")
        result = [_new(state, "group_triage", p["id"], {**deepcopy(p), "basis_sha256": report["basis_sha256"], "decision": decision, "grade_effect": "none"})]
        if p["choice"] == "no_time":
            fields(p, "resume_condition")
            course = _read(state, request, "course", p["course_id"])
            require(course["status"] == "ongoing", "COURSE_STATE", "Pause an ongoing course while retaining its cursor.")
            course.update(paused=True, resume_condition=p["resume_condition"])
            course.setdefault("pause_history", []).append({"transition": "pause", "learning_day": student_learning_day(state, p.get("happened_at", report["as_of"])), "decision": decision})
            result.append(put("course", p["course_id"], course))
        return result
    if action == "group.scope.change":
        fields(p, "keystone_ids", "reason", "trigger", "destination")
        decision = require_student(request)
        require(group["status"] == "active" and p["trigger"] in ("review", "triage", "group_transition"), "GROUP_SCOPE_GATE", "An active scope change needs its explicit review/triage/transition decision.")
        old, new = group.get("keystone_ids", []), p["keystone_ids"]
        require(isinstance(new, list) and len(set(new)) == len(new), "KEYSTONE_IDS", "Milestone identities are unique.")
        removed, added = sorted(set(old)-set(new)), sorted(set(new)-set(old))
        require(bool(removed or added), "NO_SCOPE_CHANGE", "Scope did not change.")
        require(not (set(removed) & set(group.get("completed_keystone_ids", []))), "COMPLETED_SCOPE", "Completed milestone facts cannot be removed from the group.")
        group.setdefault("keystone_scope_ledger", []).append({"removed": removed, "added": added, "reason": p["reason"], "trigger": p["trigger"], "destination": p["destination"], "decision": decision})
        group["keystone_total_frozen"] = group.get("keystone_total_frozen", len(old)) + len(added)
        group["keystone_ids"] = deepcopy(new)
        if rules6() and group.get("start_prerequisites"):
            group = configure_start_prerequisites(state, request, group, {})
        return [put("group", p["group_id"], group)]
    raise DomainError("UNKNOWN_ACTION", action)


DOMAIN_DECLARATION = {
    "order": 4,
    "kinds": ENTITY_KINDS,
    "checks": {
        "groups": ENTITY_KINDS,
    },
}
