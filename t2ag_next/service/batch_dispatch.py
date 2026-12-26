"""Commit ordered public actions as one transaction on their shared stream."""
from copy import deepcopy

from t2ag_next.core.instance_layout import effect_stream, registered_stream_paths, request_stream
from t2ag_next.core.journal import Journal, _canonical
from t2ag_next.core.model import DomainError, key, require

from .execute import _apply_for_receipt, _saved_result, dispatch, error_response
from .registry import ACTION_OWNERS


_BATCH_ACTION = "__journal_batch__"
_STEP_FIELDS = {"request_id", "action", "actor", "payload"}


def _attach_step(error, parent_id, index):
    details = dict(error.details) if isinstance(error.details, dict) else {}
    if error.details is not None and not isinstance(error.details, dict):
        details["cause"] = error.details
    error.details = {**details, "request_id": parent_id, "step_index": index}


def _batch_request(batch):
    require(isinstance(batch, dict) and set(batch) == {"request_id", "expected", "steps"},
            "BATCH_INVALID", "Supply request_id, initial expected versions, and ordered steps.")
    parent_id, steps = batch["request_id"], batch["steps"]
    require(isinstance(steps, list) and bool(steps), "BATCH_INVALID", "A batch needs at least one step.")
    step_ids = set()
    for index, step in enumerate(steps):
        try:
            require(isinstance(step, dict) and set(step) == _STEP_FIELDS,
                    "BATCH_INVALID", "Every step needs its own request_id, action, actor, and payload.")
            identity, action = step["request_id"], step["action"]
            require(isinstance(identity, str) and bool(identity.strip()) and
                    identity != parent_id and identity not in step_ids,
                    "BATCH_INVALID", "Step request IDs must be distinct within the batch and differ from its ID.")
            require(isinstance(action, str) and action in ACTION_OWNERS,
                    "BATCH_INVALID", "Batch steps must name public domain actions.")
            step_ids.add(identity)
        except DomainError as error:
            _attach_step(error, parent_id, index)
            raise
    return {"request_id": parent_id, "action": _BATCH_ACTION,
            "actor": {"role": "system", "source": "act --batch", "text": "Sequence attributed actions."},
            "expected": batch["expected"], "payload": {"steps": steps}}


def _plan_batch(store, state, request):
    working = deepcopy(state)
    tracked = working["objects"]
    revision = state["revision"] + 1
    staged_versions, final_effects = {}, {}
    for index, step in enumerate(request["payload"]["steps"]):
        tracked.read_keys.clear()
        child = {**step, "expected": {**request["expected"], **staged_versions}}
        try:
            store._validate_request(child)
            if child["action"] == "attempt.submit" and child["payload"].get("message_id"):
                # Fragment attribution must survive a rejected sibling. Only the
                # parent snapshot can establish that the original was committed.
                payload = child["payload"]
                name = key("exercise", payload.get("activity_id"))
                initial = state["objects"].get(name, {}).get("data", {})
                require(isinstance(payload["message_id"], str)
                        and payload["message_id"] in initial.get("received", {}),
                        "SUBMISSION_RECEIPT", "Commit the original message before submitting its fragments.")
            if child["action"] == "bridge.configure":
                require(child["payload"].get("instance_id") == store.current_apply_basis()["instance_id"],
                        "BRIDGE_INSTANCE_IDENTITY", "Bridge identity must be this actual local instance.")
            if child["action"] == "cloud.event.apply":
                # Synchronization can look up only the physical transaction.
                child["request_id"] = request["request_id"]
            before = _canonical(working)
            effects = dispatch(working, child)
            require(_canonical(working) == before, "PLANNER_MUTATED_STATE",
                    "Planner must return effects without changing input state.")
            names = store._validate_effects(effects)
            require(all(effect_stream(effect) == store.stream for effect in effects),
                    "STREAM_MISMATCH", "A batch step cannot write another stream's entities.")
            store._check_expected(working, child, names | tracked.read_keys)
            store.retain_step_assets(effects)
        except DomainError as error:
            _attach_step(error, request["request_id"], index)
            raise
        state["objects"].read_keys.update(tracked.read_keys - staged_versions.keys())
        store._apply_effects(working, effects, revision)
        # Planners derive the eventual physical revision by adding one to base.
        working["revision"] = state["revision"]
        staged_versions.update(dict.fromkeys(names, revision))
        for effect in effects:
            final_effects[key(effect["kind"], effect["id"])] = effect
    return list(final_effects.values())


def _append_telemetry(instance, telemetry, parent_id):
    try:
        from t2ag_next.service.telemetry import append_telemetry

        require(isinstance(telemetry, dict), "TELEMETRY_VALUE", "Provide a telemetry request object.")
        return append_telemetry(instance, {**telemetry, "source_request_id": parent_id})
    except (DomainError, OSError) as error:
        return {"ok": False, "status": "failed", "code": getattr(error, "code", "STORAGE_IO_ERROR"),
                "message": str(error)}


def execute_batch(instance, batch, *, telemetry=None):
    """Save a single-stream batch, using the parent ID for retries and lookup."""
    stream = None
    request = {"action": _BATCH_ACTION}
    if isinstance(batch, dict):
        request["request_id"] = batch.get("request_id")
    try:
        request = _batch_request(batch)
        stream = request_stream(request)
        if stream == "governance":
            require(stream in registered_stream_paths(instance, include_missing=True), "LEGACY_READ_ONLY",
                    "Explicitly split this legacy journal offline before writing to the governance stream.")
        store = Journal(instance, stream=stream)
        result, snapshot = _apply_for_receipt(store, request,
                                             lambda state, submitted: _plan_batch(store, state, submitted))
    except DomainError as error:
        error.response = error_response(error, request=request)
        if stream is not None:
            error.response["stream"] = stream
            if "disposition" in error.response:
                error.response["disposition"]["stream"] = stream
        raise

    steps = request["payload"]["steps"]
    result["stream"] = stream
    result["steps"] = [{"request_id": step["request_id"], "action": step["action"], "revision": result["revision"]}
                       for step in steps]
    # The batch parent is the sole durable identity, also after a lost response.
    result["lookup"] = ["lookup", result["request_id"], "--stream", stream]
    if telemetry is not None and not result["replayed"]:
        result["telemetry"] = _append_telemetry(instance, telemetry, request["request_id"])
    post_commit = request
    if not result["replayed"]:
        post_commit = next((step for step in steps if step["action"] == "gov.maintenance.complete"), request)
    try:
        return _saved_result(instance, post_commit, result, snapshot=snapshot,
                             batch_steps=steps if not result["replayed"] else ())
    except DomainError as error:
        error.response = {**error_response(error, request=request, write_status="committed"),
                          "stream": stream, "learner": {"saved": True},
                          "next_action": "The batch is saved. Repair the failed reader without resubmitting."}
        raise
