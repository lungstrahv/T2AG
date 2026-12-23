"""Explicitly selected host log ranges. No host discovery or telemetry access.

The operator must have checked the main window, lesson boundaries and visible
speakers. A log alone cannot prove any of these or actual delivery to a student.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime
import gzip
from hashlib import sha256
import os
from pathlib import Path
import re

from t2ag_next.core.instance_layout import _plain
from t2ag_next.core.model import DomainError, parse_json, require


def _check(test):
    require(test, "DIALOGUE_SOURCE", "Unverified source, identity or classroom range.")


def _row(raw):
    try:
        row = parse_json(raw.decode("utf-8-sig"))
    except (DomainError, UnicodeError) as exc:
        raise DomainError("DIALOGUE_SOURCE", "Invalid or incomplete log row.") from exc
    _check(isinstance(row, dict))
    return row


def _main_window(row, request):
    # Reject a conflicting label even on an otherwise readable visible event.
    for key in ("course_id", "activity_id", "thread_id"):
        _check(key not in row or row[key] == request[key])
    _check(row.get("conversation_id", request["thread_id"]) == request["thread_id"]
           and row.get("conversationId", request["thread_id"]) == request["thread_id"]
           and row.get("thread_source", "user") == "user"
           and row.get("thread_role", "user") == "user"
           and all(row.get(key, "classroom") in ("classroom", "teach", "teaching")
                   for key in ("lane", "session_lane", "sessionLane"))
           and not any(row.get(k) for k in (
               "parent_thread_id", "parent_conversation_id", "forked_from_id",
               "agent_path", "subagent", "inherited", "is_inherited", "branch_id",
               "is_subagent", "is_maintenance", "parentThreadId", "forked_from",
               "parentConversationId", "inherited_from", "is_copy", "maintenance")))


def _public(row):
    return (row.get("visible", True) is True and row.get("is_visible", True) is True
            and row.get("visibility", "visible") in ("visible", "public", "user_visible")
            and row.get("channel") in (None, "commentary", "final", "final_answer", "user", "public")
            and row.get("phase") in (None, "commentary", "final_answer")
            and row.get("recipient") in (None, "all", "user", "assistant")
            and not any(row.get(key) for key in ("hidden", "is_hidden", "internal", "is_internal",
                                                "is_synthetic", "is_tool", "is_background")))


def _header(first, request):
    _main_window(first, request)
    if request["host"] == "codex":
        payload = first.get("payload")
        _check(first.get("type") == "session_meta" and isinstance(payload, dict)
               and payload.get("id") == request["thread_id"]
               and payload.get("source") in ("cli", "vscode", "app-server", "desktop"))
        _main_window(payload, request)
    else:
        _check(first.get("type") == "USER_INPUT" and first.get("source") == "USER"
               and first.get("step_index") == 0 and type(first["step_index"]) is int)


def _source(request):
    source = request.get("source")
    _check(isinstance(source, str) and source and not source.startswith(("//", "\\")))
    path = Path(source)
    _check(path.is_absolute() and not path.drive.startswith("\\") and ".." not in path.parts
           and ":" not in source[len(path.drive):]
           and path.name.endswith((".jsonl", ".jsonl.gz")))
    _plain(path)
    _check(path.is_file() and path.stat().st_nlink == 1)
    if request["host"] == "antigravity":
        _check(path.name in ("transcript_full.jsonl", "transcript_full.jsonl.gz")
               and path.parent.name == "logs" and path.parents[1].name == ".system_generated"
               and path.parents[2].name == request["thread_id"])
        # Host usage can read sibling message metadata to detect workers. Here
        # those files are outside consent. Fail closed on possible delegation.
        siblings = _plain(path.parents[1] / "messages")
        _check(not siblings.exists() or not any(p.name != "read.json" for p in siblings.iterdir()))
    return path


def _lines(path, request):
    start, end = request.get("start_line"), request.get("end_line")
    _check(type(start) is int and type(end) is int and 1 <= start <= end)
    # JSONL and gzip require advancing past preceding bytes. Only the identity
    # header and explicitly requested rows are decoded. Never look for a tail.
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as stream:
        first = stream.readline()
        _header(_row(first), request)
        for line in range(1, end + 1):
            raw = first if line == 1 else stream.readline()
            _check(raw)
            if line >= start:
                yield line, raw


def _codex(row, request, line, gaps):
    kind, payload = row.get("type"), row.get("payload")
    if kind == "session_meta":
        _check(line == 1)
        return
    if kind == "compacted":
        gaps.append({"line": line, "reason": "compacted_history"})
        return
    if not isinstance(payload, dict):
        return
    if kind == "response_item":
        # Even a user-role response_item can be inherited context. Do not
        # interpret arguments, tool results or context copies as speech.
        if payload.get("type") in ("function_call", "custom_tool_call"):
            gaps.append({"line": line, "reason": "tool_interaction_unverified"})
        return
    if kind != "event_msg":
        return
    _main_window(payload, request)
    event = payload.get("type")
    if event in ("turn_aborted", "context_compacted", "thread_rolled_back", "error"):
        gaps.append({"line": line, "reason": event})
    role = {"user_message": "user", "agent_message": "assistant"}.get(event)
    if not role:
        return
    if (row.get("source", role) not in (role, "user" if role == "user" else "model")
            or payload.get("role", role) != role or not _public(payload)
            or payload.get("source", role) not in (role, "user" if role == "user" else "model")):
        gaps.append({"line": line, "reason": "unverified_visibility"})
        return
    if payload.get("images") or payload.get("local_images") or payload.get("attachments"):
        gaps.append({"line": line, "reason": "attachments_not_read"})
    return role, payload.get("message"), row.get("timestamp"), payload.get("phase") or event


def _antigravity(row, line, gaps):
    kind, source = row.get("type"), row.get("source")
    if row.get("status", "DONE") != "DONE":
        gaps.append({"line": line, "reason": "incomplete_step"})
        return
    role = {("USER_INPUT", "USER"): "user", ("PLANNER_RESPONSE", "MODEL"): "assistant"}.get((kind, source))
    if not role:
        return
    if row.get("attachments"):
        gaps.append({"line": line, "reason": "attachments_not_read"})
    if row.get("tool_calls") or (role == "assistant" and row.get("status") != "DONE"):
        gaps.append({"line": line, "reason": "model_visibility_unverified"})
        return
    text = row.get("content")
    if role == "user" and isinstance(text, str) and text.lstrip().startswith("<USER_REQUEST>"):
        wrapped = re.fullmatch(r"\s*<USER_REQUEST>(.*?)</USER_REQUEST>\s*"
                               r"(?:<ADDITIONAL_METADATA>.*?</ADDITIONAL_METADATA>\s*)?", text, re.S)
        text = wrapped.group(1) if wrapped and text.count("</USER_REQUEST>") == 1 else None
    return role, text, row.get("created_at"), kind


def _visible(text):
    # Reject host-injected wrappers, model scaffolding and transcript copies.
    return (isinstance(text, str) and text.strip() and not re.search(
        r"</?(?:environment_context|app-context|system|developer|subagent|agent_|codex_|turn_aborted"
        r"|USER_|ADDITIONAL_METADATA|context|think|analysis|tool|reminder|feedback|artifact|external_app)"
        r"|^\s*(?:# AGENTS\.md instructions|\[Message\]\s+timestamp=|<multi_agent)",
        text, re.I))


def _timestamp(value):
    if isinstance(value, str):
        try:
            if datetime.fromisoformat(value).tzinfo is not None:
                return value
        except ValueError:
            pass
    return None


def _extract_authorized(request):
    """Return visible events in physical order, plus explicit limits and gaps."""
    _check(request.get("authorized") is True and request.get("scope_confirmed") is True)
    _check(request.get("host") in ("codex", "antigravity")
           and isinstance(request.get("thread_id"), str)
           and re.fullmatch(r"[A-Za-z0-9_-]{1,160}", request["thread_id"]))
    path = _source(request)
    with closing(_lines(path, request)) as lines:
        return _extract_rows(request, path, lines)


def _extract_rows(request, path, lines):
    """Apply the same speaker and visibility checks to bounded source bytes."""
    digest = sha256()
    messages, gaps, excluded = [], [], []
    prev = None
    for line, raw in lines:
        digest.update(raw)
        row = _row(raw)
        _main_window(row, request)
        if request["host"] == "codex":
            event = _codex(row, request, line, gaps)
        else:
            step = row.get("step_index")
            _check(type(step) is int and step >= 0 and (prev is None or step > prev))
            if prev is not None and step != prev + 1:
                gaps.append({"line": line, "reason": "missing_steps", "start": prev + 1, "end": step - 1})
            prev = step
            event = _antigravity(row, line, gaps)
        # Some host exports repeat routing fields under payload even when the
        # visible text lives on the outer step. Neither layer can override a veto.
        payload = row.get("payload")
        if event and isinstance(payload, dict):
            _main_window(payload, request)
        if (not event or not _visible(event[1]) or not _public(row)
                or isinstance(payload, dict) and not _public(payload)
                or row.get("role", event[0]) != event[0]):
            if event:
                gaps.append({"line": line, "reason": "unverified_content_or_visibility"})
            excluded.append(line)
            continue
        role, text, stamp, kind = event
        item = {"line": line, "role": role, "text": text, "occurred_at": _timestamp(stamp),
                "kind": kind, "delivery": "operator_confirmed_only"}
        if prev is not None:
            item["step_index"] = prev
        messages.append(item)
    return {**{k: request[k] for k in ("host", "thread_id", "start_line", "end_line")},
            "source_id": sha256(os.fsencode(os.path.normcase(path))).hexdigest(),
            "sha256": digest.hexdigest(), "messages": messages, "excluded_lines": excluded,
            "gaps": gaps, "coverage": "selected_lines_only", "tail": "unverified"}
