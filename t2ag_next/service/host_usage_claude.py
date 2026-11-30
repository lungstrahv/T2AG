"""Claude Code host usage collector adapter (claude_code.v1)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any

from t2ag_next.core.model import DomainError, require
from t2ag_next.service.host_usage_codex import (
    extract_cli_instance_paths,
    extract_committed_receipt_ids,
    parse_utc_timestamp,
)


def _parse_since_arg(since: str | datetime | None) -> datetime | None:
    if since is None:
        return None
    if isinstance(since, datetime):
        require(
            since.tzinfo is not None and since.utcoffset() is not None,
            "HOST_USAGE_INPUT",
            "The since datetime must be timezone-aware.",
        )
        return since.astimezone(timezone.utc)
    if isinstance(since, str):
        return parse_utc_timestamp(since, code="HOST_USAGE_INPUT")
    raise DomainError("HOST_USAGE_INPUT", f"Unsupported type for since: {type(since).__name__}")


def _resolve_projects_dir(claude_home: str | Path | None) -> Path | None:
    if claude_home is not None:
        root = Path(claude_home)
    elif os.environ.get("CLAUDE_HOME"):
        root = Path(os.environ["CLAUDE_HOME"])
    elif os.environ.get("CLAUDE_CONFIG_DIR"):
        root = Path(os.environ["CLAUDE_CONFIG_DIR"])
    else:
        root = Path.home() / ".claude" / "projects"

    if not root.is_dir():
        return None
    if root.name != "projects" and (root / "projects").is_dir():
        return root / "projects"
    return root


def _iter_string_leaves(value: Any):
    """Yield string fragments inside nested JSON structures without mutating inputs."""
    if isinstance(value, str):
        if value:
            yield value
    elif isinstance(value, list):
        for item in value:
            yield from _iter_string_leaves(item)
    elif isinstance(value, dict):
        for v in value.values():
            yield from _iter_string_leaves(v)


def _extract_receipts_from_value(value: Any, out: list[str]) -> None:
    if isinstance(value, dict):
        try:
            for rid in extract_committed_receipt_ids(json.dumps(value)):
                if rid not in out:
                    out.append(rid)
        except Exception:
            pass
    for text in _iter_string_leaves(value):
        for rid in extract_committed_receipt_ids(text):
            if rid not in out:
                out.append(rid)


def _extract_instances_from_value(value: Any, out: list[str]) -> None:
    for text in _iter_string_leaves(value):
        for p in extract_cli_instance_paths(text):
            if p not in out:
                out.append(p)


def _read_non_neg_int(usage: dict[str, Any], key: str, *, required: bool, context: str) -> int:
    if key not in usage:
        if required:
            raise DomainError("HOST_LOG_FORMAT", f"Claude usage missing required field {key} in {context}.")
        return 0
    val = usage[key]
    if type(val) is not int or val < 0:
        raise DomainError("HOST_LOG_FORMAT", f"Claude usage field {key} must be non-negative int in {context}.")
    return val


def _read_agent_meta(jsonl_path: Path) -> str | None:
    """Read safe agentType from sibling *.meta.json without leaking prompt/description."""
    meta_path = jsonl_path.with_suffix(".meta.json")
    if not meta_path.is_file():
        return None
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    agent_type = data.get("agentType")
    if isinstance(agent_type, str) and agent_type.strip():
        return agent_type.strip()
    return None


def _empty_result(*, available: bool, scanned_files: int = 0) -> dict[str, Any]:
    return {
        "host": "claude",
        "adapter": "claude_code.v1",
        "collector": "claude_code.v1",
        "available": available,
        "scanned_files": scanned_files,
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


def _winner_key(candidate: dict[str, Any]) -> tuple[int, int, int, datetime, int]:
    return (
        1 if candidate["has_stop_reason"] else 0,
        candidate["output_tokens"],
        candidate["input_tokens"],
        candidate["utc_dt"],
        candidate["seq"],
    )


def parse_claude_home(
    claude_home: str | Path | None = None,
    *,
    since: str | datetime | None = None,
) -> dict[str, Any]:
    """Parse Claude Code session JSONL logs into host usage contracts."""
    since_utc = _parse_since_arg(since)
    scan_dir = _resolve_projects_dir(claude_home)
    if scan_dir is None:
        return _empty_result(available=False)

    files = sorted(scan_dir.rglob("*.jsonl"))
    threads: dict[str, dict[str, Any]] = {}
    uuid_to_thread: dict[str, str] = {}
    thread_uuids: dict[str, set[str]] = {}
    thread_parent_uuids: dict[str, list[str]] = {}

    # message.id -> best candidate dict (for streaming deduplication)
    best_by_message_id: dict[str, dict[str, Any]] = {}
    skipped = {
        "duplicate_response": 0,
        "invariant_mismatch": 0,
        "before_since": 0,
        "legacy_without_response_usage": 0,
    }
    seq_counter = 0

    def _ensure_thread(
        thread_id: str,
        *,
        host_version: str | None = None,
        thread_role: str = "user",
        parent_thread_id: str | None = None,
        agent_path: str | None = None,
    ) -> dict[str, Any]:
        if thread_id not in threads:
            threads[thread_id] = {
                "thread_id": thread_id,
                "host": "claude",
                "host_version": host_version,
                "thread_role": thread_role,
                "parent_thread_id": parent_thread_id,
                "agent_path": agent_path,
                "explicit_instance_paths": [],
                "committed_receipt_ids": [],
            }
        else:
            t = threads[thread_id]
            if t["host_version"] is None and host_version is not None:
                t["host_version"] = host_version
            if t["parent_thread_id"] is None and parent_thread_id is not None and parent_thread_id != thread_id:
                t["parent_thread_id"] = parent_thread_id
                t["thread_role"] = thread_role
            if t["agent_path"] is None and agent_path is not None:
                t["agent_path"] = agent_path
        return threads[thread_id]

    for file_path in files:
        try:
            raw_text = file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError as err:
            raise DomainError("HOST_LOG_FORMAT", f"File {file_path.name} is not valid UTF-8.") from err

        is_agent_file = file_path.name.startswith("agent-") or "subagents" in file_path.parts
        file_meta_agent_type = _read_agent_meta(file_path) if is_agent_file else None
        file_agent_id_hint = file_path.stem[len("agent-"):] if file_path.name.startswith("agent-") else None

        parsed_rows: list[tuple[int, dict[str, Any]]] = []
        file_session_id: str | None = None
        for line_idx, raw_line in enumerate(raw_text.splitlines(), start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except Exception as err:
                raise DomainError("HOST_LOG_FORMAT", f"Malformed JSON on line {line_idx} of {file_path.name}") from err
            if not isinstance(obj, dict):
                raise DomainError("HOST_LOG_FORMAT", f"Line {line_idx} of {file_path.name} is not a JSON object")
            parsed_rows.append((line_idx, obj))
            sid = obj.get("sessionId")
            if isinstance(sid, str) and sid.strip() and file_session_id is None:
                file_session_id = sid.strip()

        latest_effort: str | None = None

        for line_idx, obj in parsed_rows:
            rec_type = obj.get("type")
            raw_sid = obj.get("sessionId")
            session_id = raw_sid.strip() if isinstance(raw_sid, str) and raw_sid.strip() else file_session_id
            raw_agent_id = obj.get("agentId")
            agent_id = raw_agent_id.strip() if isinstance(raw_agent_id, str) and raw_agent_id.strip() else None
            is_sidechain = obj.get("isSidechain") is True

            raw_version = obj.get("version")
            host_version = raw_version.strip() if isinstance(raw_version, str) and raw_version.strip() else None

            raw_effort = obj.get("perTurnEffort") or obj.get("effort")
            if isinstance(raw_effort, str) and raw_effort.strip():
                latest_effort = raw_effort.strip()

            # Determine thread identity and parent linkage
            thread_id: str | None = None
            parent_thread_id: str | None = None
            thread_role = "user"
            agent_path: str | None = None

            if agent_id and (is_sidechain or is_agent_file or (session_id and agent_id != session_id)):
                if session_id:
                    thread_id = f"{session_id}:agent:{agent_id}"
                    parent_thread_id = session_id
                else:
                    thread_id = agent_id
                thread_role = "subagent"
                agent_path = file_meta_agent_type
                if not agent_path:
                    attr_agent = obj.get("attributionAgent")
                    if isinstance(attr_agent, str) and attr_agent.strip():
                        agent_path = attr_agent.strip()
            elif is_sidechain:
                if is_agent_file and file_agent_id_hint and session_id:
                    thread_id = f"{session_id}:agent:{file_agent_id_hint}"
                    parent_thread_id = session_id
                    agent_path = file_meta_agent_type
                elif session_id:
                    thread_id = f"{session_id}:sidechain"
                    parent_thread_id = session_id
                else:
                    thread_id = file_path.stem
                thread_role = "subagent"
            elif session_id:
                thread_id = session_id
                if is_agent_file:
                    thread_role = "subagent"
                    agent_path = file_meta_agent_type
            elif rec_type in ("assistant", "user"):
                raise DomainError(
                    "HOST_LOG_FORMAT",
                    f"Claude record missing sessionId on line {line_idx} of {file_path.name}",
                )

            if thread_id is None:
                continue

            thread = _ensure_thread(
                thread_id,
                host_version=host_version,
                thread_role=thread_role,
                parent_thread_id=parent_thread_id,
                agent_path=agent_path,
            )

            # Track uuid -> thread_id and parentUuid edges for cross-file subagent chain resolution
            rec_uuid = obj.get("uuid")
            if isinstance(rec_uuid, str) and rec_uuid.strip():
                u = rec_uuid.strip()
                uuid_to_thread.setdefault(u, thread_id)
                thread_uuids.setdefault(thread_id, set()).add(u)

            rec_parent_uuid = obj.get("parentUuid")
            if isinstance(rec_parent_uuid, str) and rec_parent_uuid.strip():
                thread_parent_uuids.setdefault(thread_id, []).append(rec_parent_uuid.strip())

            # Extract --instance (M1) and committed request_id (M2) from user/assistant messages
            if rec_type in ("assistant", "user"):
                msg = obj.get("message")
                if isinstance(msg, dict):
                    content = msg.get("content")
                    if isinstance(content, str):
                        _extract_instances_from_value(content, thread["explicit_instance_paths"])
                        _extract_receipts_from_value(content, thread["committed_receipt_ids"])
                    elif isinstance(content, list):
                        for block in content:
                            if not isinstance(block, dict):
                                if isinstance(block, str):
                                    _extract_instances_from_value(block, thread["explicit_instance_paths"])
                                    _extract_receipts_from_value(block, thread["committed_receipt_ids"])
                                continue
                            b_type = block.get("type")
                            if b_type == "tool_use":
                                _extract_instances_from_value(block.get("input"), thread["explicit_instance_paths"])
                                _extract_receipts_from_value(block.get("input"), thread["committed_receipt_ids"])
                            elif b_type == "tool_result":
                                _extract_instances_from_value(block.get("content"), thread["explicit_instance_paths"])
                                _extract_receipts_from_value(block.get("content"), thread["committed_receipt_ids"])
                            elif b_type == "text":
                                txt = block.get("text")
                                _extract_instances_from_value(txt, thread["explicit_instance_paths"])
                                _extract_receipts_from_value(txt, thread["committed_receipt_ids"])

                tool_use_result = obj.get("toolUseResult")
                if tool_use_result is not None:
                    _extract_instances_from_value(tool_use_result, thread["explicit_instance_paths"])
                    _extract_receipts_from_value(tool_use_result, thread["committed_receipt_ids"])

            # Extract usage from assistant messages
            if rec_type == "assistant":
                msg = obj.get("message")
                if not isinstance(msg, dict):
                    continue
                usage = msg.get("usage")
                if usage is None:
                    continue
                if not isinstance(usage, dict):
                    raise DomainError(
                        "HOST_LOG_FORMAT",
                        f"Assistant message usage must be an object on line {line_idx} of {file_path.name}",
                    )

                ctx = f"line {line_idx} of {file_path.name}"
                ts = obj.get("timestamp")
                dt = parse_utc_timestamp(ts, code="HOST_LOG_FORMAT")

                msg_id = msg.get("id")
                if not isinstance(msg_id, str) or not msg_id.strip():
                    raise DomainError(
                        "HOST_LOG_FORMAT",
                        f"Assistant message with usage missing message.id on {ctx}",
                    )
                msg_id = msg_id.strip()

                uncached_inp = _read_non_neg_int(usage, "input_tokens", required=True, context=ctx)
                cache_read = _read_non_neg_int(usage, "cache_read_input_tokens", required=False, context=ctx)
                cache_create = _read_non_neg_int(usage, "cache_creation_input_tokens", required=False, context=ctx)
                output_tok = _read_non_neg_int(usage, "output_tokens", required=True, context=ctx)

                total_input = uncached_inp + cache_read + cache_create

                model = msg.get("model")
                ev_model = model.strip() if isinstance(model, str) and model.strip() else None
                ev_effort = (
                    raw_effort.strip()
                    if isinstance(raw_effort, str) and raw_effort.strip()
                    else latest_effort
                )
                prompt_id = obj.get("promptId")
                turn_id = prompt_id.strip() if isinstance(prompt_id, str) and prompt_id.strip() else None

                stop_reason = msg.get("stop_reason")
                has_stop_reason = isinstance(stop_reason, str) and bool(stop_reason.strip())

                seq_counter += 1
                candidate = {
                    "request_id": f"hostusage:claude:{msg_id}",
                    "host": "claude",
                    "adapter": "claude_code.v1",
                    "thread_id": thread_id,
                    "turn_id": turn_id,
                    "response_id": msg_id,
                    "observed_at": str(ts).strip(),
                    "input_tokens": total_input,
                    "cached_input_tokens": cache_read,
                    "output_tokens": output_tok,
                    "reasoning_tokens": None,
                    "model": ev_model,
                    "effort": ev_effort,
                    "host_usage": {
                        "uncached_input_tokens": uncached_inp,
                        "cache_creation_input_tokens": cache_create,
                    },
                    "utc_dt": dt,
                    "has_stop_reason": has_stop_reason,
                    "seq": seq_counter,
                }

                if msg_id in best_by_message_id:
                    skipped["duplicate_response"] += 1
                    if _winner_key(candidate) > _winner_key(best_by_message_id[msg_id]):
                        best_by_message_id[msg_id] = candidate
                else:
                    best_by_message_id[msg_id] = candidate

    # Fallback parent resolution via cross-thread parentUuid -> uuid
    for tid, thread in threads.items():
        if thread["parent_thread_id"] is not None:
            continue
        own_uuids = thread_uuids.get(tid, set())
        for p_uuid in thread_parent_uuids.get(tid, ()):
            if p_uuid in own_uuids:
                continue
            owner = uuid_to_thread.get(p_uuid)
            if owner and owner != tid:
                thread["parent_thread_id"] = owner
                if thread["thread_role"] == "user":
                    thread["thread_role"] = "subagent"
                break

    # Apply --since filter after streaming deduplication and sort chronologically
    surviving: list[dict[str, Any]] = []
    for cand in best_by_message_id.values():
        if since_utc is not None and cand["utc_dt"] < since_utc:
            skipped["before_since"] += 1
            continue
        surviving.append(cand)

    surviving.sort(key=lambda item: (item["utc_dt"], item["request_id"]))

    events: list[dict[str, Any]] = []
    for cand in surviving:
        events.append({
            "request_id": cand["request_id"],
            "host": cand["host"],
            "adapter": cand["adapter"],
            "thread_id": cand["thread_id"],
            "turn_id": cand["turn_id"],
            "response_id": cand["response_id"],
            "observed_at": cand["observed_at"],
            "input_tokens": cand["input_tokens"],
            "cached_input_tokens": cand["cached_input_tokens"],
            "output_tokens": cand["output_tokens"],
            "reasoning_tokens": cand["reasoning_tokens"],
            "model": cand["model"],
            "effort": cand["effort"],
            "host_usage": cand["host_usage"],
        })

    return {
        "host": "claude",
        "adapter": "claude_code.v1",
        "collector": "claude_code.v1",
        "available": True,
        "scanned_files": len(files),
        "threads": threads,
        "events": events,
        "skipped": skipped,
        "cross_check": {
            "checked_threads": 0,
            "mismatches": [],
        },
        "latest_rate_limits": None,
    }


collect_claude_usage = parse_claude_home
collect_host_usage_claude = parse_claude_home

__all__ = [
    "parse_claude_home",
    "collect_claude_usage",
    "collect_host_usage_claude",
]
