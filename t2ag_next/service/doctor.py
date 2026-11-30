"""Affected or full diagnostics over the existing journal contract."""
import hashlib

from t2ag_next import PACKAGE_ROOT, action_registry
from t2ag_next.core.digests import digest
from t2ag_next.core.model import DomainError, get, require
from t2ag_next.domains.bridges import cloud, exchange, reading_bridge
from t2ag_next.domains.course import learning
from t2ag_next.domains.governance import reconciliation
from t2ag_next.domains.governance import rules as governance
from t2ag_next.runtime_registry import runtime_paths
from .context_teach import teaching_readiness
from .doctor_registry import get_doctor_semantics, list_doctor_semantics
from .registry import CHECK_INPUTS, CHECK_READS, KNOWN_KINDS
from .state_queries import _entities


def _check_scope(checks, full):
    if full or not all(name in CHECK_READS for name in checks):
        return {"mode": "full_state", "reason": "full request or a check with dynamic/unbounded dependencies"}
    reads={}
    for name in checks:
        for kind, projection in CHECK_READS[name].items():
            reads[kind] = "entity" if reads.get(kind)=="entity" else projection
    return {"mode": "object_kinds", "reads": dict(sorted(reads.items())), "membership": "all_objects_in_each_kind"}


def check_state_basis(state, scope):
    if scope["mode"] == "full_state":
        return digest(state)
    rows={}
    for name, entity in state["objects"].items():
        projection=scope["reads"].get(entity["kind"])
        if projection == "entity": rows[name]=entity
    return digest(rows)


def _selected_checks(changed_kinds, full):
    if not full:
        require(isinstance(changed_kinds, (list, set, tuple)) and bool(changed_kinds), "CHECK_SCOPE", "Name the changed object kinds or request full validation.")
        require(set(changed_kinds) <= KNOWN_KINDS, "UNKNOWN_CHANGED_KIND", "Affected-check selection contains an unknown object kind.")
    selected = list(CHECK_INPUTS) if full else [n for n, inputs in CHECK_INPUTS.items() if inputs & set(changed_kinds or [])]
    require(bool(selected), "NO_DOMAIN_CHECKS", "No domain check is registered for these kinds; journal validation alone is not domain validation.")
    return selected


def _validator_fingerprint():
    paths = runtime_paths(PACKAGE_ROOT)
    root = PACKAGE_ROOT.parent
    for name in ("clauses.json", "error_dispositions.json"):
        resource = PACKAGE_ROOT / "resources" / name
        if resource.is_file():
            paths.add(resource.relative_to(root).as_posix())
    return digest({name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in paths})


def check_plan(state, changed_kinds=None, full=False):
    selected = _selected_checks(changed_kinds, full)
    body = {"checks": selected, "revision": state["revision"], "changed_kinds": sorted(changed_kinds or []), "full": full}
    body["validator_sha256"] = _validator_fingerprint()
    body.update(schema="t2ag.check-plan.v2", dependency_scope=_check_scope(selected, full))
    body["state_sha256"] = check_state_basis(state, body["dependency_scope"])
    body["plan_sha256"] = digest(body)
    return body


def validate_check_plan(state, expected):
    # Only check plan v2; the v1 full-state plans (no schema) are no longer accepted (REL-030 §4.2).
    require(expected.get("schema") == "t2ag.check-plan.v2", "CHECK_PLAN_SCHEMA", "Unknown check plan schema; build a current plan.")
    unsigned = {k: v for k, v in expected.items() if k != "plan_sha256"}
    require(expected.get("plan_sha256") == digest(unsigned), "STALE_CHECK_PLAN", "The check plan changed.")
    rebuilt = check_plan(state, expected.get("changed_kinds"), expected.get("full", False))
    # Planned revision is provenance for scoped plans, not a mutable dependency.
    rebuilt["revision"] = expected.get("revision")
    rebuilt["plan_sha256"] = digest({k:v for k,v in rebuilt.items() if k!="plan_sha256"})
    require(expected.get("state_sha256")==rebuilt["state_sha256"] and expected.get("validator_sha256")==rebuilt["validator_sha256"],
            "STALE_CHECK_PLAN", "A declared state dependency or validator changed after planning.")
    require(expected == rebuilt, "INCOMPLETE_CHECK_PLAN", "The plan must contain the complete selected checks and their actual dependency scope.")


_DOMAIN_LINKS = {
    "study_note": {"activity_id": "activity", "course_id": "course"},
    "method_use": {"activity_id": "activity", "course_id": "course", "reading_id": "reading"},
    "method_feedback": {"method_use_id": "method_use", "activity_id": "activity", "course_id": "course", "reading_id": "reading"},
    "continuity_map": {"activity_id": "activity", "from_lessonmap_id": "lessonmap", "to_lessonmap_id": "lessonmap", "preparation_id": "preparation"},
    "external_revision": {"reference_id": "external"},
    "exam_selection": {"bank_id": "exam_bank", "group_id": "group"},
    "variant": {"mistake_id": "mistake", "activity_id": "activity"},
    "retest_plan": {"course_id": "course", "session_ids": "session"},
    "aged_review": {"activity_id": "activity", "variant_ids": "variant", "mistake_ids": "mistake", "window_id": "aged_window"},
    "aged_window": {"course_id": "course", "completed_segment_ids": "learning_segment", "eligible_mistake_ids": "mistake", "related_segment_id": "learning_segment"},
    "aged_calendar": {"course_id": "course", "last_sheet_segment_ids": "learning_segment"},
    "learning_structure": {"course_id": "course"},
    "learning_segment": {"course_id": "course", "checkpoint_ids": "checkpoint"},
    "exam_reinforcement": {"course_id": "course", "activity_ids": "activity"},
    "reading_note": {"reading_id": "reading"},
    "learning_plan": {"conditions_id": "planning_conditions"},
    "teacher_overlay": {"course_id": "course"},
    "vocabulary": {"engagement_id": "engagement"},
    "illustration": {"source_id": "source"},
    "knowledge_note": {"course_id": "course"},
}

_REFERENCE_CHECKS = (
    "routes", "references", "groups", "learning_history", "domain_references",
    "exchange", "cloud", "lifecycles",
)
_NON_REFERENCE_FINDINGS = {
    "activity.capacity", "group.multiple_active", "lifecycle.unknown",
    "course.uncertain", "cursor.uncertain", "domain.history_unreconciled",
}
_SNAPSHOT_LINKS = {
    "session": {"activity_id": "activity", "course_id": "course", "scope_id": "scope",
                "preparation_id": "preparation", "scan_id": "scan"},
    "scan": {"session_id": "session", "scope_id": "scope"},
    "scope": {"activity_id": "activity", "source_id": "source", "page_ids": "page", "current_page_id": "page"},
    "lessonmap": {"activity_id": "activity", "scope_id": "scope", "page_ids": "page", "block_ids": "block"},
    "preparation": {"activity_id": "activity", "scope_id": "scope", "lessonmap_id": "lessonmap"},
    "source": {"course_ids": "course"},
    "page": {"source_id": "source"},
    "page_head": {"source_id": "source", "page_id": "page"},
    "block": {"activity_id": "activity", "criterion_id": "criterion"},
    "ticket": {"session_id": "session", "activity_id": "activity", "block_id": "block"},
    "timespan": {"activity_id": "activity", "cloud_event_id": "cloud_event"},
    "cloud_baseline": {"course_id": "course", "activity_id": "activity"},
    "cloud_candidate": {"course_id": "course", "activity_id": "activity", "event_id": "cloud_event"},
}


def _link_findings(state, inventory):
    for kind, fields in inventory.items():
        for identity, data in _entities(state, kind).items():
            if (data.get("history_only") or data.get("migration_requires_reconciliation")
                    or (data.get("legacy") and data.get("uncertainties"))):
                continue
            for field, target_kind in fields.items():
                value = data.get(field)
                if value is None:
                    continue
                references = value if isinstance(value, list) else [value]
                for reference in references:
                    if not isinstance(reference, str) or not reference.strip() or get(state, target_kind, reference, False) is None:
                        yield {"code": "domain.broken_reference", "status": "FAIL",
                               "message": f"{field} does not resolve to an actual {target_kind}.",
                               "object": f"{kind}/{identity}"}


def stored_reference_findings(state, *, lookup=None):
    """Run the stored integrity checks that belong to cloud's reference invariant."""
    checked = [row for row in _collect_findings(state, _REFERENCE_CHECKS, lookup=lookup)
               if row["code"] not in _NON_REFERENCE_FINDINGS]
    checked.extend(_link_findings(state, _SNAPSHOT_LINKS))
    return tuple(checked)


def maintenance_advisories(state):
    """Read actionable advisory findings without running Doctor or changing state."""
    rows = [row for row in governance.issue_findings(state) if row["code"] == "issue.extraction_due"]
    for kind in ("course", "cursor"):
        for identity, data in _entities(state, kind).items():
            if data.get("uncertainties"):
                rows.append({"code": f"{kind}.uncertain", "status": "REVIEW", "object": f"{kind}/{identity}",
                             "message": "Clarify the preserved uncertainty before using the affected record."})
    for kind in _DOMAIN_LINKS:
        for identity, data in _entities(state, kind).items():
            if data.get("history_only") or data.get("migration_requires_reconciliation"):
                rows.append({"code": "domain.history_unreconciled", "status": "REVIEW", "object": f"{kind}/{identity}",
                             "message": "Review the preserved evidence before using it as an active domain record."})
    rows.extend({"code": "exam.bank_inventory", "status": "WARN", "object": f"exam_bank/{warning['bank_id']}",
                 "message": f"{warning['assessment_papers']} unexamined papers remain; threshold {warning['threshold']}."}
                for warning in learning.exam_inventory_warnings(state, as_of="9999-12-31T00:00:00Z"))
    return sorted(rows, key=lambda row: (row["code"], row["object"]))


def _collect_findings(state, checks, *, lookup=None, projection_changed=None, advisory=False):
    findings = []
    def finding(code, status, message, obj=None):
        findings.append({"code": code, "status": status, "message": message, "object": obj})
    route_consumers={"routes","references","groups","teaching","cloud"}
    courses = _entities(state, "course") if set(checks) & route_consumers else {}
    activities = _entities(state, "activity") if set(checks) & route_consumers else {}
    for check in checks:
        if check == "issues":
            findings.extend(row for row in governance.issue_findings(state)
                            if advisory or row["code"] in {"issue.failed_soft_remedy", "issue.machine_landing_due"})
        elif check == "routes":
            for cid, c in courses.items():
                aid = c.get("current_activity_id")
                if aid and (aid not in activities or activities[aid].get("course_id") != cid):
                    finding("route.invalid", "FAIL", "Current activity does not belong to its course.", cid)
                if advisory and c.get("uncertainties"):
                    finding("course.uncertain", "REVIEW", "Imported course needs explicit reconciliation.", cid)
            for aid, cur in _entities(state, "cursor").items():
                if aid not in activities:
                    finding("cursor.orphan", "FAIL", "Cursor has no activity.", aid)
                if advisory and cur.get("uncertainties"):
                    finding("cursor.uncertain", "REVIEW", "Pending historical ambiguity must not be guessed.", aid)
        elif check == "references":
            for aid, a in activities.items():
                if a.get("course_id") not in courses:
                    finding("activity.orphan", "FAIL", "Activity references missing course.", aid)
            for cid, c in courses.items():
                for sid in c.get("source_ids", []):
                    if get(state, "source", sid, False) is None:
                        finding("source.missing", "FAIL", "Course source missing.", cid)
                if c.get("teacher_id") and get(state, "teacher", c["teacher_id"], False) is None:
                    finding("teacher.missing", "FAIL", "Course teacher missing.", cid)
            for alias_id, a in _entities(state, "alias").items():
                target_kind, target_id = a.get("kind"), a.get("target_id")
                if (not isinstance(target_kind, str) or not target_kind or "/" in target_kind
                        or not isinstance(target_id, str) or not target_id.strip()
                        or get(state, target_kind, target_id, False) is None):
                    finding("alias.broken", "FAIL", "Alias target is missing.", alias_id)
        elif check == "groups":
            groups = _entities(state, "group")
            if action_registry.CURRENT < 6 and sum(g.get("status") == "active" for g in groups.values()) > 1:
                finding("group.multiple_active", "FAIL", "At most one group can be active.")
            for gid, g in groups.items():
                if any(c not in courses for c in g.get("members", [])):
                    finding("group.missing_member", "FAIL", "A group member is missing.", gid)
            for cid in courses:
                for kind, maximum in (("lesson", 3), ("exercise", 2)):
                    count = sum(a.get("course_id") == cid and a.get("activity_type") == kind and a.get("status") in ("ongoing", "pending_close") for a in activities.values())
                    if count > maximum: finding("activity.capacity", "FAIL", f"Active {kind} capacity exceeded.", cid)
        elif check == "teaching":
            for sid, session in _entities(state, "session").items():
                activity = activities.get(session.get("activity_id"), {})
                course = courses.get(activity.get("course_id"), {})
                if session.get("status") == "active" and session.get("readiness") == "ready" and activity.get("learning_mode",course.get("learning_mode")) == "textbook":
                    ready = teaching_readiness(state, sid, session.get("activity_id"))
                    for reason in ready["errors"]:
                        finding("teaching.invalid_ready_claim", "FAIL", reason, sid)
        elif check == "learning_history":
            attempts = _entities(state, "attempt")
            criteria = _entities(state, "criterion")
            for rid, review in _entities(state, "review").items():
                if review.get("history_only") or review.get("migration_state") == "history_only":
                    continue
                attempt = attempts.get(review.get("attempt_id"))
                criterion = criteria.get(review.get("criterion_id"))
                if not attempt or not criterion:
                    finding("review.broken_evidence", "FAIL", "Review requires its actual attempt and frozen criterion.", rid)
            for eid, exam in _entities(state, "exam").items():
                if exam.get("history_only"):
                    continue
                if exam.get("status") in ("submitted", "graded", "settled") and exam.get("attempt_id") not in attempts:
                    finding("exam.missing_submission", "FAIL", "Exam judgment has no actual submission.", eid)
        elif check == "exam_inventory" and advisory:
            # DEV13c-2 T5-d: every recorded learning date counts, so the result depends on state only, not on the clock.
            for warning in learning.exam_inventory_warnings(state, as_of="9999-12-31T00:00:00Z"):
                finding("exam.bank_inventory", "WARN", f"Assessment pool of {warning['bank_id']} has {warning['assessment_papers']} unexamined papers "
                        f"after check cycle {warning['check_cycle']} (threshold {warning['threshold']}); replenish at the next bank build or postpone, without non-exam sources.",
                        warning["bank_id"])
        elif check == "domain_references":
            from t2ag_next.domains.course.episode_evidence import stored_episode_reference_findings

            findings.extend(stored_episode_reference_findings(state))
            for kind, names in _DOMAIN_LINKS.items():
                for identity, data in _entities(state, kind).items():
                    if data.get("history_only") or data.get("migration_requires_reconciliation"):
                        if advisory:
                            finding("domain.history_unreconciled", "REVIEW", "Preserved historical evidence has not been promoted to an active domain object.", f"{kind}/{identity}")
                        continue
                    for field, target_kind in names.items():
                        refs = data.get(field)
                        if refs is None: continue
                        if not isinstance(refs, list): refs = [refs]
                        for ref in refs:
                            if not isinstance(ref, str) or get(state, target_kind, ref, False) is None:
                                finding("domain.broken_reference", "FAIL", f"{field} does not resolve to an actual {target_kind}.", f"{kind}/{identity}")
                    if kind in {"method_use", "method_feedback"}:
                        target_kind, target_id = data.get("method_kind"), data.get("method_id")
                        if target_kind not in {"reflection", "pattern", "keystone"} or not isinstance(target_id, str) or get(state, target_kind, target_id, False) is None:
                            finding("domain.broken_reference", "FAIL", "Method reference does not resolve to the recorded method kind and identity.", f"{kind}/{identity}")
                        for ref in data.get("source_refs", []):
                            if not isinstance(ref, dict) or ref.get("kind") not in KNOWN_KINDS or not isinstance(ref.get("id"), str) or not ref["id"].strip() or get(state, ref["kind"], ref["id"], False) is None:
                                finding("domain.broken_reference", "FAIL", "Structured method evidence does not resolve.", f"{kind}/{identity}")
                    elif kind == "knowledge_note":
                        from t2ag_next.domains.course.knowledge import KINDS as NOTE_TARGETS, course_of
                        for ref in [data.get(n) for n in ("target", "from", "to") if n in data]:
                            target = get(state, ref.get("kind"), ref.get("id"), False) if isinstance(ref, dict) and ref.get("kind") in NOTE_TARGETS and isinstance(ref.get("id"), str) and ref["id"] else None
                            owner = None if target is None else target.get("course_id") if ref["kind"] == "activity" else course_of(state, ref["kind"], target)
                            cross_source = (action_registry.CURRENT >= 6 and target is not None
                                            and (ref["kind"] in {"dialogue", "reading"}
                                                 or ref["kind"] == "thought" and target.get("scope") == "global"))
                            if target is None or owner != data.get("course_id") and not cross_source:
                                finding("domain.broken_reference", "FAIL", "A knowledge note must point at actual records of its own course.", f"{kind}/{identity}")
                    elif kind == "retest_plan":
                        for row in data.get("results", []):
                            if "episode" in row or "credit_ref" in row:
                                continue
                            review = get(state, "review", row.get("review_id"), False) if row.get("review_id") else None
                            if not review or row.get("problem_id") not in {rating.get("problem_id") for rating in review.get("ratings", [])}:
                                finding("retest.unbacked_result", "FAIL", "A slot result has no actual problem review.", identity)
                    elif kind == "exam_reinforcement":
                        if get(state, "exam", identity, False) is None:
                            finding("exam.orphan_reinforcement", "FAIL", "Reinforcement needs its actual originating examination.", identity)
                    elif kind == "learning_plan":
                        if data.get("status") == "accepted":
                            for item in data.get("courses", []):
                                course = get(state, "course", item.get("id"), False) if item.get("id") else None
                                if not course or course.get("initial_plan_ref", {}).get("id") != identity:
                                    finding("planning.missing_course", "FAIL", "An accepted plan's actual course result is missing.", identity)
            for identity, data in _entities(state, "reconciliation").items():
                if data.get("target_kind") not in reconciliation.FIELDS or not data.get("target_id") or get(state, data["target_kind"], data["target_id"], False) is None or data.get("future_permission") != "none":
                    finding("migration.invalid_reconciliation", "FAIL", "Reconciliation must retain a valid target and cannot grant future permission.", identity)
            for identity, data in _entities(state, "migration_recovery").items():
                permission = data.get("future_permission")
                if isinstance(permission, dict) and permission.get("scope") == "present_this_saved_body_again_only":
                    ticket = get(state, "ticket", permission.get("ticket_id"), False) if permission.get("ticket_id") else None
                    evidence = data.get("body_evidence", {})
                    valid = (data.get("target_kind") == "cursor" and get(state, "cursor", data.get("target_id"), False) is not None
                             and data.get("historical_regrading") is False and data.get("evidence_refs")
                             and evidence.get("kind") == "activity" and evidence.get("id") == data.get("target_id")
                             and isinstance(evidence.get("excerpt"), str) and learning.digest(evidence["excerpt"]) == permission.get("body_sha256")
                             and ticket and all(ticket.get(k) == permission.get(k) for k in ("session_id", "block_id", "body_sha256"))
                             and ticket.get("activity_id") == data.get("target_id")
                             and ticket.get("decision", {}).get("role") == "student"
                             and all(ticket.get("decision", {}).get(k) == data.get("student", {}).get(k) for k in ("role", "source", "text")))
                    if not valid:
                        finding("migration.invalid_saved_body_recovery", "FAIL", "Saved-body recovery must bind the retained body and its one actual current-session decision and ticket.", identity)
                    continue
                if data.get("interpretation") == "new_restatement_at_saved_position":
                    permission = data.get("future_permission", {})
                    ticket = get(state, "ticket", permission.get("ticket_id"), False) if isinstance(permission, dict) and permission.get("ticket_id") else None
                    saved = data.get("preserved_cursor")
                    valid = (isinstance(saved, dict) and digest(saved) == data.get("before_sha256")
                             and data.get("historical_regrading") is False and data.get("historical_body_recreated") is False
                             and data.get("target_kind") == "cursor" and get(state, "cursor", data.get("target_id"), False) is not None
                             and ticket and ticket.get("session_id") == permission.get("session_id")
                             and ticket.get("block_id") == data.get("block_id") and ticket.get("body_sha256") == data.get("body_sha256")
                             and all(ticket.get("decision", {}).get(k) == data.get("student", {}).get(k)
                                     for k in ("role", "source", "text"))
                             and ticket.get("decision", {}).get("role") == "student")
                    if not valid:
                        finding("migration.invalid_restatement", "FAIL", "New restatement must retain its old cursor and bind its one actual current-session decision and ticket.", identity)
                    continue
                if data.get('interpretation') == 'legacy_issue_sections_v1':
                    # The retained blob identity is evidence; this governance
                    # check must not resolve the main stream's legacy carrier.
                    source = data.get("source", {})
                    blob_sha = source.get("blob_sha256") if isinstance(source, dict) else None
                    ids = data.get('issue_ids', [])
                    valid = (data.get('target_kind') == 'legacy_file' and blob_sha and ids
                             and len(ids) == len(set(ids))
                             and data.get('future_permission') == 'none' and data.get('historical_regrading') is False
                             and any(ref.get('kind') == 'legacy_file' and ref.get('id') == data.get('target_id')
                                     and ref.get('value_sha256') == digest(blob_sha) for ref in data.get('evidence_refs', []))
                             and all((get(state, 'issue', i, False) or {}).get('legacy', {}).get('blob_sha256') == blob_sha for i in ids))
                    if not valid:
                        finding('migration.invalid_issue_recovery', 'FAIL', 'Issue recovery must bind retained source bytes and the recovered issue identities.', identity)
                    continue
                if data.get("target_kind") not in ("exercise", "mistake", "cursor", "question") or not data.get("target_id") or get(state, data["target_kind"], data["target_id"], False) is None or data.get("future_permission") != "none" or data.get("historical_regrading") is not False or not data.get("evidence_refs"):
                    finding("migration.invalid_recovery", "FAIL", "Recovery must bind preserved evidence without regrading history or issuing permission.", identity)
        elif check == "authorization":
            # REL-030 W-4: ticket.invalid_session / ticket.invalid_body duplicated ticket.issue,
            # block.present and session.close, which refuse or revoke the same states. The family
            # stays registered (selection and plans unchanged) and reports nothing of its own.
            pass
        elif check == "exchange":
            for cid, candidate in _entities(state, "contribution").items():
                if candidate.get("history_only"):
                    continue
                try: exchange.validate_envelope(candidate.get("envelope"))
                except (DomainError, TypeError, KeyError): finding("exchange.invalid_envelope", "FAIL", "Stored contribution violates its contract.", cid)
            for cid, candidate in _entities(state, "reading_contribution").items():
                try: reading_bridge.contribution(candidate.get("payload"))
                except (DomainError, TypeError, KeyError): finding("reading.invalid_contribution", "FAIL", "Stored reading contribution violates v1 wire contract.", cid)
        elif check == "cloud":
            for kind in ("cloud_event", "cloud_directive", "cloud_handoff"):
                for identity, data in _entities(state, kind).items():
                    try:
                        original = cloud.parse_block(data["block"]["raw"])
                        require(original == data["block"], "CLOUD_HASH", "Parsed data differs from the immutable cloud block.")
                        if kind == "cloud_event":
                            cloud.validate_event(state, identity, lookup=lookup)
                    except (DomainError, KeyError, TypeError):
                        finding("cloud.invalid_record", "FAIL", "Cloud original, route, application or validation receipt is inconsistent.", kind + "/" + identity)
        elif check == "lifecycles":
            for kind, allowed in (("course", {"planned", "ongoing", "paused", "completed", "closed_incomplete"}), ("activity", {"planned", "ongoing", "pending_close", "completed", "closed_incomplete"}), ("reading", {"recording", "paused", "archived", "upgraded"})):
                for oid, obj in _entities(state, kind).items():
                    if obj.get("status") not in allowed:
                        finding("lifecycle.unknown", "REVIEW" if obj.get("legacy") else "FAIL", "Lifecycle requires explicit domain-specific reconciliation.", f"{kind}/{oid}")
            spans = _entities(state, "timespan")
            for sid, span in spans.items():
                if span.get("corrects") and span["corrects"] not in spans:
                    finding("time.missing_original", "FAIL", "Correction references a missing original span.", sid)
        elif check == "projection":
            if projection_changed is not None and projection_changed():
                finding("projection.stale", "WARN", "Derived view can be rebuilt; learning facts are retained.")
    return findings


def doctor(instance, *, changed_kinds=None, full=False, plan=None):
    from t2ag_next.service import Journal, refresh

    store = Journal(instance)
    state = store.read_state()
    expected = check_plan(state, changed_kinds, full) if plan is None else plan
    validate_check_plan(state, expected)
    findings = _collect_findings(state, expected["checks"], lookup=store.lookup,
                                 projection_changed=lambda: refresh(instance)["changed"],
                                 advisory=action_registry.CURRENT < 5)
    from t2ag_next.core.instance_layout import registered_stream_paths
    paths = registered_stream_paths(instance)
    evaluated_streams = {"transactions": state["revision"]}
    if "governance" in paths:
        side = Journal(instance, stream="governance")
        side_state = side.read_state()
        side_findings = _collect_findings(side_state, expected["checks"], lookup=side.lookup,
                                          advisory=action_registry.CURRENT < 5)
        findings.extend({**row, "stream": "governance"} for row in side_findings)
        evaluated_streams["governance"] = side_state["revision"]
        if expected["full"]:
            side.validate()
    if expected["full"]:
        store.validate()
    return {"ok": not any(f["status"] == "FAIL" for f in findings), "review_required": any(f["status"] == "REVIEW" for f in findings), "plan": expected, "findings": findings,
            "counts": {status: sum(f["status"] == status for f in findings) for status in ("PASS", "WARN", "FAIL", "REVIEW")},
            "evaluated_revision": state["revision"], "evaluated_streams": evaluated_streams, "dependency_scope": expected.get("dependency_scope", {"mode":"legacy_full_state"}),
            "scope": "full" if expected["full"] else "affected", "unselected_checks": sorted(set(CHECK_INPUTS) - set(expected["checks"]))}


def doctor_semantics(code: str | None = None, *, language: str = "zh") -> dict:
    """Return read-only four-question semantic metadata for doctor checks and families."""
    if code is None:
        return list_doctor_semantics(language=language)
    return get_doctor_semantics(code, language=language)
