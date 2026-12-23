"""Neutral dialogue events and named reads for deliberate extraction."""
from t2ag_next.core.model import DomainError, fields, get, put, require
from t2ag_next.domains.common import _new, _provenance, _read
from t2ag_next.domains.course.episode_evidence import scope_anchor


ACTIONS = {"after_class.append", "inquiry.append", "dialogue.bind"}
DOMAIN_DECLARATION = {"order": 14, "kinds": {"dialogue"}}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def source_entry(state, request, ref):
    """Read the actual dialogue or selected entry using the caller's version."""
    require(isinstance(ref, dict) and set(ref) <= {"dialogue_id", "entry_id"}
            and _text(ref.get("dialogue_id")) and ("entry_id" not in ref or _text(ref["entry_id"])),
            "DIALOGUE_REFERENCE", "Identify a saved dialogue and, optionally, a saved entry.")
    try:
        dialogue = _read(state, request, "dialogue", ref["dialogue_id"])
    except DomainError as error:
        if error.code != "NOT_FOUND":
            raise
        raise DomainError("DIALOGUE_REFERENCE", "The referenced dialogue is missing.") from error
    if "entry_id" not in ref:
        return dialogue
    for entry in dialogue["entries"]:
        if entry["entry_id"] == ref["entry_id"]:
            return entry
    raise DomainError("DIALOGUE_REFERENCE", "The referenced dialogue entry is missing.")


def plan(state, request):
    payload, action = request["payload"], request["action"]
    fields(payload, "dialogue_id")
    dialogue_id = payload["dialogue_id"]
    if action == "dialogue.bind":
        fields(payload, "target")
        target = scope_anchor(payload["target"])
        dialogue = source_entry(state, request, {"dialogue_id": dialogue_id})
        if target in dialogue["promoted_to"]:
            return []
        dialogue["promoted_to"].append(target)
        return [put("dialogue", dialogue_id, dialogue)]

    require(not {"original", "original_check"}.intersection(payload), "ORIGINAL_RESERVED",
            "Use a separate authorized message selection for original checks.")
    fields(payload, "entry_id", "body")
    entry_id, body = payload["entry_id"], payload["body"]
    after_class = action == "after_class.append"
    channel = "after_class" if after_class else payload.get("channel", "inquiry")
    require(all(map(_text, (entry_id, body, channel))), "INVALID_PAYLOAD",
            "Dialogue entries require a nonempty entry_id, body and channel.")
    anchor = scope_anchor(payload.get("anchor")) if after_class or "anchor" in payload else None
    entry = {"entry_id": entry_id, "body": body, "actor": _provenance(request)}
    if get(state, "dialogue", dialogue_id, False) is None:
        dialogue = {"channel": channel, "origin_channel": channel, "entries": [entry],
                    "promoted_to": [], "advances_learning": False}
        if anchor is not None:
            dialogue["anchor"] = anchor
        return [_new(state, "dialogue", dialogue_id, dialogue)]

    dialogue = _read(state, request, "dialogue", dialogue_id)
    require(all(previous["entry_id"] != entry_id for previous in dialogue["entries"]),
            "DIALOGUE_ENTRY_EXISTS", "An entry identity cannot be reused within a dialogue.")
    dialogue["entries"].append(entry)
    return [put("dialogue", dialogue_id, dialogue)]
