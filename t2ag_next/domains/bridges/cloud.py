"""T2AG-CLOUD-1 events and component handoffs, preserved as untrusted inputs.

Cloud text is never executed. Local progress application and verified sync
receipts are separate: an interrupted sync can resume without double-counting.
"""
from copy import deepcopy
from datetime import datetime
import re

from t2ag_next.core.model import DomainError, fields, get, key, put, require, require_student, require_student_decision, version
from t2ag_next.domains.common import _read, _new, student_learning_day
from t2ag_next.core.digests import digest

PROTOCOL = "T2AG-CLOUD-1"
CLOSE = "T2AG_SESSION_CLOSE"
PROGRESS = "T2AG_PROGRESS_RECEIPT"
DIRECTIVE = "T2AG_CLOUD_CHANGE_DIRECTIVE"
HANDOFF = "T2AG_CLOUD_HANDOFF"
TARGET_BASIS = "target-v1"
ENTITY_KINDS = {"cloud_baseline", "cloud_event", "cloud_candidate", "cloud_sync_receipt", "cloud_sync_attempt", "cloud_directive", "cloud_handoff"}
REQUIRED = {
    CLOSE: "protocol_version session_id closed_at t2ag_version base_state_id course current_activity current_activity_id resume_path lesson_context duration_minutes source_evidence covered completed confirmation_state pending_checkpoint mastery_evidence open_questions mistakes_to_retest student_state_note exact_stop next_first_action files_to_update privacy_scope sync_status".split(),
    PROGRESS: "protocol_version receipt_id produced_at base_state_id course current_activity current_activity_id resume_path lesson_context receipt_kind completion_node_id checkpoint_id exact_stop confirmation_state sync_status".split(),
    DIRECTIVE: "protocol_version directive_id created_at local_t2ag_version target_cloud affected_components local_changed_files expected_cloud_changes acceptance_criteria attachments_to_send migration_notes privacy_impact reply_required sent_at send_evidence status".split(),
    HANDOFF: "protocol_version handoff_id directive_id produced_at cloud_project cloud_base_state_id changes_applied generated_files deviations verification open_questions proposed_local_changes privacy_impact status".split(),
}
ACTIONS = {"cloud.compatibility.configure", "cloud.baseline.create", "cloud.event.import", "cloud.event.apply", "cloud.directive.create", "cloud.directive.transition", "cloud.handoff.import", "cloud.handoff.decide"}
DOMAIN_DECLARATION = {"order": 7, "kinds": ENTITY_KINDS, "checks": {"cloud": ENTITY_KINDS}}




def _when(value):
    try:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, TypeError, AttributeError):
        raise DomainError("CLOUD_TIME", "Use an actual ISO timestamp with timezone.")
    require(timestamp.tzinfo is not None, "CLOUD_TIME", "Timestamp must include timezone.")
    return value


def parse_block(raw):
    require(isinstance(raw, str), "CLOUD_BLOCK", "Keep the original complete text block.")
    lines = raw.splitlines()
    starts = [(i, line.strip()) for i, line in enumerate(lines) if line.strip() in REQUIRED]
    require(len(starts) == 1, "CLOUD_BLOCK", "Import exactly one explicitly delimited protocol block.")
    start, kind = starts[0]
    ends = [i for i, line in enumerate(lines) if line.strip() == "END_" + kind]
    require(len(ends) == 1 and ends[0] > start, "CLOUD_BLOCK", "Block needs one matching end marker.")
    data, current = {}, None
    for line in lines[start+1:ends[0]]:
        match = re.fullmatch(r"- ([a-z][a-z0-9_]*):\s*(.*)", line)
        if match:
            current, value = match.groups()
            require(current not in data, "CLOUD_DUPLICATE_FIELD", "Duplicate fields are ambiguous.")
            data[current] = value
        elif line.strip():
            require(current is not None and line.startswith("  "), "CLOUD_FIELD", "Multiline field continuation must be indented.")
            data[current] += "\n" + line[2:]
    require(set(REQUIRED[kind]) <= set(data) and all(data[k].strip() for k in REQUIRED[kind]), "CLOUD_FIELDS", "Required values may be UNKNOWN or NONE but cannot be omitted.")
    require(data["protocol_version"] == PROTOCOL, "CLOUD_PROTOCOL", "Unsupported protocol.")
    if kind in (CLOSE, PROGRESS):
        require(data["sync_status"] == "pending", "CLOUD_AUTHORITY", "Cloud cannot claim a local sync.")
        require(data["current_activity"] in ("lesson", "exercise"), "CLOUD_ACTIVITY", "Keep the explicit activity type and identity; old lesson-only events need manual migration.")
        require(data["confirmation_state"] in ("pending", "confirmed", "not_applicable"), "CLOUD_CONFIRMATION", "Unknown confirmation state.")
        _when(data["closed_at" if kind == CLOSE else "produced_at"])
        if kind == CLOSE:
            require(data["privacy_scope"] == "uploaded_project_only", "CLOUD_PRIVACY", "Event is confined to the existing personal project.")
            require(data["duration_minutes"] == "UNKNOWN" or re.fullmatch(r"[0-9]+", data["duration_minutes"]), "CLOUD_DURATION", "Duration is nonnegative whole minutes or UNKNOWN.")
        else:
            require(data["receipt_kind"] in ("completion_node", "manual_save"), "CLOUD_RECEIPT", "Unknown progress receipt kind.")
    elif kind == DIRECTIVE:
        _when(data["created_at"])
        require(data["status"] == "ready_to_send" and data["sent_at"] == "NONE" and data["send_evidence"] == "NONE", "CLOUD_SEND_EVIDENCE", "Freeze a ready directive; transport transitions require later evidence.")
        require(data["reply_required"] == HANDOFF, "CLOUD_REPLY", "A formal directive requests the separate component handoff.")
    else:
        _when(data["produced_at"])
        require(data["status"] == "proposed_for_local_review", "CLOUD_AUTHORITY", "The cloud proposal status remains immutable.")
    return {"kind": kind, "fields": data, "raw": raw, "sha256": digest(raw)}


def route_basis(state, course_id):
    """The original foreground basis, retained only for old baseline evidence."""
    course = get(state, "course", course_id)
    aid = course.get("current_activity_id")
    require(bool(aid), "CLOUD_ROUTE", "A baseline requires the actual foreground activity.")
    activity = get(state, "activity", aid)
    require(activity["course_id"] == course_id, "CLOUD_ROUTE_STORED_INVALID", "Foreground activity belongs to another course.")
    return {"course": deepcopy(course), "activity": deepcopy(activity), "cursor": get(state, "cursor", aid, False)}


def target_basis(state, course_id, activity_id):
    """A typed target snapshot; switching the foreground is not target progress.

    Entity versions remain separate concurrency evidence. Including the course
    version in this digest would invalidate a target merely when its foreground
    pointer changes, even though the relevant course facts remain identical.
    """
    course = get(state, "course", course_id)
    activity = get(state, "activity", activity_id)
    require(activity.get("course_id") == course_id, "CLOUD_ROUTE", "The event target must belong to its named course.")
    course.pop("current_activity_id", None)
    course.pop("current_activity", None)
    return {"basis_type": TARGET_BASIS, "course_id": course_id, "activity_id": activity_id,
            "course": course, "activity": activity, "cursor": get(state, "cursor", activity_id, False)}


def target_versions(state, course_id, activity_id):
    return {key(kind, identity): version(state, kind, identity)
            for kind, identity in (("course", course_id), ("activity", activity_id), ("cursor", activity_id))}


def baseline_basis(state, baseline):
    if baseline.get("basis_type") == TARGET_BASIS:
        return target_basis(state, baseline["course"], baseline["current_activity_id"])
    require("basis_type" not in baseline, "CLOUD_BASIS_TYPE", "Unknown cloud baseline scope.")
    return route_basis(state, baseline["course"])


def _event_target(state, data):
    get(state, "course", data["course"])
    requested = data["current_activity_id"]
    exact = get(state, "activity", requested, False)
    if "/" in requested:
        require(exact is not None and exact.get("course_id") == data["course"] and exact.get("activity_type") == data["current_activity"],
                "CLOUD_ROUTE", "The explicit activity belongs to a different course or type.")
        return requested
    matches = [e["id"] for e in state["objects"].values()
               if e["kind"] == "activity" and e["data"].get("course_id") == data["course"]
               and e["data"].get("activity_type") == data["current_activity"] and e["id"].split("/")[-1] == requested]
    require("/" not in requested and len(matches) == 1, "CLOUD_ROUTE", "A short activity ID must identify exactly one activity in this course and type.")
    return matches[0]


def effect_semantics(event, mode):
    """Expose the complete mode effects, including reported-time statistics."""
    is_close = event["block"]["kind"] == CLOSE
    records_time = mode != "retain_only" and is_close
    minutes = event["block"]["fields"].get("duration_minutes")
    return {"mode": mode, "target": {"course_id": event["course_id"], "activity_id": event["activity_id"]},
            "cursor": "preserve_local_gate_and_add_pending_cloud_anchor" if mode == "progress" else "unchanged",
            "reported_time": ({"quality": "unknown" if minutes == "UNKNOWN" else "estimated",
                               "seconds": None if minutes == "UNKNOWN" else int(minutes) * 60} if records_time else None),
            "candidate_evidence": "unreviewed_reported_claims" if records_time else "none",
            "statistics": "reported_time_enters_time_totals_and_applicable_group_frequency" if records_time else "unchanged",
            "completion": "none", "mastery": "none", "foreground": "unchanged", "next_block_permission": "none"}


def _config(state, request, personal=True):
    config = _read(state, request, "bridge", "current")
    require(config.get("independent_exchange_enabled") is True, "CLOUD_COMPATIBILITY_DISABLED", "Shared-instance remote access needs no cloud sync. Enable independent exchange explicitly only for a separate classroom.")
    require(not config["paused"], "BRIDGE_PAUSED", "Paused means no projection, event, or component sync.")
    require(not personal or config["instance_kind"] == "personal_instance", "SKELETON_PRIVATE_IMPORT", "Personal events cannot enter a generic skeleton.")
    return config


def plan(state, request):
    action, p = request["action"], request["payload"]
    if action == "cloud.compatibility.configure":
        config = _read(state, request, "bridge", "current")
        decision = require_student(request)
        require(type(p.get("enabled")) is bool, "CLOUD_MODE", "Choose independent exchange explicitly; device type never enables it.")
        config.update(independent_exchange_enabled=p["enabled"], independent_exchange_decision=decision)
        return [put("bridge", "current", config)]
    config = _config(state, request, action.startswith("cloud.event") or action == "cloud.baseline.create")
    if action == "cloud.baseline.create":
        fields(p, "id", "course_id", "created_at")
        _when(p["created_at"])
        aid = p.get("activity_id") or get(state, "course", p["course_id"]).get("current_activity_id")
        require(bool(aid), "CLOUD_ROUTE", "Select an actual target activity for the baseline.")
        basis = target_basis(state, p["course_id"], aid)
        data = {"protocol_version": PROTOCOL, "base_state_id": p["id"], "cloud_project_mode": config["instance_kind"], "instance_id": config["instance_id"],
            "course": p["course_id"], "current_activity_id": aid, "current_activity": basis["activity"]["activity_type"],
            "exact_stop": (basis["cursor"] or {}).get("position", "UNKNOWN"), "next_first_action": (basis["cursor"] or {}).get("next_action", "UNKNOWN"),
            "created_at": p["created_at"], "basis_type": TARGET_BASIS, "basis_sha256": digest(basis),
            "target_versions": target_versions(state, p["course_id"], aid),
            "source_revision": state["revision"], "permission": "none", "authority": "read_only_context"}
        return [_new(state, "cloud_baseline", p["id"], data)]
    if action in ("cloud.event.import", "cloud.handoff.import", "cloud.directive.create"):
        fields(p, "raw", "source_identity")
        require(p["source_identity"] in config["trusted_sources"] or (action == "cloud.directive.create" and p["source_identity"] == config["instance_id"]), "CLOUD_IDENTITY", "Source identity must be explicitly configured.")
        block = parse_block(p["raw"])
        data, kind = block["fields"], block["kind"]
        expected = {"cloud.event.import": {CLOSE, PROGRESS}, "cloud.handoff.import": {HANDOFF}, "cloud.directive.create": {DIRECTIVE}}[action]
        require(kind in expected, "CLOUD_CHANNEL", "Teaching events and component proposals use separate channels.")
        identity_field = {CLOSE: "session_id", PROGRESS: "receipt_id", HANDOFF: "handoff_id", DIRECTIVE: "directive_id"}[kind]
        identity = data[identity_field]
        require(identity not in ("UNKNOWN", "NONE") and bool(re.fullmatch(r"[A-Za-z0-9_.:+-]+", identity)), "CLOUD_ID", "An event needs its stable identity.")
        entity = {CLOSE: "cloud_event", PROGRESS: "cloud_event", HANDOFF: "cloud_handoff", DIRECTIVE: "cloud_directive"}[kind]
        previous = get(state, entity, identity, False)
        if previous:
            require(previous["block"]["sha256"] == block["sha256"] and previous["source_identity"] == p["source_identity"], "CLOUD_ID_REUSED", "An existing identity cannot carry altered input.")
            return []
        result = {"block": block, "source_identity": p["source_identity"], "status": "candidate", "imported_revision": state["revision"]}
        if entity == "cloud_event":
            aid = _event_target(state, data)
            basis = target_basis(state, data["course"], aid)
            baseline = get(state, "cloud_baseline", data["base_state_id"], False)
            reasons = []
            if not baseline:
                reasons.append("baseline_missing")
            elif (baseline["course"] != data["course"] or baseline.get("current_activity_id") != aid
                  or baseline.get("current_activity") != data["current_activity"]):
                reasons.append("baseline_target_mismatch")
            elif baseline.get("basis_type") != TARGET_BASIS:
                reasons.append("legacy_foreground_basis_requires_reconciliation")
            elif baseline["basis_sha256"] != digest(basis):
                reasons.append("target_changed_since_baseline")
            result.update(status="conflict" if reasons else "candidate", course_id=data["course"], activity_id=aid,
                          import_basis_type=TARGET_BASIS, import_basis_sha256=digest(basis),
                          import_target_versions=target_versions(state, data["course"], aid),
                          conflict={"reasons": reasons, "baseline_id": data["base_state_id"],
                                    "baseline_basis_type": (baseline or {}).get("basis_type", "legacy-foreground"),
                                    "baseline_basis_sha256": (baseline or {}).get("basis_sha256"),
                                    "import_target_basis_sha256": digest(basis)})
        elif entity == "cloud_directive":
            require_student(request)
            result["status"] = "ready_to_send"
        return [_new(state, entity, identity, result)]
    if action == "cloud.event.apply":
        fields(p, "id", "event_sha256", "mode")
        require(p["mode"] in ("progress", "evidence_only", "retain_only"), "CLOUD_APPLY_MODE", "Choose progress, reported evidence with statistics, or pure retention.")
        decision = require_student_decision(request)
        event = _read(state, request, "cloud_event", p["id"])
        require(event["block"]["sha256"] == p["event_sha256"], "CLOUD_EVENT_CHANGED", "Apply exactly the preserved event.")
        if event["status"] in ("applied", "synced"):
            require(event["application"]["mode"] == p["mode"], "CLOUD_APPLY_CHANGED", "Existing application cannot be silently changed.")
            return []
        if p["mode"] == "retain_only":
            if event["status"] == "retained":
                return []
            event.update(status="retained", retention_decision={"decision": decision, "request_id": request["request_id"],
                          "event_sha256": p["event_sha256"], "effect_semantics": effect_semantics(event, p["mode"])})
            return [put("cloud_event", p["id"], event)]
        fields(p, "local_basis_type", "local_basis_sha256")
        require(p["local_basis_type"] == TARGET_BASIS, "CLOUD_BASIS_TYPE", "Read a fresh typed target basis; a legacy foreground digest is not target evidence.")
        data, kind = event["block"]["fields"], event["block"]["kind"]
        basis = target_basis(state, event["course_id"], event["activity_id"])
        require(digest(basis) == p["local_basis_sha256"], "CLOUD_LOCAL_CHANGED", "Local progress changed after the reconciliation was presented.")
        if (event.get("conflict", {}).get("reasons") or event["status"] == "conflict"
                or event.get("import_basis_type") != TARGET_BASIS or digest(basis) != event["import_basis_sha256"]):
            fields(p, "reconciliation")
            require(isinstance(p["reconciliation"], str) and bool(p["reconciliation"].strip()), "CLOUD_CONFLICT", "Preserve the student's explicit resolution; latest is not automatically authoritative.")
        effects = []
        when = data["closed_at" if kind == CLOSE else "produced_at"]
        if p["mode"] == "progress":
            require(basis["course"].get("status") == "ongoing" and not basis["course"].get("paused") and not basis["course"].get("retired")
                    and basis["activity"]["status"] == "ongoing" and not basis["activity"].get("retired"), "CLOUD_LOCAL_GATE", "A cloud event cannot reopen, resume or close an activity.")
            require(not any(e["kind"] == "session" and e["data"].get("activity_id") == event["activity_id"] and e["data"].get("status") == "active" for e in state["objects"].values()), "CLOUD_LOCAL_SESSION", "Finish the actual local session before replacing its foreground cursor.")
            cursor = deepcopy(basis["cursor"] or {"block_id": None, "position": "start", "waiting_for": "authorization",
                                                  "pending_body": None, "next_action": "select_block", "evidence_refs": []})
            require(not cursor.get("cloud_anchor") or cursor["cloud_anchor"].get("status") != "pending_mapping",
                    "CLOUD_ANCHOR_PENDING", "Resolve the earlier cloud position before adopting another progress position; pure retention remains available.")
            cursor.update(cloud_event_id=p["id"], requires_current_session_revalidation=True, historical_permissions_active=False,
                          cloud_anchor={"event_id": p["id"], "event_sha256": p["event_sha256"],
                                        "target": {"course_id": event["course_id"], "activity_id": event["activity_id"]},
                                        "exact_stop": data["exact_stop"], "next_first_action": data.get("next_first_action", "revalidate_sources_and_resume"),
                                        "status": "pending_mapping", "requires_current_session_revalidation": True,
                                        "original_gate": cursor.get("waiting_for"), "application_request_id": request["request_id"]})
            effects.append(put("cursor", event["activity_id"], cursor))
        if kind == CLOSE:
            minutes = data["duration_minutes"]
            span = {"activity_id": event["activity_id"], "quality": "unknown" if minutes == "UNKNOWN" else "estimated", "source": "cloud_reported_duration", "cloud_event_id": p["id"]}
            if minutes != "UNKNOWN":
                span.update(seconds=int(minutes)*60, ended_at=when, learning_day=student_learning_day(state, when), date_basis="reported_session_close")
            effects.append(_new(state, "timespan", "cloud/"+p["id"], span))
            for label in ("covered", "completed", "mastery_evidence", "open_questions", "mistakes_to_retest", "student_state_note"):
                if data[label] not in ("NONE", "UNKNOWN"):
                    effects.append(_new(state, "cloud_candidate", p["id"]+"/"+label, {"course_id": event["course_id"], "activity_id": event["activity_id"], "event_id": p["id"], "kind": label, "body": data[label], "status": "unreviewed", "authority": "reported_evidence_not_local_mastery_or_confirmation"}))
        event.update(status="applied", application={"mode": p["mode"], "decision": decision, "reconciliation": p.get("reconciliation"),
                     "local_basis_type": TARGET_BASIS, "local_basis_sha256": p["local_basis_sha256"],
                     "target_versions": target_versions(state, event["course_id"], event["activity_id"]),
                     "target": {"course_id": event["course_id"], "activity_id": event["activity_id"]},
                     "effect_semantics": effect_semantics(event, p["mode"]), "completion_effect": "none", "request_id": request["request_id"]})
        effects.append(put("cloud_event", p["id"], event))
        return effects
    if action == "cloud.directive.transition":
        fields(p, "id", "directive_sha256", "status", "evidence")
        directive = _read(state, request, "cloud_directive", p["id"])
        require(directive["block"]["sha256"] == p["directive_sha256"], "CLOUD_DIRECTIVE_CHANGED", "The formal directive body is immutable.")
        transitions = {"ready_to_send": {"sent", "applied_unacknowledged"}, "sent": {"acknowledged", "applied_unacknowledged"}, "acknowledged": {"closed"}, "applied_unacknowledged": {"acknowledged"}}
        require(p["status"] in transitions.get(directive["status"], set()), "CLOUD_DIRECTIVE_STATE",
                "Use a transition allowed by the directive's current state.")
        require(bool(p["evidence"]), "CLOUD_DIRECTIVE_EVIDENCE_REQUIRED",
                "A status transition needs its actual transport or applied evidence.")
        if p["status"] == "applied_unacknowledged": require_student(request)
        if p["status"] == "closed":
            fields(p, "handoff_id")
            handoff = _read(state, request, "cloud_handoff", p["handoff_id"])
            require(handoff["block"]["fields"]["directive_id"] == p["id"] and handoff.get("local_decision", {}).get("status") in ("accepted", "partially_accepted", "rejected"), "CLOUD_HANDOFF_REQUIRED", "Close only after the actual returned handoff was locally decided.")
        directive.setdefault("transitions", []).append({**deepcopy(p), "actor": deepcopy(request["actor"])})
        directive["status"] = p["status"]
        return [put("cloud_directive", p["id"], directive)]
    if action == "cloud.handoff.decide":
        fields(p, "id", "handoff_sha256", "status", "accepted", "rejected", "rationale")
        decision = require_student(request)
        handoff = _read(state, request, "cloud_handoff", p["id"])
        require(not handoff.get("local_decision"), "CLOUD_HANDOFF_DECIDED", "Look up the existing decision on this handoff.")
        require(handoff["block"]["sha256"] == p["handoff_sha256"], "CLOUD_HANDOFF_CHANGED",
                "Use the immutable original proposal.")
        require(p["status"] in ("accepted", "partially_accepted", "rejected"), "CLOUD_HANDOFF_DECISION", "Choose an explicit local outcome.")
        require(isinstance(p["accepted"], list) and isinstance(p["rejected"], list), "CLOUD_HANDOFF_SCOPE", "List accepted and unaccepted parts separately.")
        require((p["status"] == "rejected" and not p["accepted"] and bool(p["rejected"])) or (p["status"] == "accepted" and bool(p["accepted"]) and not p["rejected"]) or (p["status"] == "partially_accepted" and bool(p["accepted"]) and bool(p["rejected"])), "CLOUD_HANDOFF_SCOPE", "The scope must agree with the decision.")
        handoff["local_decision"] = {**deepcopy(p), "actor": decision, "implementation_status": "not_applied_by_this_decision"}
        return [put("cloud_handoff", p["id"], handoff)]
    raise DomainError("UNKNOWN_ACTION", action)


def _application_evidence(event_id, event, applied):
    """Use the original committed transaction, never a later no-op request."""
    require(applied is not None and applied.get("request_id") == event["application"]["request_id"],
            "CLOUD_APPLICATION_EVIDENCE", "The original application transaction must be available.")
    saved = next((e["data"] for e in applied.get("effects", []) if e["kind"] == "cloud_event" and e["id"] == event_id), None)
    require(saved is not None and saved.get("status") == "applied" and saved.get("application") == event["application"]
            and saved["block"]["sha256"] == event["block"]["sha256"]
            and saved["course_id"] == event["course_id"] and saved["activity_id"] == event["activity_id"],
            "CLOUD_APPLICATION_EVIDENCE", "Application evidence must bind this event, target and exact saved application.")


def validate_close_span(state, event_id, event, *, strict=False):
    span = get(state, "timespan", "cloud/" + event_id, False)
    require(span and span.get("cloud_event_id") == event_id and span.get("activity_id") == event["activity_id"],
            "CLOUD_DURATION_STORED_INVALID", "Reported time belongs to the same target event.")
    if not strict:
        return
    original = event["block"]["fields"]
    require(span.get("source") == "cloud_reported_duration", "CLOUD_DURATION_STORED_INVALID",
            "The CLOSE duration requires its original reported-time basis.")
    if original["duration_minutes"] == "UNKNOWN":
        require(span.get("quality") == "unknown" and not {"seconds", "ended_at", "learning_day", "date_basis"} & span.keys(),
                "CLOUD_DURATION_STORED_INVALID", "Unknown reported duration cannot become a measured zero.")
    else:
        try:
            day = datetime.fromisoformat(span.get("learning_day", "")).date().isoformat()
        except (ValueError, TypeError):
            day = None
        require(span.get("quality") == "estimated" and span.get("seconds") == int(original["duration_minutes"]) * 60
                and span.get("ended_at") == original["closed_at"] and span.get("date_basis") == "reported_session_close"
                and day is not None and day == span.get("learning_day"),
                "CLOUD_DURATION_STORED_INVALID", "The retained CLOSE time does not match the original duration and time basis.")


def _validate_v3_receipt(receipt, application, lookup):
    validation = receipt.get("validation")
    require(isinstance(validation, dict) and validation.get("schema") == "t2ag.cloud-validation.v1"
            and validation.get("ok") is True and type(receipt.get("validated_revision")) is int
            and validation.get("revision") == receipt["validated_revision"]
            and validation.get("validator_sha256") == receipt.get("validator_sha256"),
            "CLOUD_RECEIPT_STORED_INVALID", "Synced requires successful verification bound to the retained basis.")
    checks = validation.get("invariants")
    names = {"chain_integrity", "projection_rebuildable", "references_resolvable"}
    require(isinstance(checks, dict) and set(checks) == names
            and all(isinstance(row, dict) and row.get("ok") is True for row in checks.values())
            and isinstance(validation.get("event_references"), dict) and validation["event_references"].get("ok") is True
            and all(isinstance(validation.get(name), str) and re.fullmatch(r"[0-9a-f]{64}", validation[name])
                    for name in ("head_sha256", "state_sha256", "validator_sha256")),
            "CLOUD_RECEIPT_STORED_INVALID", "The saved sync proof must include its successful invariant and event checks.")
    token = digest({"event_id": receipt.get("event_id"), "application_request_id": application["request_id"],
                    "state_sha256": validation["state_sha256"], "head_sha256": validation["head_sha256"],
                    "validator_sha256": validation["validator_sha256"]})
    require(receipt.get("request_id") == "cloud-sync/" + token
            and receipt.get("attempt_id") == receipt["event_id"] + "/" + token
            and receipt.get("prepare_revision") == receipt["validated_revision"] + 1
            and receipt.get("status") == "synced" and receipt.get("protocol_version") == PROTOCOL
            and receipt.get("permission") == "none",
            "CLOUD_RECEIPT_STORED_INVALID", "Receipt must retain the original verification and preparation identities.")
    if lookup:
        prepared = lookup("cloud-sync-prepare/" + token)
        saved = next((effect["data"] for effect in (prepared or {}).get("effects", [])
                      if effect.get("kind") == "cloud_sync_attempt" and effect.get("id") == receipt["attempt_id"]), None)
        require(saved and saved.get("validation") == validation and saved.get("event_id") == receipt["event_id"]
                and saved.get("application_request_id") == application["request_id"]
                and saved.get("finalize_request", {}).get("request_id") == receipt["request_id"]
                and receipt["prepare_revision"] in {prepared["revision"], prepared.get("legacy", {}).get("sequence")},
                "CLOUD_RECEIPT_STORED_INVALID", "The saved verification must match its actual preparation transaction.")


def validate_event(state, event_id, lookup=None):
    """Validate durable cloud history without asserting current teaching state.

    A doctor may pass Journal.lookup to verify the original transaction. Later
    teaching may legitimately change the cursor; it never rewrites this proof.
    """
    event = get(state, "cloud_event", event_id)
    try:
        _validate_event(state, event_id, event, lookup)
    except (KeyError, TypeError, ValueError) as error:
        raise DomainError("CLOUD_EVENT_STORED_INVALID", "The stored event or receipt has an invalid shape.") from error


def _validate_event(state, event_id, event, lookup):
    try:
        parsed = parse_block(event["block"]["raw"])
    except DomainError as error:
        raise DomainError("CLOUD_EVENT_STORED_INVALID", "The immutable stored event does not parse.") from error
    require(parsed == event["block"], "CLOUD_EVENT_STORED_INVALID", "Keep the immutable complete cloud event.")
    activity = get(state, "activity", event["activity_id"], False)
    require(activity and activity["course_id"] == event["course_id"]
            and activity["activity_type"] == event["block"]["fields"]["current_activity"],
            "CLOUD_ROUTE_STORED_INVALID", "Cloud history must retain its actual course/activity/type.")
    if event["status"] == "retained":
        require(bool(event.get("retention_decision")) and not event.get("application"),
                "CLOUD_RETENTION_STORED_INVALID", "Pure retention is a completed decision without application effects.")
    if event["status"] not in ("applied", "synced"):
        return
    application = event["application"]
    require(application["mode"] in ("progress", "evidence_only"), "CLOUD_APPLICATION_STORED_INVALID",
            "Pure retention cannot be a learning application.")
    target = {"course_id": event["course_id"], "activity_id": event["activity_id"]}
    if "target" in application:
        require(application["target"] == target, "CLOUD_ROUTE_STORED_INVALID", "The original application target differs.")
    applied = lookup(application["request_id"]) if lookup else None
    if lookup:
        _application_evidence(event_id, event, applied)
    if event["block"]["kind"] == CLOSE:
        validate_close_span(state, event_id, event)
    if event["status"] == "synced":
        receipt = get(state, "cloud_sync_receipt", event_id, False)
        require(receipt and receipt.get("event_sha256") == event["block"]["sha256"],
                "CLOUD_RECEIPT_STORED_INVALID", "Synced requires a receipt for the original event.")
        # Old receipts remain historical evidence under their original schema.
        schema = receipt.get("receipt_schema")
        if schema == "cloud-sync-v3":
            require(receipt.get("event_id") == event_id, "CLOUD_RECEIPT_STORED_INVALID", "Receipt names a different event.")
            _validate_v3_receipt(receipt, application, lookup)
            if event["block"]["kind"] == CLOSE:
                validate_close_span(state, event_id, event, strict=True)
        else:
            require(schema in (None, "cloud-sync-v1", "cloud-sync-v2") and isinstance(receipt.get("doctor"), dict)
                    and receipt["doctor"].get("ok") is True, "CLOUD_RECEIPT_STORED_INVALID",
                    "The original sync receipt must retain successful verification in its own format.")
        if schema in ("cloud-sync-v2", "cloud-sync-v3"):
            require(receipt.get("target") == target and receipt.get("application_request_id") == application["request_id"],
                    "CLOUD_RECEIPT_STORED_INVALID", "Receipt must bind the original application and target.")
            if applied:
                require((receipt["application_revision"] == applied["revision"]
                         and receipt["application_effects_sha256"] == digest(applied["effects"])
                         and receipt["written_objects"] == [key(e["kind"], e["id"]) for e in applied["effects"]])
                        or (receipt["application_revision"] == applied.get("legacy", {}).get("sequence")
                            and receipt["application_effects_sha256"] == applied.get("legacy", {}).get("effects_sha256")
                            and receipt["written_objects"] == applied.get("legacy", {}).get("written_objects")),
                        "CLOUD_RECEIPT_STORED_INVALID", "Receipt effects must come from the original Journal transaction.")
