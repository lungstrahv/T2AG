"""Use a separate selection for a direct quotation, its first record or its reading copy.

python -m t2ag_next.service.original_check --instance DIR selection.json
    [--record request.json [--message selected.json] | --output new.html | --verify existing.html]
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

from t2ag_next.core.journal import Journal
from t2ag_next.core.model import DomainError, parse_json, require
from t2ag_next.service import quotation
from t2ag_next.service.execute import execute


def record(instance, manifest, request):
    """Bind an approved slot to one ordinary thought action, then use its normal commit."""
    scope = quotation.validate_manifest(manifest)
    slots = manifest["items"]
    require(len(slots) == 1 and "record" not in slots[0],
            "QUOTATION_TARGET", "Select one original for the new thought.")
    require(isinstance(request, dict) and request.get("action") == "thought.record"
            and isinstance(request.get("payload"), dict) and isinstance(request.get("actor"), dict),
            "QUOTATION_ACTION", "Use one attributed thought.record request.")
    action = deepcopy(request)
    payload, actor = action["payload"], action["actor"]
    slot = slots[0]
    target = {k: payload[k] for k in ("course_id", "activity_id", "dialogue_id") if k in payload}
    require(target == scope and payload.get("id") == slot["key"],
            "QUOTATION_TARGET", "Use the thought and scope named in the selection.")
    require(actor.get("role") == "student" and slot["original"].get("role") == "student",
            "ORIGINAL_ROLE", "A thought must retain a student's own words.")
    require("original" not in payload, "QUOTATION_OVERRIDE",
            "The selection, including its boundaries, belongs only to the separate manifest.")
    payload["original"] = deepcopy(slot["original"])
    store = Journal(instance)
    previous = store.lookup(action.get("request_id"), include_request=True)
    require(store.last_verification["instance_id"] == manifest["instance_id"],
            "QUOTATION_INSTANCE", "The selected instance does not own this manifest.")
    # Never silently repair a supplied draft, even when it is empty. Only omitted
    # fields can be taken directly from the approved selection. The domain repeats
    # the actual comparison under the write lock, using the caller's expected versions.
    if "body" not in payload or "text" not in actor:
        if previous is not None:
            # The old source may have moved on. Recover only the generated fields;
            # execute still checks the digest of the complete submitted request.
            saved = previous["request"]
            require(saved.get("action") == "thought.record"
                    and "original" in saved["payload"], "REQUEST_ID_REUSED",
                    "This request ID belongs to another operation.")
            payload.setdefault("body", saved["payload"]["body"])
            actor.setdefault("text", saved["actor"]["text"])
        else:
            extraction = quotation.run(instance, manifest)
            if not extraction["ok"]:
                return {**extraction, "mode": "record", "persistence": "rejected"}
            words = extraction["extracts"][0]["text"]
            payload.setdefault("body", words)
            actor.setdefault("text", words)
    receipt = execute(instance, action)
    return {"mode": "record", **{key: receipt[key] for key in (
        "ok", "persistence", "request_id", "revision", "replayed", "original_checks"
    ) if key in receipt}}


def _read(name):
    return parse_json(sys.stdin.buffer.read() if name == "-" else Path(name).read_bytes())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True, help="Logical root of an existing instance")
    parser.add_argument("manifest", help="Authorized UTF-8 selection JSON, or - for stdin")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--record", help="One attributed request JSON, or - for stdin")
    parser.add_argument("--message", help="Separately selected, approved original message for a first record")
    mode.add_argument("--output", help="Create a new local HTML reading copy and check its actual bytes")
    mode.add_argument("--verify", help="Recheck an existing controlled copy against this selection")
    args = parser.parse_args(argv)
    if args.message is not None and args.record is None:
        parser.error("--message needs an explicit --record request.")
    if (args.manifest, args.record, args.message).count("-") > 1:
        parser.error("Only one input may use stdin.")
    try:
        require(Journal(args.instance).log_path.is_file(), "NOT_INITIALIZED",
                "Provide the logical root of an existing instance.")
        manifest = _read(args.manifest)
        if args.message is not None:
            from t2ag_next.service.message_original import record_message
            quotation.validate_manifest(manifest)
            result = record_message(args.instance, manifest, _read(args.record), _read(args.message))
        elif args.record is not None:
            result = record(args.instance, manifest, _read(args.record))
        else:
            result = quotation.run(args.instance, manifest, output=args.output, verify=args.verify)
    except DomainError as exc:
        result = {"ok": False, "code": exc.code,
                  "persistence": getattr(exc, "response", {}).get("persistence", "rejected")}
        if exc.code == "ORIGINAL_MISMATCH":
            result["first_difference"] = exc.details["first_difference"]
    except (OSError, ValueError, RecursionError):
        result = {"ok": False, "code": "QUOTATION_INPUT"}
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
