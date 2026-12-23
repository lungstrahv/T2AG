"""Resolve a teacher's current classroom event after the caller checks consent.

The teacher supplies the current student's visible utterance and its classroom
meaning. The host supplies the window, transcript structure and physical order.
Only the matching window's bounded, verified slice can leave this module.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from uuid import UUID

from t2ag_next.core.instance_layout import _plain
from t2ag_next.core.model import DomainError
from t2ag_next.service import dialogue_sources as sources


class _Gap(Exception):
    """A public reason without a path, identifier, or source text."""


def _need(condition, reason):
    if not condition:
        raise _Gap(reason)


def _current_window(host):
    for key in ("CODEX_PARENT_THREAD_ID", "CODEX_SUBAGENT_PATH", "CODEX_AGENT_PATH",
                "T2AG_PARENT_THREAD_ID", "T2AG_ANTIGRAVITY_PARENT_THREAD_ID"):
        _need(not os.environ.get(key), "worker_context")
    for key in ("CODEX_THREAD_ROLE", "T2AG_ANTIGRAVITY_THREAD_ROLE"):
        _need(os.environ.get(key, "main") in ("main", "user"), "worker_context")
    name = {"codex": "CODEX_THREAD_ID", "antigravity": "T2AG_ANTIGRAVITY_THREAD_ID"}[host]
    thread = os.environ.get(name, "")
    _need(re.fullmatch(r"[A-Za-z0-9_-]{1,160}", thread), "current_window_id_missing")
    return thread, name


def _window_ref(host, thread):
    return sha256(f"{host}/{thread}".encode()).hexdigest()[:16]


def is_current_window(host, window_ref):
    """A receipt replay can check its main-window identity without opening a host file."""
    try:
        thread, _ = _current_window(host)
        return _window_ref(host, thread) == window_ref
    except _Gap:
        return False


def _home(name, default):
    value = os.environ.get(name)
    path = Path(value) if value else Path.home().joinpath(*default)
    _need(path.is_absolute() and not str(path).startswith(("//", "\\")) and ".." not in path.parts
          and ":" not in str(path)[len(path.drive):], "unsupported_home")
    return _plain(path)


def _codex_path(thread, now):
    root = _home("CODEX_HOME", (".codex",))
    sessions = _plain(root if root.name == "sessions" else root / "sessions")
    # Rollouts are partitioned by thread creation date, in host local time.
    # UUIDv7 supplies that date even when a conversation resumes much later.
    day = now.date()
    try:
        identifier = UUID(thread)
        if identifier.version == 7:
            day = datetime.fromtimestamp((identifier.int >> 80) / 1000, timezone.utc).date()
    except ValueError:
        pass
    files = []
    for offset in (-1, 0, 1):
        candidate_day = day + timedelta(days=offset)
        folder = _plain(sessions.joinpath(*candidate_day.isoformat().split("-")))
        if folder.is_dir():
            pattern = f"rollout-{candidate_day.isoformat()}T??-??-??-{thread}.jsonl"
            files.extend(folder.glob(pattern))
    _need(len(files) == 1, "current_rollout_missing_or_ambiguous")
    return files[0]


def _source_path(context, now):
    if context["host"] == "codex":
        path = _codex_path(context["thread_id"], now)
    else:
        home = _home("ANTIGRAVITY_HOME", (".gemini", "antigravity"))
        brain = home if home.name == "brain" else home / "brain"
        path = brain / context["thread_id"] / ".system_generated" / "logs" / "transcript_full.jsonl"
    return sources._source({**context, "source": str(path)})


def _student(row, host):
    if host == "antigravity":
        return row.get("type") == "USER_INPUT"
    payload = row.get("payload")
    return (row.get("type") == "event_msg" and isinstance(payload, dict)
            and payload.get("type") == "user_message")


def _instant(row, host):
    stamp = row.get("timestamp" if host == "codex" else "created_at")
    return datetime.fromisoformat(stamp) if sources._timestamp(stamp) else None


def _visible_user(row, raw, number, context, path):
    selected = {**context, "start_line": number, "end_line": number}
    one = sources._extract_rows(selected, path, [(number, raw)])
    if context["host"] == "antigravity" and row.get("status") != "DONE":
        return None
    return one["messages"][0]["text"] if one["messages"] and one["messages"][0]["role"] == "user" else None


class _Snapshot:
    """Index line boundaries without decoding old conversation bodies."""

    def __init__(self, stream):
        self.stream = stream
        self.offsets = [0]
        while stream.readline():
            self.offsets.append(stream.tell())
        self.count = len(self.offsets) - 1

    def raw(self, line):
        self.stream.seek(self.offsets[line - 1])
        return self.stream.read(self.offsets[line] - self.offsets[line - 1])

    def lines(self, start, end):
        for line in range(start, end + 1):
            yield line, self.raw(line)

    def digest(self, start, end):
        digest = sha256()
        for _, raw in self.lines(start, end):
            digest.update(raw)
        return digest.hexdigest()


def _tool_command(row, host):
    """Recognize command input only. Never search user text, results or hints."""
    if host == "codex":
        payload = row.get("payload")
        if row.get("type") != "response_item" or not isinstance(payload, dict):
            return False, None
        kind = payload.get("type")
        if kind not in ("function_call", "custom_tool_call"):
            return False, None
        if kind == "function_call" and payload.get("name") in ("exec_command", "functions.exec_command"):
            args = payload.get("arguments")
            if isinstance(args, str):
                args = json.loads(args)
            return True, args.get("cmd") if isinstance(args, dict) else None
        if kind == "custom_tool_call" and payload.get("name") in ("exec", "functions.exec"):
            code = payload.get("input")
            if isinstance(code, str):
                start = re.search(r"""\btools\.exec_command\s*\(\s*\{\s*["']?cmd["']?\s*:\s*""", code)
                if start and code.count("tools.exec_command") == 1:
                    literal = code[start.end():]
                    if literal.startswith('"'):
                        command, _ = json.JSONDecoder().raw_decode(literal)
                        return True, command
                    if literal.startswith(chr(96)):
                        end = literal.find(chr(96), 1)
                        if end > 0 and "$" + "{" not in literal[1:end]:
                            return True, literal[1:end]
        return True, None
    calls = row.get("tool_calls")
    if not calls:
        return False, None
    if (row.get("type") != "PLANNER_RESPONSE" or row.get("source") != "MODEL"
            or row.get("status") not in ("DONE", "RUNNING") or not isinstance(calls, list)
            or len(calls) != 1 or not isinstance(calls[0], dict)):
        return True, None
    call = calls[0]
    args = call.get("arguments", call.get("args"))
    if call.get("name", call.get("tool_name")) == "run_command" and isinstance(args, dict):
        return True, args.get("CommandLine")
    return True, None


def _matches_call(command, request, context):
    if not isinstance(command, str) or request["call"] not in command:
        return False
    # Match the documented stdin invocation, not an echo/grep mentioning the
    # module and a token. Only literal controls are supported by this bridge.
    launch = re.search(
        r"""\|\s*(?:&\s*)?(?:"[^"\r\n]*python(?:[\d.]+)?(?:\.exe)?"|'[^'\r\n]*python(?:[\d.]+)?(?:\.exe)?'"""
        r"""|(?:[^\s|;&'"]*[/\\])?(?:python(?:[\d.]+)?|py)(?:\.exe)?)"""
        r"""\s+(?:(?:-B|-X\s+utf8)\s+)*-m\s+t2ag_next\.service\.dialogue\s+--instance\s+"""
        r"""(?P<instance>"[^"\r\n]+"|'[^'\r\n]+'|[^\s|;&'"]+)\s+-\s*$""", command)
    if not launch:
        return False
    token = launch["instance"]
    if not token.startswith("'") and any(c in token for c in ("$", chr(96))):
        return False
    literal = Path(token[1:-1] if token[0] in "\"'" else token)
    if not literal.is_absolute() or literal != context["instance"]:
        return False
    argument = command[:launch.start()].strip()
    # The documented PowerShell setup may precede a directly piped literal.
    # Do not interpret arbitrary shell statements or a quoted example as one.
    setup = (r"(?:\$OutputEncoding\s*=\s*\[(?:System\.)?Text\.Encoding\]::UTF8"
             r"|\$env:T2AG_ANTIGRAVITY_THREAD_ID\s*=\s*(?P<q>['\"]?)"
             + re.escape(context["thread_id"]) + r"(?P=q))\s*(?:;|\r?\n)\s*")
    while match := re.match(setup, argument, re.I):
        argument = argument[match.end():]
    if argument.startswith("@'\n") or argument.startswith("@'\r\n"):
        if not argument.endswith("\n'@"):
            return False
        literal_json = argument[2:-2]
    elif len(argument) > 1 and argument[0] == argument[-1] == "'":
        literal_json = argument[1:-1].replace("''", "'")
        if "'" in argument[1:-1].replace("''", ""):
            return False
    else:
        return False
    try:
        return json.loads(literal_json) == request
    except ValueError:
        return False


_DISCONTINUITIES = {"missing_steps", "compacted", "compacted_history", "turn_aborted", "context_compacted",
                    "thread_rolled_back", "error", "retracted", "rolled_back"}


def _anchor(snapshot, context, path, request, after, now, prior, decision):
    host = context["host"]
    fresh = now - timedelta(minutes=10)
    trigger, call = request.get("trigger"), request.get("call")
    if call is not None:
        _need(isinstance(call, str) and re.fullmatch(r"[A-Za-z0-9]{16,64}", call)
              and trigger is None, "invalid_teacher_call")
    else:
        _need(sources._visible(trigger), "current_visible_student_required")
    matched = False
    next_step = None
    for number in range(snapshot.count, 0, -1):
        raw = snapshot.raw(number)
        row = sources._row(raw)
        for layer in (row, row.get("payload")):
            if isinstance(layer, dict):
                sources._main_window(layer, context)
                _need(str(layer.get("type", "")).lower() not in _DISCONTINUITIES, "source_discontinuity")
        if host == "antigravity":
            _need(row.get("status") not in ("CANCELLED", "CANCELED", "RETRACTED", "ROLLED_BACK",
                                            "ABORTED", "FAILED", "ERROR"), "source_discontinuity")
            step = row.get("step_index")
            _need(type(step) is int and step >= 0 and (next_step is None or next_step == step + 1),
                  "source_discontinuity")
            next_step = step
        elif row.get("type") == "session_meta":
            _need(number == 1, "source_discontinuity")
        if _student(row, host):
            stamp = _instant(row, host)
            _need(stamp and after < stamp <= now, "trigger_outside_permission_or_clock")
            _need(stamp >= fresh, "trigger_stale")
            if decision:
                _need(decision[0] < stamp <= decision[1] and (not prior or number > prior["line"]),
                      "formal_decision_turn_unverified")
            visible = _visible_user(row, raw, number, context, path)
            _need(visible is not None and (matched if call else visible == trigger),
                  "current_call_unverified" if call else "current_student_mismatch")
            break
        if call:
            is_tool, command = _tool_command(row, host)
            if is_tool:
                if matched:
                    _need(not _matches_call(command, request, context), "ambiguous_teacher_call")
                    continue
                _need(_matches_call(command, request, context), "current_call_unverified")
                for layer in (row, row.get("payload", {})):
                    if isinstance(layer, dict):
                        sources._main_window(layer, context)
                        _need(layer.get("role", "assistant") == "assistant"
                              and not any(layer.get(k) for k in ("is_synthetic", "is_background")),
                              "unverified_call_origin")
                stamp = _instant(row, host)
                _need(stamp and after < stamp <= now and stamp >= fresh, "teacher_call_stale")
                matched = True
            elif not matched and isinstance(row.get("payload"), dict) and row["payload"].get("type") in (
                    "function_call_output", "custom_tool_call_output"):
                raise _Gap("teacher_call_already_returned")
    else:
        raise _Gap("current_student_missing")
    # A verified cursor and exactly one subsequent user turn resolve repeated
    # phrases by physical order. A fresh begin has no such lower bound.
    lower = prior["line"] if prior else 0
    if not call and number > lower:
        for older in range(number - 1, lower, -1):
            raw = snapshot.raw(older)
            row = sources._row(raw)
            stamp = _instant(row, host)
            if stamp and (stamp < fresh or stamp <= after or decision and stamp <= decision[0]):
                break
            if _student(row, host):
                # A similarly worded maintenance turn is also ambiguous. No
                # preceding utterance is imported or attributed to this lesson.
                if host == "codex":
                    text = row["payload"].get("message")
                else:
                    event = sources._antigravity(row, older, [])
                    text = event[1] if event else None
                _need(text != trigger, "ambiguous_recent_student")
    return number


def _extract(snapshot, context, path, start, end, after, now):
    selected = {**context, "start_line": start, "end_line": end}
    segment = sources._extract_rows(selected, path, snapshot.lines(start, end))
    messages = []
    for message in segment["messages"]:
        line = message["line"]
        stamp = message["occurred_at"]
        _need(stamp and after < datetime.fromisoformat(stamp) <= now, "range_outside_permission_or_clock")
        row = sources._row(snapshot.raw(line))
        if (context["host"] == "codex" and message["role"] == "assistant"
                and row["payload"].get("phase") not in ("final_answer", "commentary")
                or context["host"] == "antigravity" and row.get("status") != "DONE"):
            segment["gaps"].append({"line": line, "reason": "unverified_visibility"})
            segment["excluded_lines"].append(line)
            continue
        message["delivery"] = "host_visible_event"
        messages.append(message)
    segment["messages"] = messages
    for gap in segment["gaps"]:
        _need(gap["reason"] not in _DISCONTINUITIES, "source_discontinuity")
    segment["coverage"] = "teacher_verified_interval"
    return segment


def _resolve(stream, context, path, request, previous, after, now, report, decision):
    event = request["event"]
    header = stream.readline()
    _need(header, "empty_source")
    sources._header(sources._row(header), context)
    report.update(status="window_only", main_window="matching_source_header")
    _need(request.get("call") is not None or sources._visible(request.get("trigger")),
          "current_visible_student_required")
    stream.seek(0)
    snap = _Snapshot(stream)
    source_id = sha256(os.fsencode(os.path.normcase(path))).hexdigest()
    prior = previous if previous and all(previous.get(key) == value for key, value in
                (("host", context["host"]), ("thread_id", context["thread_id"]), ("source_id", source_id))) else None
    if previous and not prior:
        _need(event == "begin", "window_handoff_requires_begin")
        report["gaps"].append("previous_window_tail_unverified")
    if prior:
        _need(1 <= prior["start"] <= prior["line"] <= snap.count
              and snap.digest(prior["start"], prior["line"]) == prior["digest"], "cursor_source_changed")
    anchor = _anchor(snap, context, path, request, after, now, prior, decision)
    if prior:
        _need(anchor >= prior["anchor"], "student_turn_rewound")
    start = anchor
    if prior and event != "begin":
        start = prior["line"] + 1
        for line, raw in snap.lines(start, anchor - 1):
            _need(not _student(sources._row(raw), context["host"]), "intervening_student_turn")
        if context["host"] == "antigravity" and start <= anchor:
            # Check both joins, including the break marker which is excluded
            # from the returned speech. A skipped host step can hide a pivot.
            step = sources._row(snap.raw(start - 1)).get("step_index")
            for _, raw in snap.lines(start, anchor):
                next_step = sources._row(raw).get("step_index")
                _need(type(step) is int and type(next_step) is int and next_step == step + 1,
                      "source_discontinuity")
                step = next_step
    if prior and event == "begin" and anchor == prior["anchor"]:
        start = prior["line"] + 1
    # Leave the suffix beyond the matched student event unverified. A later
    # student event can close that interval, including visible teacher replies.
    end = anchor
    if event == "break":
        end = anchor - 1
    if not prior and event != "begin":
        report["gaps"].append("no_verified_previous_cursor")
    segment = None
    if start <= end:
        segment = _extract(snap, context, path, start, end, after, now)
        report["gaps"].extend(sorted({g["reason"] for g in segment["gaps"]}))
        if not segment["messages"]:
            segment = None
    line = max(anchor, end, prior["line"] if prior else 0)
    first = prior["start"] if prior and event != "begin" else anchor
    cursor = {**{key: context[key] for key in ("host", "thread_id")}, "source_id": source_id,
              "start": first, "line": line, "anchor": anchor, "digest": snap.digest(first, line)}
    boundary = "teacher_tool_call_and_latest_visible_user" if request.get("call") else "teacher_event_and_latest_visible_user"
    report.update(status="verified", boundary=boundary, main_window="teacher_context_and_host_source",
                  trigger_line=anchor, last_verified_line=line, tail="unverified",
                  messages=len(segment["messages"]) if segment else 0)
    return {"cursor": cursor, "segment": segment, "report": report}


def locate(request, previous, after, now, *, instance, owner, decision=None):
    """Call only under an active, host-specific grant with item 1 enabled."""
    host = request["host"]
    report = {"host": host, "status": "unverified", "gaps": [], "tail": "unverified"}
    try:
        thread, basis = _current_window(host)
        window_ref = _window_ref(host, thread)
        report.update(window_basis=basis, window_ref=window_ref, status="window_id_only")
        if owner and owner["window_ref"] != window_ref:
            _need(request["event"] == "begin", "window_handoff_requires_begin")
            after = max(after, datetime.fromisoformat(owner["checked_at"]))
        context = {"host": host, "course_id": request["course_id"],
                   "activity_id": request["activity_id"], "thread_id": thread, "instance": instance}
        path = _source_path(context, now)
        with path.open("rb") as stream:
            initial = os.fstat(stream.fileno())
            result = _resolve(stream, context, path, request, previous, after, now, report, decision)
            current = path.stat()
            _need(os.path.samestat(initial, current) and initial.st_mtime_ns == current.st_mtime_ns
                  and initial.st_size == current.st_size, "source_changed_during_check")
            return result
    except _Gap as exc:
        reason = str(exc)
    except (DomainError, OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        reason = "unverified_source_or_scope"
    if report["status"] == "verified":
        report.update(status="window_only", messages=0)
        report.pop("last_verified_line", None)
        report.pop("trigger_line", None)
    report["gaps"].append(reason)
    return {"cursor": None, "segment": None, "report": report}
