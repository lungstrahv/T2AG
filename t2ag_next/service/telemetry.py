"""Pure append-only token spans on the instance's registered telemetry stream."""
import json
import os

from t2ag_next.core.instance_layout import registered_stream_paths
from t2ag_next.core.journal import Journal, _canonical
from t2ag_next.core.model import DomainError, require
from t2ag_next.projections.token_efficiency import SCHEMA, normalize_token_span


def _prepare_record(request):
    require(isinstance(request, dict) and request.get("action") == "telemetry.record",
            "TELEMETRY_VALUE", "Submit a telemetry.record request.")
    req_id = request.get("request_id")
    require(isinstance(req_id, str) and bool(req_id.strip()), "TELEMETRY_VALUE", "Supply a nonempty request_id.")
    if "source_request_id" in request:
        src_id = request.get("source_request_id")
        require(isinstance(src_id, str) and bool(src_id.strip()), "TELEMETRY_VALUE", "Supply a nonempty source_request_id.")
    record = {
        "schema": SCHEMA,
        "request_id": req_id,
        "action": "telemetry.record",
        "payload": normalize_token_span(request.get("payload")),
    }
    if "source_request_id" in request:
        record["source_request_id"] = request["source_request_id"]
    return record


def _read_existing_ids(path) -> set[str]:
    existing_ids = set()
    if path.exists():
        with path.open("rb") as stream:
            for raw_line in stream:
                raw_line = raw_line.strip()
                if not raw_line:
                    continue
                try:
                    line = raw_line.decode("utf-8")
                    row = json.loads(line)
                except Exception:
                    raise DomainError("TELEMETRY_VALUE", "Existing telemetry stream contains an invalid record.")
                if not isinstance(row, dict):
                    raise DomainError("TELEMETRY_VALUE", "Existing telemetry stream contains an invalid record.")
                rid = row.get("request_id")
                if not isinstance(rid, str) or not bool(rid.strip()):
                    raise DomainError("TELEMETRY_VALUE", "Existing telemetry stream contains an invalid record.")
                existing_ids.add(rid)
    return existing_ids


def append_telemetry(instance, request):
    """Append one fact under the writer lock, independently of any state receipt."""
    record = _prepare_record(request)
    raw = _canonical(record) + b"\n"
    store = Journal(instance)
    with store._lock():
        path = registered_stream_paths(store.root).get("telemetry")
        require(path is not None, "STREAM_MISMATCH", "This instance has no enabled telemetry stream.")
        with path.open("ab") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    return {"ok": True, "status": "appended", "stream": "telemetry", "request_id": record["request_id"]}


def existing_telemetry_request_ids(instance) -> set[str]:
    """Read-only scan of existing telemetry request IDs under the writer lock."""
    store = Journal(instance)
    with store._lock():
        path = registered_stream_paths(store.root).get("telemetry")
        require(path is not None, "STREAM_MISMATCH", "This instance has no enabled telemetry stream.")
        return _read_existing_ids(path)


def append_telemetry_batch(instance, requests) -> dict:
    """Validate, deduplicate, and append a batch of telemetry records atomically."""
    require(isinstance(requests, list), "TELEMETRY_VALUE", "Provide a list of telemetry.record requests.")
    prepared = []
    seen_batch_ids = set()
    for item in requests:
        rec = _prepare_record(item)
        rid = rec["request_id"]
        if rid not in seen_batch_ids:
            seen_batch_ids.add(rid)
            prepared.append(rec)

    store = Journal(instance)
    with store._lock():
        path = registered_stream_paths(store.root).get("telemetry")
        require(path is not None, "STREAM_MISMATCH", "This instance has no enabled telemetry stream.")
        existing_ids = _read_existing_ids(path)
        new_records = [rec for rec in prepared if rec["request_id"] not in existing_ids]
        if new_records:
            with path.open("ab") as stream:
                stream.write(b"".join(_canonical(rec) + b"\n" for rec in new_records))
                stream.flush()
                os.fsync(stream.fileno())
        return {
            "ok": True,
            "status": "appended" if new_records else "noop",
            "stream": "telemetry",
            "appended": len(new_records),
            "skipped_existing": len(prepared) - len(new_records),
            "request_ids": [rec["request_id"] for rec in new_records],
        }
