"""Antigravity host usage collector adapter (antigravity.v1)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from typing import Any

from t2ag_next.core.model import DomainError, require


def _parse_iso_timestamp(ts: Any) -> datetime:
    require(isinstance(ts, str) and bool(ts.strip()), "HOST_USAGE_INPUT", "Timestamp must be a nonempty string.")
    clean = ts.strip()
    iso_clean = clean[:-1] + "+00:00" if clean.endswith("Z") else clean
    try:
        dt = datetime.fromisoformat(iso_clean)
    except Exception as exc:
        raise DomainError("HOST_USAGE_INPUT", f"Invalid ISO timestamp '{ts}': {exc}") from exc
    require(dt.tzinfo is not None, "HOST_USAGE_INPUT", f"Timestamp '{ts}' must include timezone offset.")
    return dt.astimezone(timezone.utc)


def _parse_step_created_at(ts: Any) -> tuple[str, datetime]:
    require(isinstance(ts, str) and bool(ts.strip()), "HOST_LOG_FORMAT", "Token-bearing step missing or empty created_at.")
    clean = ts.strip()
    iso_clean = clean[:-1] + "+00:00" if clean.endswith("Z") else clean
    try:
        dt = datetime.fromisoformat(iso_clean)
    except Exception as exc:
        raise DomainError("HOST_LOG_FORMAT", f"Invalid created_at ISO timestamp '{ts}': {exc}") from exc
    require(dt.tzinfo is not None, "HOST_LOG_FORMAT", f"created_at '{ts}' must be timezone-aware.")
    return ts, dt.astimezone(timezone.utc)


def _extract_instance_paths(cmd: Any) -> list[str]:
    if not isinstance(cmd, str):
        return []
    if not re.search(r"(?:-m\s+t2ag_next|\bt2ag-next)\b", cmd):
        return []
    results = []
    for m in re.finditer(r'--instance(?:=|\s+)(?:"([^"]+)"|\'([^\']+)\'|(\S+))', cmd):
        token = m.group(1) or m.group(2) or m.group(3)
        if token:
            results.append(token.replace("\\\\", "\\"))
    return results


def _extract_instance_path(cmd: Any) -> str | None:
    paths = _extract_instance_paths(cmd)
    return paths[0] if paths else None


def _find_json_dicts(text: str) -> list[dict]:
    results = []
    start = -1
    depth = 0
    in_string = False
    escape = False
    for i, c in enumerate(text):
        if escape:
            escape = False
            continue
        if c == '\\':
            if in_string:
                escape = True
            continue
        if c == '"':
            in_string = not in_string
            continue
        if not in_string:
            if c == '{':
                if depth == 0:
                    start = i
                depth += 1
            elif c == '}':
                if depth > 0:
                    depth -= 1
                    if depth == 0 and start != -1:
                        chunk = text[start:i + 1]
                        try:
                            obj = json.loads(chunk)
                            if isinstance(obj, dict):
                                results.append(obj)
                        except Exception:
                            pass
                        start = -1
    return results


def _extract_receipt_ids(content: Any) -> list[str]:
    found = []

    def check_dict(d: dict):
        if not isinstance(d, dict):
            return
        is_committed = (d.get("persistence") == "committed" or d.get("replayed") is True)
        req_id = d.get("request_id")
        if is_committed and isinstance(req_id, str) and req_id.strip():
            found.append(req_id.strip())
        for v in d.values():
            if isinstance(v, dict):
                check_dict(v)
            elif isinstance(v, list):
                check_list(v)

    def check_list(lst: list):
        for item in lst:
            if isinstance(item, dict):
                check_dict(item)
            elif isinstance(item, list):
                check_list(item)

    if isinstance(content, dict):
        check_dict(content)
        return found
    if isinstance(content, list):
        check_list(content)
        return found

    if isinstance(content, str):
        try:
            parsed = json.loads(content)
            if isinstance(parsed, dict):
                check_dict(parsed)
                return found
            elif isinstance(parsed, list):
                check_list(parsed)
                return found
        except Exception:
            pass
        for obj in _find_json_dicts(content):
            check_dict(obj)

    return found


def _parse_model_change(content: str) -> tuple[str | None, str | None] | None:
    # Quoted model string: to '...' or to "..." or to `...`
    m = re.search(r"The user changed setting `Model Selection` from .*? to\s+['\"`]([^'\"`\r\n]+)['\"`]", content)
    if not m:
        # Unquoted: match up to sentence-ending dot (dot followed by space/line-end) or line end
        m = re.search(r"The user changed setting `Model Selection` from .*? to\s+([^\r\n]+?)(?:\.(?:\s|$)|[\r\n]|$)", content)
    if not m:
        m = re.search(r"The user changed setting `Model Selection` from .*? to ([^.\r\n]+)", content)
    if not m:
        return None
    raw_target = m.group(1).strip(" '\"`")
    effort_match = re.search(r"\s*\((High|Medium|Low)\)$", raw_target, re.IGNORECASE)
    if effort_match:
        effort = effort_match.group(1).lower()
        model = raw_target[:effort_match.start()].strip(" '\"`")
    else:
        effort = None
        model = raw_target
    return model, effort


def _resolve_brain_dir(antigravity_home: str | Path | None) -> tuple[Path, Path | None]:
    if antigravity_home is not None:
        root = Path(antigravity_home)
    elif os.environ.get("ANTIGRAVITY_HOME"):
        root = Path(os.environ["ANTIGRAVITY_HOME"])
    else:
        root = Path.home() / ".gemini" / "antigravity"

    if root.name == "brain":
        brain_dir = root
    elif root.is_dir():
        has_direct = False
        try:
            for sub in root.iterdir():
                if sub.is_dir() and (sub / ".system_generated" / "logs" / "transcript_full.jsonl").is_file():
                    has_direct = True
                    break
        except OSError:
            has_direct = False

        brain_dir = root if has_direct else (root / "brain")
    else:
        brain_dir = root / "brain"

    if not brain_dir.is_dir():
        return root, None
    return root, brain_dir


def parse_antigravity_home(
    antigravity_home: str | Path | None = None,
    *,
    since: str | datetime | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Collect host usage events and thread metadata from Antigravity logs."""
    if since is None and "since" in kwargs:
        since = kwargs["since"]

    if since is not None:
        if isinstance(since, datetime):
            require(since.tzinfo is not None, "HOST_USAGE_INPUT", "The since datetime must be timezone-aware.")
            since_utc = since.astimezone(timezone.utc)
        elif isinstance(since, str):
            since_utc = _parse_iso_timestamp(since)
        else:
            raise DomainError("HOST_USAGE_INPUT", f"Unsupported type for since: {type(since).__name__}")
    else:
        since_utc = None

    _root, brain_dir = _resolve_brain_dir(antigravity_home)
    if brain_dir is None:
        return {
            "host": "antigravity",
            "adapter": "antigravity.v1",
            "available": False,
            "scanned_files": 0,
            "threads": {},
            "events": [],
            "skipped": {
                "duplicate_response": 0,
                "invariant_mismatch": 0,
                "before_since": 0,
                "legacy_without_response_usage": 0,
            },
            "cross_check": {
                "checked_threads": 0,
                "mismatches": [],
            },
            "latest_rate_limits": None,
        }

    conv_dirs = [d for d in brain_dir.iterdir() if d.is_dir()]
    conv_dirs.sort(key=lambda d: d.name)

    threads: dict[str, dict[str, Any]] = {}
    events: list[tuple[datetime, dict[str, Any]]] = []
    scanned_files = 0
    skipped = {
        "duplicate_response": 0,
        "invariant_mismatch": 0,
        "before_since": 0,
        "legacy_without_response_usage": 0,
    }

    fallback_source2: dict[str, tuple[str, str]] = {}
    fallback_source3: dict[str, str] = {}

    for conv_dir in conv_dirs:
        conv_id = conv_dir.name
        transcript_path = conv_dir / ".system_generated" / "logs" / "transcript_full.jsonl"
        if not transcript_path.is_file():
            continue

        scanned_files += 1

        parent_thread_id: str | None = None
        thread_role: str = "user"
        agent_path: str | None = None

        messages_dir = conv_dir / ".system_generated" / "messages"
        if messages_dir.is_dir():
            for msg_path in sorted(messages_dir.glob("*.json")):
                if msg_path.name == "read.json":
                    continue
                try:
                    with msg_path.open("r", encoding="utf-8") as f:
                        msg = json.load(f)
                except Exception:
                    continue
                if not isinstance(msg, dict):
                    continue
                if msg.get("recipient") != conv_id:
                    continue
                source_meta = msg.get("sourceMetadata")
                if not isinstance(source_meta, dict):
                    continue
                tool_meta = source_meta.get("tool")
                if not isinstance(tool_meta, dict):
                    continue
                caller_conv_id = tool_meta.get("conversationId")
                if isinstance(caller_conv_id, str) and caller_conv_id.strip() and caller_conv_id.strip() != conv_id:
                    parent_thread_id = caller_conv_id.strip()
                    tcall = tool_meta.get("toolCall")
                    tcall_name = tcall.get("name") if isinstance(tcall, dict) else None
                    raw_args = tcall.get("argumentsJson") if isinstance(tcall, dict) else None
                    args_dict = {}
                    if isinstance(raw_args, str):
                        try:
                            parsed = json.loads(raw_args)
                            if isinstance(parsed, dict):
                                args_dict = parsed
                        except Exception:
                            pass
                    elif isinstance(raw_args, dict):
                        args_dict = raw_args

                    if tcall_name == "swarm":
                        thread_role = "swarm_worker"
                        swarm_name = args_dict.get("name")
                        if isinstance(swarm_name, str) and swarm_name.strip():
                            agent_path = f"swarm:{swarm_name.strip()}"
                        else:
                            agent_path = "swarm"
                    elif tcall_name == "invoke_subagent":
                        thread_role = "subagent"
                        role_val = args_dict.get("Role") or args_dict.get("TypeName")
                        if isinstance(role_val, str) and role_val.strip():
                            agent_path = str(role_val).strip()
                        else:
                            agent_path = None
                    else:
                        thread_role = "subagent"
                        agent_path = None
                    break

        current_model: str | None = None
        current_effort: str | None = None
        explicit_instance_paths: set[str] = set()
        committed_receipt_ids: set[str] = set()
        seen_token_steps: set[int] = set()

        with transcript_path.open("r", encoding="utf-8") as f:
            line_no = 0
            for raw_line in f:
                line_no += 1
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    step = json.loads(line)
                except Exception as exc:
                    raise DomainError("HOST_LOG_FORMAT", f"Corrupt JSON at line {line_no} in thread {conv_id}: {exc}") from exc
                require(isinstance(step, dict), "HOST_LOG_FORMAT", f"Line {line_no} in thread {conv_id} is not a JSON object.")
                step_index = step.get("step_index")
                require(type(step_index) is int and step_index >= 0, "HOST_LOG_FORMAT", f"Line {line_no} in thread {conv_id} has invalid step_index: {step_index!r}")
                step_type = step.get("type")
                require(isinstance(step_type, str) and bool(step_type.strip()), "HOST_LOG_FORMAT", f"Line {line_no} in thread {conv_id} has missing or invalid type: {step_type!r}")

                step_source = step.get("source")
                content = step.get("content")

                if step_index == 0 and step_source == "SYSTEM" and step_type == "SYSTEM_MESSAGE":
                    if isinstance(content, str):
                        m = re.search(r"\[Message\]\s+timestamp=\S+\s+sender=([A-Za-z0-9-]+)", content)
                        if m:
                            sender_id = m.group(1).strip()
                            fallback_source3[conv_id] = sender_id

                if (step_source in ("MODEL", None)) and step_type == "GENERIC":
                    content_str = content if isinstance(content, str) else (json.dumps(content) if content is not None else "")
                    if "Created the following subagent:" in content_str:
                        for m in re.finditer(r'"conversationId"\s*:\s*"([A-Za-z0-9_-]+)"', content_str):
                            child_id = m.group(1).strip()
                            if child_id != conv_id:
                                fallback_source2[child_id] = (conv_id, "subagent")

                if isinstance(content, str):
                    if (
                        step_type == "USER_INPUT"
                        or "<USER_SETTINGS_CHANGE>" in content
                        or "The user changed setting `Model Selection`" in content
                    ):
                        m_change = _parse_model_change(content)
                        if m_change is not None:
                            current_model, current_effort = m_change
                elif isinstance(content, list):
                    for item in content:
                        if isinstance(item, str) and (
                            step_type == "USER_INPUT"
                            or "<USER_SETTINGS_CHANGE>" in item
                            or "The user changed setting `Model Selection`" in item
                        ):
                            m_change = _parse_model_change(item)
                            if m_change is not None:
                                current_model, current_effort = m_change
                                break

                tool_calls = step.get("tool_calls")
                if isinstance(tool_calls, list):
                    for tc in tool_calls:
                        if isinstance(tc, dict):
                            tc_name = tc.get("name") or tc.get("tool_name")
                            if tc_name == "run_command":
                                tc_args = tc.get("args") or tc.get("arguments") or {}
                                if isinstance(tc_args, dict):
                                    cmd = tc_args.get("CommandLine")
                                    for inst_p in _extract_instance_paths(cmd):
                                        explicit_instance_paths.add(inst_p)

                if (step_source in ("MODEL", None)) and step_type == "GENERIC":
                    rids = _extract_receipt_ids(content)
                    for rid in rids:
                        committed_receipt_ids.add(rid)

                has_tokens = any(step.get(k) is not None for k in ("input_tokens", "cache_read_tokens", "output_tokens"))
                if has_tokens:
                    status = step.get("status")
                    require(status == "DONE", "HOST_LOG_FORMAT", f"Token-bearing step has non-DONE status: {status!r}")

                    created_at_raw, created_at_utc = _parse_step_created_at(step.get("created_at"))

                    raw_input = step.get("input_tokens")
                    require(type(raw_input) is int and raw_input >= 0, "HOST_LOG_FORMAT", f"input_tokens must be exact non-negative int, got {raw_input!r}")

                    raw_output = step.get("output_tokens")
                    require(type(raw_output) is int and raw_output >= 0, "HOST_LOG_FORMAT", f"output_tokens must be exact non-negative int, got {raw_output!r}")

                    if "cache_read_tokens" not in step:
                        raw_cache_read = 0
                    else:
                        raw_cache_read = step["cache_read_tokens"]
                        require(type(raw_cache_read) is int and raw_cache_read >= 0, "HOST_LOG_FORMAT", f"cache_read_tokens must be exact non-negative int, got {raw_cache_read!r}")

                    if step_index in seen_token_steps:
                        skipped["duplicate_response"] += 1
                        continue
                    seen_token_steps.add(step_index)

                    if since_utc is not None and created_at_utc < since_utc:
                        skipped["before_since"] += 1
                        continue

                    total_input = raw_input + raw_cache_read
                    cached_input = raw_cache_read
                    output_tokens = raw_output

                    event = {
                        "request_id": f"hostusage:antigravity:{conv_id}:{step_index}",
                        "host": "antigravity",
                        "adapter": "antigravity.v1",
                        "thread_id": conv_id,
                        "turn_id": None,
                        "response_id": f"{conv_id}:step:{step_index}",
                        "observed_at": created_at_raw,
                        "input_tokens": total_input,
                        "cached_input_tokens": cached_input,
                        "output_tokens": output_tokens,
                        "reasoning_tokens": None,
                        "model": current_model,
                        "effort": current_effort,
                        "host_usage": {
                            "uncached_input_tokens": raw_input,
                            "step_type": step_type,
                        },
                    }
                    events.append((created_at_utc, event))

        threads[conv_id] = {
            "thread_id": conv_id,
            "host": "antigravity",
            "host_version": None,
            "thread_role": thread_role,
            "parent_thread_id": parent_thread_id,
            "agent_path": agent_path,
            "explicit_instance_paths": sorted(list(explicit_instance_paths)),
            "committed_receipt_ids": sorted(list(committed_receipt_ids)),
        }

    for conv_id, thread_info in threads.items():
        if thread_info["parent_thread_id"] is None:
            if conv_id in fallback_source2:
                p_id, p_role = fallback_source2[conv_id]
                thread_info["parent_thread_id"] = p_id
                thread_info["thread_role"] = p_role
            elif conv_id in fallback_source3:
                s_id = fallback_source3[conv_id]
                if s_id != "user" and s_id != conv_id and (brain_dir / s_id).is_dir():
                    thread_info["parent_thread_id"] = s_id
                    thread_info["thread_role"] = "subagent"

    events.sort(key=lambda item: (item[0], item[1]["request_id"]))
    final_events = [ev for _, ev in events]

    return {
        "host": "antigravity",
        "adapter": "antigravity.v1",
        "available": True,
        "scanned_files": scanned_files,
        "threads": threads,
        "events": final_events,
        "skipped": skipped,
        "cross_check": {
            "checked_threads": 0,
            "mismatches": [],
        },
        "latest_rate_limits": None,
    }


collect_antigravity_usage = parse_antigravity_home
collect_host_usage_antigravity = parse_antigravity_home
collect_host_usage = parse_antigravity_home

__all__ = [
    "parse_antigravity_home",
    "collect_antigravity_usage",
    "collect_host_usage_antigravity",
    "collect_host_usage",
]
