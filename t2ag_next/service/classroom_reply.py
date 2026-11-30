"""T2AG-owned reply preparation, without a host sender or delivery claims."""
from __future__ import annotations

from copy import deepcopy
import re
import unicodedata

from t2ag_next.core.model import require

_PAUSE_ZH = {"我思考一下", "我想一下", "让我想一想", "稍等我想一下"}
_PAUSE_EN = {"wait let me think", "let me think", "give me a moment to think"}


def _pause_language(value):
    if not isinstance(value, str):
        return None
    normalized = " ".join("".join(c for c in value.casefold().strip()
                                     if not unicodedata.category(c).startswith("P")).split())
    if normalized in _PAUSE_ZH:
        return "zh"
    if normalized in _PAUSE_EN:
        return "en"
    return None


def _short_line(value, field, *, question=False):
    require(isinstance(value, str) and bool(value.strip()), "CLASSROOM_REPLY_SHAPE",
            f"{field} must be a nonempty short line.")
    require(len(value) <= 160 and not any(unicodedata.category(c).startswith("C")
            or c in "\u2028\u2029" for c in value) and not any(c in value for c in "<>"),
            "CLASSROOM_REPLY_SHAPE", f"{field} must fit one plain line of at most 160 characters.")
    value = value.strip()
    # Shape validation is deliberately narrow; it does not authenticate a teacher's semantics.
    endings = re.findall(r"[。！？!?]|(?<![0-9])\.(?![0-9])", value)
    require(len(endings) <= 1 and (not endings or value.endswith(endings[0])),
            "CLASSROOM_REPLY_SHAPE", f"{field} must contain at most one sentence.")
    if question:
        require(value.endswith(("?", "？")) and len(endings) == 1,
                "CLASSROOM_REPLY_SHAPE", "question must be one question ending with ? or ？.")
    else:
        require(not value.endswith(("?", "？")), "CLASSROOM_REPLY_SHAPE", "signpost is a statement, not another question.")
    return value


def prepare_reply(request):
    """Pure preflight. Resolve a pause before any instance lookup or file staging.

    Request: {kind?: handout|pause, pause?: bool, student_message?: str,
              language?: zh|en, ticket_id?, signpost?, question?, page_turn?}.
    A narrow literal thinking message or explicit pause takes priority over handout fields.
    """
    require(isinstance(request, dict), "CLASSROOM_REPLY_SHAPE", "Reply request must be an object.")
    inferred = _pause_language(request.get("student_message"))
    language = request.get("language", inferred)
    require(language is None or (isinstance(language, str) and language in {"zh", "en"}), "CLASSROOM_REPLY_LANGUAGE", "Use zh or en.")
    require("pause" not in request or type(request["pause"]) is bool,
            "CLASSROOM_REPLY_SHAPE", "pause must be a boolean.")
    if request.get("kind") == "pause" or request.get("pause") is True or inferred:
        language = language or "zh"
        return {"kind": "pause", "text": "好的，我等你。" if language == "zh" else "Okay, take your time.",
                "language": language, "saved_facts_changed": False, "sent": False}
    allowed = {"kind", "pause", "student_message", "language", "ticket_id", "signpost", "question", "page_turn"}
    require(set(request) <= allowed and request.get("kind", "handout") == "handout",
            "CLASSROOM_REPLY_SHAPE", "Use a handout request with the documented fields.")
    ticket_id = request.get("ticket_id")
    require(isinstance(ticket_id, str) and bool(ticket_id.strip()),
            "CLASSROOM_REPLY_SHAPE", "A handout needs its issued ticket_id.")
    result = {"kind": "handout", "ticket_id": ticket_id,
              "signpost": _short_line(request.get("signpost"), "signpost"),
              "question": _short_line(request.get("question"), "question", question=True)}
    if language:
        result["language"] = language
    if "page_turn" in request:
        require(isinstance(request["page_turn"], dict), "CLASSROOM_REPLY_SHAPE", "page_turn must be an object.")
        result["page_turn"] = deepcopy(request["page_turn"])
    return result


def stage_reply(instance, prepared):
    """Stage a validated handout and format its real location; never send it."""
    # Public callers cannot bypass shape validation by constructing a prepared dict.
    prepared = prepare_reply(prepared)
    if prepared["kind"] == "pause":
        return prepared
    from t2ag_next.projections.lesson_log import stage_lesson_body
    from t2ag_next.service.navigation import build_three_line_card
    receipt = stage_lesson_body(instance, prepared["ticket_id"], language=prepared.get("language"),
                               page_turn=prepared.get("page_turn"), require_log_first=True, require_issued=True)
    text = build_three_line_card(path=receipt["path"], body_line=receipt["body_line"],
                                signpost=prepared["signpost"], question=prepared["question"],
                                language=receipt["render_language"])
    return {**receipt, "kind": "handout", "text": text, "sent": False}
