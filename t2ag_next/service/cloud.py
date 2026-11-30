"""Read and apply cloud protocol events through the local services."""
from copy import deepcopy

from t2ag_next import action_registry
from t2ag_next.core.digests import digest
from t2ag_next.core.model import DomainError, fields, get, key, put, require
from t2ag_next.domains.bridges.cloud import (
    CLOSE, PROGRESS, PROTOCOL, REQUIRED, _application_evidence, baseline_basis, validate_close_span, validate_event,
)
from t2ag_next.domains.common import _new, _read


def classroom_instructions(instance, baseline_id):
    """Generate a selected classroom declaration; never enable or transport it."""
    import json
    from t2ag_next.core.journal import Journal
    from t2ag_next.projections.views import course_contract
    store = Journal(instance)
    state = store.read_state()
    config = get(state, "bridge", "current")
    require(config.get("independent_exchange_enabled") is True,
            "CLOUD_COMPATIBILITY_DISABLED", "Use the shared instance by default; independent exchange must be enabled explicitly.")
    require(not config.get("paused"), "BRIDGE_PAUSED", "Keep the existing pause or use its explicit resume path.")
    baseline = get(state, "cloud_baseline", baseline_id)
    basis = baseline_basis(state, baseline)
    require(baseline["basis_sha256"] == digest(basis), "CLOUD_BASELINE_STALE", "Create a new baseline for the current route; do not reuse old permission or progress.")
    body = "# T2AG 独立课堂 / Independent classroom\n\n"
    body += "手机远程访问同一电脑实例时不使用本交换流程。本文件用于明确启用的独立课堂，只是上下文，不授予继续、掌握或修改本地记录的许可。\n\n"
    body += "从下列真实停点恢复。每次教材教学重新读取实际教材；缺来源时说明缺口。教材标题、位置、作用与教师编排分开保存；预告不自动变成新章节。判断可及时反馈，但保存成功只按本地实际回执报告。\n\n"
    body += "## 当前基线\n\n```json\n" + json.dumps(baseline, ensure_ascii=False, indent=2) + "\n```\n\n"
    body += "## 课程约定\n\n" + course_contract(store, basis["course"]).get("body", "") + "\n\n"
    for kind, field in (("teacher", "teacher_id"), ("teacher_overlay", "teacher_overlay_id")):
        identity = basis["course"].get(field)
        if identity:
            data = get(state, kind, identity)
            content = data.get("template") or data.get("original_body") or json.dumps(data, ensure_ascii=False, indent=2)
            body += "## " + kind + "\n\n" + content + "\n\n"
    body += "## 进度回执\n\n使用 T2AG_PROGRESS_RECEIPT / END_T2AG_PROGRESS_RECEIPT 或 T2AG_SESSION_CLOSE / END_T2AG_SESSION_CLOSE 包裹一次实际事件，每项按 `- field: value` 书写，多行缩进两格。已知值如实填写；未知用 UNKNOWN，没有用 NONE。protocol_version=T2AG-CLOUD-1，sync_status=pending；完整收课事件 privacy_scope=uploaded_project_only。保留基线身份和实际 lesson/exercise 三元组，不声称本地已保存。\n\n"
    for kind in (PROGRESS, CLOSE):
        body += kind + " 必填字段：`" + "`, `".join(REQUIRED[kind]) + "`。\n\n"
    body += "返回的回答、掌握声明和候选修改由本地复核；远端事件不自动关闭、恢复或完成课程。不要粘贴整份个人档案或未授权跨项目材料。\n"
    return {"format": "markdown", "body": body, "revision": state["revision"], "transported": False}


def _sync_failure(stage, error, applied=None, request_id=None):
    outcome = "unknown" if error.code in {"COMMIT_UNKNOWN", "STORAGE_IO_ERROR"} else "rejected"
    stages = {"application": {"status": "committed", "request_id": applied["request_id"], "revision": applied["revision"]}} if applied else {}
    stages[stage] = {"status": outcome, "request_id": request_id}
    prefix = "application_" if stage == "application" else "applied_recovery_" if stage == "recovery" else "applied_sync_"
    return {"ok": False, "status": prefix + outcome,
            "application": applied, "stages": stages, "error": error.as_dict()}


def _attempt_basis_current(state, attempt_id, attempt, fingerprint):
    if state["revision"] != attempt["validated_revision"] + 1 or fingerprint != attempt["validator_sha256"]:
        return False
    restored = {"revision": attempt["validated_revision"], "objects": deepcopy(dict(state["objects"]))}
    restored["objects"].pop(key("cloud_sync_attempt", attempt_id), None)
    return digest(restored) == attempt["validation_state_sha256"]


def _cloud_validation(store, snapshot, event_id, fingerprint):
    """Check the three invariants and the applied event on a full-replay snapshot."""
    from t2ag_next.projections.state import projection
    from .doctor import stored_reference_findings

    state, basis = snapshot["state"], snapshot["basis"]
    try:
        digest(projection(state))
        rebuild = {"ok": True}
    except (DomainError, KeyError, TypeError, ValueError) as error:
        rebuild = {"ok": False, "findings": [{"code": getattr(error, "code", "CLOUD_PROJECTION_INVALID"),
                                             "status": "FAIL", "message": "The saved state cannot rebuild its projection."}]}
    try:
        rows = stored_reference_findings(state, lookup=store.lookup)
    except (DomainError, KeyError, TypeError, ValueError) as error:
        rows = ({"code": getattr(error, "code", "CLOUD_REFERENCES_STORED_INVALID"), "status": "FAIL",
                 "message": "A stored reference cannot be interpreted."},)
    references = {"ok": all(row["status"] != "FAIL" for row in rows), "findings": list(rows)}
    try:
        event = get(state, "cloud_event", event_id)
        validate_event(state, event_id, store.lookup)
        if event["block"]["kind"] == CLOSE:
            validate_close_span(state, event_id, event, strict=True)
        event_references = {"ok": True, "findings": []}
    except (DomainError, KeyError, TypeError, ValueError) as error:
        event_references = {"ok": False, "findings": [{"code": getattr(error, "code", "CLOUD_EVENT_STORED_INVALID"),
                                                      "status": "FAIL", "message": "The event's stored references do not verify."}]}
    invariants = {"chain_integrity": {"ok": True}, "projection_rebuildable": rebuild,
                  "references_resolvable": references}
    return {"schema": "t2ag.cloud-validation.v1", "ok": event_references["ok"] and all(item["ok"] for item in invariants.values()),
            "revision": basis["revision"], "state_sha256": basis["state_sha256"], "head_sha256": basis["head_sha256"],
            "validator_sha256": fingerprint, "invariants": invariants, "event_references": event_references}


def _prepared_head_matches(store, attempt):
    actual = store.current_apply_basis(include_last=True)
    last = actual["last_transaction"]
    return (last["action"] == "cloud.receipt.prepare" and last["request_id"] == attempt["prepare_request_id"]
            and last["hash"] == actual["head_sha256"] and last["prev_hash"] == attempt["validation"]["head_sha256"])


def sync_event(instance, request):
    """Recover application and sync separately from their original requests.

    Verification runs before preparing a durable finalization request. That
    preparation adds only its own recovery object. Finalization checks that
    removing exactly that object reconstructs the complete verified state.
    """
    from t2ag_next import service
    from t2ag_next.core.journal import Journal
    use_v3 = action_registry.CURRENT >= 5
    require(request.get("action") == "cloud.event.apply", "CLOUD_APPLY_REQUEST", "Sync needs a cloud application request.")
    p = request.get("payload", {})
    fields(p, "id", "event_sha256", "mode")
    require(p["mode"] != "retain_only", "CLOUD_RETAIN_NOT_SYNC", "Use the ordinary act receipt for pure retention; it has no synchronization stage.")
    store, event_id, applied, phase = Journal(instance), p["id"], None, "application"
    try:
        state = store.read_state()
        event = get(state, "cloud_event", event_id)
        application = event.get("application")
        if application is not None:
            require(isinstance(application, dict) and isinstance(application.get("request_id"), str)
                    and bool(application["request_id"]), "CLOUD_APPLICATION_STORED_INVALID",
                    "Stored application evidence must name the original request.")
            applied = store.lookup(application["request_id"])
            _application_evidence(event_id, event, applied)
            phase = "recovery"
            require(event["block"]["sha256"] == p["event_sha256"] and application.get("mode") == p["mode"],
                    "CLOUD_APPLY_CHANGED", "Recover the same event and original application mode.")
            if request["request_id"] == application["request_id"]:
                # Also checks full original request identity before returning it.
                service.execute(instance, request)
        else:
            applied = service.execute(instance, request)
            state = store.read_state()
            event = get(state, "cloud_event", event_id)
        _application_evidence(event_id, event, applied)
    except DomainError as error:
        return _sync_failure(phase, error, applied if phase == "recovery" else None, request.get("request_id"))

    committed_application = {"status": "committed", "request_id": applied["request_id"], "revision": applied["revision"]}

    def completed(status, receipt, commit=None):
        result = {"ok": True, "status": status, "receipt": receipt, "application": applied,
                  "stages": {"application": committed_application,
                             "sync": {"status": "committed", "request_id": receipt.get("request_id", "cloud-sync/" + event_id)}}}
        if commit is not None:
            result["commit"] = commit
        return result

    def finalize(current, submitted):
        aid = submitted["payload"]["attempt_id"]
        attempt = _read(current, submitted, "cloud_sync_attempt", aid)
        require(submitted == attempt["finalize_request"], "CLOUD_SYNC_REQUEST_CHANGED", "Retry the exact saved synchronization request.")
        require(_attempt_basis_current(current, aid, attempt, service._validator_fingerprint()),
                "CLOUD_VALIDATION_STALE", "The verified state changed beyond its own recovery record; verify again with a new request.")
        v3 = "validation" in attempt
        if v3:
            require(_prepared_head_matches(store, attempt), "CLOUD_VALIDATION_STALE",
                    "The actual preparation transaction does not extend the verified journal head.")
        actual = _read(current, submitted, "cloud_event", event_id)
        require(actual["status"] == "applied", "CLOUD_APPLY_REQUIRED", "Only a durable local application can be synced.")
        _application_evidence(event_id, actual, applied)
        require(attempt["application_request_id"] == applied["request_id"] and attempt["event_sha256"] == actual["block"]["sha256"],
                "CLOUD_APPLICATION_EVIDENCE", "The recovery record must bind the original application.")
        actual["status"] = "synced"
        receipt = {"receipt_schema": "cloud-sync-v3" if v3 else "cloud-sync-v2",
                   "protocol_version": PROTOCOL, "event_id": event_id, "session_id": event_id,
                   "status": "synced", "request_id": submitted["request_id"], "attempt_id": aid, "event_sha256": actual["block"]["sha256"],
                   "target": {"course_id": actual["course_id"], "activity_id": actual["activity_id"]},
                   "application_request_id": applied["request_id"], "application_revision": applied["revision"],
                   "application_effects_sha256": digest(applied["effects"]),
                   "written_objects": [key(e["kind"], e["id"]) for e in applied["effects"]],
                   **({"validation": attempt["validation"]} if v3 else {"doctor": attempt["doctor"]}),
                   "validated_revision": attempt["validated_revision"],
                   "prepare_revision": attempt["validated_revision"] + 1,
                   "validator_sha256": attempt["validator_sha256"], "permission": "none"}
        return [put("cloud_event", event_id, actual), _new(current, "cloud_sync_receipt", event_id, receipt)]

    sync_request_id = None
    try:
        state = store.read_state()
        existing = get(state, "cloud_sync_receipt", event_id, False)
        if existing:
            validate_event(state, event_id, store.lookup)
            return completed("duplicate", existing)
        attempts = sorted((e for e in state["objects"].values() if e["kind"] == "cloud_sync_attempt"
                           and e["data"]["event_id"] == event_id and e["data"]["application_request_id"] == applied["request_id"]),
                          key=lambda e: e["version"], reverse=True)
        for saved in attempts:
            attempt = saved["data"]
            sync_request_id = attempt["finalize_request"]["request_id"]
            prior = store.lookup(sync_request_id)
            if prior:
                receipt = get(store.read_state(), "cloud_sync_receipt", event_id)
                return completed("duplicate", receipt, prior)
            if ("validation" in attempt) != use_v3:
                continue
            if _attempt_basis_current(state, saved["id"], attempt, service._validator_fingerprint()):
                try:
                    committed = store.apply(attempt["finalize_request"], finalize)
                except DomainError as error:
                    if error.code == "CLOUD_VALIDATION_STALE" and use_v3:
                        continue
                    raise
                return completed("synced", get(store.read_state(), "cloud_sync_receipt", event_id), committed)
        if use_v3:
            checked = store.read_snapshot(full_assets=True)
            frozen, basis = checked["state"], checked["basis"]
            fingerprint = service._validator_fingerprint()
            diagnostic = _cloud_validation(store, checked, event_id, fingerprint)
            validated_revision = basis["revision"]
            state_sha = basis["state_sha256"]
        else:
            diagnostic = service.doctor(instance, full=True)
            if diagnostic["ok"]:
                frozen = store.read_state()
                validated_revision = diagnostic.get("evaluated_revision", diagnostic["plan"]["revision"])
                fingerprint = service._validator_fingerprint()
                require(frozen["revision"] == validated_revision and fingerprint == diagnostic["plan"]["validator_sha256"],
                        "CLOUD_VALIDATION_STALE", "State or validator changed after runtime validation.")
                state_sha = digest(frozen)
        if not diagnostic["ok"]:
            return {"ok": False, "status": "applied_needs_validation", "application": applied,
                    ("validation" if use_v3 else "doctor"): diagnostic,
                    "stages": {"application": committed_application, "sync": {"status": "rejected", "reason": "validation_failed"}}}
        token = digest({"event_id": event_id, "application_request_id": applied["request_id"],
                        "state_sha256": state_sha, "validator_sha256": fingerprint,
                        **({"head_sha256": basis["head_sha256"]} if use_v3 else {})})
        attempt_id = event_id + "/" + token
        sync_request_id = "cloud-sync/" + token
        expected = {k: v["version"] for k, v in frozen["objects"].items()}
        receipt_request = {"request_id": sync_request_id, "action": "cloud.receipt.finalize",
                           "payload": {"event_id": event_id, "attempt_id": attempt_id, "application_request_id": applied["request_id"]},
                           "actor": {"role": "system", "source": "runtime-cloud-validation" if use_v3 else "runtime-doctor",
                                     "text": "Publish only the actual checked local result."},
                           "expected": {**expected, key("cloud_sync_attempt", attempt_id): frozen["revision"] + 1}}
        attempt = {"event_id": event_id, "event_sha256": event["block"]["sha256"], "application_request_id": applied["request_id"],
                   "target": {"course_id": event["course_id"], "activity_id": event["activity_id"]},
                   "validated_revision": frozen["revision"], "validation_state_sha256": state_sha,
                   "validator_sha256": fingerprint, "finalize_request": receipt_request}
        if use_v3:
            attempt.update(validation=diagnostic, prepare_request_id="cloud-sync-prepare/" + token)
        else:
            attempt["doctor"] = diagnostic
        prepare_request = {"request_id": "cloud-sync-prepare/" + token, "action": "cloud.receipt.prepare",
                           "payload": {"attempt_id": attempt_id, "attempt": attempt}, "actor": deepcopy(receipt_request["actor"]), "expected": expected}

        def prepare(current, submitted):
            actual = store.current_apply_basis() if use_v3 else None
            require((actual == basis if use_v3 else digest(current) == state_sha)
                    and service._validator_fingerprint() == fingerprint,
                    "CLOUD_VALIDATION_STALE", "Verification basis changed before saving the exact recovery request.")
            return [_new(current, "cloud_sync_attempt", attempt_id, submitted["payload"]["attempt"])]

        try:
            store.apply(prepare_request, prepare)
        except DomainError as error:
            return _sync_failure("sync_prepare", error, applied, prepare_request["request_id"])
        committed = store.apply(receipt_request, finalize)
        return completed("synced", get(store.read_state(), "cloud_sync_receipt", event_id), committed)
    except DomainError as error:
        return _sync_failure("sync", error, applied, sync_request_id)
