"""First capture from one separately supplied message. No host or file discovery."""
from copy import deepcopy
import json
import re

from t2ag_next.core.journal import Journal
from t2ag_next.core.model import DomainError, get, require
from t2ag_next.domains.originals import first_difference, select_text
from t2ag_next.service.execute import execute
from t2ag_next.service.quotation import validate_manifest


def _extract(scope, ref, message):
    required = {"id", "version", "role"}
    require(isinstance(message, dict) and set(message) == required | {"text"} | scope.keys()
            and all(message[k] == v for k, v in scope.items()),
            "ORIGINAL_SCOPE", "Use one message in the selected scope.")
    require(set(ref) in (required | {"kind", "sha256"}, required | {"kind", "sha256", "start", "end"})
            and ref["kind"] == "message" and isinstance(message["id"], str)
            and re.fullmatch(r"[\w-][\w.-]{0,159}", message["id"]) and ref["id"] == message["id"],
            "ORIGINAL_SELECTOR", "Use the selected message identifier and complete text fingerprint.")
    require(type(ref["version"]) is int and type(message["version"]) is int
            and ref["version"] == message["version"] > 0,
            "ORIGINAL_VERSION", "Message version differs from the selection.")
    require(ref["role"] == message["role"] == "student",
            "ORIGINAL_ROLE", "The selected speaker must be the student.")
    require(isinstance(message["text"], str) and message["text"].strip(),
            "ORIGINAL_TEXT", "Provide the complete original message.")
    return select_text(message["text"], ref)


def _target(state, action, scope, key):
    payload = action["payload"]
    if action["action"] == "question.open":
        require(set(scope) == {"course_id", "activity_id"}
                and set(payload) <= {"question_id", "course_id", "activity_id", "text", "block_id", "problem_id"}
                and payload.get("question_id") == key and payload.get("activity_id") == scope["activity_id"]
                and payload.get("course_id", scope["course_id"]) == scope["course_id"],
                "QUOTATION_TARGET", "Use the selected course, activity and question.")
        activity = get(state, "activity", scope["activity_id"], False)
        course = get(state, "course", scope["course_id"], False)
        require(course and activity and activity.get("course_id") == scope["course_id"]
                and not any(obj.get("retired") or obj.get("status") == "retired" or obj.get("history_only")
                            or obj.get("migration_requires_reconciliation") for obj in (course, activity)),
                "ORIGINAL_SCOPE", "The selected activity must belong to the current course.")
        if "block_id" in payload:
            block_id = payload["block_id"]
            block = get(state, "block", block_id, False) if isinstance(block_id, str) and block_id.strip() else None
            require(block and block.get("activity_id") == scope["activity_id"],
                    "ORIGINAL_SCOPE", "A linked block must belong to the selected activity.")
        return "text"
    require(set(scope) == {"dialogue_id"} and set(payload) <= {"dialogue_id", "entry_id", "body"}
            and payload.get("dialogue_id") == scope["dialogue_id"] and payload.get("entry_id") == key,
            "QUOTATION_TARGET", "Use a single neutral inquiry and the selected entry.")
    dialogue = get(state, "dialogue", scope["dialogue_id"], False)
    require(dialogue is None or (dialogue.get("channel") == dialogue.get("origin_channel") == "inquiry"
            and "anchor" not in dialogue and not dialogue.get("advances_learning")
            and not dialogue.get("history_only") and not dialogue.get("retired")
            and not dialogue.get("migration_requires_reconciliation")),
            "ORIGINAL_SCOPE", "Use an unanchored inquiry.")
    return "body"


def record_message(instance, manifest, request, message):
    """Compare both supplied copies, then commit only the selected words via the normal action."""
    scope = validate_manifest(manifest)
    require(len(manifest["items"]) == 1 and "record" not in manifest["items"][0],
            "QUOTATION_TARGET", "Select exactly one new question or inquiry entry.")
    slot = manifest["items"][0]
    require(isinstance(request, dict) and set(request) == {"action", "payload", "request_id", "actor", "expected"}
            and request["action"] in ("question.open", "inquiry.append")
            and isinstance(request["payload"], dict) and isinstance(request["actor"], dict),
            "QUOTATION_ACTION", "Use one attributed question.open or inquiry.append request.")
    action = deepcopy(request)
    actor = action["actor"]
    require(set(actor) <= {"role", "source", "text"} and actor.get("role") == "student",
            "ORIGINAL_ROLE", "Use the original student's attribution.")
    store = Journal(instance)
    state = store.read_state()
    require(store.last_verification["instance_id"] == manifest.get("instance_id"),
            "QUOTATION_INSTANCE", "The selection is for another instance.")
    field = _target(state, action, scope, slot["key"])
    text, binding = _extract(scope, slot["original"], message)
    require(actor.get("source", binding["id"]) == binding["id"],
            "ORIGINAL_SELECTOR", "The attributed message differs from the selection.")
    require(text.strip(), "ORIGINAL_TEXT", "Select nonempty text.")
    for row, name in ((action["payload"], field), (actor, "text")):
        actual = row.setdefault(name, text)
        require(isinstance(actual, str), "ORIGINAL_TEXT", "Provide text or omit the field.")
        difference = first_difference(text, actual)
        if difference is not None:
            raise DomainError("ORIGINAL_MISMATCH", "The statement differs from the selected original.",
                              {"first_difference": difference})
    actor["source"] = json.dumps(binding, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    receipt = execute(instance, action)
    return {"status": "matched", "binding": binding,
            **{k: receipt[k] for k in ("ok", "persistence", "request_id", "revision", "replayed")}}
