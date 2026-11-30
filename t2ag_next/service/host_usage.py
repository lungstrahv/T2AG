"""Host usage attribution engine (time_slice_v1) for Codex, Antigravity, and Claude Code logs."""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
from typing import Any

from t2ag_next.core.instance_layout import registered_stream_paths
from t2ag_next.core.journal import Journal
from t2ag_next.core.model import require
from t2ag_next.projections.token_efficiency import normalize_token_span as validate_telemetry_span
from t2ag_next.service.host_usage_antigravity import parse_antigravity_home
from t2ag_next.service.host_usage_claude import parse_claude_home
from t2ag_next.service.host_usage_codex import parse_codex_home, parse_utc_timestamp
from t2ag_next.service.telemetry import append_telemetry_batch, existing_telemetry_request_ids

UTC_MIN = datetime.min.replace(tzinfo=timezone.utc)


def _norm_path(p: str | Path | None) -> set[str]:
    variants: set[str] = set()
    if p is None:
        return variants
    s = str(p).strip()
    if not s:
        return variants
    try:
        variants.add(os.path.normcase(os.path.abspath(s)))
    except (OSError, ValueError):
        pass
    try:
        variants.add(os.path.normcase(str(Path(s).resolve())))
    except (OSError, ValueError):
        pass
    return variants


def _resolve_root(tid: str, threads: dict[str, dict]) -> str:
    curr = tid
    visited = {curr}
    while True:
        parent = threads.get(curr, {}).get("parent_thread_id")
        if not parent:
            return curr
        if parent in visited:
            return min(visited)
        visited.add(parent)
        if parent not in threads:
            return parent
        curr = parent


def extract_instance_timeline(instance: str | Path | Any) -> dict[str, Any]:
    """Extract chronological session and block presentation timeline from an instance."""
    store = instance if isinstance(instance, Journal) else Journal(instance)
    require(store.log_path.is_file(), "NOT_INITIALIZED", "Instance is not initialized.")

    with store._lock():
        state, entries = store._read_locked()[:2]

        block_modes: dict[str, str] = {}
        for obj in state.get("objects", {}).values():
            if isinstance(obj, dict) and obj.get("kind") == "block" and isinstance(obj.get("data"), dict):
                mode = obj["data"].get("teaching_mode")
                if isinstance(mode, str) and mode.strip():
                    oid = str(obj.get("id", ""))
                    block_modes[oid] = mode.strip()
                    if "/" in oid:
                        block_modes[oid.split("/")[-1]] = mode.strip()

        committed_request_ids: set[str] = set()
        request_id_to_session: dict[str, str] = {}
        sessions_by_id: dict[str, dict[str, Any]] = {}
        sessions_order: list[str] = []
        active_session_id: str | None = None

        for entry in entries:
            raw_ts = entry.get("timestamp")
            entry_ts = parse_utc_timestamp(raw_ts, code="HOST_LOG_FORMAT")
            req = entry.get("request") or {}
            top_req_id = req.get("request_id")
            if isinstance(top_req_id, str) and top_req_id.strip():
                committed_request_ids.add(top_req_id.strip())

            steps = req.get("payload", {}).get("steps") if req.get("action") == "__journal_batch__" else [req]
            if not isinstance(steps, list):
                steps = [req]

            for step in steps:
                if not isinstance(step, dict):
                    continue
                step_req_id = step.get("request_id")
                if isinstance(step_req_id, str) and step_req_id.strip():
                    committed_request_ids.add(step_req_id.strip())

                action = step.get("action")
                p = step.get("payload") or {}
                if not isinstance(p, dict):
                    p = {}

                explicit_sid = p.get("session_id")
                if isinstance(explicit_sid, str) and explicit_sid.strip():
                    sid = explicit_sid.strip()
                    if isinstance(step_req_id, str) and step_req_id.strip():
                        request_id_to_session[step_req_id.strip()] = sid
                    if isinstance(top_req_id, str) and top_req_id.strip():
                        request_id_to_session[top_req_id.strip()] = sid
                elif active_session_id is not None:
                    if isinstance(step_req_id, str) and step_req_id.strip():
                        request_id_to_session.setdefault(step_req_id.strip(), active_session_id)
                    if isinstance(top_req_id, str) and top_req_id.strip():
                        request_id_to_session.setdefault(top_req_id.strip(), active_session_id)

                if action == "session.start":
                    sid = (p.get("session_id") or "").strip()
                    if sid:
                        active_session_id = sid
                        if sid not in sessions_by_id:
                            sessions_by_id[sid] = {
                                "session_id": sid,
                                "activity_id": p.get("activity_id"),
                                "started_at": entry_ts,
                                "started_at_raw": raw_ts,
                                "closed_at": None,
                                "closed_at_raw": None,
                                "blocks": [],
                                "order": len(sessions_order),
                                "next_session_started_at": None,
                            }
                            sessions_order.append(sid)
                        else:
                            if sessions_by_id[sid]["started_at"] is None:
                                sessions_by_id[sid]["started_at"] = entry_ts
                                sessions_by_id[sid]["started_at_raw"] = raw_ts
                            if p.get("activity_id") and not sessions_by_id[sid]["activity_id"]:
                                sessions_by_id[sid]["activity_id"] = p.get("activity_id")

                elif action == "block.present":
                    sid = (p.get("session_id") or "").strip()
                    bid = (p.get("block_id") or "").strip()
                    if sid and bid:
                        if sid not in sessions_by_id:
                            sessions_by_id[sid] = {
                                "session_id": sid,
                                "activity_id": None,
                                "started_at": entry_ts,
                                "started_at_raw": raw_ts,
                                "closed_at": None,
                                "closed_at_raw": None,
                                "blocks": [],
                                "order": len(sessions_order),
                                "next_session_started_at": None,
                            }
                            sessions_order.append(sid)
                        mode_tag = block_modes.get(bid)
                        clean_mode = mode_tag.strip() if isinstance(mode_tag, str) and mode_tag.strip() else None
                        sessions_by_id[sid]["blocks"].append({
                            "block_id": bid,
                            "presented_at": entry_ts,
                            "presented_at_raw": raw_ts,
                            "mode_tag": clean_mode,
                            "order": len(sessions_by_id[sid]["blocks"]),
                        })

                elif action == "session.close":
                    sid = (p.get("session_id") or "").strip()
                    if sid:
                        if active_session_id == sid:
                            active_session_id = None
                        if sid in sessions_by_id:
                            sessions_by_id[sid]["closed_at"] = entry_ts
                            sessions_by_id[sid]["closed_at_raw"] = raw_ts
                        else:
                            sessions_by_id[sid] = {
                                "session_id": sid,
                                "activity_id": p.get("activity_id"),
                                "started_at": entry_ts,
                                "started_at_raw": raw_ts,
                                "closed_at": entry_ts,
                                "closed_at_raw": raw_ts,
                                "blocks": [],
                                "order": len(sessions_order),
                                "next_session_started_at": None,
                            }
                            sessions_order.append(sid)

    sessions = [sessions_by_id[sid] for sid in sessions_order]
    sessions.sort(key=lambda s: (s["started_at"] or UTC_MIN, s["order"]))

    for i in range(len(sessions)):
        sessions[i]["next_session_started_at"] = (
            sessions[i + 1]["started_at"] if i + 1 < len(sessions) else None
        )
        sessions[i]["blocks"].sort(key=lambda b: (b["presented_at"], b["order"]))

    return {
        "instance_root": str(store.root),
        "committed_request_ids": committed_request_ids,
        "request_id_to_session": request_id_to_session,
        "sessions": sessions,
    }


def _match_threads(
    threads: dict[str, dict],
    target_variants: set[str],
    committed_request_ids: set[str],
    request_id_to_session: dict[str, str],
) -> tuple[dict[str, dict], dict[str, str], dict[str, set[str]], set[str]]:
    thread_roots: dict[str, str] = {}
    tree_members: dict[str, list[str]] = {}
    direct_matched_threads: dict[str, tuple[bool, bool]] = {}
    tree_matched: dict[str, bool] = {}

    for tid, t in threads.items():
        m1 = bool(any(target_variants & _norm_path(p) for p in t.get("explicit_instance_paths", [])))
        m2 = bool(set(t.get("committed_receipt_ids", [])) & committed_request_ids)
        direct_matched_threads[tid] = (m1, m2)
        root_id = _resolve_root(tid, threads)
        thread_roots[tid] = root_id
        tree_members.setdefault(root_id, []).append(tid)
        if m1 or m2:
            tree_matched[root_id] = True

    matched_roots = {rid for rid, matched in tree_matched.items() if matched}
    matched_threads: dict[str, dict] = {}
    tree_receipt_sessions: dict[str, set[str]] = {rid: set() for rid in matched_roots}

    for rid in matched_roots:
        for tid in tree_members.get(rid, []):
            m1, m2 = direct_matched_threads.get(tid, (False, False))
            if m1 and m2:
                source = "both"
            elif m1:
                source = "explicit_instance"
            elif m2:
                source = "committed_receipt"
            else:
                source = "inherited"

            info = dict(threads[tid])
            info["root_thread_id"] = rid
            info["match_source"] = source
            matched_threads[tid] = info

            for r_id in threads[tid].get("committed_receipt_ids", []):
                if r_id in request_id_to_session:
                    tree_receipt_sessions[rid].add(request_id_to_session[r_id])

    return matched_threads, thread_roots, tree_receipt_sessions, matched_roots


def _attribute_events(
    host_results: dict[str, dict[str, Any]],
    matched_threads_by_host: dict[str, dict[str, dict]],
    thread_roots_by_host: dict[str, dict[str, str]],
    tree_receipt_sessions_by_host: dict[str, dict[str, set[str]]],
    timeline: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    sessions = timeline["sessions"]
    session_participating_trees: dict[str, set[tuple[str, str]]] = {
        s["session_id"]: set() for s in sessions
    }

    # Direct receipts participation
    for host, host_receipts in tree_receipt_sessions_by_host.items():
        for root_id, sids in host_receipts.items():
            tree_key = (host, root_id)
            for sid in sids:
                if sid in session_participating_trees:
                    session_participating_trees[sid].add(tree_key)

    # In-session event participation
    for host, res in host_results.items():
        threads_info = matched_threads_by_host.get(host, {})
        roots_info = thread_roots_by_host.get(host, {})
        for event in res.get("events", []):
            tid = event.get("thread_id")
            if tid not in threads_info:
                continue
            root_id = roots_info.get(tid, tid)
            tree_key = (host, root_id)
            event_ts = parse_utc_timestamp(event["observed_at"], code="HOST_LOG_FORMAT")
            containing = [
                s for s in sessions
                if s["started_at"] is not None and s["started_at"] <= event_ts and (s["closed_at"] is None or event_ts <= s["closed_at"])
            ]
            if containing:
                latest_s = max(containing, key=lambda s: (s["started_at"] or UTC_MIN, s["order"]))
                session_participating_trees[latest_s["session_id"]].add(tree_key)

    candidates_with_ts: list[tuple[datetime, dict[str, Any]]] = []
    unattributed = {"unmatched_thread": 0, "outside_session": 0}

    for host, res in host_results.items():
        threads_info = matched_threads_by_host.get(host, {})
        roots_info = thread_roots_by_host.get(host, {})
        for event in res.get("events", []):
            tid = event.get("thread_id")
            if tid not in threads_info:
                unattributed["unmatched_thread"] += 1
                continue

            thread_info = threads_info[tid]
            root_id = roots_info.get(tid, tid)
            tree_key = (host, root_id)
            event_ts = parse_utc_timestamp(event["observed_at"], code="HOST_LOG_FORMAT")

            containing = [
                s for s in sessions
                if s["started_at"] is not None and s["started_at"] <= event_ts and (s["closed_at"] is None or event_ts <= s["closed_at"])
            ]
            if containing:
                s = max(containing, key=lambda s: (s["started_at"] or UTC_MIN, s["order"]))
                candidate_blocks = [b for b in s["blocks"] if b["presented_at"] <= event_ts]
                if candidate_blocks:
                    b = max(candidate_blocks, key=lambda b: (b["presented_at"], b["order"]))
                    anchor = {"anchor_kind": "block", "anchor_id": b["block_id"]}
                    if b.get("mode_tag"):
                        anchor["mode_tag"] = b["mode_tag"]
                else:
                    anchor = {"anchor_kind": "session", "anchor_id": s["session_id"], "sub_ref": "opening"}
            else:
                closed_candidates = [
                    s for s in sessions
                    if s["closed_at"] is not None
                    and event_ts > s["closed_at"]
                    and (s["next_session_started_at"] is None or event_ts < s["next_session_started_at"])
                    and tree_key in session_participating_trees.get(s["session_id"], set())
                ]
                if closed_candidates:
                    s = max(closed_candidates, key=lambda s: (s["closed_at"] or UTC_MIN, s["order"]))
                    anchor = {"anchor_kind": "session", "anchor_id": s["session_id"], "sub_ref": "after_close"}
                else:
                    unattributed["outside_session"] += 1
                    continue

            payload = {
                "quality": "exact",
                "time": event["observed_at"],
                "anchor": anchor,
                "input_tokens": event["input_tokens"],
                "cached_input_tokens": event["cached_input_tokens"],
                "output_tokens": event["output_tokens"],
                "ext": {
                    "host": event["host"],
                    "host_version": thread_info.get("host_version"),
                    "adapter": event["adapter"],
                    "model": event.get("model"),
                    "effort": event.get("effort"),
                    "thread_role": thread_info.get("thread_role") or "unknown",
                    "agent_path": thread_info.get("agent_path"),
                    "thread_id": event["thread_id"],
                    "root_thread_id": root_id,
                    "turn_id": event.get("turn_id"),
                    "response_id": event["response_id"],
                    "observed_at": event["observed_at"],
                    "attribution": "time_slice_v1",
                    "host_usage": event.get("host_usage") or {},
                },
            }
            if event.get("reasoning_tokens") is not None:
                payload["reasoning_tokens"] = event["reasoning_tokens"]

            validate_telemetry_span(payload)
            req = {
                "action": "telemetry.record",
                "request_id": event["request_id"],
                "payload": payload,
            }
            candidates_with_ts.append((event_ts, req))

    candidates_with_ts.sort(key=lambda item: (item[0], item[1]["request_id"]))
    seen_cids = set()
    candidates: list[dict[str, Any]] = []
    for _, req in candidates_with_ts:
        cid = req["request_id"]
        if cid not in seen_cids:
            seen_cids.add(cid)
            candidates.append(req)

    return candidates, unattributed


def run_host_usage(
    instance: str | Path | Any,
    *,
    host: str,
    codex_home: str | Path | None = None,
    antigravity_home: str | Path | None = None,
    claude_home: str | Path | None = None,
    since: str | None = None,
    apply: bool = False,
) -> dict[str, Any]:
    """Correlate host logs against an instance, attribute token costs, and optionally record telemetry."""
    require(
        host in ("codex", "antigravity", "claude", "all"),
        "HOST_USAGE_INPUT",
        "host must be codex, antigravity, claude, or all.",
    )
    if since is not None:
        parse_utc_timestamp(since, code="HOST_USAGE_INPUT")

    store = instance if isinstance(instance, Journal) else Journal(instance)
    require(store.log_path.is_file(), "NOT_INITIALIZED", "Instance is not initialized.")

    timeline = extract_instance_timeline(store)

    host_results: dict[str, dict[str, Any]] = {}
    if host in ("codex", "all"):
        host_results["codex"] = parse_codex_home(codex_home, since=since)
    if host in ("antigravity", "all"):
        host_results["antigravity"] = parse_antigravity_home(antigravity_home, since=since)
    if host in ("claude", "all"):
        host_results["claude"] = parse_claude_home(claude_home, since=since)

    target_variants = _norm_path(store.root)
    matched_threads_by_host: dict[str, dict[str, dict]] = {}
    thread_roots_by_host: dict[str, dict[str, str]] = {}
    tree_receipt_sessions_by_host: dict[str, dict[str, set[str]]] = {}
    matched_roots_by_host: dict[str, set[str]] = {}

    for h, res in host_results.items():
        m_threads, t_roots, r_sessions, m_roots = _match_threads(
            res.get("threads", {}),
            target_variants,
            timeline["committed_request_ids"],
            timeline["request_id_to_session"],
        )
        matched_threads_by_host[h] = m_threads
        thread_roots_by_host[h] = t_roots
        tree_receipt_sessions_by_host[h] = r_sessions
        matched_roots_by_host[h] = m_roots

    candidates, unattributed = _attribute_events(
        host_results,
        matched_threads_by_host,
        thread_roots_by_host,
        tree_receipt_sessions_by_host,
        timeline,
    )

    streams = registered_stream_paths(store.root)
    if "telemetry" in streams:
        existing_ids = existing_telemetry_request_ids(store.root)
    else:
        existing_ids = set()

    if apply:
        batch_res = append_telemetry_batch(store.root, candidates)
        appended = batch_res["appended"]
        already_recorded = batch_res["skipped_existing"]
        would_append = 0
    else:
        appended = 0
        already_recorded = sum(1 for c in candidates if c["request_id"] in existing_ids)
        would_append = len(candidates) - already_recorded

    totals = {
        "spans": len(candidates),
        "input_tokens": sum(c["payload"].get("input_tokens", 0) for c in candidates),
        "cached_input_tokens": sum(c["payload"].get("cached_input_tokens", 0) for c in candidates),
        "output_tokens": sum(c["payload"].get("output_tokens", 0) for c in candidates),
        "reasoning_tokens": sum(c["payload"].get("reasoning_tokens", 0) or 0 for c in candidates),
    }

    by_host: dict[str, dict[str, Any]] = {}
    by_thread_role: dict[str, dict[str, Any]] = {}
    by_anchor: dict[str, dict[str, Any]] = {}

    for c in candidates:
        p = c["payload"]
        ext = p.get("ext", {})
        h = ext.get("host") or "unknown"
        role = ext.get("thread_role") or "unknown"
        anc = p["anchor"]
        ak = anc["anchor_kind"]
        ai = anc["anchor_id"]
        sub = anc.get("sub_ref")
        anc_key = f"{ak}:{ai}" + (f":{sub}" if sub else "")

        inp = p.get("input_tokens", 0)
        cinp = p.get("cached_input_tokens", 0)
        outp = p.get("output_tokens", 0)
        reasp = p.get("reasoning_tokens", 0) or 0

        bh = by_host.setdefault(h, {"spans": 0, "input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0})
        bh["spans"] += 1
        bh["input_tokens"] += inp
        bh["cached_input_tokens"] += cinp
        bh["output_tokens"] += outp
        bh["reasoning_tokens"] += reasp

        br = by_thread_role.setdefault(role, {"spans": 0, "input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0})
        br["spans"] += 1
        br["input_tokens"] += inp
        br["cached_input_tokens"] += cinp
        br["output_tokens"] += outp
        br["reasoning_tokens"] += reasp

        ba = by_anchor.setdefault(anc_key, {"anchor": anc, "spans": 0, "input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0})
        ba["spans"] += 1
        ba["input_tokens"] += inp
        ba["cached_input_tokens"] += cinp
        ba["output_tokens"] += outp
        ba["reasoning_tokens"] += reasp

    hosts_report: dict[str, dict[str, Any]] = {}
    for h, res in host_results.items():
        hosts_report[h] = {
            "available": res.get("available", False),
            "adapter": res.get("adapter", ""),
            "scanned_files": res.get("scanned_files", 0),
            "total_threads": len(res.get("threads", {})),
            "matched_threads": len(matched_threads_by_host[h]),
            "matched_tree_roots": len(matched_roots_by_host[h]),
            "skipped": res.get("skipped", {}),
            "cross_check": res.get("cross_check", {}),
            "latest_rate_limits": res.get("latest_rate_limits"),
        }

    latest_rate_limits = None
    if "codex" in host_results:
        latest_rate_limits = host_results["codex"].get("latest_rate_limits")

    return {
        "ok": True,
        "host": host,
        "read_only": not apply,
        "candidate_spans": len(candidates),
        "appended": appended,
        "already_recorded": already_recorded,
        "would_append": would_append,
        "unattributed": unattributed,
        "totals": totals,
        "by_host": by_host,
        "by_thread_role": by_thread_role,
        "by_anchor": by_anchor,
        "hosts": hosts_report,
        "latest_rate_limits": latest_rate_limits,
        "candidates": candidates,
    }


collect_host_usage = run_host_usage
