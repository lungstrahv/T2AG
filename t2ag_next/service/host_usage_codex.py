"""Codex host usage log adapter and reader."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from typing import Any

from t2ag_next.core.model import DomainError, require


_T2AG_CMD_PATTERN = re.compile(r"(?:-m\s+t2ag_next|\bt2ag-next)\b")
_INSTANCE_TOKEN_PATTERN = re.compile(
    r"""--instance(?:\s+|=)(?:(?P<q2>\\+["'])(?P<v2>.*?)(?P=q2)|(?P<q1>["'])(?P<v1>.*?)(?P=q1)|(?P<v3>[^\s"';]+))"""
)


def parse_utc_timestamp(value: Any, code: str = "HOST_LOG_FORMAT") -> datetime:
    """Parse an ISO-8601 string with mandatory timezone offset into UTC datetime."""
    if not isinstance(value, str) or not value.strip():
        if code == "HOST_USAGE_INPUT":
            raise DomainError("HOST_USAGE_INPUT", "Timestamp must be a non-empty string.")
        raise DomainError("HOST_LOG_FORMAT", "Timestamp must be a non-empty string.")

    raw = value.strip()
    norm = raw
    if norm.endswith("Z") or norm.endswith("z"):
        norm = norm[:-1] + "+00:00"

    try:
        dt = datetime.fromisoformat(norm)
    except (ValueError, TypeError) as err:
        if code == "HOST_USAGE_INPUT":
            raise DomainError("HOST_USAGE_INPUT", f"Invalid ISO-8601 timestamp: {raw!r}") from err
        raise DomainError("HOST_LOG_FORMAT", f"Invalid ISO-8601 timestamp: {raw!r}") from err

    if dt.tzinfo is None or dt.utcoffset() is None:
        if code == "HOST_USAGE_INPUT":
            raise DomainError("HOST_USAGE_INPUT", f"Timestamp must have timezone offset: {raw!r}")
        raise DomainError("HOST_LOG_FORMAT", f"Timestamp must have timezone offset: {raw!r}")

    return dt.astimezone(timezone.utc)


def extract_cli_instance_paths(text: str) -> list[str]:
    """Extract --instance path tokens ONLY when command text matches t2ag-next."""
    if not isinstance(text, str) or not text.strip():
        return []
    if not _T2AG_CMD_PATTERN.search(text):
        return []

    results: list[str] = []
    for match in _INSTANCE_TOKEN_PATTERN.finditer(text):
        val = match.group("v2") or match.group("v1") or match.group("v3")
        if val is None:
            continue
        # Unescape escaped backslashes (\\\\ -> \, \\ -> \) and quotes
        while r"\\" in val:
            val = val.replace(r"\\", "\\")
        val = val.replace(r'\"', '"').replace(r"\'", "'").strip()
        if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            val = val[1:-1].strip()
        if val and val not in results:
            results.append(val)
    return results


def extract_committed_receipt_ids(text: str) -> list[str]:
    """Extract request_id ONLY when JSON object contains persistence=committed or replayed=true."""
    if not isinstance(text, str) or not text.strip():
        return []

    results: list[str] = []

    def _check_dict(d: Any) -> None:
        if not isinstance(d, dict):
            return
        persistence = d.get("persistence")
        replayed = d.get("replayed")
        is_committed = (persistence == "committed") or (replayed is True)
        req_id = d.get("request_id")
        if is_committed and isinstance(req_id, str) and req_id.strip():
            rid = req_id.strip()
            if rid not in results:
                results.append(rid)

    # 1. Whole text parse
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            _check_dict(parsed)
        elif isinstance(parsed, list):
            for item in parsed:
                _check_dict(item)
    except Exception:
        pass

    # 2. Line by line parse
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
            if isinstance(parsed, dict):
                _check_dict(parsed)
            elif isinstance(parsed, list):
                for item in parsed:
                    _check_dict(item)
        except Exception:
            pass

    # 3. Balanced brace JSON object scanner
    def _scan_json_blocks(s: str):
        depth = 0
        start = -1
        in_str = False
        escape = False
        for i, ch in enumerate(s):
            if in_str:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == '{':
                    if depth == 0:
                        start = i
                    depth += 1
                elif ch == '}':
                    if depth > 0:
                        depth -= 1
                        if depth == 0 and start != -1:
                            yield s[start:i + 1]
                            start = -1

    for block in _scan_json_blocks(text):
        try:
            parsed = json.loads(block)
            _check_dict(parsed)
        except Exception:
            m_req = re.search(r'"request_id"\s*:\s*"([^"]+)"', block)
            if m_req:
                m_pers = re.search(r'"persistence"\s*:\s*"committed"', block)
                m_rep = re.search(r'"replayed"\s*:\s*true\b', block)
                if m_pers or m_rep:
                    rid = m_req.group(1).strip()
                    if rid and rid not in results:
                        results.append(rid)

    return results


def _sanitize_window(w: Any) -> dict[str, Any] | None:
    if not isinstance(w, dict):
        return None
    return {
        "used_percent": w.get("used_percent"),
        "window_minutes": w.get("window_minutes"),
        "resets_at": w.get("resets_at"),
    }


def parse_codex_home(codex_home: str | Path | None = None, *, since: str | None = None) -> dict:
    """Parse Codex session rollout logs into host usage contracts."""
    since_utc: datetime | None = None
    if since is not None:
        since_utc = parse_utc_timestamp(since, code="HOST_USAGE_INPUT")

    if codex_home is not None:
        root = Path(codex_home)
    elif os.environ.get("CODEX_HOME"):
        root = Path(os.environ["CODEX_HOME"])
    else:
        root = Path.home() / ".codex"

    sessions_dir = root if root.name == "sessions" else root / "sessions"
    if not sessions_dir.is_dir():
        return {
            "host": "codex",
            "adapter": "codex.v1",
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

    files = sorted(sessions_dir.rglob("rollout-*.jsonl"))

    threads: dict[str, dict] = {}
    events: list[dict] = []
    skipped = {
        "duplicate_response": 0,
        "invariant_mismatch": 0,
        "before_since": 0,
        "legacy_without_response_usage": 0,
    }
    cross_check = {
        "checked_threads": 0,
        "mismatches": [],
    }
    latest_rate_limits: dict | None = None
    latest_rate_limits_dt: datetime | None = None
    global_seen_response_ids: set[str] = set()

    for file_path in files:
        try:
            with file_path.open("r", encoding="utf-8") as f:
                lines = f.readlines()
        except UnicodeDecodeError as err:
            raise DomainError("HOST_LOG_FORMAT", f"File {file_path.name} is not valid UTF-8.") from err

        first_non_empty = None
        for line_idx, line in enumerate(lines, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except Exception as err:
                raise DomainError("HOST_LOG_FORMAT", f"Malformed JSON on line {line_idx} of {file_path.name}") from err
            if not isinstance(obj, dict):
                raise DomainError("HOST_LOG_FORMAT", f"Line {line_idx} of {file_path.name} is not a JSON object")
            first_non_empty = (line_idx, obj)
            break

        if first_non_empty is None:
            raise DomainError("HOST_LOG_FORMAT", f"File {file_path.name} is empty or has no session_meta")

        meta_line_idx, meta_obj = first_non_empty
        if meta_obj.get("type") != "session_meta":
            raise DomainError("HOST_LOG_FORMAT", f"First line of {file_path.name} is not session_meta")

        meta_payload = meta_obj.get("payload")
        if not isinstance(meta_payload, dict):
            raise DomainError("HOST_LOG_FORMAT", f"session_meta missing payload dict in {file_path.name}")

        thread_id = meta_payload.get("id")
        if not isinstance(thread_id, str) or not thread_id.strip():
            raise DomainError("HOST_LOG_FORMAT", f"session_meta payload missing valid id in {file_path.name}")
        thread_id = thread_id.strip()

        host_version = meta_payload.get("cli_version")
        if not isinstance(host_version, str) or not host_version.strip():
            host_version = None
        else:
            host_version = host_version.strip()

        thread_role = meta_payload.get("thread_source")
        if not isinstance(thread_role, str) or not thread_role.strip():
            thread_role = "user"
        else:
            thread_role = thread_role.strip()

        parent_thread_id = meta_payload.get("parent_thread_id") or meta_payload.get("forked_from_id")
        if not parent_thread_id:
            src = meta_payload.get("source")
            if isinstance(src, dict):
                sub = src.get("subagent")
                if isinstance(sub, dict):
                    th_spawn = sub.get("thread_spawn")
                    if isinstance(th_spawn, dict):
                        parent_thread_id = th_spawn.get("parent_thread_id")
                elif isinstance(src.get("thread_spawn"), dict):
                    parent_thread_id = src["thread_spawn"].get("parent_thread_id")
        if not isinstance(parent_thread_id, str) or not parent_thread_id.strip() or parent_thread_id.strip() == thread_id:
            parent_thread_id = None
        else:
            parent_thread_id = parent_thread_id.strip()

        agent_path = meta_payload.get("agent_path")
        if not agent_path:
            src = meta_payload.get("source")
            if isinstance(src, dict):
                agent_path = src.get("agent_path")
                if not agent_path:
                    sub = src.get("subagent")
                    if isinstance(sub, dict):
                        agent_path = sub.get("agent_path")
                        if not agent_path:
                            th_spawn = sub.get("thread_spawn")
                            if isinstance(th_spawn, dict):
                                agent_path = th_spawn.get("agent_path")
                    elif isinstance(src.get("thread_spawn"), dict):
                        agent_path = src["thread_spawn"].get("agent_path")
        if not isinstance(agent_path, str) or not agent_path.strip():
            agent_path = None
        else:
            agent_path = agent_path.strip()

        if thread_id not in threads:
            threads[thread_id] = {
                "thread_id": thread_id,
                "host": "codex",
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
            if t["parent_thread_id"] is None and parent_thread_id is not None:
                t["parent_thread_id"] = parent_thread_id
            if t["agent_path"] is None and agent_path is not None:
                t["agent_path"] = agent_path

        turn_context: dict[str, tuple[str | None, str | None]] = {}
        latest_model_effort: tuple[str | None, str | None] = (None, None)
        file_valid_records: list[dict] = []
        file_seen_response_ids: set[str] = set()
        file_token_usage_records_count = 0
        file_had_token_count_with_info = False

        for line_idx, line in enumerate(lines, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            if line_idx == meta_line_idx:
                continue
            try:
                obj = json.loads(stripped)
            except Exception as err:
                raise DomainError("HOST_LOG_FORMAT", f"Malformed JSON on line {line_idx} of {file_path.name}") from err
            if not isinstance(obj, dict):
                raise DomainError("HOST_LOG_FORMAT", f"Line {line_idx} of {file_path.name} is not a JSON object")

            ev_type = obj.get("type")
            payload = obj.get("payload")

            # Turn context tracking
            p_dict = payload if isinstance(payload, dict) else {}
            p_type = p_dict.get("type") if isinstance(payload, dict) else None
            m = p_dict.get("model") or p_dict.get("model_name") or obj.get("model")
            e = p_dict.get("effort") or p_dict.get("reasoning_effort") or obj.get("effort")
            tid = p_dict.get("turn_id") or obj.get("turn_id")
            if m is not None or e is not None:
                m_str = str(m).strip() if (isinstance(m, str) and m.strip()) else None
                e_str = str(e).strip() if (isinstance(e, str) and e.strip()) else None
                if isinstance(tid, str) and tid.strip():
                    prev_m, prev_e = turn_context.get(tid.strip(), (None, None))
                    turn_context[tid.strip()] = (m_str or prev_m, e_str or prev_e)
                prev_lm, prev_le = latest_model_effort
                latest_model_effort = (m_str or prev_lm, e_str or prev_le)

            if ev_type == "token_usage_record":
                file_token_usage_records_count += 1
                ts = obj.get("timestamp")
                dt = parse_utc_timestamp(ts, code="HOST_LOG_FORMAT")

                if not isinstance(payload, dict):
                    raise DomainError("HOST_LOG_FORMAT", f"token_usage_record missing payload dict on line {line_idx} of {file_path.name}")

                response_id = payload.get("response_id")
                if not isinstance(response_id, str) or not response_id.strip():
                    raise DomainError("HOST_LOG_FORMAT", f"token_usage_record missing response_id on line {line_idx} of {file_path.name}")
                response_id = response_id.strip()

                usage = payload.get("usage")
                if not isinstance(usage, dict):
                    raise DomainError("HOST_LOG_FORMAT", f"token_usage_record missing usage dict on line {line_idx} of {file_path.name}")

                for req_f in ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens", "total_tokens"):
                    v = usage.get(req_f)
                    if type(v) is not int or v < 0:
                        raise DomainError("HOST_LOG_FORMAT", f"Usage field {req_f} must be non-negative int on line {line_idx} of {file_path.name}")

                cw = usage.get("cache_write_input_tokens")
                if cw is not None:
                    if type(cw) is not int or cw < 0:
                        raise DomainError("HOST_LOG_FORMAT", f"Usage cache_write_input_tokens must be non-negative int on line {line_idx} of {file_path.name}")
                    cache_write = cw
                else:
                    cache_write = 0

                inp = usage["input_tokens"]
                cached = usage["cached_input_tokens"]
                out = usage["output_tokens"]
                reasoning = usage["reasoning_output_tokens"]
                total = usage["total_tokens"]

                # Numeric invariants
                if (total != inp + out) or (cached > inp) or (reasoning > out):
                    skipped["invariant_mismatch"] += 1
                    continue

                # Within-file dedup
                if response_id in file_seen_response_ids:
                    skipped["duplicate_response"] += 1
                    continue
                file_seen_response_ids.add(response_id)
                file_valid_records.append(obj)

                # Global dedup
                if response_id in global_seen_response_ids:
                    skipped["duplicate_response"] += 1
                    continue
                global_seen_response_ids.add(response_id)

                # Filter --since
                if since_utc is not None and dt < since_utc:
                    skipped["before_since"] += 1
                    continue

                rec_turn_id = obj.get("turn_id") or payload.get("turn_id")
                if isinstance(rec_turn_id, str) and rec_turn_id.strip():
                    rec_turn_id = rec_turn_id.strip()
                else:
                    rec_turn_id = None

                rec_model = payload.get("model") or payload.get("model_name") or obj.get("model")
                rec_effort = payload.get("effort") or payload.get("reasoning_effort") or obj.get("effort")
                ev_model = str(rec_model).strip() if (isinstance(rec_model, str) and rec_model.strip()) else None
                ev_effort = str(rec_effort).strip() if (isinstance(rec_effort, str) and rec_effort.strip()) else None

                if ev_model is None or ev_effort is None:
                    if rec_turn_id and rec_turn_id in turn_context:
                        ctx_m, ctx_e = turn_context[rec_turn_id]
                        if ev_model is None:
                            ev_model = ctx_m
                        if ev_effort is None:
                            ev_effort = ctx_e
                if ev_model is None or ev_effort is None:
                    ctx_m, ctx_e = latest_model_effort
                    if ev_model is None:
                        ev_model = ctx_m
                    if ev_effort is None:
                        ev_effort = ctx_e

                event_dict = {
                    "request_id": f"hostusage:codex:{response_id}",
                    "host": "codex",
                    "adapter": "codex.v1",
                    "thread_id": thread_id,
                    "turn_id": rec_turn_id,
                    "response_id": response_id,
                    "observed_at": str(ts).strip(),
                    "input_tokens": inp,
                    "cached_input_tokens": cached,
                    "output_tokens": out,
                    "reasoning_tokens": reasoning,
                    "model": ev_model,
                    "effort": ev_effort,
                    "host_usage": {"cache_write_input_tokens": cache_write},
                    "_utc_dt": dt,
                }
                events.append(event_dict)

            elif ev_type == "event_msg" and isinstance(payload, dict):
                rl = payload.get("rate_limits")
                if isinstance(rl, dict):
                    ts = obj.get("timestamp") or payload.get("timestamp")
                    if ts:
                        try:
                            rl_dt = parse_utc_timestamp(ts, code="HOST_LOG_FORMAT")
                            if latest_rate_limits_dt is None or rl_dt >= latest_rate_limits_dt:
                                latest_rate_limits_dt = rl_dt
                                latest_rate_limits = {
                                    "observed_at": str(ts).strip(),
                                    "limit_id": str(rl.get("limit_id")) if rl.get("limit_id") is not None else None,
                                    "primary": _sanitize_window(rl.get("primary")),
                                    "secondary": _sanitize_window(rl.get("secondary")),
                                }
                        except DomainError:
                            pass

                if p_type == "token_count":
                    info = payload.get("info")
                    if info:
                        file_had_token_count_with_info = True

                elif p_type == "item_completed":
                    item = payload.get("item")
                    if isinstance(item, dict) and item.get("type") == "CommandExecution":
                        cmd = item.get("command")
                        candidates = []
                        if isinstance(cmd, str):
                            candidates.append(cmd)
                        elif isinstance(cmd, list) and cmd:
                            candidates.append(str(cmd[-1]))
                            candidates.append(" ".join(str(c) for c in cmd))
                        for c in candidates:
                            for p in extract_cli_instance_paths(c):
                                if p not in threads[thread_id]["explicit_instance_paths"]:
                                    threads[thread_id]["explicit_instance_paths"].append(p)

                        agg_out = item.get("aggregated_output")
                        if isinstance(agg_out, str):
                            for rid in extract_committed_receipt_ids(agg_out):
                                if rid not in threads[thread_id]["committed_receipt_ids"]:
                                    threads[thread_id]["committed_receipt_ids"].append(rid)

            elif ev_type == "response_item" and isinstance(payload, dict):
                if p_type in ("function_call", "custom_tool_call"):
                    args = payload.get("arguments")
                    inp = payload.get("input")
                    for cand in (args, inp):
                        if isinstance(cand, str):
                            for p in extract_cli_instance_paths(cand):
                                if p not in threads[thread_id]["explicit_instance_paths"]:
                                    threads[thread_id]["explicit_instance_paths"].append(p)
                        elif isinstance(cand, dict):
                            for val in cand.values():
                                if isinstance(val, str):
                                    for p in extract_cli_instance_paths(val):
                                        if p not in threads[thread_id]["explicit_instance_paths"]:
                                            threads[thread_id]["explicit_instance_paths"].append(p)
                            try:
                                for p in extract_cli_instance_paths(json.dumps(cand)):
                                    if p not in threads[thread_id]["explicit_instance_paths"]:
                                        threads[thread_id]["explicit_instance_paths"].append(p)
                            except Exception:
                                pass
                elif p_type in ("function_call_output", "custom_tool_call_output"):
                    out = payload.get("output")
                    if isinstance(out, str):
                        for rid in extract_committed_receipt_ids(out):
                            if rid not in threads[thread_id]["committed_receipt_ids"]:
                                threads[thread_id]["committed_receipt_ids"].append(rid)
                    elif isinstance(out, (dict, list)):
                        try:
                            for rid in extract_committed_receipt_ids(json.dumps(out)):
                                if rid not in threads[thread_id]["committed_receipt_ids"]:
                                    threads[thread_id]["committed_receipt_ids"].append(rid)
                        except Exception:
                            pass

        if file_had_token_count_with_info and file_token_usage_records_count == 0:
            skipped["legacy_without_response_usage"] += 1

        if file_valid_records:
            last_rec = file_valid_records[-1]
            last_p = last_rec.get("payload", {})
            ttu = last_p.get("thread_token_usage") or last_rec.get("thread_token_usage")
            if isinstance(ttu, dict) and type(ttu.get("input_tokens")) is int and type(ttu.get("output_tokens")) is int:
                cross_check["checked_threads"] += 1
                sum_inp = sum(r["payload"]["usage"]["input_tokens"] for r in file_valid_records)
                sum_out = sum(r["payload"]["usage"]["output_tokens"] for r in file_valid_records)
                sum_tot = sum(r["payload"]["usage"]["total_tokens"] for r in file_valid_records)

                rep_inp = ttu["input_tokens"]
                rep_out = ttu["output_tokens"]
                rep_tot = ttu["total_tokens"] if type(ttu.get("total_tokens")) is int else (rep_inp + rep_out)

                if sum_inp != rep_inp or sum_out != rep_out or sum_tot != rep_tot:
                    cross_check["mismatches"].append({
                        "thread_id": thread_id,
                        "summed": {"input_tokens": sum_inp, "output_tokens": sum_out, "total_tokens": sum_tot},
                        "reported": {"input_tokens": rep_inp, "output_tokens": rep_out, "total_tokens": rep_tot},
                        "delta": {"input_tokens": sum_inp - rep_inp, "output_tokens": sum_out - rep_out, "total_tokens": sum_tot - rep_tot},
                    })

    # Sort events chronologically by observed_at_utc, then request_id
    events.sort(key=lambda ev: (ev["_utc_dt"], ev["request_id"]))
    for ev in events:
        del ev["_utc_dt"]

    return {
        "host": "codex",
        "adapter": "codex.v1",
        "available": True,
        "scanned_files": len(files),
        "threads": threads,
        "events": events,
        "skipped": skipped,
        "cross_check": cross_check,
        "latest_rate_limits": latest_rate_limits,
    }
