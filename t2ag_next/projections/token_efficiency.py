"""Read-only token cost summaries for open anchors and observed teaching modes."""
from collections import defaultdict
from copy import deepcopy

from t2ag_next.core.model import require
from t2ag_next.domains.course.episode_evidence import scope_anchor


QUALITIES = ("exact", "estimated", "unknown")
TOKEN_FIELDS = ("input_tokens", "output_tokens", "cached_input_tokens", "reasoning_tokens")
SCHEMA = "t2ag.telemetry.v1"


def _nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def normalize_token_span(payload):
    require(isinstance(payload, dict), "TELEMETRY_VALUE", "Supply a token span object.")
    quality = payload.get("quality")
    require(quality in QUALITIES, "TELEMETRY_VALUE", "Use exact, estimated or unknown token quality.")
    anchor = scope_anchor(payload.get("anchor"))
    require(all(anchor.get(name) is None or _nonempty(anchor[name]) for name in ("sub_ref", "mode_tag"))
            and (anchor.get("ext") is None or isinstance(anchor["ext"], dict)),
            "SCOPE_ANCHOR", "Use text for sub_ref and mode_tag and an object for ext.")
    span = {**deepcopy(payload), "anchor": anchor}
    counts = {name: span[name] for name in TOKEN_FIELDS if span.get(name) is not None}
    require(bool(counts) == (quality != "unknown"), "TELEMETRY_VALUE",
            "Use unknown when no token counts are available.")
    for name, value in counts.items():
        if quality == "exact":
            valid = type(value) is int and value >= 0
        else:
            valid = (isinstance(value, list) and len(value) == 2
                     and all(type(count) is int and count >= 0 for count in value) and value[0] <= value[1])
        require(valid, "TELEMETRY_VALUE", f"{name} must be a nonnegative exact integer or estimated [low, high] matching quality.")
    if quality == "estimated":
        require(_nonempty(span.get("method")), "TELEMETRY_VALUE", "Name the estimation method.")
    for part, total in (("cached_input_tokens", "input_tokens"), ("reasoning_tokens", "output_tokens")):
        if part in counts and total in counts:
            require(counts[part] <= counts[total] if quality == "exact"
                    else all(p <= t for p, t in zip(counts[part], counts[total])),
                    "TELEMETRY_VALUE", f"{part} is a subset of {total}.")
    return span


def _summarize(spans, *, by_block=False):
    result = {}
    for quality in QUALITIES:
        matches = [span for span in spans if span["quality"] == quality]
        metrics = {}
        for name in TOKEN_FIELDS:
            observed = [span for span in matches if span.get(name) is not None]
            if not observed:
                continue
            values = [span[name] for span in observed]
            total = sum(values) if quality == "exact" else [sum(side) for side in zip(*values)]
            metric = {"tokens": total, "observed_spans": len(values), "missing_spans": len(matches) - len(values)}
            if by_block:
                blocks = {span["anchor"]["anchor_id"] for span in observed}
                metric.update(covered_blocks=len(blocks), tokens_per_covered_block=(
                    total / len(blocks) if quality == "exact" else [side / len(blocks) for side in total]
                ))
            metrics[name] = metric
        result[quality] = {"span_count": len(matches), "metrics": metrics}
        if quality == "estimated":
            result[quality]["methods"] = sorted({span["method"] for span in matches})
    return result


def _extract_thread_role(span):
    ext = span.get("ext")
    if isinstance(ext, dict):
        role = ext.get("thread_role")
        if isinstance(role, str) and role.strip():
            return role.strip()
    anchor = span.get("anchor")
    if isinstance(anchor, dict):
        anchor_ext = anchor.get("ext")
        if isinstance(anchor_ext, dict):
            anchor_role = anchor_ext.get("thread_role")
            if _nonempty(anchor_role):
                return anchor_role.strip()
    return "unknown"


def token_efficiency(rows, *, confirmed_blocks=None, sessions=None):
    """Summarize stream rows, with optional {block_id: confirmation context}."""
    spans = []
    for row in rows:
        if isinstance(row, dict) and "schema" in row:
            require(row["schema"] == SCHEMA and row.get("action") == "telemetry.record",
                    "TELEMETRY_VALUE", "Use token span rows from the telemetry stream.")
            row = row.get("payload")
        spans.append(normalize_token_span(row))
    confirmations = confirmed_blocks or {}
    block_sessions = (sessions.get("block_sessions") or {}) if isinstance(sessions, dict) else {}
    by_anchor, by_mode, by_confirmed, by_thread_role = (
        defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    )
    contexts = {}
    covered = set()
    for block_id, details in confirmations.items():
        mode = details.get("teaching_mode") or "unknown"
        contexts.setdefault(mode, []).append({
            "block_id": block_id,
            **{name: details.get(name) if details.get(name) is not None else "unknown"
               for name in ("difficulty", "length", "assistance")},
        })
    for span in spans:
        anchor = span["anchor"]
        kind, identity = anchor["anchor_kind"], anchor["anchor_id"]
        sub_ref, mode = anchor.get("sub_ref"), anchor.get("mode_tag")
        by_anchor[(kind, identity, sub_ref)].append(span)
        by_mode[mode or "unknown"].append(span)
        if kind == "block" and identity in confirmations:
            confirmed_mode = confirmations[identity].get("teaching_mode") or "unknown"
            if not mode or mode == confirmed_mode:
                by_confirmed[confirmed_mode].append(span)
        by_thread_role[_extract_thread_role(span)].append(span)
        if span.get("quality") == "exact":
            if kind == "session" and _nonempty(identity):
                covered.add(identity.strip())
            elif kind == "block" and _nonempty(identity):
                target = block_sessions.get(identity)
                if _nonempty(target):
                    covered.add(target.strip())
    if sessions is not None:
        session_ids = sorted(set(sessions.get("session_ids") or ())) if isinstance(sessions, dict) else []
        exact_covered = sorted(covered & set(session_ids))
        total = len(session_ids)
        count = len(exact_covered)
        coverage = "none" if count == 0 else ("full" if count == total else "partial")
        session_coverage = {
            "total_sessions": total,
            "covered_sessions": count,
            "exact_covered_sessions": exact_covered,
            "coverage": coverage,
        }
    else:
        session_coverage = {
            "total_sessions": None,
            "covered_sessions": len(covered),
            "exact_covered_sessions": sorted(covered),
            "coverage": "unknown",
        }
    return {
        "metric": "interaction_cost",
        "by_quality": _summarize(spans),
        "by_anchor": [
            {"anchor_kind": kind, "anchor_id": identity, "sub_ref": sub_ref, "by_quality": _summarize(group)}
            for (kind, identity, sub_ref), group in by_anchor.items()
        ],
        "by_mode": {
            mode: {"by_quality": _summarize(by_mode[mode]), "confirmed_blocks": contexts.get(mode, []),
                   "confirmed_block_cost": _summarize(by_confirmed[mode], by_block=True)}
            for mode in sorted(by_mode.keys() | contexts.keys())
        },
        "by_thread_role": {
            role: _summarize(by_thread_role[role])
            for role in sorted(by_thread_role.keys())
        },
        "session_coverage": session_coverage,
    }
