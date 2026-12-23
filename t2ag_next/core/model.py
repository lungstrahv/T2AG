"""Small, shared semantic helpers. No persistence or implicit authorization."""
from __future__ import annotations

from copy import deepcopy
import json
from typing import Any


class DomainError(Exception):
    def __init__(self, code: str, message: str, details: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details

    def as_dict(self) -> dict:
        return {"ok": False, "code": self.code, "message": self.message, "details": self.details}


def parse_json(raw: str | bytes):
    """Reject ambiguous external facts before choosing any duplicate value."""
    def pairs(items):
        result = {}
        for name, value in items:
            if name in result:
                raise DomainError("JSON_DUPLICATE_KEY", f"Repeated JSON field: {name}")
            result[name] = value
        return result

    def constant(value):
        raise DomainError("JSON_NONFINITE", f"Nonfinite JSON value: {value}")

    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)
    except (ValueError, UnicodeError) as error:
        raise DomainError("JSON_INVALID", "Input is not unambiguous UTF-8 JSON.") from error


def require(condition: bool, code: str, message: str) -> None:
    if not condition:
        raise DomainError(code, message)


def key(kind: str, object_id: str) -> str:
    require(isinstance(kind, str) and bool(kind) and "/" not in kind,
            "INVALID_KIND", "Object kind must be a nonempty name without slashes.")
    require(isinstance(object_id, str) and bool(object_id.strip()),
            "INVALID_ID", "A stable, nonempty object identity is required.")
    return f"{kind}/{object_id}"


def get(state: dict, kind: str, object_id: str, required: bool = True) -> dict | None:
    # Ordinary domain references and aliases cannot adopt a private pointer.
    require(kind != "personal", "PERSONAL_ACCESS", "Use the personal decision boundary.")
    item = state.get("objects", {}).get(key(kind, object_id))
    if item is None:
        if required:
            raise DomainError("NOT_FOUND", f"Missing {kind}: {object_id}")
        return None
    return deepcopy(item["data"])


def version(state: dict, kind: str, object_id: str) -> int | None:
    require(kind != "personal", "PERSONAL_ACCESS", "Use the personal decision boundary.")
    item = state.get("objects", {}).get(key(kind, object_id))
    return item["version"] if item is not None else None


def put(kind: str, object_id: str, data: dict) -> dict:
    key(kind, object_id)
    require(isinstance(data, dict), "INVALID_DATA", "Object data must be an object.")
    return {"op": "put", "kind": kind, "id": object_id, "data": deepcopy(data)}


def fields(payload: dict, *names: str) -> None:
    require(isinstance(payload, dict), "INVALID_PAYLOAD", "Payload must be an object.")
    for name in names:
        require(name in payload and payload[name] is not None and payload[name] != "",
                "MISSING_FIELD", f"Required field: {name}")


def require_student(request: dict, exact_text: str | None = None) -> dict:
    actor = request.get("actor", {})
    require(isinstance(actor, dict) and actor.get("role") == "student",
            "STUDENT_DECISION_REQUIRED", "This action needs an attributed student decision.")
    fields(actor, "source", "text")
    require(isinstance(actor["text"], str) and bool(actor["text"].strip()),
            "EMPTY_STUDENT_STATEMENT", "The actual student statement must be retained.")
    if exact_text is not None:
        require(actor["text"] == exact_text, "STATEMENT_MISMATCH",
                "The decision does not match the bound statement.")
    return deepcopy(actor)


def require_student_decision(request: dict, verbs=(), *, error_code="DECISION_CONTRADICTED") -> dict:
    """Retain the agent-attributed choice without guessing natural intent.

    The agent interprets the actual conversation and selects the named action,
    outcome and effects. The domain checks those structural choices. ``verbs``
    and ``error_code`` remain accepted for old callers; neither is a language
    classifier, consent password or host authentication mechanism.
    """
    actor = require_student(request)
    actor["decision_basis"] = {"formal_choice": request.get("action"), "authorization": "agent_attributed",
        "host_identity_authenticated": False, "semantic_intent_machine_verified": False,
        "intent_owner": "agent_interpreting_actual_conversation"}
    return actor
